"""10 研究紀錄與覆盤：evidence_outcomes 量化覆盤儀表板與報酬分布直方圖。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import inspect
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QSignalBlocker
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app_module.ui_visual_readonly_service import (
    OutcomesSourceSummary,
    OutcomesStatsSummary,
    SUPPORTED_OUTCOME_WINDOWS,
    format_return_basis_label,
    read_outcomes_stats,
    resolve_twstock_db_path,
)
from data_module.config import TWStockConfig
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel
from ui_qt.workers.task_worker import TaskWorker


def _resolve_db_path(config: TWStockConfig | None = None) -> Path:
    return resolve_twstock_db_path(config=config)


def load_outcomes_stats(
    db_path: Path | None = None,
    *,
    window_days: int | None = None,
    return_basis: str | None = None,
    config: TWStockConfig | None = None,
) -> OutcomesStatsSummary:
    """唯讀彙總 evidence_outcomes（依 window_days 與 return_basis 分組，委派至唯讀服務）。"""
    return read_outcomes_stats(
        db_path,
        config=config,
        window_days=window_days,
        return_basis=return_basis,
    )


_BINS: tuple[tuple[str, float | None, float | None], ...] = (
    ("<-15%", None, -15.0),
    ("-15~-10", -15.0, -10.0),
    ("-10~-5", -10.0, -5.0),
    ("-5~0%", -5.0, 0.0),
    ("0~5%", 0.0, 5.0),
    ("5~10%", 5.0, 10.0),
    ("10~15%", 10.0, 15.0),
    (">15%", 15.0, None),
)


class _ReturnHistogramCanvas(QWidget):
    """台股紅正綠負報酬分布直方圖（含 0% 基準線與平均報酬線）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._counts: list[int] = [0] * len(_BINS)
        self._avg_pct: float | None = None
        self.setMinimumHeight(112)
        self.setMaximumHeight(124)

    def set_data(self, returns_pct: tuple[Decimal, ...], avg_pct: Decimal | None) -> None:
        counts = [0] * len(_BINS)
        for val_d in returns_pct:
            v = float(val_d)
            for idx, (_lbl, lo, hi) in enumerate(_BINS):
                if lo is None and hi is not None and v < hi:
                    counts[idx] += 1
                    break
                if hi is None and lo is not None and v >= lo:
                    counts[idx] += 1
                    break
                if lo is not None and hi is not None and lo <= v < hi:
                    counts[idx] += 1
                    break
        self._counts = counts
        self._avg_pct = float(avg_pct) if avg_pct is not None else None
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        total = sum(self._counts)
        if total == 0:
            return

        w = float(self.width())
        h = float(self.height())
        left_pad = 12.0
        right_pad = 12.0
        top_pad = 18.0
        bottom_pad = 22.0
        plot_w = max(80.0, w - left_pad - right_pad)
        plot_h = max(40.0, h - top_pad - bottom_pad)
        n = len(_BINS)
        slot_w = plot_w / float(n)
        bar_w = max(12.0, slot_w * 0.66)
        max_c = max(1, max(self._counts))

        # 0% 基準垂直虛線（在 index 3 與 index 4 之間）
        zero_x = left_pad + 4.0 * slot_w
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_secondary), 1, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(zero_x, top_pad - 4.0), QPointF(zero_x, top_pad + plot_h))

        painter.setFont(QFont("", 8))
        for idx, (lbl, lo, _hi) in enumerate(_BINS):
            cnt = self._counts[idx]
            cx = left_pad + (idx + 0.5) * slot_w
            bx = cx - bar_w * 0.5
            bh = (float(cnt) / float(max_c)) * (plot_h - 6.0) if cnt > 0 else 0.0
            by = top_pad + plot_h - bh
            is_pos = lo is not None and lo >= 0.0
            col = QColor(MIDNIGHT_ANALYST.market_up if is_pos else MIDNIGHT_ANALYST.market_down)
            if bh > 0:
                painter.fillRect(QRectF(bx, by, bar_w, bh), col)
                painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
                painter.drawText(
                    QRectF(cx - slot_w * 0.5, by - 14.0, slot_w, 14.0),
                    Qt.AlignmentFlag.AlignCenter,
                    str(cnt),
                )
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
            painter.drawText(
                QRectF(cx - slot_w * 0.5, top_pad + plot_h + 2.0, slot_w, 18.0),
                Qt.AlignmentFlag.AlignCenter,
                lbl,
            )

        if self._avg_pct is not None:
            # 標示平均報酬文字於右上角
            painter.setPen(QColor(MIDNIGHT_ANALYST.accent_hover))
            painter.drawText(
                QRectF(left_pad, 2.0, plot_w, 14.0),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"0% 基準線｜平均 {self._avg_pct:+.2f}%",
            )


class OutcomesStatsPanel(QFrame):
    """10 研究紀錄與覆盤：可收合之量化覆盤績效統計儀表區。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        db_path: Path | None = None,
        config: TWStockConfig | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("researchOutcomesStatsPanel")
        self._db_path = db_path
        self._config = config
        self._summary: OutcomesStatsSummary | None = None
        self._selected_window_days: int | None = None
        self._selected_return_basis: str | None = None
        self._generation = 0
        self._worker: TaskWorker | None = None
        self._workers: list[TaskWorker] = []
        self._shutdown_started = False
        self._pending_refresh = True
        self._loaded_query_sig: tuple[str, int, int | None, str | None] | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)

        self.section = CollapsibleSectionPanel("覆盤績效統計儀表區", collapsed=False, parent=self)
        self.section.setObjectName("researchOutcomesStatsCollapsible")
        outer.addWidget(self.section)

        # 天期與口徑選擇列（避免 H5/H10/H20/H60 或不同 return_basis 混算）
        ctrl_row = QWidget(self.section)
        ctrl_l = QHBoxLayout(ctrl_row)
        ctrl_l.setContentsMargins(4, 2, 4, 2)
        ctrl_l.setSpacing(6)
        ctrl_title = QLabel("持有天期：", ctrl_row)
        ctrl_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt;")
        ctrl_l.addWidget(ctrl_title)

        self._window_group = QButtonGroup(self)
        self._window_group.setExclusive(True)
        self._window_buttons: dict[int, QPushButton] = {}
        for days in SUPPORTED_OUTCOME_WINDOWS:
            btn = QPushButton(f"H{days}", ctrl_row)
            btn.setCheckable(True)
            btn.setObjectName(f"outcomesWindowH{days}Button")
            btn.setProperty("variant", "ghost")
            btn.setStyleSheet(
                f"QPushButton {{ padding: 2px 8px; font-size: 8.5pt; border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 4px; }}"
                f"QPushButton:checked {{ background: {MIDNIGHT_ANALYST.accent}; color: {MIDNIGHT_ANALYST.app_bg}; font-weight: 700; }}"
            )
            btn.clicked.connect(lambda _checked=False, d=days: self.set_window_days(d))
            self._window_group.addButton(btn, days)
            self._window_buttons[days] = btn
            ctrl_l.addWidget(btn)

        basis_lbl = QLabel("報酬口徑：", ctrl_row)
        basis_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; margin-left: 8px;")
        ctrl_l.addWidget(basis_lbl)
        self.basis_combo = QComboBox(ctrl_row)
        self.basis_combo.setObjectName("outcomesReturnBasisCombo")
        self.basis_combo.setMinimumWidth(165)
        self.basis_combo.currentIndexChanged.connect(self._on_basis_changed)
        ctrl_l.addWidget(self.basis_combo)
        ctrl_l.addStretch(1)
        self.section.content_layout.addWidget(ctrl_row)

        self.empty_label = QLabel(
            "尚無已成熟之持有期報酬樣本（等待更多交易日成熟後自動統計）。",
            self.section,
        )
        self.empty_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 9pt; padding: 4px 6px;")
        self.section.content_layout.addWidget(self.empty_label)

        self.body_widget = QWidget(self.section)
        body_l = QHBoxLayout(self.body_widget)
        body_l.setContentsMargins(4, 4, 4, 4)
        body_l.setSpacing(10)

        # 左側：4 張緊湊 KPI 卡
        kpi_wrap = QWidget(self.body_widget)
        kpi_grid = QHBoxLayout(kpi_wrap)
        kpi_grid.setContentsMargins(0, 0, 0, 0)
        kpi_grid.setSpacing(6)
        self._kpi_cards: dict[str, tuple[QLabel, QLabel]] = {}
        for key, title, tip in (
            ("matured", "已成熟樣本", "僅統計選定天期與口徑中 outcome_status=ready 且具原始報酬之樣本。"),
            ("win_rate", "原始勝率", "已成熟樣本中原始報酬 > 0% 之比例。"),
            ("avg_ret", "平均原始報酬", "已成熟樣本之原始報酬平均值（基準缺失不影響原始報酬統計）。"),
            ("pf_med", "平均盈虧比 / 中位數", "平均盈虧比（Payoff Ratio）= 平均獲利 ÷ |平均虧損|；副標另列中位數與總獲利因子。"),
        ):
            card = QFrame(kpi_wrap)
            card.setToolTip(tip)
            card.setStyleSheet(
                f"QFrame {{ background: {MIDNIGHT_ANALYST.surface_2}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(8, 6, 8, 6)
            cl.setSpacing(2)
            tl = QLabel(title, card)
            tl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; border: none;")
            vl = QLabel("—", card)
            vl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 13pt; font-weight: 800; border: none;")
            sl = QLabel("", card)
            sl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8pt; border: none;")
            cl.addWidget(tl)
            cl.addWidget(vl)
            cl.addWidget(sl)
            cl.addStretch(1)
            kpi_grid.addWidget(card)
            self._kpi_cards[key] = (vl, sl)
        body_l.addWidget(kpi_wrap, 5)

        # 右側：報酬分布直方圖
        hist_box = QFrame(self.body_widget)
        hist_box.setStyleSheet(
            f"QFrame {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        hb_l = QVBoxLayout(hist_box)
        hb_l.setContentsMargins(8, 4, 8, 4)
        hb_l.setSpacing(2)
        ht = QLabel("報酬分布直方圖", hist_box)
        ht.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; font-weight: 700; border: none;")
        hb_l.addWidget(ht)
        self.histogram = _ReturnHistogramCanvas(hist_box)
        hb_l.addWidget(self.histogram)
        body_l.addWidget(hist_box, 6)

        self.section.content_layout.addWidget(self.body_widget)

        self.quality_benchmark_strip = QLabel("", self.section)
        self.quality_benchmark_strip.setWordWrap(True)
        self.quality_benchmark_strip.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; padding: 2px 6px;"
        )
        self.section.content_layout.addWidget(self.quality_benchmark_strip)

        self.source_strip = QLabel("", self.section)
        self.source_strip.setWordWrap(True)
        self.source_strip.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; padding: 2px 6px;"
        )
        self.section.content_layout.addWidget(self.source_strip)

    @property
    def matured_count(self) -> int:
        return self._summary.matured_count if self._summary is not None else 0

    def set_window_days(self, window_days: int) -> None:
        if self._selected_window_days == window_days:
            return
        self._selected_window_days = window_days
        self._selected_return_basis = None
        self._loaded_query_sig = None
        self.refresh()

    def _on_basis_changed(self, _index: int) -> None:
        basis = self.basis_combo.currentData()
        if not isinstance(basis, str) or not basis or basis == self._selected_return_basis:
            return
        self._selected_return_basis = basis
        self._loaded_query_sig = None
        self.refresh()

    def _query_signature(self) -> tuple[str, int, int | None, str | None]:
        target = self._db_path or _resolve_db_path(self._config)
        try:
            mtime = target.stat().st_mtime_ns if target.exists() else 0
        except OSError:
            mtime = 0
        return (str(target), mtime, self._selected_window_days, self._selected_return_basis)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._pending_refresh and not self._shutdown_started:
            self.refresh()

    def begin_shutdown(self) -> None:
        """關閉或切換前合作取消背景覆盤統計查詢。"""
        if self._shutdown_started:
            return
        self._shutdown_started = True
        self._generation += 1
        self._pending_refresh = False
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
        for active in list(self._workers):
            if active.isRunning():
                active.cancel()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.begin_shutdown()
        super().closeEvent(event)

    def _sync_selector_controls(self, summary: OutcomesStatsSummary) -> None:
        avail_wins = set(summary.available_windows)
        selected_win = summary.selected_window_days
        for days, btn in self._window_buttons.items():
            with QSignalBlocker(btn):
                btn.setChecked(selected_win == days)
                if avail_wins:
                    btn.setEnabled(days in avail_wins or selected_win == days)
                else:
                    btn.setEnabled(True)
        with QSignalBlocker(self.basis_combo):
            self.basis_combo.clear()
            bases = summary.available_bases or (
                (summary.selected_return_basis,) if summary.selected_return_basis else ()
            )
            for b in bases:
                self.basis_combo.addItem(format_return_basis_label(b), b)
            if summary.selected_return_basis:
                idx = self.basis_combo.findData(summary.selected_return_basis)
                if idx >= 0:
                    self.basis_combo.setCurrentIndex(idx)
            self.basis_combo.setEnabled(self.basis_combo.count() > 1)

    def _apply_summary(self, summary: OutcomesStatsSummary) -> None:
        self._summary = summary
        if summary.selected_window_days is not None:
            self._selected_window_days = summary.selected_window_days
        if summary.selected_return_basis is not None:
            self._selected_return_basis = summary.selected_return_basis
        self._sync_selector_controls(summary)

        if summary.status == "missing_db":
            self.body_widget.hide()
            self.quality_benchmark_strip.hide()
            self.source_strip.hide()
            self.empty_label.setText("找不到本機 SQLite 資料庫，無法統計覆盤報酬。")
            self.empty_label.show()
            return
        if summary.status == "error":
            self.body_widget.hide()
            self.quality_benchmark_strip.hide()
            self.source_strip.hide()
            self.empty_label.setText(f"覆盤統計讀取失敗：{summary.error_message or '未知錯誤'}")
            self.empty_label.show()
            return
        if summary.matured_count == 0:
            self.body_widget.hide()
            self.quality_benchmark_strip.hide()
            self.source_strip.hide()
            win_tag = f"H{summary.selected_window_days} " if summary.selected_window_days else ""
            pending_note = f"（待成熟 {summary.pending_count:,} 筆）" if summary.pending_count else ""
            self.empty_label.setText(
                f"{win_tag}尚無已成熟之持有期報酬樣本{pending_note}（不跨天期或口徑混算）。"
            )
            self.empty_label.show()
            return

        self.empty_label.hide()
        self.body_widget.show()
        win_prefix = f"H{summary.selected_window_days} " if summary.selected_window_days else ""
        self._kpi_cards["matured"][0].setText(f"{summary.matured_count:,} 筆")
        self._kpi_cards["matured"][1].setText(f"{win_prefix}待成熟 {summary.pending_count:,} 筆（不混算）")

        wr_txt = f"{summary.win_rate_pct:.1f}%" if summary.win_rate_pct is not None else "—"
        self._kpi_cards["win_rate"][0].setText(wr_txt)
        self._kpi_cards["win_rate"][1].setText("原始報酬 > 0 比例")

        avg_v = summary.avg_return_pct
        if avg_v is not None:
            col = MIDNIGHT_ANALYST.market_up if avg_v >= 0 else MIDNIGHT_ANALYST.market_down
            self._kpi_cards["avg_ret"][0].setText(f"{avg_v:+.2f}%")
            self._kpi_cards["avg_ret"][0].setStyleSheet(
                f"color: {col}; font-size: 13pt; font-weight: 800; border: none;"
            )
        else:
            self._kpi_cards["avg_ret"][0].setText("—")
        self._kpi_cards["avg_ret"][1].setText("原始報酬平均（含缺基準列）")

        pf_txt = f"{summary.profit_factor_ratio:.2f}" if summary.profit_factor_ratio is not None else "—"
        med_txt = f"{summary.median_return_pct:+.2f}%" if summary.median_return_pct is not None else "—"
        total_pf_note = (
            f"｜獲利因子 {summary.total_profit_factor:.2f}"
            if summary.total_profit_factor is not None
            else ""
        )
        self._kpi_cards["pf_med"][0].setText(pf_txt)
        self._kpi_cards["pf_med"][1].setText(f"中位數：{med_txt}{total_pf_note}")

        self.histogram.set_data(summary.returns_pct, summary.avg_return_pct)

        # 品質與基準超額可用性說明（基準缺失時明示超額不可用／分母，不以 0 填補）
        qb_parts: list[str] = []
        if summary.observed_count or summary.degraded_count:
            qb_parts.append(
                f"品質分層：已觀測 {summary.observed_count}／降級 {summary.degraded_count} 筆"
            )
        if summary.benchmark_available_count > 0 and summary.avg_benchmark_excess_pct is not None:
            miss_b = f"（缺基準 {summary.benchmark_missing_count} 筆未計）" if summary.benchmark_missing_count else ""
            qb_parts.append(
                f"大盤超額平均 {summary.avg_benchmark_excess_pct:+.2f}%（{summary.benchmark_available_count}/{summary.matured_count} 筆）{miss_b}"
            )
        elif summary.benchmark_missing_count > 0:
            qb_parts.append(f"大盤超額：缺基準 {summary.benchmark_missing_count} 筆（不補零，僅呈原始報酬）")
        if summary.industry_excess_available_count > 0 and summary.avg_industry_excess_pct is not None:
            miss_i = f"（缺產業基準 {summary.industry_excess_missing_count} 筆未計）" if summary.industry_excess_missing_count else ""
            qb_parts.append(
                f"產業超額平均 {summary.avg_industry_excess_pct:+.2f}%（{summary.industry_excess_available_count}/{summary.matured_count} 筆）{miss_i}"
            )
        elif summary.industry_excess_missing_count > 0:
            qb_parts.append(f"產業超額：缺基準 {summary.industry_excess_missing_count} 筆（不補零）")

        if qb_parts:
            self.quality_benchmark_strip.setText("　｜　".join(qb_parts))
            self.quality_benchmark_strip.show()
        else:
            self.quality_benchmark_strip.hide()

        if summary.sources:
            parts = []
            for s in summary.sources:
                wr_s = f"勝率 {s.win_rate_pct:.1f}%" if s.win_rate_pct is not None else "勝率 —"
                parts.append(f"{s.source_type}：已成熟 {s.matured_count} / 共 {s.total_count} 筆（{wr_s}）")
            self.source_strip.setText("來源對照：" + "　｜　".join(parts))
            self.source_strip.show()
        else:
            self.source_strip.hide()

    def _on_stats_loaded(
        self,
        generation: int,
        query_sig: tuple[str, int, int | None, str | None],
        summary: object,
    ) -> None:
        if self._shutdown_started or generation != self._generation:
            return
        if not isinstance(summary, OutcomesStatsSummary):
            return
        self._loaded_query_sig = query_sig
        self._apply_summary(summary)

    def refresh(self, db_path: Path | None = None) -> None:
        if self._shutdown_started:
            return
        if db_path is not None:
            self._db_path = db_path
        if not self.isVisible():
            self._pending_refresh = True
            return
        self._pending_refresh = False
        query_sig = self._query_signature()
        if query_sig == self._loaded_query_sig and self._summary is not None:
            return

        self._generation += 1
        gen = self._generation
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()

        target_path = self._db_path
        win_days = self._selected_window_days
        ret_basis = self._selected_return_basis
        cfg = self._config

        def _invoke_loader() -> OutcomesStatsSummary:
            sig = inspect.signature(load_outcomes_stats)
            if "window_days" in sig.parameters:
                return load_outcomes_stats(
                    target_path,
                    window_days=win_days,
                    return_basis=ret_basis,
                    config=cfg,
                )
            return load_outcomes_stats(target_path)

        worker = TaskWorker(_invoke_loader)
        self._worker = worker
        self._workers.append(worker)
        worker.finished.connect(
            lambda res, g=gen, sig=query_sig: self._on_stats_loaded(g, sig, res)
        )
        worker.native_thread_finished.connect(
            lambda w=worker: (
                self._workers.remove(w) if w in self._workers else None,
                setattr(self, "_worker", None) if self._worker is w else None,
                w.deleteLater(),
            )
        )
        worker.start()
