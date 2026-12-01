"""綜合選股的每日排程名單。"""

from __future__ import annotations

from pathlib import Path
import re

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
    QStyle,
    QStyleOptionViewItem,
    QStyledItemDelegate,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app_module.recommendation.contracts import SnapshotCohortCoverageStatus
from app_module.saved_recommendation_queries import execution_result_config
from app_module.scheduled_recommendation_status import (
    DailyScheduledRecommendation,
    read_daily_scheduled_recommendation,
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


class DailyRecommendationList(QWidget):
    openResultRequested = Signal(str)

    def __init__(self, output_root: str | Path) -> None:
        super().__init__()
        self.setObjectName("dailyRecommendationList")
        self._output_root = output_root
        self._worker: TaskWorker | None = None
        self._result_id = ""
        self._proxy_model: QSortFilterProxyModel | None = None
        self._source_notice = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(6)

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

        # 工具列：搜尋 + 開啟原推薦
        self._toolbar = QWidget()
        toolbar_layout = QHBoxLayout(self._toolbar)
        toolbar_layout.setContentsMargins(0, 0, 0, 0)
        toolbar_layout.setSpacing(10)
        list_title = QLabel("推薦標的清單")
        list_title.setProperty("role", "section-title")
        toolbar_layout.addWidget(list_title)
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
        layout.addWidget(self.table, 1)

        # 空狀態面板
        self._empty_panel = EmptyStatePanel("目前沒有可顯示的名單", "請等待每日排程完成，或點選上方「重新讀取」。")
        self._empty_panel.hide()
        layout.addWidget(self._empty_panel)
        layout.addStretch()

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
        if self._worker is not None:
            return
        self._result_id = ""
        self.table.hide()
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

    @Slot(str)
    def _apply_filter(self, text: str) -> None:
        if self._proxy_model is not None:
            self._proxy_model.setFilterFixedString(text.strip())

    @Slot(object)
    def _apply_result(self, result: DailyScheduledRecommendation) -> None:
        pointer, read_model = result.pointer, result.read_model
        if pointer is None or read_model is None:
            issue = result.latest_issue or "目前讀不到每日推薦排程狀態。"
            self._status_badge.setText("尚無名單")
            self._status_badge.set_quality("warning")
            self._apply_banner_tone("warning")
            self._set_status(issue, result.diagnostic)
            self._empty_panel.title_label.setText("目前沒有可顯示的保存名單")
            self._empty_panel.body_label.setText("可稍後按「重新讀取」，或切換至「自訂篩選」。")
            self._empty_panel.show()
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
        self.open_result_button.show()
        self._toolbar.show()

        if rows:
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
            if previous is not None:
                previous.deleteLater()
            header = self.table.horizontalHeader()
            header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
            header.resizeSection(0, 96)
            header.resizeSection(1, 118)
            header.resizeSection(2, 98)
            header.resizeSection(3, 148)
            header.setSectionResizeMode(len(_COLUMNS) - 1, QHeaderView.ResizeMode.Stretch)
            self._empty_panel.hide()
            self.table.show()
        else:
            self._empty_panel.title_label.setText("本次排程 0 檔入選")
            self._empty_panel.body_label.setText("這份名單沒有入選標的。可按「查看原推薦與理由」檢視完整紀錄。")
            self._empty_panel.show()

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
        if self._result_id:
            self.openResultRequested.emit(self._result_id)
