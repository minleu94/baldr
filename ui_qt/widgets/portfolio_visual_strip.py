"""07 自選與名單 & 08 持倉管理：產業集中度條、資金權重條與未實現損益雙向條。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import os
from pathlib import Path
import sqlite3
from typing import Any, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from data_module.config import TWStockConfig
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.workers.task_worker import TaskWorker


def _resolve_db_path() -> Path:
    cfg = TWStockConfig()
    return Path(cfg.data_root) / "sqlite" / "twstock.db"


def _query_stock_industries_and_changes(
    stock_codes: Sequence[str],
    db_path: Path | None = None,
) -> tuple[dict[str, str], dict[str, float]]:
    """唯讀查詢 company_master 產業別與 daily_prices 最新日漲跌幅%。"""
    codes = [str(c).strip() for c in stock_codes if str(c).strip()]
    if not codes:
        return {}, {}
    target = db_path or _resolve_db_path()
    if not target.exists():
        return {}, {}

    conn = sqlite3.connect(f"file:{target.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    industries: dict[str, str] = {}
    changes: dict[str, float] = {}
    try:
        chunks = [codes[i : i + 500] for i in range(0, len(codes), 500)]
        has_cm = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='company_master'").fetchone()
        if has_cm:
            cm_cols = [r[1] for r in conn.execute("PRAGMA table_info(company_master)").fetchall()]
            sc = "stock_code" if "stock_code" in cm_cols else ("證券代號" if "證券代號" in cm_cols else None)
            ic = next((c for c in ("industry", "產業別", "sector", "industry_name") if c in cm_cols), None)
            if sc and ic:
                for chunk in chunks:
                    ph = ",".join("?" for _ in chunk)
                    for r in conn.execute(f'SELECT "{sc}" AS c, "{ic}" AS ind FROM company_master WHERE "{sc}" IN ({ph})', tuple(chunk)).fetchall():
                        ind_val = str(r["ind"] or "").strip()
                        if ind_val:
                            industries[str(r["c"])] = ind_val

        has_dp = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_prices'").fetchone()
        if has_dp:
            dp_cols = [r[1] for r in conn.execute("PRAGMA table_info(daily_prices)").fetchall()]
            sc = next((c for c in ("證券代號", "stock_code", "Code") if c in dp_cols), None)
            dc = next((c for c in ("日期", "date", "trade_date") if c in dp_cols), None)
            cc = next((c for c in ("收盤價", "close", "Close") if c in dp_cols), None)
            chg_c = next((c for c in ("漲跌幅(%)", "漲跌幅", "change_pct") if c in dp_cols), None)
            if sc and dc and chg_c:
                latest = conn.execute(f'SELECT MAX("{dc}") FROM daily_prices').fetchone()
                if latest and latest[0]:
                    for chunk in chunks:
                        ph = ",".join("?" for _ in chunk)
                        for r in conn.execute(
                            f'SELECT "{sc}" AS c, "{chg_c}" AS chg FROM daily_prices WHERE "{dc}" = ? AND "{sc}" IN ({ph})',
                            (latest[0], *chunk),
                        ).fetchall():
                            try:
                                if r["chg"] is not None:
                                    changes[str(r["c"])] = float(r["chg"])
                            except Exception:
                                pass
            elif sc and dc and cc:
                latest_rows = conn.execute(
                    f'SELECT DISTINCT "{dc}" AS d FROM daily_prices ORDER BY "{dc}" DESC LIMIT 2'
                ).fetchall()
                if len(latest_rows) == 2:
                    d_now, d_prev = latest_rows[0]["d"], latest_rows[1]["d"]
                    prev_map: dict[str, float] = {}
                    for chunk in chunks:
                        ph = ",".join("?" for _ in chunk)
                        for r in conn.execute(
                            f'SELECT "{sc}" AS c, "{cc}" AS cl FROM daily_prices WHERE "{dc}" = ? AND "{sc}" IN ({ph})',
                            (d_prev, *chunk),
                        ).fetchall():
                            if r["cl"]:
                                prev_map[str(r["c"])] = float(r["cl"])
                        for r in conn.execute(
                            f'SELECT "{sc}" AS c, "{cc}" AS cl FROM daily_prices WHERE "{dc}" = ? AND "{sc}" IN ({ph})',
                            (d_now, *chunk),
                        ).fetchall():
                            code = str(r["c"])
                            if r["cl"] and code in prev_map and prev_map[code] > 0:
                                changes[code] = ((float(r["cl"]) / prev_map[code]) - 1.0) * 100.0
    except Exception:
        pass
    finally:
        conn.close()
    return industries, changes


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

    def __init__(self, parent: QWidget | None = None, *, db_path: Path | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("watchlistVisualStrip")
        self._db_path = db_path
        self._generation = 0
        self._worker: TaskWorker | None = None
        self._workers: list[TaskWorker] = []
        self._shutdown_started = False
        self._cache: dict[tuple[tuple[str, ...], int], tuple[dict[str, str], dict[str, float]]] = {}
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
        target = self._db_path or _resolve_db_path()
        try:
            return target.stat().st_mtime_ns if target.exists() else 0
        except OSError:
            return 0

    def begin_shutdown(self) -> None:
        """視窗關閉或 App 結束前中止背景查詢並忽略過期回呼。"""
        if self._shutdown_started:
            return
        self._shutdown_started = True
        self._generation += 1
        worker = self._worker
        if worker is not None and worker.isRunning():
            worker.cancel()
        for active in list(self._workers):
            if active.isRunning():
                active.cancel()

    def closeEvent(self, event: Any) -> None:  # noqa: N802
        self.begin_shutdown()
        super().closeEvent(event)

    def _apply_visual_data(
        self,
        codes: list[str],
        industries: dict[str, str],
        db_changes: dict[str, float],
        inline_changes: dict[str, float] | None,
    ) -> None:
        chg_map = dict(db_changes)
        if inline_changes:
            chg_map.update(inline_changes)

        up = flat = down = unknown = 0
        for code in codes:
            v = chg_map.get(code)
            if v is None:
                unknown += 1
            elif v > 0.0001:
                up += 1
            elif v < -0.0001:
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
        for idx, (ind_name, cnt) in enumerate(top5):
            col = _INDUSTRY_PALETTE[idx % len(_INDUSTRY_PALETTE)]
            slices.append((ind_name, cnt, col))
            pct = (cnt / len(codes)) * 100.0
            legend_parts.append(f"{ind_name} {pct:.0f}%")
        if other_cnt > 0:
            slices.append(("其餘", other_cnt, _INDUSTRY_PALETTE[5]))
            legend_parts.append(f"其餘 {(other_cnt / len(codes)) * 100.0:.0f}%")
        self.industry_canvas.set_slices(tuple(slices))
        self.industry_label.setText("前 5 產業：" + "、".join(legend_parts))
        self.show()

    def _on_query_finished(
        self,
        generation: int,
        cache_key: tuple[tuple[str, ...], int],
        codes: list[str],
        inline_changes: dict[str, float] | None,
        result: Any,
    ) -> None:
        if self._shutdown_started or generation != self._generation:
            return
        industries, db_changes = result if isinstance(result, tuple) and len(result) == 2 else ({}, {})
        if len(self._cache) >= 32:
            self._cache.clear()
        self._cache[cache_key] = (industries, db_changes)
        self._apply_visual_data(codes, industries, db_changes, inline_changes)

    def update_from_stocks(self, stock_codes: Sequence[str], *, inline_changes: dict[str, float] | None = None) -> None:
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
