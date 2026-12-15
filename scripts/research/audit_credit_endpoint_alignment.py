"""比較 11/13 舊候選與其後重抓的官方原件，不推定舊原件身分。"""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sqlite3

from data_module.phase3c_backfill_runner import configured_candidate_db_path
from scripts.research.audit_credit_gap_versions import integer
from scripts.research.capture_official_credit_gap import validate

FOLDER = Path("output/tasks/p0-ml-research-20261215/official_credit_endpoints_20261113_1211_v1")
RECEIPT_SHA = "d49d66cfa481bfd1ba377a0f1b82bfc9acb2aeab4b8be45ca0e7708228b7f56c"
VERSIONS = {"twse": "twse-official-MI_MARGN", "tpex": "tpex-official-margin_bal"}


def compare(candidate: list[dict], rows: list[list], venue: str) -> dict:
    columns = {"margin_purchase": 2 if venue == "twse" else 3, "margin_balance": 6,
               "short_sale": 9 if venue == "twse" else 11, "short_balance": 12 if venue == "twse" else 14}
    observed = {row["stock_code"]: row for row in candidate if row["source_version"] == VERSIONS[venue]}
    official = {str(row[0]).strip(): row for row in rows}
    common = observed.keys() & official.keys()
    counts: Counter[str] = Counter()
    examples = []
    for symbol in sorted(common):
        for field, index in columns.items():
            old, new = observed[symbol].get(field), integer(official[symbol][index])
            state = "missing" if type(old) is not int or new is None else "equal_raw" if old == new else "different"
            counts[field + ":" + state] += 1
            if state == "different" and len(examples) < 5:
                examples.append({"symbol": symbol, "field": field, "candidate": old, "official": new})
    return {"candidate_symbols": len(observed), "official_symbols": len(official), "common": len(common),
            "candidate_only": len(observed.keys() - official.keys()),
            "official_only": len(official.keys() - observed.keys()), "fields": dict(counts), "examples": examples}


def main() -> None:
    raw_receipt = (FOLDER / "capture_receipt.json").read_bytes()
    if hashlib.sha256(raw_receipt).hexdigest() != RECEIPT_SHA:
        raise ValueError("endpoint capture receipt changed")
    receipt = json.loads(raw_receipt)
    path = configured_candidate_db_path()
    if path is None:
        raise ValueError("candidate database missing")
    with sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        records = db.execute("""SELECT observed_at,observation_hash,row_count,diagnostic_json,canonical_payload_json
            FROM phase3c_source_observations WHERE source='credit' AND decision_date='2026-11-13'""").fetchall()
    if len(records) != 1:
        raise ValueError("missing or ambiguous candidate observation")
    observed_at, digest, count, diagnostic_raw, payload_raw = records[0]
    if datetime.fromisoformat(observed_at).utcoffset() is None or digest != "sha256:" + hashlib.sha256(payload_raw.encode()).hexdigest():
        raise ValueError("candidate time or hash mismatch")
    diagnostic, payload = json.loads(diagnostic_raw), json.loads(payload_raw)
    rows = payload["rows"]
    if (diagnostic.get("status") != "RECONCILED" or diagnostic.get("conflict_key_count") != 0
            or diagnostic.get("observation_hash") != digest or len(rows) != count
            or payload.get("schema_version") != "phase3c-canonical-observation.v1"
            or datetime.fromisoformat(payload["observation_at"]) != datetime.fromisoformat(observed_at)
            or len({row["stock_code"] for row in rows}) != len(rows)
            or any(row["decision_date"] != "2026-11-13" for row in rows)):
        raise ValueError("candidate reconciliation mismatch")
    result = {}
    for venue in VERSIONS:
        records = [r for r in receipt["receipts"] if r.get("venue") == venue and r.get("requested_date") == "20261113"]
        if len(records) != 1 or "error_type" in records[0]:
            raise ValueError("official report unavailable")
        entry = records[0]
        source = (FOLDER / entry["file"]).resolve()
        if not source.is_relative_to(FOLDER.resolve()):
            raise ValueError("source path escapes directory")
        raw = source.read_bytes()
        if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
            raise ValueError("official source hash mismatch")
        doc = json.loads(raw)
        detail = validate(doc, venue, "20261113")
        table = next(t for t in doc["tables"] if t.get("fields") == detail["fields"])
        result[venue] = {**compare(rows, table["data"], venue), "official_observed_at": entry["observed_at_utc"],
                         "official_sha256": entry["sha256"]}
    print(json.dumps({"candidate_observed_at": observed_at, "candidate_sha256": digest,
                      "comparisons": result, "candidate_only": True, "formal_pit": False,
                      "limitation": "數值相等不證明舊快照原始報表日期、版本、原始檔或每欄單位；不可回填新擷取版本"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
