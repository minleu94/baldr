"""盤前只補最近官方交易日尚缺的信用交易 candidate，不寫正式行情庫。"""
from __future__ import annotations

from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any, Callable
from uuid import uuid4
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_module.official_trading_calendar import OfficialTradingCalendar
from data_module.phase3c_backfill_runner import (
    APPLY_CONFIRM_TOKEN, configured_candidate_db_path, validate_candidate_working_copy_path,
)
from scripts.update_phase3c_candidates import update_phase3c_candidates_range

TAIPEI = ZoneInfo("Asia/Taipei")
TASK = "baldr-credit-candidate-preopen-retry"
EXPECTED_VERSIONS = frozenset({"twse-official-MI_MARGN", "tpex-official-margin_bal", "tpex-mainboard-margin-openapi.v1"})


def _candidate_period(db_path: Path, target: str) -> tuple[bool, str]:
    """已成功 checkpoint 且兩市場均有列時才視為完成。"""
    uri = db_path.resolve(strict=True).as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True, timeout=5) as connection:
        connection.execute("PRAGMA query_only=ON")
        connection.execute("BEGIN")
        rows = connection.execute(
            "SELECT source_version,COUNT(*) FROM credit_transactions WHERE decision_date=? GROUP BY source_version",
            (target,),
        ).fetchall()
        checkpoint = connection.execute(
            "SELECT status,row_count FROM phase3c_backfill_checkpoints WHERE source='credit' AND decision_date=?",
            (target,),
        ).fetchone()
        connection.rollback()
    counts = {str(version): int(count) for version, count in rows}
    total = sum(counts.values())
    ready = (
        counts.get("twse-official-MI_MARGN", 0) > 0
        and any(counts.get(name, 0) > 0 for name in ("tpex-official-margin_bal", "tpex-mainboard-margin-openapi.v1"))
        and not set(counts).difference(EXPECTED_VERSIONS)
        and checkpoint is not None and checkpoint[0] == "SUCCESS" and int(checkpoint[1]) == total
    )
    return ready, f"rows={total};checkpoint={checkpoint[0] if checkpoint else 'missing'}"


def _run_once(*, observed: datetime, data_root: Path, candidate_path: Path,
              calendar: Any, updater: Callable[..., dict[str, Any]]) -> dict[str, Any]:
    if observed.tzinfo is None or observed.utcoffset() is None:
        raise ValueError("觀測時間須帶時區")
    local = observed.astimezone(TAIPEI)
    records = calendar.get_recent_official_trading_days(
        local.date(), 1, include_reference=False, allow_online_probe=False,
    )
    if len(records) != 1 or records[0].get("is_trading_day") is not True:
        raise ValueError("無法確認前一官方交易日")
    target = str(records[0].get("date_str") or "")
    from datetime import date
    if date.fromisoformat(target) >= local.date():
        raise ValueError("目標交易日不是決策日之前")
    candidate = validate_candidate_working_copy_path(
        candidate_path, production_data_root=data_root,
        production_db_path=data_root / "sqlite/twstock.db",
    )
    if not candidate.is_file():
        raise ValueError("candidate DB 不存在")
    complete, reason = _candidate_period(candidate, target)
    base: dict[str, Any] = {"task": TASK, "observed_at": observed.isoformat(),
                            "target_session": target, "candidate_db": str(candidate),
                            "formal_db_written": False, "broker_execution": False,
                            "historical_pit": False}
    if complete:
        return {**base, "status": "already_current", "reason": reason, "network_attempted": False}
    result = updater(start_date=target, end_date=target, dry_run=False, db_path=str(candidate),
                     sources=("credit",), rate_limit_seconds=0, allow_online_calendar_probe=False,
                     include_latest_tdcc_snapshot=False, confirm_token=APPLY_CONFIRM_TOKEN,
                     calendar=calendar)
    summary = result.get("summary")
    summary_value = asdict(summary) if is_dataclass(summary) else summary
    verified, after_reason = _candidate_period(candidate, target)
    if result.get("success") is not True or not verified:
        return {**base, "status": "blocked", "reason": after_reason,
                "network_attempted": True, "summary": summary_value}
    return {**base, "status": "captured", "reason": after_reason,
            "network_attempted": True, "summary": summary_value}


def main() -> int:
    observed = datetime.now(timezone.utc)
    data_root = Path(os.environ.get("DATA_ROOT", "F:/Min/Python/Project/FA_Data")).expanduser().resolve()
    output = ROOT / "output/scheduled/credit_candidate_preopen_retry"
    output.mkdir(parents=True, exist_ok=True)
    try:
        candidate = configured_candidate_db_path()
        if candidate is None:
            raise ValueError("未設定 candidate DB")
        cache = ROOT / "output/paper_execution_eod_replay/calendar_cache"
        calendar = OfficialTradingCalendar(db_path=data_root / "sqlite/twstock.db",
                                           calendar_cache_path=cache, temporary_closure_path=cache)
        result = _run_once(observed=observed, data_root=data_root, candidate_path=candidate,
                           calendar=calendar, updater=update_phase3c_candidates_range)
    except Exception as error:  # noqa: BLE001 - 排程邊界保存實際失敗
        result = {"task": TASK, "observed_at": observed.isoformat(), "status": "blocked",
                  "reason": f"{type(error).__name__}:{error}", "formal_db_written": False,
                  "broker_execution": False, "historical_pit": False}
    result["completed_at"] = datetime.now(timezone.utc).isoformat()
    name = observed.strftime("%Y%m%dT%H%M%S%fZ") + "-" + uuid4().hex + ".json"
    body = (json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2, default=str) + "\n").encode("utf-8")
    with (output / name).open("xb") as stream:
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({"status": result["status"], "receipt": str(output / name)}, ensure_ascii=False))
    return 0 if result["status"] in {"captured", "already_current"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
