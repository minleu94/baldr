"""全站共用數值表格 Delegate（等寬字體 Consolas、靠右對齊、千分位與可選台股紅漲綠跌）。"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import math

from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QStyleOptionViewItem, QStyledItemDelegate, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST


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
        self._mono_font = QFont("Consolas")

    def initStyleOption(self, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        option.displayAlignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        option.font = self._mono_font

        raw = index.data(Qt.ItemDataRole.DisplayRole)
        parsed = self._parse_decimal(raw)
        if parsed is None:
            return

        if self._decimals is not None:
            option.text = f"{parsed:,.{self._decimals}f}{self._suffix}"
        elif parsed == parsed.to_integral_value():
            option.text = f"{int(parsed):,}{self._suffix}"
        else:
            option.text = f"{parsed:,}{self._suffix}"

        if self._directional:
            if parsed > 0:
                option.palette.setColor(option.palette.ColorRole.Text, QColor(MIDNIGHT_ANALYST.market_up))
            elif parsed < 0:
                option.palette.setColor(option.palette.ColorRole.Text, QColor(MIDNIGHT_ANALYST.market_down))
            else:
                option.palette.setColor(option.palette.ColorRole.Text, QColor(MIDNIGHT_ANALYST.market_flat))

    @staticmethod
    def _parse_decimal(raw: object) -> Decimal | None:
        if raw is None or isinstance(raw, bool):
            return None
        if isinstance(raw, (int, float)):
            if isinstance(raw, float) and not math.isfinite(raw):
                return None
            return Decimal(str(raw))
        text = str(raw).strip().replace(",", "")
        if not text or text in {"—", "-", "未知", "N/A"}:
            return None
        if text.endswith("%"):
            text = text[:-1].strip()
        try:
            val = Decimal(text)
        except (InvalidOperation, ValueError):
            return None
        return val if val.is_finite() else None
