"""跨組合篩選結果的唯讀表格投影。"""

from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt

from app_module.screener_lens_projection import CombinedCandidate, CombinedLensProjection
from ui_qt.theme.formatters import format_stock_code


class ScreenerCombinedLensModel(QAbstractTableModel):
    """表格僅顯示已由 application 層驗證的彙整。"""

    HEADERS = ("股票", "命中組合數", "命中組合")

    def __init__(self) -> None:
        super().__init__()
        self._rows: tuple[CombinedCandidate, ...] = ()

    def set_projection(self, projection: CombinedLensProjection | None) -> None:
        self.beginResetModel()
        self._rows = projection.candidates if projection is not None else ()
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.HEADERS)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        item = self._rows[index.row()]
        if role == Qt.ItemDataRole.UserRole:
            return item
        if role == Qt.ItemDataRole.TextAlignmentRole and index.column() == 1:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        if role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return None
        if index.column() == 0:
            return format_stock_code(item.stock_code)
        if index.column() == 1:
            return f"{item.hit_count}/{item.lens_total}" + ("（含未知）" if item.unknown_lens_names else "")
        if index.column() == 2:
            return "、".join(item.lens_names)
        return None

    def headerData(  # noqa: N802
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object:
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal and 0 <= section < len(self.HEADERS):
            return self.HEADERS[section]
        return None
