"""策略實驗室顯示模型的排序鍵，保留原金融數值的精度。"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import math
from typing import Any

import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableWidgetItem

SortKey = tuple[int, Decimal | int | str]
_DATE_COLUMNS = {
    "date", "日期", "決策日", "來源日", "特徵截至", "訓練期", "測試期",
    "再平衡日", "進場日", "預計出場日", "實際出場日",
}
_STOCK_CODE_COLUMNS = {"股票", "股票代號", "證券代號", "標的", "stock_code", "symbol"}
_UNKNOWN = {"", "—", "-", "未知", "unknown", "未提供", "not_provided", "<na>", "無觀測"}


def research_sort_key(column: str, value: Any) -> SortKey | None:
    """回傳非破壞性排序鍵；缺漏與無效值固定回傳 None 以保持 na_position='last'。"""
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if type(value) is bool or column in _STOCK_CODE_COLUMNS:
        text = str(value).strip()
        if text.casefold() in _UNKNOWN:
            return None
        return (3, text)
    if isinstance(value, Decimal):
        return (0, value) if value.is_finite() else None
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        return (0, Decimal(str(value)))
    if isinstance(value, int):
        return (0, Decimal(value))
    if isinstance(value, datetime):
        return (1, value.date().toordinal())
    if isinstance(value, date):
        return (1, value.toordinal())
    text = str(value)
    if text.strip().casefold() in _UNKNOWN:
        return None
    if "日期" in column or column in _DATE_COLUMNS or column.casefold().endswith("_date"):
        raw = text.split(" ~ ", 1)[0]
        try:
            return (1, date.fromisoformat(raw).toordinal())
        except ValueError:
            return (3, text)
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        try:
            return (1, date.fromisoformat(text).toordinal())
        except ValueError:
            pass
    numeric_candidate = text.strip().replace(",", "")
    if numeric_candidate.endswith("%"):
        numeric_candidate = numeric_candidate[:-1].strip()
    try:
        number = Decimal(numeric_candidate)
    except InvalidOperation:
        return (3, text.casefold())
    return (0, number) if number.is_finite() else None


class ResearchSortItem(QTableWidgetItem):
    def __init__(self, display: str, raw: Any, *, column: str = "") -> None:
        super().__init__(display)
        self._key = research_sort_key(column, raw)

    def __lt__(self, other: QTableWidgetItem, /) -> bool:
        if not isinstance(other, ResearchSortItem):
            return super().__lt__(other)
        table = self.tableWidget()
        descending = False
        if table is not None:
            header = table.horizontalHeader()
            # sortItems 在部分 Qt 版本先排序再更新指示器；指示器變動時重排一次。
            if not getattr(table, "_research_sort_connected", False):
                table._research_sort_connected = True
                header.sortIndicatorChanged.connect(table.sortItems)
            descending = header.sortIndicatorOrder() == Qt.SortOrder.DescendingOrder
        if self._key is None:
            return other._key is not None and descending
        if other._key is None:
            return not descending
        return self._key < other._key
