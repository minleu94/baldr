"""07 自選與名單 & 08 持倉管理：產業集中度條、資金權重條與未實現損益雙向條。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import os
from pathlib import Path
from typing import Any, Mapping, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app_module.ui_visual_readonly_service import (
    parse_decimal_value,
    read_watchlist_visual_snapshot,
    resolve_twstock_db_path,
)
from data_module.config import TWStockConfig
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.workers.task_worker import TaskWorker


def _resolve_db_path(config: TWStockConfig | None = None) -> Path:
    return resolve_twstock_db_path(config=config)


def _query_stock_industries_and_changes(
    stock_codes: Sequence[str],
    db_path: Path | None = None,
    *,
    config: TWStockConfig | None = None,
) -> tuple[dict[str, str], dict[str, Decimal]]:
    """唯讀查詢 company_master 產業別與 daily_prices 最新日漲跌幅%（Decimal）。"""
    result = read_watchlist_visual_snapshot(stock_codes, db_path, config=config)
    return result.industries, result.changes_pct


_INDUSTRY_PALETTE = (
    "#38bdf8",
    "#a855f7",
    "#f59e0b",
    "#ec4899",
    "#14b8a6",
    "#64748b",
)


class _WatchlistBreadthCanvas(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._up = 0
        self._flat = 0
        self._down = 0
        self.setFixedHeight(14)

    def set_counts(self, up: int, flat: int, down: int) -> None:
        self._up = up
        self._flat = flat
        self._down = down
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().paintEvent(event)
        painter = QPainter(self)
        total = self._up + self._flat + self._down
        if total <= 0:
            painter.fillRect(self.rect(), QColor(MIDNIGHT_ANALYST.surface_1))
            return
        w = float(self.width())
        h = float(self.height())
        x = 0.0
        for cnt, col_hex in (
            (self._up, MIDNIGHT_ANALYST.market_up),
            (self._flat, MIDNIGHT_ANALYST.text_muted),
            (self._down, MIDNIGHT_ANALYST.market_down),
        ):
            if cnt <= 0:
                continue
            seg_w = (float(cnt) / float(total)) * w
            painter.fillRect(QRectF(x, 1.0, seg_w, h - 2.0), QColor(col_hex))
            x += seg_w


class _IndustryStackedCanvas(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._slices: tuple[tuple[str, int, str], ...] = ()
        self.setFixedHeight(14)

    def set_slices(self, slices: tuple[tuple[str, int, str], ...]) -> None:
        self._slices = slices
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().paintEvent(event)
        painter = QPainter(self)
        total = sum(s[1] for s in self._slices)
        if total <= 0:
            painter.fillRect(self.rect(), QColor(MIDNIGHT_ANALYST.surface_1))
            return
        w = float(self.width())
        h = float(self.height())
        x = 0.0
        for _name, cnt, col_hex in self._slices:
            seg_w = (float(cnt) / float(total)) * w
            painter.fillRect(QRectF(x, 1.0, max(2.0, seg_w - 1.0), h - 2.0), QColor(col_hex))
            x += seg_w


class WatchlistVisualStrip(QFrame):
    """07 自選與名單：精簡單行視覺摘要條（<= 64px）。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        db_path: Path | None = None,
        config: TWStockConfig | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("watchlistVisualStrip")
        self._db_path = db_path
        self._config = config
        self._generation = 0
        self._worker: TaskWorker | None = None
        self._workers: list[TaskWorker] = []
        self._shutdown_started = False
        self._cache: dict[tuple[tuple[str, ...], int], tuple[dict[str, str], dict[str, Decimal]]] = {}
        self.setMaximumHeight(64)
        self.setStyleSheet(
            f"QFrame#watchlistVisualStrip {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        root = QHBoxLayout(self)
        root.setContentsMargins(10, 5, 10, 5)
        root.setSpacing(14)

        left = QWidget(self)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(3)
        self.breadth_label = QLabel("今日漲跌分布：—", left)
        self.breadth_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; border: none;")
        ll.addWidget(self.breadth_label)
        self.breadth_canvas = _WatchlistBreadthCanvas(left)
        ll.addWidget(self.breadth_canvas)
        root.addWidget(left, 4)

        right = QWidget(self)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(3)
        self.industry_label = QLabel("產業集中度：—", right)
        self.industry_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; border: none;")
        rl.addWidget(self.industry_label)
        self.industry_canvas = _IndustryStackedCanvas(right)
        rl.addWidget(self.industry_canvas)
        root.addWidget(right, 6)
        self.hide()

    def _db_mtime_ns(self) -> int:
        target = self._db_path or _resolve_db_path(self._config)
        try:
            return target.stat().st_mtime_ns if target.exists() else 0
        except OSError:
            return 0

    def begin_shutdown(self) -> bool:
        """視窗關閉或 App 結束前中止背景查詢並回傳所有 worker 是否已排空。"""
        if not self._shutdown_started:
            self._shutdown_started = True
            self._generation += 1
            worker = self._worker
            if worker is not None and worker.isRunning():
                worker.cancel()
            for active in list(self._workers):
                if active.isRunning():
                    active.cancel()
        active_workers = list(self._workers)
        if self._worker is not None and self._worker not in active_workers:
            active_workers.append(self._worker)
        return not any(w.isRunning() for w in active_workers)

    def closeEvent(self, event: Any) -> None:  # noqa: N802
        self.begin_shutdown()
        super().closeEvent(event)

    def _apply_visual_data(
        self,
        codes: list[str],
        industries: dict[str, str],
        db_changes: Mapping[str, Decimal | float],
        inline_changes: Mapping[str, Decimal | float] | None,
    ) -> None:
        chg_map: dict[str, Decimal] = {}
        for k, raw in db_changes.items():
            dec = parse_decimal_value(raw)
            if dec is not None:
                chg_map[k] = dec
        if inline_changes:
            for k, raw in inline_changes.items():
                dec = parse_decimal_value(raw)
                if dec is not None:
                    chg_map[k] = dec

        threshold = Decimal("0.0001")
        up = flat = down = unknown = 0
        for code in codes:
            v = chg_map.get(code)
            if v is None:
                unknown += 1
            elif v > threshold:
                up += 1
            elif v < -threshold:
                down += 1
            else:
                flat += 1
        self.breadth_canvas.set_counts(up, flat, down)
        unk_note = f"｜未涵蓋 {unknown}" if unknown > 0 else ""
        self.breadth_label.setText(f"今日漲跌（{len(codes)} 檔）：漲 {up} / 平 {flat} / 跌 {down}{unk_note}")

        ind_counts: dict[str, int] = {}
        for code in codes:
            ind = industries.get(code, "未分類")
            ind_counts[ind] = ind_counts.get(ind, 0) + 1
        sorted_inds = sorted(ind_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        top5 = sorted_inds[:5]
        other_cnt = sum(c for _k, c in sorted_inds[5:])
        slices: list[tuple[str, int, str]] = []
        legend_parts: list[str] = []
        total_codes = Decimal(len(codes))
        for idx, (ind_name, cnt) in enumerate(top5):
            col = _INDUSTRY_PALETTE[idx % len(_INDUSTRY_PALETTE)]
            slices.append((ind_name, cnt, col))
            pct = (Decimal(cnt) * Decimal("100") / total_codes).quantize(Decimal("1"))
            legend_parts.append(f"{ind_name} {pct}%")
        if other_cnt > 0:
            slices.append(("其餘", other_cnt, _INDUSTRY_PALETTE[5]))
            other_pct = (Decimal(other_cnt) * Decimal("100") / total_codes).quantize(Decimal("1"))
            legend_parts.append(f"其餘 {other_pct}%")
        self.industry_canvas.set_slices(tuple(slices))
        self.industry_label.setText("前 5 產業：" + "、".join(legend_parts))
        self.show()

    def _on_query_finished(
        self,
        generation: int,
        cache_key: tuple[tuple[str, ...], int],
        codes: list[str],
        inline_changes: Mapping[str, Decimal | float] | None,
        result: Any,
    ) -> None:
        if self._shutdown_started or generation != self._generation:
            return
        industries, db_changes = result if isinstance(result, tuple) and len(result) == 2 else ({}, {})
        if len(self._cache) >= 32:
            self._cache.clear()
        self._cache[cache_key] = (industries, db_changes)
        self._apply_visual_data(codes, industries, db_changes, inline_changes)

    def update_from_stocks(
        self,
        stock_codes: Sequence[str],
        *,
        inline_changes: Mapping[str, Decimal | float] | None = None,
    ) -> None:
        if self._shutdown_started:
            return
        codes = [str(c).strip() for c in stock_codes if str(c).strip()]
        self._generation += 1
        gen = self._generation
        prev_worker = self._worker
        if prev_worker is not None and prev_worker.isRunning():
            prev_worker.cancel()

        if not codes:
            self.hide()
            return

        cache_key = (tuple(sorted(set(codes))), self._db_mtime_ns())
        cached = self._cache.get(cache_key)
        if cached is not None:
            self._apply_visual_data(codes, cached[0], cached[1], inline_changes)
            return

        if os.environ.get("BALDR_WATCHLIST_SYNC_FALLBACK") == "1":
            industries, db_changes = _query_stock_industries_and_changes(codes, self._db_path)
            if len(self._cache) >= 32:
                self._cache.clear()
            self._cache[cache_key] = (industries, db_changes)
            self._apply_visual_data(codes, industries, db_changes, inline_changes)
            return

        worker = TaskWorker(
            _query_stock_industries_and_changes,
            codes,
            self._db_path,
        )
        self._worker = worker
        self._workers.append(worker)
        worker.finished.connect(
            lambda res, g=gen, ck=cache_key, cs=codes, ic=inline_changes: self._on_query_finished(g, ck, cs, ic, res)
        )
        worker.native_thread_finished.connect(
            lambda w=worker: (
                self._workers.remove(w) if w in self._workers else None,
                setattr(self, "_worker", None) if self._worker is w else None,
                w.deleteLater(),
            )
        )
        worker.start()


@dataclass(frozen=True)
class PortfolioBarItem:
    label: str
    invested: Decimal
    weight_pct: Decimal
    unrealized_pnl: Decimal | None
    unrealized_pnl_pct: Decimal | None


class _WeightBarsCanvas(QWidget):
    """個股資金權重水平長條圖。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: tuple[PortfolioBarItem, ...] = ()
        self.setMinimumHeight(112)

    def set_items(self, items: tuple[PortfolioBarItem, ...]) -> None:
        self._items = items
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self._items:
            return
        w = float(self.width())
        h = float(self.height())
        n = len(self._items)
        row_h = min(20.0, max(13.0, (h - 6.0) / float(n)))
        label_w = 96.0
        right_pad = 54.0
        bar_max_w = max(40.0, w - label_w - right_pad)
        max_wt = max((float(it.weight_pct) for it in self._items), default=1.0) or 1.0

        painter.setFont(QFont("", 8))
        for idx, it in enumerate(self._items):
            y = 3.0 + idx * row_h
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
            painter.drawText(QRectF(2.0, y, label_w - 6.0, row_h), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, it.label[:11])
            bw = max(3.0, (float(it.weight_pct) / max_wt) * bar_max_w)
            painter.fillRect(QRectF(label_w, y + 3.0, bw, row_h - 6.0), QColor(MIDNIGHT_ANALYST.accent_hover))
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
            painter.drawText(QRectF(label_w + bw + 4.0, y, right_pad - 4.0, row_h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"{it.weight_pct:.1f}%")


class _DivergingPnlCanvas(QWidget):
    """未實現損益雙向水平條（紅向右獲利／綠向左虧損）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: tuple[PortfolioBarItem, ...] = ()
        self.setMinimumHeight(112)

    def set_items(self, items: tuple[PortfolioBarItem, ...]) -> None:
        self._items = items
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self._items:
            return
        w = float(self.width())
        h = float(self.height())
        n = len(self._items)
        row_h = min(20.0, max(13.0, (h - 6.0) / float(n)))
        label_w = 96.0
        right_pad = 138.0
        plot_w = max(60.0, w - label_w - right_pad)
        zero_x = label_w + plot_w * 0.5
        max_abs = max((abs(float(it.unrealized_pnl)) for it in self._items if it.unrealized_pnl is not None), default=1.0) or 1.0

        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(zero_x, 2.0), QPointF(zero_x, h - 2.0))

        painter.setFont(QFont("", 8))
        for idx, it in enumerate(self._items):
            y = 3.0 + idx * row_h
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
            painter.drawText(QRectF(2.0, y, label_w - 6.0, row_h), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, it.label[:11])
            if it.unrealized_pnl is None:
                painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
                painter.drawText(QRectF(zero_x + 4.0, y, right_pad, row_h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "—")
                continue
            val = float(it.unrealized_pnl)
            bw = max(2.0, (abs(val) / max_abs) * (plot_w * 0.46))
            col = QColor(MIDNIGHT_ANALYST.market_up if val >= 0 else MIDNIGHT_ANALYST.market_down)
            if val >= 0:
                painter.fillRect(QRectF(zero_x, y + 3.0, bw, row_h - 6.0), col)
            else:
                painter.fillRect(QRectF(zero_x - bw, y + 3.0, bw, row_h - 6.0), col)
            pct_s = f" ({it.unrealized_pnl_pct:+.1f}%)" if it.unrealized_pnl_pct is not None else ""
            painter.setPen(col)
            painter.drawText(
                QRectF(label_w + plot_w + 4.0, y, right_pad - 4.0, row_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"{val:+,.0f}{pct_s}",
            )


class PortfolioVisualStrip(QFrame):
    """08 持倉管理：個股資金權重條 ＋ 未實現損益雙向條。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("portfolioVisualStrip")
        self._item_count = 0
        self.setMinimumHeight(148)
        self.setMaximumHeight(176)
        self.setStyleSheet(
            f"QFrame#portfolioVisualStrip {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        root = QHBoxLayout(self)
        root.setContentsMargins(10, 6, 10, 6)
        root.setSpacing(12)

        left_box = QFrame(self)
        left_box.setStyleSheet(
            f"QFrame {{ background: {MIDNIGHT_ANALYST.surface_1}; border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 5px; }}"
        )
        ll = QVBoxLayout(left_box)
        ll.setContentsMargins(8, 4, 8, 4)
        ll.setSpacing(2)
        lt = QLabel("個股資金權重（前 8 檔）", left_box)
        lt.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; font-weight: 700; border: none;")
        ll.addWidget(lt)
        self.weight_canvas = _WeightBarsCanvas(left_box)
        ll.addWidget(self.weight_canvas, 1)
        root.addWidget(left_box, 1)

        right_box = QFrame(self)
        right_box.setStyleSheet(
            f"QFrame {{ background: {MIDNIGHT_ANALYST.surface_1}; border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 5px; }}"
        )
        rl = QVBoxLayout(right_box)
        rl.setContentsMargins(8, 4, 8, 4)
        rl.setSpacing(2)
        rt = QLabel("未實現損益分布（紅賺／綠虧）", right_box)
        rt.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; font-weight: 700; border: none;")
        rl.addWidget(rt)
        self.pnl_canvas = _DivergingPnlCanvas(right_box)
        rl.addWidget(self.pnl_canvas, 1)
        root.addWidget(right_box, 1)
        self.hide()

    @property
    def item_count(self) -> int:
        return self._item_count

    def update_positions(self, positions: Sequence[Any]) -> None:
        pos_list = list(positions or ())
        if not pos_list:
            self._item_count = 0
            self.hide()
            return

        parsed: list[tuple[str, Decimal, Decimal | None, Decimal | None]] = []
        total_inv = Decimal("0")
        for p in pos_list:
            code = str(getattr(p, "stock_code", "") or "").strip()
            name = str(getattr(p, "stock_name", "") or "").strip()
            lbl = f"{code} {name}".strip()
            inv = Decimal(str(getattr(p, "invested_amount", 0) or 0))
            pnl_raw = getattr(p, "unrealized_pnl", None)
            pnl_pct_raw = getattr(p, "unrealized_pnl_pct", None)
            pnl = Decimal(str(pnl_raw)) if pnl_raw is not None else None
            pnl_pct = Decimal(str(pnl_pct_raw)) if pnl_pct_raw is not None else None
            total_inv += max(Decimal("0"), inv)
            parsed.append((lbl, inv, pnl, pnl_pct))

        parsed.sort(key=lambda x: x[1], reverse=True)
        denom = total_inv if total_inv > 0 else Decimal("1")
        items: list[PortfolioBarItem] = []
        for lbl, inv, pnl, pnl_pct in parsed[:8]:
            wt = (inv * Decimal("100") / denom).quantize(Decimal("0.1"))
            items.append(PortfolioBarItem(lbl, inv, wt, pnl, pnl_pct))
        if len(parsed) > 8:
            rem_inv = sum((x[1] for x in parsed[8:]), Decimal("0"))
            rem_wt = (rem_inv * Decimal("100") / denom).quantize(Decimal("0.1"))
            rem_pnl_vals = [x[2] for x in parsed[8:] if x[2] is not None]
            rem_pnl = sum(rem_pnl_vals, Decimal("0")) if rem_pnl_vals else None
            items.append(PortfolioBarItem(f"其餘 {len(parsed) - 8} 檔", rem_inv, rem_wt, rem_pnl, None))

        self._item_count = len(items)
        self.weight_canvas.set_items(tuple(items))
        self.pnl_canvas.set_items(tuple(items))
        self.show()
