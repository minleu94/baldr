"""全站共用數值表格 Delegate（等寬字體 Consolas、靠右對齊、千分位與台股紅漲綠跌）。"""

from __future__ import annotations

from decimal import Decimal

from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QStyleOptionViewItem, QStyledItemDelegate, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.theme.fonts import create_tabular_mono_font
from ui_qt.theme.formatters import (
    format_thousands,
    is_missing_display_value,
    market_direction_color,
    to_finite_decimal,
)


class NumericTableDelegate(QStyledItemDelegate):
    """統一表格數值欄位渲染：Consolas 等寬字體、靠右對齊、千分位逗號與台股方向色。"""

    def __init__(
        self,
        *,
        decimals: int | None = None,
        directional: bool = False,
        suffix: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._decimals = decimals
        self._directional = directional
        self._suffix = suffix
        self._mono_font = create_tabular_mono_font()

    def initStyleOption(self, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        option.displayAlignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        option.font = self._mono_font

        raw = index.data(Qt.ItemDataRole.DisplayRole)
        parsed = self._parse_decimal(raw)
        if parsed is None:
            if is_missing_display_value(raw):
                option.palette.setColor(
                    option.palette.ColorRole.Text,
                    QColor(MIDNIGHT_ANALYST.text_muted),
                )
            return

        effective_suffix = self._suffix
        if not effective_suffix and isinstance(raw, str) and raw.strip().endswith("%"):
            effective_suffix = "%"

        option.text = format_thousands(
            parsed,
            decimals=self._decimals,
            signed=self._directional,
            suffix=effective_suffix,
        )

        if self._directional:
            option.palette.setColor(
                option.palette.ColorRole.Text,
                QColor(market_direction_color(parsed)),
            )

    @staticmethod
    def _parse_decimal(raw: object) -> Decimal | None:
        return to_finite_decimal(raw, strip_percent=True)
