"""Trace one historical exploratory F22 value; read-only and no PIT promotion."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3

from ml_module.research_monthly_revenue import RevenueObservation, revenue_features

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "output/tasks/ml-arena-routing-100-20261118/data/v21_v25_pit_features/pit_f22_revenue_v2_announced_top300_2018_2026.json.gz"
PIN = "b2e2ab2e5261594b160857710f9838a6a1c8c574785cdb6003f55d248fcd05fd"
DB = Path("F:/Min/Python/Project/FA_Data/sqlite/twstock.db")


def main() -> None:
    raw = PATH.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("research bundle hash mismatch")
    bundle = json.loads(gzip.decompress(raw))
    day, symbol = "2018-01-02", "2330"
    item = bundle["by_day"][day][symbol]
    with sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        rows = db.execute("""SELECT period, announced_date, revenue, source_version, available_date
            FROM fundamental_monthly_revenues WHERE stock_code=? AND period BETWEEN ? AND ?
            AND quality='observed' AND announced_date IS NOT NULL ORDER BY period, announced_date, source_version""",
            (symbol, "2014-01", "2017-12")).fetchall()
    periods: dict[str, tuple[str, Decimal, str | None]] = {}
    for period, announced, revenue, _version, available in rows:
        if announced <= day and revenue is not None and Decimal(str(revenue)) > 0:
            # Match old generator's first-on-tie selection; do not interpret this as vintage proof.
            if period not in periods or announced > periods[period][0]:
                periods[period] = (announced, Decimal(str(revenue)), available)
    latest = max(periods)
    year, month = map(int, latest.split("-"))
    if (year, month) != (2017, 11):
        raise ValueError("unexpected latest period in fixed trace")
    def pm(y: int, m: int) -> str:
        if m == 0:
            y, m = y - 1, 12
        return f"{y:04d}-{m:02d}"
    keys = {"current": pm(year, month), "prior_year": pm(year-1, month),
            "prior_month": pm(year, month-1), "prior_month_year_ago": pm(year-1, month-1),
            "old_code_base": pm(year-2, month-1)}
    selected = {k: periods[v] for k, v in keys.items()}
    current_yoy = selected["current"][1] / selected["prior_year"][1] - 1
    correct = current_yoy - (selected["prior_month"][1] / selected["prior_month_year_ago"][1] - 1)
    old = current_yoy - (selected["prior_month_year_ago"][1] / selected["old_code_base"][1] - 1)
    observations = [RevenueObservation(period, Decimal(str(revenue)), date.fromisoformat(announced),
                    datetime.fromisoformat(available + "T23:59:59+08:00"), str(version))
                    for period, announced, revenue, version, available in rows
                    if available and version and announced <= day and revenue is not None and Decimal(str(revenue)) > 0]
    strict_2018 = revenue_features(observations, datetime.fromisoformat("2018-01-02T21:20:00+08:00"))
    known_2026 = revenue_features(observations, datetime.fromisoformat("2026-10-05T21:20:00+08:00"))
    print(json.dumps({"decision": day, "symbol": symbol, "periods": keys,
                      "source_available_dates": {k: v[2] for k, v in selected.items()},
                      "stored": item["values"]["revenue_yoy_acceleration"],
                      "old_formula": str(old), "prior_month_yoy_formula": str(correct),
                      "strict_2018_feature_count": len(strict_2018),
                      "recomputed_2026_as_of_2017_period_only": {k: str(v) for k, v in known_2026.items()},
                      "warning": "static snapshot; neither value proves historical PIT"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
