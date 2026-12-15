"""只讀比較候選信用快照與已驗報表端點。"""
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

from data_module.phase3c_backfill_runner import configured_candidate_db_path
from scripts.research.v27_observed import credit_endpoints


def main() -> None:
    day = sys.argv[1]
    cutoff = datetime.fromisoformat("2026-12-14T21:20:00+08:00")
    path = configured_candidate_db_path()
    if path is None:
        raise ValueError("candidate database not configured")
    with sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True) as db:
        records = db.execute("SELECT observed_at,observation_hash,row_count,diagnostic_json,canonical_payload_json FROM phase3c_source_observations WHERE source='credit' AND decision_date=?", (day,)).fetchall()
    if len(records) != 1:
        raise ValueError("missing or ambiguous observation")
    observed, digest, row_count, diagnostic, raw = records[0]
    if digest != "sha256:"+hashlib.sha256(raw.encode()).hexdigest():
        raise ValueError("snapshot hash mismatch")
    stamp = datetime.fromisoformat(observed)
    if stamp.utcoffset() is None or stamp > cutoff:
        raise ValueError("snapshot unavailable at cutoff")
    diag, payload = json.loads(diagnostic), json.loads(raw)
    rows = payload["rows"]
    if (diag.get("status") != "RECONCILED" or diag.get("conflict_key_count") != 0
            or diag.get("observation_hash") != digest or len(rows) != row_count
            or payload.get("schema_version") != "phase3c-canonical-observation.v1"
            or datetime.fromisoformat(payload["observation_at"]) != stamp
            or any(row["decision_date"] != day for row in rows)
            or len({row["stock_code"] for row in rows}) != len(rows)):
        raise ValueError("invalid credit snapshot")
    values = {row["stock_code"]: row["margin_balance"] for row in rows
              if row["source_version"] == "tpex-official-margin_bal"}
    found, _ = credit_endpoints(Path("output/pit_snapshots/credit_sbl"), (day, day), cutoff)
    if day not in found:
        print({"day": day, "status": "verified_report_unavailable", "candidate_symbols": len(values)})
        return
    actual = found[day]
    counts = Counter()
    for symbol in values.keys() & actual.keys():
        old, new = values[symbol], actual[symbol]
        if old is None or new is None:
            counts["missing"] += 1
        elif old * 1000 == new:
            counts["equal_after_lot_conversion"] += 1
        else:
            counts["different"] += 1
    print({"day": day, "candidate_symbols": len(values), "report_symbols": len(actual), **counts,
           "limitation": "單日數值對照不能證明原始快照報表日期或歷史版本"})


if __name__ == "__main__":
    main()
