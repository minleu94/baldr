"""唯讀抽查正式籌碼來源的可得時間，不產生合格訓練資料。"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
from pathlib import Path
import sqlite3
import sys

from ml_module.pit_source_reconciliation import SourceObservation, reconcile


def probe(db_path: Path, symbol: str, start: str, end: str) -> dict:
    with sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        rows = db.execute("""SELECT decision_date, available_date, source_version, foreign_investor_net
            FROM institutional_flows WHERE stock_code=? AND decision_date BETWEEN ? AND ?
            ORDER BY decision_date""", (symbol, start, end)).fetchall()
    counts: dict[str, int] = {}
    for day, available, version, value in rows:
        if value is None:
            counts["missing_value"] = counts.get("missing_value", 0) + 1
            continue
        decision = datetime.fromisoformat(str(day) + "T21:20:00+08:00")
        clock = datetime.fromisoformat(str(available) + "T23:59:59+08:00") if available else None
        observation = SourceObservation(symbol, str(day), int(value), str(version or ""), clock, None)
        _, status = reconcile([observation], decision)
        counts[status] = counts.get(status, 0) + 1
    return {"symbol": symbol, "start": start, "end": end, "rows": len(rows), "status": counts,
            "limitation": "正式庫未提供原始憑證識別，所有列維持未證明"}


if __name__ == "__main__":
    import json
    print(json.dumps(probe(Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]), ensure_ascii=False))
