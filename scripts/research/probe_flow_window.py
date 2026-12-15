"""按單一決策日截止時間檢查過往法人快照。"""
from datetime import date, datetime, timedelta
from pathlib import Path
import sqlite3
import sys

from data_module.phase3c_backfill_runner import configured_candidate_db_path
from scripts.research.colab_shards import sessions
from scripts.research.v27_observed import read_day


def main() -> None:
    decision = date.fromisoformat(sys.argv[1])
    path = configured_candidate_db_path()
    if path is None:
        raise ValueError("candidate database not configured")
    calendar = [day for day in sessions(decision-timedelta(days=90), decision)
                if day not in {"2026-07-10", "2026-10-23"}]
    if len(calendar) < 20 or calendar[-1] != decision.isoformat():
        raise ValueError("incomplete calendar")
    cutoff = datetime.fromisoformat(decision.isoformat()+"T21:20:00+08:00")
    passing, missing, later, changed = [], [], [], []
    with sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        for day in calendar[-20:]:
            try:
                rows, receipt = read_day(db, day, cutoff, {"2330"})
                if "2330" not in rows:
                    raise ValueError("missing_symbol")
                passing.append(day)
                observed = datetime.fromisoformat(receipt["observed_at"]).astimezone(cutoff.tzinfo)
                if observed.date().isoformat() > day:
                    later.append(day)
                extended_cutoff = cutoff + timedelta(seconds=24, microseconds=603271)
                meta = db.execute("SELECT observed_at, observation_hash FROM phase3c_source_observations WHERE source='institutional' AND decision_date=?", (day,)).fetchall()
                eligible = [(datetime.fromisoformat(stamp), digest) for stamp, digest in meta
                            if datetime.fromisoformat(stamp) <= extended_cutoff]
                if eligible:
                    latest = max(stamp for stamp, _ in eligible)
                    chosen = [digest for stamp, digest in eligible if stamp == latest]
                    if len(chosen) != 1 or chosen[0] != receipt["hash"]:
                        changed.append(day)
            except (ValueError, KeyError, TypeError) as exc:
                missing.append((day, str(exc).split(":", 1)[0]))
    print({"decision": decision.isoformat(), "window": calendar[-20:], "verified": len(passing),
           "missing": missing, "later_captured_days": later, "changed_in_24_seconds": changed,
           "limitation": "只核台積電列鍵與快照收據，未核逐列特徵與行情"})


if __name__ == "__main__":
    main()
