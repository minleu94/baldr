"""為 B00 產生可追溯的隔離 SQLite 樣本。"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import time
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    if not args.source.is_file() or args.destination.exists():
        raise ValueError("來源必須存在，目標必須為新檔案")
    args.destination.parent.mkdir(parents=True, exist_ok=True)
    tables = (
        "daily_prices", "technical_indicators", "fundamental_monthly_revenues",
        "fundamental_statement_items", "fundamental_valuation_metrics",
        "institutional_flows", "credit_transactions", "tdcc_shareholding",
        "company_master", "market_indices", "industry_indices", "broker_flows",
    )
    codes = ("2330", "6488", "999999")
    start = time.perf_counter()
    records = []
    uri = args.source.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as src, sqlite3.connect(args.destination) as dst:
        src.execute("BEGIN")
        for table in tables:
            schema = src.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone()
            if not schema or not schema[0]:
                records.append({"table": table, "status": "missing"})
                continue
            dst.execute(schema[0])
            columns = [row[1] for row in src.execute(f'PRAGMA table_info("{table}")')]
            code = next((c for c in ("證券代號", "stock_code", "Code") if c in columns), None)
            if code:
                query = f'SELECT * FROM "{table}" WHERE "{code}" IN (?,?,?)'
                cursor = src.execute(query, codes)
            elif table in ("market_indices", "industry_indices"):
                cursor = src.execute(f'SELECT * FROM "{table}"')
            else:
                records.append({"table": table, "status": "skipped_no_code"})
                continue
            placeholders = ",".join("?" for _ in columns)
            total = 0
            while rows := cursor.fetchmany(2000):
                dst.executemany(f'INSERT INTO "{table}" VALUES ({placeholders})', rows)
                total += len(rows)
            indexes = src.execute(
                "SELECT name,sql FROM sqlite_master WHERE type='index' AND tbl_name=? AND sql IS NOT NULL",
                (table,),
            ).fetchall()
            for _, statement in indexes:
                dst.execute(statement)
            records.append({"table": table, "rows": total, "indexes": [row[0] for row in indexes]})
        dst.commit()
        src.rollback()
    digest = hashlib.sha256()
    with args.destination.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    print(json.dumps({"source": str(args.source), "destination": str(args.destination),
                      "source_stat": {"bytes": args.source.stat().st_size,
                                      "mtime_ns": args.source.stat().st_mtime_ns},
                      "codes": codes, "tables": records, "sha256": digest.hexdigest(),
                      "seconds": time.perf_counter() - start}, ensure_ascii=False))


if __name__ == "__main__":
    main()
