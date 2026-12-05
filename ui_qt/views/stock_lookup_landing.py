"""直接查股入口；展示實際自選與本次查詢紀錄，無紀錄時提供明確引導。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QBoxLayout,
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


class StockLookupLanding(QWidget):
    searchRequested = Signal(str)
    stockSelected = Signal(str)

    def __init__(self, parent=None, *, embedded_search: bool = True) -> None:
        super().__init__(parent)
        self.setObjectName("stockLookupLanding")
        self._recent_entries: list[tuple[str, str, str]] = []
        self._watchlist_entries: list[tuple[str, str]] = []
        self._watchlist_error: str = ""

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
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        hero_card = QFrame(self)
        hero_card.setObjectName("stockLookupHeroCard")
        hero_card.setStyleSheet(
            f"QFrame#stockLookupHeroCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        hero_layout = QVBoxLayout(hero_card)
        hero_layout.setContentsMargins(16, 14, 16, 14)
        hero_layout.setSpacing(8)

        title = QLabel("一般個股查詢")
        title.setProperty("role", "heading")
        title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 15pt; font-weight: 700;"
        )
        hero_layout.addWidget(title)

        explanation = QLabel(
            "輸入代號或名稱後，選擇一般個股研究。"
            if embedded_search
            else "使用上方搜尋（Ctrl+K）查找代號或名稱，也可開啟下方自選與最近查詢。"
        )
        explanation.setWordWrap(True)
        explanation.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9.5pt;")
        hero_layout.addWidget(explanation)

        self.query_edit = QLineEdit(hero_card) if embedded_search else None
        if self.query_edit is not None:
            row = QHBoxLayout()
            row.setSpacing(8)
            self.query_edit.setObjectName("stockLookupInput")
            self.query_edit.setPlaceholderText("輸入股票代號、名稱、題材或產業鏈（例如 2330 或 台積電）")
            self.query_edit.setAccessibleName("個股查詢文字")
            self.submit_button = QPushButton("尋找可用研究", hero_card)
            self.submit_button.setProperty("variant", "primary")
            self.submit_button.clicked.connect(self._submit)
            self.query_edit.returnPressed.connect(self._submit)
            row.addWidget(self.query_edit, 1)
            row.addWidget(self.submit_button)
            hero_layout.addLayout(row)
        layout.addWidget(hero_card)

        self._cards_row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._cards_row.setSpacing(12)

        # 左欄：實際自選名單入口
        self.watchlist_card, wl_body = self._build_entry_card(
            "stockLookupWatchlistCard",
            "自選股票快速入口",
            "僅顯示目前自選名單內實際存在的股票；點選開啟一般個股研究。",
        )
        self.watchlist_status_label = QLabel("目前自選名單尚未加入股票；可先輸入上方代號查詢，或前往「自選與名單」新增。", self.watchlist_card)
        self.watchlist_status_label.setObjectName("stockLookupWatchlistEmpty")
        self.watchlist_status_label.setWordWrap(True)
        self.watchlist_status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 9pt;")
        wl_body.addWidget(self.watchlist_status_label)
        self._watchlist_buttons_host = QWidget(self.watchlist_card)
        self._watchlist_buttons_layout = QVBoxLayout(self._watchlist_buttons_host)
        self._watchlist_buttons_layout.setContentsMargins(0, 0, 0, 0)
        self._watchlist_buttons_layout.setSpacing(6)
        wl_body.addWidget(self._watchlist_buttons_host)
        wl_body.addStretch(1)
        self._cards_row.addWidget(self.watchlist_card, 1)

        # 右欄：本次工作階段實際查過的個股
        self.recent_card, rc_body = self._build_entry_card(
            "stockLookupRecentCard",
            "最近查詢（本次工作階段）",
            "僅保留本次已實際開啟的個股，方便快速回看與對照；重開程式不保留。",
        )
        self.recent_status_label = QLabel("本次尚未載入一般個股研究。", self.recent_card)
        self.recent_status_label.setObjectName("stockLookupRecentEmpty")
        self.recent_status_label.setWordWrap(True)
        self.recent_status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 9pt;")
        rc_body.addWidget(self.recent_status_label)
        self._recent_buttons_host = QWidget(self.recent_card)
        self._recent_buttons_layout = QVBoxLayout(self._recent_buttons_host)
        self._recent_buttons_layout.setContentsMargins(0, 0, 0, 0)
        self._recent_buttons_layout.setSpacing(6)
        rc_body.addWidget(self._recent_buttons_host)
        rc_body.addStretch(1)
        self._cards_row.addWidget(self.recent_card, 1)

        layout.addLayout(self._cards_row)

        # 常用權值股快速入口（只觸發一般個股研究，不預設任何推薦）
        quick_card = QFrame(self)
        quick_card.setObjectName("stockLookupQuickSamples")
        quick_card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        quick_card.setStyleSheet(
            f"QFrame#stockLookupQuickSamples {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        quick_layout = QVBoxLayout(quick_card)
        quick_layout.setContentsMargins(12, 8, 12, 8)
        quick_layout.setSpacing(8)
        quick_title = QLabel("常用標的快查", quick_card)
        quick_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: 600; font-size: 9pt;")
        quick_layout.addWidget(quick_title)
        self._quick_grid = QGridLayout()
        self._quick_grid.setSpacing(8)
        self._quick_buttons: list[QPushButton] = []
        self._quick_columns = 0
        quick_layout.addLayout(self._quick_grid)
        for sample_code, sample_name in (
            ("2330", "台積電"), ("0050", "元大台灣50"), ("2317", "鴻海"),
            ("2454", "聯發科"), ("2881", "富邦金"),
        ):
            qbtn = QPushButton(f"{sample_code} {sample_name}", quick_card)
            qbtn.setProperty("variant", "secondary")
            qbtn.clicked.connect(lambda _checked=False, c=sample_code: self._select_stock(c))
            self._quick_buttons.append(qbtn)
        self._reflow_quick_buttons()
        layout.addWidget(quick_card)

        # 底部精簡導覽提示（僅說明本頁研究範圍）
        guide_card = QFrame(self)
        guide_card.setObjectName("stockLookupScopeGuide")
        guide_card.setStyleSheet(
            f"QFrame#stockLookupScopeGuide {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        guide_layout = QHBoxLayout(guide_card)
        guide_layout.setContentsMargins(12, 8, 12, 8)
        guide_layout.setSpacing(12)
        guide_label = QLabel(
            "研究報告包含：日線 K 棒／均線摘要預覽（可開完整互動圖）｜月營收與法人／信用／集保構面｜來源日期、缺失限制與原保存版本核對。",
            guide_card,
        )
        guide_label.setWordWrap(True)
        guide_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
        guide_layout.addWidget(guide_label, 1)
        layout.addWidget(guide_card)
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
        body.setContentsMargins(14, 12, 14, 12)
        body.setSpacing(8)
        heading = QLabel(heading_text, card)
        heading.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11pt; font-weight: 700;"
        )
        subtitle = QLabel(subtitle_text, card)
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt;")
        body.addWidget(heading)
        body.addWidget(subtitle)
        return card, body

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._cards_row.setDirection(
            QBoxLayout.Direction.TopToBottom if self.width() < 760 else QBoxLayout.Direction.LeftToRight
        )
        self._reflow_quick_buttons()

    def _reflow_quick_buttons(self) -> None:
        width = self.width() - self.layout().contentsMargins().left() - self.layout().contentsMargins().right() - 24
        button_width = max(button.sizeHint().width() for button in self._quick_buttons)
        spacing = self._quick_grid.spacing()
        columns = max(1, min(len(self._quick_buttons), (width + spacing) // (button_width + spacing)))
        if columns == self._quick_columns:
            return
        for button in self._quick_buttons:
            self._quick_grid.removeWidget(button)
        for index, button in enumerate(self._quick_buttons):
            self._quick_grid.addWidget(button, index // columns, index % columns)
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
            if len(parsed) >= 12:
                break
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
        self._recent_entries = [
            (c, n, d) for c, n, d in self._recent_entries if c != code
        ]
        self._recent_entries.insert(0, (code, name or existing_name, date_text))
        self._recent_entries = self._recent_entries[:8]
        self._render_recent_entries()

    @staticmethod
    def _clear_layout(layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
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
            title = f"{title}（{meta}）"
        button = QPushButton(title)
        button.setProperty("variant", "secondary")
        button.setStyleSheet("QPushButton { text-align: left; padding: 6px 10px; }")
        button.setToolTip(f"開啟一般個股研究：{code} {name}".strip())
        button.clicked.connect(lambda _checked=False, c=code: self._select_stock(c))
        return button

    def _render_watchlist_entries(self) -> None:
        self._clear_layout(self._watchlist_buttons_layout)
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
        for code, name in self._watchlist_entries:
            self._watchlist_buttons_layout.addWidget(self._make_entry_button(code, name))

    def _render_recent_entries(self) -> None:
        self._clear_layout(self._recent_buttons_layout)
        if not self._recent_entries:
            self.recent_status_label.setText(
                "本次尚無查詢紀錄。"
            )
            self.recent_status_label.show()
            self._recent_buttons_host.hide()
            return
        self.recent_status_label.hide()
        self._recent_buttons_host.show()
        for code, name, date_text in self._recent_entries:
            meta = f"行情日 {date_text}" if date_text else "行情日未知"
            self._recent_buttons_layout.addWidget(self._make_entry_button(code, name, meta))

    def _submit(self) -> None:
        if self.query_edit is None:
            return
        value = self.query_edit.text().strip()
        if value:
            self.searchRequested.emit(value)
