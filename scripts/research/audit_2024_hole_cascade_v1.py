"""評估 2024-01-02..2024-01-10 TWSE 與 2024-01-24 TPEx 原始行情缺口對 E0-E3、Yahoo 跨市場、公司行動及 W1/W3/W4/W5/rights_v7 之下游影響。"""

from __future__ import annotations

from collections import Counter
import csv
import gzip
import io
import json
from pathlib import Path
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
V12_ZIP = ROOT / "output/ml_arena_observed_population_20261108_v12/arena_observed_population_v12_colab.zip"
V8_ZIP = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
E5_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip"
V7_RIGHTS = ROOT / "output/arena_rights_label_candidates_20261111_v7/arena_rights_label_candidates_v7.zip"
FWD_ZIP = ROOT / "output/ml_arena_liquid150_forward_price_path_20261109_v1/arena_liquid150_forward_price_path_v1.zip"
OUT_JSON = ROOT / "output/tasks/baldr-arena-next-data-packs-20261111/evidence/2024_hole_downstream_impact.json"


def main() -> int:
    # 1. Check E5 rows in 2023-12-01..2024-05-15 for label_status & yahoo non-empty
    e5_by_date_status: dict[str, Counter[str]] = {}
    e5_missing_around_hole = []
    with ZipFile(E5_ZIP) as e5:
        with gzip.GzipFile(fileobj=e5.open("arena_cross_market_e0_e3_model_matrix.csv.gz"), mode="rb") as gz:
            for r in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                d = r["decision_date"].strip()
                if "2023-12-15" <= d <= "2024-05-15":
                    e5_by_date_status.setdefault(d, Counter())[r["label_status"].strip()] += 1
                    if r["label_status"].strip() != "research_candidate_scoped_action_total_return_excess":
                        e5_missing_around_hole.append((r["sample_id"], d, r["entry_date"], r["exit_date"], r["label_status"]))

    # 2. Check v8 benchmark_daily_endpoints on 2024-01-02..2024-05-31
    with ZipFile(V8_ZIP) as v8:
        with gzip.GzipFile(fileobj=v8.open("benchmark_daily_endpoints.csv.gz"), mode="rb") as gz:
            bench_rows = [r for r in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")) if "2024-01-02" <= r["session_date"] <= "2024-05-31"]
        bench_missing_open = [r["session_date"] for r in bench_rows if not r["taiex_price_index_open"].strip() or not r["total_return_index_open_proxy"].strip()]

    # 3. Check corporate actions in v12 overlapping 2023-10-15..2024-05-25
    with ZipFile(V12_ZIP) as v12:
        with gzip.GzipFile(fileobj=v12.open("corporate_action_factors_all_sources.csv.gz"), mode="rb") as gz:
            ca_rows = [
                r for r in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline=""))
                if "2023-10-15" <= r["effective_date"] <= "2024-05-25"
            ]
        with gzip.GzipFile(fileobj=v12.open("corporate_action_factors_all_sources.csv.gz"), mode="rb") as gz:
            pass
    ca_summary = Counter((r["venue"], r["action_label"], r["factor_status"], r["rights_consideration_unknown"]) for r in ca_rows)

    # 4. Check Yahoo cross-market intermediate file paths in output/
    yahoo_files = sorted(str(p.relative_to(ROOT)).replace("\\", "/") for p in (ROOT / "output").glob("*yahoo*/*") if p.is_file())
    yahoo_dirs = sorted(str(p.relative_to(ROOT)).replace("\\", "/") for p in (ROOT / "output").glob("*yahoo*"))

    # 5. Check rights_v7 overlap with 2024-01-24..2024-04-16 decision dates
    with ZipFile(V7_RIGHTS) as v7:
        v7_cands = list(csv.DictReader(io.TextIOWrapper(v7.open("rights_label_candidates.csv"), encoding="utf-8-sig")))
        v7_unres = list(csv.DictReader(io.TextIOWrapper(v7.open("unresolved_event_windows.csv"), encoding="utf-8-sig")))
    v7_in_50d = [r["sample_id"] for r in v7_cands if "2024-01-24" <= r["decision_date"] <= "2024-04-16"]
    v7_unres_50d = [r["sample_id"] for r in v7_unres if "2024-01-24" <= r["decision_date"] <= "2024-04-16"]

    # 6. Check forward_price_path_v1 on 2024-01-02..2024-01-10 and 2024-01-24
    with ZipFile(FWD_ZIP) as fp:
        fp_cnt: Counter[str] = Counter()
        with gzip.GzipFile(fileobj=fp.open("daily_prices_raw.csv.gz"), mode="rb") as gz:
            for r in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                d = r["date"].strip()
                if "2024-01-02" <= d <= "2024-01-31":
                    fp_cnt[d] += 1

    out = {
        "e5_non_candidate_around_20231215_20240515_count": len(e5_missing_around_hole),
        "e5_non_candidate_sample": e5_missing_around_hole[:30],
        "v8_benchmark_rows_20240102_20240531": len(bench_rows),
        "v8_benchmark_missing_open": bench_missing_open,
        "v12_corp_actions_20231015_20240525_count": len(ca_rows),
        "v12_corp_actions_summary": {str(k): v for k, v in ca_summary.items()},
        "v12_corp_actions_sample": [{"sym": r["symbol"], "eff": r["effective_date"], "venue": r["venue"], "label": r["action_label"], "status": r["factor_status"], "rights_unk": r["rights_consideration_unknown"], "factor": r["adjustment_factor"]} for r in ca_rows[:30]],
        "yahoo_dirs": yahoo_dirs,
        "yahoo_files": yahoo_files[:30],
        "v7_cands_total": len(v7_cands),
        "v7_cands_in_50d": v7_in_50d,
        "v7_unres_in_50d": v7_unres_50d,
        "fwd_path_202401_counts": dict(sorted(fp_cnt.items())),
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Wrote", OUT_JSON)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
