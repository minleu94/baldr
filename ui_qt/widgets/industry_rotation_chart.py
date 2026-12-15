"""03 產業與題材｜喚醒 industry_indices 的多期產業強弱輪動對照圖（1W | 1M | 3M | 1Y）。"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import os
from pathlib import Path
import sqlite3
from typing import Callable, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt, QSignalBlocker
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.workers.task_worker import TaskWorker


@dataclass(frozen=True)
class IndustryRotationItem:
    industry: str
    return_pct: Decimal
    rank: int
    rank_delta: int | None  # +N = 上升 N 名, -N = 下降 N 名, None = 無前期對照


def _resolve_db_path() -> Path:
    explicit = os.environ.get("BALDR_TWSTOCK_DB_PATH", "").strip()
    if explicit:
        return Path(explicit)
    data_root = os.environ.get("DATA_ROOT", "").strip() or r"F:\Min\Python\Project\FA_Data"
    return Path(data_root) / "sqlite" / "twstock.db"


def _to_decimal(raw: object) -> Decimal | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, Decimal):
        return raw if raw.is_finite() else None
    try:
        t = str(raw).strip().replace(",", "")
        if not t:
            return None
        d = Decimal(t)
        return d if d.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def query_industry_rotation_windows(
    db_path: Path,
    window_key: str = "1M",
    *,
    as_of_date: str | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> tuple[tuple[IndustryRotationItem, ...], str, str]:
    """唯讀讀取 industry_indices 計算區間漲跌幅與前期排名變化。"""
    if cancelled is not None and cancelled():
        return (), "", ""
    if not db_path.exists():
        return (), "", ""
    bars_map = {"1W": 5, "1M": 21, "3M": 63, "1Y": 250}
    span_bars = bars_map.get(window_key, 21)
    uri = f"file:{db_path.as_posix()}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
    except sqlite3.Error:
        return (), "", ""
    try:
        if cancelled is not None:
            conn.set_progress_handler(lambda: 1 if cancelled() else 0, 1000)
            if cancelled():
                return (), "", ""
        cols = {str(r["name"]) for r in conn.execute('PRAGMA table_info("industry_indices")').fetchall()}
        if not cols:
            return (), "", ""
        d_col = next((c for c in ("日期", "Date", "data_date") if c in cols), None)
        n_col = next((c for c in ("指數名稱", "產業別", "industry_name", "name") if c in cols), None)
        v_col = next((c for c in ("收盤指數", "收盤價", "Close", "close") if c in cols), None)
        if not d_col or not n_col or not v_col:
            return (), "", ""

        date_filter = ""
        params: list[object] = []
        if as_of_date:
            sample_row = conn.execute(f'SELECT "{d_col}" FROM industry_indices LIMIT 1').fetchone()
            sample_d = str(sample_row[0]) if sample_row and sample_row[0] else ""
            date_filter = f'WHERE "{d_col}" <= ?'
            params.append(as_of_date.replace("-", "") if "-" not in sample_d else as_of_date)

        need_dates = span_bars * 2 + 2
        date_rows = conn.execute(
            f'SELECT DISTINCT "{d_col}" AS d FROM industry_indices {date_filter} '
            f'ORDER BY "{d_col}" DESC LIMIT ?',
            (*params, need_dates),
        ).fetchall()
        if cancelled is not None and cancelled():
            return (), "", ""
        dates = [str(r["d"]) for r in reversed(date_rows)]
        if len(dates) < 2:
            return (), "", ""

        end_d = dates[-1]
        start_idx = max(0, len(dates) - 1 - span_bars)
        start_d = dates[start_idx]
        prior_start_idx = max(0, start_idx - span_bars)
        prior_start_d = dates[prior_start_idx] if start_idx > 0 else None

        pick_dates = [d for d in (prior_start_d, start_d, end_d) if d is not None]
        ph = ",".join("?" for _ in pick_dates)
        _EXCLUDED_MARKERS = ("報酬指數", "兩倍", "反向", "槓桿", "加權", "寶島", "臺灣50", "中型100", "高股息", "公司治理")
        by_ind: dict[str, dict[str, Decimal]] = {}
        for r in conn.execute(
            f'SELECT "{d_col}" AS d, "{n_col}" AS ind, "{v_col}" AS val '
            f'FROM industry_indices WHERE "{d_col}" IN ({ph})',
            tuple(pick_dates),
        ).fetchall():
            if cancelled is not None and cancelled():
                return (), "", ""
            ind = str(r["ind"] or "").strip()
            if not ind or any(m in ind for m in _EXCLUDED_MARKERS):
                continue
            val = _to_decimal(r["val"])
            if ind and val is not None and val > 0:
                by_ind.setdefault(ind, {})[str(r["d"])] = val

        cur_returns: list[tuple[str, Decimal]] = []
        prior_returns: list[tuple[str, Decimal]] = []
        for ind, dmap in by_ind.items():
            if cancelled is not None and cancelled():
                return (), "", ""
            if start_d in dmap and end_d in dmap and dmap[start_d] > 0:
                ret = (dmap[end_d] - dmap[start_d]) / dmap[start_d] * Decimal("100")
                cur_returns.append((ind, ret))
            if prior_start_d and prior_start_d in dmap and start_d in dmap and dmap[prior_start_d] > 0:
                pret = (dmap[start_d] - dmap[prior_start_d]) / dmap[prior_start_d] * Decimal("100")
                prior_returns.append((ind, pret))

        cur_returns.sort(key=lambda x: x[1], reverse=True)
        prior_returns.sort(key=lambda x: x[1], reverse=True)
        prior_rank_map = {ind: idx + 1 for idx, (ind, _r) in enumerate(prior_returns)}

        items: list[IndustryRotationItem] = []
        for idx, (ind, ret) in enumerate(cur_returns):
            rank = idx + 1
            prev_rank = prior_rank_map.get(ind)
            delta = (prev_rank - rank) if prev_rank is not None else None
            items.append(IndustryRotationItem(ind, ret, rank, delta))
        def _fmt_iso(d: str) -> str:
            c = d.strip().replace("-", "")
            return f"{c[:4]}-{c[4:6]}-{c[6:8]}" if len(c) == 8 and c.isdigit() else d

        return tuple(items), _fmt_iso(start_d), _fmt_iso(end_d)
    except sqlite3.Error:
        return (), "", ""
    finally:
        conn.close()


def query_industry_rotation_series(
    db_path: Path,
    industry: str,
    start_date: str,
    end_date: str,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> tuple[tuple[str, Decimal | None], ...]:
    """以來源表收錄的日期為索引讀取產業指數，缺列維持 None。"""
    if cancelled is not None and cancelled():
        return ()
    if not db_path.is_file() or not industry or not start_date or not end_date:
        return ()
    try:
        conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            if cancelled is not None:
                conn.set_progress_handler(lambda: 1 if cancelled() else 0, 1000)
                if cancelled():
                    return ()
            conn.execute("PRAGMA query_only=ON")
            conn.execute("BEGIN")
            cols = {str(r[1]) for r in conn.execute('PRAGMA table_info("industry_indices")')}
            d_col = next((c for c in ("日期", "Date", "data_date") if c in cols), None)
            n_col = next((c for c in ("指數名稱", "產業別", "industry_name", "name") if c in cols), None)
            v_col = next((c for c in ("收盤指數", "收盤價", "Close", "close") if c in cols), None)
            if not d_col or not n_col or not v_col:
                return ()
            sample = conn.execute(f'SELECT "{d_col}" FROM industry_indices LIMIT 1').fetchone()
            compact = sample and "-" not in str(sample[0])
            start = start_date.replace("-", "") if compact else start_date
            end = end_date.replace("-", "") if compact else end_date
            dates = [str(row[0]) for row in conn.execute(
                f'SELECT DISTINCT "{d_col}" FROM industry_indices WHERE "{d_col}">=? AND "{d_col}"<=? '
                f'ORDER BY "{d_col}"', (start, end))]
            values: dict[str, Decimal | None] = {}
            duplicates: set[str] = set()
            for day, value in conn.execute(
                    f'SELECT "{d_col}", "{v_col}" FROM industry_indices '
                    f'WHERE "{n_col}"=? AND "{d_col}">=? AND "{d_col}"<=?',
                    (industry, start, end)):
                key = str(day)
                if key in values:
                    duplicates.add(key)
                values[key] = _to_decimal(value)
            for key in duplicates:
                values[key] = None
            points = []
            for day in dates:
                value = values.get(day)
                if value is not None and value <= 0:
                    value = None
                normalized = day.replace("-", "")
                label = (f"{normalized[:4]}-{normalized[4:6]}-{normalized[6:8]}"
                         if len(normalized) == 8 and normalized.isdigit() else day)
                points.append((label, value))
            return tuple(points)
        finally:
            conn.close()
    except sqlite3.Error:
        return ()


class _IndustrySeriesCanvas(QWidget):
    """以首筆有效收盤指數為基準，缺列時中斷線段。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.points: tuple[tuple[str, Decimal | None], ...] = ()
        self.setMinimumHeight(175)
        self.setMaximumHeight(220)
        self.setAccessibleName("所選產業指數區間走勢")

    def set_points(self, industry: str, points: tuple[tuple[str, Decimal | None], ...]) -> None:
        self.points = points
        valid = [(day, value) for day, value in points if value is not None]
        missing = len(points) - len(valid)
        self.setAccessibleDescription(
            f"{industry}；{len(valid)} 筆有效、{missing} 筆缺值；"
            + (f"首筆 {valid[0][0]} {valid[0][1]}，末筆 {valid[-1][0]} {valid[-1][1]}"
               if valid else "無可用指數")
        )
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt 介面
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
        valid = [(i, value) for i, (_, value) in enumerate(self.points) if value is not None]
        if len(valid) < 2:
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "區間資料不足，無法繪製走勢")
            return
        baseline = valid[0][1]
        relative = {i: float((value / baseline - Decimal(1)) * Decimal(100)) for i, value in valid}
        low = min(0.0, *relative.values())
        high = max(0.0, *relative.values())
        spread = max(high - low, 0.01)
        rect = QRectF(45, 12, max(1, self.width() - 58), max(1, self.height() - 40))
        y = lambda value: rect.bottom() - (value - low) / spread * rect.height()
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(rect.left(), y(0)), QPointF(rect.right(), y(0)))
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
        painter.drawText(QRectF(0, rect.top(), 42, 20), Qt.AlignmentFlag.AlignRight, f"{high:+.1f}%")
        painter.drawText(QRectF(0, rect.bottom() - 15, 42, 20), Qt.AlignmentFlag.AlignRight, f"{low:+.1f}%")
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.accent), 2))
        previous = None
        for i, (_day, value) in enumerate(self.points):
            if value is None:
                previous = None
                continue
            point = QPointF(rect.left() + i * rect.width() / max(1, len(self.points) - 1), y(relative[i]))
            if previous is not None:
                painter.drawLine(previous, point)
            painter.drawEllipse(point, 2, 2) if len(self.points) <= 30 else None
            previous = point
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
        painter.drawText(QRectF(rect.left(), rect.bottom() + 5, rect.width() / 2, 18),
                         Qt.AlignmentFlag.AlignLeft, self.points[0][0])
        painter.drawText(QRectF(rect.center().x(), rect.bottom() + 5, rect.width() / 2, 18),
                         Qt.AlignmentFlag.AlignRight, self.points[-1][0])


class _IndustryRotationBarCanvas(QWidget):
    """水平雙向條圖（紅漲綠跌＋排名變化）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: tuple[IndustryRotationItem, ...] = ()
        self.setMinimumHeight(260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_items(self, items: Sequence[IndustryRotationItem]) -> None:
        all_items = tuple(items)
        # 若產業超過 18 個，呈現前 9 強 + 後 9 弱（或全量 <= 18）以保持高可讀性
        if len(all_items) > 18:
            self._items = all_items[:9] + all_items[-9:]
        else:
            self._items = all_items
        h = max(140, 20 + len(self._items) * 22)
        self.setMinimumHeight(h)
        self.setMaximumHeight(h)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self._items:
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "尚無 industry_indices 區間輪動資料")
            return

        w = float(self.width())
        label_w = 150.0
        right_pad = 165.0
        plot_left = label_w
        plot_right = max(plot_left + 80.0, w - right_pad)
        plot_w = plot_right - plot_left
        zero_x = plot_left + plot_w * 0.5
        max_abs = max((abs(float(it.return_pct)) for it in self._items), default=1.0)
        if max_abs <= 0.0:
            max_abs = 1.0

        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(zero_x, 8.0), QPointF(zero_x, float(self.height()) - 8.0))

        painter.setFont(QFont("", 9))
        row_h = 22.0
        for idx, it in enumerate(self._items):
            y = 10.0 + idx * row_h
            # 產業名稱
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
            painter.drawText(QRectF(4.0, y, label_w - 10.0, row_h), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, it.industry[:12])

            val = float(it.return_pct)
            bw = min(plot_w * 0.48, (abs(val) / max_abs) * (plot_w * 0.48))
            col = QColor(MIDNIGHT_ANALYST.market_up if val >= 0 else MIDNIGHT_ANALYST.market_down)
            if val >= 0:
                painter.fillRect(QRectF(zero_x, y + 4.0, max(2.0, bw), row_h - 8.0), col)
            else:
                painter.fillRect(QRectF(zero_x - max(2.0, bw), y + 4.0, max(2.0, bw), row_h - 8.0), col)

            delta_txt = ""
            if it.rank_delta is not None:
                if it.rank_delta > 0:
                    delta_txt = f"  ▲+{it.rank_delta}"
                elif it.rank_delta < 0:
                    delta_txt = f"  ▼{it.rank_delta}"
                else:
                    delta_txt = "  —"
            painter.setPen(col)
            painter.drawText(
                QRectF(plot_right + 8.0, y, right_pad - 12.0, row_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"{val:+.2f}%{delta_txt}",
            )


class IndustryRotationChartWidget(QFrame):
    """多期產業強弱輪動對照（1W | 1M | 3M | 1Y）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("industryRotationChartWidget")
        self.setStyleSheet(
            f"QFrame#industryRotationChartWidget {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        self._as_of_date: str | None = None
        self._current_window = "1M"
        self._generation = 0
        self._worker: TaskWorker | None = None
        self._workers: list[TaskWorker] = []
        self._shutdown_started = False
        self._pending_refresh = False
        self._cache: dict[tuple[str, str | None, int], tuple[list[IndustryRotationItem], str, str]] = {}
        self._series_generation = 0
        self._series_worker: TaskWorker | None = None
        self._series_workers: list[TaskWorker] = []
        self._series_range = ("", "")

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(6)

        hdr = QHBoxLayout()
        self.title_label = QLabel("多期產業強弱輪動對照（1M）", self)
        self.title_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 700; border: none;")
        hdr.addWidget(self.title_label)
        self.range_label = QLabel("", self)
        self.range_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; border: none;")
        hdr.addWidget(self.range_label)
        hdr.addStretch(1)

        self._win_group = QButtonGroup(self)
        self._win_group.setExclusive(True)
        self._win_buttons: dict[str, QPushButton] = {}
        for wk in ("1W", "1M", "3M", "1Y"):
            btn = QPushButton(wk, self)
            btn.setObjectName(f"industryRotationWindow_{wk}")
            btn.setCheckable(True)
            btn.setFixedHeight(22)
            btn.setChecked(wk == "1M")
            btn.setStyleSheet(
                f"QPushButton {{ padding: 1px 9px; border-radius: 10px; font-size: 8.5pt; "
                f"background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_secondary}; border: none; }}"
                f"QPushButton:checked {{ background: {MIDNIGHT_ANALYST.accent}; color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700; }}"
            )
            btn.clicked.connect(lambda _c=False, k=wk: self.set_window(k))
            self._win_group.addButton(btn)
            self._win_buttons[wk] = btn
            hdr.addWidget(btn)
        root.addLayout(hdr)

        self.canvas = _IndustryRotationBarCanvas(self)
        root.addWidget(self.canvas)
        series_controls = QHBoxLayout()
        series_controls.addWidget(QLabel("查看類股指數走勢"))
        self.series_choice = QComboBox(self)
        self.series_choice.setAccessibleName("選擇產業指數")
        self.series_choice.setMinimumWidth(120)
        series_controls.addWidget(self.series_choice, 1)
        self.series_button = QPushButton("讀取走勢", self)
        self.series_button.setToolTip("依所選輪動區間唯讀載入類股指數，缺日不補值。")
        self.series_button.clicked.connect(self._load_series)
        series_controls.addWidget(self.series_button)
        root.addLayout(series_controls)
        self.series_status = QLabel("先選產業，再讀取同區間指數走勢。", self)
        self.series_status.setWordWrap(True)
        self.series_status.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        root.addWidget(self.series_status)
        self.series_canvas = _IndustrySeriesCanvas(self)
        root.addWidget(self.series_canvas)
        self.series_choice.currentIndexChanged.connect(self._invalidate_series_selection)
        self.series_button.setEnabled(False)

    @property
    def item_count(self) -> int:
        return len(self.canvas._items)

    @staticmethod
    def _db_mtime_ns(db_path: Path) -> int:
        try:
            return db_path.stat().st_mtime_ns if db_path.exists() else 0
        except OSError:
            return 0

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._pending_refresh and not self._shutdown_started:
            self.refresh(as_of_date=self._as_of_date)

    @staticmethod
    def _cancel_worker_safely(worker: TaskWorker | None) -> None:
        if worker is None:
            return
        try:
            worker.cancel(cooperative=True, wait=False)
        except RuntimeError:
            pass

    def begin_shutdown(self) -> None:
        """視窗關閉或切換離開前合作取消背景產業輪動查詢。"""
        if self._shutdown_started:
            return
        self._shutdown_started = True
        self._generation += 1
        self._pending_refresh = False
        self._series_generation += 1
        seen: list[TaskWorker] = []
        for candidate in (
            self._worker,
            *self._workers,
            self._series_worker,
            *self._series_workers,
        ):
            if candidate is not None and candidate not in seen:
                seen.append(candidate)
        for active in seen:
            self._cancel_worker_safely(active)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.begin_shutdown()
        super().closeEvent(event)

    def _apply_rotation_result(
        self,
        window_key: str,
        items: list[IndustryRotationItem],
        start_d: str,
        end_d: str,
    ) -> None:
        self.title_label.setText(f"多期產業強弱輪動對照（{window_key}）")
        self.range_label.setText(f"{start_d} ～ {end_d}（{len(items)} 類）" if items else "尚無區間資料")
        self.canvas.set_items(items)
        previous = self.series_choice.currentData()
        with QSignalBlocker(self.series_choice):
            self.series_choice.clear()
            for item in items:
                self.series_choice.addItem(item.industry, item.industry)
            index = self.series_choice.findData(previous)
            self.series_choice.setCurrentIndex(index if index >= 0 else 0)
        self._series_range = (start_d, end_d)
        self.series_choice.setEnabled(bool(items))
        self.series_button.setEnabled(bool(items and start_d and end_d))
        self._invalidate_series_selection()

    def _invalidate_series_selection(self, *_args) -> None:
        self._series_generation += 1
        self._cancel_worker_safely(self._series_worker)
        self.series_canvas.set_points("", ())
        self.series_status.setText("先選產業，再讀取同區間指數走勢。")

    def _load_series(self) -> None:
        industry = self.series_choice.currentData()
        start, end = self._series_range
        if not industry or not start or not end or self._shutdown_started:
            return
        self._series_generation += 1
        generation = self._series_generation
        self._cancel_worker_safely(self._series_worker)
        self.series_canvas.set_points("", ())
        self.series_status.setText(f"{industry}｜{start} 至 {end}｜讀取中…")
        worker = TaskWorker(query_industry_rotation_series, _resolve_db_path(), str(industry), start, end)
        self._series_worker = worker
        self._series_workers.append(worker)

        def apply(points: object) -> None:
            if self._shutdown_started or generation != self._series_generation:
                return
            if not isinstance(points, tuple):
                self.series_status.setText("走勢讀取失敗，請重新讀取。")
                return
            self.series_canvas.set_points(str(industry), points)
            available = sum(value is not None for _day, value in points)
            self.series_status.setText(
                f"{industry}｜{start} 至 {end}｜有效 {available}／{len(points)} 日。"
                "以首筆有效指數為 0%，來源表有日期但該指數缺列時斷線；"
                "全表缺日不會出現在圖中。官方類股指數與題材成分並非同一母體。"
            )

        def failed(_message: str) -> None:
            if generation == self._series_generation and not self._shutdown_started:
                self.series_status.setText("走勢讀取失敗，請重新讀取。")

        def cleanup() -> None:
            if worker in self._series_workers:
                self._series_workers.remove(worker)
            if self._series_worker is worker:
                self._series_worker = None
            worker.deleteLater()

        worker.finished.connect(apply)
        worker.error.connect(failed)
        worker.native_thread_finished.connect(cleanup)
        worker.start()

    def _on_query_finished(
        self,
        generation: int,
        cache_key: tuple[str, str | None, int],
        window_key: str,
        result: object,
    ) -> None:
        if self._shutdown_started or generation != self._generation or window_key != self._current_window:
            return
        if not (isinstance(result, tuple) and len(result) == 3):
            return
        items, start_d, end_d = result
        if len(self._cache) >= 32:
            self._cache.clear()
        self._cache[cache_key] = (items, start_d, end_d)
        self._apply_rotation_result(window_key, items, start_d, end_d)

    def set_window(self, window_key: str) -> None:
        if window_key in {"1W", "1M", "3M", "1Y"}:
            self._current_window = window_key
            if window_key in self._win_buttons:
                self._win_buttons[window_key].setChecked(True)
            self.refresh(as_of_date=self._as_of_date)

    def refresh(self, *, as_of_date: str | None = None) -> None:
        if self._shutdown_started:
            return
        self._as_of_date = as_of_date
        # 隱藏時也要使前版查詢失效，避免舊資料回寫到新題材版本。
        self._generation += 1
        self._cancel_worker_safely(self._worker)
        self._invalidate_series_selection()
        self.series_button.setEnabled(False)
        if not self.isVisible():
            self._pending_refresh = True
            return
        self._pending_refresh = False

        window_key = self._current_window
        db_path = _resolve_db_path()
        cache_key = (window_key, as_of_date, self._db_mtime_ns(db_path))
        cached = self._cache.get(cache_key)
        if cached is not None:
            self._apply_rotation_result(window_key, cached[0], cached[1], cached[2])
            return

        gen = self._generation
        self.canvas.set_items([])
        self._series_range = ("", "")
        self.series_choice.setEnabled(False)
        self.title_label.setText(f"多期產業強弱輪動對照（{window_key}）")
        self.range_label.setText("載入區間資料中…")
        worker = TaskWorker(
            query_industry_rotation_windows,
            db_path,
            window_key,
            as_of_date=as_of_date,
        )
        self._worker = worker
        self._workers.append(worker)
        def failed(_message: str) -> None:
            if gen == self._generation and not self._shutdown_started:
                self.range_label.setText("讀取產業輪動失敗，請重新選取區間。")

        worker.error.connect(failed)
        worker.finished.connect(
            lambda res, g=gen, ck=cache_key, wk=window_key: self._on_query_finished(g, ck, wk, res)
        )
        worker.native_thread_finished.connect(
            lambda w=worker: (
                self._workers.remove(w) if w in self._workers else None,
                setattr(self, "_worker", None) if self._worker is w else None,
                w.deleteLater(),
            )
        )
        worker.start()
