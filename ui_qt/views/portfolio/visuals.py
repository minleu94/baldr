"""PortfolioView 視覺元件、Paper 淨值對照圖與壓測持倉表格模型。"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from PySide6.QtCore import QModelIndex, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from ui_qt.models.pandas_table_model import PandasTableModel
from ui_qt.theme import MIDNIGHT_ANALYST

_STRESS_QUOTE_DETAIL_COLUMN = "_stress_quote_detail"

class _StressPositionsTableModel(PandasTableModel):
    """Stress 報價摘要維持窄欄，完整同次來源資訊隨列排序。"""

    def data(
        self, index: QModelIndex, role: int = Qt.DisplayRole
    ) -> Any:
        visible_columns = self.getVisibleColumns()
        if (
            index.isValid()
            and 0 <= index.column() < len(visible_columns)
            and visible_columns[index.column()] == "報價來源"
            and role == Qt.ToolTipRole
            and 0 <= index.row() < len(self._dataframe)
            and _STRESS_QUOTE_DETAIL_COLUMN in self._dataframe.columns
        ):
            return str(
                self._dataframe.iloc[index.row()][_STRESS_QUOTE_DETAIL_COLUMN]
            )
        return super().data(index, role)


class GradientCard(QFrame):
    """統一 Midnight Analyst 語意色與頂部強調線的 KPI 資訊卡片"""

    def __init__(self, title: str, value: str, gradient_style: str, parent=None):
        super().__init__(parent)
        self.setObjectName("portfolioMetricCard")
        self.setFrameShape(QFrame.StyledPanel)
        self.setFrameShadow(QFrame.Raised)
        self.setMinimumHeight(86)
        self._base_gradient = gradient_style
        self._accent_color = MIDNIGHT_ANALYST.accent
        self._apply_card_style(self._accent_color)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 12, 15, 12)
        layout.setSpacing(4)

        # 標題
        self.title_label = QLabel(title)
        title_font = QFont(MIDNIGHT_ANALYST.font_family, 9)
        title_font.setBold(True)
        self.title_label.setFont(title_font)
        self.title_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; border: none;")
        layout.addWidget(self.title_label)

        # 數值
        self.value_label = QLabel(value)
        value_font = QFont(MIDNIGHT_ANALYST.mono_family, 18)
        value_font.setBold(True)
        self.value_label.setFont(value_font)
        self.value_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; border: none;")
        layout.addWidget(self.value_label)

    def _apply_card_style(self, accent_color: str) -> None:
        self.setStyleSheet(f"""
            QFrame#portfolioMetricCard {{
                background: {MIDNIGHT_ANALYST.surface_2};
                border-radius: {MIDNIGHT_ANALYST.radius_panel}px;
                border: 1px solid {MIDNIGHT_ANALYST.border};
            }}
        """)

    def set_tone(self, accent_color: str, value_color: str | None = None) -> None:
        self._accent_color = accent_color
        self._apply_card_style(accent_color)
        if value_color is not None:
            self.value_label.setStyleSheet(f"color: {value_color}; border: none;")

    def update_value(self, new_value: str):
        self.value_label.setText(new_value)


class _PaperNavComparisonWidget(QFrame):
    """以真實既有 Paper snapshot 與 Equal Weight benchmark 繪製相對報酬對照圖。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("paperNavComparisonWidget")
        self.setMinimumHeight(138)
        self.setMaximumHeight(180)
        self.setStyleSheet(
            f"QFrame#paperNavComparisonWidget {{ background-color: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        self._paper_pct: list[tuple[str, Decimal]] = []
        self._bench_pct: list[tuple[str, Decimal]] = []
        self._empty_reason = "尚未讀取 Paper snapshot 與 Equal Weight 基準序列；缺件不推算、不補零。"

    def set_series(
        self,
        paper_series: list[tuple[str, Decimal]],
        bench_series: list[tuple[str, Decimal]],
        *,
        empty_reason: str = "",
    ) -> None:
        paper_by_date = dict(paper_series)
        bench_by_date = dict(bench_series)
        common_dates = sorted(paper_by_date.keys() & bench_by_date.keys())
        paper_series = [(day, paper_by_date[day]) for day in common_dates]
        bench_series = [(day, bench_by_date[day]) for day in common_dates]
        def _to_pct(raw: list[tuple[str, Decimal]]) -> list[tuple[str, Decimal]]:
            if len(raw) < 2:
                return []
            base = raw[0][1]
            if base <= Decimal("0"):
                return []
            return [
                (d, ((v - base) / base * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                for d, v in raw
            ]

        self._paper_pct = _to_pct(paper_series)
        self._bench_pct = _to_pct(bench_series)
        if not self._paper_pct or not self._bench_pct:
            self._paper_pct = []
            self._bench_pct = []
            self._empty_reason = empty_reason or (
                f"可對齊的共同日期不足或起始值無效（共同 {len(common_dates)} 日）；缺件不推算、不補零。"
            )
        else:
            self._empty_reason = ""
        self.update()

    @property
    def unavailable_reason(self) -> str:
        return self._empty_reason

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect().adjusted(10, 8, -10, -8)

        painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
        title_font = QFont(painter.font())
        title_font.setPointSize(9)
        title_font.setBold(True)
        painter.setFont(title_font)
        chart_title = "淨值變化（同起點 %，未調整資金流）"
        painter.drawText(rect.x(), rect.y() + 12, chart_title)

        if not self._paper_pct and not self._bench_pct:
            body_font = QFont(painter.font())
            body_font.setPointSize(9)
            body_font.setBold(False)
            painter.setFont(body_font)
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
            painter.drawText(
                QRectF(rect.x(), rect.y() + 24, rect.width(), max(32, rect.height() - 28)),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap,
                self._empty_reason,
            )
            return

        # 統一對齊日期軸，只在繪圖邊界轉為 float。
        all_dates = sorted({d for d, _ in self._paper_pct} | {d for d, _ in self._bench_pct})
        if len(all_dates) < 2:
            return
        date_to_idx = {d: i for i, d in enumerate(all_dates)}
        all_vals = [float(v) for _, v in self._paper_pct] + [float(v) for _, v in self._bench_pct] + [0.0]
        v_min = min(all_vals)
        v_max = max(all_vals)
        if abs(v_max - v_min) < 1e-6:
            v_min -= 1.0
            v_max += 1.0

        legend_text = f"Paper {self._paper_pct[-1][1]:+}% ｜ 等權 {self._bench_pct[-1][1]:+}%"
        split_legend = (
            painter.fontMetrics().horizontalAdvance(chart_title + legend_text) + 18 > rect.width()
        )
        title_space = 42 if split_legend else 26
        plot = QRectF(
            rect.x() + 46, rect.y() + title_space,
            max(40.0, rect.width() - 56), max(40.0, rect.height() - title_space - 22),
        )

        def _xy(date_str: str, val_dec: Decimal) -> tuple[float, float]:
            idx = date_to_idx[date_str]
            x = plot.left() + (idx / max(1, len(all_dates) - 1)) * plot.width()
            ratio = (float(val_dec) - v_min) / (v_max - v_min)
            y = plot.bottom() - ratio * plot.height()
            return x, y

        # 0% 基準虛線
        zero_ratio = (0.0 - v_min) / (v_max - v_min)
        zero_y = plot.bottom() - zero_ratio * plot.height()
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.PenStyle.DashLine))
        painter.drawLine(int(plot.left()), int(zero_y), int(plot.right()), int(zero_y))

        # 軸刻度與起訖日期
        small_font = QFont(painter.font())
        small_font.setPointSize(8)
        small_font.setBold(False)
        painter.setFont(small_font)
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
        painter.drawText(rect.x(), int(plot.top() + 8), f"{v_max:+.1f}%")
        painter.drawText(rect.x(), int(plot.bottom()), f"{v_min:+.1f}%")
        painter.drawText(int(plot.left()), int(rect.bottom() - 2), all_dates[0])
        painter.drawText(int(max(plot.left() + 80, plot.right() - 72)), int(rect.bottom() - 2), all_dates[-1])

        def _draw_series(
            series: list[tuple[str, Decimal]], color_hex: str, style: Qt.PenStyle,
        ) -> None:
            if len(series) < 2:
                return
            path = QPainterPath()
            for idx, (d_str, val_dec) in enumerate(series):
                px, py = _xy(d_str, val_dec)
                if idx == 0:
                    path.moveTo(px, py)
                else:
                    path.lineTo(px, py)
            painter.setPen(QPen(QColor(color_hex), 2.0, style))
            painter.drawPath(path)

        _draw_series(self._bench_pct, "#F59E0B", Qt.PenStyle.DashLine)
        _draw_series(self._paper_pct, "#38BDF8", Qt.PenStyle.SolidLine)

        # 右上角實數圖例
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
        painter.drawText(
            QRectF(rect.x(), rect.y() + (16 if split_legend else 0), rect.width(), 18),
            (Qt.AlignLeft if split_legend else Qt.AlignRight) | Qt.AlignVCenter,
            legend_text,
        )


class _StressHistorySummaryLabel(QLabel):
    """在捲動容器內保留摘要換行後所需的高度。"""

    def setText(self, text: str) -> None:  # noqa: N802 - Qt override
        super().setText(text)
        self._sync_height()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._sync_height()

    def _sync_height(self) -> None:
        if self.width() > 0:
            height = self.heightForWidth(self.width())
            if height >= 0 and height != self.minimumHeight():
                self.setMinimumHeight(height)
