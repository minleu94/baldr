"""綜合選股的每日排程名單。"""

from __future__ import annotations

from pathlib import Path
import os
import re
from typing import Callable

import pandas as pd
from PySide6.QtCore import QModelIndex, QRect, QSortFilterProxyModel, Qt, Signal, Slot
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyleOptionViewItem,
    QStyledItemDelegate,
    QTableView,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app_module.recommendation.contracts import SnapshotCohortCoverageStatus
from app_module.saved_recommendation_queries import execution_result_config
from app_module.scheduled_recommendation_status import (
    DailyScheduledRecommendation,
    read_daily_scheduled_recommendation,
)
from app_module.screener_strategy_cards import (
    LongHorizonCardsBundle,
    StrategyCardPayload,
    _regime_advice_for_card,
    evaluate_long_horizon_cards,
)
from ui_qt.models.pandas_table_model import PandasTableModel
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.recommendation.presenter import recommendation_item_to_view_row
from ui_qt.widgets.table_style import apply_financial_table_style
from ui_qt.widgets.theme_widgets import EmptyStatePanel, StatusBadge
from ui_qt.workers.task_worker import TaskWorker


_COLUMNS = ("證券代號", "證券名稱", "收盤價", "總分", "推薦理由")
_REASON_SPLIT_RE = re.compile(r"[、,]+")


def _parse_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except ValueError:
        return None


class _CodeCellDelegate(QStyledItemDelegate):
    """以清晰等寬字體與強調色呈現證券代號。"""

    def initStyleOption(self, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        font = QFont(option.font)
        font.setFamily(MIDNIGHT_ANALYST.mono_family.split(",")[0].strip())
        font.setBold(True)
        option.font = font
        if not (option.state & QStyle.StateFlag.State_Selected):
            option.palette.setColor(option.palette.ColorRole.Text, QColor(MIDNIGHT_ANALYST.accent_hover))


class _RightNumericDelegate(QStyledItemDelegate):
    """右對齊等寬數值欄位。"""

    def initStyleOption(self, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        option.displayAlignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        font = QFont(option.font)
        font.setFamily(MIDNIGHT_ANALYST.mono_family.split(",")[0].strip())
        option.font = font


class _ScoreBarDelegate(QStyledItemDelegate):
    """在總分儲存格內繪製橫向強度條與右對齊數值。"""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget is not None else None
        text = opt.text
        opt.text = ""
        if style is not None:
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

        score = _parse_float(text)
        ratio = max(0.0, min(1.0, (score or 0.0) / 100.0))
        if score is not None and score >= 60.0:
            bar_color = QColor(MIDNIGHT_ANALYST.status_success)
        elif score is not None and score >= 50.0:
            bar_color = QColor(MIDNIGHT_ANALYST.accent)
        else:
            bar_color = QColor(MIDNIGHT_ANALYST.text_muted)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = opt.rect.adjusted(10, 8, -10, -8)
        bar_width = max(36, min(68, rect.width() - 52))
        bar_height = 6
        bar_y = rect.center().y() - bar_height // 2
        track_rect = QRect(rect.left(), bar_y, bar_width, bar_height)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(MIDNIGHT_ANALYST.surface_3))
        painter.drawRoundedRect(track_rect, 3, 3)

        if ratio > 0:
            fill_width = max(4, int(round(bar_width * ratio)))
            fill_rect = QRect(rect.left(), bar_y, fill_width, bar_height)
            painter.setBrush(bar_color)
            painter.drawRoundedRect(fill_rect, 3, 3)

        font = QFont(opt.font)
        font.setFamily(MIDNIGHT_ANALYST.mono_family.split(",")[0].strip())
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
        text_rect = QRect(track_rect.right() + 8, opt.rect.top(), opt.rect.right() - track_rect.right() - 18, opt.rect.height())
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, text)
        painter.restore()


class _ReasonPillsDelegate(QStyledItemDelegate):
    """將頓號分隔的推薦理由繪製為語意膠囊標籤。"""

    @staticmethod
    def _pill_colors(token: str) -> tuple[QColor, QColor, QColor]:
        if token.endswith("+"):
            return (
                QColor("#0d2a27"),
                QColor("#1f5c54"),
                QColor(MIDNIGHT_ANALYST.status_success),
            )
        if token.endswith("-"):
            return (
                QColor("#2b141a"),
                QColor("#692a35"),
                QColor(MIDNIGHT_ANALYST.danger),
            )
        return (
            QColor(MIDNIGHT_ANALYST.surface_3),
            QColor(MIDNIGHT_ANALYST.border),
            QColor(MIDNIGHT_ANALYST.text_secondary),
        )

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        raw_text = opt.text.strip()
        opt.text = ""
        style = opt.widget.style() if opt.widget is not None else None
        if style is not None:
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        if not raw_text:
            return

        tokens = [part.strip() for part in _REASON_SPLIT_RE.split(raw_text) if part.strip()]
        if not tokens:
            return

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        font = QFont(opt.font)
        font.setPointSize(max(8, font.pointSize() - 1))
        painter.setFont(font)
        metrics = QFontMetrics(font)

        area = opt.rect.adjusted(8, 7, -8, -7)
        x = area.left()
        pill_height = min(24, area.height())
        y = area.center().y() - pill_height // 2
        gap = 6
        h_pad = 8

        for idx, token in enumerate(tokens):
            remaining = len(tokens) - idx
            text_w = metrics.horizontalAdvance(token)
            pill_w = text_w + h_pad * 2
            reserve_overflow = 36 if remaining > 1 else 0
            if x + pill_w + reserve_overflow > area.right():
                if x == area.left():
                    elided = metrics.elidedText(token, Qt.TextElideMode.ElideRight, max(24, area.width() - h_pad * 2))
                    self._draw_pill(painter, x, y, area.width(), pill_height, elided, *self._pill_colors(token))
                else:
                    overflow_text = f"+{remaining}"
                    ow = metrics.horizontalAdvance(overflow_text) + h_pad * 2
                    if x + ow <= area.right():
                        self._draw_pill(
                            painter, x, y, ow, pill_height, overflow_text,
                            QColor(MIDNIGHT_ANALYST.surface_2),
                            QColor(MIDNIGHT_ANALYST.border),
                            QColor(MIDNIGHT_ANALYST.text_muted),
                        )
                break
            self._draw_pill(painter, x, y, pill_w, pill_height, token, *self._pill_colors(token))
            x += pill_w + gap
        painter.restore()

    @staticmethod
    def _draw_pill(
        painter: QPainter,
        x: int,
        y: int,
        width: int,
        height: int,
        text: str,
        bg: QColor,
        border: QColor,
        fg: QColor,
    ) -> None:
        rect = QRect(x, y, width, height)
        painter.setBrush(bg)
        painter.setPen(QPen(border, 1))
        painter.drawRoundedRect(rect, 5, 5)
        painter.setPen(fg)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)


def _resolve_default_db_path() -> Path:
    explicit = os.environ.get("BALDR_TWSTOCK_DB_PATH", "").strip()
    if explicit:
        return Path(explicit)
    data_root = os.environ.get("DATA_ROOT", "").strip() or r"F:\Min\Python\Project\FA_Data"
    return Path(data_root) / "sqlite" / "twstock.db"


class _StrategyTrackCardButton(QPushButton):
    """單張主力策略圖卡按鈕（精簡單行呈現於首屏，完整 OOF 與盤勢建議於提示與展開詳情顯示）。"""

    def __init__(self, card_id: str, title: str, subtitle: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.card_id = card_id
        self.setObjectName(f"dailyStrategyCard_{card_id}")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(28)
        self._title = title
        self._subtitle = subtitle
        self._meta = ""
        self._refresh_text()

    def set_summary(self, *, subtitle: str | None = None, meta: str) -> None:
        if subtitle is not None:
            self._subtitle = subtitle
        self._meta = meta
        self._refresh_text()

    def _refresh_text(self) -> None:
        short_meta = f" ({self._meta.split('｜')[0]})" if self._meta else ""
        self.setText(f"{self._title}{short_meta}")
        detail = f"{self._title}\n{self._subtitle}" + (f"\n{self._meta}" if self._meta else "")
        self.setToolTip(detail)

    def apply_selected_style(self, selected: bool) -> None:
        self.setChecked(selected)
        border = MIDNIGHT_ANALYST.accent if selected else MIDNIGHT_ANALYST.border
        bg = MIDNIGHT_ANALYST.surface_3 if selected else MIDNIGHT_ANALYST.surface_2
        self.setStyleSheet(
            f"QPushButton {{ padding: 4px 10px; border-radius: 5px; "
            f"background: {bg}; color: {MIDNIGHT_ANALYST.text_primary}; "
            f"border: {'2px' if selected else '1px'} solid {border}; font-size: 9pt; "
            f"font-weight: {'700' if selected else '500'}; }}"
            f"QPushButton:hover {{ border-color: {MIDNIGHT_ANALYST.accent_hover}; }}"
        )


class DailyRecommendationList(QWidget):
    openResultRequested = Signal(str)
    stockResearchRequested = Signal(str)

    def __init__(
        self,
        output_root: str | Path,
        *,
        db_path_resolver: Callable[[], Path] | None = None,
    ) -> None:
        super().__init__()
        self.setObjectName("dailyRecommendationList")
        self._output_root = output_root
        self._db_path_resolver = db_path_resolver or _resolve_default_db_path
        self._worker: TaskWorker | None = None
        self._cards_worker: TaskWorker | None = None
        self._result_id = ""
        self._restore_preview_identity: tuple[str, str] | None = None
        self._proxy_model: QSortFilterProxyModel | None = None
        self._source_notice = ""
        self._active_card_id = "short_daily"
        self._short_rows: list[dict[str, object]] = []
        self._short_empty_title = "目前沒有可顯示的名單"
        self._short_empty_body = "請等待每日排程完成，或點選上方「重新讀取」。"
        self._long_bundle: LongHorizonCardsBundle | None = None
        self._long_cards_by_id: dict[str, StrategyCardPayload] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # 狀態、日期和檔數共用摘要列，原因按需要換行。
        self._status_card = QFrame()
        self._status_card.setObjectName("dailyStatusCard")
        card_layout = QHBoxLayout(self._status_card)
        card_layout.setContentsMargins(8, 4, 8, 4)
        card_layout.setSpacing(8)
        self._status_badge = StatusBadge("讀取中", "info")
        card_layout.addWidget(self._status_badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        self._engine_badge = StatusBadge("純規則引擎", "neutral")
        self._engine_badge.setObjectName("dailyRecommendationEngineBadge")
        self._engine_badge.setToolTip(
            "目前每日推薦完全由規則引擎計算（Rule-Only）；ML Shadow 尚未啟用，不影響正式排序。"
        )
        card_layout.addWidget(self._engine_badge, alignment=Qt.AlignmentFlag.AlignVCenter)

        summary_layout = QVBoxLayout()
        summary_layout.setSpacing(2)
        self.status = QLabel("正在讀取每日排程名單…")
        self.status.setObjectName("dailyRecommendationListStatus")
        self.status.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary};")
        self._status_detail = QLabel()
        self._status_detail.setObjectName("dailyRecommendationListDetail")
        self._status_detail.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        self._status_detail.hide()
        for label in (self.status, self._status_detail):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            summary_layout.addWidget(label)
        card_layout.addLayout(summary_layout, 1)

        self.reload_button = QPushButton("重新讀取")
        self.reload_button.setProperty("variant", "secondary")
        self.reload_button.setStyleSheet("QPushButton { padding: 3px 9px; min-height: 24px; }")
        self.reload_button.setAccessibleName("重新讀取每日推薦排程名單")
        self.reload_button.clicked.connect(self.reload)
        card_layout.addWidget(self.reload_button, alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._status_card)

        # 大盤盤勢與短線／中長線主力策略圖卡精簡單列（維持首屏表格高度 y < 190）
        self.strategy_cards_strip = QFrame(self)
        self.strategy_cards_strip.setObjectName("dailyStrategyCardsStrip")
        self.strategy_cards_strip.setStyleSheet(
            f"QFrame#dailyStrategyCardsStrip {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        strip_layout = QVBoxLayout(self.strategy_cards_strip)
        strip_layout.setContentsMargins(6, 2, 6, 2)
        strip_layout.setSpacing(2)

        cards_row = QHBoxLayout()
        cards_row.setContentsMargins(0, 0, 0, 0)
        cards_row.setSpacing(6)
        self.regime_badge = StatusBadge("盤勢：點中長線載入", "neutral")
        self.regime_badge.setObjectName("dailyMarketRegimeBadge")
        cards_row.addWidget(self.regime_badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        self._card_buttons: dict[str, _StrategyTrackCardButton] = {
            "short_daily": _StrategyTrackCardButton(
                "short_daily",
                "⚡ 短線波段｜每日排程",
                "H10–H20・純規則排程",
                self.strategy_cards_strip,
            ),
            "long_lowvol_def": _StrategyTrackCardButton(
                "long_lowvol_def",
                "🛡️ 中長線防禦｜低波配息",
                "H120–H240・OOF +9.56%~+10.67%（勝率 63%–67%）",
                self.strategy_cards_strip,
            ),
            "long_quality_growth": _StrategyTrackCardButton(
                "long_quality_growth",
                "📈 中長線成長｜基本面成長",
                "H180–H360・OOF +0.60%~+3.58%（高盈虧比）",
                self.strategy_cards_strip,
            ),
        }
        for cid, btn in self._card_buttons.items():
            btn.clicked.connect(lambda _checked=False, card_id=cid: self.select_strategy_card(card_id))
            btn.apply_selected_style(cid == self._active_card_id)
            cards_row.addWidget(btn)
        cards_row.addStretch(1)
        strip_layout.addLayout(cards_row)

        self.regime_guidance_label = QLabel("", self.strategy_cards_strip)
        self.regime_guidance_label.setObjectName("dailyMarketRegimeGuidance")
        self.regime_guidance_label.setWordWrap(True)
        self.regime_guidance_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.regime_guidance_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; border: none; padding: 2px 4px;"
        )
        self.regime_guidance_label.hide()
        strip_layout.addWidget(self.regime_guidance_label)
        layout.addWidget(self.strategy_cards_strip)

        # 工具列：搜尋 + 開啟原推薦
        self._toolbar = QWidget()
        toolbar_layout = QHBoxLayout(self._toolbar)
        toolbar_layout.setContentsMargins(0, 0, 0, 0)
        toolbar_layout.setSpacing(10)
        self._list_title = QLabel("推薦標的清單")
        self._list_title.setProperty("role", "section-title")
        toolbar_layout.addWidget(self._list_title)
        self._filter_input = QLineEdit()
        self._filter_input.setPlaceholderText("篩選代號、名稱或理由…")
        self._filter_input.setClearButtonEnabled(True)
        self._filter_input.setMaximumWidth(280)
        self._filter_input.textChanged.connect(self._apply_filter)
        toolbar_layout.addWidget(self._filter_input)
        toolbar_layout.addStretch(1)
        self.open_result_button = QPushButton("查看原推薦與理由")
        self.open_result_button.setProperty("variant", "primary")
        self.open_result_button.clicked.connect(self._open_result)
        self.open_result_button.hide()
        toolbar_layout.addWidget(self.open_result_button)
        self._toolbar.hide()
        layout.addWidget(self._toolbar)

        # 主表格
        self.table = QTableView()
        self.table.setObjectName("dailyRecommendationListTable")
        self.table.setAccessibleName("每日排程推薦股票")
        # 低視窗讓表格跟著可用高度縮小，捲軸才能到達最後一列。
        apply_financial_table_style(self.table, minimum_visible_rows=1)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setItemDelegateForColumn(0, _CodeCellDelegate(self.table))
        self.table.setItemDelegateForColumn(2, _RightNumericDelegate(self.table))
        self.table.setItemDelegateForColumn(3, _ScoreBarDelegate(self.table))
        self.table.setItemDelegateForColumn(4, _ReasonPillsDelegate(self.table))
        self.table.hide()
        self.table.doubleClicked.connect(self._open_result)
        # 保留原名單與結果入口，同頁預覽目前行情供進一步研究。
        self.result_splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.result_splitter.setObjectName("dailyRecommendationResultSplit")
        self.result_splitter.setChildrenCollapsible(False)
        self.result_splitter.addWidget(self.table)
        from ui_qt.widgets.research_digest import StockPreview

        self.stock_preview = StockPreview(None, self.result_splitter)
        self.stock_preview.setObjectName("dailyRecommendationCurrentPreview")
        self.stock_preview.researchRequested.connect(self.stockResearchRequested.emit)
        self.stock_preview.hide()
        self._preview_code = ""
        self.result_splitter.addWidget(self.stock_preview)
        self.result_splitter.setStretchFactor(0, 3)
        self.result_splitter.setStretchFactor(1, 2)
        self.result_splitter.hide()
        layout.addWidget(self.result_splitter, 1)

        # 空狀態面板
        self._empty_panel = EmptyStatePanel("目前沒有可顯示的名單", "請等待每日排程完成，或點選上方「重新讀取」。")
        self._empty_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        if self._empty_panel.layout() is not None:
            self._empty_panel.layout().setContentsMargins(16, 12, 16, 12)
            self._empty_panel.layout().setSpacing(6)
        self._empty_panel.hide()
        # 有結果時讓清單獨占剩餘高度，只有空狀態才在頂端對齊。
        layout.addWidget(self._empty_panel, 1, Qt.AlignmentFlag.AlignTop)

        self._apply_banner_tone("info")

    def _apply_banner_tone(self, tone: str) -> None:
        styles = {
            "passed": (MIDNIGHT_ANALYST.status_success, "#0d2023"),
            "warning": (MIDNIGHT_ANALYST.status_warning, "#21190f"),
            "error": (MIDNIGHT_ANALYST.danger, "#261217"),
            "info": (MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.surface_2),
        }
        border_color, bg_color = styles.get(tone, styles["info"])
        self._status_card.setStyleSheet(
            f"#dailyStatusCard {{ background: {bg_color}; "
            f"border: 1px solid {border_color}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.reload()

    @Slot()
    def reload(self) -> None:
        if self._worker is None:
            self._restore_preview_identity = (
                (self._result_id, self._preview_code)
                if self._active_card_id == "short_daily" and self._result_id and self._preview_code
                else None
            )
            self._result_id = ""
            self._short_rows = []
            if self._active_card_id == "short_daily":
                self.table.hide()
                self._clear_stock_preview()
                self.result_splitter.hide()
                self._toolbar.hide()
                self._empty_panel.hide()
                self.open_result_button.hide()
            self.reload_button.setEnabled(False)
            self._status_badge.setText("讀取中")
            self._status_badge.set_quality("info")
            self._apply_banner_tone("info")
            self._set_status("正在讀取每日排程名單…")
            worker = TaskWorker(read_daily_scheduled_recommendation, self._output_root)
            self._worker = worker
            worker.finished.connect(self._apply_result)
            worker.error.connect(self._show_error)
            worker.native_thread_finished.connect(self._release_worker)
            worker.start()

        if self._active_card_id != "short_daily":
            self._load_long_cards_async()

    def _load_long_cards_async(self) -> None:
        if self._cards_worker is not None:
            return
        self.regime_badge.setText("盤勢：讀取中")
        self.regime_badge.set_quality("info")
        db_path = self._db_path_resolver()
        c_worker = TaskWorker(evaluate_long_horizon_cards, db_path)
        self._cards_worker = c_worker
        c_worker.finished.connect(self._apply_long_cards)
        c_worker.error.connect(self._show_long_cards_error)
        c_worker.native_thread_finished.connect(self._release_cards_worker)
        c_worker.start()

    @Slot(str)
    def select_strategy_card(self, card_id: str) -> None:
        """切換目前展開的主力策略圖卡（短線排程 vs 中長線防禦／成長研究候選）。"""
        if card_id not in self._card_buttons:
            return
        self._active_card_id = card_id
        for cid, btn in self._card_buttons.items():
            btn.apply_selected_style(cid == card_id)
        if card_id != "short_daily" and self._long_bundle is None:
            self._load_long_cards_async()
        self.regime_guidance_label.setVisible(card_id != "short_daily" and bool(self.regime_guidance_label.text()))
        self._render_active_card_table()

    def _populate_table_rows(self, rows: list[dict[str, object]]) -> None:
        previous = self.table.model()
        frame = pd.DataFrame(rows, columns=list(_COLUMNS))
        source_model = PandasTableModel(frame, parent=self.table, decimal_places_by_column={"收盤價": 2, "總分": 2})
        proxy = QSortFilterProxyModel(self.table)
        proxy.setSourceModel(source_model)
        proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        proxy.setFilterKeyColumn(-1)
        if self._filter_input.text().strip():
            proxy.setFilterFixedString(self._filter_input.text().strip())
        self._proxy_model = proxy
        self.table.setModel(proxy)
        self._clear_stock_preview()
        self.table.selectionModel().currentChanged.connect(self._preview_selection_changed)
        restore = self._restore_preview_identity
        self._restore_preview_identity = None
        if restore is not None and restore[0] == self._result_id:
            for row in range(proxy.rowCount()):
                index = proxy.index(row, 0)
                if str(index.data() or "").strip() == restore[1]:
                    self.table.setCurrentIndex(index)
                    break
        if previous is not None:
            previous.deleteLater()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.resizeSection(0, 96)
        header.resizeSection(1, 118)
        header.resizeSection(2, 98)
        header.resizeSection(3, 148)
        header.setSectionResizeMode(len(_COLUMNS) - 1, QHeaderView.ResizeMode.Stretch)

    def _render_active_card_table(self) -> None:
        if self._active_card_id == "short_daily":
            self._list_title.setText("推薦標的清單")
            self.open_result_button.setVisible(bool(self._result_id))
            if self._short_rows:
                self._toolbar.show()
                self._populate_table_rows(self._short_rows)
                self._empty_panel.hide()
                self.table.show()
                self.result_splitter.show()
            else:
                self._toolbar.setVisible(bool(self._result_id))
                self.table.hide()
                self._clear_stock_preview()
                self.result_splitter.hide()
                self._empty_panel.title_label.setText(self._short_empty_title)
                self._empty_panel.body_label.setText(self._short_empty_body)
                self._empty_panel.show()
            return

        card = self._long_cards_by_id.get(self._active_card_id)
        self.open_result_button.hide()
        if card is None:
            self._list_title.setText("中長線研究候選（讀取中或資料庫未就緒）")
            self._toolbar.show()
            self.table.hide()
            self._clear_stock_preview()
            self.result_splitter.hide()
            self._empty_panel.title_label.setText("尚未取得中長線策略圖卡候選")
            self._empty_panel.body_label.setText("請確認本機行情與基本面資料庫就緒，或稍後按「重新讀取」。")
            self._empty_panel.show()
            return

        note = " · 本機缺殖利率改以波動＋回撤排序" if "dividend_yield_source_sparse_fallback_lowvol_mdd" in card.warnings else ""
        self._list_title.setText(f"{card.title}（{card.badge_text}｜行情日 {card.as_of_date}{note}）")
        self._toolbar.show()
        rows: list[dict[str, object]] = [
            {
                "證券代號": item.stock_code,
                "證券名稱": item.stock_name,
                "收盤價": item.close_price,
                "總分": item.score,
                "推薦理由": item.reasons,
            }
            for item in card.candidates
        ]
        if rows:
            self._populate_table_rows(rows)
            self._empty_panel.hide()
            self.table.show()
            self.result_splitter.show()
        else:
            self.table.hide()
            self._clear_stock_preview()
            self.result_splitter.hide()
            self._empty_panel.title_label.setText("目前沒有符合的中長線候選")
            self._empty_panel.body_label.setText("母體資料不足或條件篩除後為 0 檔，請改用「自訂篩選」調整條件。")
            self._empty_panel.show()

    @Slot(object)
    def _apply_long_cards(self, bundle: LongHorizonCardsBundle) -> None:
        self._long_bundle = bundle
        self._long_cards_by_id = {c.card_id: c for c in bundle.cards}
        reg = bundle.regime
        tone_map = {"bull": "passed", "sideways": "info", "bear": "warning", "unknown": "neutral"}
        self.regime_badge.setText(f"盤勢：{reg.regime_label}")
        self.regime_badge.set_quality(tone_map.get(reg.regime_key, "neutral"))
        metric_parts: list[str] = []
        if reg.as_of_date:
            metric_parts.append(f"大盤 {reg.as_of_date}")
        if reg.close_vs_ma60_pct is not None:
            sign = "+" if reg.close_vs_ma60_pct >= 0 else ""
            metric_parts.append(f"季線乖離 {sign}{reg.close_vs_ma60_pct}%")
        if reg.vol_20d_ann_pct is not None:
            metric_parts.append(f"20日年化波動 {reg.vol_20d_ann_pct}%")
        prefix = f"（{' · '.join(metric_parts)}）" if metric_parts else ""
        self.regime_guidance_label.setText(f"{reg.guidance_text}{prefix}")
        self.regime_guidance_label.setVisible(self._active_card_id != "short_daily")

        short_advice = _regime_advice_for_card("short_daily", reg.regime_key)
        short_cnt = f"{len(self._short_rows)} 檔" if self._short_rows else "依排程"
        self._card_buttons["short_daily"].set_summary(meta=f"{short_cnt}｜{short_advice}")

        for card in bundle.cards:
            btn = self._card_buttons.get(card.card_id)
            if btn is not None:
                btn.set_summary(
                    subtitle=f"{card.horizon_label}・{card.oof_reference}",
                    meta=f"{len(card.candidates)} 檔｜{card.regime_advice}",
                )
        if not bundle.cards:
            for cid in ("long_lowvol_def", "long_quality_growth"):
                self._card_buttons[cid].set_summary(meta="資料庫未就緒")

        if self._active_card_id != "short_daily":
            self._render_active_card_table()

    @Slot(str)
    def _show_long_cards_error(self, _message: str) -> None:
        self.regime_badge.setText("盤勢：未就緒")
        self.regime_badge.set_quality("neutral")
        for cid in ("long_lowvol_def", "long_quality_growth"):
            self._card_buttons[cid].set_summary(meta="暫時無法讀取")

    @Slot()
    def _release_cards_worker(self) -> None:
        worker, self._cards_worker = self._cards_worker, None
        if worker is not None:
            worker.deleteLater()

    @Slot(str)
    def _apply_filter(self, text: str) -> None:
        if self._proxy_model is not None:
            self._proxy_model.setFilterFixedString(text.strip())
            current = self.table.currentIndex()
            if not current.isValid():
                self._clear_stock_preview()

    def _clear_stock_preview(self) -> None:
        self._preview_code = ""
        self.stock_preview.set_stock("")
        self.stock_preview.hide()

    def _preview_selection_changed(self, current, _previous) -> None:
        code = str(current.sibling(current.row(), 0).data() or "").strip() if current.isValid() else ""
        if not code or not code.isascii() or not code.isalnum() or not 4 <= len(code) <= 10:
            self._clear_stock_preview()
            return
        if code != self._preview_code:
            self._preview_code = code
            self.stock_preview.set_stock(code)
        self.stock_preview.show()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "result_splitter"):
            self.result_splitter.setOrientation(
                Qt.Orientation.Vertical if self.width() < 850 else Qt.Orientation.Horizontal
            )

    @Slot(object)
    def _apply_result(self, result: DailyScheduledRecommendation) -> None:
        pointer, read_model = result.pointer, result.read_model
        if pointer is None or read_model is None:
            issue = result.latest_issue or "目前讀不到每日推薦排程狀態。"
            self._status_badge.setText("尚無名單")
            self._status_badge.set_quality("warning")
            self._apply_banner_tone("warning")
            self._set_status(issue, result.diagnostic)
            self._short_rows = []
            self._short_empty_title = "目前沒有可顯示的保存名單"
            self._short_empty_body = "可稍後按「重新讀取」，或點選上方中長線策略圖卡／切換至「自訂篩選」。"
            self._card_buttons["short_daily"].set_summary(meta="尚無排程名單")
            if self._active_card_id == "short_daily":
                self._render_active_card_table()
            return

        execution = read_model.execution
        legacy = read_model.legacy_result
        data_date = "未提供"
        scope = "掃描範圍未提供"
        notes = []
        if execution is not None:
            rows = [
                recommendation_item_to_view_row(item, ml_status=read_model.ml_read_status)
                for item in execution.items
            ]
            data_date = execution_result_config(execution).get("data_as_of_date") or (
                execution.context.as_of_date.isoformat() if execution.context.as_of_date else data_date
            )
            cohort = execution.context.snapshot_cohort
            if cohort is not None:
                scope = f"掃描 {cohort.requested_count} 檔"
                if cohort.coverage_status is not SnapshotCohortCoverageStatus.COMPLETE:
                    notes.append("部分來源涵蓋受限")
        elif legacy is not None:
            rows = [
                {"證券代號": item.stock_code, "證券名稱": item.stock_name, "收盤價": item.close_price,
                 "總分": item.total_score, "推薦理由": item.recommendation_reasons}
                for item in legacy.recommendations
            ]
            data_date = legacy.run_context.get("data_as_of_date") or legacy.run_context.get("data_date") or data_date
            notes.append("舊格式保存結果")
        else:
            return

        is_today = pointer.decision_date == result.today and not result.latest_issue
        tone = "passed" if is_today else "warning" if result.latest_issue else "info"
        self._status_badge.setText("今日推薦" if is_today else "前次成功名單")
        self._status_badge.set_quality(tone)
        self._apply_banner_tone(tone)
        summary = " · ".join((
            f"決策日 {pointer.decision_date.isoformat()}",
            f"行情日 {data_date}",
            f"{pointer.recommendations_count} 檔入選",
            scope,
            *notes,
            "供研究參考",
        ))
        self._set_status(
            summary,
            result.diagnostic,
            detail=result.latest_issue or ("今日名單尚未發布。" if not is_today else ""),
        )

        self._result_id = pointer.result_id
        self._short_rows = rows
        short_advice = _regime_advice_for_card(
            "short_daily",
            self._long_bundle.regime.regime_key if self._long_bundle is not None else "unknown",
        )
        self._card_buttons["short_daily"].set_summary(meta=f"{pointer.recommendations_count} 檔｜{short_advice}")
        if not rows:
            self._short_empty_title = "本次排程 0 檔入選"
            self._short_empty_body = "這份名單沒有入選標的。可按「查看原推薦與理由」檢視完整紀錄。"
        if self._active_card_id == "short_daily":
            self._render_active_card_table()

    def _set_status(self, message: str, diagnostic: str = "", *, detail: str = "") -> None:
        self._source_notice = detail
        self.status.setText(message)
        tooltip = diagnostic[:400]
        self.status.setToolTip(tooltip)
        self.status.setAccessibleDescription(tooltip)
        self._status_detail.setToolTip(tooltip)
        self._status_detail.setText(detail)
        self._status_detail.setVisible(bool(detail))

    def show_open_error(self, reason: str) -> None:
        messages = (self._source_notice, f"目前無法開啟原推薦。{reason}")
        self._status_detail.setText("\n".join(message for message in messages if message))
        self._status_detail.show()

    @Slot(str)
    def _show_error(self, message: str) -> None:
        self._clear_stock_preview()
        self.result_splitter.hide()
        self._status_badge.setText("讀取失敗")
        self._status_badge.set_quality("blocked")
        self._apply_banner_tone("error")
        self._set_status("每日推薦名單讀取失敗。", message.partition("\n")[0])
        self._empty_panel.title_label.setText("無法讀取每日推薦名單")
        self._empty_panel.body_label.setText(message.partition("\n")[0] or "請稍後按「重新讀取」。")
        self._empty_panel.show()

    @Slot()
    def _release_worker(self) -> None:
        worker, self._worker = self._worker, None
        self.reload_button.setEnabled(True)
        if worker is not None:
            worker.deleteLater()

    @Slot()
    def _open_result(self) -> None:
        if self._active_card_id == "short_daily" and self._result_id:
            self.openResultRequested.emit(self._result_id)
