"""Workbench Advice 摘要指標與限制控制項。"""

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.theme_widgets import MetricCard


def build_advice_summary(parent, advice_panel, make_state_label, toggle_advice_warning):
    components = SimpleNamespace()
    components.advice_summary_metrics = QWidget(parent)
    components.advice_summary_metrics.setObjectName("adviceSummaryMetrics")
    components.advice_summary_metrics_layout = QHBoxLayout(components.advice_summary_metrics)
    components.advice_summary_metrics_layout.setContentsMargins(0, 0, 0, 0)
    components.advice_summary_metrics_layout.setSpacing(8)
    components.advice_metric_cards: dict[str, MetricCard] = {}
    for key, title, detail in (
        ("formal", "Advice", "提供給你判斷與手動記錄的策略建議"),
        ("research", "未升格 Advice", "仍可使用；策略成熟度限制另行提示"),
        ("allocation", "配置資料列", "0 列不代表 0% 配置"),
    ):
        metric = MetricCard(title, "0", components.advice_summary_metrics)
        metric.setAccessibleName(title)
        metric.value_label.setAccessibleName(f"{title}數量")
        detail_label = QLabel(detail, metric)
        detail_label.setWordWrap(True)
        detail_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 9pt;"
        )
        metric.layout().addWidget(detail_label)
        components.advice_summary_metrics_layout.addWidget(metric, 1)
        components.advice_metric_cards[key] = metric
    components.advice_summary_metrics.setVisible(False)
    components.advice_summary = make_state_label()
    components.advice_summary.setTextFormat(Qt.PlainText)
    components.advice_summary_hint = QLabel(
        "數量是來源回傳的資料列；「未提供」表示來源沒有該欄位。"
    )
    components.advice_summary_hint.setObjectName("adviceSummaryHint")
    components.advice_summary_hint.setWordWrap(True)
    components.advice_summary_hint.setTextInteractionFlags(Qt.TextSelectableByMouse)
    components.advice_summary_hint.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; padding: 2px 4px;"
    )
    components.advice_summary_hint.setVisible(False)
    components._advice_warning_collapsed_text = "查看資料與資格限制"
    components.advice_warning_toggle = QToolButton(advice_panel)
    components.advice_warning_toggle.setObjectName("adviceWarningDetailsToggle")
    components.advice_warning_toggle.setText(components._advice_warning_collapsed_text)
    components.advice_warning_toggle.setCheckable(True)
    components.advice_warning_toggle.setAutoRaise(True)
    components.advice_warning_toggle.setToolButtonStyle(
        Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    )
    components.advice_warning_toggle.setArrowType(Qt.ArrowType.RightArrow)
    components.advice_warning_toggle.setAccessibleName("展開資料與資格限制")
    components.advice_warning_toggle.toggled.connect(toggle_advice_warning)
    components.advice_warning_status = make_state_label()
    components.advice_warning_status.setObjectName("adviceWarningStatus")
    components.advice_warning_status.setTextFormat(Qt.PlainText)
    components.advice_warning_status.setTextInteractionFlags(Qt.TextSelectableByMouse)
    components.advice_warning_status.setVisible(False)
    return components
