"""01 今日總覽：近 60 日 Regime 狀態色帶與市場廣度折線圖。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import json
from pathlib import Path
import sqlite3

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from data_module.config import TWStockConfig
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.workers.task_worker import TaskWorker


@dataclass(frozen=True)
class RegimeBreadthPoint:
    """單日 Regime 與市場廣度快照點。"""

    decision_date: str
    regime_label: str
    regime_category: str  # bull | neutral | bear | unknown
    breadth_pct: Decimal | None


def _resolve_db_path() -> Path:
    cfg = TWStockConfig()
    return Path(cfg.data_root) / "sqlite" / "twstock.db"


def _classify_regime(label: str) -> str:
    txt = label.strip()
    if not txt or txt == "未知":
        return "unknown"
    if any(k in txt for k in ("趨勢追蹤", "偏多", "多頭", "牛", "強勢", "上行")):
        return "bull"
    if any(k in txt for k in ("突破準備", "突破", "轉強")):
        return "breakout"
    if any(k in txt for k in ("偏空", "空頭", "熊", "弱勢", "下行", "防守")):
        return "bear"
    if any(k in txt for k in ("震盪", "均值", "盤整", "中性")):
        return "neutral"
    return "neutral"


def load_regime_breadth_history(
    db_path: Path | None = None,
    *,
    limit: int = 75,
) -> tuple[RegimeBreadthPoint, ...]:
    """唯讀讀取 decision_desk_snapshots 最近 limit 筆 Regime 與廣度歷史。"""
    target = db_path or _resolve_db_path()
    if not target.exists():
        return ()
    conn = sqlite3.connect(f"file:{target.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='decision_desk_snapshots'"
        ).fetchone()
        if not has_tbl:
            return ()
        rows = conn.execute(
            "SELECT decision_date, market_regime_json, market_breadth_json "
            "FROM decision_desk_snapshots "
            "ORDER BY decision_date DESC LIMIT ?",
            (max(1, int(limit)),),
        ).fetchall()
    except Exception:
        return ()
    finally:
        conn.close()

    by_date: dict[str, RegimeBreadthPoint] = {}
    for r in reversed(rows):
        d_str = str(r["decision_date"] or "").strip()
        if not d_str:
            continue
        reg_label = "未知"
        try:
            reg_obj = json.loads(r["market_regime_json"] or "{}")
            if isinstance(reg_obj, dict) and reg_obj.get("regime_label"):
                reg_label = str(reg_obj["regime_label"])
        except Exception:
            pass

        breadth_pct: Decimal | None = None
        try:
            br_obj = json.loads(r["market_breadth_json"] or "{}")
            if isinstance(br_obj, dict):
                q_str = str(br_obj.get("quality") or "").strip().lower()
                bp = br_obj.get("breadth_ratio_bp")
                if q_str == "degraded" or (bp is not None and int(bp) >= 9900):
                    breadth_pct = None
                elif bp is not None:
                    breadth_pct = (Decimal(str(bp)) / Decimal("100")).quantize(Decimal("0.1"))
                else:
                    adv = br_obj.get("advancing")
                    dec = br_obj.get("declining")
                    if adv is not None and dec is not None and (int(adv) + int(dec)) > 0:
                        breadth_pct = (
                            Decimal(str(adv)) * Decimal("100") / Decimal(str(int(adv) + int(dec)))
                        ).quantize(Decimal("0.1"))
        except Exception:
            pass

        by_date[d_str] = RegimeBreadthPoint(
            decision_date=d_str,
            regime_label=reg_label,
            regime_category=_classify_regime(reg_label),
            breadth_pct=breadth_pct,
        )
    return tuple(by_date[d] for d in sorted(by_date))


_REGIME_COLORS = {
    "bull": "#d97777",
    "breakout": "#5b9bd5",
    "neutral": "#c9974c",
    "bear": "#4fa876",
    "unknown": "#475569",
}


def _select_effective_window(points: tuple[RegimeBreadthPoint, ...]) -> tuple[RegimeBreadthPoint, ...]:
    """自動裁齊有效廣度視窗：去除左側長期無廣度空窗，保留最近連續有效區間。"""
    if not points:
        return ()
    valid_indices = [i for i, p in enumerate(points) if p.breadth_pct is not None]
    if not valid_indices:
        return points[-30:]
    # 從最後一段連續（或允許最多 2 日缺口）有效廣度起點開始裁齊，避免左側大面積黑底
    start_idx = valid_indices[-1]
    gap = 0
    for i in range(valid_indices[-1] - 1, -1, -1):
        if points[i].breadth_pct is not None:
            start_idx = i
            gap = 0
        else:
            gap += 1
            if gap > 2:
                break
    trimmed = points[start_idx:]
    if len(trimmed) < 10:
        first_valid = valid_indices[0]
        trimmed = points[first_valid:]
    return trimmed[-35:] if len(trimmed) > 35 else trimmed


class _RegimeBreadthCanvas(QWidget):
    """上層 8px 低飽和 Regime 細條 ＋ 下層有效視窗市場廣度（%）折線圖。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._points: tuple[RegimeBreadthPoint, ...] = ()
        self.setMinimumHeight(76)
        self.setMaximumHeight(82)

    def set_points(self, points: tuple[RegimeBreadthPoint, ...]) -> None:
        self._points = points
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if len(self._points) < 2:
            return

        w = float(self.width())
        h = float(self.height())
        left_pad = 34.0
        right_pad = 48.0
        plot_w = max(60.0, w - left_pad - right_pad)
        n = len(self._points)

        # 上層：8px 極簡低飽和 Regime 細條 (y=3..11)
        ribbon_y = 3.0
        ribbon_h = 8.0
        cell_w = plot_w / float(n)
        for idx, pt in enumerate(self._points):
            col = QColor(_REGIME_COLORS.get(pt.regime_category, "#475569"))
            col.setAlpha(155)
            painter.fillRect(QRectF(left_pad + idx * cell_w, ribbon_y, max(1.5, cell_w - 0.8), ribbon_h), col)

        # 下層：市場廣度（%）折線圖 (y=16..h-14)
        chart_top = 16.0
        chart_bottom = max(chart_top + 30.0, h - 14.0)
        chart_h = chart_bottom - chart_top

        # 50% 水平參考虛線
        ref_y = chart_top + chart_h * 0.5
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(left_pad, ref_y), QPointF(left_pad + plot_w, ref_y))

        painter.setFont(QFont("", 8))
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
        painter.drawText(QRectF(0.0, ref_y - 8.0, left_pad - 4.0, 16.0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "50%")

        # 起訖日期標籤
        first_day, last_day = self._points[0].decision_date, self._points[-1].decision_date
        metrics = painter.fontMetrics()
        first_width = metrics.horizontalAdvance(first_day)
        last_width = metrics.horizontalAdvance(last_day)
        date_band = QRectF(left_pad, chart_bottom + 1.0, max(0.0, w - left_pad - right_pad), metrics.height())
        if date_band.width() >= last_width:
            painter.drawText(date_band, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, last_day)
        if date_band.width() >= first_width + last_width + 8:
            painter.drawText(date_band, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, first_day)

        # 折線（遇缺值斷線留空，不畫假水平線）
        path = QPainterPath()
        in_seg = False
        last_pt: tuple[QPointF, Decimal] | None = None
        for idx, pt in enumerate(self._points):
            if pt.breadth_pct is None:
                in_seg = False
                continue
            val = max(0.0, min(100.0, float(pt.breadth_pct)))
            x = left_pad + (idx + 0.5) * cell_w
            y = chart_bottom - (val / 100.0) * chart_h
            qp = QPointF(x, y)
            if not in_seg:
                path.moveTo(qp)
                in_seg = True
            else:
                path.lineTo(qp)
            last_pt = (qp, pt.breadth_pct)

        if not path.isEmpty():
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.accent_hover), 2.0))
            painter.drawPath(path)
        if last_pt is not None:
            qp, latest_val = last_pt
            painter.setBrush(QColor(MIDNIGHT_ANALYST.accent_hover))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(qp, 3.5, 3.5)
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
            painter.drawText(
                QRectF(left_pad + plot_w + 4.0, qp.y() - 9.0, right_pad - 4.0, 18.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"{latest_val:.1f}%",
            )


class RegimeBreadthStripWidget(QFrame):
    """01 今日總覽：近 60–75 日 Regime 狀態色帶與市場廣度折線。"""

    def __init__(self, parent: QWidget | None = None, *, db_path: Path | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("homeRegimeBreadthStrip")
        self._db_path = db_path
        self._points: tuple[RegimeBreadthPoint, ...] = ()
        self._generation = 0
        self._worker: TaskWorker | None = None
        self._workers: list[TaskWorker] = []
        self._shutdown_started = False
        self._pending_refresh = True
        self._loaded_db_sig: tuple[str, int] | None = None
        self.setStyleSheet(
            f"QFrame#homeRegimeBreadthStrip {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 6px; }}"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 6, 10, 6)
        root.setSpacing(4)

        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        self.title_label = QLabel("近 60 日盤勢演變與市場廣度", self)
        self.title_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 9.5pt; font-weight: 700; border: none;"
        )
        hdr.addWidget(self.title_label)

        self.legend_label = QLabel(
            f"<span style='color:{_REGIME_COLORS['bull']}'>●</span> 趨勢追蹤　"
            f"<span style='color:{_REGIME_COLORS['breakout']}'>●</span> 突破準備　"
            f"<span style='color:{_REGIME_COLORS['neutral']}'>●</span> 均值回歸　"
            f"<span style='color:{_REGIME_COLORS['bear']}'>●</span> 偏空　"
            f"<span style='color:{_REGIME_COLORS['unknown']}'>●</span> 未知",
            self,
        )
        self.legend_label.setTextFormat(Qt.TextFormat.RichText)
        self.legend_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; border: none;"
        )
        hdr.addWidget(self.legend_label)
        hdr.addStretch(1)
        self.summary_label = QLabel("", self)
        self.summary_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; border: none;"
        )
        hdr.addWidget(self.summary_label)
        root.addLayout(hdr)

        self.empty_label = QLabel(
            "目前快照少於 2 筆，尚無近 60 日盤勢與廣度歷史序列。",
            self,
        )
        self.empty_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt; border: none;"
        )
        root.addWidget(self.empty_label)

        self.canvas = _RegimeBreadthCanvas(self)
        root.addWidget(self.canvas)

    @property
    def point_count(self) -> int:
        return len(self._points)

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
        """視窗關閉前合作取消背景市場廣度查詢。"""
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

    def _apply_history(self, all_points: list[RegimeBreadthPoint]) -> None:
        self._points = _select_effective_window(all_points)
        valid_breadth = [p for p in self._points if p.breadth_pct is not None]
        if len(all_points) < 2:
            self.canvas.hide()
            self.legend_label.hide()
            self.summary_label.setText("")
            self.empty_label.show()
            self.setMaximumHeight(40)
            return

        if len(valid_breadth) < 5:
            # 有效連續廣度點不足 5 筆時，退化為極簡單行統計摘要（高度 <= 40px）
            self.canvas.hide()
            self.empty_label.hide()
            self.legend_label.show()
            recent = all_points[-30:]
            counts: dict[str, int] = {}
            for p in recent:
                counts[p.regime_label] = counts.get(p.regime_label, 0) + 1
            dist_txt = "｜".join(f"{k} {v} 日" for k, v in counts.items())
            latest_br = next((f"{p.breadth_pct:.1f}%" for p in reversed(recent) if p.breadth_pct is not None), "—")
            self.title_label.setText(f"近 {len(recent)} 日盤勢分布")
            self.summary_label.setText(f"{dist_txt}｜最新廣度 {latest_br}")
            self.setMaximumHeight(40)
            return

        self.setMaximumHeight(132)
        self.empty_label.hide()
        self.legend_label.show()
        self.canvas.show()
        self.canvas.set_points(self._points)
        self.title_label.setText(f"近 {len(self._points)} 日盤勢演變與市場廣度")
        latest = self._points[-1]
        br_txt = f"{latest.breadth_pct:.1f}%" if latest.breadth_pct is not None else "—"
        self.summary_label.setText(
            f"{len(self._points)} 日｜最新 {latest.regime_label}｜廣度 {br_txt}"
        )

    def _on_history_loaded(
        self,
        generation: int,
        db_sig: tuple[str, int],
        all_points: object,
    ) -> None:
        if self._shutdown_started or generation != self._generation:
            return
        if not isinstance(all_points, list):
            return
        self._loaded_db_sig = db_sig
        self._apply_history(all_points)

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
        if db_sig == self._loaded_db_sig and self._points:
            return

        self._generation += 1
        gen = self._generation
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()

        target = self._db_path
        worker = TaskWorker(
            load_regime_breadth_history,
            target,
            limit=75,
        )
        self._worker = worker
        self._workers.append(worker)
        worker.finished.connect(
            lambda res, g=gen, sig=db_sig: self._on_history_loaded(g, sig, res)
        )
        worker.native_thread_finished.connect(
            lambda w=worker: (
                self._workers.remove(w) if w in self._workers else None,
                setattr(self, "_worker", None) if self._worker is w else None,
                w.deleteLater(),
            )
        )
        worker.start()
