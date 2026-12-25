"""個股研究各章節（價格技術、基本面、籌碼、持倉）的結構化視覺診斷卡片。

所有元件嚴格只呈現報告 DTO 實際提供的數值與狀態，不推導交易指令、不以 0 代填未知，
並維持台股紅漲綠跌（含 ▲／▼ 文字符號）。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from decimal import Decimal, InvalidOperation
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST


def _safe_decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    try:
        dec = Decimal(str(value).replace(",", "").strip())
        return dec if dec.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def _fmt_num(value: Decimal | None, *, places: int = 2, signed: bool = False) -> str:
    if value is None:
        return "未提供"
    fmt = f"{{:+,.{places}f}}" if signed else f"{{:,.{places}f}}"
    return fmt.format(value)


def _direction_color(value: Decimal | None) -> str:
    if value is None or value == 0:
        return MIDNIGHT_ANALYST.text_primary
    return MIDNIGHT_ANALYST.market_up if value > 0 else MIDNIGHT_ANALYST.market_down


def _direction_prefix(value: Decimal | None) -> str:
    if value is None or value == 0:
        return ""
    return "▲ " if value > 0 else "▼ "


def _styled_card(object_name: str, parent: QWidget | None = None, *, surface: str | None = None) -> QFrame:
    card = QFrame(parent)
    card.setObjectName(object_name)
    card.setFrameShape(QFrame.Shape.StyledPanel)
    bg = surface or MIDNIGHT_ANALYST.surface_2
    card.setStyleSheet(
        f"QFrame#{object_name} {{ background: {bg}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
    )
    return card


def _section_title_label(text: str, parent: QWidget | None = None) -> QLabel:
    label = QLabel(text, parent)
    label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 700; border: none;"
    )
    return label


def _muted_label(text: str, parent: QWidget | None = None) -> QLabel:
    label = QLabel(text, parent)
    label.setWordWrap(True)
    label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; border: none;")
    return label


class _RsiGaugeBar(QWidget):
    """0–100 水平表尺，標示 30 與 70 客觀參考刻度（不作買賣訊號）。"""

    def __init__(self, value: Decimal | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._value = max(Decimal("0"), min(Decimal("100"), value)) if value is not None else None
        self.setMinimumHeight(22)
        self.setMaximumHeight(24)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = max(10, self.width() - 8)
        x0 = 4
        y_bar = 7
        h_bar = 8
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(MIDNIGHT_ANALYST.surface_3))
        painter.drawRoundedRect(x0, y_bar, w, h_bar, 4, 4)

        # 30 / 70 參考線
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_muted), 1, Qt.PenStyle.DashLine))
        for tick in (30, 70):
            tx = x0 + int(w * tick / 100)
            painter.drawLine(tx, 3, tx, y_bar + h_bar + 4)

        if self._value is not None:
            ratio = float(self._value) / 100.0
            fill_w = max(4, int(w * ratio))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(MIDNIGHT_ANALYST.accent))
            painter.drawRoundedRect(x0, y_bar, fill_w, h_bar, 4, 4)
            cx = x0 + int(w * ratio)
            painter.setBrush(QColor(MIDNIGHT_ANALYST.text_primary))
            painter.drawEllipse(cx - 4, y_bar - 1, 10, 10)


class _DivergingBarRow(QWidget):
    """以零軸為中心向左右延伸的紅（買超）／綠（賣超）水平條。"""

    def __init__(
        self,
        label: str,
        value: Decimal | None,
        max_abs: Decimal,
        unit: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 1, 0, 1)
        row.setSpacing(6)
        name_lbl = QLabel(label, self)
        name_lbl.setMinimumWidth(92)
        name_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; border: none;")
        row.addWidget(name_lbl, 0)

        bar = _DivergingBarCanvas(value, max_abs, self)
        row.addWidget(bar, 1)

        val_text = (
            f"{_direction_prefix(value)}{_fmt_num(value, places=0, signed=True)}{(' ' + unit) if unit else ''}"
            if value is not None
            else "未知"
        )
        val_lbl = QLabel(val_text, self)
        val_lbl.setMinimumWidth(96)
        val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        val_lbl.setStyleSheet(
            f"color: {_direction_color(value)}; font-size: 9pt; font-weight: 700; border: none;"
        )
        row.addWidget(val_lbl, 0)


class _DivergingBarCanvas(QWidget):
    def __init__(self, value: Decimal | None, max_abs: Decimal, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._value = value
        self._max_abs = max_abs if max_abs > 0 else Decimal("1")
        self.setMinimumHeight(14)
        self.setMaximumHeight(16)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = max(20, self.width() - 4)
        mid = 2 + w // 2
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1))
        painter.drawLine(mid, 1, mid, self.height() - 1)
        if self._value is None or self._value == 0:
            return
        ratio = min(1.0, float(abs(self._value) / self._max_abs))
        bar_w = max(4, int((w // 2 - 2) * ratio))
        color = MIDNIGHT_ANALYST.market_up if self._value > 0 else MIDNIGHT_ANALYST.market_down
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        if self._value > 0:
            painter.drawRoundedRect(mid + 1, 3, bar_w, self.height() - 6, 2, 2)
        else:
            painter.drawRoundedRect(mid - 1 - bar_w, 3, bar_w, self.height() - 6, 2, 2)


class _StackedOwnershipBar(QWidget):
    """集保股權分散水平堆疊比例條。"""

    def __init__(
        self,
        large_pct: Decimal | None,
        retail_pct: Decimal | None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._large = max(Decimal("0"), min(Decimal("100"), large_pct)) if large_pct is not None else None
        self._retail = max(Decimal("0"), min(Decimal("100"), retail_pct)) if retail_pct is not None else None
        self.setMinimumHeight(24)
        self.setMaximumHeight(26)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = max(20, self.width() - 4)
        if self._large is None and self._retail is None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(MIDNIGHT_ANALYST.surface_3))
            painter.drawRoundedRect(2, 4, w, 16, 4, 4)
            return
        large_r = float(self._large or Decimal("0")) / 100.0
        retail_r = float(self._retail or Decimal("0")) / 100.0
        mid_r = max(0.0, 1.0 - large_r - retail_r)
        lw = int(w * large_r)
        mw = int(w * mid_r)
        rw = max(0, w - lw - mw)
        x = 2
        painter.setPen(Qt.PenStyle.NoPen)
        if lw > 0:
            painter.setBrush(QColor(MIDNIGHT_ANALYST.accent))
            painter.drawRect(x, 4, lw, 16)
            x += lw
        if mw > 0:
            painter.setBrush(QColor(MIDNIGHT_ANALYST.status_success))
            painter.drawRect(x, 4, mw, 16)
            x += mw
        if rw > 0:
            painter.setBrush(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawRect(x, 4, rw, 16)


class TechnicalDiagnosticsPanel(QWidget):
    """Tab 2 中段：三張結構化技術指標診斷面板（均線結構、RSI/KD、MACD）。"""

    def __init__(
        self,
        technical: Any,
        latest_close: Decimal | None,
        *,
        quality_label_fn: Callable[[str], str],
        exact_text_fn: Callable[[Any], str],
        metric_text_fn: Callable[[Any], str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        indicators = tuple(getattr(technical, "indicators", ()) or ())
        by_key = {str(getattr(m, "key", "") or "").lower(): m for m in indicators}
        by_label = {str(getattr(m, "label", "") or "").lower(): m for m in indicators}

        def find_metric(*keys: str) -> Any:
            for k in keys:
                if k in by_key:
                    return by_key[k]
                if k in by_label:
                    return by_label[k]
            return None

        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)

        data_date = getattr(technical, "data_date", "") or "未知"
        quality_text = quality_label_fn(getattr(technical, "quality", "") or "unknown")

        # Card 1: 均線結構與乖離
        ma_card = _styled_card("stockResearchTechnicalMetricCard", self)
        ma_card.setAccessibleName("技術指標 均線結構與乖離 卡片")
        ma_layout = QVBoxLayout(ma_card)
        ma_layout.setContentsMargins(10, 8, 10, 8)
        ma_layout.setSpacing(4)
        ma_title = QLabel("均線結構與乖離", ma_card)
        ma_title.setObjectName("stockResearchTechnicalMetricName")
        ma_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700; border: none;")
        ma_layout.addWidget(ma_title)
        close_line = QLabel(
            f"最新收盤：{_fmt_num(latest_close)}" if latest_close is not None else "最新收盤：未提供",
            ma_card,
        )
        close_line.setObjectName("stockResearchTechnicalMetricValue")
        close_line.setStyleSheet(f"color: {MIDNIGHT_ANALYST.accent}; font-weight: 700; border: none;")
        ma_layout.addWidget(close_line)
        ma_specs = (
            ("MA5", ("ma5", "ma_5")),
            ("MA10", ("ma10", "ma_10")),
            ("MA20", ("ma20", "ma_20")),
            ("MA60", ("ma60", "ma_60")),
        )
        matched_keys: set[str] = set()
        for label, keys in ma_specs:
            m = find_metric(*keys)
            if m is not None:
                matched_keys.add(str(getattr(m, "key", "") or "").lower())
            val = _safe_decimal(getattr(m, "value", None)) if m is not None else None
            diff_text = "未提供"
            diff_color = MIDNIGHT_ANALYST.text_muted
            if val is not None and latest_close is not None and val != 0:
                bias = ((latest_close - val) / val) * Decimal("100")
                pos_word = "高於" if bias >= 0 else "低於"
                diff_text = f"{_direction_prefix(bias)}{pos_word} {bias:+.1f}%"
                diff_color = _direction_color(bias)
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            value_label = _muted_label(
                f"{label}：{metric_text_fn(m) if m is not None else '未提供'}", ma_card
            )
            if m is not None:
                value_label.setToolTip(f"原始數值：{exact_text_fn(val)}")
            row.addWidget(value_label, 1)
            badge = QLabel(diff_text if val is not None else "未提供", ma_card)
            badge.setStyleSheet(f"color: {diff_color}; font-size: 8.5pt; font-weight: 700; border: none;")
            row.addWidget(badge, 0)
            ma_layout.addLayout(row)
        ma_status = QLabel(f"{data_date} · {quality_text}", ma_card)
        ma_status.setObjectName("stockResearchTechnicalMetricStatus")
        ma_status.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt; border: none;")
        ma_layout.addStretch(1)
        ma_layout.addWidget(ma_status)
        grid.addWidget(ma_card, 0, 0)

        # Card 2: 動能與擺盪指標 (RSI / KD)
        osc_card = _styled_card("stockResearchTechnicalMetricCard", self)
        osc_card.setAccessibleName("技術指標 動能與擺盪指標 卡片")
        osc_layout = QVBoxLayout(osc_card)
        osc_layout.setContentsMargins(10, 8, 10, 8)
        osc_layout.setSpacing(4)
        osc_title = QLabel("動能與擺盪指標 (RSI / KD)", osc_card)
        osc_title.setObjectName("stockResearchTechnicalMetricName")
        osc_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700; border: none;")
        osc_layout.addWidget(osc_title)

        rsi_m = find_metric("rsi", "rsi14", "rsi_14")
        if rsi_m is not None:
            matched_keys.add(str(getattr(rsi_m, "key", "") or "").lower())
        rsi_val = _safe_decimal(getattr(rsi_m, "value", None)) if rsi_m is not None else None
        rsi_zone = "未提供"
        if rsi_val is not None:
            rsi_zone = "低於 30 區間" if rsi_val < 30 else "高於 70 區間" if rsi_val > 70 else "30~70 中性區間"
        rsi_lbl = QLabel(f"RSI(14)：{_fmt_num(rsi_val)}（{rsi_zone}）", osc_card)
        rsi_lbl.setObjectName("stockResearchTechnicalMetricValue")
        if rsi_m is not None:
            rsi_lbl.setToolTip(f"原始數值：{exact_text_fn(rsi_val)}")
        rsi_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700; border: none;")
        osc_layout.addWidget(rsi_lbl)
        osc_layout.addWidget(_RsiGaugeBar(rsi_val, osc_card))

        k_m = find_metric("k", "kd_k", "stoch_k")
        d_m = find_metric("d", "kd_d", "stoch_d")
        for m in (k_m, d_m):
            if m is not None:
                matched_keys.add(str(getattr(m, "key", "") or "").lower())
        k_val = _safe_decimal(getattr(k_m, "value", None)) if k_m is not None else None
        d_val = _safe_decimal(getattr(d_m, "value", None)) if d_m is not None else None
        kd_text = (
            f"KD：K {_fmt_num(k_val)} / D {_fmt_num(d_val)}"
            if k_val is not None or d_val is not None
            else "KD：本快照未提供（不補 0）"
        )
        osc_layout.addWidget(_muted_label(kd_text, osc_card))
        osc_status = QLabel(f"{data_date} · 客觀區間參考，非買賣訊號", osc_card)
        osc_status.setObjectName("stockResearchTechnicalMetricStatus")
        osc_status.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt; border: none;")
        osc_layout.addStretch(1)
        osc_layout.addWidget(osc_status)
        grid.addWidget(osc_card, 0, 1)

        # Card 3: MACD 趨勢動能
        macd_card = _styled_card("stockResearchTechnicalMetricCard", self)
        macd_card.setAccessibleName("技術指標 MACD 趨勢動能 卡片")
        macd_layout = QVBoxLayout(macd_card)
        macd_layout.setContentsMargins(10, 8, 10, 8)
        macd_layout.setSpacing(4)
        macd_title = QLabel("MACD 趨勢動能 (12, 26, 9)", macd_card)
        macd_title.setObjectName("stockResearchTechnicalMetricName")
        macd_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700; border: none;")
        macd_layout.addWidget(macd_title)

        dif_m = find_metric("macd", "macd_dif", "dif")
        dea_m = find_metric("macd_signal", "macd signal", "signal", "dea")
        osc_m = find_metric("macd_histogram", "macd histogram", "macd_hist", "histogram", "osc")
        for m in (dif_m, dea_m, osc_m):
            if m is not None:
                matched_keys.add(str(getattr(m, "key", "") or "").lower())
        dif_val = _safe_decimal(getattr(dif_m, "value", None)) if dif_m is not None else None
        dea_val = _safe_decimal(getattr(dea_m, "value", None)) if dea_m is not None else None
        hist_val = _safe_decimal(getattr(osc_m, "value", None)) if osc_m is not None else None

        hist_summary = QLabel(
            f"柱狀差 OSC：{_direction_prefix(hist_val)}{_fmt_num(hist_val, signed=True)}"
            if hist_val is not None
            else "柱狀差 OSC：未提供",
            macd_card,
        )
        hist_summary.setObjectName("stockResearchTechnicalMetricValue")
        hist_summary.setStyleSheet(
            f"color: {_direction_color(hist_val)}; font-weight: 700; border: none;"
        )
        macd_layout.addWidget(hist_summary)
        macd_layout.addWidget(_muted_label(f"快線 DIF (MACD)：{_fmt_num(dif_val, signed=True)}", macd_card))
        macd_layout.addWidget(_muted_label(f"慢線 DEA (Signal)：{_fmt_num(dea_val, signed=True)}", macd_card))
        macd_status = QLabel(f"{data_date} · {quality_text}", macd_card)
        macd_status.setObjectName("stockResearchTechnicalMetricStatus")
        macd_status.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt; border: none;")
        macd_layout.addStretch(1)
        macd_layout.addWidget(macd_status)
        grid.addWidget(macd_card, 0, 2)

        # 若有其他未歸類指標，附加精簡第 4 格，保留完整資訊不遺漏
        others = [m for m in indicators if str(getattr(m, "key", "") or "").lower() not in matched_keys]
        if others:
            extra_card = _styled_card("stockResearchTechnicalMetricCard", self)
            extra_layout = QVBoxLayout(extra_card)
            extra_layout.setContentsMargins(10, 8, 10, 8)
            extra_layout.setSpacing(3)
            extra_title = QLabel("其他技術欄位", extra_card)
            extra_title.setObjectName("stockResearchTechnicalMetricName")
            extra_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700; border: none;")
            extra_layout.addWidget(extra_title)
            lines = " ｜ ".join(f"{m.label or m.key}: {metric_text_fn(m)}" for m in others[:6])
            extra_val = QLabel(lines, extra_card)
            extra_val.setObjectName("stockResearchTechnicalMetricValue")
            extra_val.setWordWrap(True)
            extra_val.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; border: none;")
            extra_layout.addWidget(extra_val)
            grid.addWidget(extra_card, 1, 0, 1, 3)

        for col in range(3):
            grid.setColumnStretch(col, 1)


class FundamentalSummaryStrip(QWidget):
    """Tab 3 頂部三張基本面 KPI 卡（最新月營收、半年比較摘要、估值與資料口徑）。"""

    def __init__(
        self,
        *,
        latest_revenue: Any,
        revenue_text: str,
        revenue_ambiguous: bool,
        comparisons: Sequence[Any],
        valuations: Sequence[Any],
        comparison_value_fn: Callable[[Any, str], str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)

        # 卡 1: 最新月營收
        c1 = _styled_card("fundamentalSummaryRevenueCard", self)
        l1 = QVBoxLayout(c1)
        l1.setContentsMargins(10, 8, 10, 8)
        l1.setSpacing(3)
        period_str = getattr(latest_revenue, "period", "") or "未知期別"
        l1.addWidget(_muted_label(f"最新月營收（{period_str}）", c1))
        rev_val = QLabel("來源組別不唯一；保留未知" if revenue_ambiguous else revenue_text, c1)
        rev_val.setWordWrap(True)
        rev_val.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 13pt; font-weight: 700; border: none;")
        l1.addWidget(rev_val)
        ann = getattr(latest_revenue, "announced_date", "") or "缺公告日" if latest_revenue else "無資料列"
        l1.addWidget(_muted_label(f"公告日：{ann}｜只供目前研究", c1))
        row.addWidget(c1, 1)

        # 卡 2: 半年／季度財報比較
        c2 = _styled_card("fundamentalSummaryComparisonCard", self)
        l2 = QVBoxLayout(c2)
        l2.setContentsMargins(10, 8, 10, 8)
        l2.setSpacing(3)
        if comparisons:
            first = comparisons[0]
            l2.addWidget(_muted_label(f"財報比較（{first.current_period} vs {first.prior_period}）", c2))
            for item in comparisons[:3]:
                chg_dec = _safe_decimal(getattr(item, "change_value", None))
                chg_txt = comparison_value_fn(item.change_value, item.change_unit)
                line = QLabel(f"{item.label}：{_direction_prefix(chg_dec)}{chg_txt}", c2)
                line.setStyleSheet(f"color: {_direction_color(chg_dec)}; font-size: 9.5pt; font-weight: 700; border: none;")
                l2.addWidget(line)
        else:
            l2.addWidget(_muted_label("半年／季度財報比較", c2))
            empty_cmp = QLabel("目前來源未提供比較資料（不推算）", c2)
            empty_cmp.setWordWrap(True)
            empty_cmp.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 10pt; font-weight: 700; border: none;")
            l2.addWidget(empty_cmp)
        l2.addStretch(1)
        row.addWidget(c2, 1)

        # 卡 3: 估值與資料口徑
        c3 = _styled_card("fundamentalSummaryValuationCard", self)
        l3 = QVBoxLayout(c3)
        l3.setContentsMargins(10, 8, 10, 8)
        l3.setSpacing(3)
        l3.addWidget(_muted_label("估值與資料口徑狀態", c3))
        if valuations:
            deduped: list[str] = []
            seen_labels: set[str] = set()
            for v in valuations:
                lbl = str(getattr(v, "label", "") or getattr(v, "metric_name", "") or "").strip()
                if lbl in seen_labels:
                    continue
                seen_labels.add(lbl)
                vtxt = getattr(v, "value_text", "") or _fmt_num(_safe_decimal(getattr(v, "value", None)))
                deduped.append(f"{lbl}: {vtxt}")
            val_lbl = QLabel("\n".join(deduped[:3]), c3)
            val_lbl.setWordWrap(True)
            val_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 9pt; font-weight: 700; border: none;")
            l3.addWidget(val_lbl)
        else:
            val_lbl = QLabel("估值欄位：目前來源未提供（不補 0）", c3)
            val_lbl.setWordWrap(True)
            val_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9.5pt; font-weight: 700; border: none;")
            l3.addWidget(val_lbl)
        l3.addWidget(_muted_label("已核單位才顯示幣別；原始時間戳與版本收合於底部明細。", c3))
        l3.addStretch(1)
        row.addWidget(c3, 1)


class FundamentalPairedComparisonCard(QFrame):
    """Tab 3 中右欄：半年／季度財報核心項目視覺對照條。"""

    def __init__(
        self,
        comparisons: Sequence[Any],
        *,
        comparison_value_fn: Callable[[Any, str], str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("fundamentalPairedComparisonCard")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            f"QFrame#fundamentalPairedComparisonCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)
        first = comparisons[0]
        layout.addWidget(_section_title_label(f"財報核心對照（{first.current_period} vs {first.prior_period}）", self))

        for item in comparisons[:6]:
            cur_val = _safe_decimal(getattr(item, "current_value", None))
            pri_val = _safe_decimal(getattr(item, "prior_value", None))
            chg_dec = _safe_decimal(getattr(item, "change_value", None))
            row_box = QVBoxLayout()
            row_box.setSpacing(2)
            head = QHBoxLayout()
            head.addWidget(_muted_label(item.label, self), 1)
            cur_s = comparison_value_fn(item.current_value, item.value_unit)
            pri_s = comparison_value_fn(item.prior_value, item.value_unit)
            chg_s = comparison_value_fn(item.change_value, item.change_unit)
            head.addWidget(_muted_label(f"{cur_s} vs {pri_s}", self), 0)
            chg_lbl = QLabel(f"{_direction_prefix(chg_dec)}{chg_s}", self)
            chg_lbl.setStyleSheet(f"color: {_direction_color(chg_dec)}; font-size: 9pt; font-weight: 700; border: none;")
            head.addWidget(chg_lbl, 0)
            row_box.addLayout(head)

            if cur_val is not None and pri_val is not None and max(abs(cur_val), abs(pri_val)) > 0:
                peak = max(abs(cur_val), abs(pri_val))
                bar = QProgressBar(self)
                bar.setRange(0, 100)
                bar.setValue(int(min(Decimal("100"), (abs(cur_val) / peak) * Decimal("100"))))
                bar.setTextVisible(False)
                bar.setFixedHeight(7)
                bar.setStyleSheet(
                    f"QProgressBar {{ background: {MIDNIGHT_ANALYST.surface_3}; border: none; border-radius: 3px; }}"
                    f"QProgressBar::chunk {{ background: {MIDNIGHT_ANALYST.accent}; border-radius: 3px; }}"
                )
                row_box.addWidget(bar)
            layout.addLayout(row_box)
        layout.addStretch(1)


class FlowsVisualDashboard(QWidget):
    """Tab 4 首屏 2×2 視覺化籌碼儀表板（保留原有 stockResearchFacet_* 識別與看明細入口）。"""

    def __init__(
        self,
        *,
        institutional: Sequence[Any],
        credit: Sequence[Any],
        shareholding: Sequence[Any],
        flows: Sequence[Any],
        events: Sequence[Any],
        metric_text_fn: Callable[[Any], str],
        daily_status_fn: Callable[[str], str],
        opener: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)

        # 左上：三大法人買賣超分歧條
        inst_card = _styled_card("stockResearchFacet_法人", self)
        inst_layout = QVBoxLayout(inst_card)
        inst_layout.setContentsMargins(10, 8, 10, 8)
        inst_layout.setSpacing(4)
        inst_head = QHBoxLayout()
        inst_date = (institutional[0].data_as_of or "未知") if institutional else "未知"
        inst_state = daily_status_fn(institutional[0].quality) if institutional else "缺件"
        inst_head.addWidget(_section_title_label(f"三大法人買賣超（{inst_date} · {inst_state}）", inst_card), 1)
        inst_btn = QPushButton("看明細", inst_card)
        inst_btn.clicked.connect(opener)
        inst_head.addWidget(inst_btn, 0)
        inst_layout.addLayout(inst_head)

        inst_net_keys = ("foreign_investor_net", "investment_trust_net", "dealer_net")
        inst_items = [m for m in institutional if getattr(m, "key", "") in inst_net_keys]
        if not inst_items:
            inst_items = list(institutional[:3])
        if inst_items:
            vals = [_safe_decimal(getattr(m, "value", None)) for m in inst_items]
            max_abs = max((abs(v) for v in vals if v is not None), default=Decimal("1"))
            for m, v in zip(inst_items, vals):
                inst_layout.addWidget(_DivergingBarRow(m.label, v, max_abs, m.unit or "", inst_card))
        else:
            inst_layout.addWidget(_muted_label("目前沒有三大法人資料（不補 0）。", inst_card))
        inst_summary = QLabel(
            "；".join(f"{m.label}: {metric_text_fn(m)}" for m in inst_items) if inst_items else "目前缺件",
            inst_card,
        )
        inst_summary.setObjectName("stockResearchFacetSummary_法人")
        inst_summary.setWordWrap(True)
        inst_summary.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt; border: none;")
        inst_layout.addStretch(1)
        inst_layout.addWidget(inst_summary)
        grid.addWidget(inst_card, 0, 0)

        # 右上：信用交易融資融券
        cred_card = _styled_card("stockResearchFacet_信用", self)
        cred_layout = QVBoxLayout(cred_card)
        cred_layout.setContentsMargins(10, 8, 10, 8)
        cred_layout.setSpacing(4)
        cred_head = QHBoxLayout()
        cred_date = (credit[0].data_as_of or "未知") if credit else "未知"
        cred_state = daily_status_fn(credit[0].quality) if credit else "缺件"
        cred_head.addWidget(_section_title_label(f"信用交易融資融券（{cred_date} · {cred_state}）", cred_card), 1)
        cred_btn = QPushButton("看明細", cred_card)
        cred_btn.clicked.connect(opener)
        cred_head.addWidget(cred_btn, 0)
        cred_layout.addLayout(cred_head)
        cred_items = [m for m in credit if getattr(m, "key", "") in ("margin_balance", "short_balance")] or list(credit[:2])
        if cred_items:
            pair_row = QHBoxLayout()
            pair_row.setSpacing(6)
            for m in cred_items[:2]:
                sub = _styled_card("stockResearchCreditSubCard", cred_card, surface=MIDNIGHT_ANALYST.surface_1)
                sl = QVBoxLayout(sub)
                sl.setContentsMargins(8, 6, 8, 6)
                sl.addWidget(_muted_label(m.label, sub))
                vl = QLabel(metric_text_fn(m), sub)
                vl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11pt; font-weight: 700; border: none;")
                sl.addWidget(vl)
                pair_row.addWidget(sub, 1)
            cred_layout.addLayout(pair_row)
        else:
            cred_layout.addWidget(_muted_label("目前沒有信用交易資料（不補 0）。", cred_card))
        cred_summary = QLabel(
            "；".join(f"{m.label}: {metric_text_fn(m)}" for m in cred_items) if cred_items else "目前缺件",
            cred_card,
        )
        cred_summary.setObjectName("stockResearchFacetSummary_信用")
        cred_summary.setWordWrap(True)
        cred_summary.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt; border: none;")
        cred_layout.addStretch(1)
        cred_layout.addWidget(cred_summary)
        grid.addWidget(cred_card, 0, 1)

        # 左下：集保股權分散
        tdcc_card = _styled_card("stockResearchFacet_集保", self)
        tdcc_layout = QVBoxLayout(tdcc_card)
        tdcc_layout.setContentsMargins(10, 8, 10, 8)
        tdcc_layout.setSpacing(4)
        tdcc_head = QHBoxLayout()
        tdcc_date = (shareholding[0].data_as_of or "未知") if shareholding else "未知"
        tdcc_state = daily_status_fn(shareholding[0].quality) if shareholding else "缺件"
        tdcc_head.addWidget(_section_title_label(f"集保股權分散（{tdcc_date} · {tdcc_state}）", tdcc_card), 1)
        tdcc_btn = QPushButton("看 15 級距原表", tdcc_card)
        tdcc_btn.clicked.connect(opener)
        tdcc_head.addWidget(tdcc_btn, 0)
        tdcc_layout.addLayout(tdcc_head)
        by_k = {getattr(m, "key", ""): m for m in shareholding}
        large_m = by_k.get("large_holder_ratio_bp")
        retail_m = by_k.get("retail_holder_ratio_bp")
        large_pct = (_safe_decimal(large_m.value) / Decimal("100")) if large_m and _safe_decimal(large_m.value) is not None else None
        retail_pct = (_safe_decimal(retail_m.value) / Decimal("100")) if retail_m and _safe_decimal(retail_m.value) is not None else None
        if large_pct is not None or retail_pct is not None:
            tdcc_layout.addWidget(_StackedOwnershipBar(large_pct, retail_pct, tdcc_card))
        tdcc_summary_parts = [
            f"{m.label}: {metric_text_fn(m)}"
            for m in shareholding
            if getattr(m, "key", "") in ("large_holder_ratio_bp", "retail_holder_ratio_bp", "dispersion_index_bp")
        ]
        tdcc_text = " ｜ ".join(tdcc_summary_parts) if tdcc_summary_parts else ("級距原表可查" if shareholding else "目前缺件（不補 0）")
        tdcc_summary = QLabel(tdcc_text, tdcc_card)
        tdcc_summary.setObjectName("stockResearchFacetSummary_集保")
        tdcc_summary.setWordWrap(True)
        tdcc_summary.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; border: none;")
        tdcc_layout.addStretch(1)
        tdcc_layout.addWidget(tdcc_summary)
        grid.addWidget(tdcc_card, 1, 0)

        # 右下：主力分點與產業／官方事件
        branch_card = _styled_card("stockResearchFacet_分點", self)
        branch_layout = QVBoxLayout(branch_card)
        branch_layout.setContentsMargins(10, 8, 10, 8)
        branch_layout.setSpacing(4)
        branch_head = QHBoxLayout()
        branch_date = (flows[0].data_date or "未知") if flows else "未知"
        branch_head.addWidget(_section_title_label(f"主力分點與事件（{branch_date}）", branch_card), 1)
        branch_btn = QPushButton("看明細", branch_card)
        branch_btn.clicked.connect(opener)
        branch_head.addWidget(branch_btn, 0)
        branch_layout.addLayout(branch_head)
        branch_text = f"分點紀錄：原順序 {len(flows)} 列" if flows else "分點紀錄：目前無可用分點資料（不補 0）"
        branch_summary = QLabel(branch_text, branch_card)
        branch_summary.setObjectName("stockResearchFacetSummary_分點")
        branch_summary.setWordWrap(True)
        branch_summary.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; border: none;")
        branch_layout.addWidget(branch_summary)
        if events:
            for ev in events[:2]:
                ev_line = QLabel(
                    f"• {getattr(ev, 'event_date', '') or '日期未知'}｜{getattr(ev, 'title', '') or getattr(ev, 'event_type', '')}",
                    branch_card,
                )
                ev_line.setWordWrap(True)
                ev_line.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 8.5pt; border: none;")
                branch_layout.addWidget(ev_line)
        else:
            branch_layout.addWidget(_muted_label("事件證據：目前無近期事件列。", branch_card))
        branch_layout.addStretch(1)
        grid.addWidget(branch_card, 1, 1)

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
