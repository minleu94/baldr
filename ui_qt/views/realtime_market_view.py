"""共用富邦即時行情的自選看盤與個股五檔畫面。"""

from __future__ import annotations

from collections import deque
from datetime import datetime
from decimal import Decimal
import time
from typing import Any, Callable
from zoneinfo import ZoneInfo

from PySide6.QtCore import QEvent, QPoint, QRectF, QSignalBlocker, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QBoxLayout, QButtonGroup, QComboBox, QFrame, QGridLayout, QHeaderView, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
    QStyle, QStyledItemDelegate, QStyleOptionViewItem,
    QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget, QWidgetAction,
)

from app_module.market_index_reference import (
    IndexReferenceQuote, IndexReferenceSnapshot, MarketIndexReferenceService,
)
from app_module.realtime_market import LiveQuote, MarketSnapshot, RealtimeMarketService
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.page_header import PageHeader
from ui_qt.widgets.status_badge import StatusBadge
from ui_qt.widgets.table_style import apply_financial_table_style
from ui_qt.workers.task_worker import TaskWorker


_TAIPEI = ZoneInfo("Asia/Taipei")
_ROLE_RAW_VOLUME = Qt.ItemDataRole.UserRole + 1
_ROLE_DIRECTION = Qt.ItemDataRole.UserRole + 2


class _WatchlistRowDelegate(QStyledItemDelegate):
    """自選清單列繪製器：深海藍選取底＋左側青色識別條，保留紅漲綠跌與相對量能條。"""

    def __init__(self, max_volume_getter: Callable[[], int], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._max_volume_getter = max_volume_getter

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:  # noqa: N802
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = option.rect
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        col = index.column()
        row = index.row()

        # 背景層：徹底取代系統預設亮青底，維持深色對比
        if selected:
            bg = QColor(MIDNIGHT_ANALYST.table_selected)
        elif hovered:
            bg = QColor(MIDNIGHT_ANALYST.table_hover)
        elif row % 2 == 1:
            bg = QColor(MIDNIGHT_ANALYST.surface_2)
        else:
            bg = QColor(MIDNIGHT_ANALYST.surface_1)
        painter.fillRect(rect, bg)

        # 選取列上下細線與左側 3px 青色識別條
        if selected:
            accent_line = QColor(MIDNIGHT_ANALYST.accent)
            accent_line.setAlpha(60)
            painter.fillRect(rect.left(), rect.top(), rect.width(), 1, accent_line)
            painter.fillRect(rect.left(), rect.bottom(), rect.width(), 1, accent_line)
            if col == 0:
                painter.fillRect(rect.left(), rect.top(), 3, rect.height(), QColor(MIDNIGHT_ANALYST.accent))

        # 底部極細分隔線
        grid_color = QColor(MIDNIGHT_ANALYST.border_subtle)
        painter.fillRect(rect.left(), rect.bottom(), rect.width(), 1, grid_color)

        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        direction = index.data(_ROLE_DIRECTION)
        dir_val = int(direction) if isinstance(direction, int) else 0

        font = QFont(option.font)
        if col == 0:
            font.setBold(True)
            color = QColor(MIDNIGHT_ANALYST.accent_hover if selected else MIDNIGHT_ANALYST.accent)
            align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            text_rect = rect.adjusted(9, 0, -4, 0)
            painter.setFont(font)
            painter.setPen(color)
            painter.drawText(text_rect, align, text)
        elif col == 1:
            if selected:
                font.setBold(True)
            color = QColor("#ffffff" if selected else MIDNIGHT_ANALYST.text_primary)
            align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            text_rect = rect.adjusted(6, 0, -6, 0)
            painter.setFont(font)
            painter.setPen(color)
            elided = painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, text_rect.width())
            painter.drawText(text_rect, align, elided)
        elif col in (2, 3):
            font.setBold(True)
            if dir_val > 0:
                color = QColor(MIDNIGHT_ANALYST.market_up)
            elif dir_val < 0:
                color = QColor(MIDNIGHT_ANALYST.market_down)
            else:
                color = QColor(MIDNIGHT_ANALYST.market_flat if not selected else MIDNIGHT_ANALYST.text_primary)
            painter.setFont(font)
            painter.setPen(color)
            painter.drawText(rect.adjusted(4, 0, -8, 0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, text)
        elif col == 4:
            # 漲跌幅膠囊徽章：選取時依舊紅漲綠跌一目了然
            font.setBold(True)
            if dir_val > 0:
                fg = QColor("#ff6b6b")
                pill_bg = QColor(239, 68, 68, 38)
                pill_border = QColor(239, 68, 68, 85)
            elif dir_val < 0:
                fg = QColor("#4ade80")
                pill_bg = QColor(34, 197, 94, 38)
                pill_border = QColor(34, 197, 94, 85)
            else:
                fg = QColor(MIDNIGHT_ANALYST.market_flat)
                pill_bg = QColor(168, 179, 194, 24)
                pill_border = QColor(168, 179, 194, 52)
            pill = QRectF(rect.adjusted(4, 4, -5, -5))
            if text and text != "—":
                painter.setBrush(pill_bg)
                painter.setPen(QPen(pill_border, 1))
                painter.drawRoundedRect(pill, 4.0, 4.0)
            painter.setFont(font)
            painter.setPen(fg)
            painter.drawText(rect.adjusted(4, 0, -9, 0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, text)
        elif col == 5:
            # 成交量（張）＋ 底部極細相對量能條
            raw_vol = index.data(_ROLE_RAW_VOLUME)
            vol_int = int(raw_vol) if isinstance(raw_vol, int) and raw_vol > 0 else 0
            max_vol = max(1, self._max_volume_getter())
            text_color = QColor("#ffffff" if selected else MIDNIGHT_ANALYST.text_primary)
            painter.setFont(font)
            painter.setPen(text_color)
            painter.drawText(rect.adjusted(4, 0, -8, -4), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, text)
            if vol_int > 0:
                bar_max_w = max(8, rect.width() - 16)
                bar_w = max(3, int(round(bar_max_w * min(1.0, vol_int / max_vol))))
                bar_color = QColor(
                    MIDNIGHT_ANALYST.market_up if dir_val > 0
                    else MIDNIGHT_ANALYST.market_down if dir_val < 0
                    else MIDNIGHT_ANALYST.text_muted
                )
                bar_color.setAlpha(150)
                bar_x = rect.right() - 8 - bar_w
                bar_y = rect.bottom() - 4
                painter.fillRect(bar_x, bar_y, bar_w, 2, bar_color)
        else:
            color = QColor(MIDNIGHT_ANALYST.text_secondary if not selected else MIDNIGHT_ANALYST.text_primary)
            painter.setFont(font)
            painter.setPen(color)
            painter.drawText(rect.adjusted(4, 0, -6, 0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, text)

        painter.restore()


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


def _watch_quote_summary(
    snapshot: MarketSnapshot, entries: list[tuple[str, str]], market_day: str
) -> str:
    """統計同日可用報價，缺值、試撮與前次行情各自保留。"""
    if not entries:
        return "此組純自選目前沒有股票。"
    if snapshot.status != "connected":
        return f"此組 {len(entries)} 檔｜連線未就緒，暫不統計漲跌。{snapshot.message}"
    up = down = flat = unknown = trial = stale = 0
    for symbol, _ in entries:
        quote = snapshot.quotes.get(symbol)
        if quote is None or not quote.market_date:
            unknown += 1
        elif quote.market_date != market_day:
            stale += 1
        elif quote.is_trial:
            trial += 1
        elif quote.change_percent is None:
            unknown += 1
        elif quote.change_percent > 0:
            up += 1
        elif quote.change_percent < 0:
            down += 1
        else:
            flat += 1
    return (
        f"此組 {len(entries)} 檔｜同日上漲 {up}、下跌 {down}、平盤 {flat}"
        f"｜試撮 {trial}、前次行情 {stale}、待報價 {unknown}"
        f"｜富邦資料日 {market_day}；含同日快照"
    )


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
        self._last_quote: LiveQuote | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(4)
        self.heading = QLabel("即時五檔", self)
        self.heading.setStyleSheet(f"font-size:11pt; font-weight:700; color:{MIDNIGHT_ANALYST.accent_hover};")
        title_row = QHBoxLayout()
        title_row.addWidget(self.heading, 1)
        self.reconnect_button = QPushButton("重新連線", self)
        self.reconnect_button.clicked.connect(self.reconnectRequested.emit)
        title_row.addWidget(self.reconnect_button)
        self.collapse_button = QPushButton("展開五檔" if collapsed_by_default else "收合五檔", self)
        self.collapse_button.clicked.connect(self._toggle_book)
        title_row.addWidget(self.collapse_button)
        layout.addLayout(title_row)
        price_phase_row = QHBoxLayout()
        price_phase_row.setContentsMargins(0, 0, 0, 0)
        price_phase_row.setSpacing(8)
        self.price_label = QLabel("成交 —　漲跌 —　成交量 —", self)
        self.price_label.setAccessibleName("即時成交價格、漲跌與成交量")
        self.price_label.setWordWrap(True)
        self._price_color = ""
        self.price_label.setMinimumWidth(0)
        self.phase_time_badge = StatusBadge("待連線", tone="neutral", parent=self)
        self.phase_time_badge.setObjectName("realtimeQuotePhaseTimeBadge")
        self.phase_time_badge.setAccessibleName("交易階段與報價時刻")
        price_phase_row.addWidget(self.price_label, 1)
        price_phase_row.addWidget(self.phase_time_badge, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(price_phase_row)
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
        self.table.setStyleSheet(self.table.styleSheet() + """
            QTableWidget#realtimeOrderBook::item { padding: 3px 2px; }
            QTableWidget#realtimeOrderBook QHeaderView::section { padding: 4px 2px; }
        """)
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
        if snapshot is None and quote is None:
            self._last_quote = None
            self.heading.setText("即時五檔")
            self.price_label.setText("成交 —　漲跌 —　成交量 —")
            self.phase_time_badge.setText("待連線")
            self.phase_time_badge.set_tone("neutral")
            self.status_label.setText("等待行情")
            effective_quote = None
        else:
            if quote is not None:
                self._last_quote = quote
            effective_quote = quote if quote is not None else (
                self._last_quote if snapshot is not None and snapshot.status != "connected" else None
            )
            self.heading.setText(
                f"{effective_quote.symbol} {effective_quote.name}｜即時五檔" if effective_quote else "即時五檔"
            )
            if effective_quote is None:
                self.price_label.setText("成交 —　漲跌 —　成交量 —")
                if snapshot is not None and snapshot.status != "connected":
                    self.phase_time_badge.setText("已斷線" if snapshot.status == "disconnected" else "未連線")
                    self.phase_time_badge.set_tone("warning")
                else:
                    self.phase_time_badge.setText("待報價")
                    self.phase_time_badge.set_tone("neutral")
            else:
                label = "試撮價" if effective_quote.is_trial else "成交"
                last_trade = f"　最後成交 {_number(effective_quote.last_trade)}" if effective_quote.is_trial else ""
                self.price_label.setText(
                    f"{label} {_number(effective_quote.last_price)}　漲跌 {_number(effective_quote.change)} "
                    f"({_number(effective_quote.change_percent, '%')})　成交量 {_number(effective_quote.volume)}{last_trade}"
                )
                ts = effective_quote.received_at.astimezone(_TAIPEI).strftime("%H:%M:%S")
                today_iso = datetime.now(_TAIPEI).date().isoformat()
                if snapshot is not None and snapshot.status != "connected":
                    badge_prefix = "已斷線" if snapshot.status == "disconnected" else "已暫停"
                    self.phase_time_badge.setText(f"{badge_prefix}·保留 {ts}")
                    self.phase_time_badge.set_tone("error" if snapshot.status == "disconnected" else "warning")
                elif effective_quote.market_date and effective_quote.market_date != today_iso:
                    self.phase_time_badge.setText(f"過期 {effective_quote.market_date} {ts}")
                    self.phase_time_badge.set_tone("warning")
                else:
                    phase = (
                        "試撮快照" if effective_quote.source == "snapshot" and effective_quote.is_trial
                        else "快照" if effective_quote.source == "snapshot"
                        else "試撮" if effective_quote.is_trial
                        else "收盤" if effective_quote.is_close
                        else "盤中"
                    )
                    self.phase_time_badge.setText(f"{phase} {ts}")
                    self.phase_time_badge.set_tone("info" if effective_quote.is_trial else "success")
            self.status_label.setText(_status_text(snapshot, effective_quote))
        color = _market_color(effective_quote.change_percent if effective_quote else None)
        if color != self._price_color:
            self._price_color = color
            self.price_label.setStyleSheet(f"color:{color};font-size:11pt;font-weight:600;")
        bids = effective_quote.bids if effective_quote else ()
        asks = effective_quote.asks if effective_quote else ()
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
        self._last_quote: LiveQuote | None = None
        self.setObjectName("inlineRealtimeQuoteWidget")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setStyleSheet(
            f"QFrame#inlineRealtimeQuoteWidget {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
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
        if snapshot is None and quote is None:
            self._last_quote = None
            self.tag_label.setText("富邦即時")
            self.tag_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.accent}; font-size: 8.5pt; font-weight: 700; border: none;"
            )
            self.price_label.setText("—")
            self.change_label.setText("—")
            self.change_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.market_flat}; font-size: 9.5pt; font-weight: 600;"
            )
            self.status_label.setText("等待富邦行情")
            return
        if quote is not None:
            self._last_quote = quote
        effective = quote if quote is not None else (
            self._last_quote if snapshot is not None and snapshot.status != "connected" else None
        )
        if snapshot is None or effective is None:
            self.tag_label.setText("已斷線" if snapshot is not None and snapshot.status != "connected" else "富邦即時")
            self.tag_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.status_warning if snapshot is not None and snapshot.status != 'connected' else MIDNIGHT_ANALYST.accent}; "
                "font-size: 8.5pt; font-weight: 700; border: none;"
            )
            self.price_label.setText("—")
            self.change_label.setText("—")
            self.change_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.market_flat}; font-size: 9.5pt; font-weight: 600;"
            )
            self.status_label.setText(
                snapshot.message if snapshot is not None and snapshot.status != "connected" else "等待富邦行情"
            )
            return
        disconnected = snapshot.status != "connected"
        self.tag_label.setText(
            "已斷線·前次" if disconnected else ("富邦試撮" if effective.is_trial else "富邦即時")
        )
        self.tag_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.status_warning if disconnected else MIDNIGHT_ANALYST.accent}; "
            "font-size: 8.5pt; font-weight: 700; border: none;"
        )
        self.price_label.setText(_number(effective.last_price))
        color = _market_color(effective.change)
        if effective.change is None and effective.change_percent is None:
            self.change_label.setText("—")
        else:
            self.change_label.setText(
                f"{_signed_number(effective.change)} ({_signed_number(effective.change_percent, '%')})"
            )
        self.change_label.setStyleSheet(f"color: {color}; font-size: 9.5pt; font-weight: 600;")
        received = effective.received_at.astimezone(_TAIPEI).strftime("%H:%M:%S")
        market_date = effective.market_date or "—"
        prefix = "快照" if effective.source == "snapshot" else "試撮" if effective.is_trial else "行情"
        if disconnected:
            prefix = "已中斷·最後時刻"
        self.status_label.setText(f"量 {_number(effective.volume)}｜{prefix} {market_date} {received}")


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
        self.collapse_button = QPushButton("展開大盤", self)
        self.collapse_button.clicked.connect(self._toggle_cards)
        header.addWidget(self.collapse_button)
        layout.addLayout(header)

        # 預設單列精簡大盤行情條，把垂直高度優先讓給 K 線主圖與自選清單
        self.compact_strip = QWidget(self)
        self.compact_strip_layout = QHBoxLayout(self.compact_strip)
        self.compact_strip_layout.setContentsMargins(0, 0, 0, 0)
        self.compact_strip_layout.setSpacing(4)
        layout.addWidget(self.compact_strip)
        self._compact_chips: dict[str, tuple[QFrame, QLabel, QLabel]] = {}

        self.cards_host = QWidget(self)
        self.cards_grid = QGridLayout(self.cards_host)
        self.cards_grid.setContentsMargins(0, 0, 0, 0)
        self.cards_grid.setSpacing(6)
        self.cards_host.hide()
        layout.addWidget(self.cards_host)

        self._cards: dict[str, tuple[QFrame, QLabel, QLabel, QLabel]] = {}
        self._order: list[str] = []
        self._columns = 6
        self._manual_cards_visibility: bool | None = None

    def _toggle_cards(self) -> None:
        self._manual_cards_visibility = self.cards_host.isHidden()
        self._set_cards_visible(self._manual_cards_visibility)

    def _set_cards_visible(self, visible: bool) -> None:
        self.cards_host.setVisible(visible)
        self.compact_strip.setVisible(not visible)
        self.collapse_button.setText("收合大盤" if visible else "展開大盤")

    def set_columns(self, columns: int) -> None:
        columns = max(2, min(6, columns))
        if self._manual_cards_visibility is None:
            self._set_cards_visible(False)
        if columns == self._columns:
            return
        self._columns = columns
        self._relayout_cards()

    def _ensure_compact_chip(self, quote: IndexReferenceQuote) -> tuple[QFrame, QLabel, QLabel]:
        existing = self._compact_chips.get(quote.symbol)
        if existing is not None:
            return existing
        chip = QFrame(self.compact_strip)
        chip.setObjectName("marketIndexChip")
        chip.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        accent_border = MIDNIGHT_ANALYST.accent if quote.market == "TW" else MIDNIGHT_ANALYST.border
        chip.setStyleSheet(
            f"QFrame#marketIndexChip {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {accent_border}; border-radius: 5px; }}"
        )
        chip_layout = QHBoxLayout(chip)
        chip_layout.setContentsMargins(6, 3, 6, 3)
        chip_layout.setSpacing(4)
        short_name = (
            quote.name.replace("台股加權", "加權")
            .replace("費城半導體", "費半")
            .replace("道瓊工業", "道瓊")
            .replace("那指期貨", "那指期")
        )
        name_label = QLabel(short_name, chip)
        name_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; border: none;")
        val_label = QLabel("—", chip)
        val_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-family: Consolas; font-size: 9pt; font-weight: 700; border: none;"
        )
        pct_label = QLabel("—", chip)
        pct_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.market_flat}; font-family: Consolas; font-size: 8.5pt; border: none;")
        chip_layout.addWidget(name_label)
        chip_layout.addWidget(val_label)
        chip_layout.addWidget(pct_label)
        self.compact_strip_layout.addWidget(chip, 1)
        entry = (chip, val_label, pct_label)
        self._compact_chips[quote.symbol] = entry
        return entry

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
            f"border: 1px solid {accent_border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 9, 12, 9)
        card_layout.setSpacing(4)
        name_label = QLabel(f"{quote.name} ({quote.symbol})", card)
        name_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; font-weight: 600;")
        value_label = QLabel("—", card)
        value_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-family: Consolas; font-size: 15pt; font-weight: 700;")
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
                pct_text = "—"
            else:
                change_text = f"{_signed_number(quote.change)} ({_signed_number(quote.change_percent, '%')})"
                pct_text = _signed_number(quote.change_percent, "%")
            change_label.setText(change_text)
            change_label.setStyleSheet(f"color: {color}; font-size: 9pt; font-weight: 600;")
            _chip, chip_val, chip_pct = self._ensure_compact_chip(quote)
            chip_val.setText(_number(quote.last_price))
            chip_pct.setText(pct_text)
            chip_pct.setStyleSheet(
                f"color: {color}; font-family: Consolas; font-size: 9pt; font-weight: 700; border: none;"
            )


class RealtimeMarketView(QWidget):
    """單一行情服務可切換自選清單及個股頁的訂閱範圍。"""

    stockResearchRequested = Signal(str)
    brokerResearchRequested = Signal(str)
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
        self.source_readers: dict[str, Callable[[], tuple[list[dict[str, str]], str]]] = {}
        self._source_focus: dict[int, str] = {}
        self._source_scroll: dict[int, int] = {}
        self._source_index = 0
        self._event_day = ""
        self._event_baseline: dict[str, Decimal] = {}
        self._events: deque[tuple[str, str]] = deque(maxlen=5)
        self._shown_events: tuple[tuple[str, str], ...] | None = None
        self._research_data: Any = None
        self._manual_source_ids: dict[str, str] = {}
        self._worker: TaskWorker | None = None
        self._worker_reload_requested = False
        self._group_worker: TaskWorker | None = None
        self._group_reload_requested = False
        self._group_read_failed = False
        self._shutting_down = False
        self._stock_panel: RealtimeQuotePanel | None = None
        self._chart: Any = None
        self._chart_revision = -1
        self._chart_focus = ""
        self._chart_message = ""
        self._chart_dirty = False
        self._last_table_update = 0.0
        self._last_index_update = 0.0
        self._cached_quotes: dict[str, LiveQuote] = {}
        self._panel_key: tuple[Any, ...] = ()
        self._row_keys: dict[int, tuple[Any, ...]] = {}
        self._breadth_key: tuple[Any, ...] = ()
        self._connection_state = ""
        self._index_snapshot: IndexReferenceSnapshot | None = None
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(6)
        self._header_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._header_layout.setContentsMargins(0, 0, 0, 0)
        self._header_layout.setSpacing(8)
        self._page_header = PageHeader(
            "即時看盤", "富邦行情｜整股｜支援 5 組自選（每組最多 50 檔）與台美大盤對比", parent=self
        )
        self._header_layout.addWidget(self._page_header, 1)
        controls_outer = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        controls_outer.setContentsMargins(0, 0, 0, 0)
        controls_outer.setSpacing(6)
        self._controls_outer_layout = controls_outer
        controls_left = QHBoxLayout()
        controls_left.setContentsMargins(0, 0, 0, 0)
        controls_left.setSpacing(6)
        self.symbol_edit = QLineEdit(self)
        self.symbol_edit.setPlaceholderText("輸入股票代號")
        self.symbol_edit.setAccessibleName("即時看盤股票代號")
        self.symbol_edit.setMaximumWidth(180)
        self.symbol_edit.returnPressed.connect(self._select_entered)
        controls_left.addWidget(self.symbol_edit)
        self.select_button = QPushButton("查看", self)
        self.select_button.clicked.connect(self._select_entered)
        controls_left.addWidget(self.select_button)
        self.add_watch_button = QPushButton("+ 加入自選", self)
        self.add_watch_button.clicked.connect(self._add_to_watchlist)
        controls_left.addWidget(self.add_watch_button)
        self.remove_watch_button = QPushButton("移除選中", self)
        self.remove_watch_button.clicked.connect(self._remove_selected_from_watchlist)
        controls_left.addWidget(self.remove_watch_button)
        self.refresh_button = QPushButton("重新讀取自選", self)
        self.refresh_button.clicked.connect(self._refresh_groups_and_watchlist)
        controls_left.addWidget(self.refresh_button)
        controls_left.addStretch(1)
        controls_outer.addLayout(controls_left, 1)

        controls_right = QHBoxLayout()
        controls_right.setContentsMargins(0, 0, 0, 0)
        controls_right.setSpacing(6)
        self.open_button = QPushButton("開啟個股研究", self)
        self.open_button.setProperty("variant", "primary")
        self.open_button.clicked.connect(self._open_research)
        controls_right.addWidget(self.open_button)
        self.broker_button = QPushButton("查看分點", self)
        self.broker_button.setToolTip("依目前股票開啟券商分點研究；分點資料日期另行標示。")
        self.broker_button.clicked.connect(self._open_broker_research)
        controls_right.addWidget(self.broker_button)
        controls_right.addStretch(0)
        controls_outer.addLayout(controls_right, 0)
        self._header_layout.addLayout(controls_outer, 0)
        root.addLayout(self._header_layout)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(8)
        self.connection_badge = StatusBadge("待連線", tone="neutral", parent=self)
        self.connection_badge.setObjectName("realtimeConnectionBadge")
        self.status = QLabel("選擇股票後載入行情。", self)
        self.status.setWordWrap(True)
        self.status.setAccessibleName("即時看盤狀態")
        self.status.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        status_row.addWidget(self.connection_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        status_row.addWidget(self.status, 1, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(status_row)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setWidgetResizable(True)
        scroll_content = QWidget(self.scroll_area)
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 0, 0)
        scroll_layout.setSpacing(5)
        self.scroll_area.setWidget(scroll_content)

        self.index_panel = MarketIndexComparisonPanel(scroll_content)
        self.index_panel.refreshRequested.connect(self._refresh_index_reference)
        scroll_layout.addWidget(self.index_panel)
        sources = QHBoxLayout()
        self.source_combo = QComboBox(scroll_content)
        self.source_combo.setAccessibleName("行情清單來源")
        self.source_combo.addItems(["自選清單", "我的持倉", "每日推薦"])
        self.source_combo.currentIndexChanged.connect(self._change_source)
        self.source_combo.hide()
        self.source_buttons = QButtonGroup(self)
        for index in range(self.source_combo.count()):
            source_button = QPushButton(self.source_combo.itemText(index), scroll_content)
            source_button.setCheckable(True)
            source_button.setStyleSheet(
                f"QPushButton:checked {{ background: {MIDNIGHT_ANALYST.table_selected}; "
                f"color: {MIDNIGHT_ANALYST.accent_hover}; border-color: {MIDNIGHT_ANALYST.accent}; }}"
            )
            self.source_buttons.addButton(source_button, index)
            sources.addWidget(source_button)
        first_source = self.source_buttons.button(0)
        if first_source is not None:
            first_source.setChecked(True)
        self.source_buttons.idClicked.connect(self.source_combo.setCurrentIndex)
        self.source_note = QLabel("自選組別與即時行情", scroll_content)
        self.source_note.setWordWrap(True)
        sources.addWidget(self.source_note, 1)
        scroll_layout.addLayout(sources)

        self.watch_summary = QLabel("自選行情尚未取得。", scroll_content)
        self.watch_summary.setObjectName("realtimeWatchSummary")
        self.watch_summary.setWordWrap(True)
        self.watch_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.watch_summary.setAccessibleName("目前自選行情統計")
        self.watch_summary.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; padding: 5px 8px;"
        )
        breadth = QHBoxLayout()
        breadth.addWidget(self.watch_summary, 1)
        self.leaders = (QPushButton(scroll_content), QPushButton(scroll_content))
        for button, color in zip(self.leaders, (MIDNIGHT_ANALYST.market_up, MIDNIGHT_ANALYST.market_down)):
            button.hide()
            button.setStyleSheet(f"color: {color}; font-weight: 600;")
            button.clicked.connect(lambda checked=False, b=button: self._focus_leader(b))
            breadth.addWidget(button)
        scroll_layout.addLayout(breadth)
        self.distribution = QHBoxLayout()
        self.distribution.setSpacing(2)
        self.segments = []
        for color in (MIDNIGHT_ANALYST.market_up, MIDNIGHT_ANALYST.market_flat,
                      MIDNIGHT_ANALYST.market_down, MIDNIGHT_ANALYST.surface_3):
            segment = QFrame(scroll_content)
            segment.setFixedHeight(5)
            segment.setStyleSheet(f"background:{color};border-radius:2px;")
            segment.hide()
            self.distribution.addWidget(segment)
            self.segments.append(segment)
        scroll_layout.addLayout(self.distribution)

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
        tools = QHBoxLayout()
        self.row_filter = QComboBox(left_pane)
        self.row_filter.setAccessibleName("篩選自選行情，不改變訂閱")
        self.row_filter.addItems(["全部", "上漲", "下跌", "平盤", "待確認"])
        self.row_filter.setToolTip("待確認包含試撮、非當日、缺值及未連線報價。統計仍涵蓋整組。")
        self.row_filter.currentIndexChanged.connect(self._filter_changed)
        tools.addWidget(self.row_filter)
        self.row_hint = QLabel("單擊看走勢 · 雙擊開啟研究", left_pane)
        self.row_hint.setWordWrap(True)
        self.row_hint.setStyleSheet(f"color:{MIDNIGHT_ANALYST.text_secondary};")
        tools.addWidget(self.row_hint, 1)
        left_layout.addLayout(tools)
        self.filter_scope_label = QLabel("", left_pane)
        self.filter_scope_label.setObjectName("realtimeFilterScopeLabel")
        self.filter_scope_label.setTextFormat(Qt.TextFormat.PlainText)
        self.filter_scope_label.setWordWrap(True)
        self.filter_scope_label.setStyleSheet(f"color:{MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;")
        self.filter_scope_label.hide()
        left_layout.addWidget(self.filter_scope_label)

        self.detail_buttons = []
        self.table = QTableWidget(0, 7, left_pane)
        self.table.setMinimumHeight(240)
        self.table.setObjectName("realtimeWatchlist")
        self.table.setAccessibleName("自選股票即時行情")
        self.table.setHorizontalHeaderLabels(["代號", "名稱", "現價", "漲跌（元）", "漲跌幅", "成交量(張)", "階段／時刻"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setMouseTracking(True)
        apply_financial_table_style(self.table, minimum_visible_rows=None, compact=True)
        self._max_visible_volume = 1
        self._watchlist_delegate = _WatchlistRowDelegate(lambda: self._max_visible_volume, self.table)
        self.table.setItemDelegate(self._watchlist_delegate)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.horizontalHeader().setMinimumSectionSize(44)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 52)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(2, 74)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(3, 86)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(4, 76)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(5, 78)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnHidden(6, True)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.cellDoubleClicked.connect(lambda _row, _column: self._open_research())
        left_pane.setMinimumWidth(434)
        left_layout.addWidget(self.table, 1)
        self._left_pane = left_pane
        self.body.addWidget(left_pane, 30)
        side = QWidget(body_widget)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.setSpacing(8)
        self.book = RealtimeQuotePanel(side, collapsed_by_default=False)
        # 看盤頁上方已有同一份來源與接收時間，保留圖表高度。
        self.book.status_label.hide()
        self.book.reconnectRequested.connect(self.market_service.retry)
        details = QTabWidget(side)
        details.addTab(self.book, "五檔")
        snapshot_page = QWidget(details)
        snapshot_layout = QVBoxLayout(snapshot_page)
        self.quote_summary = QLabel("等待行情", snapshot_page)
        self.quote_summary.setWordWrap(True)
        snapshot_layout.addWidget(self.quote_summary)
        snapshot_layout.addStretch(1)
        details.addTab(snapshot_page, "快照")
        research_page = QWidget(details)
        research_layout = QVBoxLayout(research_page)
        self.detail_research_button = QPushButton("開啟個股研究", research_page)
        self.detail_research_button.clicked.connect(self._open_research)
        research_layout.addWidget(self.detail_research_button)
        self.detail_broker_button = QPushButton("查看分點研究", research_page)
        self.detail_broker_button.clicked.connect(self._open_broker_research)
        research_layout.addWidget(self.detail_broker_button)
        self.research_summary = QLabel("選擇股票查看盤後資料", research_page)
        self.research_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.research_summary.setWordWrap(True)
        self.research_summary.setMinimumWidth(0)
        research_layout.addWidget(self.research_summary)
        research_layout.addStretch(1)
        details.addTab(research_page, "研究")
        details.currentChanged.connect(self._sync_research_summary)
        details.tabBar().hide()
        self.quote_details = details
        side_layout.addWidget(details)
        self.chart_host = QWidget(body_widget)
        self.chart_host.setMinimumHeight(360)
        self.chart_layout = QVBoxLayout(self.chart_host)
        self.chart_layout.setContentsMargins(0, 0, 0, 0)
        self.chart_layout.setSpacing(4)
        # 焦點個股即時摘要列＋右側抽屜開關，釋放左側清單高度
        self._hero_bar = QFrame(self.chart_host)
        self._hero_bar.setObjectName("realtimeHeroBar")
        self._hero_bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._hero_bar.setStyleSheet(
            f"QFrame#realtimeHeroBar {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        hero_row = QHBoxLayout(self._hero_bar)
        hero_row.setContentsMargins(10, 5, 10, 5)
        hero_row.setSpacing(10)
        self._hero_symbol_label = QLabel("選擇股票", self._hero_bar)
        self._hero_symbol_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.accent_hover}; font-size: 11pt; font-weight: 700; border: none;"
        )
        self._hero_price_label = QLabel("—", self._hero_bar)
        self._hero_price_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-family: Consolas; font-size: 13pt; font-weight: 700; border: none;"
        )
        self._hero_change_label = QLabel("—", self._hero_bar)
        self._hero_change_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.market_flat}; font-family: Consolas; font-size: 10pt; font-weight: 700; border: none;"
        )
        self._hero_meta_label = QLabel("", self._hero_bar)
        self._hero_meta_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; border: none;"
        )
        hero_row.addWidget(self._hero_symbol_label)
        hero_row.addWidget(self._hero_price_label)
        hero_row.addWidget(self._hero_change_label)
        hero_row.addWidget(self._hero_meta_label, 1)
        for index, label in enumerate(("五檔", "快照", "研究")):
            button = QPushButton(label, self._hero_bar)
            button.setCheckable(True)
            button.setProperty("density", "compact")
            button.setAccessibleName(f"展開或收合{label}")
            button.clicked.connect(lambda _checked=False, selected=index: self._toggle_details(selected))
            hero_row.addWidget(button)
            self.detail_buttons.append(button)
        self.chart_layout.addWidget(self._hero_bar, 0)
        side_layout.addStretch(1)
        self.body.addWidget(self.chart_host, 70)
        self.body.addWidget(side, 24)
        self.detail_side = side
        self.detail_side.hide()
        self.events_toggle = QPushButton("盤中異動（0）", scroll_content)
        self.events_toggle.setCheckable(True)
        self.events_toggle.setChecked(False)
        scroll_layout.addWidget(self.events_toggle)
        self.events_panel = QWidget(scroll_content)
        events_layout = QVBoxLayout(self.events_panel)
        events_layout.setContentsMargins(0, 0, 0, 0)
        self.events_status = QLabel("等待同日串流報價 · ±2%、±5% 門檻", self.events_panel)
        self.events_status.setWordWrap(True)
        events_layout.addWidget(self.events_status)
        self.event_buttons = [QPushButton(self.events_panel) for _ in range(5)]
        for button in self.event_buttons:
            button.hide()
            button.clicked.connect(lambda _checked=False, item=button: self._focus_leader(item))
            events_layout.addWidget(button)
        self.events_panel.hide()
        self.events_toggle.toggled.connect(self.events_panel.setVisible)
        scroll_layout.addWidget(self.events_panel)
        root.addWidget(self.scroll_area, 1)
        self.timer = QTimer(self)
        self._active_timer_ms = 125
        self._idle_timer_ms = 1000
        self._paused_by_minimize = False
        self._window_filter_target: QWidget | None = None
        self.timer.setInterval(self._active_timer_ms)
        self.timer.timeout.connect(self._update)
        self._sync_open_button()

    def _toggle_details(self, index: int) -> None:
        visible = self.detail_side.isHidden() or self.quote_details.currentIndex() != index
        self.quote_details.setCurrentIndex(index)
        self.detail_side.setVisible(visible)
        for button_index, button in enumerate(self.detail_buttons):
            button.setChecked(visible and button_index == index)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        width = event.size().width()
        self._header_layout.setDirection(
            QBoxLayout.Direction.LeftToRight if width >= 1150
            else QBoxLayout.Direction.TopToBottom
        )
        self.table.setColumnWidth(6, 112 if width < 1150 else 96 if width < 1540 else 108)
        self.body.setDirection(QBoxLayout.Direction.TopToBottom if width < 1150
                               else QBoxLayout.Direction.LeftToRight)
        if hasattr(self, "_left_pane"):
            self._left_pane.setMinimumWidth(0 if width < 1150 else 434)
            self._left_pane.setMaximumWidth(16777215 if width < 1150 else 490)
        if hasattr(self, "_controls_outer_layout"):
            self._controls_outer_layout.setDirection(
                QBoxLayout.Direction.TopToBottom if width < 1020
                else QBoxLayout.Direction.LeftToRight
            )
        self.index_panel.set_columns(6 if width >= 1050 else 3 if width >= 620 else 2)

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
        self._event_baseline.clear()
        self._mode = "watchlist"
        self._panel_key = ()
        self.book.update_quote(None, None)
        self._focus = self._watch_focus
        if self._stock_panel is not None:
            self._stock_panel.hide()
        if self._chart is None:
            from ui_qt.widgets.realtime_minute_chart import RealtimeMinuteChart
            self._chart = RealtimeMinuteChart(self.chart_host)
            use_native = getattr(self._chart, "use_native_plot", None)
            if callable(use_native):
                use_native()
            self.chart_layout.addWidget(self._chart, 1)
        self.index_service.start()
        self._index_snapshot = self.index_service.snapshot()
        self.index_panel.update_snapshot(self._index_snapshot)
        self._paused_by_minimize = False
        self.timer.setInterval(self._active_timer_ms)
        self.timer.start()
        self._reload_groups()
        self._refresh_watchlist()
        self._apply_symbols()

    def refresh_from_external(self, group_id: str | None = None) -> None:
        """從自選與名單同步組別與清單。"""
        if self._source_index != 0:
            return
        if group_id and group_id != self._group_id:
            self._set_group(group_id)
        self._reload_groups()
        if self._mode == "watchlist":
            self._refresh_watchlist()

    def _set_group(self, group_id: str) -> None:
        """立即清除舊組呈現與訂閱，等待新組讀回。"""
        self._group_id = group_id
        self._watch_focus = ""
        self.watch_summary.setText("正在讀取自選組別…")
        for button in self.leaders:
            button.hide()
        self._entries = []
        self._breadth_key = ()
        for segment in self.segments:
            segment.hide()
        with QSignalBlocker(self.row_filter):
            self.row_filter.setCurrentIndex(0)
        self._row_keys.clear()
        self._manual_source_ids = {}
        with QSignalBlocker(self.table):
            self.table.clearSelection()
            self.table.setRowCount(0)
        if self._mode == "watchlist":
            self._focus = ""
            self._apply_symbols()
        self._sync_open_button()

    def _reload_groups(self) -> None:
        if self._shutting_down:
            return
        lister = getattr(self.watchlist_service, "list_watchlists", None)
        if not callable(lister):
            self._apply_groups([])
            return
        self._group_read_failed = False
        self._groups_readable = False
        self._sync_group_buttons()
        self._sync_open_button()
        if self._source_index == 0:
            self.source_note.setText("正在讀取自選組別…")
        if self._group_worker is not None:
            self._group_reload_requested = True
            return

        def load_groups() -> list[tuple[str, str, int]]:
            groups: list[tuple[str, str, int]] = []
            for row in lister() or ():
                if not isinstance(row, dict):
                    continue
                gid = str(row.get("watchlist_id") or "").strip()
                name = str(row.get("name") or gid).strip()
                count = int(row.get("item_count") or 0)
                if gid:
                    groups.append((gid, name, count))
            return groups

        worker = TaskWorker(load_groups)
        self._group_worker = worker
        self._group_reload_requested = False

        def apply_groups(groups: object) -> None:
            if not self._shutting_down and not self._group_reload_requested:
                self._apply_groups(groups if isinstance(groups, list) else [])

        def report_error(_message: str) -> None:
            if self._shutting_down or self._group_reload_requested:
                return
            self._group_read_failed = True
            self._groups_readable = False
            self._sync_group_buttons()
            self._sync_open_button()
            self.status.setText("無法讀取自選組別；保留目前選擇，請重新讀取。")
            if self._source_index == 0:
                self.source_note.setText("無法讀取自選組別；請按重新讀取自選。")

        def cleanup() -> None:
            if self._group_worker is worker:
                self._group_worker = None
                reload_requested = self._group_reload_requested
                self._group_reload_requested = False
                if reload_requested and not self._shutting_down:
                    self._reload_groups()
            worker.deleteLater()

        worker.finished.connect(apply_groups)
        worker.error.connect(report_error)
        worker.native_thread_finished.connect(cleanup)
        worker.start()

    def _apply_groups(self, groups: list[tuple[str, str, int]]) -> None:
        self._group_read_failed = False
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
        self._sync_open_button()
        if self._source_index == 0:
            self.source_note.setText("自選組別與即時行情")
        if self.status.text() == "無法讀取自選組別；保留目前選擇，請重新讀取。":
            self.status.setText("自選組別已更新。")

    def _sync_group_buttons(self) -> None:
        self.group_combo.setEnabled(self._source_index == 0 and self._groups_readable)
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
        if self._source_index != 0:
            return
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
        self._panel_key = ()
        self.index_service.pause()
        if self._stock_panel is not None:
            self._stock_panel.show()
            self._stock_panel.update_quote(None, None)
        self.market_service.set_symbols([symbol], symbol)
        self._paused_by_minimize = False
        self.timer.setInterval(self._active_timer_ms)
        self.timer.start()

    def pause(self) -> None:
        if self._mode == "idle":
            return
        self._mode = "idle"
        self._paused_by_minimize = False
        self.timer.stop()
        self.market_service.set_symbols([])
        self.index_service.pause()
        if self._stock_panel is not None:
            self._stock_panel.hide()

    def _sync_window_minimize_filter(self) -> None:
        top = self.window()
        if top is None or top is self._window_filter_target:
            return
        if self._window_filter_target is not None:
            try:
                self._window_filter_target.removeEventFilter(self)
            except RuntimeError:
                pass
        self._window_filter_target = top
        top.installEventFilter(self)

    def _handle_minimize_state(self, minimized: bool) -> None:
        if minimized:
            if self._mode in {"watchlist", "stock"} and self.timer.isActive():
                self._paused_by_minimize = True
                self.timer.stop()
        elif self._paused_by_minimize:
            self._paused_by_minimize = False
            if self._mode in {"watchlist", "stock"}:
                self.timer.setInterval(self._active_timer_ms)
                self._update()
                self.timer.start()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self._window_filter_target and event.type() == QEvent.Type.WindowStateChange:
            minimized = bool(watched.windowState() & Qt.WindowState.WindowMinimized)
            self._handle_minimize_state(minimized)
        return super().eventFilter(watched, event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._sync_window_minimize_filter()
        if self._chart_dirty and self._chart is not None and self._mode == "watchlist":
            self._chart_dirty = False
            snapshot = self.market_service.snapshot()
            self._chart_focus = self._focus
            self._chart_revision = snapshot.candle_revision
            self._chart_message = snapshot.bootstrap_message
            self._chart.set_candles(self._focus, snapshot.candles, snapshot.bootstrap_message)

    def begin_shutdown(self) -> None:
        self.shutdown()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.begin_shutdown()
        super().closeEvent(event)

    def shutdown(self) -> None:
        self._shutting_down = True
        self.pause()
        if self._group_worker is not None and self._group_worker.isRunning():
            self._group_worker.cancel(cooperative=True, wait=False)
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel(cooperative=True, wait=False)
        if self._chart is not None and hasattr(self._chart, "begin_shutdown"):
            self._chart.begin_shutdown()
        self.market_service.close()
        self.index_service.close()

    def _refresh_groups_and_watchlist(self) -> None:
        self._reload_groups()
        self._refresh_watchlist()

    def _refresh_watchlist(self) -> None:
        if self._worker is not None:
            self._worker_reload_requested = True
            return
        getter = getattr(self.watchlist_service, "get_stocks", None)
        source = self._source_index
        reader = self.source_readers.get(self.source_combo.currentText())
        if source == 0 and not callable(getter):
            self._receive_watchlist([])
            return
        self.status.setText("正在讀取純自選…")
        group_id = self._group_id
        name_query = getattr(self.watchlist_service, "query_stock_names", None)

        def load_rows() -> object:
            if source != 0:
                return reader() if reader is not None else ([], "此資料來源尚未配置。")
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
        def apply_rows(value: object) -> None:
            if source != self._source_index or group_id != self._group_id or self._worker_reload_requested:
                return
            scroll = self.table.verticalScrollBar().value()
            if source and isinstance(value, tuple):
                rows, note = value
                self.source_note.setText(str(note))
                self._receive_watchlist(rows)
            else:
                self._receive_watchlist(value)
            self.table.verticalScrollBar().setValue(max(scroll, self._source_scroll.pop(source, 0)))

        worker.finished.connect(apply_rows)
        worker.error.connect(
            lambda _message: self.source_note.setText("無法讀取這份清單，可輸入代號查看行情。")
            if source == self._source_index and group_id == self._group_id and not self._worker_reload_requested else None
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

    def _change_source(self, index: int) -> None:
        selected_source = self.source_buttons.button(index)
        if selected_source is not None:
            selected_source.setChecked(True)
        self._source_focus[self._source_index] = self._watch_focus
        self._source_scroll[self._source_index] = self.table.verticalScrollBar().value()
        self._source_index = index
        self._entries = []
        self._watch_focus = self._source_focus.get(index, "")
        self._focus = self._watch_focus
        self._row_keys.clear()
        with QSignalBlocker(self.table):
            self.table.setRowCount(0)
        self._sync_group_buttons()
        self._sync_open_button()
        if index:
            self.source_note.setText("讀取清單…")
        elif self._group_read_failed:
            self.source_note.setText("無法讀取自選組別；請按重新讀取自選。")
        elif self._group_worker is not None and not self._groups_readable:
            self.source_note.setText("正在讀取自選組別…")
        else:
            self.source_note.setText("自選組別與即時行情")
        self.watch_summary.setText("正在讀取清單…")
        if self._mode == "watchlist":
            self._apply_symbols()
            self._refresh_watchlist()

    def _receive_watchlist(self, value: object) -> None:
        entries: list[tuple[str, str]] = []
        known_quotes = self.market_service.snapshot().quotes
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
                    live_quote = known_quotes.get(code)
                    if live_quote is not None and live_quote.name:
                        name = live_quote.name
                if code and code not in {entry[0] for entry in entries}:
                    entries.append((code, name))
                    source_ids[code] = str(row.get("source_id") or "").strip()
        self._entries = entries[:self._MAX_GROUP_STOCKS]
        self._row_keys.clear()
        self._last_table_update = 0.0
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

    def _focus_leader(self, button: QPushButton) -> None:
        code = button.property("stockCode")
        for row, (symbol, _) in enumerate(self._entries):
            if symbol == code and not button.isHidden():
                if self.table.isRowHidden(row):
                    self.row_filter.setCurrentIndex(0)
                self.table.setCurrentCell(row, 0)
                self.table.scrollToItem(self.table.item(row, 0))
                return

    def _update_events(self, snapshot: MarketSnapshot, day: str) -> None:
        if day != self._event_day:
            self._event_day = day
            self._events.clear()
            self._event_baseline.clear()
        symbols = {code for code, _ in self._entries}
        prior = self._event_baseline
        self._event_baseline = {}
        if snapshot.status == "connected":
            for code in symbols:
                quote = snapshot.quotes.get(code)
                if (quote is None or quote.market_date != day or quote.is_trial or quote.is_close
                        or quote.source == "snapshot" or quote.change_percent is None):
                    continue
                change = quote.change_percent
                previous = prior.get(code)
                self._event_baseline[code] = change
                if previous is None:
                    continue
                crossed = [x for x in (5, 2, -5, -2) if
                           (x > 0 and previous < x <= change) or (x < 0 and previous > x >= change)]
                if crossed:
                    timestamp = quote.received_at.astimezone(_TAIPEI).strftime("%H:%M:%S")
                    self._events.appendleft((code, f"{timestamp}  {code} {quote.name}  觸及 {crossed[0]:+d}% · {change:+.2f}%"))
        visible = tuple((code, label) for code, label in self._events if code in symbols)
        if visible == self._shown_events:
            return
        self._shown_events = visible
        self.events_toggle.setText(f"盤中異動（{len(visible)}）")
        self.events_status.setVisible(not visible)
        for i, button in enumerate(self.event_buttons):
            if i < len(visible):
                code, label = visible[i]
                if button.text() != label:
                    button.setText(label)
                    button.setProperty("stockCode", code)
                button.show()
            else:
                button.hide()

    @Slot()
    def _sync_research_summary(self) -> None:
        if self.quote_details.currentIndex() != 2 or self._mode != "watchlist":
            return
        code = self._focus
        if not code:
            self.research_summary.setText("選擇股票查看盤後資料")
            return
        data = getattr(self.window(), "research_data", None)
        if data is None:
            self.research_summary.setText(f"{code} · 盤後資料來源尚未就緒")
            return
        if self._research_data is None:
            self._research_data = data
            data.changed.connect(self._on_research_data_changed)
        if code not in data.stocks:
            self.research_summary.setText(f"{code} · 尚無可核對的本機盤後資料")
            return
        from ui_qt.widgets.research_digest import fmt, quality_label

        data.request(code)
        data.branches(code)
        flows = data.cache.get(code)
        branch = data.cache.get("branch:" + code)
        lines = [f"{code} · 本機盤後資料"]
        if flows and flows.get("flowDay"):
            lines.extend([
                f"法人資料日 {flows['flowDay']} · {quality_label(flows.get('quality'))}",
                "外資 " + fmt(flows.get("flow"), 1, True, " 張"),
                "投信 " + fmt(flows.get("trust"), 1, True, " 張"),
                "自營商 " + fmt(flows.get("dealer"), 1, True, " 張"),
                f"公布日 {flows['flowAvailableDate']}" if flows.get("flowAvailableDate") else "公布日未提供",
            ])
        else:
            lines.append("法人資料讀取中…" if flows is None else "法人資料目前不可用")
        if branch and branch.get("rows"):
            lines.append(f"分點截至 {branch['day']} · 近一週淨額 · {quality_label(branch.get('quality'))}")
            lines.extend(f"{name} {fmt(amount, 0, True, ' 張')}" for name, amount in branch["rows"][:2])
        else:
            lines.append("分點資料讀取中…" if branch is None else "分點資料目前不可用")
        self.research_summary.setText("\n".join(lines))
        self.research_summary.setToolTip("\n".join(branch.get("warnings", [])) if branch else "")

    @Slot(str)
    def _on_research_data_changed(self, key: str) -> None:
        if key in ("", self._focus, "branch:" + self._focus):
            self._sync_research_summary()

    def _update_leaders(self, snapshot: MarketSnapshot, day: str) -> None:
        moves: list[tuple[Decimal, str, str]] = []
        if snapshot.status == "connected":
            for code, name in self._entries:
                quote = snapshot.quotes.get(code)
                if quote and quote.market_date == day and not quote.is_trial and quote.change_percent is not None:
                    moves.append((quote.change_percent, code, quote.name or name))
        for button, title, sign in zip(self.leaders, ("漲最多", "跌最多"), (1, -1)):
            leader = max(moves, key=lambda entry: sign * entry[0], default=None)
            if leader is None or sign * leader[0] <= 0:
                button.hide()
                continue
            change, code, name = leader
            button.setProperty("stockCode", code)
            button.setText(f"{title}  {code}  {change:+.2f}%")
            button.setToolTip(f"定位 {code} {name}，同步查看五檔及走勢")
            button.show()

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
        self.row_filter.setCurrentIndex(0)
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
        self.broker_button.setEnabled(bool(self._focus))
        self.detail_research_button.setEnabled(bool(self._focus))
        self.detail_broker_button.setEnabled(bool(self._focus))
        selected = self.table.selectionModel().selectedRows()
        self.remove_watch_button.setEnabled(bool(
            self._source_index == 0 and self._groups_readable and self._group_id in self._known_group_ids
            and selected and 0 <= selected[0].row() < len(self._entries)
            and not self.table.isRowHidden(selected[0].row())
        ))

    def _open_research(self) -> None:
        if self._focus:
            self.stockResearchRequested.emit(self._focus)

    def _open_broker_research(self) -> None:
        if self._focus:
            self.brokerResearchRequested.emit(self._focus)

    def _apply_symbols(self) -> None:
        symbols = [entry[0] for entry in self._entries]
        if self._focus and self._focus not in symbols:
            symbols.append(self._focus)
        self.market_service.set_symbols(symbols, self._focus)
        self._chart_revision = -1
        self._update()
        self._sync_research_summary()

    def _filter_changed(self, _index: int) -> None:
        self._last_table_update = 0.0
        self._row_keys.clear()
        if self._mode == "watchlist":
            self._update()

    @staticmethod
    def _bucket(quote: LiveQuote | None, day: str, connected: bool) -> int:
        if not connected or not quote or quote.is_trial or quote.market_date != day or quote.change_percent is None:
            return 4
        return 1 if quote.change_percent > 0 else 2 if quote.change_percent < 0 else 3

    def _update(self) -> None:
        if self._mode in {"idle", "pending_stock"}:
            return
        snapshot = self.market_service.snapshot()
        for sym, q in snapshot.quotes.items():
            if q is not None:
                self._cached_quotes[sym] = q
        quote = snapshot.quotes.get(self._focus)
        if quote is None and snapshot.status != "connected":
            quote = self._cached_quotes.get(self._focus)
        now = time.monotonic()
        day = datetime.now(_TAIPEI).date().isoformat()
        # 盤中即時串流維持 125ms；離線／斷線／盤後已收盤自動降頻至 1000ms，節省閒置 CPU
        has_live_intraday = (
            snapshot.status == "connected"
            and any(
                q is not None
                and q.market_date == day
                and not q.is_close
                and q.source == "stream"
                for q in snapshot.quotes.values()
            )
        )
        desired_interval = self._active_timer_ms if has_live_intraday else self._idle_timer_ms
        if self.timer.interval() != desired_interval:
            self.timer.setInterval(desired_interval)
        age = int(now - quote.received_monotonic) if quote else 0
        panel_key = (self._mode, self._focus, snapshot.status, snapshot.message,
                     snapshot.bootstrap_message, day, quote, age if age >= 10 else 0)
        if panel_key != self._panel_key:
            panel = self._stock_panel if self._mode == "stock" else self.book
            if panel is not None:
                if self._panel_key and self._panel_key[:2] != panel_key[:2]:
                    panel.update_quote(None, None)
                panel.update_quote(snapshot, quote)
            self._panel_key = panel_key
            if self._mode == "watchlist":
                self.status.setText(_status_text(snapshot, quote))
                self.quote_summary.setText(
                    f"{quote.symbol} {quote.name}\n成交 {_number(quote.last_price)}\n"
                    f"漲跌 {_number(quote.change_percent, '%')}\n成交量 {_number(quote.volume)}\n"
                    f"{_status_text(snapshot, quote)}"
                    if quote else _status_text(snapshot, None)
                )
                if quote is not None:
                    hero_color = _market_color(quote.change_percent)
                    self._hero_symbol_label.setText(f"{quote.symbol} {quote.name}".strip())
                    self._hero_price_label.setText(_number(quote.last_price))
                    self._hero_price_label.setStyleSheet(
                        f"color: {hero_color}; font-family: Consolas; font-size: 13pt; font-weight: 700; border: none;"
                    )
                    if quote.change is None and quote.change_percent is None:
                        self._hero_change_label.setText("—")
                    else:
                        self._hero_change_label.setText(
                            f"{_signed_number(quote.change)} ({_signed_number(quote.change_percent, '%')})"
                        )
                    self._hero_change_label.setStyleSheet(
                        f"color: {hero_color}; font-family: Consolas; font-size: 10pt; font-weight: 700; border: none;"
                    )
                    ts = quote.received_at.astimezone(_TAIPEI).strftime("%H:%M:%S")
                    phase = "試撮" if quote.is_trial else "快照" if quote.source == "snapshot" else "行情"
                    self._hero_meta_label.setText(f"量 {_number(quote.volume)} 張｜{phase} {ts}")
                else:
                    self._hero_symbol_label.setText(self._focus or "選擇股票")
                    self._hero_price_label.setText("—")
                    self._hero_price_label.setStyleSheet(
                        f"color: {MIDNIGHT_ANALYST.text_primary}; font-family: Consolas; font-size: 13pt; font-weight: 700; border: none;"
                    )
                    self._hero_change_label.setText("—")
                    self._hero_change_label.setStyleSheet(
                        f"color: {MIDNIGHT_ANALYST.market_flat}; font-family: Consolas; font-size: 10pt; font-weight: 700; border: none;"
                    )
                    self._hero_meta_label.setText("")
        if self._mode == "stock":
            return
        if self._connection_state != snapshot.status:
            self._connection_state = snapshot.status
            if snapshot.status == "connected":
                self.connection_badge.setText("已連線")
                self.connection_badge.set_tone("success")
            elif snapshot.status == "disconnected":
                self.connection_badge.setText("已斷線·保留最後時刻")
                self.connection_badge.set_tone("error")
            else:
                self.connection_badge.setText("連線待命")
                self.connection_badge.set_tone("warning")
        if now - self._last_index_update >= 1.0:
            indices = self.index_service.snapshot()
            if indices != self._index_snapshot:
                self.index_panel.update_snapshot(indices)
                self._index_snapshot = indices
            self._last_index_update = now
        if now - self._last_table_update >= 0.1 or not self._row_keys:
            self._update_events(snapshot, day)
            connected = snapshot.status == "connected"
            mode = self.row_filter.currentIndex()
            wide = self.table.columnWidth(6) >= 108
            groups = []
            max_vol = 1
            for _row_idx, (symbol, _name) in enumerate(self._entries):
                q_item = snapshot.quotes.get(symbol)
                if q_item is None and not connected:
                    q_item = self._cached_quotes.get(symbol)
                if q_item is not None and isinstance(q_item.volume, int) and q_item.volume > max_vol:
                    max_vol = q_item.volume
            self._max_visible_volume = max_vol
            for row, (symbol, name) in enumerate(self._entries):
                item = snapshot.quotes.get(symbol)
                if item is None and not connected:
                    item = self._cached_quotes.get(symbol)
                bucket = self._bucket(item, day, connected)
                groups.append((symbol, bucket, item.change_percent if item else None, item.name if item else name))
                row_key = (symbol, name, item, day, snapshot.status, wide, mode)
                if self._row_keys.get(row) == row_key:
                    continue
                self._row_keys[row] = row_key
                hidden = bool(mode and mode != bucket)
                if self.table.isRowHidden(row) != hidden:
                    self.table.setRowHidden(row, hidden)
                if item is not None and item.name and (not name or name == symbol):
                    _put(self.table, row, 1, item.name)
                amount = item.change if item else None
                percent = item.change_percent if item else None
                movement = amount if amount is not None else percent
                _put(self.table, row, 2, _number(item.last_price if item else None), _market_color(movement))
                _put(self.table, row, 3, _signed_number(amount), _market_color(amount))
                _put(self.table, row, 4, _signed_number(percent, "%"), _market_color(percent))
                _put(self.table, row, 5, _number(item.volume if item else None))
                for col_idx, value in ((2, movement), (3, amount), (4, percent), (5, movement)):
                    direction = 0 if value is None else (value > 0) - (value < 0)
                    cell_item = self.table.item(row, col_idx)
                    if cell_item is not None and cell_item.data(_ROLE_DIRECTION) != direction:
                        cell_item.setData(_ROLE_DIRECTION, direction)
                vol_item = self.table.item(row, 5)
                raw_vol = int(item.volume) if (item is not None and isinstance(item.volume, int)) else 0
                if vol_item is not None and vol_item.data(_ROLE_RAW_VOLUME) != raw_vol:
                    vol_item.setData(_ROLE_RAW_VOLUME, raw_vol)
                if item is None:
                    state = "已斷線" if snapshot.status != "connected" else "—"
                else:
                    marker = "試撮" if item.is_trial else "快照" if item.source == "snapshot" else "行情"
                    if snapshot.status != "connected":
                        marker = "斷線" if snapshot.status == "disconnected" else "暫停"
                    elif not item.market_date:
                        marker = "日期未知"
                    elif item.market_date != day:
                        marker = "前次"
                    state = f"{marker} {item.received_at.astimezone(_TAIPEI):%H:%M:%S}"
                _put(self.table, row, 6, state if wide else state.split()[0])
                self.table.item(row, 6).setToolTip(state)
                for column in (1, 2, 3, 4, 5):
                    cell = self.table.item(row, column)
                    if cell.toolTip() != cell.text():
                        cell.setToolTip(cell.text())
            breadth_key = (tuple(groups), day, snapshot.status, snapshot.message, mode, self._focus)
            if self._breadth_key != breadth_key:
                self._breadth_key = breadth_key
                self.watch_summary.setText(_watch_quote_summary(snapshot, self._entries, day))
                self._update_leaders(snapshot, day)
                buckets = [entry[1] for entry in groups]
                for i, (kind, title) in enumerate(((1, "上漲"), (3, "平盤"), (2, "下跌"), (4, "待確認"))):
                    count = buckets.count(kind)
                    self.distribution.setStretch(i, count)
                    self.segments[i].setVisible(count > 0)
                    self.segments[i].setToolTip(f"{title} {count} 檔")
                shown = buckets.count(mode) if mode else len(groups)
                if mode:
                    self.row_hint.setText(
                        f"顯示 {shown}／{len(groups)} 檔；統計為整組 · 焦點 {self._focus or '—'}"
                    )
                    if mode == 4:
                        self.filter_scope_label.setText(
                            "待確認包含試撮、非當日、缺值及未連線報價；上方統計仍涵蓋整組。"
                        )
                        self.filter_scope_label.show()
                    else:
                        self.filter_scope_label.hide()
                elif groups:
                    self.row_hint.setText(f"顯示 {len(groups)}／{len(groups)} 檔 · 單擊看走勢 · 雙擊開啟研究")
                    self.filter_scope_label.hide()
                else:
                    self.row_hint.setText("輸入代號查看行情，或切換自選組別")
                    self.filter_scope_label.hide()
                self._sync_open_button()
            self._last_table_update = now
        if self._chart is not None and (self._chart_revision != snapshot.candle_revision
                                       or self._chart_focus != self._focus
                                       or self._chart_message != snapshot.bootstrap_message):
            if not self.isVisible():
                self._chart_dirty = True
                return
            self._chart_dirty = False
            self._chart_focus = self._focus
            self._chart_revision = snapshot.candle_revision
            self._chart_message = snapshot.bootstrap_message
            self._chart.set_candles(self._focus, snapshot.candles, snapshot.bootstrap_message)
