"""讀取每日排程推薦狀態中明確綁定的保存結果身份。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import json
from pathlib import Path
import re
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from app_module.recommendation.contracts import ExecutionStatus
from app_module.recommendation.persistence import ExecutionPersistenceError
from app_module.recommendation.queries import (
    RecommendationExecutionReadModel,
    _read_regular_file_no_follow,
)
from app_module.saved_recommendation_queries import (
    build_recommendation_execution_queries,
    canonical_scheduled_decision_date,
    execution_result_config,
)


_MAX_STATUS_BYTES = 1024 * 1024
_MAX_LOG_BYTES = 4096
_RESULT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_TASK_NAME = "baldr-recommendation-snapshot-daily"
_STATUS_DIRECTORY = Path("scheduled/recommendation_snapshot")
_LOG_SUFFIX = "_recommendation_snapshot.log"
_TAIPEI = ZoneInfo("Asia/Taipei")


@dataclass(frozen=True, slots=True)
class ScheduledRecommendationPointer:
    result_id: str
    decision_date: date
    recommendations_count: int


@dataclass(frozen=True, slots=True)
class DailyScheduledRecommendation:
    today: date
    latest_issue: str = ""
    diagnostic: str = ""
    pointer: ScheduledRecommendationPointer | None = None
    read_model: RecommendationExecutionReadModel | None = None


def _resolved_output_root(output_root: str | Path) -> Path:
    root = Path(output_root).expanduser()
    if not root.is_absolute():
        raise ValueError("推薦輸出根目錄必須是絕對路徑")
    try:
        return root.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ValueError("無法安全讀取每日推薦的輸出位置") from exc


def _read_status_bytes(path: Path, *, max_bytes: int) -> bytes:
    try:
        return _read_regular_file_no_follow(path, path.parent, max_bytes=max_bytes)
    except (OSError, RuntimeError) as exc:
        raise ValueError("無法安全讀取每日推薦狀態的一般檔案") from exc


def _read_latest_status(resolved_root: Path) -> Mapping[str, Any]:
    path = resolved_root / _STATUS_DIRECTORY / "latest_status.json"
    raw = _read_status_bytes(path, max_bytes=_MAX_STATUS_BYTES)
    try:
        payload: Any = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("每日推薦狀態不是有效 UTF-8 JSON") from exc
    if not isinstance(payload, Mapping):
        raise ValueError("每日推薦狀態格式錯誤")
    return payload


def _canonical_date(value: object) -> date | None:
    if type(value) is not str:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == value else None


def _pointer_from_status(
    resolved_root: Path, payload: Mapping[str, Any]
) -> ScheduledRecommendationPointer:
    if (
        payload.get("task") != _TASK_NAME
        or payload.get("status") != "passed"
        or payload.get("confirm") is not False
        or payload.get("writes_recommendation_result") is not True
        or payload.get("writes_evidence_db") is not False
        or payload.get("auto_trading") is not False
        or payload.get("lifecycle_action") is not False
    ):
        raise ValueError("每日推薦狀態未通過唯讀展示所需的安全條件")
    result_id = payload.get("result_id")
    count = payload.get("recommendations_count")
    if type(result_id) is not str or _RESULT_ID_PATTERN.fullmatch(result_id) is None:
        raise ValueError("每日推薦狀態缺少安全的精確 result_id")
    decision_date = _canonical_date(payload.get("decision_date"))
    if decision_date is None:
        raise ValueError("每日推薦狀態的 decision_date 缺失或無效")
    if type(count) is not int or count < 0:
        raise ValueError("每日推薦狀態的推薦筆數無效")
    payload_root = payload.get("output_root")
    payload_runs = payload.get("runs_dir")
    try:
        if (
            type(payload_root) is not str
            or Path(payload_root).resolve(strict=True) != resolved_root
            or type(payload_runs) is not str
            or Path(payload_runs).resolve(strict=True)
            != (resolved_root / "recommendation" / "runs").resolve(strict=True)
        ):
            raise ValueError("每日推薦狀態與目前保存根目錄不一致")
    except (OSError, RuntimeError) as exc:
        raise ValueError("每日推薦保存根目錄無法核對") from exc
    return ScheduledRecommendationPointer(result_id, decision_date, count)


def read_latest_scheduled_recommendation_pointer(
    output_root: str | Path,
) -> ScheduledRecommendationPointer:
    """讀取並驗證最新成功狀態的精確指標。"""

    root = _resolved_output_root(output_root)
    return _pointer_from_status(root, _read_latest_status(root))


def validate_scheduled_recommendation_readback(
    pointer: ScheduledRecommendationPointer,
    read_model: RecommendationExecutionReadModel | None,
    *,
    require_scheduled: bool = False,
) -> None:
    """核對原件、排程決策日及入選筆數。"""

    if read_model is None or read_model.result_id != pointer.result_id:
        raise ValueError("每日快照沒有同一筆保存結果")
    execution = read_model.execution
    legacy = read_model.legacy_result
    if (execution is not None
            and execution.result_id == pointer.result_id
            and execution.status is ExecutionStatus.COMPLETED
            and execution.decision is not None
            and read_model.integrity_basis == "canonical_payload_and_index_verified"):
        if execution_result_config(execution).get("scheduled_snapshot") is True:
            selected_date = _canonical_date(canonical_scheduled_decision_date(read_model))
        else:
            selected_date = None if require_scheduled else execution.context.as_of_date
        count = len(execution.items)
    elif (not require_scheduled and legacy is not None
          and legacy.result_id == pointer.result_id):
        selected_date = _canonical_date(legacy.run_context.get("as_of_date"))
        count = len(legacy.recommendations)
    else:
        raise ValueError("每日快照沒有可核對的保存結果")
    if selected_date != pointer.decision_date:
        raise ValueError("每日快照決策日期與保存結果不一致")
    if count != pointer.recommendations_count:
        raise ValueError("每日快照候選筆數與保存結果不一致")


def _passed_log_pointer(path: Path, today: date) -> ScheduledRecommendationPointer | None:
    if re.fullmatch(r"[0-9]{8}" + re.escape(_LOG_SUFFIX), path.name) is None:
        return None
    try:
        raw = _read_status_bytes(path, max_bytes=_MAX_LOG_BYTES).decode("utf-8")
        pairs = [line.split("=", 1) for line in raw.splitlines()]
        fields = dict(pairs)
    except (ValueError, UnicodeError):
        return None
    decision_date = _canonical_date(fields.get("decision_date"))
    result_id = fields.get("result_id", "")
    count = fields.get("recommendations_count", "")
    if (
        len(fields) != len(pairs)
        or decision_date is None
        or decision_date > today
        or decision_date.isoformat().replace("-", "") + _LOG_SUFFIX != path.name
        or fields.get("status") != "passed"
        or fields.get("exit_code") != "0"
        or any(fields.get(key) != "false" for key in (
            "writes_evidence_db", "auto_trading", "lifecycle_action"
        ))
        or _RESULT_ID_PATTERN.fullmatch(result_id) is None
        or re.fullmatch(r"[0-9]+", count) is None
    ):
        return None
    return ScheduledRecommendationPointer(result_id, decision_date, int(count))


def read_daily_scheduled_recommendation(
    output_root: str | Path, *, today: date | None = None
) -> DailyScheduledRecommendation:
    """優先讀最新排程原件，缺件時用較早的成功日誌與 canonical 原件交叉核對。"""

    today = today if today is not None else datetime.now(_TAIPEI).date()
    issue = "目前讀不到每日推薦排程狀態。"
    try:
        root = _resolved_output_root(output_root)
    except ValueError as exc:
        return DailyScheduledRecommendation(today, issue, str(exc))

    queries = build_recommendation_execution_queries(
        None, runs_dir=root / "recommendation" / "runs"
    )
    attempted_id = None
    try:
        payload = _read_latest_status(root)
        issue = "最新每日推薦未能通過讀取核對。"
        decision_date = _canonical_date(payload.get("decision_date"))
        if (payload.get("task") == _TASK_NAME and decision_date is not None
                and decision_date <= today and payload.get("status") in ("failed", "blocked")):
            issue = f"{decision_date.isoformat()} 的每日排程未能發布名單。"
            error = str(payload.get("error") or "")
            if ("natural_market_official_calendar_unverified" in error
                    or "recommendation_calendar_refresh" in error):
                issue += "官方交易日曆未通過核驗。"
            raise ValueError(error or str(payload.get("status")))

        pointer = _pointer_from_status(root, payload)
        if pointer.decision_date > today:
            raise ValueError("每日推薦排程決策日位於未來")
        attempted_id = pointer.result_id
        read_model = queries.get(pointer.result_id)
        validate_scheduled_recommendation_readback(pointer, read_model)
        return DailyScheduledRecommendation(today, pointer=pointer, read_model=read_model)
    except (OSError, ValueError, ExecutionPersistenceError) as exc:
        diagnostic = str(exc)

    status_directory = root / _STATUS_DIRECTORY
    try:
        if status_directory.resolve(strict=True) != status_directory:
            raise ValueError("每日推薦狀態目錄與設定位置不一致")
        paths = sorted(status_directory.glob(f"*{_LOG_SUFFIX}"), reverse=True)
    except (OSError, ValueError, RuntimeError):
        paths = []
    for path in paths:
        previous_pointer = _passed_log_pointer(path, today)
        if previous_pointer is None or previous_pointer.result_id == attempted_id:
            continue
        try:
            read_model = queries.get(previous_pointer.result_id)
            validate_scheduled_recommendation_readback(previous_pointer, read_model, require_scheduled=True)
        except (OSError, ValueError, ExecutionPersistenceError):
            continue
        return DailyScheduledRecommendation(today, issue, diagnostic, previous_pointer, read_model)

    return DailyScheduledRecommendation(today, issue, diagnostic)
