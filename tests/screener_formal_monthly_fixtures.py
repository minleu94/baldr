"""隔離測試用正式當期及去年同期列。"""

from datetime import date
from decimal import Decimal
from pathlib import Path
import sqlite3


def seed_formal_yoy_rows(path: Path, current: object, comparator: object) -> None:
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE fundamental_monthly_revenues (stock_code TEXT, period TEXT, source_version TEXT, quality TEXT, available_date TEXT, revenue TEXT, source TEXT)")
        for role, observation in (("current", current), ("prior", comparator)):
            period = observation.period
            year, month = int(period[:4]), int(period[5:])
            available = date(year + int(month == 12), month % 12 + 1, 1).isoformat()
            version = ("fixture|snapshot=" + observation.raw_source_version
                       if role == "current" else "fixture-prior|snapshot=" + observation.raw_source_version)
            connection.execute("INSERT INTO fundamental_monthly_revenues VALUES (?, ?, ?, ?, ?, ?, ?)",
                               (observation.stock_code, period, version, "observed", available,
                                str(observation.revenue / Decimal(1000)), observation.source))
