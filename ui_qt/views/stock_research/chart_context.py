"""個股研究報告的來源身分與時間截點。"""

from __future__ import annotations

import inspect
from datetime import date, datetime
from zoneinfo import ZoneInfo

from app_module.research_session import ResearchStockContextDTO
from app_module.stock_research_report_dtos import StockResearchReportDTO


_STOCK_CHART_SOURCE_CONTEXT_FIELDS = (
    "decision_date",
    "data_date",
    "result_id",
    "identity_status",
    "source_snapshot_id",
    "source_snapshot_hash",
    "profile_id",
    "profile_version",
    "source_id",
    "source_version",
    "mapping_source_id",
    "mapping_version",
    "mapping_observed_date",
    "source_kind",
    "source_workspace",
    "ml_scope_mode",
    "daily_snapshot_root",
    "daily_snapshot_cohort_id",
    "daily_snapshot_condition_keys",
    "daily_snapshot_combine_mode",
)


def _stock_chart_expected_source_context(
    context: ResearchStockContextDTO | None,
) -> dict[str, str] | None:
    if context is None:
        return None
    expected = {
        field: value
        for field in _STOCK_CHART_SOURCE_CONTEXT_FIELDS
        if (value := str(getattr(context, field, "") or "").strip())
    }
    return expected or None


def _stock_chart_requested_cutoff(
    context: ResearchStockContextDTO | None,
) -> str | None:
    if context is None:
        return None
    current_scope = (
        context.ml_scope_mode == "current_stock_research"
        and context.source_kind != "daily_market_research_snapshot"
    )
    if current_scope:
        return None
    return str(context.decision_date or "").strip() or None


def _current_h20_observation_allows(
    evidence: object,
    report: StockResearchReportDTO,
    context: ResearchStockContextDTO | None,
    *,
    now: datetime,
) -> bool:
    """當下預測沿原觀測時鐘；行情日期不替代模型決策日。"""
    from app_module.recommendation.personal_h20_product_evidence import PersonalH20ProductEvidence

    if not isinstance(evidence, PersonalH20ProductEvidence) or evidence.status != "available":
        return False
    if context is None or context.stock_code != report.stock_code or evidence.stock_code != report.stock_code:
        return False
    if not (
        context.source_kind == "explicit_latest_stock_research"
        or (context.ml_scope_mode == "current_stock_research"
            and context.source_kind != "daily_market_research_snapshot")
    ):
        return False
    try:
        observed = datetime.fromisoformat(evidence.observed_at or "")
        decision = date.fromisoformat(evidence.decision_date or "")
        source = date.fromisoformat(evidence.source_date or "")
        feature = date.fromisoformat(evidence.feature_date or "")
        price_date = max(point.data_date for point in report.price_points if point.data_date)
        return (
            observed.tzinfo is not None and observed.utcoffset() is not None
            and now.tzinfo is not None and now.utcoffset() is not None
            and observed <= now
            and observed.astimezone(ZoneInfo("Asia/Taipei")).date() == decision
            and decision <= now.astimezone(ZoneInfo("Asia/Taipei")).date()
            and source.isoformat() == price_date and source <= decision and feature < decision
        )
    except (ValueError, TypeError):
        return False


def _stock_chart_cutoff_date(
    report: StockResearchReportDTO,
    context: ResearchStockContextDTO | None,
) -> str | None:
    if context is not None:
        current_scope = (
            context.ml_scope_mode == "current_stock_research"
            and context.source_kind != "daily_market_research_snapshot"
        )
        if not current_scope:
            pinned_date = str(context.decision_date or "").strip()
            if pinned_date:
                return pinned_date
    return str(report.as_of or "").strip() or None


def _read_report_with_context_cutoff(
    service: object,
    stock_code: str,
    *,
    context: ResearchStockContextDTO | None,
    cancel_callback: object = None,
) -> StockResearchReportDTO:
    """將下鑽 context 的決策日傳入報告查詢；壞日期不回退到今天。"""

    read_report = getattr(service, "read_report")
    kwargs: dict[str, object] = {
        "context": context,
        "cancel_callback": cancel_callback,
    }
    raw_date = context.decision_date.strip() if context is not None else ""
    pinned_daily_snapshot = bool(
        context is not None
        and context.source_kind == "daily_market_research_snapshot"
    )
    current_ml_scope = bool(
        context is not None
        and context.ml_scope_mode == "current_stock_research"
        and not pinned_daily_snapshot
    )
    parameters = inspect.signature(read_report).parameters.values()
    accepts_cutoff = any(
        parameter.name == "as_of_date"
        or parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    )
    accepts_deferred_sources = any(
        parameter.name == "include_saved_source_options"
        or parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    )
    if accepts_deferred_sources:
        kwargs["include_saved_source_options"] = False
    if any(p.name == "price_limit" or p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters):
        kwargs["price_limit"] = 190
    if any(p.name == "include_current_ownership" or p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters):
        kwargs["include_current_ownership"] = False
    if current_ml_scope:
        if not accepts_cutoff:
            raise TypeError("研究報告 service 不接受明確的當下觀測 cutoff")
        # 明確以 service 的當下時鐘為報告查詢日，不沿用 saved Advice 的歷史決策日。
        kwargs["as_of_date"] = None
        return read_report(stock_code, **kwargs)
    if pinned_daily_snapshot and not raw_date:
        raise ValueError("每日研究快照 context 缺少決策日期，不能改查當下或最新行情")
    if raw_date:
        try:
            cutoff = date.fromisoformat(raw_date)
        except ValueError as exc:
            raise ValueError("研究 context 決策日必須是 YYYY-MM-DD") from exc
        if cutoff.isoformat() != raw_date:
            raise ValueError("研究 context 決策日必須是 YYYY-MM-DD")
        if not accepts_cutoff:
            raise TypeError("研究報告 service 不接受 context 決策日 cutoff")
        kwargs["as_of_date"] = raw_date
    return read_report(stock_code, **kwargs)
