"""複製正式 SQLite 的一致讀取快照，供隔離效能量測。"""
from __future__ import annotations

import argparse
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
    start = time.perf_counter()
    with sqlite3.connect(args.source.resolve().as_uri() + "?mode=ro", uri=True) as source:
        with sqlite3.connect(args.destination) as destination:
            source.backup(destination, pages=2048, sleep=0.05)
            check = destination.execute("PRAGMA quick_check").fetchone()[0]
            count = destination.execute("SELECT COUNT(*) FROM daily_prices").fetchone()[0]
    print(json.dumps({"source": str(args.source), "destination": str(args.destination),
                      "source_bytes": args.source.stat().st_size,
                      "source_mtime_ns": args.source.stat().st_mtime_ns,
                      "snapshot_bytes": args.destination.stat().st_size,
                      "daily_price_rows": count, "quick_check": check,
                      "elapsed_seconds": time.perf_counter() - start}, ensure_ascii=False))
    if check != "ok":
        raise RuntimeError("快照完整性檢查失敗")


if __name__ == "__main__":
    main()
