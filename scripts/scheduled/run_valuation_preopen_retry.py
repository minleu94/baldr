"""盤前補試前一交易日缺少的官方現況估值；保留真實取得時間。"""
from __future__ import annotations

from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import sys
from typing import Any, Callable
from uuid import uuid4
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_module.current_official_valuation import (
    CurrentOfficialValuationReadProvider,
    capture_current_official_valuation,
)
from data_module.official_trading_calendar import OfficialTradingCalendar

TAIPEI = ZoneInfo("Asia/Taipei")
TASK = "baldr-valuation-preopen-retry"


def _coverage(provider: Any, target: date) -> dict[str, str]:
    result = provider.read_current("2330", expected_market_date=target)
    rows = result.market_coverage
    values = {row.market: row.status for row in rows}
    if len(rows) != 2 or set(values) != {"twse", "tpex"}:
        raise ValueError("估值市場覆蓋結果不完整或重複")
    return values


def _run_once(*, observed: datetime, output_root: Path, calendar: Any,
              provider_factory: Callable[[], Any], capture: Callable[..., Any]) -> dict[str, Any]:
    if observed.tzinfo is None or observed.utcoffset() is None:
        raise ValueError("觀測時間須帶時區")
    today = observed.astimezone(TAIPEI).date()
    days = calendar.get_recent_official_trading_days(
        today, 1, include_reference=False, allow_online_probe=False,
    )
    if len(days) != 1 or days[0].get("is_trading_day") is not True:
        raise ValueError("無法確認前一官方交易日")
    target = date.fromisoformat(str(days[0].get("date_str") or ""))
    if target >= today:
        raise ValueError("目標交易日不是盤前日期之前")
    before = _coverage(provider_factory(), target)
    base: dict[str, Any] = {
        "task": TASK, "observed_at": observed.isoformat(),
        "target_session": target.isoformat(), "before": before,
        "formal_db_written": False, "historical_pit": False,
    }
    if all(status == "ready" for status in before.values()):
        return {**base, "status": "already_current", "network_attempted": False}
    if any(status not in {"ready", "missing", "stale"} for status in before.values()):
        return {**base, "status": "blocked", "reason": "valuation_coverage_invalid_or_out_of_sync", "network_attempted": False}
    run = capture(output_root)
    after = _coverage(provider_factory(), target)
    captured = (
        run.status == "captured" and len(run.markets) == 2
        and {row.market for row in run.markets} == {"twse", "tpex"}
        and all(row.status == "captured" and row.source_date == target for row in run.markets)
        and all(status == "ready" for status in after.values())
    )
    return {
        **base, "status": "captured" if captured else "blocked",
        "reason": None if captured else "capture_not_ready_for_target_session",
        "network_attempted": True, "after": after,
        "capture_run_id": run.run_id, "capture_receipt_path": str(run.receipt_path),
        "capture_receipt_sha256": run.receipt_sha256,
        "capture_completed_at": run.completed_at.isoformat(),
    }


def main() -> int:
    observed = datetime.now(timezone.utc)
    data_root = Path(os.environ.get("DATA_ROOT", "F:/Min/Python/Project/FA_Data")).expanduser().resolve()
    output_root = Path(os.environ.get("OUTPUT_ROOT", str(data_root / "output"))).expanduser().resolve()
    receipts = ROOT / "output/scheduled/valuation_preopen_retry"
    receipts.mkdir(parents=True, exist_ok=True)
    try:
        cache = ROOT / "output/paper_execution_eod_replay/calendar_cache"
        calendar = OfficialTradingCalendar(db_path=data_root / "sqlite/twstock.db",
                                           calendar_cache_path=cache, temporary_closure_path=cache)
        result = _run_once(
            observed=observed, output_root=output_root, calendar=calendar,
            provider_factory=lambda: CurrentOfficialValuationReadProvider(output_root),
            capture=capture_current_official_valuation,
        )
    except Exception as error:  # noqa: BLE001 - 排程邊界保留來源失敗
        result = {"task": TASK, "observed_at": observed.isoformat(), "status": "blocked",
                  "reason": f"{type(error).__name__}:{error}", "formal_db_written": False,
                  "historical_pit": False}
    result["completed_at"] = datetime.now(timezone.utc).isoformat()
    receipt = receipts / (observed.strftime("%Y%m%dT%H%M%S%fZ") + "-" + uuid4().hex + ".json")
    with receipt.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({"status": result["status"], "receipt": str(receipt)}, ensure_ascii=False))
    return 0 if result["status"] in {"captured", "already_current"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
