"""建立第一場 E0 固定 20 檔目標 cohort 之逐欄 lineage 與逐列處置旁表 (v1)。

不覆寫不可變 E0 v2 原包或既有 gate ledger，只讀取其固定版本產物與
`mops_events_v1` 官方 MOPS 事件，輸出：
1. `e0_fixed20_feature_lineage_v1.json`：10 個價量／大盤特徵與標籤之逐欄來源、版本、可得時間與代理公式限制。
2. `e0_fixed20_sample_disposition_v1.csv.gz`：固定 20 檔全部樣本的逐列 gate 狀態、MOPS 事件對應與排除原因。
3. `e0_fixed20_cohort_summary_v1.json`：可用／排除樣本統計、暖機與切分可行性及剩餘正式門檻缺口。
"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import zipfile

FIXED_20_SYMBOLS: tuple[str, ...] = (
    "2308", "2313", "2317", "2327", "2330",
    "2337", "2344", "2345", "2367", "2368",
    "2383", "2408", "2454", "3017", "3037",
    "3189", "3481", "3715", "6770", "8046",
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_lineage_spec(
    *,
    e0_zip_path: Path,
    e0_zip_sha256: str,
    gate_ledger_path: Path,
    gate_ledger_sha256: str,
    mops_events_path: Path,
    mops_events_sha256: str,
) -> dict:
    return {
        "schema_version": "baldr.e0_fixed20_feature_lineage.v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "cohort_symbols": list(FIXED_20_SYMBOLS),
        "sources": {
            "e0_v2_bundle": {"path": str(e0_zip_path), "sha256": e0_zip_sha256},
            "gate_ledger_v2": {"path": str(gate_ledger_path), "sha256": gate_ledger_sha256},
            "mops_events_v1": {"path": str(mops_events_path), "sha256": mops_events_sha256},
        },
        "decision_clock_contract": {
            "decision_at": "YYYY-MM-DDT15:00:00+08:00",
            "entry_contract": "T+1 session open",
            "exit_contract": "T+21 session open (20-session holding window)",
            "label_available_at": "max(T+21T09:05:00+08:00, action_factor_available_at)",
        },
        "benchmark_proxy_contract": {
            "benchmark_id": "TAIEX total-return index",
            "basis": "derived_total_return_index_open_proxy",
            "formula": "TRI_open_proxy(t) = TRI_close(t) * (TAIEX_open(t) / TAIEX_close(t))",
            "limitations": [
                "Proxy derived from daily TRI close and TAIEX price index OHLC; not an official 09:05 intraday IR0001 feed.",
                "Gross-only return; excludes 0.1425% round-trip commission reference, 0.3% sell transaction tax, slippage, and limit/halt execution feasibility.",
            ],
        },
        "feature_lineage": [
            {
                "column": col,
                "source_domain": "local_daily_prices_candidate" if "taiex" not in col and "breadth" not in col else "local_taiex_or_breadth_candidate",
                "source_version": "top150_v8_core_candidate + e0_v2",
                "availability_basis": "declared_daily_decision_cutoff_1500_taipei (not_observed_source_receipt_time)",
                "pit_formal_qualified": False,
            }
            for col in (
                "momentum20_adjusted_close_bp",
                "volatility20_adjusted_close_bp",
                "volume_change20_bp",
                "turnover_amount_change20_bp",
                "market_breadth_60ma_bp",
                "taiex_price_return20_bp",
                "taiex_realized_volatility20_bp",
                "taiex_price_return60_bp",
                "volume_average20_shares",
                "turnover_amount_average20_twd",
            )
        ],
    }


def main() -> None:
    e0_zip = Path("output/tasks/nonml-data-completion-20261114/first_arena_price_e0_20261116_v2/arena_first_price_e0_candidate_v2.zip")
    gate_ledger = Path("output/tasks/ml-arena-first-price-20261117/formal_subset_v2/candidate_gate_rows.csv.gz")
    mops_csv = Path("output/tasks/ml-arena-first-price-20261117/mops_events_v1/mops_events_normalized_v1.csv")
    out_dir = Path("output/tasks/ml-arena-first-price-20261117/e0_cohort_v1")
    out_dir.mkdir(parents=True, exist_ok=True)

    fixed_set = set(FIXED_20_SYMBOLS)

    # 讀取已驗證的 MOPS 2024 事件（按 symbol + date 統計決策時點 15:00 前可得數）
    mops_by_sym_date: dict[tuple[str, str], int] = {}
    if mops_csv.is_file():
        with mops_csv.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                pub = row.get("published_at_taipei", "")
                if len(pub) >= 19:
                    d_str = pub[:10]
                    t_str = pub[11:19]
                    if t_str <= "15:00:00":
                        key = (row["company_id"], d_str)
                        mops_by_sym_date[key] = mops_by_sym_date.get(key, 0) + 1

    # 讀取 gate_ledger 中固定 20 檔狀態
    gate_by_sid: dict[str, dict[str, str]] = {}
    with gzip.open(gate_ledger, "rt", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row.get("symbol") in fixed_set:
                gate_by_sid[row["sample_id"]] = row

    disp_path = out_dir / "e0_fixed20_sample_disposition_v1.csv.gz"
    total_fixed_rows = 0
    candidate_usable = 0
    excluded_counts: dict[str, int] = {}
    dates_set: set[str] = set()
    mops_matched_rows = 0

    with zipfile.ZipFile(e0_zip) as zf, gzip.open(disp_path, "wt", encoding="utf-8", newline="") as out_gz:
        ds_member = zf.open("dataset/arena_first_price_e0_candidate_v2.csv.gz")
        with gzip.GzipFile(fileobj=ds_member) as gz:
            reader = csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline=""))
            writer = csv.DictWriter(
                out_gz,
                fieldnames=[
                    "sample_id", "symbol", "decision_date", "entry_date", "exit_date",
                    "base_label_status", "identity_status", "action_path_status",
                    "source_receipt_time_status", "cost_policy_status",
                    "execution_feasibility_status", "mops_same_day_asof_1500_count",
                    "disposition", "exclusion_reasons", "formal_eligible",
                ],
            )
            writer.writeheader()
            for row in reader:
                sym = row["symbol"]
                if sym not in fixed_set:
                    continue
                total_fixed_rows += 1
                sid = row["sample_id"]
                d_date = row["decision_date"]
                dates_set.add(d_date)
                g = gate_by_sid.get(sid, {})
                l_status = row["label_status"]

                reasons: list[str] = []
                if l_status != "research_candidate_scoped_action_total_return_excess":
                    reasons.append(f"base_label:{l_status}")
                if g.get("source_receipt_time_status", "not_observed") == "not_observed":
                    reasons.append("missing_observed_source_receipt_time")
                if g.get("cost_policy_status", row.get("cost_policy_status", "")) in ("not_available_gross_only", ""):
                    reasons.append("gross_only_cost_unavailable")
                if g.get("execution_feasibility_status", row.get("execution_feasibility_status", "")) in ("unknown_not_collected", ""):
                    reasons.append("execution_feasibility_unknown")

                mops_cnt = mops_by_sym_date.get((sym, d_date), 0)
                if mops_cnt > 0:
                    mops_matched_rows += 1

                if l_status == "research_candidate_scoped_action_total_return_excess":
                    candidate_usable += 1
                    disposition = "dev_exploratory_candidate_only"
                else:
                    disposition = "excluded_base_label_or_action"
                    excluded_counts[l_status] = excluded_counts.get(l_status, 0) + 1

                writer.writerow({
                    "sample_id": sid,
                    "symbol": sym,
                    "decision_date": d_date,
                    "entry_date": row["entry_date"],
                    "exit_date": row["exit_date"],
                    "base_label_status": l_status,
                    "identity_status": g.get("identity_status", "not_in_candidate_gate_ledger"),
                    "action_path_status": g.get("action_path_status", "not_in_candidate_gate_ledger"),
                    "source_receipt_time_status": g.get("source_receipt_time_status", "not_observed"),
                    "cost_policy_status": row.get("cost_policy_status", ""),
                    "execution_feasibility_status": row.get("execution_feasibility_status", ""),
                    "mops_same_day_asof_1500_count": str(mops_cnt),
                    "disposition": disposition,
                    "exclusion_reasons": ";".join(reasons),
                    "formal_eligible": "false",
                })

    lineage = build_lineage_spec(
        e0_zip_path=e0_zip,
        e0_zip_sha256=sha256_file(e0_zip),
        gate_ledger_path=gate_ledger,
        gate_ledger_sha256=sha256_file(gate_ledger),
        mops_events_path=mops_csv,
        mops_events_sha256=sha256_file(mops_csv) if mops_csv.is_file() else "",
    )
    lineage_path = out_dir / "e0_fixed20_feature_lineage_v1.json"
    lineage_path.write_text(json.dumps(lineage, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    summary = {
        "schema_version": "baldr.e0_fixed20_cohort_summary.v1",
        "cohort_symbols_count": len(FIXED_20_SYMBOLS),
        "total_e0_v2_rows_in_cohort": total_fixed_rows,
        "dev_exploratory_candidate_rows": candidate_usable,
        "excluded_rows_by_base_label_status": excluded_counts,
        "unique_decision_dates": len(dates_set),
        "decision_date_min": min(dates_set) if dates_set else None,
        "decision_date_max": max(dates_set) if dates_set else None,
        "mops_2024_matched_symbol_dates": mops_matched_rows,
        "formal_eligible_rows": 0,
        "disposition_csv_gz": str(disp_path),
        "disposition_csv_gz_sha256": sha256_file(disp_path),
        "lineage_json": str(lineage_path),
    }
    (out_dir / "e0_fixed20_cohort_summary_v1.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
