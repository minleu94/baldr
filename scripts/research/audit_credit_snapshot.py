"""唯讀核對信用候選快照，不推定原始報表日期或單位。"""
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

from data_module.phase3c_backfill_runner import configured_candidate_db_path


def main() -> None:
    day = sys.argv[1]
    path = configured_candidate_db_path()
    if path is None:
        raise ValueError("candidate database not configured")
    with sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        records = db.execute("""SELECT observed_at,observation_hash,row_count,diagnostic_json,canonical_payload_json
            FROM phase3c_source_observations WHERE source='credit' AND decision_date=?""", (day,)).fetchall()
    if len(records) != 1:
        raise ValueError("missing or ambiguous observation")
    stamp, digest, expected, diagnostics, raw = records[0]
    if datetime.fromisoformat(stamp).utcoffset() is None or digest != "sha256:" + hashlib.sha256(raw.encode()).hexdigest():
        raise ValueError("invalid clock or hash")
    diag, payload = json.loads(diagnostics), json.loads(raw)
    rows = payload["rows"]
    if (diag.get("status") != "RECONCILED" or diag.get("conflict_key_count") != 0
            or diag.get("observation_hash") != digest or len(rows) != expected
            or payload.get("schema_version") != "phase3c-canonical-observation.v1"
            or datetime.fromisoformat(payload["observation_at"]) != datetime.fromisoformat(stamp)):
        raise ValueError("invalid reconciliation")
    if len({row["stock_code"] for row in rows}) != len(rows) or any(row["decision_date"] != day for row in rows):
        raise ValueError("invalid row keys")
    print({"decision_date": day, "observed_at": stamp, "rows": len(rows),
           "sources": dict(Counter(row["source_version"] for row in rows)),
           "available_date_missing": sum(row.get("available_date") is None for row in rows),
           "limitation": "canonical 資料不證明原始報表日期或單位"})


if __name__ == "__main__":
    main()
