"""03 產業與題材｜喚醒 industry_indices 的多期產業強弱輪動對照圖（1W | 1M | 3M | 1Y）。"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import os
from pathlib import Path
import sqlite3
from typing import Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST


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
) -> tuple[tuple[IndustryRotationItem, ...], str, str]:
    """唯讀讀取 industry_indices 計算區間漲跌幅與前期排名變化。"""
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
            ind = str(r["ind"] or "").strip()
            if not ind or any(m in ind for m in _EXCLUDED_MARKERS):
                continue
            val = _to_decimal(r["val"])
            if ind and val is not None and val > 0:
                by_ind.setdefault(ind, {})[str(r["d"])] = val

        cur_returns: list[tuple[str, Decimal]] = []
        prior_returns: list[tuple[str, Decimal]] = []
        for ind, dmap in by_ind.items():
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

    @property
    def item_count(self) -> int:
        return len(self.canvas._items)

    def set_window(self, window_key: str) -> None:
        if window_key in {"1W", "1M", "3M", "1Y"}:
            self._current_window = window_key
            if window_key in self._win_buttons:
                self._win_buttons[window_key].setChecked(True)
            self.refresh(as_of_date=self._as_of_date)

    def refresh(self, *, as_of_date: str | None = None) -> None:
        self._as_of_date = as_of_date
        items, start_d, end_d = query_industry_rotation_windows(
            _resolve_db_path(),
            self._current_window,
            as_of_date=as_of_date,
        )
        self.title_label.setText(f"多期產業強弱輪動對照（{self._current_window}）")
        self.range_label.setText(f"{start_d} ～ {end_d}（{len(items)} 類）" if items else "尚無區間資料")
        self.canvas.set_items(items)
