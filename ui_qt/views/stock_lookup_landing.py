"""直接查股入口；以精簡搜尋列與多欄膠囊晶片呈現自選、最近查詢與常用標的。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST


_CHIP_STYLE = (
    f"QPushButton {{ "
    f"background: {MIDNIGHT_ANALYST.surface_3}; "
    f"color: {MIDNIGHT_ANALYST.text_primary}; "
    f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
    f"border-radius: 14px; "
    f"padding: 5px 12px; "
    f"font-size: 9pt; font-weight: 600; "
    f"text-align: left; "
    f"}} "
    f"QPushButton:hover {{ "
    f"background: {MIDNIGHT_ANALYST.surface_2}; "
    f"border-color: {MIDNIGHT_ANALYST.accent}; "
    f"color: {MIDNIGHT_ANALYST.text_primary}; "
    f"}} "
    f"QPushButton:pressed {{ "
    f"background: {MIDNIGHT_ANALYST.accent}; "
    f"color: #0b1220; "
    f"}}"
)


class StockLookupLanding(QWidget):
    searchRequested = Signal(str)
    stockSelected = Signal(str)

    def __init__(self, parent=None, *, embedded_search: bool = True) -> None:
        super().__init__(parent)
        self.setObjectName("stockLookupLanding")
        self._recent_entries: list[tuple[str, str, str]] = []
        self._watchlist_entries: list[tuple[str, str]] = []
        self._watchlist_error: str = ""
        self._watchlist_buttons: list[QPushButton] = []
        self._recent_buttons: list[QPushButton] = []
        self._watchlist_columns = 0
        self._recent_columns = 0

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("stockLookupLandingScroll")
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setWidgetResizable(True)
        outer_layout.addWidget(self.scroll_area)

        content = QWidget()
        self.scroll_area.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)

        # 頂部精簡快查列
        hero_card = QFrame(self)
        hero_card.setObjectName("stockLookupHeroCard")
        hero_card.setStyleSheet(
            f"QFrame#stockLookupHeroCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        hero_layout = QVBoxLayout(hero_card)
        hero_layout.setContentsMargins(20, 18, 20, 18)
        hero_layout.setSpacing(14)

        header_row = QHBoxLayout()
        header_row.setSpacing(10)
        title = QLabel("個股快速切換", hero_card)
        title.setProperty("role", "heading")
        title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 17pt; font-weight: 700;"
        )
        header_row.addWidget(title)
        explanation = QLabel(
            "輸入代號或點選下方任一標的，立即開啟個股研究報告（含 K 線、基本面、籌碼與來源核對）。",
            hero_card,
        )
        explanation.setWordWrap(True)
        explanation.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
        header_row.addWidget(explanation, 1)
        hero_layout.addLayout(header_row)

        self.query_edit = QLineEdit(hero_card) if embedded_search else None
        if self.query_edit is not None:
            row = QHBoxLayout()
            row.setSpacing(8)
            self.query_edit.setObjectName("stockLookupInput")
            self.query_edit.setClearButtonEnabled(True)
            self.query_edit.setPlaceholderText("輸入股票代號、名稱、題材或產業鏈（例如 2330 或 台積電）")
            self.query_edit.setAccessibleName("個股查詢文字")
            self.submit_button = QPushButton("開啟研究", hero_card)
            self.submit_button.setProperty("variant", "primary")
            self.submit_button.clicked.connect(self._submit)
            self.query_edit.returnPressed.connect(self._submit)
            row.addWidget(self.query_edit, 1)
            row.addWidget(self.submit_button)
            hero_layout.addLayout(row)
        else:
            quick_row = QHBoxLayout()
            quick_row.setSpacing(8)
            self.quick_jump_edit = QLineEdit(hero_card)
            self.quick_jump_edit.setObjectName("stockLookupQuickJumpInput")
            self.quick_jump_edit.setPlaceholderText("輸入股票代號按 Enter 直達個股研究（例如 2330），或點選下方膠囊切換")
            self.quick_jump_edit.returnPressed.connect(self._submit_quick_jump)
            self.quick_jump_button = QPushButton("直達研究", hero_card)
            self.quick_jump_button.setProperty("variant", "primary")
            self.quick_jump_button.clicked.connect(self._submit_quick_jump)
            quick_row.addWidget(self.quick_jump_edit, 1)
            quick_row.addWidget(self.quick_jump_button)
            hero_layout.addLayout(quick_row)
        layout.addWidget(hero_card)

        # 最近查詢（精簡膠囊列）
        self.recent_card, rc_body = self._build_entry_card(
            "stockLookupRecentCard",
            "最近查詢",
            "本次工作階段開過的個股",
        )
        self.recent_status_label = QLabel("本次尚無查詢紀錄。", self.recent_card)
        self.recent_status_label.setObjectName("stockLookupRecentEmpty")
        self.recent_status_label.setWordWrap(True)
        self.recent_status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt;")
        rc_body.addWidget(self.recent_status_label)
        self._recent_buttons_host = QWidget(self.recent_card)
        self._recent_buttons_grid = QGridLayout(self._recent_buttons_host)
        self._recent_buttons_grid.setContentsMargins(0, 0, 0, 0)
        self._recent_buttons_grid.setSpacing(6)
        rc_body.addWidget(self._recent_buttons_host)
        layout.addWidget(self.recent_card)

        # 自選股票（多欄膠囊網格）
        self.watchlist_card, wl_body = self._build_entry_card(
            "stockLookupWatchlistCard",
            "自選快速切換",
            "點選任一自選標的開啟個股研究",
        )
        self.watchlist_status_label = QLabel(
            "尚未加入自選股票。可前往「自選與名單」新增。", self.watchlist_card
        )
        self.watchlist_status_label.setObjectName("stockLookupWatchlistEmpty")
        self.watchlist_status_label.setWordWrap(True)
        self.watchlist_status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt;")
        wl_body.addWidget(self.watchlist_status_label)
        self._watchlist_buttons_host = QWidget(self.watchlist_card)
        self._watchlist_buttons_grid = QGridLayout(self._watchlist_buttons_host)
        self._watchlist_buttons_layout = self._watchlist_buttons_grid
        self._watchlist_buttons_grid.setContentsMargins(0, 0, 0, 0)
        self._watchlist_buttons_grid.setSpacing(6)
        wl_body.addWidget(self._watchlist_buttons_host)
        layout.addWidget(self.watchlist_card)

        # 常用標的快查（多欄膠囊列）
        quick_card = QFrame(self)
        quick_card.setObjectName("stockLookupQuickSamples")
        quick_card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        quick_card.setStyleSheet(
            f"QFrame#stockLookupQuickSamples {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        quick_layout = QVBoxLayout(quick_card)
        quick_layout.setContentsMargins(14, 10, 14, 10)
        quick_layout.setSpacing(6)
        quick_title = QLabel("常用標的快查", quick_card)
        quick_title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700; font-size: 10pt;"
        )
        quick_layout.addWidget(quick_title)
        self._quick_grid = QGridLayout()
        self._quick_grid.setSpacing(6)
        self._quick_buttons: list[QPushButton] = []
        self._quick_columns = 0
        quick_layout.addLayout(self._quick_grid)
        for sample_code, sample_name in (
            ("2330", "台積電"), ("0050", "元大台灣50"), ("2317", "鴻海"),
            ("2454", "聯發科"), ("2881", "富邦金"),
        ):
            qbtn = QPushButton(f"{sample_code} {sample_name}", quick_card)
            qbtn.setProperty("variant", "secondary")
            qbtn.setStyleSheet(_CHIP_STYLE)
            qbtn.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            qbtn.setMinimumWidth(136)
            qbtn.setMaximumWidth(260)
            qbtn.clicked.connect(lambda _checked=False, c=sample_code: self._select_stock(c))
            self._quick_buttons.append(qbtn)
        self._reflow_quick_buttons()
        layout.addWidget(quick_card)

        layout.addStretch(1)

        self._render_watchlist_entries()
        self._render_recent_entries()

    @staticmethod
    def _build_entry_card(object_name: str, heading_text: str, subtitle_text: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName(object_name)
        card.setStyleSheet(
            f"QFrame#{object_name} {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        body = QVBoxLayout(card)
        body.setContentsMargins(14, 10, 14, 10)
        body.setSpacing(6)
        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        heading = QLabel(heading_text, card)
        heading.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10pt; font-weight: 700;"
        )
        subtitle = QLabel(subtitle_text, card)
        subtitle.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt;")
        top_row.addWidget(heading)
        top_row.addWidget(subtitle, 1)
        body.addLayout(top_row)
        return card, body

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._reflow_quick_buttons()
        self._reflow_chip_grid(self._watchlist_buttons, self._watchlist_buttons_grid, "_watchlist_columns")
        self._reflow_chip_grid(self._recent_buttons, self._recent_buttons_grid, "_recent_columns")

    def _available_grid_width(self) -> int:
        margins = self.layout().contentsMargins() if self.layout() is not None else None
        left = margins.left() if margins is not None else 0
        right = margins.right() if margins is not None else 0
        return max(260, self.width() - left - right - 60)

    def _reflow_chip_grid(
        self,
        buttons: list[QPushButton],
        grid: QGridLayout,
        columns_attr: str,
        *,
        force: bool = False,
    ) -> None:
        if not buttons:
            setattr(self, columns_attr, 0)
            return
        width = self._available_grid_width()
        button_width = max(140, max(button.sizeHint().width() for button in buttons))
        spacing = grid.spacing()
        columns = max(1, min(len(buttons), 5, (width + spacing) // (button_width + spacing)))
        if not force and columns == getattr(self, columns_attr, 0):
            return
        for col in range(6):
            grid.setColumnStretch(col, 0)
        for button in buttons:
            grid.removeWidget(button)
        for index, button in enumerate(buttons):
            grid.addWidget(button, index // columns, index % columns, Qt.AlignmentFlag.AlignLeft)
        grid.setColumnStretch(columns, 1)
        setattr(self, columns_attr, columns)

    def _reflow_quick_buttons(self) -> None:
        width = self._available_grid_width()
        button_width = max(button.sizeHint().width() for button in self._quick_buttons)
        spacing = self._quick_grid.spacing()
        columns = max(1, min(len(self._quick_buttons), (width + spacing) // (button_width + spacing)))
        if columns == self._quick_columns:
            return
        for col in range(len(self._quick_buttons) + 1):
            self._quick_grid.setColumnStretch(col, 0)
        for button in self._quick_buttons:
            self._quick_grid.removeWidget(button)
        for index, button in enumerate(self._quick_buttons):
            self._quick_grid.addWidget(button, index // columns, index % columns, Qt.AlignmentFlag.AlignLeft)
        self._quick_grid.setColumnStretch(columns, 1)
        self._quick_columns = columns

    def set_watchlist_entries(
        self,
        entries: Sequence[Mapping[str, object] | tuple[str, str]],
        *,
        error_message: str = "",
    ) -> None:
        """更新實際自選名單入口；絕不填入示意或假股票。"""
        parsed: list[tuple[str, str]] = []
        seen: set[str] = set()
        for item in entries:
            if isinstance(item, Mapping):
                code = str(item.get("stock_code") or item.get("code") or "").strip()
                name = str(item.get("stock_name") or item.get("name") or "").strip()
            else:
                code = str(item[0]).strip() if len(item) > 0 else ""
                name = str(item[1]).strip() if len(item) > 1 else ""
            if not code or code in seen:
                continue
            if not name or name == code or name.casefold() in {"none", "nan"}:
                name = ""
            seen.add(code)
            parsed.append((code, name))
        if parsed == self._watchlist_entries and self._watchlist_error == str(error_message or "").strip():
            return
        self._watchlist_entries = parsed
        self._watchlist_error = str(error_message or "").strip()
        self._render_watchlist_entries()

    def record_recent_query(self, stock_code: str, stock_name: str = "", *, data_date: str = "") -> None:
        """紀錄本次工作階段實際開啟過的個股（置頂去重，最多 8 筆）。"""
        code = str(stock_code or "").strip()
        if not code:
            return
        name = str(stock_name or "").strip()
        date_text = str(data_date or "").strip()
        existing_name = next((n for c, n, _d in self._recent_entries if c == code and n), "")
        if self._recent_entries and self._recent_entries[0] == (code, name or existing_name, date_text):
            return
        self._recent_entries = [
            (c, n, d) for c, n, d in self._recent_entries if c != code
        ]
        self._recent_entries.insert(0, (code, name or existing_name, date_text))
        self._recent_entries = self._recent_entries[:8]
        # 報告頁切股只同步清單資料，隱藏的入口卡片等返回時才建立。
        self._recent_render_pending = self.parentWidget() is not None and not self.isVisible()
        if not self._recent_render_pending:
            self._render_recent_entries()

    def showEvent(self, event) -> None:
        if getattr(self, "_recent_render_pending", False):
            self._recent_render_pending = False
            self._render_recent_entries()
        super().showEvent(event)

    def preferred_default_stock_code(self) -> str:
        """回傳直達個股研究時的預設標的：優先最近查詢，否則以 2330 作為中性基準（自選清單於左側 Rail 隨時點選）。"""
        if self._recent_entries:
            return self._recent_entries[0][0]
        return "2330"

    @staticmethod
    def _clear_grid(grid: QGridLayout) -> None:
        while grid.count():
            item = grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()

    def _select_stock(self, stock_code: str) -> None:
        code = str(stock_code or "").strip()
        if not code:
            return
        if self.query_edit is not None:
            self.query_edit.setText(code)
        self.stockSelected.emit(code)

    def _make_entry_button(self, code: str, name: str, meta: str = "") -> QPushButton:
        title = f"{code} {name}".strip() if name and name != code else code
        if meta:
            title = f"{title} · {meta}"
        button = QPushButton(title)
        button.setProperty("variant", "secondary")
        button.setStyleSheet(_CHIP_STYLE)
        button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        button.setMinimumWidth(140)
        button.setMaximumWidth(280)
        button.setToolTip(f"開啟一般個股研究：{code} {name}".strip())
        button.clicked.connect(lambda _checked=False, c=code: self._select_stock(c))
        return button

    def _render_watchlist_entries(self) -> None:
        self._clear_grid(self._watchlist_buttons_grid)
        self._watchlist_buttons = []
        if self._watchlist_error:
            self.watchlist_status_label.setText(
                "目前無法讀取自選名單。可直接在上方輸入代號查詢。"
            )
            self.watchlist_status_label.setToolTip(self._watchlist_error)
            self.watchlist_status_label.show()
            self._watchlist_buttons_host.hide()
            return
        self.watchlist_status_label.setToolTip("")
        if not self._watchlist_entries:
            self.watchlist_status_label.setText(
                "尚未加入自選股票。可前往「自選與名單」新增。"
            )
            self.watchlist_status_label.show()
            self._watchlist_buttons_host.hide()
            return
        self.watchlist_status_label.hide()
        self._watchlist_buttons_host.show()
        for code, name in self._watchlist_entries[:15]:
            self._watchlist_buttons.append(self._make_entry_button(code, name))
        self._reflow_chip_grid(
            self._watchlist_buttons, self._watchlist_buttons_grid, "_watchlist_columns", force=True
        )

    def _render_recent_entries(self) -> None:
        self._clear_grid(self._recent_buttons_grid)
        self._recent_buttons = []
        if not self._recent_entries:
            self.recent_status_label.setText("本次尚無查詢紀錄。")
            self.recent_status_label.show()
            self._recent_buttons_host.hide()
            return
        self.recent_status_label.hide()
        self._recent_buttons_host.show()
        for code, name, date_text in self._recent_entries:
            meta = date_text if date_text else ""
            self._recent_buttons.append(self._make_entry_button(code, name, meta))
        self._reflow_chip_grid(
            self._recent_buttons, self._recent_buttons_grid, "_recent_columns", force=True
        )

    def _submit(self) -> None:
        if self.query_edit is None:
            return
        value = self.query_edit.text().strip()
        if value:
            self.searchRequested.emit(value)

    def _submit_quick_jump(self) -> None:
        edit = getattr(self, "quick_jump_edit", None)
        if edit is None:
            return
        value = edit.text().strip()
        if not value:
            return
        if value.isascii() and value.isdigit() and 4 <= len(value) <= 6:
            edit.clear()
            self._select_stock(value)
        else:
            self.searchRequested.emit(value)
