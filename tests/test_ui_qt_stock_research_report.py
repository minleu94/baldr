"""個股研究報告畫面的真 service、競態、鍵盤與窄版驗收。"""

from __future__ import annotations

from datetime import datetime, timedelta
from dataclasses import asdict, replace
from decimal import Decimal
import json
import os
import sqlite3
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QMessageBox, QTableView, QVBoxLayout, QWidget
from PySide6.QtTest import QTest

from app_module.research_session import ResearchStockContextDTO
from app_module.advice_dtos import AdviceAction, RecommendationAdviceDTO
from app_module.watchlist_analysis_service import WatchlistAnalysisDTO
from app_module.stock_research_report_dtos import (
    StockAdviceSnapshotDTO,
    StockEvidenceEventDTO,
    StockFundamentalObservationDTO,
    StockMarketStatusEvidenceDTO,
    StockMarketStatusSnapshotDTO,
    StockMetricDTO,
    StockMLSnapshotDTO,
    StockOutcomeDTO,
    StockPositionSnapshotDTO,
    StockPricePointDTO,
    StockReportSourceDTO,
    StockResearchReportDTO,
    StockTradingRestrictionDTO,
)
from app_module.stock_research_report_service import StockResearchReportReadService
from app_module.research_result_presentation import (
    build_shareholding_tier_table,
    build_stock_research_event_table,
)
from ui_qt.views.stock_research_report_view import (
    StockPriceChartWidget,
    StockResearchReportDialog,
    StockResearchReportView,
    _historical_portfolio_alert_summary,
    _price_change_text,
    _report_pending_text,
    _display_current_technical_reason,
    _ml_estimate_summary,
    _current_h20_observation_allows,
    _decimal_text,
    _price_direction_color,
)
from ui_qt.stock_research_chart_indicators import derive_display_indicators
import ui_qt.views.stock_research_report_view as stock_research_report_view
from ui_qt.views.stock_research_workspace import StockResearchWorkspace
from ui_qt.theme.tokens import MIDNIGHT_ANALYST
from ui_qt.theme.qss import build_global_stylesheet


def _app() -> QApplication:
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication(sys.argv)
    return instance


def test_flow_dashboard_keeps_cards_when_reflowing_narrow_window():
    from ui_qt.widgets.stock_research_deep_visuals import FlowsDeepDashboardWidget

    application = _app()
    dashboard = FlowsDeepDashboardWidget(
        price_points=(), inst_history=(), credit_history=(), shareholding_history=(),
        flows=(), events=(), opener=lambda: None,
    )
    cards = dashboard._flow_cards
    try:
        dashboard.show()
        for width, columns in ((720, 2), (1000, 4), (720, 2)):
            dashboard.resize(width, 960)
            application.processEvents()
            assert dashboard.minimumSizeHint().width() <= width
            for i, card in enumerate(cards):
                assert dashboard._flow_kpis.itemAtPosition(i // columns, i % columns).widget() is card
    finally:
        dashboard.close()
        dashboard.deleteLater()


def test_flow_dates_keep_latest_observation_separate_from_availability():
    from app_module.stock_research_report_dtos import StockMetricDTO, StockFlowObservationDTO
    from ui_qt.views.stock_research_report_view import StockResearchReportView

    dates = StockResearchReportView._flow_dates
    assert dates(()) == "無資料"
    early = StockMetricDTO("x", "舊", data_as_of="2026-10-12", available_at="2026-10-17")
    latest = StockMetricDTO("y", "新", data_as_of="2026-10-15")
    assert dates((early, latest)) == "資料日 2026-10-15　可得 未知"
    flow = StockFlowObservationDTO("2026-10-15", "分點", available_at="2026-10-16")
    assert dates((flow,)) == "資料日 2026-10-15　可得 2026-10-16"
    assert "部分未知" in dates((latest, flow))


def test_advice_bp_cost_assumption_is_not_rendered_as_twd_in_stock_report():
    _app()
    view = StockResearchReportView(SimpleNamespace())
    container = QWidget()
    layout = QVBoxLayout(container)
    advice = StockAdviceSnapshotDTO(
        recommendation=RecommendationAdviceDTO(
            stock_code="2330",
            advice_action=AdviceAction.ADD_CANDIDATE,
            cost_basis_bp=50,
        )
    )
    try:
        view._render_advice_content(layout, advice)
        text = "\n".join(label.text() for label in container.findChildren(QLabel))
        assert "共用呈現契約" in text
        assert "成本假設：50 bp" in text
        assert "成本基準：未知" in text
        assert "TWD 50.00" not in text
    finally:
        container.close()
        view.close()


def test_legacy_strategy_contract_reason_is_explained_without_becoming_a_gate():
    _app()
    view = StockResearchReportView(SimpleNamespace())
    container = QWidget()
    layout = QVBoxLayout(container)
    reason = "guided_mode_strategy_advice_contract_missing_or_unverified"
    advice = StockAdviceSnapshotDTO(
        recommendation=RecommendationAdviceDTO(
            stock_code="2330",
            advice_action=AdviceAction.NO_NEW_POSITION,
            why_not_reasons=(reason,),
            refusal_reasons=(reason,),
        )
    )
    try:
        view._render_advice_content(layout, advice)
        text = "\n".join(label.text() for label in container.findChildren(QLabel))
        assert "暫不新增" in text
        assert "此策略版本的作者說明缺少或未核驗；仍提供 Advice" in text
        assert "仍提供 Advice" in text
        assert "合格回測升版" not in text
        assert reason not in text
    finally:
        container.close()
        view.close()


def test_theme_member_navigation_requires_resolver_and_saved_snapshot_stays_read_only():
    _app()
    context = ResearchStockContextDTO(
        stock_code="2330", stock_name="台積電", data_date="2026-10-16",
        source_snapshot_id="a" * 64, source_snapshot_hash="a" * 64,
        source_id="local.theme_research_snapshot", source_version="a" * 64,
        mapping_version="2026-10-15", source_kind="industry_theme_snapshot",
        source_workspace="market_explore", source_label="自選題材版本",
    )
    view = StockResearchReportView(SimpleNamespace())
    try:
        view.context = context
        view._load_stock("2317")
        assert view.context is context
        assert view.stock_search.text() == "2330"
        assert "已拒絕切換" in view.status_label.text()
    finally:
        view.close()

    saved_view = StockResearchReportView(SimpleNamespace(), saved_snapshot_only=True)
    resolver_calls = []
    try:
        saved_view.context = context
        saved_view.theme_member_context_resolver = lambda *_args: resolver_calls.append(True)
        saved_view._load_stock("2317")
        assert saved_view.context is context
        assert resolver_calls == []
        assert "只讀保存時報告" in saved_view.status_label.text()
    finally:
        saved_view.close()


@pytest.mark.parametrize("state", ["not_mature", "not_mature_as_of_cutoff"])
def test_legal_h5_immaturity_preserves_forecast_and_qualification(state) -> None:
    ml = StockMLSnapshotDTO(status="degraded", h5_status=state,
        target_metric="benchmark_excess_after_standard_80bp_cost",
        predicted_benchmark_excess_return_bp={"H5": -100}, research_only=True,
        formal_qualified=False)
    report = StockResearchReportDTO(stock_code="2382", ml=ml)
    text = _report_pending_text(report)
    assert "未識別" not in text
    assert "結果尚未成熟" in text and "研究估計仍可查看" in text
    assert "H5：-100 bp" in _ml_estimate_summary(ml)
    assert ml.formal_qualified is False and ml.h5_gross_stock_return_bp is None


def test_ml_estimate_summary_discloses_omitted_valid_estimates_and_keeps_caveats() -> None:
    ml = StockMLSnapshotDTO(
        status="available",
        target_metric="benchmark_excess_after_standard_80bp_cost",
        predicted_benchmark_excess_return_bp={
            "H5": 128,
            "model|expert2": -24,
            "model|expert3": 0,
            "model|expert4": 50,
            "invalid_bool": True,
            "invalid_float": 9.5,
            "invalid_text": "40",
        },
        target_round_trip_cost_bp=80,
        target_buy_side_cost_bp=50,
        target_sell_side_cost_bp=30,
        research_only=True,
        formal_qualified=False,
    )

    text = _ml_estimate_summary(ml)
    assert "H5：+128 bp  ·  model|expert2：-24 bp  ·  model|expert3：+0 bp" in text
    assert "另有 1 項，請至「資料稽核」查看完整估計" in text
    assert "model|expert4" not in text
    assert "invalid_bool" not in text
    assert "invalid_float" not in text
    assert "invalid_text" not in text
    assert "成本後基準超額報酬" in text
    assert "本次模型假設總成本0.8%（買進0.5%、賣出0.3%）" in text
    assert "正式資格未具備（研究限定）" in text
    assert "不是股價漲跌預測、獲利機率或已驗證收益" in text

    three_estimates = replace(
        ml,
        predicted_benchmark_excess_return_bp={
            key: value
            for key, value in ml.predicted_benchmark_excess_return_bp.items()
            if type(value) is int and key != "model|expert4"
        },
    )
    assert "另有" not in _ml_estimate_summary(three_estimates)
    h20_text = _ml_estimate_summary(ml, personal_h20_context=True)
    assert "另一份個股 ML 報告（與上方 H20 毛報酬分開）的估計" in h20_text


def test_stock_research_overview_return_label_discloses_omitted_estimates() -> None:
    _app()
    view = StockResearchReportView(SimpleNamespace())
    view.enable_product_layout()
    report = replace(
        _report_for("2330", "500"),
        ml=StockMLSnapshotDTO(
            predicted_benchmark_excess_return_bp={
                "model|expert1": 128,
                "model|expert2": -24,
                "model|expert3": 0,
                "model|expert4": 50,
            }
        ),
    )
    try:
        view._render_report(report)
        assert "另有 1 項，請至「資料稽核」查看完整估計" in view.overview_return_label.text()
        assert "不是股價漲跌預測、獲利機率或已驗證收益" in view.overview_return_label.text()
    finally:
        view.close()


def test_stock_research_overview_uses_compact_status_when_same_source_chart_is_unavailable() -> None:
    _app()
    view = StockResearchReportView(SimpleNamespace())
    view.enable_product_layout()
    assert view.overview_price_group.isHidden()
    assert not view.overview_price_status_label.isHidden()

    report = _report_for("2330", "500")
    try:
        view._active_code = "2317"
        view._render_overview_chart(report)
        assert view.overview_price_group.isHidden()
        assert not view.overview_price_status_label.isHidden()
        assert "來源或日期核對失敗" in view.overview_price_status_label.text()
        assert view.overview_chart is None

        view._active_code = "2330"
        view._render_overview_chart(replace(report, price_points=()))
        assert view.overview_price_group.isHidden()
        assert not view.overview_price_status_label.isHidden()
        assert "沒有可核驗價格" in view.overview_price_status_label.text()
        assert view.overview_chart is None

        view._active_code = "2330"
        view._render_overview_chart(report)
        assert not view.overview_price_group.isHidden()
        assert view.overview_price_status_label.isHidden()
        assert view.overview_chart is not None
    finally:
        view.close()


def test_stock_research_overview_chart_uses_six_month_preview_without_trimming_report() -> None:
    _app()
    view = StockResearchReportView(SimpleNamespace())
    view.enable_product_layout()
    dates = (
        "2025-01-01",
        "2026-05-11",
        "2026-05-12",
        "2026-11-11",
        "2026-11-12",
    )
    report = _chart_report("2330", "2026-11-12", dates)
    try:
        view._render_overview_chart(report)

        assert view.overview_chart is not None
        assert tuple(point.data_date for point in view.overview_chart._points) == dates[2:]
        assert tuple(point.data_date for point in report.price_points) == dates
        assert "2026-05-12 至 2026-11-12" in view.overview_chart_caption.text()
        assert "2025-01-01 至 2026-11-12" not in view.overview_chart_caption.text()
        assert "歷史價格不是即時報價" in view.overview_chart_caption.toolTip()
        assert view.overview_open_chart_button.text() == "開啟完整圖表"
        assert view.overview_open_chart_button.isEnabled()
        view.overview_open_chart_button.click()
        assert view.tabs.currentIndex() == 1

        short_dates = ("2026-09-01", "2026-10-01", "2026-11-12")
        short_report = _chart_report("2330", "2026-11-12", short_dates)
        short_view_points = stock_research_report_view._stock_chart_preview_points(
            short_report.price_points
        )
        assert tuple(point.data_date for point in short_view_points) == short_dates
    finally:
        view.close()


def test_stock_research_overview_keeps_research_version_identity_distinct() -> None:
    _app()
    view = StockResearchReportView(SimpleNamespace())
    try:
        assert view._overview_version_identity() == "原研究版本未知"
        view.context = ResearchStockContextDTO(
            stock_code="2330",
            source_kind="explicit_latest_stock_research",
            source_label="目前個股研究",
        )
        assert view._overview_version_identity() == "目前一般個股研究"
        view.context = ResearchStockContextDTO(
            stock_code="2330",
            source_kind="industry_theme_snapshot",
            source_label="自選題材版本",
        )
        assert view._overview_version_identity() == "題材版本"
        view._saved_snapshot_only = True
        assert view._overview_version_identity() == "已保存報告版本"
    finally:
        view.close()


def test_stock_research_overview_separates_research_context_from_price_source() -> None:
    _app()
    view = StockResearchReportView(SimpleNamespace())
    view.enable_product_layout()
    view._active_code = "2330"
    view.context = ResearchStockContextDTO(
        stock_code="2330",
        source_kind="industry_theme_snapshot",
        source_label="題材研究清單",
    )
    report = _chart_report(
        "2330",
        "2026-09-08",
        ("2026-09-04", "2026-09-07", "2026-09-08"),
    )
    try:
        view._render_overview_chart(report)
        assert view.overview_price_group.title() == "價格走勢｜本報告價格資料"
        caption = view.overview_chart_caption.text()
        assert "研究脈絡：題材版本" in caption
        tooltip = view.overview_chart_caption.toolTip()
        assert "價格來源／資料日期：每日價格" in tooltip
        assert "2026-09-04 至 2026-09-08" in caption
        assert "報告來源欄位可對應" in tooltip
        assert "來源可得時間未知，不能推定歷史 PIT" in tooltip
        assert "指紋" not in caption
        assert "題材研究清單" not in caption
        assert "price_hash_status=unknown" in view.overview_chart.toolTip()
        assert "精確指紋可由價格明細資料列提示查閱" in view.overview_chart.toolTip()

        long_source_label = "每日價格來源" * 20
        long_source_report = replace(
            report,
            sources=(replace(report.sources[0], source_label=long_source_label),),
        )
        view._render_overview_chart(long_source_report)
        bounded_label = stock_research_report_view._bounded_display_label(
            long_source_label
        )
        assert bounded_label in view.overview_chart_caption.toolTip()
        assert long_source_label not in view.overview_chart_caption.text()

        unlinked_report = _report_for("2330", "100")
        view._render_overview_chart(unlinked_report)
        assert "價格來源／資料日期：fixture.price" in view.overview_chart_caption.toolTip()
        assert "來源欄位尚未完整核對" in view.overview_chart_caption.toolTip()
        assert "來源可得時間未知，不能推定歷史 PIT" in view.overview_chart_caption.toolTip()
    finally:
        view.close()


def test_stock_research_five_question_rounds_change_for_display_and_keeps_exact_accessible() -> None:
    _app()
    view = StockResearchReportView(SimpleNamespace())
    view.enable_product_layout()
    report = _report_for("2330", "100")
    point = replace(
        report.price_points[-1],
        change=Decimal("12345678901234567890.123456789"),
    )
    report = replace(report, price_points=(point,))
    view._loaded_report = report
    try:
        display_text = _price_change_text(report.price_points)
        assert display_text == (
            "最新一日漲跌：+12,345,678,901,234,567,890.12 TWD（資料日 2026-09-08）。"
        )
        view._set_five_question_summary(
            evidence="證據",
            change=display_text,
            risk="風險",
            sufficiency="限制",
            conclusion="摘要",
            next_step="檢視原始明細",
        )
        assert ".12 TWD" in view.summary_focus.change_label.text()
        assert "12,345,678,901,234,567,890.123456789" in (
            view.summary_focus.change_label.accessibleDescription()
        )
    finally:
        view.close()


def test_stock_research_summary_prioritizes_conclusion_and_next_step() -> None:
    _app()
    view = StockResearchReportView(SimpleNamespace())
    view.enable_product_layout()
    try:
        layout = view.summary_focus.layout()
        assert layout.itemAt(0).widget() is view.summary_focus.conclusion_label
        assert layout.itemAt(1).widget() is view.summary_focus.next_step_label
        assert layout.itemAt(2).widget() is view.summary_question_group
    finally:
        view.close()


def test_stock_research_summary_reflows_questions_and_facets_by_available_width() -> None:
    _app()
    view = StockResearchReportView(SimpleNamespace())
    view.enable_product_layout()
    try:
        view._render_summary_facets(_report_for("2330", "100"))
        view.resize(680, 900)
        view.show()
        _app().processEvents()
        view._arrange_summary_questions()
        view._arrange_summary_facets()
        assert view._summary_question_columns == 1
        assert view._summary_facet_columns == 1

        view.resize(1000, 900)
        _app().processEvents()
        view._arrange_summary_facets()
        assert view._summary_facet_columns == 2

        view.resize(1700, 900)
        _app().processEvents()
        view._arrange_summary_facets()
        assert view._summary_facet_columns == 4
    finally:
        view.close()


def test_stock_research_summary_facets_keep_date_frequency_and_quality_visible() -> None:
    _app()
    view = StockResearchReportView(SimpleNamespace())
    view.enable_product_layout()
    report = replace(
        _report_for("2330", "100"),
        sources=(
            StockReportSourceDTO("revenue", "月營收", frequency="monthly"),
            StockReportSourceDTO("institutional", "法人", frequency="daily"),
            StockReportSourceDTO("credit", "信用", frequency="daily"),
            StockReportSourceDTO("tdcc", "集保", frequency="weekly"),
        ),
        fundamentals=(StockFundamentalObservationDTO(
            kind="monthly_revenue", label="月營收", metric_name="revenue",
            market="twse", period="2026-08", as_of_date="2026-08-31",
            value=Decimal("100"), unit="TWD", source_id="revenue",
            source_version="v1", period_basis="monthly_revenue", basis_verified=True,
            quality="observed",
        ),),
        institutional=tuple(StockMetricDTO(
            key=key, label=key, value=Decimal("1"), unit="股", data_as_of="2026-09-08",
            source_id="institutional", quality="observed",
        ) for key in ("foreign_investor_net", "investment_trust_net", "dealer_net")),
        credit=tuple(StockMetricDTO(
            key=key, label=key, value=Decimal("1"), unit="股", data_as_of="2026-09-08",
            source_id="credit", quality="observed",
        ) for key in ("margin_balance", "short_balance")),
        shareholding=tuple(StockMetricDTO(
            key=key, label=key, value=Decimal("1"), unit="bp", data_as_of="2026-09-04",
            source_id="tdcc", quality="degraded",
        ) for key in (
            "large_holder_ratio_bp", "retail_holder_ratio_bp", "dispersion_index_bp",
        )),
    )
    try:
        view._render_summary_facets(report)
        for title, date, frequency in (
            ("營收", "資料日 2026-08-31", "每月"),
            ("法人", "資料日 2026-09-08", "每日"),
            ("信用", "資料日 2026-09-08", "每日"),
            ("集保", "資料日 2026-09-04", "每週"),
        ):
            date_label = view.findChild(QLabel, f"stockResearchSummaryFacetDate_{title}")
            state_label = view.findChild(QLabel, f"stockResearchSummaryFacetState_{title}")
            assert date_label is not None and date in date_label.text()
            assert frequency in date_label.text()
            assert state_label is not None and state_label.text()
        tdcc_state = view.findChild(QLabel, "stockResearchSummaryFacetState_集保")
        assert tdcc_state is not None and "降級" in tdcc_state.text()
        assert tdcc_state.property("qualityTone") == "warning"
        assert MIDNIGHT_ANALYST.status_warning in tdcc_state.styleSheet()
        revenue_state = view.findChild(QLabel, "stockResearchSummaryFacetState_營收")
        assert revenue_state is not None
        assert revenue_state.property("qualityTone") == "observed"
        assert MIDNIGHT_ANALYST.status_success in revenue_state.styleSheet()

        view._add_summary_facet(
            view.summary_facets_layout, "缺件測試", value="未提供",
            date="資料日未知", state="缺件", tone="missing", target="flows",
        )
        missing_state = view.findChild(QLabel, "stockResearchSummaryFacetState_缺件測試")
        assert missing_state is not None and missing_state.text() == "缺件"
        assert missing_state.property("qualityTone") == "missing"
        assert MIDNIGHT_ANALYST.status_error in missing_state.styleSheet()
    finally:
        view.close()


def test_stock_research_overview_return_label_with_h5_notes_shows_total_estimate_count() -> None:
    _app()
    view = StockResearchReportView(SimpleNamespace())
    view.enable_product_layout()
    report = replace(
        _report_for("2330", "500"),
        ml=StockMLSnapshotDTO(
            target_metric="benchmark_excess_after_standard_80bp_cost",
            predicted_benchmark_excess_return_bp={
                "H5": 128,
                "model|expert2": -24,
                "model|expert3": 0,
                "model|expert4": 50,
                "invalid_bool": True,
                "invalid_float": 8.5,
            },
            target_round_trip_cost_bp=80,
            target_buy_side_cost_bp=50,
            target_sell_side_cost_bp=30,
            research_only=True,
            formal_qualified=False,
        ),
    )
    try:
        view._render_report(report)
        text = view.overview_return_label.text()
        assert "另一份 H5 研究：成本後基準超額估計 128 bp" in text
        assert "此值不換算為 H20 毛報酬" in text
        assert "H5 成本情境原值：總計 80 bp（買進 50 bp、賣出 30 bp）" in text
        assert "完整 ML 估計共 4 項，請至「資料稽核」查看" in text
        assert "另有" not in text
        assert "僅供研究，不是獲利機率或已驗證收益；期間定義與資格請核對完整模型證據。" in text
    finally:
        view.close()


def _current_h20_case():
    from app_module.recommendation.personal_h20_product_evidence import PersonalH20ProductEvidence

    report = StockResearchReportDTO(stock_code="2382", as_of="2026-10-06",
        price_points=(StockPricePointDTO(data_date="2026-10-06", close_price=Decimal("330")),))
    context = ResearchStockContextDTO(stock_code="2382", ml_scope_mode="current_stock_research")
    evidence = PersonalH20ProductEvidence("2382", "available", "自然結果待核驗", 684,
        "2026-10-07", "2026-10-06", "2026-10-05", "2026-10-06T16:42:07+00:00",
        "model", "sample", "prediction")
    now = datetime.fromisoformat("2026-10-06T21:45:00+00:00")
    return report, context, evidence, now


def test_current_h20_uses_observation_clock_instead_of_price_cutoff() -> None:
    _app()
    report, context, evidence, now = _current_h20_case()
    assert _current_h20_observation_allows(evidence, report, context, now=now)
    view = StockResearchReportView(SimpleNamespace())
    try:
        view.context = context
        view._loaded_request_context = context
        view._loaded_report = report
        view.set_personal_h20_evidence(evidence)
        assert "+6.84%（684 bp）" in view.personal_h20_label.text()
        assert "自然結果待核驗" in view.personal_h20_label.text()
        before = view.personal_h20_label.text()
        view.context = replace(context, source_id="changed")
        view.set_personal_h20_evidence(replace(evidence, gross_return_bp=999))
        assert view.personal_h20_label.text() == before
        view.context = context
        unavailable = replace(evidence, status="unavailable", decision_date=None,
            reason="historical SQLite source changed during snapshot load")
        view.set_personal_h20_evidence(unavailable)
        assert "模型資料暫時無法驗證" in view.personal_h20_label.text()
        assert "+6.84%" not in view.personal_h20_label.text()
        assert unavailable.reason == view.personal_h20_label.toolTip()
    finally:
        view.close()


@pytest.mark.parametrize(
    ("source_kind", "evidence_status"),
    [
        ("personal_h20_saved_cohort", "available"),
        ("personal_h20_saved_cohort", "unavailable"),
        ("personal_h20_research_bookmark", "unavailable"),
    ],
)
def test_personal_h20_context_separates_report_ml_from_saved_prediction(
    source_kind: str, evidence_status: str,
) -> None:
    from app_module.recommendation.personal_h20_product_evidence import (
        PersonalH20ProductEvidence,
    )

    _app()
    context = ResearchStockContextDTO(
        stock_code="2382",
        decision_date="2026-10-07",
        data_date="2026-10-06",
        source_snapshot_id="h20-cycle-20261007",
        source_snapshot_hash="sha256:" + "a" * 64,
        source_id="h20-prediction-2382",
        source_kind=source_kind,
        source_workspace="recommendation",
    )
    generic_ml = StockMLSnapshotDTO(
        status="unavailable",
        limitations=("此研究模型只支援當下觀測；歷史日期不具使用資格。",),
    )
    report = replace(_report_for("2382", "330"), ml=generic_ml)
    if evidence_status == "available":
        evidence = PersonalH20ProductEvidence(
            stock_code="2382",
            status="available",
            reason="自然結果待核驗",
            gross_return_bp=684,
            decision_date="2026-10-07",
            source_date="2026-10-06",
            feature_date="2026-10-05",
            observed_at="2026-10-06T16:42:07+00:00",
            candidate_id="fixture-h20-candidate",
            sample_id="fixture-h20-sample",
            prediction_id="h20-prediction-2382",
        )
    else:
        evidence = PersonalH20ProductEvidence(
            stock_code="2382",
            status="unavailable",
            reason="fixture_h20_source_unavailable",
        )

    workspace = StockResearchWorkspace(SimpleNamespace())
    try:
        view = workspace.report_view
        view.context = context
        view._loaded_request_context = context
        view._loaded_report = report
        view._active_code = "2382"
        view._render_decision(report)
        workspace.set_personal_h20_saved_evidence(evidence, context=context)

        group = view.findChild(QGroupBox, "stockResearchMLGroup")
        assert group is not None
        assert group.title() == "另一份個股 ML 報告（與上方 H20 毛報酬分開）"
        separation = group.findChild(QLabel, "stockResearchMLH20Separation")
        assert separation is not None
        assert "只呈現個股報告 ML" in separation.text()
        assert "本區顯示「未提供」只代表" in separation.text()
        assert "H20 的來源狀態與數值請看上方保存 H20 區" in separation.text()
        report_ml_labels = [label.text() for label in group.findChildren(QLabel)]
        assert any(
            "另一份個股 ML 報告（與上方 H20 毛報酬分開）的估計" in text
            and "未提供合格估計值" in text
            for text in report_ml_labels
        )
        assert any(
            "另一份個股 ML 報告（與上方 H20 毛報酬分開）沒有合格輸出" in text
            and "請依上方保存 H20 區的來源狀態判讀" in text
            for text in report_ml_labels
        )

        identity_table = group.findChild(QTableView, "stockResearchMLIdentityTable")
        assert identity_table is not None and identity_table.model() is not None
        identity_rows = {
            identity_table.model().data(identity_table.model().index(row, 0), Qt.DisplayRole):
            identity_table.model().data(identity_table.model().index(row, 1), Qt.DisplayRole)
            for row in range(identity_table.model().rowCount())
        }
        assert identity_rows["範圍"] == "個股報告 ML 範圍未提供"
        assert "歷史日期不具使用資格" in " ".join(
            label.text() for label in group.findChildren(QLabel)
        )
        assert "未提供合格估計值" in _ml_estimate_summary(generic_ml)
        assert "估計所扣成本情境與數值未提供" in _ml_estimate_summary(generic_ml)
        assert "另一份個股 ML 報告" not in _ml_estimate_summary(generic_ml)
        assert report.ml.predicted_benchmark_excess_return_bp == {}

        saved_text = workspace.personal_h20_saved_summary.text()
        if evidence_status == "available":
            assert "（未扣成本）：+6.84%" in saved_text
            assert "目前尚無已核驗結果" in saved_text
        else:
            assert "保存來源讀取失敗" in saved_text
            assert "+6.84%" not in saved_text
    finally:
        workspace.close()


def test_personal_h20_and_report_ml_estimate_remain_separate() -> None:
    from app_module.recommendation.personal_h20_product_evidence import (
        PersonalH20ProductEvidence,
    )

    _app()
    context = ResearchStockContextDTO(
        stock_code="2382",
        decision_date="2026-10-07",
        data_date="2026-10-06",
        source_snapshot_id="h20-cycle-20261007",
        source_snapshot_hash="sha256:" + "c" * 64,
        source_id="h20-prediction-2382",
        source_kind="personal_h20_saved_cohort",
        source_workspace="recommendation",
    )
    report_ml = StockMLSnapshotDTO(
        status="available",
        target_metric="cost_adjusted_benchmark_excess_bp",
        predicted_benchmark_excess_return_bp={"other_report_horizon": 51},
        research_only=True,
    )
    report = replace(_report_for("2382", "330"), ml=report_ml)
    evidence = PersonalH20ProductEvidence(
        stock_code="2382",
        status="available",
        reason="自然結果待核驗",
        gross_return_bp=684,
        decision_date="2026-10-07",
        source_date="2026-10-06",
        feature_date="2026-10-05",
        observed_at="2026-10-06T16:42:07+00:00",
        candidate_id="fixture-h20-candidate",
        sample_id="fixture-h20-sample",
        prediction_id="h20-prediction-2382",
    )
    workspace = StockResearchWorkspace(SimpleNamespace())
    try:
        view = workspace.report_view
        view.context = context
        view._loaded_request_context = context
        view._loaded_report = report
        view._active_code = "2382"
        view._render_decision(report)
        workspace.set_personal_h20_saved_evidence(evidence, context=context)

        group = view.findChild(QGroupBox, "stockResearchMLGroup")
        assert group is not None
        assert group.title() == "另一份個股 ML 報告（與上方 H20 毛報酬分開）"
        labels = "\n".join(label.text() for label in group.findChildren(QLabel))
        assert "另一份個股 ML 報告（與上方 H20 毛報酬分開）的估計" in labels
        assert "other_report_horizon：+51 bp" in labels
        assert "+6.84%" not in labels
        assert "（未扣成本）：+6.84%" in workspace.personal_h20_saved_summary.text()
        assert "目前尚無已核驗結果" in workspace.personal_h20_saved_summary.text()
        assert report.ml.predicted_benchmark_excess_return_bp == {
            "other_report_horizon": 51
        }
    finally:
        workspace.close()


def test_non_h20_report_ml_presentation_remains_unchanged() -> None:
    _app()
    context = ResearchStockContextDTO(
        stock_code="2382",
        source_kind="recommendation",
        source_snapshot_id="saved-report-cycle",
        source_snapshot_hash="sha256:" + "b" * 64,
        ml_scope_mode="selected_saved_decision",
    )
    report = replace(
        _report_for("2382", "330"),
        ml=StockMLSnapshotDTO(
            status="unavailable",
            scope_mode="selected_saved_decision",
            limitations=("一般報告 ML 的既有資格限制。",),
        ),
    )
    view = StockResearchReportView(SimpleNamespace())
    try:
        view.context = context
        view._loaded_report = report
        view._active_code = "2382"
        view._render_decision(report)
        group = view.findChild(QGroupBox, "stockResearchMLGroup")
        assert group is not None
        assert group.title() == "所選保存決策ML研究（模型事件日：未提供）"
        assert group.findChild(QLabel, "stockResearchMLH20Separation") is None
        assert "一般報告 ML 的既有資格限制。" in " ".join(
            label.text() for label in group.findChildren(QLabel)
        )
    finally:
        view.close()


@pytest.mark.parametrize("change", ["future_clock", "wrong_stock", "wrong_source", "saved", "unknown_scope"])
def test_current_h20_clock_exception_rejects_invalid_scope_and_provenance(change) -> None:
    report, context, evidence, now = _current_h20_case()
    if change == "future_clock":
        evidence = replace(evidence, observed_at="2026-10-07T21:45:00+00:00")
    elif change == "wrong_stock":
        evidence = replace(evidence, stock_code="2330")
    elif change == "wrong_source":
        evidence = replace(evidence, source_date="2026-10-05")
    elif change == "saved":
        context = replace(context, ml_scope_mode="selected_saved_decision", decision_date="2026-10-06")
    else:
        context = replace(context, ml_scope_mode="")
    assert not _current_h20_observation_allows(evidence, report, context, now=now)


def _real_service(tmp_path: Path) -> StockResearchReportReadService:
    database = tmp_path / "twstock.db"
    with sqlite3.connect(database) as conn:
        conn.execute(
            "CREATE TABLE daily_prices (日期 TEXT, 證券代號 TEXT, 證券名稱 TEXT, 開盤價 TEXT, 最高價 TEXT, 最低價 TEXT, 收盤價 TEXT, 成交股數 INTEGER, 成交金額 TEXT, 漲跌價差 TEXT)"
        )
        conn.execute(
            "INSERT INTO daily_prices VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("2026-09-08", "2330", "台積電", "99", "102", "98", "100", 1000, "100000", "1"),
        )
    return StockResearchReportReadService(
        SimpleNamespace(db_file=database, output_root=tmp_path / "output"),
        clock=lambda: datetime(2026, 9, 8, 15, 0, 0, tzinfo=ZoneInfo("Asia/Taipei")),
    )


def _wait_for(view: StockResearchReportView, predicate, timeout_ms: int = 2500) -> None:
    app = _app()
    deadline = time.monotonic() + timeout_ms / 1000
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        QTest.qWait(10)
        # Give Python TaskWorker callbacks a scheduling turn without extending the deadline.
        time.sleep(0.001)
    assert predicate()


def test_report_view_reads_real_service_and_renders_missing_ml(tmp_path: Path) -> None:
    app = _app()
    view = StockResearchReportView(
        _real_service(tmp_path),
        ResearchStockContextDTO(stock_code="2330", stock_name="台積電", source_workspace="watchlist"),
    )
    view.setStyleSheet(build_global_stylesheet())
    loaded: list[StockResearchReportDTO] = []
    view.reportLoaded.connect(loaded.append)
    view.resize(860, 620)
    view.show()
    _wait_for(view, lambda: "100" in view._summary_values["latest_price"].text() and bool(loaded))

    assert "2330 台積電" in view.identity_label.text()
    report = loaded[-1]
    assert view.identity_label.font().pointSize() == 18
    assert view.quote_close_label.font().pointSize() == 22
    assert view.quote_close_label.font().bold()
    assert view.quote_summary_label.font().pointSize() == 11
    latest_quote = report.price_points[-1]
    close_text = _decimal_text(latest_quote.close_price) if latest_quote.close_price is not None else "未知"
    change_text = _decimal_text(latest_quote.change) if latest_quote.change is not None else "未知"
    assert view.quote_close_label.text() == f"收盤 {close_text} TWD"
    assert f"漲跌 {change_text} TWD" in view.quote_summary_label.text()
    assert f"｜行情日 {latest_quote.data_date or '未知'}" in view.quote_summary_label.text()
    quote_accessible = view.quote_summary_label.accessibleDescription()
    assert f"收盤 {close_text} TWD" in quote_accessible
    assert f"漲跌 {change_text} TWD" in quote_accessible
    assert f"行情日 {latest_quote.data_date}" in quote_accessible
    assert f"來源：{latest_quote.source_id or '未提供'}" in quote_accessible
    assert f"可得時間：{latest_quote.available_at or '未提供'}" in quote_accessible
    assert f"品質：{latest_quote.quality or '未提供'}" in quote_accessible
    assert [view.section_selector.itemData(index) for index in range(view.section_selector.count())] == [
        "summary", "price", "fundamental", "flows", "position", "decision"
    ]
    assert report.advice.status == "unavailable"
    assert report.advice.recommendation is None
    assert report.advice.limitations == (
        "尚未選定原始推薦來源；不會以同股或最新結果猜測。請回到推薦分析保存結果，或明確選擇原始推薦來源。",
    )
    assert view._summary_values["advice"].text() == report.advice.limitations[0]
    assert "ML" in view.tabs.tabText(5)
    assert view.sources_table.model() is not None
    headers = [
        view.sources_table.model().headerData(index, Qt.Horizontal)
        for index in range(view.sources_table.model().columnCount())
    ]
    assert "更新週期" in headers
    assert "預期資料期" in headers
    assert "資料可得時間" in headers
    assert view.stock_search.placeholderText() == "輸入股票代號或公司名稱，例如 2330／台積電"
    assert view.stock_search.accessibleName() == "搜尋股票代號或公司名稱"
    assert view.stock_search.maxLength() == 64
    assert view.return_button.accessibleName() == "返回原持倉或觀察清單"
    assert view._summary_values["risk"].wordWrap() is True
    view.tabs.setCurrentIndex(1)
    app.processEvents()
    chart = view.findChild(StockPriceChartWidget)
    assert chart is not None
    assert chart.minimumHeight() == chart.maximumHeight() == 520
    assert chart.accessibleName() == "個股 K 線、成交量、RSI 與 MACD 圖"
    assert "RSI(14)" in chart.accessibleDescription()
    assert "不是保存來源指標或推薦訊號" in chart.accessibleDescription()
    assert "2026-09-08" in chart.toolTip()
    chart_range = view.findChild(QLabel, "stockResearchPriceChartRange")
    assert chart_range is not None
    assert "完整來源範圍：2026-09-08 至 2026-09-08" in chart_range.text()
    assert "最新涵蓋日：2026-09-08" in chart_range.text()
    price_table = view.findChild(QTableView, "stockResearchPriceHistoryTable")
    assert price_table is not None
    assert price_table.model() is not None
    assert len(view.tabs.widget(1).findChildren(QTableView)) == 1
    assert price_table.model().rowCount() == 1
    assert price_table.model().columnCount() == 6
    assert price_table.model().index(0, 0).data() == "2026-09-08"
    assert price_table.model().index(0, 1).data() == "100.00"
    assert chart.grab().isNull() is False
    view.tabs.setCurrentIndex(0)
    view.resize(1280, 760)
    app.processEvents()
    assert view.quote_summary_label.wordWrap() is False
    plain_summary = (
        f"漲跌 {change_text} TWD｜行情日 {latest_quote.data_date or '未知'}"
    )
    assert (
        view.quote_summary_label.fontMetrics().horizontalAdvance(plain_summary)
        <= view.quote_summary_label.width()
    )
    assert view.quote_panel.geometry().right() <= view.identity_quote_row.rect().right()
    view.resize(860, 620)
    app.processEvents()
    screenshot_path = os.environ.get("STOCK_RESEARCH_SCREENSHOT_PATH", "").strip()
    if screenshot_path:
        assert view.grab().save(screenshot_path)
    view.resize(375, 280)
    app.processEvents()
    assert view.minimumSizeHint().width() <= 375
    assert view.grab().isNull() is False
    narrow_screenshot_path = os.environ.get("STOCK_RESEARCH_NARROW_SCREENSHOT_PATH", "").strip()
    if narrow_screenshot_path:
        assert view.grab().save(narrow_screenshot_path)
    view.close()


def test_report_hero_date_fits_1280_main_content_geometry() -> None:
    app = _app()
    window = QWidget()
    layout = QHBoxLayout(window)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    navigation_rail = QWidget(window)
    navigation_rail.setFixedWidth(56)
    layout.addWidget(navigation_rail)
    view = StockResearchReportView(SimpleNamespace(), parent=window)
    layout.addWidget(view, 1)
    window.resize(1280, 760)
    view._set_quote_summary(
        "100.00",
        "1.00",
        "2026-10-22",
        change=Decimal("1.00"),
        source_id="sqlite.daily_prices",
        quality="observed",
    )
    window.show()
    app.processEvents()

    expected_summary = "漲跌 1.00 TWD｜行情日 2026-10-22"
    try:
        assert view.width() < 1280  # Main 左側導覽列已占用視窗寬度。
        assert view.quote_summary_label.wordWrap() is False
        assert (
            view.quote_summary_label.fontMetrics().horizontalAdvance(expected_summary)
            <= view.quote_summary_label.width()
        )
        assert view.quote_panel.geometry().right() <= view.identity_quote_row.rect().right()
        assert view.quote_summary_label.accessibleDescription() == (
            "收盤 100.00 TWD｜漲跌 1.00 TWD｜行情日 2026-10-22｜"
            "來源：sqlite.daily_prices｜可得時間：未提供｜品質：observed"
        )
    finally:
        window.close()


def test_h20_saved_report_keeps_current_sqlite_prices_out_of_saved_sections(
    tmp_path: Path,
) -> None:
    service = _real_service(tmp_path)
    with sqlite3.connect(Path(getattr(service.config, "db_file"))) as connection:
        connection.execute(
            "INSERT INTO daily_prices VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("2026-09-08", "2382", "廣達", "99", "102", "98", "100", 1000, "100000", "1"),
        )
    context = ResearchStockContextDTO(
        stock_code="2382",
        stock_name="廣達",
        decision_date="2026-09-08",
        data_date="2026-09-08",
        source_snapshot_id="saved-h20-cycle",
        source_snapshot_hash="saved-h20-manifest-pin",
        source_id="saved-h20-prediction",
        source_version="saved-h20-contract",
        source_kind="personal_h20_saved_cohort",
        source_workspace="recommendation",
    )

    report = service.read_report("2382", context=context)

    sections = {section.section_id: section for section in report.sections}
    assert report.price_points == ()
    assert report.technical is None
    assert sections["price"].status == "missing"
    assert sections["technical"].status == "missing"
    assert "H20" in sections["price"].summary
    assert "同版本價格／技術圖表" in sections["price"].summary
    assert "不以另一份行情來源補入" in sections["technical"].summary
    assert not any("價格：" in error or "技術指標：" in error for error in report.limitations)


def test_h20_current_market_action_stays_disabled_when_saved_estimate_is_unknown(
    tmp_path: Path,
) -> None:
    _app()
    context = ResearchStockContextDTO(
        stock_code="2382",
        source_kind="personal_h20_saved_cohort",
        source_workspace="recommendation",
    )
    report = StockResearchReportDTO(
        stock_code="2382",
        research_context={"source_kind": "personal_h20_saved_cohort"},
    )
    view = StockResearchReportView(_real_service(tmp_path))
    try:
        view.context = context
        view._loaded_request_context = context
        view._loaded_report = report
        view._sync_original_rank_actions()
        assert not view.open_latest_rank_research_button.isHidden()
        assert view.open_latest_rank_research_button.text() == "查看目前個股行情與資料（獨立研究）"
        assert not view.open_latest_rank_research_button.isEnabled()
        assert view.request_latest_research() is False
    finally:
        view.close()


def test_market_status_and_position_quote_dates_render_separately(tmp_path: Path) -> None:
    view = StockResearchReportView(_real_service(tmp_path))
    view._render_market_status(
        StockMarketStatusSnapshotDTO(
            status="partial",
            listing_status="listed",
            market="上市",
            name="台積電",
            trading_restrictions=(
                StockTradingRestrictionDTO(
                    restriction_type="注意股票",
                    restriction_state="active",
                    effective_from="2026-10-03",
                    effective_to="2026-10-04",
                    resumed_on="",
                    published_date="2026-10-02",
                    notice_reference="notice-2330",
                    source_id="mops-status-2330",
                    details="來源公告註記",
                ),
            ),
            status_evidence=(
                StockMarketStatusEvidenceDTO(
                    evidence_type="listing_status",
                    source_id="exchange-status-2330",
                    observed_at="2026-10-04T09:00:00+08:00",
                    published_date="2026-10-02",
                    effective_from="2026-10-02",
                    source_data_dates=("2026-10-02",),
                    notice_reference="listing-notice-2330",
                ),
            ),
            source_ids=("exchange-status-2330", "mops-status-2330"),
            source_data_dates=("2026-10-02",),
            observed_at="2026-10-04T09:00:00+08:00",
            source_warnings=("部分市場限制來源沒有回應。",),
            partial_failure=True,
            scope="current_only",
            pit_eligible=False,
            limitations=("現況證據不能回填歷史。",),
        )
    )
    status_text = view.market_status_label.text()
    evidence_text = view.market_status_evidence_label.text()
    assert "部分來源可用" in status_text
    assert "上市狀態：已上市" in status_text
    assert "範圍：current_only" in status_text
    assert "可用於歷史 PIT：否" in status_text
    assert "公告日：2026-10-02" in status_text
    assert "有效期間：2026-10-03 至 2026-10-04" in status_text
    assert "不代表交易建議" in status_text
    assert "公告日：2026-10-02" in evidence_text
    assert "資料日：2026-10-02" in evidence_text
    assert "來源警示：部分市場限制來源沒有回應。" in status_text
    assert "部分來源讀取失敗" in status_text

    view._render_position(
        StockPositionSnapshotDTO(
            is_holding=True,
            position_as_of="2026-10-04",
            quote_data_date="2026-10-02",
            quote_available_at="",
            quantity=Decimal("1000"),
            average_cost=Decimal("99.50"),
            current_price=Decimal("100.00"),
            unrealized_pnl=Decimal("500.00"),
            last_trade_date="2026-10-03",
        )
    )
    position_page = view.tabs.widget(4).widget()
    tables = position_page.findChildren(QTableView)
    assert tables
    model = tables[0].model()
    rows = {
        str(model.index(row, 0).data()): str(model.index(row, 1).data())
        for row in range(model.rowCount())
    }
    assert rows["持倉讀取日"] == "2026-10-04"
    assert rows["行情資料日"] == "2026-10-02"
    assert rows["行情可得時間"] == "來源未提供"
    assert rows["最後交易日"] == "2026-10-03"
    assert rows["持倉讀取日"] != rows["最後交易日"]
    view.close()


def test_position_first_screen_summary_uses_existing_values_and_localizes_statuses(
    tmp_path: Path,
) -> None:
    view = StockResearchReportView(_real_service(tmp_path))
    try:
        view._render_position(
            StockPositionSnapshotDTO(
                is_holding=True,
                position_as_of="2026-10-04",
                quote_data_date="2026-10-02",
                quantity=Decimal("1000"),
                average_cost=Decimal("99.50"),
                current_price=Decimal("100.00"),
                unrealized_pnl=Decimal("500.00"),
                unrealized_pnl_pct=Decimal("0.05025"),
                health_status="WATCH",
                health_label="待檢視",
                health_reasons=("condition_result_missing",),
                health_source_trace=("health-read:2330:2026-10-04",),
                exit_status="available",
                exit_reasons=("thesis_condition_observed",),
                exit_source_id="exit-read:2330",
                exit_available_at="2026-10-04T10:00:00+08:00",
                exit_research_only=True,
                exit_auto_action_allowed=False,
            )
        )
        page = view.tabs.widget(4).widget()
        summary = page.findChild(QGroupBox, "stockPositionRiskSummary")
        assert summary is not None
        cards = summary.layout().itemAt(0).layout()
        assert isinstance(cards, QGridLayout)
        assert cards.rowCount() == 2
        assert cards.columnCount() == 2
        assert cards.count() == 4
        assert cards.itemAtPosition(0, 0).widget().accessibleName() == "持倉速覽未實現損益卡片"
        assert cards.itemAtPosition(0, 1).widget().accessibleName() == "持倉速覽未實現損益率卡片"
        assert cards.itemAtPosition(1, 0).widget().accessibleName() == "持倉速覽健康狀態卡片"
        assert cards.itemAtPosition(1, 1).widget().accessibleName() == "持倉速覽退出分析卡片"
        pnl_value = summary.findChild(QLabel, "stockPositionSummaryValue_pnl")
        assert pnl_value.text() == "500.00"
        assert MIDNIGHT_ANALYST.market_up in pnl_value.styleSheet()
        assert summary.findChild(QLabel, "stockPositionSummaryValue_pnlPct").text() == "+5.02%"
        assert MIDNIGHT_ANALYST.market_up in summary.findChild(QLabel, "stockPositionSummaryValue_pnlPct").styleSheet()
        assert summary.findChild(QLabel, "stockPositionSummaryValue_health").text() == "待檢視（WATCH）"
        assert summary.findChild(QLabel, "stockPositionSummaryValue_exit").text() == "可用（available）"
        date_strip = summary.findChild(QLabel, "stockPositionSummaryDateStrip")
        assert date_strip is not None
        assert date_strip.accessibleName() == "本次持倉狀態與讀取日期"
        assert date_strip.text() == "持倉：持有中｜讀取日：2026-10-04｜行情資料日：2026-10-02"
        group_titles = {group.title() for group in page.findChildren(QGroupBox)}
        assert "持倉健康狀態｜待檢視（WATCH）" in group_titles
        assert "退出分析｜可用（available）" in group_titles
        page_text = "\n".join(label.text() for label in page.findChildren(QLabel))
        assert "健康狀態來源追蹤：health-read:2330:2026-10-04" in page_text
        assert "原始狀態碼：WATCH" in page_text
        assert "退出分析來源：exit-read:2330" in page_text
        assert "退出分析可得時間：2026-10-04T10:00:00+08:00" in page_text
        assert "允許自動動作：否" in page_text
        assert "Health source trace" not in page_text
    finally:
        view.close()


def test_position_summary_keeps_negative_and_missing_values_unknown(
    tmp_path: Path,
) -> None:
    view = StockResearchReportView(_real_service(tmp_path))
    try:
        view._render_position(
            StockPositionSnapshotDTO(
                is_holding=True,
                position_as_of="2026-10-04",
                unrealized_pnl=Decimal("-125.00"),
                unrealized_pnl_pct=Decimal("-0.125"),
                health_status="UNKNOWN",
                exit_status="unavailable",
            )
        )
        page = view.tabs.widget(4).widget()
        summary = page.findChild(QGroupBox, "stockPositionRiskSummary")
        assert summary is not None
        pnl_value = summary.findChild(QLabel, "stockPositionSummaryValue_pnl")
        assert pnl_value.text() == "-125.00"
        assert MIDNIGHT_ANALYST.market_down in pnl_value.styleSheet()
        assert summary.findChild(QLabel, "stockPositionSummaryValue_pnlPct").text() == "-12.50%"
        assert MIDNIGHT_ANALYST.market_down in summary.findChild(QLabel, "stockPositionSummaryValue_pnlPct").styleSheet()
        assert summary.findChild(QLabel, "stockPositionSummaryValue_health").text() == "未知（UNKNOWN）"
        assert summary.findChild(QLabel, "stockPositionSummaryValue_exit").text() == "不可用（unavailable）"
        date_strip = summary.findChild(QLabel, "stockPositionSummaryDateStrip")
        assert date_strip is not None
        assert date_strip.text() == "持倉：持有中｜讀取日：2026-10-04｜行情資料日：未提供"
        details = "\n".join(label.text() for label in page.findChildren(QLabel))
        assert "退出分析來源：未提供" in details
        assert "退出分析可得時間：未提供" in details
    finally:
        view.close()


def test_position_summary_missing_position_uses_localized_unavailable_copy(
    tmp_path: Path,
) -> None:
    view = StockResearchReportView(_real_service(tmp_path))
    try:
        view._render_position(None)
        page = view.tabs.widget(4).widget()
        copy = "\n".join(label.text() for label in page.findChildren(QLabel))
        assert page.findChild(QGroupBox, "stockPositionRiskSummary") is None
        assert "沒有此股票的持倉資料列" in copy
        assert "持倉健康狀態與退出分析" in copy
        assert "Health／Exit" not in copy
    finally:
        view.close()


def test_position_rerender_hides_stale_placeholder_before_deferred_delete(
    tmp_path: Path,
) -> None:
    app = _app()
    view = StockResearchReportView(_real_service(tmp_path))
    view.resize(860, 620)
    view._render_position(None)
    position_page = view.tabs.widget(4).widget()
    assert position_page is not None
    stale_label = next(
        label
        for label in position_page.findChildren(QLabel)
        if "沒有此股票的持倉資料列" in label.text()
    )

    view.tabs.setCurrentIndex(4)
    view.show()
    app.processEvents()
    assert stale_label.isVisible()

    view._render_position(
        StockPositionSnapshotDTO(
            is_holding=True,
            position_as_of="2026-10-05",
            quote_data_date="2026-10-02",
            quote_available_at="",
            quantity=Decimal("1000"),
            average_cost=Decimal("281"),
            current_price=Decimal("332"),
            unrealized_pnl=Decimal("51000"),
        )
    )

    # The clear-and-render slot must hide stale content before Qt processes deleteLater().
    assert stale_label.isHidden()
    assert stale_label.parentWidget() is not None
    assert "沒有此股票的持倉資料列" in stale_label.text()
    view.close()


def test_mainwindow_injects_current_restated_ml_registry_read_provider(
    tmp_path: Path,
    monkeypatch,
) -> None:
    app = _app()
    monkeypatch.setenv("DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("OUTPUT_ROOT", str(tmp_path / "output"))
    from app_module.stock_research_report_provider_adapters import (
        CurrentRestatedMLRunRegistry,
    )
    from ui_qt.main import MainWindow, _drain_qt_deferred_deletes

    window = MainWindow()
    try:
        assert isinstance(window.stock_research_ml_registry, CurrentRestatedMLRunRegistry)
        assert window.stock_research_report_service.ml_provider is (
            window.stock_research_ml_registry
        )
        assert callable(window.stock_research_report_service.ml_provider)
    finally:
        window.close()
        app.processEvents()
        _drain_qt_deferred_deletes(app, (window,))


@pytest.mark.parametrize(
    "registry_error_type",
    [
        pytest.param(
            "registry",
            id="registry-error",
        ),
        pytest.param(
            "output-boundary",
            id="output-boundary-error",
        ),
    ],
)
def test_mainwindow_keeps_rule_research_available_when_ml_registry_boundary_fails(
    tmp_path: Path,
    monkeypatch,
    registry_error_type: str,
) -> None:
    app = _app()
    monkeypatch.setenv("DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("OUTPUT_ROOT", str(tmp_path / "output"))
    from app_module.stock_research_report_provider_adapters import (
        CurrentRestatedMLRegistryError,
    )
    from data_module.ml_research_output_boundary import MLResearchOutputBoundaryError
    import ui_qt.main as qt_main
    import ui_qt.main_window_services as qt_main_services

    error_type = (
        CurrentRestatedMLRegistryError
        if registry_error_type == "registry"
        else MLResearchOutputBoundaryError
    )

    def fail_registry(*args: object, **kwargs: object) -> None:
        raise error_type("fixture path boundary failure")

    monkeypatch.setattr(qt_main_services, "CurrentRestatedMLRunRegistry", fail_registry)
    window = qt_main.MainWindow()
    try:
        assert window.stock_research_ml_registry is None
        assert window.stock_research_report_service is not None
        assert window.stock_research_report_service.ml_provider is None
        assert window.statusBar().currentMessage() == (
            "ML 模型登錄暫不可讀；個股規則研究仍可使用，ML 預測暫停。"
        )
        ml_snapshot = window.stock_research_report_service._read_ml(
            "2330", datetime.now().date(), {}
        )
        assert "ML 預測暫不可讀取" in "；".join(ml_snapshot.limitations)
    finally:
        window.close()
        app.processEvents()
        qt_main._drain_qt_deferred_deletes(app, (window,))


def test_search_return_uses_keyboard_and_keeps_accessible_status(tmp_path: Path) -> None:
    view = StockResearchReportView(_real_service(tmp_path))
    view.show()
    view.stock_search.setText("2330")
    QTest.keyClick(view.stock_search, Qt.Key_Return)
    _wait_for(view, lambda: "100" in view._summary_values["latest_price"].text())
    assert view.status_badge.accessibleDescription().startswith("報告狀態：")
    assert view.load_button.isEnabled()
    view.close()


def _report_for(code: str, price: str) -> StockResearchReportDTO:
    return StockResearchReportDTO(
        stock_code=code,
        stock_name=code,
        as_of="2026-09-08",
        generated_at=datetime.now().isoformat(timespec="seconds"),
        price_points=(
            StockPricePointDTO(
                data_date="2026-09-08",
                close_price=Decimal(price),
                source_id="fixture.price",
            ),
        ),
    )


@pytest.mark.parametrize(
    ("change", "expected_color"),
    [
        (Decimal("1.25"), MIDNIGHT_ANALYST.market_up),
        (Decimal("-1.25"), MIDNIGHT_ANALYST.market_down),
        (Decimal("0"), MIDNIGHT_ANALYST.market_flat),
        (None, MIDNIGHT_ANALYST.market_flat),
        (Decimal("NaN"), MIDNIGHT_ANALYST.market_flat),
    ],
)
def test_quote_summary_uses_original_daily_change_for_direction_color(
    change: Decimal | None, expected_color: str
) -> None:
    _app()
    view = StockResearchReportView(SimpleNamespace())
    report = _report_for("A", "10")
    point = replace(report.price_points[-1], change=change)
    report = replace(report, price_points=(point,))

    view._render_report(report)

    change_text = _decimal_text(change) if change is not None else "未知"
    rendered = view.quote_summary_label.text()
    assert f'<span style="color: {expected_color};">漲跌 {change_text} TWD</span>' in rendered
    assert (
        f'<span style="color: {MIDNIGHT_ANALYST.market_flat};">'
        "｜行情日 2026-09-08</span>"
    ) in rendered
    description = view.quote_summary_label.accessibleDescription()
    assert description == (
        f"收盤 10.00 TWD｜漲跌 {change_text} TWD｜行情日 2026-09-08｜"
        "來源：fixture.price｜可得時間：未提供｜品質：observed"
    )
    assert view.quote_panel.toolTip() == description
    view.close()


def test_quote_summary_direction_color_resets_when_cross_stock_load_fails() -> None:
    _app()
    view = StockResearchReportView(SimpleNamespace())
    report = _report_for("A", "10")
    point = replace(report.price_points[-1], change=Decimal("1"))
    view._active_code = "A"
    view._request_id = 1
    view._render_report(replace(report, price_points=(point,)))
    assert f"color: {MIDNIGHT_ANALYST.market_up};" in view.quote_summary_label.text()

    view._active_code = "B"
    view._request_id = 2
    view._set_loading_state("B")
    assert f"color: {MIDNIGHT_ANALYST.market_flat};" in view.quote_summary_label.text()
    view._on_report_error(2, "B", "source unavailable")
    assert f"color: {MIDNIGHT_ANALYST.market_flat};" in view.quote_summary_label.text()
    assert view.quote_summary_label.accessibleDescription() == (
        "收盤 未知 TWD｜漲跌 未知 TWD｜行情日 未知｜"
        "來源：未提供｜可得時間：未提供｜品質：未提供"
    )
    view.close()


def _chart_report(
    code: str,
    as_of: str,
    dates: tuple[str, ...],
    *,
    source_context: dict[str, str] | None = None,
) -> StockResearchReportDTO:
    points = tuple(
        StockPricePointDTO(
            data_date=data_date,
            open_price=Decimal("10")
            + Decimal(index)
            + Decimal("0.123456789123456789"),
            high_price=Decimal("10")
            + Decimal(index)
            + Decimal("0.987654321987654321"),
            low_price=Decimal("10")
            + Decimal(index)
            + Decimal("0.111111111111111111"),
            close_price=Decimal("10")
            + Decimal(index)
            + Decimal("0.456789123456789123"),
            change=Decimal("0.123456789123456789"),
            volume=9_876_543_210 + index,
            turnover=Decimal("123456789.123456789") + Decimal(index),
            source_id="sqlite.daily_prices",
        )
        for index, data_date in enumerate(dates)
    )
    return StockResearchReportDTO(
        stock_code=code,
        stock_name=code,
        as_of=as_of,
        sources=(
            StockReportSourceDTO(
                source_id="sqlite.daily_prices",
                source_label="每日價格",
            ),
        ),
        price_points=points,
        research_context=source_context or {},
    )


@pytest.mark.parametrize(
    ("open_price", "close_price", "expected_color"),
    (
        ("10", "11", MIDNIGHT_ANALYST.market_up),
        ("11", "10", MIDNIGHT_ANALYST.market_down),
        ("10", "10", MIDNIGHT_ANALYST.market_flat),
    ),
)
def test_price_direction_color_uses_taiwan_market_convention(
    open_price: str,
    close_price: str,
    expected_color: str,
) -> None:
    assert _price_direction_color(
        Decimal(open_price), Decimal(close_price)
    ) == expected_color


def test_incomplete_ohlc_keeps_close_line_and_does_not_infer_direction() -> None:
    app = _app()
    exact_close = Decimal("10.456789123456789123")
    points = (
        StockPricePointDTO(
            data_date="2026-09-07",
            open_price=Decimal("10"),
            high_price=Decimal("11"),
            low_price=Decimal("9"),
            close_price=Decimal("10.25"),
            volume=100,
            source_id="sqlite.daily_prices",
        ),
        StockPricePointDTO(
            data_date="2026-09-08",
            open_price=None,
            high_price=Decimal("11"),
            low_price=Decimal("9"),
            close_price=exact_close,
            volume=200,
            source_id="sqlite.daily_prices",
        ),
    )
    chart = StockPriceChartWidget()
    chart.set_points(points)
    chart.resize(500, 240)
    chart.show()
    app.processEvents()

    assert chart.display_mode == "close"
    assert "收盤價走勢" in chart.toolTip()
    assert "K 線與成交量" not in chart.toolTip()
    point_tooltip = chart._point_tooltip(points[1])
    assert "收：10.456789123456789123" in point_tooltip
    assert "OHLC 完整度：缺件（缺開盤價）" in point_tooltip
    assert "資料列品質：observed（與 OHLC 欄位完整度分開判讀）" in point_tooltip
    degraded_tooltip = chart._point_tooltip(replace(points[1], quality="degraded"))
    assert "資料列品質：degraded（與 OHLC 欄位完整度分開判讀）" in degraded_tooltip
    assert "OHLC 完整度：完整 1/2，部分缺欄 1，全空 0" in chart.toolTip()
    assert chart._points[1].close_price == exact_close
    assert chart._points[1].source_id == "sqlite.daily_prices"
    assert not chart.grab().isNull()
    chart.close()


def test_chart_display_indicators_use_decimal_warmup_and_reset_at_price_gaps() -> None:
    increasing = tuple(Decimal(100 + index) for index in range(60))
    series = derive_display_indicators(increasing)
    assert series.rsi14[:14] == (None,) * 14
    assert series.rsi14[14] == Decimal(100)
    assert series.macd[:25] == (None,) * 25
    assert series.macd[25] is not None and series.macd[25] > 0
    assert series.signal[:33] == (None,) * 33
    assert series.signal[33] is not None
    assert series.histogram[33] == series.macd[33] - series.signal[33]

    with_gap = increasing[:20] + (None,) + increasing[21:]
    gap_series = derive_display_indicators(with_gap)
    assert gap_series.rsi14[19] is not None
    assert gap_series.rsi14[20] is None
    assert gap_series.rsi14[34] is None
    assert gap_series.rsi14[35] == Decimal(100)
    assert gap_series.macd[45] is None
    assert gap_series.macd[46] is not None

    flat = derive_display_indicators((Decimal(50),) * 40)
    assert flat.rsi14[14] == Decimal(50)
    assert flat.macd[25] == Decimal(0)
    assert flat.signal[33] == Decimal(0)


def test_stock_chart_shows_rsi_macd_for_slice_using_full_source_warmup() -> None:
    app = _app()
    points = tuple(
        StockPricePointDTO(
            data_date=(datetime(2026, 1, 1) + timedelta(days=index)).date().isoformat(),
            open_price=Decimal(100 + index),
            high_price=Decimal(102 + index),
            low_price=Decimal(99 + index),
            close_price=Decimal(101 + index),
            volume=1000 + index,
        )
        for index in range(40)
    )
    chart = StockPriceChartWidget(show_indicators=True)
    chart.set_indicator_source_points(points)
    chart.set_points(points[-10:])
    chart.resize(640, 520)
    chart.show()
    app.processEvents()
    try:
        assert chart.display_mode == "ohlc_volume"
        assert chart._indicators_by_date[points[-1].data_date][0] == Decimal(100)
        assert chart._indicators_by_date[points[-1].data_date][2] is not None
        chart._select_point(0)
        assert "圖表衍生觀察（只用同源收盤價）" in chart.toolTip()
        assert "RSI(14)：100" in chart.toolTip()
        assert "MACD(12,26,9)" in chart.toolTip()
        assert not chart.grab().isNull()
    finally:
        chart.close()


def _price_page_table(view: StockResearchReportView) -> QTableView | None:
    layout = view._page_layouts["price"]
    for index in range(layout.count()):
        widget = layout.itemAt(index).widget()
        if widget is None:
            continue
        if (
            isinstance(widget, QTableView)
            and widget.objectName() == "stockResearchPriceHistoryTable"
        ):
            return widget
        table = widget.findChild(QTableView, "stockResearchPriceHistoryTable")
        if table is not None:
            return table
    return None


def test_price_projection_drives_exact_table_and_native_chart_at_cutoff() -> None:
    _app()
    context = ResearchStockContextDTO(
        stock_code="2330",
        decision_date="2026-09-07",
    )
    report = _chart_report(
        "2330",
        "2026-09-07",
        ("2026-09-06", "2026-09-07", "2026-09-08"),
        source_context={"decision_date": "2026-09-07"},
    )
    report = replace(
        report,
        price_points=(
            replace(report.price_points[0], open_price=None),
            *report.price_points[1:],
        ),
    )
    view = StockResearchReportView(SimpleNamespace())
    view._active_code = "2330"
    view._loaded_request_context = context
    view._render_price(report)

    chart = next(
        widget
        for index in range(view._page_layouts["price"].count())
        if isinstance(
            (widget := view._page_layouts["price"].itemAt(index).widget()),
            StockPriceChartWidget,
        )
    )
    assert tuple(point.data_date for point in chart._points) == (
        "2026-09-06",
        "2026-09-07",
    )
    table = _price_page_table(view)
    assert table is not None and table.model() is not None
    model = table.model()
    assert model.rowCount() == 2
    assert model.columnCount() == 6
    assert model.index(0, 0).data() == "2026-09-07"
    assert model.index(0, 1).data() == "11.46"
    assert model.index(0, 2).data() == "—（未提供）"
    assert model.index(0, 3).data() == "—（未提供）"
    assert model.index(0, 5).data() == "9,876,543,211"
    exact_details = model.index(0, 1).data(Qt.ToolTipRole)
    assert "開 11.123456789123456789" in exact_details
    assert "高 11.987654321987654321" in exact_details
    assert "低 11.111111111111111111" in exact_details
    assert "成交額 123,456,790.123456789" in exact_details
    assert "收 11.456789123456789123" in exact_details
    incomplete_details = model.index(1, 1).data(Qt.ToolTipRole)
    assert "OHLC 完整度：缺件（缺開盤價）" in incomplete_details
    assert "資料列品質：observed（與 OHLC 欄位完整度分開判讀）" in incomplete_details
    assert model.index(1, 0).data() == "2026-09-06"

    tooltip = chart._point_tooltip(chart._points[-1])
    assert "11.123456789123456789" in tooltip
    assert "9,876,543,211" in tooltip
    assert "來源：" not in tooltip
    assert "可得時間：" not in tooltip
    assert "SHA-256" not in tooltip

    metadata = next(
        widget
        for index in range(view._page_layouts["price"].count())
        if isinstance(
            (widget := view._page_layouts["price"].itemAt(index).widget()),
            QLabel,
        )
        and widget.objectName() == "stockResearchPriceChartRange"
    )
    assert "截止日：2026-09-07" in metadata.text()
    assert "每日價格" in metadata.text()
    assert "OHLC 完整度：完整 1/2，部分缺欄 1，全空 0" in metadata.text()
    assert "可得時間：未知（來源未提供）" in metadata.text()
    assert "歷史可得性（PIT）尚未核證" in metadata.text()
    assert "價格列指紋核對：unknown" in metadata.toolTip()
    assert "歷史 PIT 核證：not eligible" in metadata.toolTip()
    view.close()


@pytest.mark.parametrize("failure_stage", ["constructor", "set_points"])
def test_native_chart_failure_keeps_projected_exact_price_table(
    failure_stage: str,
    monkeypatch,
) -> None:
    _app()
    report = _chart_report("2330", "2026-09-07", ("2026-09-07",))
    if failure_stage == "constructor":
        def _fail_constructor(*_args, **_kwargs):
            raise RuntimeError("native constructor failed")

        monkeypatch.setattr(
            "ui_qt.views.stock_research_report_view.StockPriceChartWidget",
            _fail_constructor,
        )
    else:
        def _fail_set_points(_self, _points) -> None:
            raise RuntimeError("native set_points failed")

        monkeypatch.setattr(StockPriceChartWidget, "set_points", _fail_set_points)

    view = StockResearchReportView(SimpleNamespace())
    view._active_code = "2330"
    view._render_price(report)

    fallback = next(
        widget
        for index in range(view._page_layouts["price"].count())
        if isinstance(
            (widget := view._page_layouts["price"].itemAt(index).widget()),
            QLabel,
        )
        and widget.objectName() == "stockResearchPriceChartFallback"
    )
    assert "仍保留同一投影的精確價格資料" in fallback.text()
    assert fallback.toolTip() == f"native {failure_stage} failed"
    table = _price_page_table(view)
    assert table is not None and table.model() is not None
    assert table.model().rowCount() == 1
    assert table.model().index(0, 1).data() == "10.46"
    assert "收 10.456789123456789123" in table.model().index(0, 1).data(Qt.ToolTipRole)
    view.close()


def test_source_pin_rejection_hides_old_chart_and_table_values() -> None:
    _app()
    view = StockResearchReportView(SimpleNamespace())
    view._active_code = "2330"
    valid_report = _chart_report("2330", "2026-09-07", ("2026-09-07",))
    view._render_price(valid_report)
    assert _price_page_table(view) is not None

    context = ResearchStockContextDTO(
        stock_code="2330",
        decision_date="2026-09-07",
        result_id="expected-result",
    )
    mismatched_report = _chart_report(
        "2330",
        "2026-09-07",
        ("2026-09-07",),
        source_context={
            "decision_date": "2026-09-07",
            "result_id": "different-result",
        },
    )
    view._loaded_request_context = context
    view._render_price(mismatched_report)

    assert _price_page_table(view) is None
    labels = [
        view._page_layouts["price"].itemAt(index).widget()
        for index in range(view._page_layouts["price"].count())
    ]
    failure_panel = next(
        widget
        for widget in labels
        if widget is not None and widget.toolTip() == "source_context_pin_mismatch"
    )
    assert "股號、日期或來源核對失敗" in failure_panel.text()
    assert "different-result" not in failure_panel.text()
    view.close()


def test_report_load_rejects_wrong_stock_and_pinned_date_before_summary() -> None:
    _app()
    view = StockResearchReportView(SimpleNamespace())
    view._active_code = "2330"
    view._request_id = 4
    loaded: list[StockResearchReportDTO] = []
    failures: list[str] = []
    view.reportLoaded.connect(loaded.append)
    view.reportFailed.connect(failures.append)

    view._on_report_loaded(4, "2330", _report_for("2317", "100"))
    assert loaded == []
    assert failures and "報告股票代碼不符" in failures[-1]
    assert view._loaded_report is None

    context = ResearchStockContextDTO(
        stock_code="2330",
        decision_date="2026-09-07",
        source_kind="recommendation",
    )
    view.context = context
    view._request_id = 5
    view._on_report_loaded(
        5,
        "2330",
        _chart_report("2330", "2026-09-08", ("2026-09-08",)),
        context,
    )
    assert loaded == []
    assert failures and "報告資料日不符" in failures[-1]
    assert view._loaded_report is None
    view.close()


def test_saved_source_a_b_a_restores_cutoffs_and_current_scope_uses_report_date() -> None:
    _app()
    view = StockResearchReportView(SimpleNamespace())
    view._active_code = "2330"
    view.tabs.setCurrentIndex(1)

    scenarios = (
        (
            ResearchStockContextDTO(
                stock_code="2330",
                decision_date="2026-09-06",
                result_id="saved-A",
                source_id="saved-A",
                source_kind="recommendation",
                ml_scope_mode="selected_saved_decision",
            ),
            "2026-09-06",
            ("2026-09-05", "2026-09-06", "2026-09-07"),
            ("2026-09-05", "2026-09-06"),
        ),
        (
            ResearchStockContextDTO(
                stock_code="2330",
                decision_date="2026-09-05",
                result_id="saved-B",
                source_id="saved-B",
                source_kind="recommendation",
                ml_scope_mode="selected_saved_decision",
            ),
            "2026-09-05",
            ("2026-09-04", "2026-09-05", "2026-09-06"),
            ("2026-09-04", "2026-09-05"),
        ),
        (
            ResearchStockContextDTO(
                stock_code="2330",
                decision_date="2026-09-06",
                result_id="saved-A",
                source_id="saved-A",
                source_kind="recommendation",
                ml_scope_mode="selected_saved_decision",
            ),
            "2026-09-06",
            ("2026-09-05", "2026-09-06", "2026-09-07"),
            ("2026-09-05", "2026-09-06"),
        ),
        (
            ResearchStockContextDTO(
                stock_code="2330",
                decision_date="2026-09-05",
                ml_scope_mode="current_stock_research",
            ),
            "2026-09-07",
            ("2026-09-05", "2026-09-06", "2026-09-07"),
            ("2026-09-05", "2026-09-06", "2026-09-07"),
        ),
    )

    for request_id, (context, as_of, dates, expected_dates) in enumerate(
        scenarios,
        start=1,
    ):
        source_context = {
            key: value
            for key, value in (
                ("decision_date", context.decision_date),
                ("result_id", context.result_id),
                ("source_id", context.source_id),
                ("source_kind", context.source_kind),
                ("ml_scope_mode", context.ml_scope_mode),
            )
            if value
        }
        report = _chart_report(
            "2330",
            as_of,
            dates,
            source_context=source_context,
        )
        view.context = context
        view._active_code = "2330"
        view._request_id = request_id
        view._on_report_loaded(request_id, "2330", report, context)

        chart = next(
            widget
            for index in range(view._page_layouts["price"].count())
            if isinstance(
                (widget := view._page_layouts["price"].itemAt(index).widget()),
                StockPriceChartWidget,
            )
        )
        assert tuple(point.data_date for point in chart._points) == expected_dates
        table = _price_page_table(view)
        assert table is not None and table.model() is not None
        assert tuple(
            table.model().index(row, 0).data()
            for row in range(table.model().rowCount())
        ) == tuple(reversed(expected_dates))
    view.close()


def test_missing_change_direction_is_not_presented_as_a_rise() -> None:
    point = StockPricePointDTO(
        data_date="2026-09-21",
        close_price=Decimal("170"),
        change=None,
    )

    assert _price_change_text((point,)) == "漲跌資料或方向不足，無法確認。"


def test_old_worker_result_cannot_replace_new_stock() -> None:
    class RaceService:
        def read_report(self, stock_code, *, context=None, cancel_callback=None):
            del context, cancel_callback
            if stock_code == "A":
                time.sleep(0.12)
                return _report_for("A", "1")
            time.sleep(0.01)
            return _report_for("B", "2")

    view = StockResearchReportView(RaceService())
    view.show()
    view.stock_search.setText("A")
    view._load_from_search()
    QTest.qWait(15)
    view.stock_search.setText("B")
    view._load_from_search()
    _wait_for(view, lambda: "2" in view._summary_values["latest_price"].text())
    assert view.identity_label.text().startswith("B")
    assert "2" in view._summary_values["latest_price"].text()
    _wait_for(view, lambda: not view.is_busy())
    view.close()


def test_late_started_signal_cannot_replace_new_stock_status(tmp_path: Path) -> None:
    view = StockResearchReportView(_real_service(tmp_path))
    view._request_id = 2
    view._active_code = "B"
    view._set_status("B 已完成", "observed")

    view._on_report_started(1, "A")

    assert view.status_label.text() == "B 已完成"
    view.close()


def _stock_search_view_with_registry(tmp_path: Path) -> StockResearchReportView:
    registry = tmp_path / "companies.csv"
    registry.write_text(
        "industry_category,stock_id,stock_name,type,date,download_time\n"
        "半導體,2330,台積電,上市,20261027,2026-10-27\n"
        "半導體,2331,台積電測試,上市,20261027,2026-10-27\n"
        "電子,2317,鴻海股份有限公司,上市,20261027,2026-10-27\n"
        "電子,2317,鴻海,上市,20261027,2026-10-27\n"
        "其他電子,2317,鴻海,上市,20261026,2026-10-26\n"
        "ETF,00679B,元大美債20年,上市,20261027,2026-10-27\n"
        "ETF,1234,Series 00679B Index,上市,20261027,2026-10-27\n",
        encoding="utf-8-sig",
    )
    config = SimpleNamespace(meta_data_dir=tmp_path)
    return StockResearchReportView(SimpleNamespace(config=config))


def test_stock_search_resolves_unique_company_name_after_confirmation(tmp_path, monkeypatch) -> None:
    _app()
    view = _stock_search_view_with_registry(tmp_path)
    requested: list[str] = []
    prompts: list[str] = []
    view._load_stock = requested.append

    def confirm(_parent, _title, message, *_args):
        prompts.append(message)
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", confirm)
    view.stock_search.setText("鴻海")
    view._load_from_search()

    assert requested == ["2317"]
    assert prompts and "鴻海" in prompts[0] and "2317" in prompts[0]
    assert "鴻海、鴻海股份有限公司" in prompts[0]
    view.close()


def test_stock_search_unique_name_declined_by_user_does_not_load(tmp_path, monkeypatch) -> None:
    _app()
    view = _stock_search_view_with_registry(tmp_path)
    requested: list[str] = []
    view._load_stock = requested.append
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *_args: QMessageBox.StandardButton.No,
    )
    view.stock_search.setText("鴻海")

    view._load_from_search()

    assert requested == []
    view.close()


def test_stock_search_lists_ambiguous_company_matches_without_loading(tmp_path) -> None:
    _app()
    view = _stock_search_view_with_registry(tmp_path)
    requested: list[str] = []
    view._load_stock = requested.append
    view.stock_search.setText("台積電")

    view._load_from_search()

    assert requested == []
    assert "名稱符合多筆" in view.status_label.text()
    assert "2330" in view.status_label.text()
    assert "2331" in view.status_label.text()
    view.close()


def test_stock_search_shows_recoverable_message_for_unknown_cjk_name(tmp_path) -> None:
    _app()
    view = _stock_search_view_with_registry(tmp_path)
    requested: list[str] = []
    view._load_stock = requested.append
    view.stock_search.setText("不存在的公司")

    view._load_from_search()

    assert requested == []
    assert "找不到" in view.status_label.text()
    assert "完整股票代號" in view.status_label.text()
    view.close()


def test_stock_search_keeps_stock_code_direct_load_path(tmp_path) -> None:
    _app()
    view = _stock_search_view_with_registry(tmp_path)
    requested: list[str] = []
    view._load_stock = requested.append
    view.stock_search.setText("2330")

    view._load_from_search()

    assert requested == ["2330"]
    view.close()


def test_stock_search_exact_alphanumeric_registry_code_precedes_name_match(
    tmp_path, monkeypatch
) -> None:
    _app()
    view = _stock_search_view_with_registry(tmp_path)
    requested: list[str] = []
    prompted: list[bool] = []
    view._load_stock = requested.append
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *_args: prompted.append(True) or QMessageBox.StandardButton.Yes,
    )
    view.stock_search.setText("00679B")

    view._load_from_search()

    assert requested == ["00679B"]
    assert prompted == []
    view.close()


def test_stock_name_search_still_obeys_theme_source_identity_guard(
    tmp_path, monkeypatch
) -> None:
    _app()
    view = _stock_search_view_with_registry(tmp_path)
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *_args: QMessageBox.StandardButton.Yes,
    )
    context = ResearchStockContextDTO(
        stock_code="2330",
        stock_name="台積電",
        data_date="2026-10-16",
        source_snapshot_id="a" * 64,
        source_snapshot_hash="a" * 64,
        source_id="local.theme_research_snapshot",
        source_version="a" * 64,
        mapping_version="2026-10-15",
        source_kind="industry_theme_snapshot",
        source_workspace="market_explore",
        source_label="自選題材版本",
    )
    view.context = context
    view.stock_search.setText("鴻海")

    view._load_from_search()

    assert view.context is context
    assert view.stock_search.text() == "2330"
    assert "已拒絕切換" in view.status_label.text()
    view.close()


def test_cross_stock_loading_clears_old_report_before_advanced_tab_is_opened() -> None:
    view = StockResearchReportView(SimpleNamespace())
    view.show()
    view._active_code = "A"
    view._request_id = 1
    view._render_report(_report_for("A", "1"))
    view.tabs.setCurrentIndex(1)
    _app().processEvents()

    view._active_code = "B"
    view._request_id = 2
    view._set_loading_state("B")
    assert view._loaded_report is None
    assert "A" not in view.identity_label.text()
    assert view._page_layouts["price"].count() == 2

    view.tabs.setCurrentIndex(1)
    _app().processEvents()
    view._on_report_error(2, "B", "B report unavailable")
    assert view._loaded_report is None
    assert "B" in view.identity_label.text()
    assert "B report unavailable" in view.summary_focus.reasons_label.text()
    assert "1" not in view._summary_values["latest_price"].text()
    view.close()


def test_same_stock_reload_marks_last_good_data_and_keeps_it_on_failure() -> None:
    view = StockResearchReportView(SimpleNamespace())
    view.show()
    report = _report_for("A", "1")
    view._active_code = "A"
    view._request_id = 1
    view._render_report(report)

    view._request_id = 2
    view._set_loading_state("A")
    assert view._loaded_report is report
    assert "上次可用資料 2026-09-08" in view.identity_label.text()
    assert "1" in view._summary_values["latest_price"].text()

    view._on_report_error(2, "A", "temporary source failure")
    assert view._loaded_report is report
    assert "上次可用資料" in view.summary_focus.reasons_label.text()
    assert "temporary source failure" in view.summary_focus.reasons_label.text()
    assert "1" in view._summary_values["latest_price"].text()
    view.close()


def test_report_dialog_title_tracks_internal_stock_switch() -> None:
    class Service:
        def read_report(self, stock_code, *, context=None, cancel_callback=None):
            del context, cancel_callback
            return _report_for(str(stock_code), "1")

    dialog = StockResearchReportDialog(
        Service(),
        ResearchStockContextDTO(stock_code="A", stock_name="A"),
    )
    dialog.report_view.activeStockChanged.emit("B")
    assert dialog.windowTitle() == "個股研究報告｜B"
    dialog.report_view.request_close()
    dialog.close()


def test_context_path_keeps_daily_summary_compact_and_full_trace_in_advanced_source() -> None:
    context = ResearchStockContextDTO(
        stock_code="2330",
        stock_name="台積電",
        decision_date="2026-09-14",
        data_date="2026-09-13",
        result_id="result-2330",
        source_snapshot_id="snapshot-2330",
        source_snapshot_hash="hash-2330",
        source_id="recommendation-run",
        source_version="recommendation-v5",
        mapping_source_id="twse-symbol-map",
        mapping_version="mapping-2026-09",
        mapping_observed_date="2026-09-15",
        profile_id="balanced",
        profile_version="balanced-v2",
        source_kind="recommendation",
        source_label="每日推薦",
        source_workspace="recommendation",
    )
    view = StockResearchReportView(SimpleNamespace(), context)
    view.show()
    _app().processEvents()

    daily_text = view.context_path_label.text()
    assert "來源：每日推薦" in daily_text
    assert "決策日：2026-09-14" in daily_text
    assert "資料日：2026-09-13" in daily_text
    assert "source_snapshot_id" not in daily_text
    assert "mapping_version" not in daily_text

    full_trace = view.context_path_label.toolTip()
    assert "市場總覽 →" in full_trace
    assert "source_snapshot_id：snapshot-2330" in full_trace
    assert "source_snapshot_hash：hash-2330" in full_trace
    assert "source_version：recommendation-v5" in full_trace
    assert "mapping_version：mapping-2026-09" in full_trace
    assert "stockResearchSourceTrace" in view.summary_source_trace_label.objectName()
    assert "mapping_version：mapping-2026-09" in view.summary_source_trace_label.text()
    view.close()


@pytest.mark.parametrize("source_kind,source_label", [
    ("official_price_saved_selection", "股價條件選股決策日 2026-11-04；個股行情另讀，來源可得時間未知"),
    ("official_revenue_saved_selection", "月營收選股決策日 2026-11-04；個股行情另讀，來源可得時間未知"),
])
def test_screener_origin_remains_visible_and_chart_is_current(source_kind, source_label) -> None:
    context = ResearchStockContextDTO(
        stock_code="2330", source_kind=source_kind, source_label=source_label,
        source_workspace="recommendation", ml_scope_mode="current_stock_research",
    )
    view = StockResearchReportView(SimpleNamespace(), context)
    view.show()
    _app().processEvents()
    assert view.header_details.isHidden()
    assert view.screener_origin_notice.isVisible()
    assert source_label in view.screener_origin_notice.text()
    assert "未以目前資料重新驗證原選股結果" in view.screener_origin_notice.text()
    assert view._overview_version_identity() == "目前一般個股研究（非原選股版本行情）"
    view.context = ResearchStockContextDTO(stock_code="2330", source_kind="explicit_latest_stock_research")
    view._render_context_path()
    assert view.screener_origin_notice.isHidden()
    view.close()


def test_saved_source_read_failure_is_not_reported_as_empty() -> None:
    _app()

    def fail_reader(*_args, **_kwargs):
        raise OSError("synthetic failure")

    view = StockResearchReportView(SimpleNamespace(read_saved_source_options=fail_reader))
    report = _report_for("1477", "123")
    try:
        view._loaded_report = report
        view._render_decision(report)
        assert "無法讀取" in view.saved_source_status_label.text()
        assert not view.saved_source_combo.isEnabled()
        assert (report.stock_code, report.as_of) not in view._deferred_saved_source_options
    finally:
        view.close()


def test_saved_snapshot_does_not_load_current_source_options() -> None:
    _app()
    calls = []

    def reader(*args, **kwargs):
        calls.append((args, kwargs))
        return ()

    view = StockResearchReportView(SimpleNamespace(read_saved_source_options=reader))
    report = _report_for("1477", "123")
    try:
        view._saved_snapshot_only = True
        view._loaded_report = report
        view._render_decision(report)
        assert calls == []
        assert "保存快照未提供" in view.saved_source_status_label.text()
        assert not view.saved_source_combo.isEnabled()
    finally:
        view.close()


def test_current_ml_scope_switch_keeps_exact_saved_advice_identity() -> None:
    app = _app()
    saved = ResearchStockContextDTO(
        stock_code="1477",
        stock_name="聚陽",
        decision_date="2026-09-23",
        data_date="2026-09-22",
        result_id="rec-1477-exact",
        identity_status="linked",
        source_snapshot_id="snapshot-1477",
        source_snapshot_hash="sha256:" + "a" * 64,
        source_id="rec-1477-exact",
        source_kind="recommendation",
        source_label="已保存篩選紀錄／未入選",
        source_workspace="recommendation",
        ml_scope_mode="selected_saved_decision",
    )
    view = StockResearchReportView(SimpleNamespace())
    view.context = saved
    view._saved_decision_context = saved
    view._active_code = "1477"
    view._loaded_report = _report_for("1477", "123")
    view._load_stock = lambda _code: None
    view._render_decision(view._loaded_report)
    view.tabs.setCurrentIndex(5)
    view.show()
    app.processEvents()
    assert view.current_ml_mode_button.isVisible()
    assert view.current_ml_mode_button.isEnabled()
    QTest.mouseClick(view.current_ml_mode_button, Qt.LeftButton)

    assert view.context is not None
    assert view.context.ml_scope_mode == "current_stock_research"
    assert view.context.result_id == saved.result_id
    assert view.context.decision_date == saved.decision_date
    assert view.context.source_snapshot_id == saved.source_snapshot_id
    assert view.context.source_snapshot_hash == saved.source_snapshot_hash
    assert "不合併保存 Advice" in view.context_path_label.text()
    current_context = view.context

    view._render_decision(view._loaded_report)
    app.processEvents()
    assert view.saved_ml_mode_button.isVisible()
    assert view.saved_ml_mode_button.isEnabled()
    QTest.mouseClick(view.saved_ml_mode_button, Qt.LeftButton)

    assert view.context == saved
    assert view.context.ml_scope_mode == "selected_saved_decision"
    assert current_context.ml_scope_mode == "current_stock_research"
    assert view.context.ml_scope_mode == "selected_saved_decision"

    view.context = replace(view.context, stock_code="1101")
    view._active_code = "1101"
    view._loaded_report = _report_for("1101", "77")
    view._render_decision(view._loaded_report)
    app.processEvents()
    assert view.saved_ml_mode_button.isHidden()
    QTest.mouseClick(view.current_ml_mode_button, Qt.LeftButton)
    assert view._saved_decision_context == saved
    view._use_selected_saved_decision_mode()
    assert view._saved_decision_context == saved
    assert view.context.stock_code == "1101"
    assert view.context.ml_scope_mode == "current_stock_research"
    view.close()
    app.processEvents()


def test_新建研究頁從現況範圍可返回精確保存決策() -> None:
    app = _app()
    saved_context = ResearchStockContextDTO(
        stock_code="1477",
        stock_name="聚陽",
        decision_date="2026-09-23",
        data_date="2026-09-22",
        result_id="rec-1477-exact",
        identity_status="linked",
        source_snapshot_id="snapshot-1477",
        source_snapshot_hash="sha256:" + "a" * 64,
        source_id="rec-1477-exact",
        source_kind="recommendation",
        source_label="已保存篩選紀錄／未入選",
        source_workspace="recommendation",
        ml_scope_mode="selected_saved_decision",
    )
    current_context = replace(saved_context, ml_scope_mode="current_stock_research")
    view = StockResearchReportView(SimpleNamespace())
    view._load_stock = lambda _code: None
    view._active_code = "1477"

    # 這是新建的 view，只收到當下模式 DTO；不得依賴原 view 的暫存欄位。
    view.set_context(current_context)
    report = _report_for("1477", "123")
    view._loaded_report = report
    view._render_decision(report)
    view.tabs.setCurrentIndex(5)
    view.show()
    app.processEvents()

    expected_saved_context = replace(
        current_context,
        ml_scope_mode="selected_saved_decision",
    )
    assert view._saved_decision_context == expected_saved_context
    assert view.saved_ml_mode_button.isVisible()
    assert view.saved_ml_mode_button.isEnabled()
    QTest.mouseClick(view.saved_ml_mode_button, Qt.LeftButton)

    assert view.context == expected_saved_context
    assert view.context.result_id == saved_context.result_id
    assert view.context.decision_date == saved_context.decision_date
    assert view.context.data_date == saved_context.data_date
    assert view.context.source_id == saved_context.source_id
    assert view.context.source_snapshot_id == saved_context.source_snapshot_id
    assert view.context.source_snapshot_hash == saved_context.source_snapshot_hash
    view.close()
    app.processEvents()


def test_新建研究頁的現況context沒有result_id不建立保存備份() -> None:
    app = _app()
    view = StockResearchReportView(SimpleNamespace())
    view._load_stock = lambda _code: None
    view._active_code = "1477"
    view.set_context(
        ResearchStockContextDTO(
            stock_code="1477",
            stock_name="聚陽",
            ml_scope_mode="current_stock_research",
        )
    )
    report = _report_for("1477", "123")
    view._loaded_report = report
    view._render_decision(report)
    view.tabs.setCurrentIndex(5)
    view.show()
    app.processEvents()

    assert view._saved_decision_context is None
    assert view.saved_ml_mode_button.isHidden()
    view.close()
    app.processEvents()


def test_same_stock_source_change_clears_old_report_while_new_run_loads(monkeypatch) -> None:
    from ui_qt.views import stock_research_report_view as view_module

    class _Signal:
        def connect(self, _callback):
            return None

    class _PendingWorker:
        def __init__(self, _task):
            self.started = _Signal()
            self.finished = _Signal()
            self.error = _Signal()
            self.cancelled = _Signal()
            self.native_thread_finished = _Signal()

        def start(self):
            return None

        def isRunning(self):
            return False

    monkeypatch.setattr(view_module, "TaskWorker", _PendingWorker)
    first = ResearchStockContextDTO(
        stock_code="1477",
        decision_date="2026-09-23",
        data_date="2026-09-22",
        result_id="rec-first",
        source_snapshot_id="snapshot-first",
        source_snapshot_hash="sha256:" + "a" * 64,
        source_workspace="recommendation",
    )
    second = ResearchStockContextDTO(
        stock_code="1477",
        decision_date="2026-09-24",
        data_date="2026-09-23",
        result_id="rec-second",
        source_snapshot_id="snapshot-second",
        source_snapshot_hash="sha256:" + "b" * 64,
        source_workspace="recommendation",
    )
    view = StockResearchReportView(SimpleNamespace(), first)
    view._loaded_report = _report_for("1477", "123")
    view._loaded_context_identity = view._context_identity(first, "1477")

    view.set_context(second)

    assert view.context == second
    assert view._loaded_report is None
    assert view._loaded_context_identity is None
    assert "載入中" in view.summary_focus.conclusion_label.text()
    view.close()


def test_market_status_clears_on_switch_and_keeps_same_stock_last_good() -> None:
    app = _app()
    view = StockResearchReportView(SimpleNamespace())
    old_report = _report_for("1477", "123")
    view._active_code = "1477"
    view._loaded_report = old_report
    view._loaded_context_identity = view._context_identity(None, "1477")
    view._render_market_status(
        StockMarketStatusSnapshotDTO(
            status="available",
            listing_status="listed",
            market="上市",
            name="聚陽",
            source_ids=("status-source-1477",),
            source_data_dates=("2026-10-02",),
            observed_at="2026-10-04T09:00:00+08:00",
            scope="current_only",
            pit_eligible=False,
        )
    )

    view._set_loading_state("1477")
    assert "status-source-1477" in view.market_status_evidence_label.text()
    assert "重新載入中；以下內容是同一檔股票的上次可用資料。" in (
        view.summary_focus.conclusion_label.text()
    )
    view._on_report_cancelled(view._request_id, "1477")
    assert "status-source-1477" in view.market_status_evidence_label.text()
    assert "讀取已取消；畫面仍保留同一檔股票的上次可用資料。" in (
        view.summary_focus.conclusion_label.text()
    )

    view._request_id += 1
    view._active_code = "2382"
    view._set_loading_state("2382")
    assert view.market_status_label.text() == "當下上市／交易狀態：尚未載入本股。"
    assert view.market_status_evidence_label.text() == "尚未載入本股的狀態來源證據。"
    assert "status-source-1477" not in view.market_status_evidence_label.text()
    view._on_report_cancelled(view._request_id, "2382")
    assert view.market_status_label.text() == "當下上市／交易狀態：尚未載入本股。"
    assert view.market_status_evidence_label.text() == "尚未載入本股的狀態來源證據。"
    assert "讀取已取消" in view.summary_focus.conclusion_label.text()
    view.close()
    app.processEvents()


def test_ml_panel_displays_integer_bp_h5_and_exact_current_scope() -> None:
    view = StockResearchReportView(SimpleNamespace())
    view.context = ResearchStockContextDTO(
        stock_code="1477",
        decision_date="2026-09-23",
        result_id="rec-1477-exact",
        source_snapshot_hash="sha256:" + "a" * 64,
        source_workspace="recommendation",
        ml_scope_mode="current_stock_research",
    )
    report = _report_for("1477", "123")
    report = replace(
        report,
        advice=StockAdviceSnapshotDTO(rule_reasons=("保存來源原理由",)),
        rule_reasons=("當下趨勢觀測", "保存來源原理由", "歷史事件風險"),
        events=(
            StockEvidenceEventDTO(
                event_id="event-1477-old",
                event_date="2026-10-01",
                decision_date="2026-10-01",
                event_type="historical_advice",
                reasons=("歷史事件風險",),
            ),
        ),
        ml=StockMLSnapshotDTO(
            status="degraded",
            model_version="current-restated-v1",
            dataset_version="dataset-current-v1",
            inference_at="2026-10-04T08:00:00+00:00",
            research_or_formal="research_only",
            run_id="run-1477-20261004",
            scope_mode="current_stock_research",
            event_date="2026-10-02",
            model_manifest_sha256="sha256:" + "b" * 64,
            model_bundle_sha256="sha256:" + "c" * 64,
            source_snapshot_hash="sha256:" + "d" * 64,
            target_metric="cost-adjusted benchmark excess bp",
            predicted_benchmark_excess_return_bp={"H5": 128},
            h5_status="mature",
            h5_horizon=5,
            h5_gross_stock_return_bp=420,
            h5_gross_benchmark_return_bp=180,
            h5_benchmark_excess_after_standard_80bp_cost=160,
            h5_after_lane_cost_stock_return_bp=340,
            h5_horizon_end_date="2026-10-02",
            scope_symbols=("1477",),
            qualification=("僅研究，不具歷史 PIT 或正式資格",),
        ),
    )
    view._active_code = "1477"
    view._render_report(report)
    view._render_decision(report)

    tables = {table.objectName(): table for table in view.findChildren(QTableView)}
    ml_identity = tables["stockResearchMLIdentityTable"].model()
    rendered_identity = [
        ml_identity.data(ml_identity.index(row, 1), Qt.DisplayRole)
        for row in range(ml_identity.rowCount())
    ]
    assert "當下個股獨立研究（不併入保存 Advice）" in rendered_identity
    assert "run-1477-20261004" in rendered_identity
    assert "2026-10-02" in rendered_identity
    assert "current-stock independent research" not in "\n".join(rendered_identity)

    prediction_model = tables["stockResearchMLBenchmarkExcessTable"].model()
    assert prediction_model.data(prediction_model.index(0, 0), Qt.DisplayRole) == "H5"
    assert prediction_model.data(prediction_model.index(0, 1), Qt.DisplayRole) == "+128 bp"
    h5_model = tables["stockResearchMLH5Table"].model()
    h5_rows = {
        h5_model.data(h5_model.index(row, 0), Qt.DisplayRole): h5_model.data(
            h5_model.index(row, 1), Qt.DisplayRole
        )
        for row in range(h5_model.rowCount())
    }
    assert h5_rows["H5 狀態"] == "mature"
    assert h5_rows["基準超額（扣標準 80bp）"] == "160 bp"
    assert view.query_as_of_label.text().startswith("本次當下觀測日（as_of）")
    assert "保存 Advice 決策日：2026-09-23" in view.query_as_of_label.text()
    assert "不併入保存 Advice" in view.query_as_of_label.text()
    rule_group_titles = {
        group.title()
        for group in view.findChildren(QGroupBox)
        if "Rule 證據" in group.title() or "已保存 Advice 原 Rule 理由" in group.title()
    }
    assert "當下技術／Rule 證據（本次查詢日：2026-09-08）" in rule_group_titles
    assert "已保存 Advice 原 Rule 理由（原決策日：2026-09-23）" in rule_group_titles
    view.close()


def test_current_technical_reason_uses_readable_precision_and_source_name() -> None:
    rendered = _display_current_technical_reason(
        "技術觀察：RSI=52.49999673972863（資料日 2026-11-11；來源 sqlite.technical_indicators）"
    )

    assert rendered == "RSI 52.50（資料日 2026-11-11；來源 本機技術指標）"


def test_shareholding_tier_table_translates_json_to_semantic_rows() -> None:
    raw = json.dumps(
        [
            {"tier": 1, "holder_count": 12, "shares": 999, "holding_ratio_bp": 10},
            {"tier": 15, "holder_count": 1, "shares": 2000001, "holding_ratio_bp": 6200},
            {"tier": 16, "holder_count": 0, "shares": -1, "holding_ratio_bp": -1},
            {"tier": 17, "holder_count": 20, "shares": 10000, "holding_ratio_bp": 10000},
        ],
        ensure_ascii=False,
    )

    presentation = build_shareholding_tier_table(raw)

    assert presentation.rows == (
        ("1–999 股", "12", "999", "0.10%"),
        ("1,000,001 股以上", "1", "2,000,001", "62.00%"),
        ("差異數調整", "0", "-1", "-0.01%"),
        ("合計", "20", "10,000", "100.00%"),
    )
    assert "原始級距欄位" in presentation.tooltips[0][0]
    assert '"tier": 1' in presentation.tooltips[0][0]


def test_shareholding_tier_table_keeps_real_zero_and_missing_distinct() -> None:
    presentation = build_shareholding_tier_table(
        json.dumps(
            [
                {"tier": 2, "holder_count": 0, "shares": 0},
                {"tier": 3, "holder_count": None, "shares": None, "holding_ratio_bp": None},
            ]
        )
    )

    assert presentation.rows[0] == ("1,000–5,000 股", "0", "0", "—")
    assert presentation.rows[1] == ("5,001–10,000 股", "—", "—", "—")


def test_event_table_humanizes_portfolio_tokens_and_keeps_raw_tooltip() -> None:
    event = StockEvidenceEventDTO(
        event_id="event-1",
        event_date="2026-09-21",
        decision_date="2026-09-21",
        event_type="portfolio_alert_condition_warning",
        event_family="portfolio",
        source_type="daily_decision_desk.portfolio_alert",
        source_id="portfolio-alert:2026-09-21",
        source_version="portfolio_alert_importer_v1",
        data_quality="degraded",
        reasons=("condition:warning", "chip:risk_level:bearish"),
        risk_reasons=("portfolio_alert_condition_warning",),
        outcomes=(StockOutcomeDTO(window_days=5, outcome_status="pending"),),
    )

    presentation = build_stock_research_event_table((event,))
    row = presentation.rows[0]

    assert row[1:3] == ("持倉條件提醒", "品質降級")
    assert "持倉條件出現提醒" in row[3]
    assert "籌碼風險偏弱" in row[3]
    assert "portfolio_alert_condition_warning" not in row
    assert "分類：持倉警示" in presentation.details[0]
    assert "來源：每日決策台" in presentation.details[0]
    assert "反對理由：未提供" in presentation.details[0]
    assert "風險：持倉條件出現提醒" in presentation.details[0]
    assert "警告：未提供" in presentation.details[0]
    assert "尚待觀測" in presentation.details[0]
    assert "原始 event_type：portfolio_alert_condition_warning" in presentation.tooltips[0][1]
    assert "condition:warning" in presentation.tooltips[0][3]


def test_historical_portfolio_alert_summary_formats_only_first_matching_event(monkeypatch) -> None:
    ordinary = StockEvidenceEventDTO(
        event_id="ordinary",
        event_date="2026-09-19",
        decision_date="2026-09-19",
        event_type="technical_observation",
        event_family="technical",
        source_type="technical_scan",
    )
    first_alert = StockEvidenceEventDTO(
        event_id="first-alert",
        event_date="2026-09-20",
        decision_date="2026-09-20",
        event_type="portfolio_alert_condition_warning",
        event_family="portfolio",
        source_type="legacy_import",
        data_quality="degraded",
        reasons=("condition:warning",),
    )
    later_alert = StockEvidenceEventDTO(
        event_id="later-alert",
        event_date="2026-09-21",
        decision_date="2026-09-21",
        event_type="other_event",
        event_family="portfolio",
        source_type="daily_decision_desk_portfolio_alert",
        data_quality="degraded",
        reasons=("condition:warning",),
    )

    original_builder = build_stock_research_event_table
    converted: list[tuple[StockEvidenceEventDTO, ...]] = []

    def capture_single_event(events):
        materialized = tuple(events)
        converted.append(materialized)
        return original_builder(materialized)

    monkeypatch.setattr(
        stock_research_report_view,
        "build_stock_research_event_table",
        capture_single_event,
    )

    summary = _historical_portfolio_alert_summary(
        (ordinary, first_alert, later_alert)
    )

    baseline = original_builder((first_alert, later_alert))
    date_text, event_label, _quality, reason = baseline.rows[0]
    detail = baseline.details[0] if baseline.details else ""
    source_text = next(
        (line for line in detail.splitlines() if line.startswith("來源：")),
        "來源：未提供",
    )
    expected = (
        f"歷史持倉警示：{date_text}｜{event_label}｜{source_text}｜{reason or '原因未提供'}；"
        "這是事件當時的保存記錄，不代表目前持倉狀態。"
    )

    assert summary == expected
    assert converted == [(first_alert,)]

    source_matched_summary = _historical_portfolio_alert_summary((later_alert,))

    assert "2026-09-21" in source_matched_summary
    assert converted == [(first_alert,), (later_alert,)]


def test_flows_tab_separates_ownership_groups_and_event_table() -> None:
    view = StockResearchReportView(SimpleNamespace())
    report = StockResearchReportDTO(
        stock_code="2330",
        shareholding=(
            StockMetricDTO(
                key="large_holder_ratio_bp",
                label="大戶持股比例",
                value=Decimal("6200"),
                unit="bp",
                data_as_of="2026-09-04",
                quality="degraded",
            ),
            StockMetricDTO(
                key="shareholding_tiers",
                label="持股級距",
                value_text=json.dumps(
                    [{"tier": 1, "holder_count": 2, "shares": 999, "holding_ratio_bp": 10}]
                ),
                data_as_of="2026-09-04",
                quality="degraded",
            ),
        ),
        events=(
            StockEvidenceEventDTO(
                event_id="event-1",
                event_date="2026-09-21",
                decision_date="2026-09-21",
                event_type="portfolio_alert_condition_warning",
                event_family="portfolio",
                source_type="daily_decision_desk_portfolio_alert",
                data_quality="degraded",
                reasons=("condition:warning",),
            ),
        ),
    )

    view._render_flows(report)
    assert view.focus_section("flows", detail_tab="集保級距")
    assert view.current_flow_detail_tab() == "集保級距"
    assert view.focus_section("flows", detail_tab="事件證據")
    assert view.current_flow_detail_tab() == "事件證據"
    tables = {table.objectName(): table for table in view.findChildren(QTableView)}

    tier_table = tables["stockResearchShareholdingTiers"]
    assert tier_table.model().data(tier_table.model().index(0, 0), Qt.DisplayRole) == "1–999 股"
    assert tables["stockResearchEvidenceEvents"].model().data(
        tables["stockResearchEvidenceEvents"].model().index(0, 1), Qt.DisplayRole
    ) == "持倉條件提醒"
    view.close()


def test_shareholding_tier_table_shows_all_tdcc_rows_without_inner_scroll() -> None:
    view = StockResearchReportView(SimpleNamespace())
    tier_rows = [
        {
            "tier": tier,
            "holder_count": tier,
            "shares": tier * 1000,
            "holding_ratio_bp": tier * 10,
        }
        for tier in range(1, 18)
    ]
    report = StockResearchReportDTO(
        stock_code="2330",
        shareholding=(
            StockMetricDTO(
                key="shareholding_tiers",
                label="持股級距",
                value_text=json.dumps(tier_rows),
            ),
        ),
    )

    view._render_flows(report)
    view.resize(760, 640)
    view.show()
    assert view.focus_section("flows", detail_tab="集保級距")
    _app().processEvents()

    table = view.findChild(QTableView, "stockResearchShareholdingTiers")
    assert table is not None
    assert table.model() is not None
    assert table.model().rowCount() == 17
    assert table.verticalScrollBar().maximum() == 0
    assert table.height() >= 500
    view.close()


def test_event_table_humanizes_risk_prompt_and_portfolio_alert_variants() -> None:
    event = StockEvidenceEventDTO(
        event_id="event-variant",
        event_date="2026-09-21",
        decision_date="2026-09-21",
        event_type="portfolio_alert:condition_invalid",
        event_family="risk_prompt",
        source_type="daily_decision_desk.risk_prompt",
        data_quality="degraded",
        reasons=("chip:estimated", "condition:invalid"),
    )

    presentation = build_stock_research_event_table((event,))

    assert presentation.rows[0][1] == "持倉條件已失效"
    assert presentation.rows[0][2] == "品質降級"
    assert "籌碼資料為估算" in presentation.rows[0][3]
    assert "持倉條件已失效" in presentation.rows[0][3]
    assert "portfolio_alert:condition_invalid" not in presentation.rows[0]
    assert "每日決策台風險提示" in presentation.details[0]


def _saved_analysis_report(
    *,
    status: str = "saved",
    stock_code: str = "1477",
    result_id: str = "rec-1477-run",
    decision_date: str = "2026-10-05",
    data_date: str = "2026-10-02",
    report_stock_code: str = "1477",
) -> StockResearchReportDTO:
    analysis = WatchlistAnalysisDTO(
        stock_code=stock_code,
        status=status,
        result_id=result_id,
        decision_date=decision_date,
        data_date=data_date,
    )
    return replace(
        _report_for(report_stock_code, "123"),
        as_of="2026-10-05",
        advice=StockAdviceSnapshotDTO(
            status="degraded" if status == "saved" else "unavailable",
            saved_analysis=analysis,
        ),
    )


def _blank_saved_source_context(
    *,
    stock_code: str = "1477",
    result_id: str = "rec-1477-run",
    decision_date: str = "2026-10-05",
) -> ResearchStockContextDTO:
    return ResearchStockContextDTO(
        stock_code=stock_code,
        decision_date=decision_date,
        data_date="",
        result_id=result_id,
        source_id=result_id,
        source_kind="recommendation",
        source_workspace="recommendation",
    )


@pytest.mark.parametrize("analysis_status", ["saved", "not_in_result"])
def test_report_loaded_backfills_same_saved_result_quote_date_everywhere(
    analysis_status: str,
) -> None:
    view = StockResearchReportView(SimpleNamespace())
    context = _blank_saved_source_context()
    saved_context = replace(context, ml_scope_mode="selected_saved_decision")
    report = _saved_analysis_report(status=analysis_status)
    view.context = context
    view._saved_decision_context = saved_context
    view._active_code = "1477"
    view._request_id = 7
    context_events: list[ResearchStockContextDTO] = []
    report_events: list[StockResearchReportDTO] = []
    view.activeContextChanged.connect(context_events.append)
    view.reportLoaded.connect(report_events.append)

    view._on_report_loaded(7, "1477", report, context)

    assert view.context == replace(context, data_date="2026-10-02")
    assert view._saved_decision_context == replace(saved_context, data_date="2026-10-02")
    assert "資料日：2026-10-02" in view.context_path_label.text()
    assert view._loaded_context_identity == view._context_identity(view.context, "1477")
    assert len(context_events) == 1
    assert asdict(context_events[0]) == asdict(view.context)
    assert asdict(context_events[0])["data_date"] == "2026-10-02"
    assert report_events == [report]
    assert report_events[0].to_dict()["advice"]["saved_analysis"]["data_date"] == "2026-10-02"
    view.close()


@pytest.mark.parametrize(
    "case",
    [
        "no_analysis",
        "unsupported_status",
        "wrong_saved_stock",
        "wrong_saved_result",
        "wrong_saved_decision",
        "future_quote_date",
        "noncanonical_quote_date",
        "wrong_report_stock",
        "wrong_context_stock",
        "wrong_context_result",
        "wrong_context_decision",
    ],
)
def test_report_loaded_does_not_backfill_unbound_or_invalid_quote_date(case: str) -> None:
    view = StockResearchReportView(SimpleNamespace())
    context = _blank_saved_source_context()
    report = _saved_analysis_report()

    if case == "no_analysis":
        report = replace(report, advice=StockAdviceSnapshotDTO(status="unavailable"))
    elif case == "unsupported_status":
        report = _saved_analysis_report(status="missing")
    elif case == "wrong_saved_stock":
        report = _saved_analysis_report(stock_code="2382")
    elif case == "wrong_saved_result":
        report = _saved_analysis_report(result_id="rec-other-run")
    elif case == "wrong_saved_decision":
        report = _saved_analysis_report(decision_date="2026-10-04")
    elif case == "future_quote_date":
        report = _saved_analysis_report(data_date="2026-10-06")
    elif case == "noncanonical_quote_date":
        report = _saved_analysis_report(data_date="2026-10-2")
    elif case == "wrong_report_stock":
        report = _saved_analysis_report(report_stock_code="2382")
    elif case == "wrong_context_stock":
        context = _blank_saved_source_context(stock_code="2382")
    elif case == "wrong_context_result":
        context = _blank_saved_source_context(result_id="rec-other-run")
    elif case == "wrong_context_decision":
        context = _blank_saved_source_context(decision_date="2026-10-04")

    view.context = context
    view._render_context_path()
    view._active_code = "1477"
    view._request_id = 9
    context_events: list[ResearchStockContextDTO] = []
    view.activeContextChanged.connect(context_events.append)

    view._on_report_loaded(9, "1477", report, context)

    assert view.context == context
    assert view.context.data_date == ""
    assert "資料日：未知" in view.context_path_label.text()
    assert context_events == []
    if case in {"wrong_report_stock", "wrong_context_decision"}:
        assert view._loaded_context_identity is None
        assert view._loaded_report is None
    else:
        assert view._loaded_context_identity == view._context_identity(context, "1477")
    view.close()


def test_report_loaded_never_overwrites_nonempty_context_date_even_if_conflicting() -> None:
    view = StockResearchReportView(SimpleNamespace())
    context = replace(_blank_saved_source_context(), data_date="2026-10-01")
    report = _saved_analysis_report(data_date="2026-10-02")
    view.context = context
    view._render_context_path()
    view._active_code = "1477"
    view._request_id = 11
    context_events: list[ResearchStockContextDTO] = []
    view.activeContextChanged.connect(context_events.append)

    view._on_report_loaded(11, "1477", report, context)

    assert view.context == context
    assert "資料日：2026-10-01" in view.context_path_label.text()
    assert context_events == []
    view.close()
