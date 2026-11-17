"""追查 2024-01-24..2024-04-16 連續 50 個交易日於 v12／Top-150 v8／E0-E3 v5 缺口根因（唯讀稽核）。"""

from __future__ import annotations

from collections import Counter, defaultdict
import csv
import gzip
import io
import json
from pathlib import Path
import sqlite3
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
V12_ZIP = ROOT / "output/ml_arena_observed_population_20261108_v12/arena_observed_population_v12_colab.zip"
V8_ZIP = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
FA_TWSE_DIR = Path("F:/Min/Python/Project/FA_Data/daily_price")
FA_TPEX_DIR = Path("F:/Min/Python/Project/FA_Data/daily_price_tpex")
SQLITE_DB = Path("F:/Min/Python/Project/FA_Data/sqlite/twstock.db")
OUT_JSON = ROOT / "output/tasks/baldr-arena-next-data-packs-20261111/evidence/missing_50days_root_cause_audit.json"


def main() -> int:
    # 1. Zero-selected dates in v8 & market_breadth in v12
    with ZipFile(V8_ZIP) as v8:
        with gzip.GzipFile(fileobj=v8.open("daily_liquid150_coverage.csv.gz"), mode="rb") as gz:
            v8_cov = list(csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")))
        with gzip.GzipFile(fileobj=v8.open("issuer_identity/current_issuer_rosters.csv.gz"), mode="rb") as gz:
            rosters = {r["stock_code"].strip() if "stock_code" in r else list(r.values())[0].strip(): r.get("market", "").strip() for r in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline=""))}

    zero_dates = [r["decision_date"].strip() for r in v8_cov if int(r["selected_symbol_count"]) == 0]
    zero_set = set(zero_dates)

    # 2. v12 market_breadth & v12 arena_dataset & v12 raw daily_prices_raw around 2024-01-15..2024-04-30
    with ZipFile(V12_ZIP) as v12:
        with gzip.GzipFile(fileobj=v12.open("market_breadth_60ma_daily.csv.gz"), mode="rb") as gz:
            mb = list(csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")))
        mb_window = [r for r in mb if "2024-01-15" <= r["date"] <= "2024-04-30"]

        rz = ZipFile(v12.open("raw/observed_population_inputs_v2.zip"))
        raw_by_date: Counter[str] = Counter()
        raw_by_date_mkt: dict[str, Counter[str]] = defaultdict(Counter)
        sample_20240124_syms = []
        raw_has_2330: dict[str, bool] = {}
        raw_has_2454: dict[str, bool] = {}
        raw_has_8069: dict[str, bool] = {}
        with gzip.GzipFile(fileobj=rz.open("daily_prices_raw.csv.gz"), mode="rb") as gz:
            for r in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                d = r["日期"].strip()
                if "20240115" <= d <= "20240430":
                    sym = r["證券代號"].strip()
                    raw_by_date[d] += 1
                    raw_by_date_mkt[d][rosters.get(sym, "unknown")] += 1
                    if sym == "2330":
                        raw_has_2330[d] = True
                    elif sym == "2454":
                        raw_has_2454[d] = True
                    elif sym == "8069":
                        raw_has_8069[d] = True
                    if d == "20240124" and len(sample_20240124_syms) < 20:
                        sample_20240124_syms.append(sym)

        v12_rows_by_date: Counter[str] = Counter()
        v12_valid_mom20_by_date: Counter[str] = Counter()
        v12_status_by_date: dict[str, Counter[str]] = defaultdict(Counter)
        with gzip.GzipFile(fileobj=v12.open("arena_dataset.csv.gz"), mode="rb") as gz:
            for r in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                d = r["decision_date"].strip()
                if "2024-01-15" <= d <= "2024-04-30":
                    v12_rows_by_date[d] += 1
                    if (r.get("momentum20_adjusted_close_bp") or "").strip():
                        v12_valid_mom20_by_date[d] += 1
                    v12_status_by_date[d][r.get("price_feature_status", "").strip()] += 1

    # 3. Check local FA_Data/daily_price, FA_Data/daily_price_tpex, sqlite twstock.db
    fa_twse_counts = {}
    for d_str in ("20240122", "20240123", "20240124", "20240125", "20240126", "20240415", "20240416", "20240417"):
        p = FA_TWSE_DIR / f"{d_str}.csv"
        fa_twse_counts[d_str] = {"exists": p.is_file(), "lines": len(p.read_text(encoding="utf-8-sig", errors="replace").splitlines()) if p.is_file() else 0}
    tpex_files = sorted(p.name for p in FA_TPEX_DIR.glob("*") if "2024" in p.name)
    fa_twse_all_window = {p.stem: len(p.read_text(encoding="utf-8-sig", errors="replace").splitlines()) for p in sorted(FA_TWSE_DIR.glob("2024*.csv")) if "20240115" <= p.stem <= "20240430"}

    con = sqlite3.connect(f"file:{SQLITE_DB}?mode=ro", uri=True)
    db_counts = con.execute(
        'SELECT "日期", COUNT(DISTINCT "證券代號"), COUNT(*) FROM daily_prices WHERE "日期" BETWEEN ? AND ? GROUP BY "日期" ORDER BY "日期"',
        ("20240115", "20240430"),
    ).fetchall()
    db_24_sample = con.execute(
        'SELECT "證券代號", "開盤價", "最高價", "最低價", "收盤價", "成交股數" FROM daily_prices WHERE "日期" = ? AND "證券代號" IN (\'2330\',\'2454\',\'2317\',\'8069\',\'6488\') ORDER BY "證券代號"',
        ("20240124",),
    ).fetchall()
    con.close()

    out = {
        "v8_zero_selected_dates_count": len(zero_dates),
        "v8_zero_selected_dates": zero_dates,
        "v12_breadth_zero_dates": [r["date"] for r in mb if int(r["eligible_count"]) == 0],
        "v12_breadth_window": mb_window,
        "v12_raw_prices_dates_20240115_20240430": [
            {"date": d, "total": raw_by_date[d], "has_2330": raw_has_2330.get(d, False), "has_2454": raw_has_2454.get(d, False), "has_8069": raw_has_8069.get(d, False), "by_current_roster": dict(raw_by_date_mkt[d])}
            for d in sorted(raw_by_date)
        ],
        "v12_raw_20240124_sample_syms": sample_20240124_syms,
        "v12_dataset_dates_20240115_20240430": [
            {
                "date": d,
                "rows": v12_rows_by_date[d],
                "valid_mom20": v12_valid_mom20_by_date[d],
                "statuses": dict(v12_status_by_date[d]),
            }
            for d in sorted(v12_rows_by_date)
        ],
        "fa_twse_counts": fa_twse_counts,
        "fa_twse_all_window": fa_twse_all_window,
        "fa_tpex_2024_files_sample": tpex_files[:30],
        "fa_tpex_2024_count": len(tpex_files),
        "twstock_db_daily_prices_20240115_20240430": [{"date": r[0], "distinct_syms": r[1], "rows": r[2]} for r in db_counts],
        "twstock_db_2024_01_24_samples": db_24_sample,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Wrote", OUT_JSON)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
