"""R3 P2-B 設計系統、金融格式化、表格 Delegate 與共用元件單元測試。"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QAbstractTableModel, QDate, QModelIndex, Qt
from PySide6.QtGui import QColor, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QPushButton,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app_module.decision_quality_dashboard_dtos import DecisionQualityDashboardRow
from app_module.evidence_operations_history_dashboard_dtos import (
    EvidenceOperationsHistoryDashboardRow,
)
from app_module.forward_performance_dashboard_dtos import ForwardPerformanceDashboardRow
from app_module.live_research_gap_dashboard_dtos import LiveResearchGapDashboardRow
from app_module.screener_lens_projection import (
    LensCandidate,
    LensResult,
    LensSourcePin,
    project_combined_lenses,
)
from app_module.signal_decay_dashboard_dtos import SignalDecayDashboardRow
from app_module.advice_dtos import AdviceAction, PortfolioAdviceDTO
from ui_qt.models.decision_quality_table_model import DecisionQualityTableModel
from ui_qt.models.evidence_operations_history_table_model import (
    EvidenceOperationsHistoryTableModel,
)
from ui_qt.models.forward_performance_table_model import ForwardPerformanceTableModel
from ui_qt.models.live_research_gap_table_model import LiveResearchGapTableModel
from ui_qt.models.research_table_sort import research_sort_key
from ui_qt.models.screener_combined_lens_model import ScreenerCombinedLensModel
from ui_qt.models.signal_decay_table_model import SignalDecayTableModel
from ui_qt.models.workbench_table_models import AdvicePortfolioTableModel, _status_tone
from ui_qt.theme import (
    FONT_SCALE,
    MIDNIGHT_ANALYST,
    build_global_stylesheet,
    create_tabular_mono_font,
    display_value_or_missing,
    format_amount,
    format_annualized_return,
    format_bp,
    format_bp_percent,
    format_date_iso,
    format_datetime_taipei,
    format_price,
    format_ratio,
    format_signed_change,
    format_signed_percent,
    format_stock_code,
    format_thousands,
    format_volume,
    is_missing_display_value,
    market_direction_color,
    to_finite_decimal,
)
from ui_qt.widgets.date_filter_edit import OptionalDateFilterEdit, date_filter_value
from ui_qt.widgets.empty_state_card import EmptyStateCard
from ui_qt.widgets.evidence_boundary_banner import EvidenceBoundaryBanner
from ui_qt.widgets.info_button import InfoButton, InfoDialog
from ui_qt.widgets.layout_helpers import CurrentPageSizeTabWidget
from ui_qt.widgets.page_header import PageHeader
from ui_qt.widgets.status_badge import ContextBanner, StatusBadge as CoreStatusBadge
from ui_qt.widgets.table_delegates import NumericTableDelegate
from ui_qt.widgets.table_style import apply_financial_table_style, fit_table_columns_once
from ui_qt.widgets.theme_widgets import (
    EmptyStatePanel,
    MetricCard,
    SectionPanel,
    StatusBadge as CompatStatusBadge,
)


def _app() -> QApplication:
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication(sys.argv)
    return instance


def test_design_tokens_and_qss_expose_r3_standard_selectors() -> None:
    assert MIDNIGHT_ANALYST.focus_ring == "#75cdf5"
    assert MIDNIGHT_ANALYST.disabled_bg == MIDNIGHT_ANALYST.surface_1
    assert MIDNIGHT_ANALYST.disabled_fg == MIDNIGHT_ANALYST.text_muted
    assert (
        MIDNIGHT_ANALYST.space_xs,
        MIDNIGHT_ANALYST.space_sm,
        MIDNIGHT_ANALYST.space_md,
        MIDNIGHT_ANALYST.space_lg,
    ) == (4, 8, 12, 16)
    assert (
        MIDNIGHT_ANALYST.radius_sm,
        MIDNIGHT_ANALYST.radius_md,
        MIDNIGHT_ANALYST.radius_lg,
    ) == (4, 6, 8)
    assert MIDNIGHT_ANALYST.control_height == 28
    assert MIDNIGHT_ANALYST.control_height_compact == 24
    assert MIDNIGHT_ANALYST.table_row_height == 30
    assert MIDNIGHT_ANALYST.table_row_height_compact == 28
    assert (MIDNIGHT_ANALYST.icon_size_sm, MIDNIGHT_ANALYST.icon_size_md) == (14, 16)
    assert FONT_SCALE["page-title"] == (19, 700)
    assert FONT_SCALE["kpi-value"] == (15, 700)

    qss = build_global_stylesheet()
    for selector in (
        'QLabel[role="page-title"]',
        'QLabel[role="section-title"]',
        'QLabel[role="kpi-value"]',
        'QLabel[role="caption"]',
        'QLabel[role="muted"]',
        'QLabel[statusTone="neutral"]',
        'QLabel#baldrStatusBadge[statusTone="success"]',
        'QFrame#baldrContextBanner[statusTone="warning"]',
        'QFrame[cardTone="default"]',
        'QFrame[cardTone="info"]',
        'QFrame[cardTone="warning"]',
        'QFrame[cardTone="error"]',
        'QFrame[cardTone="accent"]',
        'QPushButton[density="compact"]',
        'QLineEdit[density="compact"]',
        "QDialog {",
        "QScrollArea::viewport {",
        "QTableView::viewport {",
        "QListWidget::viewport, QTreeView::viewport {",
    ):
        assert selector in qss, selector

    # 成功按鈕應改用 status_success teal，不與台股綠跌撞色
    success_start = qss.index('QPushButton[variant="success"] {')
    success_end = qss.index("    }", success_start)
    assert MIDNIGHT_ANALYST.status_success in qss[success_start:success_end]
    assert MIDNIGHT_ANALYST.market_down not in qss[success_start:success_end]


def test_financial_formatters_preserve_decimal_leading_zero_and_missing_vs_zero() -> None:
    assert format_stock_code("0050") == "0050"
    assert format_stock_code(" 00878 ") == "00878"
    assert format_stock_code(2330) == "2330"
    assert format_stock_code(None) == "未知"
    assert format_stock_code("") == "未知"
    assert format_stock_code(True) == "未知"

    exact = Decimal("1234.567890123456789")
    assert to_finite_decimal(exact) == exact
    assert to_finite_decimal(True) is None
    assert to_finite_decimal(float("nan")) is None
    assert to_finite_decimal(float("inf")) is None
    assert to_finite_decimal("—") is None
    assert to_finite_decimal("未知") is None

    assert format_price(Decimal("1785.5")) == "1,785.50"
    assert format_price(None) == "—"

    assert format_signed_change(Decimal("1.5")) == "+1.50"
    assert format_signed_change(Decimal("-1.5")) == "-1.50"
    assert format_signed_change(Decimal("0")) == "0.00"
    assert format_signed_change(Decimal("-0.001")) == "0.00"

    assert format_signed_percent(Decimal("0.0525"), is_ratio=True) == "+5.25%"
    assert format_signed_percent(Decimal("-2.5")) == "-2.50%"
    assert format_signed_percent(Decimal("0")) == "0.00%"
    assert format_annualized_return(Decimal("0.1234")) == "+12.34%"

    assert format_bp(250, signed=True) == "+250 bp"
    assert format_bp_percent(123, signed=True) == "+1.23%"
    assert format_bp_percent(None) == "N/A"

    assert format_volume(1234567, unit="shares") == "1,234,567 股"
    assert format_volume(1500, unit="lots", from_shares=True) == "1.50 張"
    assert format_volume(2000, unit="lots", from_shares=True) == "2 張"

    assert format_amount(500) == "500 元"
    assert format_amount(12345) == "1.23 萬元"
    assert format_amount(250000000) == "2.50 億元"
    assert format_amount(1234567, compact=False) == "1,234,567 元"
    assert format_thousands(Decimal("9007199254740993")) == "9,007,199,254,740,993"
    assert format_ratio(Decimal("12.345")) == "12.35"

    assert format_date_iso("20260131") == "2026-01-31"
    assert format_date_iso(date(2026, 2, 1), cutoff=date(2026, 1, 31)) == "未知"
    assert format_datetime_taipei(datetime(2026, 7, 13, 1, 23, tzinfo=timezone.utc)) == "2026-07-13 09:23（台北）"
    assert format_datetime_taipei("2026-07-13T09:23:00") == "2026-07-13 09:23（時區未提供）"

    assert is_missing_display_value(0) is False
    assert is_missing_display_value(Decimal("0")) is False
    assert is_missing_display_value(None) is True
    assert is_missing_display_value("未知") is True
    assert display_value_or_missing(0) == "0"
    assert display_value_or_missing(None) == "未知"
    assert market_direction_color(1) == MIDNIGHT_ANALYST.market_up
    assert market_direction_color(-1) == MIDNIGHT_ANALYST.market_down
    assert market_direction_color(0) == MIDNIGHT_ANALYST.market_flat
    assert market_direction_color(None) == MIDNIGHT_ANALYST.text_muted


def test_research_sort_key_preserves_decimal_stock_codes_and_na_last() -> None:
    assert research_sort_key("股票", "0050") == (3, "0050")
    assert research_sort_key("漲幅%", "+1,234.50%") == (0, Decimal("1234.50"))
    assert research_sort_key("數值", None) is None
    assert research_sort_key("數值", "未知") is None
    assert research_sort_key("數值", Decimal("1.000000000000000002")) > research_sort_key(
        "數值", Decimal("1.000000000000000001")
    )


def test_numeric_table_delegate_renders_alignment_mono_plus_prefix_and_tw_colors() -> None:
    _app()
    model = QStandardItemModel(4, 1)
    model.setItem(0, 0, QStandardItem("12.5%"))
    model.setItem(1, 0, QStandardItem("-3.25%"))
    model.setItem(2, 0, QStandardItem("0"))
    model.setItem(3, 0, QStandardItem("未知"))

    delegate = NumericTableDelegate(decimals=2, directional=True)
    mono = create_tabular_mono_font()
    assert mono.fixedPitch()

    expected = [
        ("+12.50%", MIDNIGHT_ANALYST.market_up),
        ("-3.25%", MIDNIGHT_ANALYST.market_down),
        ("0.00", MIDNIGHT_ANALYST.market_flat),
        ("未知", MIDNIGHT_ANALYST.text_muted),
    ]
    for row, (text, color_hex) in enumerate(expected):
        option = QStyleOptionViewItem()
        delegate.initStyleOption(option, model.index(row, 0))
        assert option.displayAlignment == (
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        assert option.font.fixedPitch()
        assert option.text == text
        assert option.palette.color(option.palette.ColorRole.Text).name() == color_hex


class _LargeTableModel(QAbstractTableModel):
    def __init__(self, rows: int) -> None:
        super().__init__()
        self._rows = rows

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else self._rows

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else 3

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if role == Qt.ItemDataRole.DisplayRole:
            if index.column() == 0:
                return "0050"
            if index.column() == 1:
                return "超長測試文字" * 20
            return "123.45"
        return None

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object:
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return ("代號", "說明", "收盤價")[section]
        return None


def test_fit_table_columns_once_samples_large_tables_and_runs_only_once(monkeypatch) -> None:
    _app()
    table = QTableView()
    apply_financial_table_style(table, compact=True)
    assert table.verticalHeader().defaultSectionSize() == MIDNIGHT_ANALYST.table_row_height_compact
    assert table.property("density") == "compact"

    model = _LargeTableModel(250)
    table.setModel(model)

    def fail_resize_all() -> None:
        raise AssertionError("超過 200 列不應呼叫 O(N) resizeColumnsToContents()")

    monkeypatch.setattr(table, "resizeColumnsToContents", fail_resize_all)
    assert fit_table_columns_once(table, "large_schema", 250, sample_rows=20, max_width=240, min_width=72) is True
    assert 72 <= table.horizontalHeader().sectionSize(0) <= 240
    assert table.horizontalHeader().sectionSize(1) <= 240
    assert fit_table_columns_once(table, "large_schema", 250) is False

    # 先以 0 列初始化後，有資料時仍允許補執行一次資料寬度擬合
    small_table = QTableView()
    small_table.setModel(_LargeTableModel(0))
    assert fit_table_columns_once(small_table, "deferred_schema", 0) is True
    assert fit_table_columns_once(small_table, "deferred_schema", 0) is False
    small_table.setModel(_LargeTableModel(5))
    assert fit_table_columns_once(small_table, "deferred_schema", 5) is True
    assert fit_table_columns_once(small_table, "deferred_schema", 5) is False
    table.close()
    small_table.close()


def test_unified_shared_components_preserve_contracts_and_modes(monkeypatch) -> None:
    app = _app()

    # Core StatusBadge 使用 QSS property 而非龐大行內樣式
    core_badge = CoreStatusBadge("就緒", tone="ready")
    assert core_badge.objectName() == "baldrStatusBadge"
    assert core_badge.property("statusTone") == "success"
    assert core_badge.styleSheet() == ""
    core_badge.set_quality("degraded")
    assert core_badge.property("statusTone") == "warning"

    # Compat StatusBadge 繼承自 CoreStatusBadge 並保留舊版 styleSheet 契約
    compat_badge = CompatStatusBadge("OBSERVED", "observed")
    assert isinstance(compat_badge, CoreStatusBadge)
    assert compat_badge.property("statusTone") == "info"
    assert MIDNIGHT_ANALYST.status_info in compat_badge.styleSheet()

    # ContextBanner & EvidenceBoundaryBanner
    banner = ContextBanner("研究脈絡", tone="warning")
    assert banner.objectName() == "baldrContextBanner"
    assert banner.property("statusTone") == "warning"
    boundary = EvidenceBoundaryBanner()
    assert isinstance(boundary, QLabel)
    assert boundary.property("statusTone") == "warning"
    assert boundary.wordWrap()

    # EmptyStateCard 模式切換與 EmptyStatePanel 相容別名
    clicked: list[bool] = []
    card = EmptyStateCard(
        "尚未載入",
        "請點擊重新整理",
        mode="loading",
        action_text="重新整理",
        on_action=lambda: clicked.append(True),
    )
    assert card.objectName() == "midnightEmptyState"
    assert card.property("cardTone") == "info"
    assert not card.mode_badge.isHidden()
    assert card.mode_badge.text() == "載入中"
    assert card.action_button is not None
    card.action_button.click()
    assert clicked == [True]
    card.set_mode("error")
    assert card.property("cardTone") == "error"
    assert card.mode_badge.text() == "讀取失敗"
    card.set_mode("unavailable")
    assert card.property("cardTone") == "warning"
    card.set_mode("empty")
    assert card.property("cardTone") == "default"
    assert card.mode_badge.isHidden()

    panel = EmptyStatePanel("無資料", "說明文字")
    assert isinstance(panel, EmptyStateCard)
    assert panel.body_label is panel.message_label
    assert panel.body_label.text() == "說明文字"

    # PageHeader / MetricCard / SectionPanel
    header = PageHeader("測試頁面", "副標題", info_topic="backtest")
    primary_btn = header.add_action(QPushButton("執行"), primary=True)
    assert primary_btn.property("variant") == "primary"
    header.set_title("新標題")
    assert header.title_label.text() == "新標題"
    metric = MetricCard("總報酬", "+12.50%")
    assert metric.value_label.property("role") == "kpi-value"
    section = SectionPanel("研究區塊")
    assert section.property("cardTone") == "accent"
    assert MetricCard("市場", "等待", section).parent() is section
    assert SectionPanel("摘要", section).parent() is section
    assert CoreStatusBadge("等待", "neutral", section).parent() is section

    # InfoButton 關閉後還原焦點
    host = QWidget()
    host_layout = QVBoxLayout(host)
    info_btn = InfoButton("backtest", host)
    host_layout.addWidget(info_btn)
    host.show()
    info_btn.setFocus()
    app.processEvents()
    monkeypatch.setattr(InfoDialog, "exec", lambda self: 0)
    info_btn.click()
    assert app.focusWidget() is info_btn or info_btn.hasFocus()
    host.close()

    # OptionalDateFilterEdit 使用暗色主題且預設為 None
    date_edit = OptionalDateFilterEdit()
    assert date_filter_value(date_edit) is None
    assert "#2563eb" not in date_edit._calendar_popup_stylesheet()
    date_edit.setDate(QDate(2026, 11, 20))
    assert date_filter_value(date_edit) == "2026-11-20"

    # CurrentPageSizeTabWidget 去抖幾何更新
    tabs = CurrentPageSizeTabWidget()
    p1 = QWidget()
    p1.setMinimumSize(300, 120)
    p2 = QWidget()
    p2.setMinimumSize(320, 480)
    tabs.addTab(p1, "第一頁")
    tabs.addTab(p2, "第二頁")
    tabs.setCurrentIndex(1)
    app.processEvents()
    assert tabs.minimumSizeHint().height() >= 480


def test_audited_table_models_preserve_leading_zeros_and_right_align_numbers() -> None:
    _app()
    assert _status_tone("unknown")["bg"] == MIDNIGHT_ANALYST.status_neutral_bg
    assert _status_tone("unknown")["fg"] == MIDNIGHT_ANALYST.text_muted

    dq_model = DecisionQualityTableModel(
        (
            DecisionQualityDashboardRow(
                item_type="ignored_portfolio_alert",
                symbol="0050",
                event_date="2026-07-10",
                source_type="portfolio",
                severity="high",
                status="open",
                suggested_review_question="問題",
                reason_codes=(),
                related_gap_id="",
                related_decay_id="",
                quality="observed",
                warnings=(),
            ),
        )
    )
    assert dq_model.data(dq_model.index(0, dq_model.column_index("symbol"))) == "0050"

    hist_model = EvidenceOperationsHistoryTableModel(
        (
            EvidenceOperationsHistoryDashboardRow(
                period_start="2026-07-06",
                period_end="2026-07-12",
                review_status="coverage_only",
                scheduler_readiness="ready_for_manual_confirm",
                production_scheduler_allowed=False,
                decision_quality_reviews_count=3,
                signal_decay_observations_count=2,
                manual_lifecycle_candidate_count=1,
                warnings_count=0,
                review_id="eor_1",
            ),
        )
    )
    assert hist_model.data(
        hist_model.index(0, hist_model.column_index("decision_quality_reviews_count")),
        Qt.TextAlignmentRole,
    ) == (Qt.AlignRight | Qt.AlignVCenter)

    fp_model = ForwardPerformanceTableModel(
        (
            ForwardPerformanceDashboardRow(
                group_by="event_type",
                group_key="all",
                window_days=20,
                sample_size=1200,
                pending_count=5,
                missing_count=0,
                mean_forward_return_bp=123,
                median_forward_return_bp=100,
                mean_benchmark_excess_bp=50,
                median_benchmark_excess_bp=40,
                mean_industry_excess_bp=30,
                median_industry_excess_bp=20,
                positive_rate_bp=6000,
                win_vs_benchmark_rate_bp=5500,
                win_vs_industry_rate_bp=5200,
                mean_mae_bp=-200,
                mean_mfe_bp=400,
                summary_status="ready",
            ),
        )
    )
    assert fp_model.data(fp_model.index(0, fp_model.column_index("sample_size"))) == "1,200"
    assert fp_model.data(
        fp_model.index(0, fp_model.column_index("sample_size")),
        Qt.TextAlignmentRole,
    ) == (Qt.AlignRight | Qt.AlignVCenter)

    gap_model = LiveResearchGapTableModel(
        (
            LiveResearchGapDashboardRow(
                symbol="0050",
                portfolio_mode="paper",
                source_type="rec",
                source_id="s1",
                strategy_version_id="v1",
                entry_date="2026-07-01",
                holding_days=10,
                portfolio_return_bp=250,
            ),
        )
    )
    assert gap_model.data(gap_model.index(0, gap_model.column_index("symbol"))) == "0050"
    assert gap_model.data(
        gap_model.index(0, gap_model.column_index("holding_days")),
        Qt.TextAlignmentRole,
    ) == (Qt.AlignRight | Qt.AlignVCenter)

    decay_model = SignalDecayTableModel(
        (
            SignalDecayDashboardRow(
                signal_scope_type="event_type",
                signal_scope_id="rec",
                sample_size_short=1500,
                sample_size_long=4000,
                forward_excess_short_bp=-700,
                forward_excess_long_bp=300,
                decay_score_bp=6500,
                decay_status="decaying",
                suggested_lifecycle_action="demote_candidate",
                confidence="medium",
                quality="degraded",
                warnings=(),
            ),
        )
    )
    assert decay_model.data(decay_model.index(0, decay_model.column_index("sample_size_short"))) == "1,500"

    lens_model = ScreenerCombinedLensModel()
    pin = LensSourcePin("src", "sha", "2026-11-20", "2026-11-19")
    first = LensResult("ma", "均線", "q1", pin, (LensCandidate("0050", "match"),), 1, 1, True, True, True)
    second = LensResult("kd", "KD", "q2", pin, (LensCandidate("0050", "match"),), 1, 1, True, True, True)
    lens_model.set_projection(project_combined_lenses((first, second)))
    assert lens_model.data(lens_model.index(0, 0)) == "0050"
    assert lens_model.data(lens_model.index(0, 1), Qt.ItemDataRole.TextAlignmentRole) == (
        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
    )

    advice_model = AdvicePortfolioTableModel(
        (
            PortfolioAdviceDTO(
                stock_code="0050",
                advice_action=AdviceAction.HOLD,
                target_weight_bp=500,
                current_weight_bp=400,
                weight_gap_bp=100,
                data_quality="OBSERVED",
                execution_feasibility="FEASIBLE",
            ),
        )
    )
    assert advice_model.data(advice_model.index(0, advice_model.column_index("stock_code"))) == "0050"
    assert advice_model.data(
        advice_model.index(0, advice_model.column_index("target_weight_bp")),
        Qt.TextAlignmentRole,
    ) == (Qt.AlignRight | Qt.AlignVCenter)
