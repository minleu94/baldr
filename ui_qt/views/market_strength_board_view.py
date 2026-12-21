"""整合版強弱勢排行總覽視圖（方案 A：四象限 Top-5 視覺領航卡 ＋ 單一全寬共用明細表）。

將原本四個獨立分頁整併為單一頁籤，以單次 Service 查詢同時更新上方 4 張 Top-5
視覺對比卡（「強勢個股、弱勢個股、強勢產業、弱勢產業」）；點擊任一張卡片即可在下方
100% 全螢幕寬度的共用明細表即時切換完整榜單，免除小表擠壓與橫向捲動。
"""

from __future__ import annotations

from datetime import date
import weakref
import logging
import math
from typing import Any

import pandas as pd
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QBoxLayout,
    QButtonGroup,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTableView,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app_module.dtos.market_loop_dtos import ScreeningResultDTO
from app_module.research_session import ResearchStockContextDTO
from app_module.screening_service import ScreeningService, StrengthBoardSnapshotDTO
from app_module.watchlist_service import WatchlistService
from ui_qt.models.pandas_table_model import PandasTableModel
from ui_qt.shared_market_research_consumer import SharedStockResearchMixin
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.info_button import InfoButton
from ui_qt.widgets.layout_helpers import create_scroll_area, ensure_visible_rows
from ui_qt.widgets.table_style import apply_financial_table_style, clamp_table_column_widths
from ui_qt.workers.task_worker import TaskWorker

logger = logging.getLogger(__name__)

_BOARD_ORDER = (
    ("strong_stocks", "▲ 強勢個股", "strong", "stock"),
    ("weak_stocks", "▼ 弱勢個股", "weak", "stock"),
    ("strong_industries", "▲ 強勢產業", "strong", "industry"),
    ("weak_industries", "▼ 弱勢產業", "weak", "industry"),
)


def _load_strength_board_snapshot(
    screening_service: ScreeningService,
    period: str,
    top_n: int = 30,
) -> StrengthBoardSnapshotDTO:
    """在 worker 執行緒以單次查詢同時取得強弱個股與強弱產業 DTO。"""

    board_fn = getattr(screening_service, "get_strength_board_snapshot", None)
    if callable(board_fn):
        return board_fn(period=period, top_n=top_n)

    def _fallback(dto_attr: str, legacy_attr: str, kind: str, direction: str) -> ScreeningResultDTO:
        fn = getattr(screening_service, dto_attr, None)
        if callable(fn):
            return fn(period=period, top_n=top_n)
        legacy_fn = getattr(screening_service, legacy_attr)
        res = legacy_fn(period=period, top_n=top_n)
        return ScreeningResultDTO.from_legacy(
            res, result_kind=kind, direction=direction, period=period, quality="degraded"
        )

    return StrengthBoardSnapshotDTO(
        period=period,
        top_n=top_n,
        strong_stocks=_fallback("get_strong_stocks_dto", "get_strong_stocks", "stocks", "strong"),
        weak_stocks=_fallback("get_weak_stocks_dto", "get_weak_stocks", "stocks", "weak"),
        strong_industries=_fallback("get_strong_industries_dto", "get_strong_industries", "industries", "strong"),
        weak_industries=_fallback("get_weak_industries_dto", "get_weak_industries", "industries", "weak"),
    )


def _parse_pct(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    txt = str(val).strip().replace(",", "").replace("%", "").replace("+", "")
    if not txt or txt in {"-", "—", "nan", "None", "未知", "N/A"}:
        return None
    try:
        num = float(txt)
    except ValueError:
        return None
    return num if math.isfinite(num) else None


class _TopFivePodiumCard(QFrame):
    """精簡 Top-5 視覺領航卡：點擊整張卡片即可將下方全寬表切換為本榜。"""

    activated = Signal(str)

    def __init__(
        self,
        *,
        board_key: str,
        title: str,
        direction: str,
        entity_kind: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.board_key = board_key
        self.direction = direction
        self.entity_kind = entity_kind
        self._selected = False
        self.setObjectName(f"strengthPodiumCard_{board_key}")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(f"{title} Top 5")
        self.setAccessibleDescription("按 Enter 或空白鍵檢視完整明細")

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(4)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(6)
        self.title_label = QLabel(f"{title} Top 5")
        self.title_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.2pt; font-weight: 800; border: none;"
        )
        self.state_badge = QLabel("尚未載入")
        self.state_badge.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted}; background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 4px; "
            "padding: 1px 6px; font-size: 8pt; font-weight: 700;"
        )
        head.addWidget(self.title_label)
        head.addStretch(1)
        head.addWidget(self.state_badge)
        root.addLayout(head)
        subtitle = QLabel("依評分排序・條長為漲跌幅")
        subtitle.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8pt; border: none;"
        )
        root.addWidget(subtitle)

        self.empty_label = QLabel("尚未載入資料")
        self.empty_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt; border: none; padding: 6px 0;"
        )
        root.addWidget(self.empty_label)

        self.rows_widget = QWidget(self)
        self.rows_widget.setStyleSheet("background: transparent; border: none;")
        rows_layout = QVBoxLayout(self.rows_widget)
        rows_layout.setContentsMargins(0, 2, 0, 0)
        rows_layout.setSpacing(3)

        self._slots: list[dict[str, Any]] = []
        bar_color = MIDNIGHT_ANALYST.market_up if direction == "strong" else MIDNIGHT_ANALYST.market_down
        for idx in range(5):
            row_w = QWidget(self.rows_widget)
            rl = QHBoxLayout(row_w)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(6)
            rk = QLabel(f"#{idx + 1}")
            rk.setFixedWidth(20)
            rk.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.2pt; font-weight: 700; border: none;")
            nm = QLabel("-")
            nm.setFixedWidth(122 if entity_kind == "industry" else 98)
            nm.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 8.8pt; font-weight: 700; border: none;")
            track = QFrame()
            track.setFixedHeight(7)
            track.setStyleSheet(f"background: {MIDNIGHT_ANALYST.surface_3}; border-radius: 3px; border: none;")
            tl = QHBoxLayout(track)
            tl.setContentsMargins(0, 0, 0, 0)
            tl.setSpacing(0)
            fill = QFrame()
            fill.setFixedHeight(7)
            fill.setStyleSheet(f"background: {bar_color}; border-radius: 3px; border: none;")
            tl.addWidget(fill, 0)
            tl.addStretch(100)
            val = QLabel("-")
            val.setFixedWidth(54)
            val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            val.setStyleSheet(f"color: {bar_color}; font-size: 8.5pt; font-weight: 800; border: none;")
            rl.addWidget(rk)
            rl.addWidget(nm)
            rl.addWidget(track, 1)
            rl.addWidget(val)
            rows_layout.addWidget(row_w)
            self._slots.append({"row": row_w, "name": nm, "track_layout": tl, "fill": fill, "val": val})
        self.rows_widget.hide()
        root.addWidget(self.rows_widget)
        self._apply_card_style()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.activated.emit(self.board_key)
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activated.emit(self.board_key)
            event.accept()
            return
        super().keyPressEvent(event)

    def set_selected(self, selected: bool) -> None:
        self._selected = bool(selected)
        self._apply_card_style()
        self._refresh_badge_text()

    def _apply_card_style(self) -> None:
        top_accent = MIDNIGHT_ANALYST.market_up if self.direction == "strong" else MIDNIGHT_ANALYST.market_down
        border = MIDNIGHT_ANALYST.accent if self._selected else MIDNIGHT_ANALYST.border
        bg = "#15253b" if self._selected else MIDNIGHT_ANALYST.surface_2
        self.setStyleSheet(
            f"QFrame#{self.objectName()} {{ background: {bg}; "
            f"border: {'2px' if self._selected else '1px'} solid {border}; "
            f"border-top: 3px solid {top_accent}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
            f"QFrame#{self.objectName()}:focus {{ "
            f"border: 2px solid {MIDNIGHT_ANALYST.focus_ring}; "
            f"border-top: 3px solid {top_accent}; }}"
        )

    def _refresh_badge_text(self) -> None:
        count = getattr(self, "_last_count", None)
        if count is None:
            self.state_badge.setText("尚未載入")
            self.state_badge.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_muted}; background: {MIDNIGHT_ANALYST.surface_1}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 4px; padding: 1px 6px; font-size: 8pt; font-weight: 700;"
            )
            return
        if self._selected:
            self.state_badge.setText(f"檢視中 ({count})")
            self.state_badge.setStyleSheet(
                f"color: #08101c; background: {MIDNIGHT_ANALYST.accent}; "
                "border: 1px solid transparent; border-radius: 4px; padding: 1px 6px; font-size: 8pt; font-weight: 800;"
            )
        else:
            self.state_badge.setText(f"點看明細 ({count})")
            self.state_badge.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_1}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 4px; padding: 1px 6px; font-size: 8pt; font-weight: 700;"
            )

    def set_empty(self, msg: str = "尚未載入資料") -> None:
        self._last_count = None
        self.rows_widget.hide()
        self.empty_label.setText(msg)
        self.empty_label.show()
        self._refresh_badge_text()

    def update_from_dataframe(self, df: pd.DataFrame, *, pct_col: str | None) -> None:
        if df is None or df.empty:
            self.set_empty("目前條件下無資料")
            return
        self._last_count = len(df)
        self.empty_label.hide()
        self.rows_widget.show()
        top_df = df.head(5)

        vals: list[float | None] = []
        for idx in range(len(top_df)):
            row = top_df.iloc[idx]
            vals.append(_parse_pct(row.get(pct_col)) if pct_col else None)
        max_abs = max((abs(v) for v in vals if v is not None), default=0.0) or 1.0

        for idx, slot in enumerate(self._slots):
            if idx >= len(top_df):
                slot["row"].hide()
                continue
            slot["row"].show()
            row = top_df.iloc[idx]
            if self.entity_kind == "stock":
                code = str(row.get("證券代號") or "").strip()
                name = str(row.get("證券名稱") or "").strip()
                label = f"{code} {name}".strip() or "未知"
            else:
                label = str(row.get("產業名稱") or row.get("指數名稱") or "未知").strip()
            slot["name"].setText(label)
            slot["name"].setToolTip(label)
            raw_v = vals[idx]
            if raw_v is None:
                slot["val"].setText("未知")
                ratio = 0
                color = MIDNIGHT_ANALYST.text_muted
            else:
                signed_v = raw_v
                slot["val"].setText(f"{signed_v:+.2f}%")
                ratio = max(4, min(100, int(round(abs(raw_v) * 100.0 / max_abs))))
                color = (
                    MIDNIGHT_ANALYST.market_up
                    if signed_v > 0
                    else MIDNIGHT_ANALYST.market_down
                    if signed_v < 0
                    else MIDNIGHT_ANALYST.market_flat
                )
            slot["val"].setStyleSheet(f"color: {color}; font-size: 8.5pt; font-weight: 800; border: none;")
            slot["fill"].setStyleSheet(f"background: {color}; border-radius: 3px; border: none;")
            tl: QHBoxLayout = slot["track_layout"]
            tl.setStretch(0, ratio)
            tl.setStretch(1, max(0, 100 - ratio))
        self._refresh_badge_text()


class MarketStrengthBoardView(SharedStockResearchMixin, QWidget):
    """整合「強勢個股、弱勢個股、強勢產業、弱勢產業」的 Top-5 領航卡＋全寬共用表視圖。"""

    stockResearchRequested = Signal(object)
    brokerResearchRequested = Signal(str, str)

    def __init__(
        self,
        screening_service: ScreeningService,
        watchlist_service: WatchlistService | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("MarketStrengthBoardView")
        self.screening_service = screening_service
        self.watchlist_service = watchlist_service
        self._comparable_mode = (
            getattr(screening_service, "industry_strength_service", None) is not None
        )

        self._period = "day"
        self._top_n = 30
        self._active_board = "strong_stocks"
        self._cache: dict[str, StrengthBoardSnapshotDTO] = {}
        self._current_dtos: dict[str, ScreeningResultDTO] = {}
        self._raw_frames: dict[str, pd.DataFrame] = {}
        self._display_frames: dict[str, pd.DataFrame] = {}
        self._shared_model: PandasTableModel | None = None
        self._request_id = 0
        self._worker: TaskWorker | None = None
        self._retired_workers: list[TaskWorker] = []
        self._closing = False
        self._podium_columns = 0

        self._setup_ui()
        self.init_shared_research_consumer()
        if hasattr(self, "source_scope_label") and hasattr(self, "_tb_row2_layout"):
            self.source_scope_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt; border: none;"
            )
            self._tb_row2_layout.addWidget(self.source_scope_label, 1)
        self._show_empty_state()

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # ---- 頂部兩層共用控制列 ----
        toolbar = QFrame(self)
        toolbar.setObjectName("strengthBoardToolbar")
        toolbar.setStyleSheet(
            f"QFrame#strengthBoardToolbar {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        tb_outer = QVBoxLayout(toolbar)
        tb_outer.setContentsMargins(10, 6, 10, 6)
        tb_outer.setSpacing(5)

        tb_row1 = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        tb_row1.setContentsMargins(0, 0, 0, 0)
        tb_row1.setSpacing(6)
        self._tb_row1_layout = tb_row1

        tb_left = QHBoxLayout()
        tb_left.setContentsMargins(0, 0, 0, 0)
        tb_left.setSpacing(6)
        title = QLabel("強弱勢排行總覽")
        title_font = QFont()
        title_font.setPointSize(12)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; border: none;")
        tb_left.addWidget(title)
        tb_left.addWidget(InfoButton("strong_stocks", self))

        self.period_btn_day = QPushButton("本日 / 5日")
        self.period_btn_week = QPushButton("本周 / 20日")
        for btn, p in ((self.period_btn_day, "day"), (self.period_btn_week, "week")):
            btn.setCheckable(True)
            btn.setProperty("variant", "secondary")
            btn.clicked.connect(lambda _c=False, per=p: self._on_period_changed(per))
            tb_left.addWidget(btn)
        self.period_btn_day.setChecked(True)
        tb_left.addStretch(1)
        tb_row1.addLayout(tb_left, 0)

        tb_right = QHBoxLayout()
        tb_right.setContentsMargins(0, 0, 0, 0)
        tb_right.setSpacing(6)
        self.level_selector = QComboBox()
        self.level_selector.setAccessibleName("選取產業排名層級")
        self.level_selector.addItem("細分產業", "leaf")
        self.level_selector.addItem("綜合類別", "aggregate")
        self.level_selector.addItem("全部層級", "all")
        self.level_selector.setVisible(self._comparable_mode)
        self.level_selector.currentIndexChanged.connect(self._reapply_filters)
        tb_right.addWidget(self.level_selector)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("篩選代號、名稱或產業…")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setMinimumWidth(140)
        self.search_input.setMaximumWidth(230)
        self.search_input.textChanged.connect(self._reapply_filters)
        tb_right.addWidget(self.search_input, 1)

        self.status_badge = QLabel("切換到此頁時自動載入")
        self.status_badge.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.8pt; border: none;"
        )
        tb_right.addWidget(self.status_badge)

        self.load_btn = QPushButton("載入排行")
        self.load_btn.setProperty("variant", "primary")
        self.load_btn.clicked.connect(lambda: self.refresh_board(use_cache=False))
        tb_right.addWidget(self.load_btn)
        tb_row1.addLayout(tb_right, 1)
        tb_outer.addLayout(tb_row1)

        tb_row2 = QHBoxLayout()
        tb_row2.setContentsMargins(0, 0, 0, 0)
        tb_row2.setSpacing(6)
        self.setup_shared_research_controls(tb_row2)
        self._tb_row2_layout = tb_row2
        tb_outer.addLayout(tb_row2)
        root.addWidget(toolbar)

        self.comparison_note = QLabel("載入後比較個股與產業排行；各榜資料日可能不同。", self)
        self.comparison_note.setObjectName("strengthBoardDateComparison")
        self.comparison_note.setWordWrap(True)
        self.comparison_note.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_1};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 8px; padding: 7px 10px;"
        )
        root.addWidget(self.comparison_note)

        # ---- 上半部：4 張可點擊的 Top-5 領航卡片 ----
        self.podium_container = QWidget(self)
        self.podium_grid = QGridLayout(self.podium_container)
        self.podium_grid.setContentsMargins(0, 0, 0, 0)
        self.podium_grid.setSpacing(8)
        self.podium_cards: dict[str, _TopFivePodiumCard] = {}
        for key, label, direction, entity_kind in _BOARD_ORDER:
            card = _TopFivePodiumCard(
                board_key=key,
                title=label,
                direction=direction,
                entity_kind=entity_kind,
                parent=self.podium_container,
            )
            card.activated.connect(self.set_active_board)
            self.podium_cards[key] = card
        self._relayout_podium_cards(1200)
        root.addWidget(self.podium_container)

        # ---- 下半部：單一 100% 全寬共用明細池 ----
        self.shared_table_panel = QFrame(self)
        self.shared_table_panel.setObjectName("strengthSharedTablePanel")
        self.shared_table_panel.setStyleSheet(
            f"QFrame#strengthSharedTablePanel {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        tbl_outer = QVBoxLayout(self.shared_table_panel)
        tbl_outer.setContentsMargins(10, 8, 10, 8)
        tbl_outer.setSpacing(6)

        bar = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(6)
        self._shared_bar_layout = bar
        bar_left = QHBoxLayout()
        bar_left.setContentsMargins(0, 0, 0, 0)
        bar_left.setSpacing(5)
        self.shared_table_title = QLabel("完整明細：▲ 強勢個股")
        self.shared_table_title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11pt; font-weight: 800; border: none;"
        )
        bar_left.addWidget(self.shared_table_title)

        self._board_btn_group = QButtonGroup(self)
        self._board_btn_group.setExclusive(True)
        self._board_switch_buttons: dict[str, QToolButton] = {}
        for key, label, _, _ in _BOARD_ORDER:
            btn = QToolButton(self.shared_table_panel)
            btn.setObjectName(f"strengthBoardSwitch_{key}")
            btn.setText(label)
            btn.setCheckable(True)
            btn.setStyleSheet(
                f"QToolButton {{ padding: 3px 9px; border-radius: 5px; "
                f"background: {MIDNIGHT_ANALYST.surface_1}; border: 1px solid {MIDNIGHT_ANALYST.border}; "
                f"color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: 700; font-size: 8.8pt; }}"
                f"QToolButton:checked {{ background: {MIDNIGHT_ANALYST.accent}; "
                f"border-color: {MIDNIGHT_ANALYST.accent}; color: #08101c; }}"
            )
            btn.clicked.connect(lambda _c=False, k=key: self.set_active_board(k))
            self._board_btn_group.addButton(btn)
            self._board_switch_buttons[key] = btn
            bar_left.addWidget(btn)
        bar_left.addStretch(1)
        bar.addLayout(bar_left, 1)

        bar_right = QHBoxLayout()
        bar_right.setContentsMargins(0, 0, 0, 0)
        bar_right.setSpacing(6)
        self.shared_watchlist_btn = QPushButton("+ 自選")
        self.shared_watchlist_btn.setProperty("variant", "ghost")
        self.shared_watchlist_btn.setVisible(self.watchlist_service is not None)
        self.shared_watchlist_btn.setEnabled(False)
        self.shared_watchlist_btn.clicked.connect(self._add_selected_to_watchlist)
        bar_right.addWidget(self.shared_watchlist_btn)

        self.shared_rep_combo = QComboBox()
        self.shared_rep_combo.setMinimumWidth(140)
        self.shared_rep_combo.addItem("請選取產業列")
        self.shared_rep_combo.setVisible(False)
        self.shared_rep_combo.setEnabled(False)
        bar_right.addWidget(self.shared_rep_combo)

        self.shared_research_btn = QPushButton("開啟個股研究 →")
        self.shared_research_btn.setProperty("variant", "secondary")
        self.shared_research_btn.setEnabled(False)
        self.shared_research_btn.clicked.connect(self._open_active_row_research)
        bar_right.addWidget(self.shared_research_btn)
        self.shared_broker_btn = QPushButton("查看分點")
        self.shared_broker_btn.setEnabled(False)
        self.shared_broker_btn.setToolTip("以目前排行的資料日，查詢選中個股或產業代表股的分點明細。")
        self.shared_broker_btn.clicked.connect(self._open_active_row_broker)
        bar_right.addWidget(self.shared_broker_btn)
        bar_right.addStretch(0)
        bar.addLayout(bar_right, 0)
        tbl_outer.addLayout(bar)

        self.shared_table = QTableView(self.shared_table_panel)
        apply_financial_table_style(self.shared_table)
        self.shared_table.verticalHeader().setVisible(False)
        self.shared_table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.shared_table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.shared_table.setSortingEnabled(True)
        self.shared_table.horizontalHeader().setStretchLastSection(True)
        self.shared_table.clicked.connect(self._on_table_row_clicked)
        self.shared_table.doubleClicked.connect(lambda _idx: self._open_active_row_research())
        tbl_outer.addWidget(self.shared_table, 1)

        root.addWidget(self.shared_table_panel, 1)
        self.set_active_board(self._active_board)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        w = event.size().width()
        self._relayout_podium_cards(w)
        stacked = w < 1060
        direction = QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight
        if hasattr(self, "_tb_row1_layout") and self._tb_row1_layout.direction() != direction:
            self._tb_row1_layout.setDirection(direction)
        if hasattr(self, "_shared_bar_layout") and self._shared_bar_layout.direction() != direction:
            self._shared_bar_layout.setDirection(direction)

    def _relayout_podium_cards(self, width: int) -> None:
        cols = 4 if width >= 1020 else 2 if width >= 620 else 1
        if cols == self._podium_columns:
            return
        self._podium_columns = cols
        while self.podium_grid.count():
            self.podium_grid.takeAt(0)
        for col in range(4):
            self.podium_grid.setColumnStretch(col, 1 if col < cols else 0)
        for idx, (key, _, _, _) in enumerate(_BOARD_ORDER):
            self.podium_grid.addWidget(self.podium_cards[key], idx // cols, idx % cols)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._closing = True
        self._request_id += 1
        for worker in tuple(filter(None, (self._worker, *self._retired_workers))):
            try:
                if worker.isRunning():
                    worker.cancel(cooperative=True, wait=False)
                    worker.wait(500)
            except RuntimeError:
                pass
        super().closeEvent(event)

    def load_data_if_needed(self) -> None:
        if self._period in self._cache:
            self._request_id += 1
            self.load_btn.setEnabled(True)
            self.load_btn.setText("更新排行")
            self._apply_snapshot(self._cache[self._period])
            return
        active = self._worker
        if active is not None and getattr(self, "_worker_period", None) == self._period:
            try:
                if active.isRunning():
                    return
            except RuntimeError:
                self._worker = None
        self.refresh_board(use_cache=True)

    def focus_section(self, key: str) -> None:
        """從舊路徑（如 strong_stocks / weak_industries）深連時直接切換該榜單明細。"""
        if key in self.podium_cards:
            self.set_active_board(key)
        self.load_data_if_needed()

    def set_active_board(self, key: str) -> None:
        if key not in self.podium_cards:
            return
        self._active_board = key
        for bkey, card in self.podium_cards.items():
            card.set_selected(bkey == key)
        btn = self._board_switch_buttons.get(key)
        if btn is not None:
            btn.setChecked(True)
        self._render_shared_table()

    def _on_period_changed(self, period: str) -> None:
        if period == self._period:
            return
        self._period = period
        self._request_id += 1
        self.period_btn_day.setChecked(period == "day")
        self.period_btn_week.setChecked(period == "week")
        if period in self._cache:
            self.load_btn.setEnabled(True)
            self.load_btn.setText("更新排行")
            self._apply_snapshot(self._cache[period])
        else:
            self.refresh_board(use_cache=True)

    def refresh_board(self, *, use_cache: bool = False) -> None:
        if use_cache and self._period in self._cache:
            self._request_id += 1
            self.load_btn.setEnabled(True)
            self.load_btn.setText("更新排行")
            self._apply_snapshot(self._cache[self._period])
            return
        if self.screening_service is None:
            return

        self._request_id += 1
        req_id = self._request_id
        period = self._period
        self.load_btn.setEnabled(False)
        self.load_btn.setText("載入中…")
        self.status_badge.setText("正在單次查詢並同步計算強弱個股與產業…")
        self._current_dtos.clear()
        self._raw_frames.clear()
        self._display_frames.clear()
        self._show_empty_state()
        self._render_shared_table()

        prev = self._worker
        if prev is not None:
            try:
                if prev.isRunning():
                    prev.cancel(cooperative=True, wait=False)
                    self._retired_workers.append(prev)
                else:
                    prev.deleteLater()
            except RuntimeError:
                pass
        worker = TaskWorker(
            _load_strength_board_snapshot,
            self.screening_service,
            period,
            self._top_n,
        )
        worker_ref = weakref.ref(worker)
        worker.finished.connect(
            lambda snap, r=req_id, wref=worker_ref, p=period: self._on_loaded(snap, r, wref(), p)
        )
        worker.error.connect(
            lambda msg, r=req_id, wref=worker_ref, p=period: self._on_error(msg, r, wref(), p)
        )
        worker.cancelled.connect(
            lambda wref=worker_ref: self._retire_worker(wref())
        )
        worker.native_thread_finished.connect(
            lambda wref=worker_ref: self._retire_worker(wref())
        )
        worker.native_thread_finished.connect(worker.deleteLater)
        self._worker = worker
        self._worker_period = period
        worker.start()

    def _on_loaded(self, snap: StrengthBoardSnapshotDTO, req_id: int, worker: TaskWorker | None, period: str | None = None) -> None:
        self._retire_worker(worker)
        if self._closing or req_id != self._request_id or (period is not None and period != self._period):
            return
        if snap.period != self._period:
            self._on_error("回傳週期與目前選擇不符", req_id, worker, period)
            return
        self._cache[snap.period] = snap
        self.load_btn.setEnabled(True)
        self.load_btn.setText("更新排行")
        self._apply_snapshot(snap)

    def _on_error(self, msg: str, req_id: int, worker: TaskWorker | None, period: str | None = None) -> None:
        self._retire_worker(worker)
        if self._closing or req_id != self._request_id or (period is not None and period != self._period):
            return
        self.load_btn.setEnabled(True)
        self.load_btn.setText("重試載入")
        self.status_badge.setText(f"載入失敗：{msg}")

    def _retire_worker(self, worker: TaskWorker | None) -> None:
        if worker is None:
            return
        if worker in self._retired_workers:
            self._retired_workers.remove(worker)
        if self._worker is worker:
            self._worker = None
            self._worker_period = None

    def _show_empty_state(self) -> None:
        for card in self.podium_cards.values():
            card.set_empty()

    def _apply_snapshot(self, snap: StrengthBoardSnapshotDTO) -> None:
        self._cache[snap.period] = snap
        self._current_dtos = {
            "strong_stocks": snap.strong_stocks,
            "weak_stocks": snap.weak_stocks,
            "strong_industries": snap.strong_industries,
            "weak_industries": snap.weak_industries,
        }
        dates = [f"{label} {dto.effective_date.isoformat() if isinstance(dto.effective_date, date) else '未核驗'}"
                 for (_, label, _, _), dto in zip(_BOARD_ORDER, self._current_dtos.values())]
        s_univ = snap.strong_stocks.eligible_universe_size
        i_univ = snap.strong_industries.eligible_universe_size
        period_lbl = "本日 / 5日" if snap.period == "day" else "本周 / 20日"
        self.status_badge.setText(
            f"{period_lbl} · 資料日：{'／'.join(dates)} · 個股母體 {s_univ} 檔 · 產業 {i_univ} 類"
        )
        effective = [dto.effective_date for dto in self._current_dtos.values()]
        if any(not isinstance(day, date) for day in effective):
            self.comparison_note.setText("部分排行榜資料日尚未核驗，請各自判讀後再比較。")
        elif len(set(effective)) > 1:
            self.comparison_note.setText(
                "各榜資料日不同，請分開判讀。"
                + "　".join(dates)
            )
        else:
            self.comparison_note.setText(
                f"四榜資料日 {effective[0].isoformat()}。個股與產業各用自己的母體與比較口徑，點卡片可展開明細。"
            )
        self._reapply_filters()

    @staticmethod
    def _format_stock_table_df(dto: ScreeningResultDTO, *, is_weak: bool) -> pd.DataFrame:
        df = dto.to_dataframe()
        if df.empty:
            return df
        view = df.copy()
        if "成交量變化率%" in view.columns:
            view["量變%"] = view["成交量變化率%"].apply(
                lambda v: f"{parsed:+.0f}%" if (parsed := _parse_pct(v)) is not None else "未知"
            )
        if "推薦理由" in view.columns:
            view["推薦理由"] = view["推薦理由"].apply(
                lambda v: str(v).replace("+-", "-") if v is not None else ""
            )
        cols = [
            c
            for c in ("排名", "證券代號", "證券名稱", "收盤價", "漲幅%", "跌幅%", "量變%", "評分", "推薦理由")
            if c in view.columns
        ]
        return view[cols]

    def _reapply_filters(self, *_args) -> None:
        if not self._current_dtos:
            return
        query = self.search_input.text().strip().lower()
        level_filter = str(self.level_selector.currentData() or "all")

        for key in ("strong_stocks", "weak_stocks"):
            dto = self._current_dtos[key]
            is_weak = key == "weak_stocks"
            df = self._format_stock_table_df(dto, is_weak=is_weak)
            if not df.empty and query:
                mask = pd.Series(False, index=df.index)
                for col in ("證券代號", "證券名稱"):
                    if col in df.columns:
                        mask = mask | df[col].astype(str).str.lower().str.contains(query, regex=False)
                df = df.loc[mask].reset_index(drop=True)
            self._raw_frames[key] = df
            self._display_frames[key] = df
            pct_col = next((c for c in ("漲幅%", "跌幅%") if c in df.columns), None)
            self.podium_cards[key].update_from_dataframe(df, pct_col=pct_col)

        for key in ("strong_industries", "weak_industries"):
            dto = self._current_dtos[key]
            df = dto.to_dataframe()
            if not df.empty and self._comparable_mode and level_filter != "all" and "產業層級" in df.columns:
                df = df.loc[df["產業層級"].astype(str) == level_filter].copy()
            if not df.empty and query:
                cols_search = [c for c in ("產業名稱", "指數名稱", "代表股票") if c in df.columns]
                if cols_search:
                    mask = pd.Series(False, index=df.index)
                    for col in cols_search:
                        mask = mask | df[col].astype(str).str.lower().str.contains(query, regex=False)
                    df = df.loc[mask].copy()
            df = df.reset_index(drop=True)
            self._raw_frames[key] = df
            display_cols = list(
                dict.fromkeys(
                    c
                    for c in (
                        "排名",
                        "產業名稱",
                        "指數名稱",
                        "5日超額%" if self._period == "day" else "20日超額%",
                        "5日漲幅%" if self._period == "day" else "20日漲幅%",
                        "漲幅%",
                        "5日覆蓋率%" if self._period == "day" else "20日覆蓋率%",
                        "代表股票",
                    )
                    if c in df.columns
                )
            )
            self._display_frames[key] = df[display_cols].copy() if (not df.empty and display_cols) else df
            if self._comparable_mode:
                pct_col = "5日超額%" if self._period == "day" else "20日超額%"
            else:
                pct_col = next((c for c in ("漲幅%", "跌幅%", "5日漲幅%") if c in df.columns), None)
            self.podium_cards[key].update_from_dataframe(df, pct_col=pct_col)

        self._render_shared_table()

    def _render_shared_table(self) -> None:
        key = self._active_board
        label_map = {k: lbl for k, lbl, _, _ in _BOARD_ORDER}
        dto = self._current_dtos.get(key)
        date_txt = dto.effective_date.isoformat() if dto and isinstance(dto.effective_date, date) else "未核驗"
        table_df = self._display_frames.get(key)
        is_stock = key in {"strong_stocks", "weak_stocks"}

        if table_df is None or table_df.empty:
            self.shared_table_title.setText(f"完整明細：{label_map.get(key, '')} · 資料日 {date_txt}（尚無可顯示資料）")
            model = PandasTableModel(pd.DataFrame())
            self._shared_model = model
            self.shared_table.setModel(model)
            self.shared_watchlist_btn.setVisible(False)
            self.shared_rep_combo.setVisible(False)
            self.shared_research_btn.setEnabled(False)
            self.shared_broker_btn.setEnabled(False)
            return

        univ_txt = f" / 母體 {dto.eligible_universe_size}" if dto is not None else ""
        unit = "檔" if is_stock else "類"
        self.shared_table_title.setText(
            f"完整明細：{label_map.get(key, '')} · 資料日 {date_txt}（顯示 {len(table_df)}{univ_txt} {unit}）"
        )
        model = PandasTableModel(
            self._raw_frames[key],
            market_direction_columns={
                "漲幅%",
                "跌幅%",
                "5日漲幅%",
                "20日漲幅%",
                "5日超額%",
                "20日超額%",
                "量變%",
            },
            color_numeric_by_default=False,
        )
        model.setVisibleColumns(list(table_df.columns))
        self._shared_model = model
        self.shared_table.setModel(model)
        self.shared_table.selectionModel().currentRowChanged.connect(self._on_table_row_clicked)
        model.layoutChanged.connect(self._on_table_row_clicked)
        clamp_table_column_widths(self.shared_table, max_width=260)
        self.shared_table.horizontalHeader().setStretchLastSection(True)
        self.shared_table.selectRow(0)

        self.shared_watchlist_btn.setVisible(is_stock and self.watchlist_service is not None)
        self.shared_watchlist_btn.setEnabled(is_stock and not table_df.empty)
        self.shared_rep_combo.setVisible(not is_stock)
        if is_stock:
            self.shared_research_btn.setText("開啟個股研究 →")
            self.shared_research_btn.setEnabled(not table_df.empty)
            self.shared_broker_btn.setEnabled(not table_df.empty)
        else:
            self.shared_research_btn.setText("代表股研究 →")
            self._sync_industry_representatives()

    def _on_table_row_clicked(self, *_args) -> None:
        if self._active_board in {"strong_industries", "weak_industries"}:
            self._sync_industry_representatives()
        else:
            self.shared_broker_btn.setEnabled(self._selected_raw_row() is not None)

    def _selected_raw_row(self) -> dict[str, Any] | None:
        if self._shared_model is None:
            return None
        df = self._shared_model.getDataFrame()
        idx = self.shared_table.currentIndex()
        row_idx = idx.row() if idx.isValid() else -1
        if row_idx < 0 or row_idx >= len(df):
            return None
        return dict(df.iloc[row_idx].to_dict())

    def _sync_industry_representatives(self) -> None:
        row = self._selected_raw_row()
        self.shared_rep_combo.clear()
        if not row:
            self.shared_rep_combo.addItem("請選取產業列")
            self.shared_rep_combo.setEnabled(False)
            self.shared_research_btn.setEnabled(False)
            self.shared_broker_btn.setEnabled(False)
            return
        codes = [c.strip() for c in str(row.get("代表股票代號") or "").split(",") if c.strip()]
        names = [n.strip() for n in str(row.get("代表股票名稱") or "").split(",") if n.strip()]
        if not codes:
            raw_rep = str(row.get("代表股票") or "").strip()
            for token in raw_rep.split(","):
                parts = token.strip().split(None, 1)
                if parts:
                    codes.append(parts[0])
                    names.append(parts[1] if len(parts) > 1 else "")
        for idx, code in enumerate(codes):
            nm = names[idx] if idx < len(names) else ""
            self.shared_rep_combo.addItem(
                f"{code} {nm}".strip(),
                (code, nm, str(row.get("產業名稱") or "")),
            )
        has_rep = self.shared_rep_combo.count() > 0
        if not has_rep:
            self.shared_rep_combo.addItem("無代表股")
        self.shared_rep_combo.setEnabled(has_rep)
        self.shared_research_btn.setEnabled(has_rep)
        self.shared_broker_btn.setEnabled(has_rep)

    def _open_active_row_research(self) -> None:
        key = self._active_board
        if key in {"strong_stocks", "weak_stocks"}:
            row = self._selected_raw_row()
            if not row:
                return
            code = str(row.get("證券代號") or "").strip()
            name = str(row.get("證券名稱") or "").strip()
            if not code:
                return
            dto = self._current_dtos.get(key)
            eff = dto.effective_date.isoformat() if dto and dto.effective_date else ""
            self.stockResearchRequested.emit(
                ResearchStockContextDTO(
                    stock_code=code,
                    stock_name=name,
                    decision_date=eff,
                    data_date=eff,
                    source_id="screening.stock_screener",
                    source_kind="screening",
                    source_label="強弱勢排行／" + ("強勢個股" if key == "strong_stocks" else "弱勢個股"),
                    source_workspace="market_explore",
                )
            )
            return

        data = self.shared_rep_combo.currentData()
        if not isinstance(data, (tuple, list)) or len(data) < 2:
            return
        code, name, ind_name = data[0], data[1], data[2]
        source = (self._selected_raw_row() or {}).get("資料來源")
        source_id = source.strip() if isinstance(source, str) else ""
        dto = self._current_dtos.get(key)
        eff = dto.effective_date.isoformat() if dto and dto.effective_date else ""
        self.stockResearchRequested.emit(
            ResearchStockContextDTO(
                stock_code=str(code),
                stock_name=str(name),
                decision_date=eff,
                data_date=eff,
                source_id=source_id or "industry_strength.sqlite_current_research",
                source_kind="industry_strength",
                source_label=f"強弱勢排行／{ind_name}",
                source_workspace="market_explore",
            )
        )

    def _open_active_row_broker(self) -> None:
        key = self._active_board
        dto = self._current_dtos.get(key)
        if dto is None or not isinstance(dto.effective_date, date):
            return
        if key in {"strong_stocks", "weak_stocks"}:
            row = self._selected_raw_row()
            code = str((row or {}).get("證券代號") or "").strip()
        else:
            selected = self.shared_rep_combo.currentData()
            code = str(selected[0]).strip() if isinstance(selected, (tuple, list)) and selected else ""
        if 4 <= len(code) <= 10 and code.isascii() and code.isalnum():
            self.brokerResearchRequested.emit(code, dto.effective_date.isoformat())

    def _add_selected_to_watchlist(self) -> None:
        if self.watchlist_service is None or self._active_board not in {"strong_stocks", "weak_stocks"}:
            return
        row = self._selected_raw_row()
        if not row:
            return
        code = str(row.get("證券代號") or "").strip()
        name = str(row.get("證券名稱") or "").strip()
        if not code:
            return
        try:
            self.watchlist_service.add_stock(code, name)
            QMessageBox.information(self, "加入觀察清單", f"已將 {code} {name} 加入觀察清單。")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "加入失敗", f"無法加入觀察清單：{exc}")
