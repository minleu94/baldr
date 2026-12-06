import os
import sys
from dataclasses import replace
from datetime import date

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel, QSizePolicy

from app_module.workbench_dtos import (
    ResearchFallbackPacket,
    WorkbenchActionItem,
    WorkbenchDailyEvidence,
    WorkbenchReviewItem,
)
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.workbench_view import UnifiedDecisionWorkbenchView

from test_ui_qt_workbench_view import _dashboard_with_replay
from test_ui_qt_decision_desk_view import FakeBuilder, _snapshot, rendered_view


def app() -> QApplication:
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication(sys.argv)
    return instance


def _mixed_dashboard():
    base = _dashboard_with_replay()
    daily = WorkbenchDailyEvidence(
        status="observed",
        decision_date="2026-07-06",
        data_as_of_date="2026-07-05",
        headline="先確認持倉風險，再逐檔查看候選。",
        next_action="先查看資料與候選來源，再決定是否進一步研究。",
        market_summary="市場資料可檢視，但仍有來源警示。",
        industry_summary="半導體是主要研究方向。",
        stock_summary="候選由既有來源提供。",
        watchlist_summary="觀察清單有觸發待覆盤。",
        portfolio_summary="持倉有一筆風險事項。",
        candidate_symbols=("2330", "2603"),
        candidate_count=2,
        candidate_status="candidate",
        candidate_data_date="2026-07-05",
        candidate_quality="observed",
        candidate_reasons=("2330 強勢但需確認量價。", "2603 觸發觀察條件。"),
    )
    reviews = (
        WorkbenchReviewItem(
            item_id="candidate_trigger_2330",
            title="候選觸發 2330",
            severity="warning",
            source="watchlist_trigger",
            summary="2330：強勢但需確認量價；決策日 2026-07-06。",
            drilldown_target="watchlist",
            code="2330",
        ),
        WorkbenchReviewItem(
            item_id="data_review",
            title="資料完整性待確認",
            severity="warning",
            source="data_quality_review",
            summary="來源日期需要人工核對。",
            drilldown_target="evidence_review",
        ),
    )
    actions = (
        WorkbenchActionItem(
            item_id="holding_risk",
            title="持倉風險待覆盤",
            source_type="portfolio_alert",
            severity="warning",
            summary="2330 的持倉條件需要人工確認。",
            source_trace="DecisionDeskSnapshot.portfolio_alerts",
            degraded_reason="human_review_required",
            drilldown_target="portfolio_review",
            code="2330",
        ),
        WorkbenchActionItem(
            item_id="generic_data_review",
            title="資料核對待處理",
            source_type="data_quality_review",
            severity="warning",
            summary="資料日期需要人工核對。",
            source_trace="WorkbenchDashboardDTO.status_strip",
            degraded_reason="human_review_required",
            drilldown_target="evidence_review",
        ),
    )
    return replace(
        base,
        daily_evidence=daily,
        review_items=reviews,
        action_items=actions,
        warnings=(
            "warning:來源日期需要確認",
            "source_missing:market_breadth",
            "waiting_for_time:evidence_window",
        ),
        market_context={"source_status": "ready", "overall_quality": "observed"},
        snapshot_date=date(2026, 7, 6),
        market_data_as_of_date=date(2026, 7, 5),
        market_index_as_of_date=date(2026, 7, 5),
        evaluation_date=date(2026, 7, 7),
    )


def test_guided_home_keeps_mixed_sources_separate_and_advanced_collapsed() -> None:
    app()
    view = UnifiedDecisionWorkbenchView(
        dashboard=_mixed_dashboard(),
        auto_refresh=False,
        navigate_to_daily_decision_callback=lambda: None,
        navigate_to_market_explore_callback=lambda: None,
        navigate_to_evidence_review_callback=lambda: None,
        navigate_to_portfolio_callback=lambda: None,
        navigate_to_watchlist_callback=lambda: None,
        navigate_to_stock_research_callback=lambda _context: None,
        navigate_to_update_callback=lambda: None,
        navigate_to_recommendation_callback=lambda: None,
    )

    assert view.advanced_workbench_panel.is_collapsed()
    assert view.guided_date_label.text() == (
        "共用決策：尚無可用保存版本｜市場結論：未知｜台北評估日：2026-07-07"
    )
    assert "目前沒有共用保存決策" in view.guided_conclusion_label.text()
    assert view.guided_summary_model.rowCount() == 5
    rows = {
        view.guided_summary_model.raw_value(index, "key"): view.guided_summary_model.row_at(index)
        for index in range(view.guided_summary_model.rowCount())
    }
    assert "候選或研究事項待處理" in rows["candidates"].conclusion
    assert rows["candidates"].target == "advanced"
    assert rows["other"].title == "其他待處理"
    assert "持倉或風險事項" in rows["portfolio"].conclusion
    assert "市場判讀待處理" not in rows["market"].conclusion

    view.home_secondary_panel.set_collapsed(False)
    view.guided_priority_action_buttons["candidates"].click()
    assert not view.advanced_workbench_panel.is_collapsed()
    assert view._selected_detail_item.item_id == "candidate_trigger_2330"
    assert "強勢但需確認量價" in view.detail_summary_box.text()
    candidate_preview = " ".join(
        label.text() for label in view.home_candidate_preview.findChildren(QLabel)
    )
    assert "2330" in candidate_preview
    assert "2603" in candidate_preview
    assert "原來源說明：未提供個別說明" in candidate_preview
    assert "候選資料日：2026-07-05" in view.daily_candidate_detail_label.text()
    assert "候選僅供研究" in view.daily_candidate_detail_label.text()
    assert "個股研究候選：2 檔" not in view.daily_candidate_detail_label.text()
    assert "下一步：先查看資料與候選來源" in view.daily_journey_label.text()
    assert "下一步：" not in view.daily_candidate_detail_label.text()

    view.guided_priority_action_buttons["data"].click()
    assert not view.warnings_collapsible.is_collapsed()
    warning_text = view.warning_list.toPlainText()
    assert "來源日期需要確認" in warning_text
    assert "market_breadth" in warning_text
    assert "等待真實時間累積" in warning_text

    view.guided_priority_action_buttons["other"].click()
    assert view._selected_detail_item.item_id == "data_review"
    assert "來源日期需要人工核對" in view.detail_summary_box.text()


def test_guided_journey_labels_fallback_as_evidence_follow_up() -> None:
    app()
    dashboard = _mixed_dashboard()
    daily = replace(
        dashboard.daily_evidence,
        research_fallback=ResearchFallbackPacket(status="pending_capture"),
    )
    view = UnifiedDecisionWorkbenchView(
        dashboard=replace(dashboard, daily_evidence=daily),
        auto_refresh=False,
    )

    journey = view.daily_journey_label.text()
    assert journey.count("主要下一步：") == 1
    limitation = view.daily_journey_status_cards["fallback"][1].text()
    assert "研究限制：缺少這次推薦的後續價格紀錄。" in limitation
    assert "目前不能下有效機率、權重或買賣結論。" in limitation


def test_guided_candidates_selects_action_item_when_review_row_is_absent() -> None:
    app()
    dashboard = _mixed_dashboard()
    dashboard = replace(
        dashboard,
        review_items=(),
        action_items=(
            WorkbenchActionItem(
                item_id="candidate_action_2603",
                title="候選觸發 2603",
                source_type="watchlist_trigger",
                severity="warning",
                summary="2603：觸發觀察條件。",
                source_trace="DecisionDeskSnapshot.watchlist_triggers",
                degraded_reason="human_review_required",
                drilldown_target="watchlist",
                code="2603",
            ),
        ),
    )
    view = UnifiedDecisionWorkbenchView(
        dashboard=dashboard,
        auto_refresh=False,
        navigate_to_watchlist_callback=lambda: None,
    )

    view.home_secondary_panel.set_collapsed(False)
    view.guided_priority_action_buttons["candidates"].click()
    assert view._selected_detail_item.item_id == "candidate_action_2603"
    assert "2603" in view.detail_summary_box.text()


def test_decision_desk_keeps_full_market_details_progressive_and_data_impact_visible() -> None:
    app()
    view = rendered_view(
        FakeBuilder(
            _snapshot(
                overall_warnings=("market_data_visibility_missing",),
            )
        )
    )

    assert view.advanced_market_panel.is_collapsed()
    assert view.overall_status_label.text() == "摘要已載入"
    assert MIDNIGHT_ANALYST.success not in view.overall_status_label.styleSheet()
    assert not view.overall_quality_badge.isHidden()
    assert "判讀日：2026-06-15" in view.overall_quality_badge.toolTip()
    assert view.decision_date_card.isHidden()
    assert view.generated_at_card.isHidden()
    assert "保存版判讀日 2026-06-15" in view.generated_at_label.text()
    assert "資料影響" in view.market_data_impact_label.text()
    assert "缺件" in view.market_data_impact_label.text()
    assert "資料缺漏" in view.warning_list.toPlainText()
    assert view.stock_focus_research_button.parent() is view.market_focus_actions
    assert view.market_details_button.parent() is view.market_focus_actions
    assert view.stock_focus_research_button.sizePolicy().horizontalPolicy() == QSizePolicy.Fixed
    assert view.market_details_button.sizePolicy().horizontalPolicy() == QSizePolicy.Fixed

    view.market_details_button.click()
    assert not view.advanced_market_panel.is_collapsed()
    assert not view.advanced_market_panel.content_widget.isHidden()


def test_guided_home_unknown_state_does_not_use_success_tone() -> None:
    app()
    view = UnifiedDecisionWorkbenchView(auto_refresh=False)

    assert view.advanced_workbench_panel.is_collapsed()
    assert "尚未確認" in view.guided_priority_status_badges["market"].text()
    assert "#22c55e" not in view.guided_priority_status_badges["market"].styleSheet()
    assert view.guided_summary_model.raw_value(2, "status") == "unknown"


def test_guided_home_localizes_machine_next_step_and_market_gap() -> None:
    app()
    dashboard = _mixed_dashboard()
    raw_next_action = "先確認資料日期、scope receipt 與正式 EvidenceEvent table。"
    raw_market_reason = "市場：缺少 DecisionDeskSnapshot；不能判定今日市場狀態。"
    daily = replace(
        dashboard.daily_evidence,
        next_action=raw_next_action,
        market_summary=raw_market_reason,
    )
    view = UnifiedDecisionWorkbenchView(
        dashboard=replace(
            dashboard,
            daily_evidence=daily,
            market_context={"source_status": "missing", "overall_quality": "missing"},
        ),
        auto_refresh=False,
    )

    assert "scope receipt" not in view.guided_next_action_label.text()
    assert view.guided_next_action_label.text() == (
        "主要下一步：先查看市場總覽的保存決策狀態。"
    )
    market_row = next(
        view.guided_summary_model.row_at(index)
        for index in range(view.guided_summary_model.rowCount())
        if view.guided_summary_model.raw_value(index, "key") == "market"
    )
    assert market_row.reasons.startswith("市場：尚未取得市場分析資料，暫無法判斷市場狀態。")
    assert "半導體是主要研究方向。" in market_row.reasons
    assert "DecisionDeskSnapshot" not in view.daily_market_card.value_label.text()
    assert "scope receipt" not in view.daily_journey_label.text()
    assert view._daily_investment_evidence.next_action == raw_next_action
