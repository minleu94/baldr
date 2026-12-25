"""個股研究報告各頁籤共用的表格與標籤建構元件（無 View 反向依賴）。"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QGroupBox,
    QHeaderView,
    QLabel,
    QSizePolicy,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app_module.research_result_presentation import (
    ResearchTablePresentation,
    build_stock_research_event_table,
)
from app_module.stock_research_report_dtos import StockEvidenceEventDTO
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.stock_research.table_model import StockReportTableModel
from ui_qt.widgets.layout_helpers import ensure_visible_rows
from ui_qt.widgets.table_delegates import NumericTableDelegate
from ui_qt.widgets.table_style import apply_financial_table_style


def wrapped_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
    label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
    return label


def scenario_label(text: str) -> QLabel:
    label = wrapped_label(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def scenario_value_text(value: object) -> str:
    return "未提供" if value is None or str(value).strip() == "" else str(value)


def missing_panel(text: str) -> QWidget:
    label = wrapped_label(f"資料不足：{text}")
    label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.warning}; background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; padding: 8px;"
    )
    label.setAccessibleDescription("資料不足；此狀態不等於看多或看空。" + text)
    return label


def label_panel(title: str, text: str, object_name: str) -> QWidget:
    group = QGroupBox(title)
    group_layout = QVBoxLayout(group)
    label = wrapped_label(text)
    label.setObjectName(object_name)
    group_layout.addWidget(label)
    return group


def add_table(
    layout: QVBoxLayout,
    columns: Sequence[str],
    rows: Sequence[Sequence[str]],
    maximum_height: int,
    *,
    tooltips: Sequence[Sequence[str]] | None = None,
    object_name: str = "",
    compact_columns: bool = False,
    numeric_columns: Sequence[int] = (),
    max_visible_rows: int | None = 15,
    balanced_columns: bool = False,
    foregrounds: Sequence[Sequence[str | None]] | None = None,
) -> QTableView:
    table = QTableView()
    apply_financial_table_style(table)
    table.setModel(
        StockReportTableModel(
            columns,
            rows,
            table,
            tooltips=tooltips,
            numeric_columns=numeric_columns,
            foregrounds=foregrounds,
        )
    )
    if object_name:
        table.setObjectName(object_name)
    table.setWordWrap(False)
    preferred_visible_rows = (
        len(rows) if max_visible_rows is None else min(len(rows), max_visible_rows)
    )
    header_height = max(30, table.horizontalHeader().sizeHint().height())
    row_height = max(28, table.verticalHeader().defaultSectionSize())
    horizontal_scroll_height = (
        table.horizontalScrollBar().sizeHint().height() if not compact_columns else 0
    )
    preferred_height = max(
        72,
        header_height
        + max(5, preferred_visible_rows) * row_height
        + 2 * table.frameWidth()
        + horizontal_scroll_height
        + 4,
    )
    # 舊參數保留作為預設展示高度提示；它不再限制可見列或縮放高度。
    table.setMinimumHeight(min(maximum_height, preferred_height))
    table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setFocusPolicy(Qt.StrongFocus)
    table.setTabKeyNavigation(True)
    table.verticalHeader().setDefaultSectionSize(28)
    table.verticalHeader().setVisible(False)
    if numeric_columns:
        num_delegate = NumericTableDelegate(parent=table)
        for col in numeric_columns:
            table.setItemDelegateForColumn(col, num_delegate)
    table.verticalHeader().setMinimumSectionSize(28)
    table.setAccessibleDescription("可使用鍵盤方向鍵選取；完整欄位文字可由 tooltip 讀取。")
    if not compact_columns and not balanced_columns:
        # 以表頭與前 32 列字型寬度估算初始欄寬，避免全表 resizeColumnsToContents 觸發數萬次 model.data()
        header = table.horizontalHeader()
        header.setStretchLastSection(False)
        fm = table.fontMetrics()
        sample_rows = rows[:32]
        for col_idx, col_name in enumerate(columns):
            max_px = fm.horizontalAdvance(str(col_name)) + 26
            for r in sample_rows:
                if col_idx < len(r):
                    cell_px = fm.horizontalAdvance(str(r[col_idx])[:60]) + 22
                    if cell_px > max_px:
                        max_px = cell_px
            header.setSectionResizeMode(col_idx, QHeaderView.Interactive)
            header.resizeSection(col_idx, max(68, min(max_px, 340)))
    if compact_columns:
        header = table.horizontalHeader()
        for column in range(len(columns)):
            header.setSectionResizeMode(column, QHeaderView.Stretch)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    elif balanced_columns:
        header = table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(105)
        for column in range(len(columns)):
            header.setSectionResizeMode(column, QHeaderView.Stretch)
        if columns:
            header.setSectionResizeMode(0, QHeaderView.Interactive)
            header.resizeSection(0, 165)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    ensure_visible_rows(table, 5)
    layout.addWidget(table)
    return table


def add_presentation_table(
    layout: QVBoxLayout,
    columns: Sequence[str],
    presentation: ResearchTablePresentation,
    maximum_height: int,
    *,
    object_name: str = "",
    compact_columns: bool = True,
    numeric_columns: Sequence[int] = (),
    max_visible_rows: int | None = 15,
    balanced_columns: bool = False,
) -> QTableView:
    return add_table(
        layout,
        columns,
        presentation.rows,
        maximum_height,
        tooltips=presentation.tooltips,
        object_name=object_name,
        compact_columns=compact_columns,
        numeric_columns=numeric_columns,
        max_visible_rows=max_visible_rows,
        balanced_columns=balanced_columns,
    )


def add_event_table(
    layout: QVBoxLayout,
    events: Sequence[StockEvidenceEventDTO],
) -> None:
    if not events:
        layout.addWidget(missing_panel("目前沒有可追溯的 Evidence event 或後續 outcome。"))
        return
    presentation = build_stock_research_event_table(events)
    layout.addWidget(
        wrapped_label(
            "表格先列日期、事件、品質與摘要；選取一列查看來源、原因、風險與後續結果。"
        )
    )
    table = add_presentation_table(
        layout,
        ("日期", "事件", "品質", "摘要"),
        presentation,
        420,
        object_name="stockResearchEvidenceEvents",
    )
    details_label = wrapped_label("選取事件查看詳細說明。")
    details_label.setObjectName("stockResearchEvidenceEventDetails")
    details_label.setProperty("role", "muted")
    layout.addWidget(details_label)
    if presentation.details:
        details_label.setText(presentation.details[0])
        selection_model = table.selectionModel()
        if selection_model is not None:
            selection_model.currentChanged.connect(
                lambda current, _previous, label=details_label, data=presentation.details:
                label.setText(
                    data[current.row()]
                    if 0 <= current.row() < len(data)
                    else "選取事件查看詳細說明。"
                )
            )
        table.selectRow(0)
