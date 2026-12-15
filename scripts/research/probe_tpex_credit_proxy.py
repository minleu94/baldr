"""11/13 至 12/11 TPEx 融資端點的回溯代理診斷；不寫正式訓練資料。"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

from data_module.phase3c_backfill_runner import configured_candidate_db_path
from ml_module.pit_interval_qualification import QualificationInterval, append_intervals, create_research_ledger, decision_mask
from scripts.research.audit_credit_endpoint_alignment import FOLDER, RECEIPT_SHA
from scripts.research.audit_credit_gap_versions import integer
from scripts.research.capture_official_credit_gap import validate
from scripts.research.v27_observed import clock, credit_endpoints

CUTOFF = datetime.fromisoformat("2026-12-14T21:20:00+08:00")


def run(*, include_rows: bool = False) -> dict:
    proof = Path("output/tasks/p0-ml-research-20261215/evidence/tpex-credit-crossformat/audit.log").read_bytes()
    if hashlib.sha256(proof).hexdigest() != "acff2d692107b928500a0774bf702c808be6ff6352e5f399f65fb47ba9121807":
        raise ValueError("cross-format evidence changed")
    unit_audit = json.loads(proof)
    if set(unit_audit["results"]) != {"2026-12-03", "2026-12-04", "2026-12-08"}:
        raise ValueError("cross-format evidence dates incomplete")
    for row in unit_audit["results"].values():
        if row["common"] <= 0 or row["counts"] != {"equal_after_times_1000": row["common"]}:
            raise ValueError("cross-format evidence has conflicts")
    receipt_raw = (FOLDER / "capture_receipt.json").read_bytes()
    if hashlib.sha256(receipt_raw).hexdigest() != RECEIPT_SHA:
        raise ValueError("receipt changed")
    receipt = json.loads(receipt_raw)
    entries = [r for r in receipt["receipts"] if r.get("venue") == "tpex" and r.get("requested_date") == "20261113"]
    if len(entries) != 1 or "error_type" in entries[0]:
        raise ValueError("missing retrospective verification")
    entry = entries[0]
    path = (FOLDER / entry["file"]).resolve()
    if not path.is_relative_to(FOLDER.resolve()):
        raise ValueError("invalid source path")
    source = path.read_bytes()
    if hashlib.sha256(source).hexdigest() != entry["sha256"]:
        raise ValueError("source hash mismatch")
    doc = json.loads(source)
    detail = validate(doc, "tpex", "20261113")
    table = next(t for t in doc["tables"] if t.get("fields") == detail["fields"])
    verified_later = {str(row[0]).strip(): integer(row[6]) for row in table["data"]}

    candidate_path = configured_candidate_db_path()
    if candidate_path is None:
        raise ValueError("candidate path missing")
    with sqlite3.connect(Path(candidate_path).resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        records = db.execute("""SELECT observed_at, observation_hash, row_count, diagnostic_json, canonical_payload_json
            FROM phase3c_source_observations WHERE source='credit' AND decision_date='2026-11-13'""").fetchall()
    if len(records) != 1:
        raise ValueError("missing or ambiguous old snapshot")
    observed_at, digest, count, diagnostic_raw, payload_raw = records[0]
    observed = clock(observed_at)
    if observed > CUTOFF or digest != "sha256:" + hashlib.sha256(payload_raw.encode()).hexdigest():
        raise ValueError("old snapshot unavailable or hash mismatch")
    diag, payload = json.loads(diagnostic_raw), json.loads(payload_raw)
    rows = payload["rows"]
    if (diag.get("status") != "RECONCILED" or diag.get("conflict_key_count") != 0
            or diag.get("observation_hash") != digest or len(rows) != count
            or payload.get("schema_version") != "phase3c-canonical-observation.v1"
            or clock(payload["observation_at"]) != observed
            or len({row["stock_code"] for row in rows}) != len(rows)):
        raise ValueError("old snapshot reconciliation failed")
    new, pins = credit_endpoints(Path("output/pit_snapshots/credit_sbl"), ("2026-12-11", "2026-12-11"), CUTOFF)
    if "2026-12-11" not in new:
        raise ValueError("new endpoint unavailable")
    latest = new["2026-12-11"]
    counts: Counter[str] = Counter()
    qualified = []
    proxy_rows = {}
    for row in rows:
        if row.get("source_version") != "tpex-official-margin_bal":
            continue
        symbol = row["stock_code"]
        if not (len(symbol) == 4 and symbol.isascii() and symbol.isdigit()):
            counts["non_four_digit_code"] += 1
            continue
        old = row.get("margin_balance")
        if row.get("decision_date") != "2026-11-13" or row.get("quality") not in {"degraded", "accepted", "good", "verified"}:
            counts["bad_candidate_row"] += 1
            continue
        try:
            if not clock(row["first_observed_at"]) <= clock(row["available_at"]) <= observed:
                raise ValueError("invalid clock")
        except (KeyError, TypeError, ValueError):
            counts["bad_candidate_clock"] += 1
            continue
        if type(old) is not int or old <= 0:
            counts["missing_or_zero_old"] += 1
            continue
        if verified_later.get(symbol) != old:
            counts["later_source_mismatch_or_missing"] += 1
            continue
        current = latest.get(symbol)
        if type(current) is not int or current < 0:
            counts["missing_new"] += 1
            continue
        ratio = (Decimal(old * 1000 - current) / Decimal(old * 1000))
        qualified.append(symbol)
        if include_rows:
            proxy_rows[symbol] = {"old_shares": old * 1000, "new_shares": current}
        counts["proxy_available"] += 1
        counts["decreased" if ratio > 0 else "increased" if ratio < 0 else "unchanged"] += 1
    evidence_id = "sha256:" + hashlib.sha256((digest + pins["2026-12-11"]["hash"] + entry["sha256"]).encode()).hexdigest()
    day = date(2026, 12, 14)
    feature_id = "research_credit.margin_balance_20d_reduction_rate"
    with sqlite3.connect(":memory:") as ledger:
        create_research_ledger(ledger)
        append_intervals(ledger, [QualificationInterval(symbol, feature_id, day, day, "C", evidence_id,
                                                        "retrospective_unit_verification") for symbol in qualified])
        record = SimpleNamespace(feature_id=feature_id, is_numeric_feature=True, formal_training_eligible=False)
        main_mask, _ = decision_mask(ledger, record, qualified, day, formal=False)
        proxy_mask, _ = decision_mask(ledger, record, qualified, day, formal=False, include_proxy=True)
    result = {"decision_at": CUTOFF.isoformat(), "old_observed_at": observed_at,
                      "old_snapshot_sha256": digest, "new_endpoint": pins["2026-12-11"],
                      "later_comparison_observed_at": entry["observed_at_utc"], "counts": dict(counts),
                      "main_mask_count": sum(main_mask), "proxy_mask_count": sum(proxy_mask),
                      "candidate_only": True, "formal_pit": False, "promotion_eligible": False,
                      "limitation": "12/15 才核對舊格式與單位，屬回溯代理；四碼非普通股證明，未接法人／行情或選股模型"}
    if include_rows:
        result["proxy_rows"] = proxy_rows
    return result


def main() -> None:
    print(json.dumps(run(), ensure_ascii=False))


if __name__ == "__main__":
    main()
