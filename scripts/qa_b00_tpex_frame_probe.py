"""隔離量測 TPEx 發布時逐列掃描合併行情的成本。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import time


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--publication", required=True, type=Path)
    parser.add_argument("--sql-samples", type=int, default=3)
    args = parser.parse_args()
    payload = json.loads(args.publication.read_text(encoding="utf-8"))
    rows = payload["rows"]
    start = time.perf_counter()
    with sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        data = db.execute(
            'SELECT 日期, 證券代號 FROM daily_prices WHERE 日期 BETWEEN ? AND ?',
            ("20261123", "20261204"),
        ).fetchall()
    frame_rows = [dict(row) for row in data]
    preparation = time.perf_counter() - start
    start = time.perf_counter()
    matched = 0
    for projected in rows:
        source_date = str(projected.get("source_date", ""))
        stock_code = str(projected.get("stock_code", ""))
        matches = [
            row for row in frame_rows
            if str(row.get("日期", "")).replace("-", "").replace("/", "") == source_date.replace("-", "").replace("/", "")
            and str(row.get("證券代號", "")) == stock_code
        ]
        matched += len(matches) == 1
    print(json.dumps({"scope": "tpex_frame_matching_only", "frame_rows": len(frame_rows),
                      "projected_rows": len(rows), "matched_once": matched,
                      "preparation_seconds": preparation, "scan_seconds": time.perf_counter() - start},
                     ensure_ascii=False))
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from data_module.tpex_daily_price_publication import _read_sqlite_row

    with sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        plan = db.execute(
            'EXPLAIN QUERY PLAN SELECT * FROM daily_prices '
            'WHERE REPLACE(REPLACE(CAST("日期" AS TEXT), \'-\', \'\'), \'/\', \'\') = ? '
            'AND CAST("證券代號" AS TEXT) = ?',
            ("20261204", str(rows[0]["stock_code"])),
        ).fetchall()
        exact_plan = db.execute(
            'EXPLAIN QUERY PLAN SELECT * FROM daily_prices WHERE "日期" = ? AND "證券代號" = ?',
            ("20261204", str(rows[0]["stock_code"])),
        ).fetchall()
        total_rows = db.execute("SELECT COUNT(*) FROM daily_prices").fetchone()[0]
    timings = []
    selected = [rows[index * (len(rows) - 1) // max(args.sql_samples - 1, 1)]
                for index in range(args.sql_samples)]
    for row in selected:
        start = time.perf_counter()
        result = _read_sqlite_row(args.database.resolve(), row["source_date"], row["stock_code"])
        timings.append({"code": row["stock_code"], "rows": len(result),
                        "seconds": time.perf_counter() - start})
    print(json.dumps({"scope": "tpex_sql_readback_sample", "query_plan": plan,
                      "exact_comparison_plan": exact_plan, "table_rows": total_rows,
                      "samples": timings}, ensure_ascii=False))


if __name__ == "__main__":
    main()
