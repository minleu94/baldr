"""唯讀盤點來源快照的台北當日截止前數量。"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
import sqlite3

from data_module.phase3c_backfill_runner import configured_candidate_db_path


def main() -> None:
    path = configured_candidate_db_path()
    if path is None:
        raise ValueError("candidate database not configured")
    counts = defaultdict(lambda: [set(), set()])
    with sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        for source, day, observed in db.execute("SELECT source,decision_date,observed_at FROM phase3c_source_observations"):
            stamp = datetime.fromisoformat(observed)
            if stamp.utcoffset() is None:
                raise ValueError("naive observation")
            local = stamp.astimezone(timezone(timedelta(hours=8)))
            counts[source][0].add(day)
            if local.date().isoformat() == day and local.time() <= time(21, 20):
                counts[source][1].add(day)
    print({source: {"decision_days": len(all_days), "same_day_before_2120": len(eligible)}
           for source, (all_days, eligible) in counts.items()})


if __name__ == "__main__":
    main()
