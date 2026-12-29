"""今日總覽的市場廣度元件組裝。"""

from types import SimpleNamespace
from typing import cast

from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST


def build_market_breadth_widgets(market_guided_row):
    components = SimpleNamespace()
    components.daily_market_kpi_labels: dict[str, QLabel] = {}
    market_guided_layout = cast(QBoxLayout, market_guided_row.layout())
    components.daily_market_footer_label = QLabel("等待市場資料", market_guided_row)
    components.daily_market_footer_label.setObjectName("dailyMarketKpiFooter")
    components.daily_market_footer_label.setWordWrap(True)
    components.daily_market_footer_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;"
    )
    market_kpi_row = QWidget(market_guided_row)
    market_kpi_row.setObjectName("dailyMarketKpiRow")
    market_kpi_layout = QHBoxLayout(market_kpi_row)
    market_kpi_layout.setContentsMargins(0, 2, 0, 0)
    market_kpi_layout.setSpacing(8)
    for key, label, marker in (
        ("advancing", "上漲", "▲"),
        ("declining", "下跌", "▼"),
        ("unchanged", "平盤", "平"),
    ):
        cell = QWidget(market_kpi_row)
        cell_layout = QVBoxLayout(cell)
        cell_layout.setContentsMargins(0, 0, 0, 0)
        cell_layout.setSpacing(1)
        caption = QLabel(f"{marker} {label}", cell)
        caption.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
        number = QLabel("—", cell)
        number.setObjectName(f"dailyMarketKpi_{key}")
        number.setAccessibleName(f"市場{label}家數")
        number.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 17pt; font-weight: 700;"
        )
        cell_layout.addWidget(caption)
        cell_layout.addWidget(number)
        market_kpi_layout.addWidget(cell, 1)
        components.daily_market_kpi_labels[key] = number
    breadth_ratio_cell = QWidget(market_kpi_row)
    breadth_ratio_layout = QVBoxLayout(breadth_ratio_cell)
    breadth_ratio_layout.setContentsMargins(0, 0, 0, 0)
    breadth_ratio_layout.setSpacing(1)
    breadth_ratio_caption = QLabel("上漲占漲跌股比", breadth_ratio_cell)
    breadth_ratio_caption.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;"
    )
    components.daily_market_breadth_ratio_label = QLabel("未提供", breadth_ratio_cell)
    components.daily_market_breadth_ratio_label.setObjectName("dailyMarketBreadthRatio")
    components.daily_market_breadth_ratio_label.setAccessibleName("上漲占漲跌股比")
    components.daily_market_breadth_ratio_label.setToolTip(
        "分母為上漲與下跌家數，不含平盤；僅顯示來源 DTO 原值。"
    )
    components.daily_market_breadth_ratio_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 13pt; font-weight: 700;"
    )
    breadth_ratio_layout.addWidget(breadth_ratio_caption)
    breadth_ratio_layout.addWidget(components.daily_market_breadth_ratio_label)
    market_kpi_layout.addWidget(breadth_ratio_cell, 1)
    market_guided_layout.insertWidget(1, market_kpi_row)
    market_guided_layout.insertWidget(2, components.daily_market_footer_label)
    components.daily_market_kpi_row = market_kpi_row
    return components
