from __future__ import annotations

import os
import sys
from dataclasses import replace
from datetime import date, datetime

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app_module.workbench_dtos import (
    WorkbenchAccessBoundary,
    WorkbenchDashboardDTO,
    WorkbenchDailyEvidence,
    WorkbenchEvidenceWindow,
    WorkbenchLearningReceipt,
)
from app_module.research_session import ResearchStockContextDTO
from ui_qt.views.workbench_view import UnifiedDecisionWorkbenchView


def _app() -> QApplication:
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication(sys.argv)
    return instance


def _dashboard() -> WorkbenchDashboardDTO:
    daily = WorkbenchDailyEvidence(
        status="waiting_for_time",
        decision_date="2026-09-14",
        data_as_of_date="2026-09-14",
        headline="2026-09-14：市場可讀；今日 1 檔研究候選。",
        next_action="等待下一個官方交易日的可見價格觀測。",
        market_summary="市場：趨勢追蹤｜資料日 2026-09-14｜品質 degraded",
        industry_summary="產業：領先 金融｜落後 電子｜品質 observed",
        stock_summary="個股研究候選：1528 恩德",
        watchlist_summary="觀察清單：觸發 0 檔｜品質 observed",
        portfolio_summary="持倉：警示 1 檔（2330）｜品質 estimated",
        candidate_symbols=("1528",),
        candidate_count=1,
        candidate_status="candidate_degraded",
        candidate_result_id="scheduled-rec-1",
        candidate_source_id="scheduled-rec-1",
        candidate_source_snapshot_id="snapshot-1",
        candidate_data_date="2026-09-14",
        candidate_quality="degraded",
        candidate_requested_count=120,
        candidate_degraded_count=2,
        candidate_missing_count=1,
        candidate_reasons=("1528 恩德｜產業 電機機械｜理由 圖形模式分數+",),
        candidate_exclusion_summaries=(
            "篩選缺資料：197 筆／197 檔；品質 missing 197；理由碼 source_data_missing 197。",
        ),
        candidate_identity=("cohort_hash=sha256:cohort-1",),
        evidence_event_type="recommendation_included",
        evidence_scope_start="2026-09-10",
        evidence_scope_end="2026-09-14",
        evidence_event_count=1,
        evidence_daily_event_count=1,
        evidence_skipped_incomplete_identity=2,
        evidence_event_ids=("evt-complete",),
        evidence_source_snapshot_ids=("scheduled-rec-1",),
        outcome_total=4,
        outcome_pending=4,
        outcome_windows=(5, 10, 20, 60),
        evidence_windows=(
            WorkbenchEvidenceWindow(window_days=5, total=1, pending=1),
            WorkbenchEvidenceWindow(window_days=10, total=1, pending=1),
            WorkbenchEvidenceWindow(window_days=20, total=1, pending=1),
            WorkbenchEvidenceWindow(window_days=60, total=1, pending=1),
        ),
        learning=WorkbenchLearningReceipt(
            schema_version="daily-recommendation-learning-cli-result.v3",
            status="completed",
            decision_date="2026-09-14",
            checked_at="2026-09-14T20:47:26+08:00",
            decision="retain_current",
            decision_reason="natural_forward_evidence_receipt_missing",
            candidate_id="candidate-1",
            candidate_status="challenger_candidate",
            active_pointer_status="rule_only",
            natural_matured_sample_count=0,
            candidate_natural_matured_sample_count=0,
            active_natural_matured_sample_count=0,
            decision_receipt_id="decision-1",
            decision_receipt_hash="sha256:receipt-1",
        ),
        source_trace=(
            "recommendation_snapshot.result_id=scheduled-rec-1",
            "evidence_event[evt-complete].event_hash=sha256:event-1",
        ),
    )
    return WorkbenchDashboardDTO(
        as_of_date=date(2026, 9, 14),
        generated_at=datetime(2026, 9, 14, 12, 0, 0),
        source_mode="read_only_sources",
        access_boundary=WorkbenchAccessBoundary(),
        status_strip=(),
        review_items=(),
        evidence_summary=(),
        market_context={"source_status": "ready"},
        portfolio_watchlist_summary={},
        daily_checklist=(),
        daily_evidence=daily,
    )


def test_daily_candidate_opens_direct_stock_research_context_without_watchlist_membership() -> None:
    _app()
    contexts: list[ResearchStockContextDTO] = []
    watchlist_calls: list[str] = []
    view = UnifiedDecisionWorkbenchView(
        dashboard=_dashboard(),
        auto_refresh=False,
        navigate_to_stock_research_callback=lambda context: contexts.append(context),
        navigate_to_watchlist_callback=lambda: watchlist_calls.append("watchlist"),
    )

    assert view.daily_candidate_button.isEnabled() is True
    assert view.daily_candidate_button.text() == "開啟 1528 個股研究報告"
    view.daily_candidate_button.click()

    assert len(contexts) == 1
    context = contexts[0]
    assert context.stock_code == "1528"
    assert context.decision_date == "2026-09-14"
    assert context.data_date == "2026-09-14"
    assert context.result_id == "scheduled-rec-1"
    assert context.source_id == "scheduled-rec-1"
    assert context.source_workspace == "workbench"

    assert view.workflow_collapsible.is_collapsed() is True
    assert "直接開啟" in view.workflow_path_note.text()

    view.daily_watchlist_button.click()
    assert watchlist_calls == ["watchlist"]


def test_candidate_without_its_own_data_date_cannot_borrow_workbench_or_decision_date() -> None:
    _app()
    contexts: list[ResearchStockContextDTO] = []
    daily = _dashboard().daily_evidence
    assert daily is not None
    missing_candidate_date = replace(daily, candidate_data_date=None)
    view = UnifiedDecisionWorkbenchView(
        dashboard=replace(_dashboard(), daily_evidence=missing_candidate_date),
        auto_refresh=False,
        navigate_to_stock_research_callback=lambda context: contexts.append(context),
    )

    assert view.daily_candidate_detail_label.text().startswith("候選資料日：未提供")
    assert "候選資料日期未提供" in view.daily_candidate_detail_label.text()
    assert "資料日期未提供" in view.daily_candidate_card.value_label.text()
    assert view.daily_candidate_button.isEnabled() is False
    assert view._open_daily_candidate_research() is False
    assert contexts == []
    view.close()


def test_daily_journey_details_are_collapsed_until_requested_and_evidence_tab_is_reachable() -> None:
    _app()
    view = UnifiedDecisionWorkbenchView(dashboard=_dashboard(), auto_refresh=False)

    assert view.daily_journey_section_title.text() == "最近保存的市場判讀"
    assert view.home_diagnostics_panel.is_collapsed()
    assert view.daily_journey_details_panel.is_collapsed()
    view.home_diagnostics_panel.set_collapsed(False)
    view.daily_journey_details_panel.set_collapsed(False)
    assert not view.daily_detail_button.isHidden()
    assert "研究追蹤（非市場結論）" in view.daily_conclusion_label.text()
    assert view.daily_trace_label.isHidden() is True
    assert view.daily_metrics_layout.count() == 4
    assert "observed" not in view.daily_industry_card.value_label.text()
    assert "估算資料" in view.daily_portfolio_card.value_label.text()
    assert "observed" in view.daily_industry_card.toolTip()
    assert "estimated" in view.daily_portfolio_card.toolTip()
    assert "保存的快照，不是即時帳本" in view.daily_portfolio_card.toolTip()
    assert "machine" not in view.priority_banner.text().lower()
    assert "DTO" not in view.priority_banner.text()
    assert "gate" not in view.priority_banner.text().lower()
    assert "WorkbenchDashboardDTO" in view.priority_banner.toolTip()
    assert "每週" not in view.summary_detail_labels["waiting"].text()
    assert "weekly history" in view.summary_blocks["waiting"].toolTip()
    assert "Action 機器證據" in view.summary_blocks["action"].toolTip()
    assert "sha256:event-1" not in view.daily_candidate_detail_label.text()
    assert "scheduled-rec-1" not in view.daily_candidate_detail_label.text()
    assert "candidate_degraded" not in view.daily_candidate_detail_label.text()
    assert "候選資料日：2026-09-14" in view.daily_candidate_detail_label.text()
    assert "來源品質：" in view.daily_candidate_detail_label.text()
    assert "來源識別：已提供" in view.daily_candidate_detail_label.text()
    assert "要求檔數" not in view.daily_candidate_detail_label.text()
    assert "全市場分母" not in view.daily_candidate_detail_label.text()
    assert "主要下一步：" in view.daily_journey_label.text()
    assert "後續證據：" in view.daily_journey_status_cards["evidence"][1].text()
    assert "學習狀態：" in view.daily_journey_status_cards["learning"][1].text()
    assert "目前沒有額外研究限制" in view.daily_journey_status_cards["fallback"][1].text()
    assert "合格事件 1 件" not in view.daily_journey_label.text()
    assert "事件：" not in view.daily_journey_label.text()
    assert "recommendation_included" not in view.daily_journey_label.text()
    assert "active pointer" not in view.daily_journey_label.text()
    view.daily_detail_button.click()
    assert view.daily_trace_label.isHidden() is False
    assert view.daily_detail_button.isChecked()
    assert view.daily_detail_button.text() == "收合來源／範圍／排除"
    assert "sha256:event-1" not in view.daily_trace_label.text()
    assert "border-left" in view.daily_trace_label.text()
    assert "候選來源與範圍" in view.daily_trace_label.text()
    assert "來源 ID：scheduled-rec-1" in view.daily_trace_label.text()
    assert "要求檔數：120｜降級檔數：2｜缺漏檔數：1" in view.daily_trace_label.text()
    assert "全市場分母：未提供" in view.daily_trace_label.text()
    assert "篩選缺資料：197 筆／197 檔" in view.daily_trace_label.text()
    assert "品質 missing 197" in view.daily_trace_label.text()
    advanced_trace = view.daily_trace_advanced_text.text()
    assert "sha256:event-1" in advanced_trace
    assert "自然成熟樣本：回執 0；候選 0；啟用版本 0" in advanced_trace
    view.daily_detail_button.click()
    assert view.daily_trace_label.isHidden() is True
    assert not view.daily_detail_button.isChecked()
    assert view.daily_detail_button.text() == "展開來源／範圍／排除"
    assert view.daily_detail_button.arrowType() == Qt.ArrowType.RightArrow

    view.daily_detail_button.click()
    view._render_daily_investment_journey(_dashboard().daily_evidence)
    assert not view.daily_detail_button.isChecked()
    assert view.daily_detail_button.text() == "展開來源／範圍／排除"
    assert view.daily_trace_label.isHidden() is True

    view.daily_evidence_button.click()
    assert view.subtabs.currentWidget() is view.research_console_view
    assert view.subtabs.tabText(view.subtabs.currentIndex()) == "研究證據"


def test_home_market_summary_keeps_shared_identity_compact_and_traceable() -> None:
    _app()
    base = _dashboard()
    assert base.daily_evidence is not None
    daily = replace(
        base.daily_evidence,
        decision_snapshot_id="dds_shared_123",
        decision_snapshot_hash="sha256:shared",
        decision_snapshot_created_at="2026-09-14T13:30:00+08:00",
        shared_decision_headline="市場條件尚未確認，維持觀察。",
    )
    view = UnifiedDecisionWorkbenchView(
        dashboard=replace(base, daily_evidence=daily), auto_refresh=False
    )

    assert "市場條件尚未確認，維持觀察。" in view.guided_conclusion_label.text()
    assert "dds_shared_123" in view.guided_date_label.text()
    assert "dds_shared_123" not in view.daily_state_label.text()
    assert "與每日決策共用保存版" in view.daily_state_label.text()
    assert "保存時間 2026-09-14 13:30" in view.daily_state_label.text()
    assert "保存快照 ID：dds_shared_123" in view.daily_trace_advanced_text.text()
    assert "保存快照雜湊：sha256:shared" in view.daily_trace_advanced_text.text()
    assert view.daily_trace_advanced_panel.is_collapsed()
    view.close()


def test_home_does_not_promote_daily_evidence_without_shared_identity() -> None:
    _app()
    view = UnifiedDecisionWorkbenchView(dashboard=_dashboard(), auto_refresh=False)

    assert "目前沒有共用保存決策" in view.guided_conclusion_label.text()
    assert "市場可讀；今日 1 檔研究候選" not in view.guided_conclusion_label.text()
    assert "研究追蹤（非市場結論）" in view.daily_conclusion_label.text()
    view.close()


def test_daily_candidate_disclosure_remains_visible_for_empty_candidate_result() -> None:
    _app()
    daily = _dashboard().daily_evidence
    assert daily is not None
    empty_daily = WorkbenchDailyEvidence(
        status=daily.status,
        decision_date=daily.decision_date,
        data_as_of_date=daily.data_as_of_date,
        headline="沒有候選列",
        next_action=daily.next_action,
        market_summary=daily.market_summary,
        industry_summary=daily.industry_summary,
        stock_summary="",
        watchlist_summary=daily.watchlist_summary,
        portfolio_summary=daily.portfolio_summary,
        candidate_count=0,
        candidate_status="missing",
        candidate_quality="missing",
    )
    view = UnifiedDecisionWorkbenchView(
        dashboard=replace(_dashboard(), daily_evidence=empty_daily),
        auto_refresh=False,
    )

    disclosure = view.daily_candidate_detail_label.text()
    assert "檔數未知" in view.daily_candidate_card.value_label.text()
    assert "目前無候選列或來源理由可供檢視" in disclosure
    assert "來源識別：未提供" in disclosure
    assert "空白不等於沒有候選" in disclosure
    assert "要求檔數" not in disclosure
    assert "全市場分母" not in disclosure


def test_stale_candidate_is_plainly_marked_and_unknown_source_stays_unknown() -> None:
    _app()
    daily = _dashboard().daily_evidence
    assert daily is not None
    stale_daily = replace(
        daily,
        status="stale",
        headline=f"{daily.decision_date}：今日 1 檔研究候選。",
        candidate_status="stale",
        candidate_quality="stale",
        candidate_count=0,
        candidate_symbols=(),
    )
    view = UnifiedDecisionWorkbenchView(
        dashboard=replace(_dashboard(), daily_evidence=stale_daily),
        auto_refresh=False,
    )

    assert "過期" in view.daily_state_label.text()
    assert "目前沒有首頁與每日決策共用的保存版本" in view.daily_state_label.text()
    assert "今日" not in view.daily_conclusion_label.text()
    assert "該日 1 檔" in view.daily_conclusion_label.text()
    assert view.daily_conclusion_label.text().count(daily.decision_date) == 1
    assert "今日 1 檔" in view.daily_conclusion_label.toolTip()
    assert "日期不可用" in view.daily_candidate_card.value_label.text()
    assert "檔數未知" in view.daily_candidate_card.value_label.text()
    assert "候選資料日：2026-09-14" in view.daily_candidate_detail_label.text()
    assert "來源品質：過期" in view.daily_candidate_detail_label.text()
    assert "unknown" not in view.daily_candidate_detail_label.text().lower()
