"""10 研究紀錄與覆盤：evidence_outcomes 量化覆盤儀表板與報酬分布直方圖。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
import sqlite3
from statistics import median

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from data_module.config import TWStockConfig
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel
from ui_qt.workers.task_worker import TaskWorker


@dataclass(frozen=True)
class OutcomesSourceSummary:
    source_type: str
    total_count: int
    matured_count: int
    win_rate_pct: Decimal | None


@dataclass(frozen=True)
class OutcomesStatsSummary:
    matured_count: int
    pending_count: int
    win_rate_pct: Decimal | None
    avg_return_pct: Decimal | None
    median_return_pct: Decimal | None
    profit_factor_ratio: Decimal | None
    returns_pct: tuple[Decimal, ...]
    sources: tuple[OutcomesSourceSummary, ...]


def _resolve_db_path() -> Path:
    cfg = TWStockConfig()
    return Path(cfg.data_root) / "sqlite" / "twstock.db"


_SOURCE_LABELS = {
    "recommendation_result": "推薦分析",
    "watchlist_event": "觀察清單",
    "portfolio_entry": "持倉追蹤",
    "stock_research": "個股研究",
}


def load_outcomes_stats(db_path: Path | None = None) -> OutcomesStatsSummary:
    """唯讀彙總 evidence_outcomes 已成熟樣本與待成熟樣本。"""
    target = db_path or _resolve_db_path()
    if not target.exists():
        return OutcomesStatsSummary(0, 0, None, None, None, None, (), ())

    conn = sqlite3.connect(f"file:{target.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        has_out = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='evidence_outcomes'"
        ).fetchone()
        if not has_out:
            return OutcomesStatsSummary(0, 0, None, None, None, None, (), ())
        has_ev = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='evidence_events'"
        ).fetchone()
        if has_ev:
            rows = conn.execute(
                "SELECT o.outcome_status, o.forward_return_bp, COALESCE(e.source_type, 'other') AS src "
                "FROM evidence_outcomes o "
                "LEFT JOIN evidence_events e ON o.event_id = e.event_id"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT outcome_status, forward_return_bp, 'recommendation_result' AS src "
                "FROM evidence_outcomes"
            ).fetchall()
    except Exception:
        return OutcomesStatsSummary(0, 0, None, None, None, None, (), ())
    finally:
        conn.close()

    matured_vals: list[Decimal] = []
    pending_count = 0
    by_src: dict[str, dict[str, list[Decimal] | int]] = {}

    for r in rows:
        src = str(r["src"] or "other")
        bucket = by_src.setdefault(src, {"total": 0, "vals": []})
        bucket["total"] = int(bucket["total"]) + 1
        status = str(r["outcome_status"] or "").strip().lower()
        bp = r["forward_return_bp"]
        if status == "ready" and bp is not None:
            pct = (Decimal(str(bp)) / Decimal("100")).quantize(Decimal("0.01"))
            matured_vals.append(pct)
            vals_list = bucket["vals"]
            if isinstance(vals_list, list):
                vals_list.append(pct)
        else:
            pending_count += 1

    matured_count = len(matured_vals)
    if matured_count == 0:
        return OutcomesStatsSummary(0, pending_count, None, None, None, None, (), ())

    wins = [v for v in matured_vals if v > 0]
    losses = [v for v in matured_vals if v < 0]
    win_rate = (Decimal(len(wins)) * Decimal("100") / Decimal(matured_count)).quantize(Decimal("0.1"))
    avg_ret = (sum(matured_vals, Decimal("0")) / Decimal(matured_count)).quantize(Decimal("0.01"))
    med_ret = Decimal(str(median(matured_vals))).quantize(Decimal("0.01"))

    pf_ratio: Decimal | None = None
    if wins and losses:
        avg_win = sum(wins, Decimal("0")) / Decimal(len(wins))
        avg_loss = abs(sum(losses, Decimal("0")) / Decimal(len(losses)))
        if avg_loss > 0:
            pf_ratio = (avg_win / avg_loss).quantize(Decimal("0.01"))

    src_summaries: list[OutcomesSourceSummary] = []
    for src, info in by_src.items():
        vals_list = info["vals"] if isinstance(info["vals"], list) else []
        mc = len(vals_list)
        wr = (
            (Decimal(sum(1 for v in vals_list if v > 0)) * Decimal("100") / Decimal(mc)).quantize(Decimal("0.1"))
            if mc > 0
            else None
        )
        src_summaries.append(
            OutcomesSourceSummary(
                source_type=_SOURCE_LABELS.get(src, src),
                total_count=int(info["total"]),
                matured_count=mc,
                win_rate_pct=wr,
            )
        )

    return OutcomesStatsSummary(
        matured_count=matured_count,
        pending_count=pending_count,
        win_rate_pct=win_rate,
        avg_return_pct=avg_ret,
        median_return_pct=med_ret,
        profit_factor_ratio=pf_ratio,
        returns_pct=tuple(matured_vals),
        sources=tuple(src_summaries),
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

    def __init__(self, parent: QWidget | None = None, *, db_path: Path | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("researchOutcomesStatsPanel")
        self._db_path = db_path
        self._summary: OutcomesStatsSummary | None = None
        self._generation = 0
        self._worker: TaskWorker | None = None
        self._workers: list[TaskWorker] = []
        self._shutdown_started = False
        self._pending_refresh = True
        self._loaded_db_sig: tuple[str, int] | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)

        self.section = CollapsibleSectionPanel("覆盤績效統計儀表區", collapsed=False, parent=self)
        self.section.setObjectName("researchOutcomesStatsCollapsible")
        outer.addWidget(self.section)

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
        for key, title in (
            ("matured", "已成熟樣本"),
            ("win_rate", "整體勝率"),
            ("avg_ret", "平均持有報酬"),
            ("pf_med", "盈虧比 / 中位數"),
        ):
            card = QFrame(kpi_wrap)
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

        self.source_strip = QLabel("", self.section)
        self.source_strip.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; padding: 2px 6px;"
        )
        self.section.content_layout.addWidget(self.source_strip)

    @property
    def matured_count(self) -> int:
        return self._summary.matured_count if self._summary is not None else 0

    def _db_signature(self) -> tuple[str, int]:
        target = self._db_path or _resolve_db_path()
        try:
            mtime = target.stat().st_mtime_ns if target.exists() else 0
        except OSError:
            mtime = 0
        return (str(target), mtime)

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

    def _apply_summary(self, summary: OutcomesStatsSummary) -> None:
        self._summary = summary
        if summary.matured_count == 0:
            self.body_widget.hide()
            self.source_strip.hide()
            self.empty_label.show()
            return

        self.empty_label.hide()
        self.body_widget.show()
        self._kpi_cards["matured"][0].setText(f"{summary.matured_count:,} 筆")
        self._kpi_cards["matured"][1].setText(f"待成熟 {summary.pending_count:,} 筆（不混算）")

        wr_txt = f"{summary.win_rate_pct:.1f}%" if summary.win_rate_pct is not None else "—"
        self._kpi_cards["win_rate"][0].setText(wr_txt)
        self._kpi_cards["win_rate"][1].setText("報酬 > 0 比例")

        avg_v = summary.avg_return_pct
        if avg_v is not None:
            col = MIDNIGHT_ANALYST.market_up if avg_v >= 0 else MIDNIGHT_ANALYST.market_down
            self._kpi_cards["avg_ret"][0].setText(f"{avg_v:+.2f}%")
            self._kpi_cards["avg_ret"][0].setStyleSheet(
                f"color: {col}; font-size: 13pt; font-weight: 800; border: none;"
            )
        else:
            self._kpi_cards["avg_ret"][0].setText("—")
        self._kpi_cards["avg_ret"][1].setText("已成熟樣本平均")

        pf_txt = f"{summary.profit_factor_ratio:.2f}" if summary.profit_factor_ratio is not None else "—"
        med_txt = f"{summary.median_return_pct:+.2f}%" if summary.median_return_pct is not None else "—"
        self._kpi_cards["pf_med"][0].setText(pf_txt)
        self._kpi_cards["pf_med"][1].setText(f"中位數：{med_txt}")

        self.histogram.set_data(summary.returns_pct, summary.avg_return_pct)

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
        db_sig: tuple[str, int],
        summary: object,
    ) -> None:
        if self._shutdown_started or generation != self._generation:
            return
        if not isinstance(summary, OutcomesStatsSummary):
            return
        self._loaded_db_sig = db_sig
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
        db_sig = self._db_signature()
        if db_sig == self._loaded_db_sig and self._summary is not None:
            return

        self._generation += 1
        gen = self._generation
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()

        target_path = self._db_path
        worker = TaskWorker(
            load_outcomes_stats,
            target_path,
        )
        self._worker = worker
        self._workers.append(worker)
        worker.finished.connect(
            lambda res, g=gen, sig=db_sig: self._on_stats_loaded(g, sig, res)
        )
        worker.native_thread_finished.connect(
            lambda w=worker: (
                self._workers.remove(w) if w in self._workers else None,
                setattr(self, "_worker", None) if self._worker is w else None,
                w.deleteLater(),
            )
        )
        worker.start()
