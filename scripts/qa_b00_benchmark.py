"""以隔離快照量測 B00 的公開後端入口。"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import time
from zoneinfo import ZoneInfo
from collections import defaultdict
from contextlib import ExitStack
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--freeze-overview", action="store_true")
    args = parser.parse_args()
    isolated = args.root.resolve()
    os.environ["DATA_ROOT"] = str(isolated)
    os.environ["OUTPUT_ROOT"] = str(isolated / "output")
    from data_module.config import TWStockConfig
    from app_module.stock_research_report_service import StockResearchReportReadService
    from app_module.update_service import UpdateService

    config = TWStockConfig(data_root=isolated, output_root=isolated / "output")
    config.use_sqlite = True
    clock = lambda: datetime(2026, 12, 4, 22, 0, tzinfo=ZoneInfo("Asia/Taipei"))
    report = StockResearchReportReadService(config, clock=clock)
    update = UpdateService(config)
    timings = defaultdict(list)
    if args.profile:
        for instance, names in (
            (report, ("_query", "_read_prices", "_read_technical", "_read_technical_history",
                      "_read_fundamentals", "_read_flows", "_read_market_ownership",
                      "_read_events", "_read_outcomes", "_read_market_status", "_read_position",
                      "_read_advice", "_read_ml")),
            (update, ("_status_from_sqlite", "_broker_status_from_sqlite",
                      "_technical_status_from_sqlite", "_monthly_revenue_status_from_sqlite")),
        ):
            for name in names:
                original = getattr(instance, name)

                def measured(*values, _original=original, _name=name, **kwargs):
                    start = time.perf_counter_ns()
                    try:
                        return _original(*values, **kwargs)
                    finally:
                        timings[_name].append((time.perf_counter_ns() - start) / 1e6)

                setattr(instance, name, measured)
    output = []
    for code in ("2330", "6488", "999999"):
        for index in range(args.samples + 1):
            start = time.perf_counter_ns()
            result = report.read_report(code, price_limit=190,
                                        include_saved_source_options=False,
                                        include_current_ownership=False)
            output.append({"operation": "report", "code": code, "sample": index,
                           "elapsed_ms": (time.perf_counter_ns() - start) / 1e6,
                           "price_points": len(result.price_points),
                           "sections": len(result.sections)})
    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            instant = clock()
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    with ExitStack() as stack:
        if args.freeze_overview:
            stack.enter_context(patch("app_module.update_service.datetime", FrozenDateTime))
            stack.enter_context(patch("app_module.paper_portfolio_time.taiwan_market_today",
                                      return_value=clock().date()))
        for index in range(args.samples + 1):
            start = time.perf_counter_ns()
            result = update.check_data_overview()
            output.append({"operation": "overview", "sample": index,
                           "elapsed_ms": (time.perf_counter_ns() - start) / 1e6,
                           "keys": sorted(result)})
    print(json.dumps({"clock": clock().isoformat(), "data_root": str(isolated),
                      "overview_clock_frozen": args.freeze_overview,
                      "samples": output, "inclusive_timings_ms": timings}, ensure_ascii=False))


if __name__ == "__main__":
    main()
