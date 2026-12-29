"""研究報告 context 身分與保存來源讀回驗證。"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import Mapping

from app_module.research_session import ResearchStockContextDTO
from app_module.stock_research_report_dtos import StockResearchReportDTO


def _context_identity(
    context: ResearchStockContextDTO | None,
    stock_code: str,
) -> tuple[str, ...]:
    fields = (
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
    outer_identity = tuple(
        str(getattr(context, field, "") or "").strip() if context is not None else ""
        for field in fields
    )
    rank_context = getattr(context, "rank_context", None) if context is not None else None
    rank_fields = (
        "rank_kind",
        "period",
        "direction",
        "rank_snapshot_id",
        "source_hash",
        "parent_snapshot_id",
        "parent_snapshot_hash",
        "decision_date",
        "selected_stock_code",
        "selected_rank",
        "comparison_date",
        "latest_date",
    )
    rank_identity = tuple(
        str(getattr(rank_context, field, "") or "")
        if rank_context is not None
        else ""
        for field in rank_fields
    )
    return (str(stock_code or "").strip(),) + outer_identity + rank_identity


def _context_with_saved_analysis_data_date(
    context: ResearchStockContextDTO | None,
    stock_code: str,
    report: StockResearchReportDTO,
) -> ResearchStockContextDTO | None:
    """只沿用同一已保存結果中可驗證的行情日，不推測或改寫來源身份。"""

    if context is None or str(context.data_date or "").strip():
        return context
    code = str(stock_code or "").strip()
    analysis = report.advice.saved_analysis
    if (
        not code
        or str(context.stock_code or "").strip() != code
        or str(report.stock_code or "").strip() != code
        or analysis is None
        or analysis.status not in {"saved", "not_in_result"}
        or str(analysis.stock_code or "").strip() != code
    ):
        return context

    context_result_id = str(context.result_id or "").strip()
    analysis_result_id = str(analysis.result_id or "").strip()
    if not context_result_id or analysis_result_id != context_result_id:
        return context

    raw_decision_date = str(context.decision_date or "")
    analysis_decision_date = str(analysis.decision_date or "")
    if not raw_decision_date or analysis_decision_date != raw_decision_date:
        return context
    try:
        decision_date = date.fromisoformat(raw_decision_date)
    except ValueError:
        return context
    if decision_date.isoformat() != raw_decision_date:
        return context

    raw_data_date = analysis.data_date
    if not isinstance(raw_data_date, str) or not raw_data_date:
        return context
    try:
        data_date = date.fromisoformat(raw_data_date)
    except ValueError:
        return context
    if data_date.isoformat() != raw_data_date or data_date > decision_date:
        return context

    return replace(context, data_date=raw_data_date)


def _daily_snapshot_readback_problem(
    context: ResearchStockContextDTO | None,
    report: StockResearchReportDTO,
) -> str:
    """確認個股報告仍讀回 context 指定的 manifest 與 cohort。"""

    if context is None:
        return "每日研究快照缺少來源 context"
    shared = report.shared_daily_features
    if not isinstance(shared, Mapping):
        return "報告沒有共用每日特徵讀回"
    if str(shared.get("projection_status") or "") == "failed":
        return str(shared.get("projection_error") or "每日特徵投影失敗")
    readback = shared.get("readback")
    if not isinstance(readback, Mapping):
        return "已發布 manifest 讀回缺件"
    if str(readback.get("mode") or "") != "verified_pinned_daily_market_research_snapshot":
        return "讀回模式不是已驗證研究快照"
    if str(readback.get("manifest_sha256") or "") != context.source_snapshot_hash:
        return "manifest SHA-256 與來源 context 不一致"
    if (
        str(readback.get("manifest_identity_sha256") or "")
        != context.source_snapshot_id
    ):
        return "manifest identity 與來源 context 不一致"
    if (
        str(readback.get("cohort_id") or "")
        != getattr(context, "daily_snapshot_cohort_id", "")
    ):
        return "cohort 與來源 context 不一致"
    expected_source_id = str(readback.get("source_snapshot_id") or "")
    if expected_source_id and expected_source_id != context.source_snapshot_id:
        return "讀回的 source snapshot identity 不一致"
    expected_source_hash = str(readback.get("source_snapshot_hash") or "")
    if expected_source_hash and expected_source_hash != context.source_snapshot_hash:
        return "讀回的 source snapshot hash 不一致"
    payload_code = str(shared.get("stock_code") or "").strip()
    readback_code = str(readback.get("stock_code") or "").strip()
    if readback_code and readback_code != str(context.stock_code or "").strip():
        return "讀回股票代碼與目前研究股票不一致"
    if payload_code and payload_code != str(context.stock_code or "").strip():
        return "快照股票代碼與目前研究股票不一致"
    expected_keys = tuple(
        key.strip()
        for key in str(getattr(context, "daily_snapshot_condition_keys", "")).split(",")
        if key.strip()
    )
    expected_mode = str(getattr(context, "daily_snapshot_combine_mode", "") or "")
    evaluation = readback.get("filter_evaluation")
    if not isinstance(evaluation, Mapping):
        return "context 指定的整體條件讀回缺件"
    actual_keys = tuple(str(key) for key in evaluation.get("condition_keys", ()) or ())
    if actual_keys != expected_keys:
        return "整體條件 keys 與來源 context 不一致"
    if str(evaluation.get("combine_mode") or "") != expected_mode:
        return "整體條件 AND／OR 與來源 context 不一致"
    return ""
