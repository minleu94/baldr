"""從本機唯讀 twstock.db 與題材對應表產製最新的產業題材研究快照。"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
import sys

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from app_module.theme_research_snapshot_builder import build_theme_research_snapshot
from data_module.config import TWStockConfig


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="封裝 baldr.theme_research_snapshot.v1 快照至版本庫目錄。",
    )
    parser.add_argument(
        "--date",
        default="",
        help="目標交易日（YYYY-MM-DD 或 YYYYMMDD）；省略時取 daily_prices 最新日期。",
    )
    parser.add_argument(
        "--db-path",
        default="",
        help="唯讀來源 SQLite 路徑；省略時使用 TWStockConfig.db_file。",
    )
    parser.add_argument(
        "--mapping-csv",
        default="",
        help="題材對應 CSV 路徑；省略時使用 DATA_ROOT/meta_data/industry_theme_stock_map.csv。",
    )
    parser.add_argument(
        "--output-dir",
        default="",
        help="快照版本庫根目錄；省略時使用 OUTPUT_ROOT/theme_research_snapshots。",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="若同日期快照目錄已存在則覆蓋。",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    config = TWStockConfig()

    db_path = Path(args.db_path) if args.db_path else Path(config.db_file)
    mapping_csv = (
        Path(args.mapping_csv)
        if args.mapping_csv
        else Path(config.meta_data_dir) / "industry_theme_stock_map.csv"
    )
    catalog_root = (
        Path(args.output_dir)
        if args.output_dir
        else Path(config.output_root) / "theme_research_snapshots"
    )
    target_date: date | None = None
    if args.date:
        text = args.date.strip()
        if len(text) == 8 and text.isdigit():
            text = f"{text[:4]}-{text[4:6]}-{text[6:8]}"
        target_date = date.fromisoformat(text)

    result = build_theme_research_snapshot(
        db_path=db_path,
        mapping_csv=mapping_csv,
        catalog_root=catalog_root,
        data_date=target_date,
        overwrite=args.overwrite,
    )
    print(f"快照已建立：{result.snapshot_dir}")
    print(f"資料日：{result.data_date.isoformat()}")
    print(f"可用小時（台北）：{result.available_at.isoformat()}")
    print(f"日價筆數：{result.price_row_count}｜對應筆數：{result.mapping_row_count}")
    print(f"版本識別：{result.identity_sha256}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
