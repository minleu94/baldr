"""唯讀檢查法人快照收據與指定個股覆蓋。"""
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import sqlite3

from data_module.phase3c_backfill_runner import configured_candidate_db_path
from scripts.research.v27_observed import clock, read_day
from scripts.research.colab_shards import sessions


def main() -> None:
    path = configured_candidate_db_path()
    if path is None:
        raise ValueError("candidate database not configured")
    counts = Counter()
    passed_days = set()
    with sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        days = [row[0] for row in db.execute("SELECT DISTINCT decision_date FROM phase3c_source_observations WHERE source='institutional' ORDER BY decision_date")]
        for day in days:
            cutoff = datetime.fromisoformat(day + "T21:20:00+08:00")
            try:
                rows, _ = read_day(db, day, cutoff, {"2330"})
            except (ValueError, KeyError, TypeError) as exc:
                counts[str(exc).split(":", 1)[0]] += 1
                continue
            counts["verified_receipt"] += 1
            passed_days.add(day)
            counts["contains_2330"] += int("2330" in rows)
            raw_rows = db.execute("SELECT observed_at, canonical_payload_json FROM phase3c_source_observations WHERE source='institutional' AND decision_date=?", (day,)).fetchall()
            eligible = [(clock(stamp), raw) for stamp, raw in raw_rows if clock(stamp) <= clock(cutoff.isoformat())]
            selected = max(eligible, key=lambda item: item[0])
            payload = json.loads(selected[1])
            symbols = {row["stock_code"] for row in payload["rows"]}
            checked, _ = read_day(db, day, cutoff, symbols)
            counts["rows_checked"] += len(checked)
            for row in checked.values():
                try:
                    valid = (clock(row["first_observed_at"]) <= clock(row["available_at"]) <= clock(cutoff.isoformat())
                             and row.get("quality") in {"degraded", "accepted", "good", "verified"}
                             and (not row.get("available_date") or row["available_date"] <= day)
                             and (not row.get("publication_at") or clock(row["publication_at"]) <= clock(cutoff.isoformat())))
                except (ValueError, KeyError, TypeError):
                    valid = False
                counts["row_clock_and_quality_pass" if valid else "row_clock_or_quality_fail"] += 1
    from datetime import date
    calendar = [day for day in sessions(date(2026, 9, 9), date(2026, 12, 14))
                if day not in {"2026-07-10", "2026-10-23"}]
    windows = [day for index, day in enumerate(calendar)
               if index >= 19 and all(value in passed_days for value in calendar[index-19:index+1])]
    print(dict(total_days=len(days), complete_20_day_windows=len(windows),
               last_complete_window=windows[-1] if windows else None, **counts))


if __name__ == "__main__":
    main()
