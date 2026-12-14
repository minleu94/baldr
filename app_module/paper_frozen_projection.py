"""排程匯出與 Forward 讀回共用的 Paper 凍結投影。"""

from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from app_module.recommendation.contracts import RecommendationExecution

TASK_NAME = "baldr-recommendation-snapshot-daily"
TAIPEI = ZoneInfo("Asia/Taipei")
PAPER_FROZEN_SCHEMA_VERSION = "paper-frozen-recommendation.v1"
PAPER_FROZEN_PURPOSE = "paper-next-session-research-source"
PAPER_FROZEN_PORTFOLIO_ID = "paper-main"
PAPER_FROZEN_SAFETY_FIELDS = (
    "confirm",
    "writes_evidence_db",
    "auto_trading",
    "lifecycle_action",
)


def _canonical_json(value: Mapping[str, Any]) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _canonical_json_sha256(value: Mapping[str, Any]) -> str:
    return "sha256:" + hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _load_json_object(value: str, field_name: str) -> dict[str, Any]:
    payload = json.loads(value)
    if not isinstance(payload, Mapping):
        raise ValueError(f"{field_name} 必須是 JSON object")
    return dict(payload)


def _required_identity_text(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"scheduled 同次 execution 缺少 {field_name}")
    return value


def _aware_source_clock(value: object, field_name: str) -> datetime:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError(f"{field_name}_missing_or_naive")
    return value


def _paper_decimal_text(value: object, field_name: str) -> str:
    if type(value) is Decimal:
        if not value.is_finite():
            raise ValueError(f"paper_frozen_{field_name}_not_finite")
        return str(value)
    if type(value) is int:
        return str(value)
    raise ValueError(f"paper_frozen_{field_name}_missing_or_untyped")


def project_paper_frozen_source(
    execution: RecommendationExecution, *, source_artifact_hash: str,
    source_payload_hash: str, artifact_location: str, schema_version: str,
    schema_revision: int, exported_at: datetime, calendar_identity: Mapping[str, Any],
) -> dict[str, Any]:
    result_id = execution.result_id
    if execution.decision is None:
        raise ValueError("paper_frozen_source_decision_missing")
    context = execution.context
    source_created_at = _aware_source_clock(context.created_at, "source_created_at")
    decision_at = _aware_source_clock(context.decision_at, "source_decision_at")
    available_at = _aware_source_clock(context.available_at, "source_available_at")
    observed_at = _aware_source_clock(exported_at, "paper_frozen_exported_at")
    if source_created_at > observed_at:
        raise ValueError("paper_frozen_source_created_after_export_observation")
    if available_at > observed_at:
        raise ValueError("paper_frozen_source_available_after_export_observation")
    if available_at > decision_at:
        raise ValueError("paper_frozen_source_available_after_decision")
    if decision_at > observed_at:
        raise ValueError("paper_frozen_source_decision_after_export_observation")

    result_config_snapshot = context.result_config_snapshot
    if result_config_snapshot is None:
        raise ValueError("paper_frozen_source_result_config_missing")
    result_config = _load_json_object(
        result_config_snapshot.raw_result_config_json,
        "paper_frozen_source_result_config",
    )
    if _canonical_json_sha256(result_config) != result_config_snapshot.config_sha256:
        raise ValueError("paper_frozen_source_result_config_hash_mismatch")
    if result_config.get("scheduled_snapshot") is not True:
        raise ValueError("paper_frozen_source_not_scheduled_snapshot")
    if result_config.get("research_only") is not True:
        raise ValueError("paper_frozen_source_not_research_only")
    safety_boundary = result_config.get("safety_boundary")
    if not isinstance(safety_boundary, Mapping) or any(
        safety_boundary.get(field_name) is not False
        for field_name in PAPER_FROZEN_SAFETY_FIELDS
    ):
        raise ValueError("paper_frozen_source_safety_boundary_invalid")

    decision_date_value = result_config.get("decision_date")
    if not isinstance(decision_date_value, str):
        raise ValueError("paper_frozen_source_decision_date_missing")
    try:
        decision_date = date.fromisoformat(decision_date_value)
    except ValueError as exc:
        raise ValueError("paper_frozen_source_decision_date_invalid") from exc
    if decision_date.isoformat() != decision_date_value:
        raise ValueError("paper_frozen_source_decision_date_not_canonical")
    if (
        decision_at.astimezone(TAIPEI).date() != decision_date
        or observed_at.astimezone(TAIPEI).date() != decision_date
    ):
        raise ValueError("paper_frozen_source_taipei_natural_date_mismatch")

    as_of_date = context.as_of_date
    if type(as_of_date) is not date:
        raise ValueError("paper_frozen_source_as_of_date_missing")
    if as_of_date > decision_date:
        raise ValueError("paper_frozen_source_as_of_date_after_decision_date")
    top_n = result_config.get("top_n")
    if type(top_n) is not int or top_n <= 0:
        raise ValueError("paper_frozen_source_top_n_invalid")
    profile_id = result_config.get("profile_id")
    if not isinstance(profile_id, str) or not profile_id.strip():
        raise ValueError("paper_frozen_source_profile_id_missing")

    items = execution.decision.items
    if not items:
        raise ValueError("paper_frozen_source_has_no_recommendation_rows")
    rows: list[dict[str, Any]] = []
    seen_symbols: set[str] = set()
    for item in items:
        symbol = _required_identity_text(item.stock_code, "recommendation_stock_code")
        if (
            not symbol.isdigit()
            or not 2 <= len(symbol) <= 6
            or symbol in seen_symbols
        ):
            raise ValueError("paper_frozen_source_stock_code_invalid_or_duplicated")
        seen_symbols.add(symbol)
        eligible_date = item.eligible_universe_date
        if type(eligible_date) is not date or eligible_date != decision_date:
            raise ValueError("paper_frozen_source_eligible_date_mismatch")
        score_text = _paper_decimal_text(item.rule_score, "rule_score")
        score = Decimal(score_text)
        if score < 0 or score > 100:
            raise ValueError("paper_frozen_source_rule_score_outside_0_100")
        close_price_text = _paper_decimal_text(item.close_price, "close_price")
        if Decimal(close_price_text) <= 0:
            raise ValueError("paper_frozen_source_close_price_not_positive")
        for optional_text, field_name in (
            (item.stock_name, "stock_name"),
            (item.industry, "industry"),
        ):
            if optional_text is not None and not isinstance(optional_text, str):
                raise ValueError(f"paper_frozen_source_{field_name}_invalid")
        rows.append(
            {
                "證券代號": symbol,
                "證券名稱": item.stock_name or symbol,
                "產業": item.industry or "",
                "總分": score_text,
                "收盤價": close_price_text,
                "eligible_universe_date": eligible_date.isoformat(),
            }
        )

    artifact_relative_path = f"execution_artifacts/{artifact_location}"
    if not isinstance(schema_version, str) or not schema_version.strip():
        raise ValueError("paper_frozen_source_schema_version_missing")
    if type(schema_revision) is not int or schema_revision <= 0:
        raise ValueError("paper_frozen_source_schema_revision_invalid")
    return {
        "schema_version": PAPER_FROZEN_SCHEMA_VERSION,
        "purpose": PAPER_FROZEN_PURPOSE,
        "result_id": result_id,
        # Paper 的 created_at 是凍結決策時鐘；保留 canonical decision_at 原值。
        "created_at": decision_at.isoformat(),
        "decision_at": decision_at.isoformat(),
        "available_at": available_at.isoformat(),
        "decision_date": decision_date.isoformat(),
        "data_as_of_date": as_of_date.isoformat(),
        "source_created_at": source_created_at.isoformat(),
        "exported_at": observed_at.isoformat(),
        "config": {
            "research_only": True,
            "portfolio_id": PAPER_FROZEN_PORTFOLIO_ID,
            "profile_id": profile_id,
            "decision_date": decision_date.isoformat(),
            "top_n": top_n,
            "formal_credit": False,
            "safety_boundary": {field: False for field in PAPER_FROZEN_SAFETY_FIELDS},
        },
        "recommendations": rows,
        "source": {
            "task": TASK_NAME,
            "result_id": result_id,
            "status": execution.status.value,
            "artifact_path": artifact_relative_path,
            "artifact_sha256": source_artifact_hash,
            "canonical_payload_hash": source_payload_hash,
            "schema_version": schema_version,
            "schema_revision": schema_revision,
            "source_created_at": source_created_at.isoformat(),
            "decision_at": decision_at.isoformat(),
            "available_at": available_at.isoformat(),
            "data_as_of_date": as_of_date.isoformat(),
        },
        "calendar": dict(calendar_identity),
        "provenance": {
            "producer": "run_scheduled_recommendation_snapshot",
            "contract": "canonical_execution_to_paper_frozen_source.v1",
            "source_result_id": result_id,
            "source_artifact_path": artifact_relative_path,
            "source_artifact_sha256": source_artifact_hash,
            "source_canonical_payload_hash": source_payload_hash,
            "source_created_at": source_created_at.isoformat(),
            "source_available_at": available_at.isoformat(),
            "export_observation": "current_scheduled_clock",
            "official_annual_calendar": dict(calendar_identity),
            "research_only": True,
            "formal_credit": False,
        },
    }
