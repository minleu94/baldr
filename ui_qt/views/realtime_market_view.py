"""共用富邦即時行情的自選看盤與個股五檔畫面。"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import time
from typing import Any
from zoneinfo import ZoneInfo

from PySide6.QtCore import QPoint, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QBoxLayout, QComboBox, QFrame, QGridLayout, QHeaderView, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QWidgetAction,
)

from app_module.market_index_reference import (
    IndexReferenceQuote, IndexReferenceSnapshot, MarketIndexReferenceService,
)
from app_module.realtime_market import LiveQuote, MarketSnapshot, RealtimeMarketService
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.page_header import PageHeader
from ui_qt.widgets.table_style import apply_financial_table_style
from ui_qt.workers.task_worker import TaskWorker


_TAIPEI = ZoneInfo("Asia/Taipei")


def _number(value: Decimal | int | None, suffix: str = "") -> str:
    if value is None:
        return "—"
    if isinstance(value, Decimal):
        return f"{value:,.2f}{suffix}"
    return f"{value:,}{suffix}"


def _put(table: QTableWidget, row: int, column: int, value: str, color: str | None = None) -> None:
    item = table.item(row, column)
    if item is None:
        item = QTableWidgetItem()
        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        table.setItem(row, column, item)
    if item.text() != value:
        item.setText(value)
    if color is not None and item.foreground().color().name().lower() != QColor(color).name().lower():
        item.setForeground(QColor(color))


def _status_text(snapshot: MarketSnapshot, quote: LiveQuote | None) -> str:
    if quote is None:
        return snapshot.message if snapshot.status != "connected" else snapshot.bootstrap_message or "已連線，等待此股票行情"
    market_date = quote.market_date or "未提供"
    received = quote.received_at.astimezone(_TAIPEI).strftime("%H:%M:%S")
    state = "試撮" if quote.is_trial else "收盤" if quote.is_close else "行情"
    if quote.source == "snapshot":
        state = "試撮快照" if quote.is_trial else "行情快照"
    if snapshot.status != "connected":
        state = "連線中斷前行情" if snapshot.status == "disconnected" else snapshot.message
    elif quote.market_date and quote.market_date != datetime.now(_TAIPEI).date().isoformat():
        state = "前次行情"
    age = max(0, int(time.monotonic() - quote.received_monotonic))
    age_text = f"（{age} 秒前）" if age >= 10 else ""
    return f"富邦｜{state}｜資料日 {market_date}｜本機接收 {received}{age_text}"


class RealtimeQuotePanel(QFrame):
    """可放在自選頁或一般個股頁的同源五檔。"""

    reconnectRequested = Signal()

    def __init__(self, parent: QWidget | None = None, *, collapsed_by_default: bool = False) -> None:
        super().__init__(parent)
        self.setObjectName("realtimeQuotePanel")
        self.setStyleSheet(
            f"QFrame#realtimeQuotePanel {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)
        self.heading = QLabel("即時五檔", self)
        self.heading.setStyleSheet(f"font-weight: 700; color: {MIDNIGHT_ANALYST.text_primary};")
        title_row = QHBoxLayout()
        title_row.addWidget(self.heading, 1)
        self.reconnect_button = QPushButton("重新連線", self)
        self.reconnect_button.clicked.connect(self.reconnectRequested.emit)
        title_row.addWidget(self.reconnect_button)
        self.collapse_button = QPushButton("展開五檔" if collapsed_by_default else "收合五檔", self)
        self.collapse_button.clicked.connect(self._toggle_book)
        title_row.addWidget(self.collapse_button)
        layout.addLayout(title_row)
        self.price_label = QLabel("成交 —　漲跌 —　成交量 —", self)
        self.price_label.setAccessibleName("即時成交價格、漲跌與成交量")
        self.price_label.setWordWrap(True)
        layout.addWidget(self.price_label)
        self.status_label = QLabel("等待行情", self)
        self.status_label.setAccessibleName("即時行情來源與接收時間")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
        layout.addWidget(self.status_label)
        self.table = QTableWidget(5, 4, self)
        self.table.setObjectName("realtimeOrderBook")
        self.table.setAccessibleName("最佳五檔委買委賣")
        self.table.setHorizontalHeaderLabels(["委買量", "委買價", "委賣價", "委賣量"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.verticalHeader().setDefaultSectionSize(23)
        self.table.setFixedHeight(154)
        apply_financial_table_style(self.table, minimum_visible_rows=None)
        self.table.horizontalHeader().setMinimumSectionSize(30)
        self.table.verticalHeader().setDefaultSectionSize(23)
        self.table.setVisible(not collapsed_by_default)
        layout.addWidget(self.table)
        self.update_quote(None, None)

    def _toggle_book(self) -> None:
        visible = self.table.isHidden()
        self.table.setVisible(visible)
        self.collapse_button.setText("收合五檔" if visible else "展開五檔")

    def update_quote(self, snapshot: MarketSnapshot | None, quote: LiveQuote | None) -> None:
        if snapshot is None:
            self.heading.setText("即時五檔")
            self.price_label.setText("成交 —　漲跌 —　成交量 —")
            self.status_label.setText("等待行情")
        else:
            self.heading.setText(f"{quote.symbol} {quote.name}｜即時五檔" if quote else "即時五檔")
            if quote is None:
                self.price_label.setText("成交 —　漲跌 —　成交量 —")
            else:
                label = "試撮價" if quote.is_trial else "成交"
                last_trade = f"　最後成交 {_number(quote.last_trade)}" if quote.is_trial else ""
                self.price_label.setText(
                    f"{label} {_number(quote.last_price)}　漲跌 {_number(quote.change)} "
                    f"({_number(quote.change_percent, '%')})　成交量 {_number(quote.volume)}{last_trade}"
                )
            self.status_label.setText(_status_text(snapshot, quote))
        bids = quote.bids if quote else ()
        asks = quote.asks if quote else ()
        for row in range(5):
            bid = bids[row] if row < len(bids) else None
            ask = asks[row] if row < len(asks) else None
            _put(self.table, row, 0, _number(bid.size if bid else None))
            _put(self.table, row, 1, _number(bid.price if bid else None), MIDNIGHT_ANALYST.market_up)
            _put(self.table, row, 2, _number(ask.price if ask else None), MIDNIGHT_ANALYST.market_down)
            _put(self.table, row, 3, _number(ask.size if ask else None))


def _signed_number(value: Decimal | None, suffix: str = "") -> str:
    if value is None:
        return "—"
    prefix = "+" if value > 0 else ""
    return f"{prefix}{value:,.2f}{suffix}"


def _market_color(value: Decimal | None) -> str:
    if value is None or value == 0:
        return MIDNIGHT_ANALYST.market_flat
    return MIDNIGHT_ANALYST.market_up if value > 0 else MIDNIGHT_ANALYST.market_down


class InlineRealtimeQuoteWidget(QFrame):
    """嵌入個股報告標題列的精簡即時價格，五檔在彈出視窗呈現。"""

    reconnectRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("inlineRealtimeQuoteWidget")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setStyleSheet(
            f"QFrame#inlineRealtimeQuoteWidget {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-left: 3px solid {MIDNIGHT_ANALYST.accent}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        # 單列水平延展條：高度更精簡，讓下方 K 線與研究摘要整體上移
        top_row = QHBoxLayout(self)
        top_row.setContentsMargins(10, 3, 10, 3)
        top_row.setSpacing(10)
        self.tag_label = QLabel("富邦即時", self)
        self.tag_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.accent}; font-size: 8.5pt; font-weight: 700; border: none;")
        top_row.addWidget(self.tag_label, 0)
        self.price_label = QLabel("—", self)
        self.price_label.setAccessibleName("個股即時成交價")
        self.price_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 12.5pt; font-weight: 700; border: none;")
        top_row.addWidget(self.price_label, 0)
        self.change_label = QLabel("—", self)
        self.change_label.setAccessibleName("個股即時漲跌")
        self.change_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.market_flat}; font-size: 9.5pt; font-weight: 600; border: none;")
        top_row.addWidget(self.change_label, 0)
        self.status_label = QLabel("等待富邦行情", self)
        self.status_label.setAccessibleName("個股即時來源與時間")
        self.status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; border: none;")
        self.status_label.setMinimumWidth(0)
        top_row.addWidget(self.status_label, 1)
        self.book_button = QPushButton("五檔", self)
        self.book_button.setAccessibleName("展開個股即時五檔")
        self.book_button.setStyleSheet("padding: 1px 8px; min-height: 20px; font-size: 8.5pt;")
        self.book_menu = QMenu(self)
        self.book_panel = RealtimeQuotePanel(self.book_menu)
        self.book_panel.setMinimumWidth(320)
        self.book_panel.reconnectRequested.connect(self.reconnectRequested.emit)
        self.book_action = QWidgetAction(self.book_menu)
        self.book_action.setDefaultWidget(self.book_panel)
        self.book_menu.addAction(self.book_action)
        self.book_button.clicked.connect(
            lambda: self.book_menu.popup(self.book_button.mapToGlobal(QPoint(0, self.book_button.height())))
        )
        top_row.addWidget(self.book_button, 0)
        self.reconnect_button = QPushButton("重連", self)
        self.reconnect_button.setStyleSheet("padding: 1px 8px; min-height: 20px; font-size: 8.5pt;")
        self.reconnect_button.clicked.connect(self.reconnectRequested.emit)
        top_row.addWidget(self.reconnect_button, 0)
        self.update_quote(None, None)

    def update_quote(self, snapshot: MarketSnapshot | None, quote: LiveQuote | None) -> None:
        self.book_panel.update_quote(snapshot, quote)
        if snapshot is None or quote is None:
            self.tag_label.setText("富邦即時")
            self.price_label.setText("—")
            self.change_label.setText("—")
            self.change_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.market_flat}; font-size: 9.5pt; font-weight: 600;"
            )
            self.status_label.setText(
                snapshot.message if snapshot is not None and snapshot.status != "connected" else "等待富邦行情"
            )
            return
        self.tag_label.setText("富邦試撮" if quote.is_trial else "富邦即時")
        self.price_label.setText(_number(quote.last_price))
        color = _market_color(quote.change)
        if quote.change is None and quote.change_percent is None:
            self.change_label.setText("—")
        else:
            self.change_label.setText(
                f"{_signed_number(quote.change)} ({_signed_number(quote.change_percent, '%')})"
            )
        self.change_label.setStyleSheet(f"color: {color}; font-size: 9.5pt; font-weight: 600;")
        received = quote.received_at.astimezone(_TAIPEI).strftime("%H:%M:%S")
        market_date = quote.market_date or "—"
        prefix = "快照" if quote.source == "snapshot" else "試撮" if quote.is_trial else "行情"
        if snapshot.status != "connected":
            prefix = "已中斷"
        self.status_label.setText(f"量 {_number(quote.volume)}｜{prefix} {market_date} {received}")


class MarketIndexComparisonPanel(QFrame):
    """台股與美股大盤指數對比列（Yahoo 參考輪詢，無五檔）。"""

    refreshRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("marketIndexComparePanel")
        self.setStyleSheet(
            f"QFrame#marketIndexComparePanel {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        header = QHBoxLayout()
        header.setSpacing(8)
        title = QLabel("台美大盤對比", self)
        title.setStyleSheet(f"font-weight: 700; color: {MIDNIGHT_ANALYST.text_primary};")
        header.addWidget(title)
        self.status_label = QLabel("等待讀取台美大盤參考", self)
        self.status_label.setAccessibleName("台美大盤參考來源與更新時間")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
        header.addWidget(self.status_label, 1)
        self.refresh_button = QPushButton("更新大盤", self)
        self.refresh_button.clicked.connect(self.refreshRequested.emit)
        header.addWidget(self.refresh_button)
        self.collapse_button = QPushButton("收合大盤", self)
        self.collapse_button.clicked.connect(self._toggle_cards)
        header.addWidget(self.collapse_button)
        layout.addLayout(header)

        self.cards_host = QWidget(self)
        self.cards_grid = QGridLayout(self.cards_host)
        self.cards_grid.setContentsMargins(0, 0, 0, 0)
        self.cards_grid.setSpacing(6)
        layout.addWidget(self.cards_host)

        self._cards: dict[str, tuple[QFrame, QLabel, QLabel, QLabel]] = {}
        self._order: list[str] = []
        self._columns = 6

    def _toggle_cards(self) -> None:
        visible = self.cards_host.isHidden()
        self.cards_host.setVisible(visible)
        self.collapse_button.setText("收合大盤" if visible else "展開大盤")

    def set_columns(self, columns: int) -> None:
        columns = max(2, min(6, columns))
        if columns == self._columns:
            return
        self._columns = columns
        self._relayout_cards()

    def _relayout_cards(self) -> None:
        for index, symbol in enumerate(self._order):
            card = self._cards[symbol][0]
            self.cards_grid.removeWidget(card)
            row, col = divmod(index, self._columns)
            self.cards_grid.addWidget(card, row, col)
        for col in range(6):
            self.cards_grid.setColumnStretch(col, 1 if col < self._columns else 0)

    def _ensure_card(self, quote: IndexReferenceQuote) -> tuple[QFrame, QLabel, QLabel, QLabel]:
        existing = self._cards.get(quote.symbol)
        if existing is not None:
            return existing
        card = QFrame(self.cards_host)
        card.setObjectName("marketIndexCard")
        accent_border = MIDNIGHT_ANALYST.accent if quote.market == "TW" else MIDNIGHT_ANALYST.border
        card.setStyleSheet(
            f"QFrame#marketIndexCard {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-left: 3px solid {accent_border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_badge}px; }}"
        )
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(8, 6, 8, 6)
        card_layout.setSpacing(2)
        name_label = QLabel(f"{quote.name} ({quote.symbol})", card)
        name_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; font-weight: 600;")
        value_label = QLabel("—", card)
        value_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11pt; font-weight: 700;")
        change_label = QLabel("—", card)
        change_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.market_flat}; font-size: 9pt;")
        card_layout.addWidget(name_label)
        card_layout.addWidget(value_label)
        card_layout.addWidget(change_label)
        entry = (card, name_label, value_label, change_label)
        self._cards[quote.symbol] = entry
        self._order.append(quote.symbol)
        row, col = divmod(len(self._order) - 1, self._columns)
        self.cards_grid.addWidget(card, row, col)
        self.cards_grid.setColumnStretch(col, 1)
        return entry

    def update_snapshot(self, snapshot: IndexReferenceSnapshot) -> None:
        self.status_label.setText(snapshot.message)
        for quote in snapshot.quotes:
            _card, _name_label, value_label, change_label = self._ensure_card(quote)
            value_label.setText(_number(quote.last_price))
            color = _market_color(quote.change)
            if quote.change is None and quote.change_percent is None:
                change_text = "—"
            else:
                change_text = f"{_signed_number(quote.change)} ({_signed_number(quote.change_percent, '%')})"
            change_label.setText(change_text)
            change_label.setStyleSheet(f"color: {color}; font-size: 9pt; font-weight: 600;")


class RealtimeMarketView(QWidget):
    """單一行情服務可切換自選清單及個股頁的訂閱範圍。"""

    stockResearchRequested = Signal(str)
    watchlistChanged = Signal(str)
    watchlistGroupChanged = Signal(str)
    _MAX_GROUPS = 5
    _MAX_GROUP_STOCKS = 50

    def __init__(self, watchlist_service: Any, parent: QWidget | None = None,
                 *, market_service: RealtimeMarketService | None = None,
                 index_service: MarketIndexReferenceService | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("realtimeMarketView")
        self.market_service = market_service or RealtimeMarketService()
        self.index_service = index_service or MarketIndexReferenceService()
        self.watchlist_service = watchlist_service
        self._mode = "idle"
        self._focus = ""
        self._watch_focus = ""
        self._group_id = "default"
        self._groups: list[tuple[str, str, int]] = [("default", "預設觀察清單", 0)]
        self._known_group_ids = {"default"}
        self._groups_readable = True
        self._entries: list[tuple[str, str]] = []
        self._manual_source_ids: dict[str, str] = {}
        self._worker: TaskWorker | None = None
        self._worker_reload_requested = False
        self._stock_panel: RealtimeQuotePanel | None = None
        self._chart: Any = None
        self._chart_revision = -1
        self._chart_focus = ""
        self._chart_message = ""
        self._last_table_update = 0.0
        self._last_index_update = 0.0
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)
        root.addWidget(PageHeader("即時看盤", "富邦行情｜整股｜支援 5 組自選（每組最多 50 檔）與台美大盤對比", parent=self))
        controls = QHBoxLayout()
        self.symbol_edit = QLineEdit(self)
        self.symbol_edit.setPlaceholderText("輸入股票代號")
        self.symbol_edit.setAccessibleName("即時看盤股票代號")
        self.symbol_edit.setMaximumWidth(200)
        self.symbol_edit.returnPressed.connect(self._select_entered)
        controls.addWidget(self.symbol_edit)
        self.select_button = QPushButton("查看", self)
        self.select_button.clicked.connect(self._select_entered)
        controls.addWidget(self.select_button)
        self.add_watch_button = QPushButton("+ 加入自選", self)
        self.add_watch_button.clicked.connect(self._add_to_watchlist)
        controls.addWidget(self.add_watch_button)
        self.remove_watch_button = QPushButton("移除選中", self)
        self.remove_watch_button.clicked.connect(self._remove_selected_from_watchlist)
        controls.addWidget(self.remove_watch_button)
        self.refresh_button = QPushButton("重新讀取自選", self)
        self.refresh_button.clicked.connect(self._refresh_watchlist)
        controls.addWidget(self.refresh_button)
        self.open_button = QPushButton("開啟個股研究", self)
        self.open_button.setProperty("variant", "primary")
        self.open_button.clicked.connect(self._open_research)
        controls.addWidget(self.open_button)
        controls.addStretch(1)
        root.addLayout(controls)
        self.status = QLabel("選擇股票後載入行情。", self)
        self.status.setWordWrap(True)
        self.status.setAccessibleName("即時看盤狀態")
        self.status.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        root.addWidget(self.status)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setWidgetResizable(True)
        scroll_content = QWidget(self.scroll_area)
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 0, 0)
        scroll_layout.setSpacing(8)
        self.scroll_area.setWidget(scroll_content)

        self.index_panel = MarketIndexComparisonPanel(scroll_content)
        self.index_panel.refreshRequested.connect(self._refresh_index_reference)
        scroll_layout.addWidget(self.index_panel)

        body_widget = QWidget(scroll_content)
        self.body = QBoxLayout(QBoxLayout.Direction.LeftToRight, body_widget)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(8)
        scroll_layout.addWidget(body_widget, 1)

        left_pane = QWidget(body_widget)
        left_layout = QVBoxLayout(left_pane)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(6)
        group_row = QHBoxLayout()
        group_row.setContentsMargins(0, 0, 0, 0)
        group_row.setSpacing(6)
        group_label = QLabel("自選組別", left_pane)
        group_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: 600;")
        group_row.addWidget(group_label)
        self.group_combo = QComboBox(left_pane)
        self.group_combo.setObjectName("realtimeWatchlistGroupCombo")
        self.group_combo.setAccessibleName("即時看盤自選組別")
        self.group_combo.currentIndexChanged.connect(self._group_changed)
        group_row.addWidget(self.group_combo, 1)
        self.new_group_button = QPushButton("+ 新建組", left_pane)
        self.new_group_button.clicked.connect(self._create_group)
        group_row.addWidget(self.new_group_button)
        self.delete_group_button = QPushButton("刪除組", left_pane)
        self.delete_group_button.clicked.connect(self._delete_group)
        group_row.addWidget(self.delete_group_button)
        left_layout.addLayout(group_row)

        self.table = QTableWidget(0, 6, left_pane)
        self.table.setObjectName("realtimeWatchlist")
        self.table.setAccessibleName("自選股票即時行情")
        self.table.setHorizontalHeaderLabels(["代號", "名稱", "現價", "漲跌幅", "成交量", "狀態"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        apply_financial_table_style(self.table, minimum_visible_rows=None)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setMinimumSectionSize(40)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.cellDoubleClicked.connect(lambda _row, _column: self._open_research())
        left_layout.addWidget(self.table, 1)
        self.body.addWidget(left_pane, 3)
        side = QWidget(self)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.setSpacing(8)
        self.book = RealtimeQuotePanel(side, collapsed_by_default=True)
        self.book.reconnectRequested.connect(self.market_service.retry)
        side_layout.addWidget(self.book)
        self.chart_host = QWidget(side)
        self.chart_layout = QVBoxLayout(self.chart_host)
        self.chart_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.addWidget(self.chart_host, 1)
        self.body.addWidget(side, 4)
        root.addWidget(self.scroll_area, 1)
        self.timer = QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self._update)
        self._sync_open_button()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        width = event.size().width()
        self.body.setDirection(QBoxLayout.Direction.TopToBottom if width < 950
                               else QBoxLayout.Direction.LeftToRight)
        self.index_panel.set_columns(6 if width >= 980 else 3 if width >= 620 else 2)

    def attach_stock_panel(self, panel: QWidget) -> None:
        self._stock_panel = panel
        panel.reconnectRequested.connect(self.market_service.retry)
        panel.hide()

    def _refresh_index_reference(self) -> None:
        if self._mode == "watchlist":
            self.index_service.refresh()

    def show_watchlist(self) -> None:
        if self._mode == "watchlist":
            return
        self._mode = "watchlist"
        self._focus = self._watch_focus
        if self._stock_panel is not None:
            self._stock_panel.hide()
        if self._chart is None:
            from ui_qt.widgets.realtime_minute_chart import RealtimeMinuteChart
            self._chart = RealtimeMinuteChart(self.chart_host)
            self.chart_layout.addWidget(self._chart)
        self.index_service.start()
        self.index_panel.update_snapshot(self.index_service.snapshot())
        self.timer.start()
        self._reload_groups()
        self._refresh_watchlist()
        self._apply_symbols()

    def refresh_from_external(self, group_id: str | None = None) -> None:
        """從自選與名單同步組別與清單。"""
        if group_id and group_id != self._group_id:
            self._set_group(group_id)
        self._reload_groups()
        if self._mode == "watchlist":
            self._refresh_watchlist()

    def _set_group(self, group_id: str) -> None:
        """立即清除舊組呈現與訂閱，等待新組讀回。"""
        self._group_id = group_id
        self._watch_focus = ""
        self._entries = []
        self._manual_source_ids = {}
        with QSignalBlocker(self.table):
            self.table.clearSelection()
            self.table.setRowCount(0)
        if self._mode == "watchlist":
            self._focus = ""
            self._apply_symbols()
        self._sync_open_button()

    def _reload_groups(self) -> None:
        lister = getattr(self.watchlist_service, "list_watchlists", None)
        groups: list[tuple[str, str, int]] = []
        if callable(lister):
            try:
                for row in lister() or ():
                    if not isinstance(row, dict):
                        continue
                    gid = str(row.get("watchlist_id") or "").strip()
                    name = str(row.get("name") or gid).strip()
                    count = int(row.get("item_count") or 0)
                    if gid:
                        groups.append((gid, name, count))
            except Exception:
                self._groups_readable = False
                self._sync_group_buttons()
                self._sync_open_button()
                self.status.setText("無法讀取自選組別；保留目前選擇，請重新讀取。")
                return
        if not groups:
            groups = [("default", "預設觀察清單", len(self._entries))]
        if not any(group[0] == "default" for group in groups):
            groups.insert(0, ("default", "預設觀察清單", 0))
        self._groups_readable = True
        self._known_group_ids = {group[0] for group in groups}
        if self._group_id not in {group[0] for group in groups}:
            groups.append((self._group_id, "目前組別不可讀取", 0))
        self._groups = groups
        with QSignalBlocker(self.group_combo):
            self.group_combo.clear()
            for gid, name, count in self._groups:
                self.group_combo.addItem(f"{name} ({count} 筆)", gid)
            idx = self.group_combo.findData(self._group_id)
            if idx >= 0:
                self.group_combo.setCurrentIndex(idx)
        self._sync_group_buttons()

    def _sync_group_buttons(self) -> None:
        has_creator = callable(getattr(self.watchlist_service, "create_watchlist", None))
        has_deleter = callable(getattr(self.watchlist_service, "delete_watchlist", None))
        available = self._groups_readable and self._group_id in self._known_group_ids
        self.new_group_button.setEnabled(has_creator and self._groups_readable and len(self._known_group_ids) < self._MAX_GROUPS)
        self.delete_group_button.setEnabled(has_deleter and available and self._group_id != "default")
        self.add_watch_button.setEnabled(available and callable(getattr(self.watchlist_service, "add_stocks", None)))

    def _group_changed(self, _index: int) -> None:
        gid = str(self.group_combo.currentData() or "default")
        if gid == self._group_id:
            return
        self._set_group(gid)
        self._sync_group_buttons()
        self._refresh_watchlist()
        self.watchlistGroupChanged.emit(gid)

    def _create_group(self) -> None:
        creator = getattr(self.watchlist_service, "create_watchlist", None)
        if not callable(creator) or not self._groups_readable or len(self._known_group_ids) >= self._MAX_GROUPS:
            return
        name, ok = QInputDialog.getText(self, "新建自選組別", "請輸入自選清單名稱（最多 5 組）：")
        name = name.strip()
        if not ok or not name:
            return
        try:
            new_id = str(creator(name))
        except Exception as exc:
            QMessageBox.warning(self, "新建組別失敗", str(exc))
            return
        self._set_group(new_id)
        self._reload_groups()
        self._refresh_watchlist()
        self.watchlistChanged.emit(self._group_id)

    def _delete_group(self) -> None:
        deleter = getattr(self.watchlist_service, "delete_watchlist", None)
        group_id = self._group_id
        if (not callable(deleter) or group_id == "default" or not self._groups_readable
                or group_id not in self._known_group_ids):
            return
        reply = QMessageBox.question(
            self,
            "刪除自選組別",
            "確定刪除此自選清單組別？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        if group_id != self._group_id:
            self.status.setText("組別已變更；未刪除組別。")
            return
        try:
            if not deleter(group_id):
                self.status.setText("組別未刪除，請重新整理後確認。")
                return
        except Exception as exc:
            QMessageBox.warning(self, "刪除組別失敗", str(exc))
            return
        self._set_group("default")
        self._reload_groups()
        self._refresh_watchlist()
        self.watchlistChanged.emit(self._group_id)

    def _resolve_stock_name(self, code: str) -> str:
        quote = self.market_service.snapshot().quotes.get(code)
        if quote is not None and quote.name:
            return quote.name
        query = getattr(self.watchlist_service, "query_stock_names", None)
        if callable(query):
            try:
                mapping = query([code])
                if isinstance(mapping, dict) and mapping.get(code):
                    return str(mapping[code]).strip()
            except Exception:
                pass
        return ""

    def _add_to_watchlist(self) -> None:
        if not self._groups_readable or self._group_id not in self._known_group_ids:
            self.status.setText("目前組別無法核對；未新增股票。")
            return
        adder = getattr(self.watchlist_service, "add_stocks", None)
        if not callable(adder):
            self.status.setText("目前自選服務不支援直接新增。")
            return
        code = self.symbol_edit.text().strip().upper()
        if not (4 <= len(code) <= 6 and code.isascii() and code.isalnum()):
            self.status.setText("請先輸入 4 至 6 位股票代號再加入自選。")
            return
        getter = getattr(self.watchlist_service, "get_stocks", None)
        if not callable(getter):
            self.status.setText("無法核對目前組別容量，未加入自選。")
            return
        try:
            group_kwargs = {} if self._group_id == "default" else {"watchlist_id": self._group_id}
            current_rows = getter(**group_kwargs)
            if not isinstance(current_rows, (list, tuple)):
                raise ValueError("清單格式不符")
            manual_codes = {str(row.get("stock_code") or "").strip().upper()
                            for row in current_rows if isinstance(row, dict)
                            and row.get("source") == "manual" and not row.get("research_bookmark")}
        except Exception:
            self.status.setText("無法核對目前組別容量，未加入自選。")
            return
        if len(manual_codes) >= self._MAX_GROUP_STOCKS and code not in manual_codes:
            self.status.setText(f"此組自選已達 {self._MAX_GROUP_STOCKS} 檔上限，請切換或新建組別。")
            return
        name = self._resolve_stock_name(code)
        if not name:
            self.status.setText("找不到此股票的正式名稱，請確認代號後再加入自選。")
            return
        try:
            kwargs: dict[str, Any] = {"source": "manual"}
            if self._group_id != "default":
                kwargs["watchlist_id"] = self._group_id
            added = int(adder([{"stock_code": code, "stock_name": name}], **kwargs))
        except Exception as exc:
            self.status.setText(f"加入自選失敗：{exc}")
            return
        self._watch_focus = code
        self._focus = code
        self._reload_groups()
        self._refresh_watchlist()
        if added > 0:
            self.status.setText(f"已將 {code} 加入自選清單。")
            self.watchlistChanged.emit(self._group_id)
        else:
            self.status.setText(f"{code} 已在此自選清單中。")

    def _remove_selected_from_watchlist(self) -> None:
        if not self._groups_readable or self._group_id not in self._known_group_ids:
            self.status.setText("目前組別無法核對；未移除股票。")
            return
        remover = getattr(self.watchlist_service, "remove_stocks", None)
        if not callable(remover):
            self.status.setText("目前自選服務不支援移除。")
            return
        selected = self.table.selectionModel().selectedRows()
        row = selected[0].row() if selected else -1
        if not (0 <= row < len(self._entries)):
            self.status.setText("請先從左側清單選取要移除的股票。")
            return
        code = self._entries[row][0]
        try:
            group_kwargs = {} if self._group_id == "default" else {"watchlist_id": self._group_id}
            precise = getattr(self.watchlist_service, "remove_watchlist_item", None)
            if callable(precise):
                result = precise(code, self._manual_source_ids.get(code, ""), "manual", **group_kwargs)
                removed = int(getattr(result, "status", "") == "removed")
            else:
                getter = getattr(self.watchlist_service, "get_stocks", None)
                rows = getter(**group_kwargs) if callable(getter) else None
                matches = [item for item in rows or () if isinstance(item, dict)
                           and str(item.get("stock_code") or "").strip().upper() == code]
                if len(matches) != 1 or matches[0].get("source") != "manual" or matches[0].get("research_bookmark"):
                    self.status.setText("無法精確辨識純自選列，未移除任何來源。")
                    return
                removed = int(remover([code], **group_kwargs))
        except Exception as exc:
            self.status.setText(f"移除自選失敗：{exc}")
            return
        if self._watch_focus == code:
            self._watch_focus = ""
        self._reload_groups()
        self._refresh_watchlist()
        if removed > 0:
            self.status.setText(f"已從自選清單移除 {code}。")
            self.watchlistChanged.emit(self._group_id)

    def prepare_stock(self, symbol: str) -> None:
        """立即切換報價區身分，等待主視窗合併短時間內的換股訂閱。"""
        symbol = str(symbol or "").strip().upper()
        if self._mode in {"stock", "pending_stock"} and self._focus == symbol:
            return
        self.timer.stop()
        self._mode, self._focus = "pending_stock", symbol
        if self._stock_panel is not None:
            self._stock_panel.update_quote(None, None)
            self._stock_panel.show()

    def show_stock(self, symbol: str) -> None:
        symbol = str(symbol or "").strip().upper()
        if self._mode == "stock" and symbol == self._focus:
            return
        self._mode, self._focus = "stock", symbol
        self.index_service.pause()
        if self._stock_panel is not None:
            self._stock_panel.show()
            self._stock_panel.update_quote(None, None)
        self.market_service.set_symbols([symbol], symbol)
        self.timer.start()

    def pause(self) -> None:
        if self._mode == "idle":
            return
        self._mode = "idle"
        self.timer.stop()
        self.market_service.set_symbols([])
        self.index_service.pause()
        if self._stock_panel is not None:
            self._stock_panel.hide()

    def shutdown(self) -> None:
        self.pause()
        self.market_service.close()
        self.index_service.close()

    def _refresh_watchlist(self) -> None:
        if self._worker is not None:
            self._worker_reload_requested = True
            return
        getter = getattr(self.watchlist_service, "get_stocks", None)
        if not callable(getter):
            self._receive_watchlist([])
            return
        self.status.setText("正在讀取純自選…")
        group_id = self._group_id
        name_query = getattr(self.watchlist_service, "query_stock_names", None)

        def load_rows() -> object:
            rows = getter(watchlist_id=group_id) if group_id != "default" else getter()
            if not isinstance(rows, (tuple, list)) or not callable(name_query):
                return rows
            missing = []
            for row in rows:
                if not isinstance(row, dict) or str(row.get("source") or "").strip() != "manual":
                    continue
                code = str(row.get("stock_code") or "").strip().upper()
                name = str(row.get("stock_name") or "").strip()
                if code and (not name or name == code):
                    missing.append(code)
            if not missing:
                return rows
            try:
                resolved = name_query(missing)
            except Exception:
                return rows
            if not isinstance(resolved, dict):
                return rows
            enriched = []
            for row in rows:
                if isinstance(row, dict):
                    code = str(row.get("stock_code") or "").strip().upper()
                    name = str(row.get("stock_name") or "").strip()
                    looked_up = str(resolved.get(code) or "").strip()
                    if looked_up and (not name or name == code):
                        row = dict(row, stock_name=looked_up)
                enriched.append(row)
            return enriched

        worker = TaskWorker(load_rows)
        self._worker = worker
        self._worker_reload_requested = False
        worker.finished.connect(
            lambda value: self._receive_watchlist(value)
            if group_id == self._group_id and not self._worker_reload_requested else None
        )
        worker.error.connect(
            lambda _message: self.status.setText("無法讀取自選名單，可輸入代號查看。")
            if group_id == self._group_id and not self._worker_reload_requested else None
        )

        def cleanup() -> None:
            if self._worker is worker:
                self._worker = None
                reload_requested = self._worker_reload_requested
                self._worker_reload_requested = False
                if reload_requested and self._mode == "watchlist":
                    self._refresh_watchlist()
            worker.deleteLater()

        worker.native_thread_finished.connect(cleanup)
        worker.start()

    def _receive_watchlist(self, value: object) -> None:
        entries: list[tuple[str, str]] = []
        source_ids: dict[str, str] = {}
        if isinstance(value, (tuple, list)):
            for row in value:
                if not isinstance(row, dict) or str(row.get("source") or "").strip() != "manual":
                    continue
                if row.get("research_bookmark"):
                    continue
                code = str(row.get("stock_code") or "").strip().upper()
                name = str(row.get("stock_name") or "").strip()
                if code and (not name or name == code):
                    live_quote = self.market_service.snapshot().quotes.get(code)
                    if live_quote is not None and live_quote.name:
                        name = live_quote.name
                if code and code not in {entry[0] for entry in entries}:
                    entries.append((code, name))
                    source_ids[code] = str(row.get("source_id") or "").strip()
        self._entries = entries[:self._MAX_GROUP_STOCKS]
        self._manual_source_ids = source_ids
        prior = self._watch_focus
        watch_focus = prior
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(self._entries))
            for index, (code, name) in enumerate(self._entries):
                _put(self.table, index, 0, code)
                _put(self.table, index, 1, name or "—")
                for column in range(2, 6):
                    _put(self.table, index, column, "—")
            selected = next((i for i, entry in enumerate(self._entries) if entry[0] == prior), -1)
            if selected < 0 and self._entries and not prior:
                selected = 0
            if selected >= 0:
                self.table.selectRow(selected)
                watch_focus = self._entries[selected][0]
        self._watch_focus = watch_focus
        if self._mode == "watchlist":
            self._focus = watch_focus
        if len(entries) > self._MAX_GROUP_STOCKS:
            self.status.setText(f"此組純自選共 {len(entries)} 檔，目前顯示前 {self._MAX_GROUP_STOCKS} 檔。")
        elif not entries:
            self.status.setText("此組純自選尚無股票，可輸入代號查看或按「+ 加入自選」。")
        self._sync_open_button()
        if self._mode == "watchlist":
            self._apply_symbols()

    def _selection_changed(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._entries):
            self._focus = self._entries[row][0]
            self._watch_focus = self._focus
            self._sync_open_button()
            if self._mode == "watchlist":
                self._apply_symbols()

    def _select_entered(self) -> None:
        code = self.symbol_edit.text().strip().upper()
        if not (4 <= len(code) <= 6 and code.isascii() and code.isalnum()):
            self.status.setText("請輸入 4 至 6 位股票代號。")
            return
        self._focus = code
        self._watch_focus = code
        with QSignalBlocker(self.table):
            self.table.clearSelection()
            for index, entry in enumerate(self._entries):
                if entry[0] == code:
                    self.table.selectRow(index)
                    break
        self._sync_open_button()
        self._apply_symbols()

    def _sync_open_button(self) -> None:
        self.open_button.setEnabled(bool(self._focus))
        selected = self.table.selectionModel().selectedRows()
        self.remove_watch_button.setEnabled(bool(
            self._groups_readable and self._group_id in self._known_group_ids
            and selected and 0 <= selected[0].row() < len(self._entries)
        ))

    def _open_research(self) -> None:
        if self._focus:
            self.stockResearchRequested.emit(self._focus)

    def _apply_symbols(self) -> None:
        symbols = [entry[0] for entry in self._entries]
        if self._focus and self._focus not in symbols:
            symbols.append(self._focus)
        self.market_service.set_symbols(symbols, self._focus)
        self._chart_revision = -1
        self._update()

    def _update(self) -> None:
        if self._mode in {"idle", "pending_stock"}:
            return
        snapshot = self.market_service.snapshot()
        quote = snapshot.quotes.get(self._focus)
        if self._mode == "stock":
            if self._stock_panel is not None:
                self._stock_panel.update_quote(snapshot, quote)
            return
        self.book.update_quote(snapshot, quote)
        self.status.setText(_status_text(snapshot, quote))
        now = time.monotonic()
        if now - self._last_index_update >= 1.0:
            self.index_panel.update_snapshot(self.index_service.snapshot())
            self._last_index_update = now
        if now - self._last_table_update >= 0.5:
            for row, (symbol, name) in enumerate(self._entries):
                item = snapshot.quotes.get(symbol)
                if item is not None and item.name and (not name or name == symbol):
                    _put(self.table, row, 1, item.name)
                change = item.change_percent if item else None
                color = (MIDNIGHT_ANALYST.market_up if change is not None and change > 0 else
                         MIDNIGHT_ANALYST.market_down if change is not None and change < 0 else
                         MIDNIGHT_ANALYST.market_flat)
                _put(self.table, row, 2, _number(item.last_price if item else None), color)
                _put(self.table, row, 3, _number(change, "%"), color)
                _put(self.table, row, 4, _number(item.volume if item else None))
                if item is None:
                    state = "—"
                else:
                    marker = "快照" if item.source == "snapshot" else "試撮" if item.is_trial else "行情"
                    if snapshot.status != "connected":
                        marker = "已中斷"
                    elif item.market_date and item.market_date != datetime.now(_TAIPEI).date().isoformat():
                        marker = "前次"
                    state = f"{marker} {item.received_at.astimezone(_TAIPEI):%H:%M:%S}"
                _put(self.table, row, 5, state)
            self._last_table_update = now
        if self._chart is not None and (self._chart_revision != snapshot.candle_revision
                                       or self._chart_focus != self._focus
                                       or self._chart_message != snapshot.bootstrap_message):
            self._chart_focus = self._focus
            self._chart_revision = snapshot.candle_revision
            self._chart_message = snapshot.bootstrap_message
            self._chart.set_candles(self._focus, snapshot.candles, snapshot.bootstrap_message)
