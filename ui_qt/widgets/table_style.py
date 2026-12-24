from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics, QKeySequence, QShortcut
from PySide6.QtWidgets import QAbstractItemView, QApplication, QTableView

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.layout_helpers import ensure_visible_rows

_FITTED_SCHEMAS_ATTR = "_baldr_fitted_column_schemas"
_COPY_SHORTCUT_ATTR = "_baldr_copy_shortcut"


def copy_selected_table_cells(table: QTableView) -> str:
    """將表格目前選取的儲存格以 TSV 格式複製到剪貼簿，方便貼到試算表或筆記。"""
    selection = table.selectionModel()
    model = table.model()
    if selection is None or model is None:
        return ""
    indexes = selection.selectedIndexes()
    if not indexes:
        current = table.currentIndex()
        indexes = [current] if current.isValid() else []
    if not indexes:
        return ""
    rows_map: dict[int, dict[int, str]] = {}
    for index in indexes:
        if table.isRowHidden(index.row()) or table.isColumnHidden(index.column()):
            continue
        raw = model.data(index, Qt.ItemDataRole.DisplayRole)
        rows_map.setdefault(index.row(), {})[index.column()] = "" if raw is None else str(raw)
    if not rows_map:
        return ""
    sorted_cols = sorted({col for cols in rows_map.values() for col in cols})
    lines = [
        "\t".join(rows_map[row].get(col, "") for col in sorted_cols)
        for row in sorted(rows_map)
    ]
    tsv = "\n".join(lines)
    clipboard = QApplication.clipboard()
    if clipboard is not None:
        clipboard.setText(tsv)
    return tsv


def install_table_copy_shortcut(table: QTableView) -> QShortcut:
    """為表格安裝 Ctrl+C 複製快捷鍵（重複呼叫不會疊加）。"""
    existing = getattr(table, _COPY_SHORTCUT_ATTR, None)
    if isinstance(existing, QShortcut):
        return existing
    shortcut = QShortcut(QKeySequence.StandardKey.Copy, table)
    shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
    shortcut.activated.connect(lambda: copy_selected_table_cells(table))
    setattr(table, _COPY_SHORTCUT_ATTR, shortcut)
    return shortcut


def apply_financial_table_style(
    table: QTableView,
    *,
    minimum_visible_rows: int | None = 5,
    compact: bool = False,
) -> None:
    """套用全站金融研究表格預設樣式、列高、文字截斷與可視列下限。"""
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setWordWrap(False)
    table.setTextElideMode(Qt.ElideRight)
    table.setCornerButtonEnabled(False)
    table.setShowGrid(True)
    install_table_copy_shortcut(table)
    table.setProperty("density", "compact" if compact else "default")
    row_height = (
        MIDNIGHT_ANALYST.table_row_height_compact
        if compact
        else MIDNIGHT_ANALYST.table_row_height
    )
    item_padding = "3px 7px" if compact else "5px 8px"
    table.setStyleSheet(
        f"""
        QTableView {{
            background: {MIDNIGHT_ANALYST.surface_1};
            alternate-background-color: {MIDNIGHT_ANALYST.surface_2};
            color: {MIDNIGHT_ANALYST.text_primary};
            gridline-color: {MIDNIGHT_ANALYST.border_subtle};
            border: 1px solid {MIDNIGHT_ANALYST.border};
            border-radius: {MIDNIGHT_ANALYST.radius_panel}px;
            selection-background-color: {MIDNIGHT_ANALYST.table_selected};
            selection-color: {MIDNIGHT_ANALYST.text_primary};
        }}
        QTableView::item {{
            padding: {item_padding};
            border: 0;
        }}
        QTableView::item:hover {{
            background: {MIDNIGHT_ANALYST.table_hover};
        }}
        QTableView::item:selected,
        QTableView::item:selected:!active {{
            background: {MIDNIGHT_ANALYST.table_selected};
            color: {MIDNIGHT_ANALYST.text_primary};
        }}
        QHeaderView::section {{
            background: {MIDNIGHT_ANALYST.surface_2};
            color: {MIDNIGHT_ANALYST.text_secondary};
            padding: 6px 7px;
            border: 0;
            border-right: 1px solid {MIDNIGHT_ANALYST.border};
            border-bottom: 1px solid {MIDNIGHT_ANALYST.border};
            font-weight: 700;
        }}
        QTableCornerButton::section {{
            background: {MIDNIGHT_ANALYST.surface_2};
            border: 0;
            border-right: 1px solid {MIDNIGHT_ANALYST.border};
            border-bottom: 1px solid {MIDNIGHT_ANALYST.border};
        }}
        """
    )
    table.viewport().setStyleSheet(f"background: {MIDNIGHT_ANALYST.surface_1};")

    horizontal_header = table.horizontalHeader()
    horizontal_header.setHighlightSections(False)
    horizontal_header.setMinimumSectionSize(72)
    horizontal_header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    horizontal_header.setStretchLastSection(True)

    vertical_header = table.verticalHeader()
    vertical_header.setDefaultSectionSize(row_height)
    vertical_header.setMinimumSectionSize(24)
    vertical_header.setHighlightSections(False)
    vertical_header.setStyleSheet(
        f"""
        QHeaderView::section {{
            background: {MIDNIGHT_ANALYST.surface_2};
            color: {MIDNIGHT_ANALYST.text_secondary};
            border: 0;
            border-right: 1px solid {MIDNIGHT_ANALYST.border};
            border-bottom: 1px solid {MIDNIGHT_ANALYST.border_subtle};
            padding: 4px;
        }}
        """
    )

    table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
    table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
    if minimum_visible_rows is not None:
        ensure_visible_rows(table, minimum_visible_rows)


def clamp_table_column_widths(
    table: QTableView, *, max_width: int = 280, min_width: int = 50
) -> None:
    """防止欄寬因長字串或自動調整而無限制撐爆。"""
    header = table.horizontalHeader()
    if header is None:
        return
    model = table.model()
    col_count = model.columnCount() if model is not None else header.count()
    for col in range(col_count):
        current_size = header.sectionSize(col)
        if current_size > max_width:
            header.resizeSection(col, max_width)
        elif 0 < current_size < min_width:
            header.resizeSection(col, min_width)


def resize_and_clamp_columns(
    table: QTableView, *, max_width: int = 280, min_width: int = 50
) -> None:
    """自動調整欄寬並限制極大值，避免橫向捲動失控。"""
    table.resizeColumnsToContents()
    clamp_table_column_widths(table, max_width=max_width, min_width=min_width)


def fit_table_columns_once(
    table: QTableView,
    schema_key: str,
    row_count: int,
    *,
    sample_rows: int = 50,
    max_width: int = 280,
    min_width: int = 72,
) -> bool:
    """依 schema_key 一次性調整欄寬；超過 200 列時改用前 N 筆抽樣估算，絕不執行 O(N) resizeColumnsToContents()。"""
    model = table.model()
    header = table.horizontalHeader()
    if model is None or header is None:
        return False

    fitted_schemas = getattr(table, _FITTED_SCHEMAS_ATTR, None)
    if not isinstance(fitted_schemas, dict):
        fitted_schemas = {}
        setattr(table, _FITTED_SCHEMAS_ATTR, fitted_schemas)

    has_rows = row_count > 0
    if schema_key in fitted_schemas:
        if fitted_schemas[schema_key] or not has_rows:
            return False

    col_count = model.columnCount()
    if col_count <= 0:
        fitted_schemas[schema_key] = has_rows
        return True

    if 0 < row_count <= 200:
        resize_and_clamp_columns(table, max_width=max_width, min_width=min_width)
    else:
        header_metrics = QFontMetrics(header.font())
        cell_metrics = QFontMetrics(table.font())
        effective_rows = min(max(0, row_count), max(0, sample_rows), model.rowCount())
        for col in range(col_count):
            header_text = str(model.headerData(col, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole) or "")
            width = header_metrics.horizontalAdvance(header_text) + 28
            for row in range(effective_rows):
                cell_val = model.data(model.index(row, col), Qt.ItemDataRole.DisplayRole)
                if cell_val is None:
                    continue
                cell_text = str(cell_val)
                if cell_text:
                    width = max(width, cell_metrics.horizontalAdvance(cell_text) + 24)
            clamped = max(min_width, min(max_width, width))
            header.resizeSection(col, clamped)

    fitted_schemas[schema_key] = has_rows
    return True
