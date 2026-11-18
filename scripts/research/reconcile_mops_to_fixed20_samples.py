"""將 MOPS v1/v2 官方公告與詳頁對回固定 20 檔 E0 樣本，逐筆記錄公司行動、權利條款與交易限制狀態。"""

from __future__ import annotations

import csv
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path

ACTION_CODES = {"M06", "M11", "M14", "M35", "M36", "M42"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_mops_events(csv_paths: list[Path]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    seen_uids: set[str] = set()
    for p in csv_paths:
        if not p.is_file():
            continue
        with p.open("r", encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                uid = r["event_uid"]
                if uid not in seen_uids:
                    seen_uids.add(uid)
                    rows.append(r)
    return rows


def main() -> None:
    mops_v1 = Path("output/tasks/ml-arena-first-price-20261117/mops_events_v1/mops_events_normalized_v1.csv")
    mops_v2 = Path("output/tasks/ml-arena-first-price-20261117/mops_events_v2/mops_events_normalized_v2.csv")
    disp_gz = Path("output/tasks/ml-arena-first-price-20261117/e0_cohort_v1/e0_fixed20_sample_disposition_v1.csv.gz")
    overlay_gz = Path("output/tasks/ml-arena-first-price-20261117/e0_fixed20_dev_bundle_v1/evidence/rights_resolved_candidate_overlay_v1.csv.gz")
    out_dir = Path("output/tasks/ml-arena-first-price-20261117/e0_fixed20_dev_bundle_v1/mops_reconciliation")
    out_dir.mkdir(parents=True, exist_ok=True)

    mops_events = load_mops_events([mops_v1, mops_v2])
    by_symbol: dict[str, list[dict[str, str]]] = {}
    for ev in mops_events:
        by_symbol.setdefault(ev["company_id"], []).append(ev)

    overlay_by_sid: dict[str, dict[str, str]] = {}
    with gzip.open(overlay_gz, "rt", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            overlay_by_sid[r["sample_id"]] = r

    reconciled_rows: list[dict[str, str]] = []
    status_counts: Counter[str] = Counter()
    matched_action_codes: Counter[str] = Counter()

    with gzip.open(disp_gz, "rt", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            base_status = row["base_label_status"]
            if base_status not in (
                "excluded_rights_consideration_unknown_in_holding_window",
                "missing_stock_open_endpoint",
            ):
                continue
            sid = row["sample_id"]
            sym = row["symbol"]
            d_date = row["decision_date"]
            entry_date = row["entry_date"]
            exit_date = row["exit_date"]

            # 找出在決策日之前或持有窗內 (<= exit_date) 的相關公司行動／限制公告
            sym_evs = by_symbol.get(sym, [])
            window_action_evs = []
            for ev in sym_evs:
                pub_date = ev["published_at_taipei"][:10]
                eff_date = ev.get("event_date_taipei") or ""
                if ev["an_code"] in ACTION_CODES:
                    if (entry_date <= pub_date <= exit_date) or (eff_date and entry_date <= eff_date <= exit_date):
                        window_action_evs.append(ev)
                    elif d_date[:4] in ("2024", "2025") and pub_date <= exit_date and eff_date and entry_date <= eff_date <= exit_date:
                        window_action_evs.append(ev)

            if sid in overlay_by_sid:
                ov = overlay_by_sid[sid]
                rec_status = "resolved_by_v4_rights_overlay"
                detail_note = f"overlay_event={ov.get('event_key','')};action={ov.get('action_label','')}"
            elif window_action_evs:
                rec_status = "mops_2024_2025_action_matched_terms_extraction_pending"
                for ev in window_action_evs:
                    matched_action_codes[ev["an_code"]] += 1
                detail_note = "|".join(
                    f"{e['an_code']}@{e['published_at_taipei']}(eff={e.get('event_date_taipei','')},seq={e.get('seq_no','')},corr={e.get('is_correction_subject','')})"
                    for e in window_action_evs[:3]
                )
            elif d_date[:4] in ("2024", "2025"):
                rec_status = "in_2024_2025_mops_window_no_holding_action_match"
                detail_note = f"symbol_mops_events_total={len(sym_evs)}"
            else:
                rec_status = "outside_2024_2025_mops_batch"
                detail_note = ""

            status_counts[rec_status] += 1
            reconciled_rows.append({
                "sample_id": sid,
                "symbol": sym,
                "decision_date": d_date,
                "entry_date": entry_date,
                "exit_date": exit_date,
                "base_label_status": base_status,
                "reconciliation_status": rec_status,
                "mops_matched_count": str(len(window_action_evs)),
                "mops_matched_details": detail_note,
                "still_affects_label": "false" if sid in overlay_by_sid else "true",
            })

    out_csv = out_dir / "fixed20_mops_affected_samples_v1.csv.gz"
    with gzip.open(out_csv, "wt", encoding="utf-8", newline="") as gz:
        if reconciled_rows:
            writer = csv.DictWriter(gz, fieldnames=list(reconciled_rows[0].keys()))
            writer.writeheader()
            writer.writerows(reconciled_rows)

    summary = {
        "schema_version": "baldr.fixed20_mops_reconciliation.v1",
        "mops_unique_events_loaded": len(mops_events),
        "affected_samples_total": len(reconciled_rows),
        "reconciliation_status_counts": dict(status_counts),
        "matched_action_codes": dict(matched_action_codes),
        "out_csv": str(out_csv),
        "out_csv_sha256": sha256_file(out_csv),
    }
    (out_dir / "reconciliation_summary_v1.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
