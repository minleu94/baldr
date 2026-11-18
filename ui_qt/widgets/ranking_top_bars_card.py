"""共用的前五名強弱勢視覺橫條排行榜預覽卡片。"""

from __future__ import annotations

from typing import Any, Callable
import math

import pandas as pd
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST


def _parse_numeric(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip().replace(",", "").replace("%", "").replace("+", "")
    if not text or text in {"-", "—", "nan", "None", "未知", "N/A"}:
        return None
    try:
        num = float(text)
    except ValueError:
        return None
    return num if math.isfinite(num) else None


def _field_text(value: Any) -> str:
    return str(value).strip() if pd.notna(value) else ""


class RankingTopBarsPreviewCard(QFrame):
    """在明細表上方展示前 5 名強／弱勢水平比例條；不虛構缺值或排程。"""

    rowActivated = Signal(int)

    def __init__(
        self,
        *,
        title: str,
        direction: str,
        entity_kind: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._direction = direction
        self._entity_kind = entity_kind
        self.setObjectName("rankingTopBarsPreviewCard")
        self.setStyleSheet(
            f"QFrame#rankingTopBarsPreviewCard {{"
            f" background-color: {MIDNIGHT_ANALYST.surface_2};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
            "}"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 10)
        root.setSpacing(6)

        header = QHBoxLayout()
        header.setSpacing(8)
        self.title_label = QLabel(title, self)
        self.title_label.setObjectName("rankingTopBarsTitle")
        self.title_label.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};"
        )
        header.addWidget(self.title_label)

        self.meta_badge = QLabel("尚未載入", self)
        self.meta_badge.setObjectName("rankingTopBarsMetaBadge")
        self.meta_badge.setStyleSheet(
            f"font-size: 11px; padding: 2px 8px; border-radius: 4px;"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" background-color: {MIDNIGHT_ANALYST.surface_1};"
            f" color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        header.addWidget(self.meta_badge)
        header.addStretch(1)
        root.addLayout(header)

        self.empty_label = QLabel(
            "尚未載入排行榜 — 請選擇時間範圍並點擊「載入數據」讀取本機資料。",
            self,
        )
        self.empty_label.setObjectName("rankingTopBarsEmptyLabel")
        self.empty_label.setWordWrap(True)
        self.empty_label.setStyleSheet(
            f"font-size: 12px; color: {MIDNIGHT_ANALYST.text_secondary}; padding: 6px 2px;"
        )
        root.addWidget(self.empty_label)

        self._rows_container = QWidget(self)
        self._rows_layout = QVBoxLayout(self._rows_container)
        self._rows_layout.setContentsMargins(0, 0, 0, 0)
        self._rows_layout.setSpacing(5)
        self._row_widgets: list[dict[str, Any]] = []

        bar_color = (
            MIDNIGHT_ANALYST.market_up
            if direction == "strong"
            else MIDNIGHT_ANALYST.market_down
        )
        for rank_idx in range(5):
            row_widget = QWidget(self._rows_container)
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(8)

            rank_lbl = QLabel(f"#{rank_idx + 1}", row_widget)
            rank_lbl.setFixedWidth(26)
            rank_lbl.setStyleSheet(
                f"font-size: 11px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_muted};"
            )
            name_lbl = QLabel("", row_widget)
            name_lbl.setMinimumWidth(140)
            name_lbl.setMaximumWidth(220)
            name_lbl.setStyleSheet(
                f"font-size: 12px; font-weight: 600; color: {MIDNIGHT_ANALYST.text_primary};"
            )
            bar = QProgressBar(row_widget)
            bar.setTextVisible(False)
            bar.setFixedHeight(12)
            bar.setRange(0, 1000)
            bar.setValue(0)
            bar.setStyleSheet(
                f"QProgressBar {{ border: 1px solid {MIDNIGHT_ANALYST.border};"
                f" border-radius: 3px; background-color: {MIDNIGHT_ANALYST.surface_1}; }}"
                f"QProgressBar::chunk {{ background-color: {bar_color}; border-radius: 2px; }}"
            )
            pct_lbl = QLabel("", row_widget)
            pct_lbl.setMinimumWidth(84)
            pct_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            pct_lbl.setStyleSheet(
                f"font-size: 12px; font-weight: bold; color: {bar_color};"
            )
            score_lbl = QLabel("", row_widget)
            score_lbl.setMinimumWidth(88)
            score_lbl.setStyleSheet(
                f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_secondary};"
            )
            row_layout.addWidget(rank_lbl)
            row_layout.addWidget(name_lbl)
            row_layout.addWidget(bar, 1)
            row_layout.addWidget(pct_lbl)
            row_layout.addWidget(score_lbl)
            row_widget.hide()
            self._rows_layout.addWidget(row_widget)
            self._row_widgets.append(
                {
                    "row": row_widget,
                    "rank": rank_lbl,
                    "name": name_lbl,
                    "bar": bar,
                    "pct": pct_lbl,
                    "score": score_lbl,
                }
            )
        self._rows_container.hide()
        root.addWidget(self._rows_container)

    def set_empty(self, message: str = "") -> None:
        self._rows_container.hide()
        for entry in self._row_widgets:
            entry["row"].hide()
        self.meta_badge.setText("尚未載入")
        self.empty_label.setText(
            message
            or "尚未載入排行榜 — 請選擇時間範圍並點擊「載入數據」讀取本機資料。"
        )
        self.empty_label.show()

    _PCT_COLUMNS = (
        "漲幅%",
        "跌幅%",
        "漲跌幅%",
        "漲跌%",
        "5日漲幅%",
        "20日漲幅%",
        "5日跌幅%",
        "20日跌幅%",
        "5日超額%",
        "20日超額%",
        "原漲幅%",
    )

    def watch_table_model(
        self,
        model: Any,
        on_changed: Callable[[], None],
        *,
        is_current: Callable[[], bool],
    ) -> None:
        """在目前表格模型排序或結構改變時同步更新預覽。"""

        if model is None or not hasattr(model, "layoutChanged"):
            return
        model.layoutChanged.connect(
            lambda *_args: on_changed() if is_current() else None
        )

    def sync_from_table_model(
        self,
        model: Any,
        *,
        unit_label: str = "筆",
        empty_message: str | None = None,
        empty_badge: str = "已載入空清單",
    ) -> None:
        """依目前表格模型的可見排序列更新前五列預覽。"""

        if model is None or not hasattr(model, "getDataFrame"):
            self.set_empty(empty_message)
            return
        frame = model.getDataFrame()
        if frame is None or frame.empty:
            self.set_empty(empty_message or f"目前清單沒有可顯示的資料。")
            self.meta_badge.setText(empty_badge)
            return
        preferred_pct_col: str | None = None
        sort_col = getattr(model, "_sort_column", -1)
        visible_cols = getattr(model, "_visible_columns", ())
        if isinstance(sort_col, int) and 0 <= sort_col < len(visible_cols):
            candidate = str(visible_cols[sort_col])
            if candidate in self._PCT_COLUMNS:
                preferred_pct_col = candidate
        scope_note = f"目前清單前 {min(5, len(frame))} 列／共 {len(frame)} {unit_label}"
        self.update_from_dataframe(
            frame,
            scope_note=scope_note,
            preferred_pct_col=preferred_pct_col,
        )

    def update_from_dataframe(
        self,
        df: pd.DataFrame | None,
        *,
        scope_note: str = "",
        preferred_pct_col: str | None = None,
    ) -> None:
        if df is None or df.empty:
            self.set_empty("已查詢，但目前條件下沒有可繪製的前 5 名資料。")
            return
        if "排名" in df.columns and _field_text(df.iloc[0].get("排名")) == "-":
            self.set_empty()
            return

        top_df = df.head(5)
        if preferred_pct_col and preferred_pct_col in top_df.columns:
            pct_col = preferred_pct_col
        else:
            pct_col = next((c for c in self._PCT_COLUMNS if c in top_df.columns), None)
        score_col = next(
            (c for c in ("評分", "5日超額%", "20日超額%", "相對大盤bp", "超額bp", "收盤價", "收盤指數") if c in top_df.columns),
            None,
        )
        raw_vals = [
            abs(v)
            for v in (
                _parse_numeric(top_df.iloc[idx].get(pct_col))
                if pct_col
                else None
                for idx in range(len(top_df))
            )
            if v is not None
        ]
        max_abs = max(raw_vals) if raw_vals else 0.0

        metric_note = pct_col or "漲跌欄位未提供"
        self.meta_badge.setText(
            f"{scope_note}｜{metric_note}" if scope_note
            else f"前 {len(top_df)} 名／共 {len(df)} 筆｜{metric_note}"
        )
        self.meta_badge.setToolTip("長條長度以本組前五列的最大絕對值為比例基準；不代表全市場排名或共同尺度。")
        self.empty_label.hide()
        self._rows_container.show()

        for idx, slot in enumerate(self._row_widgets):
            if idx >= len(top_df):
                slot["row"].hide()
                continue
            series = top_df.iloc[idx]
            rank_val = next((value for key in ("排名", "原排名", "原始名次")
                             if (value := _field_text(series.get(key))) not in {"", "-"}), "")
            if self._entity_kind == "stock":
                code = _field_text(series.get("證券代號"))
                name = _field_text(series.get("證券名稱"))
                label = f"{code} {name}".strip() or "未知標的"
            else:
                label = str(
                    _field_text(series.get("指數名稱"))
                    or _field_text(series.get("產業名稱"))
                    or _field_text(series.get("產業"))
                    or "未知產業"
                ).strip()
            slot["rank"].setText(f"#{rank_val}" if rank_val else "—")
            slot["name"].setText(label)

            pct_num = _parse_numeric(series.get(pct_col)) if pct_col else None
            if pct_num is not None:
                # 只有明示「跌幅」的欄位代表正數跌幅；其他欄位保留原符號。
                signed = -abs(pct_num) if pct_col and "跌幅" in pct_col else pct_num
                color = (MIDNIGHT_ANALYST.market_up if signed > 0 else
                         MIDNIGHT_ANALYST.market_down if signed < 0 else MIDNIGHT_ANALYST.text_secondary)
                arrow = "▲ " if signed > 0 else "▼ " if signed < 0 else ""
                pct_text = f"{arrow}{signed:+.2f}%"
                slot["pct"].setStyleSheet(f"font-size: 12px; font-weight: bold; color: {color};")
                slot["bar"].setStyleSheet(
                    f"QProgressBar {{ border: 1px solid {MIDNIGHT_ANALYST.border};"
                    f" border-radius: 3px; background-color: {MIDNIGHT_ANALYST.surface_1}; }}"
                    f"QProgressBar::chunk {{ background-color: {color}; border-radius: 2px; }}"
                )
                ratio = min(1000, max(0, round(abs(pct_num) / max_abs * 1000))) if max_abs > 0 else 0
                slot["bar"].setValue(ratio)
            else:
                pct_text = "未知"
                slot["pct"].setStyleSheet(f"font-size: 12px; color: {MIDNIGHT_ANALYST.text_secondary};")
                slot["bar"].setValue(0)
            slot["pct"].setText(pct_text)

            if score_col and score_col in series.index:
                raw_score = series.get(score_col)
                sval = str(raw_score).strip() if pd.notna(raw_score) else ""
                slot["score"].setText(f"{score_col} {sval}" if sval and sval != "-" else f"{score_col} 未知")
            else:
                slot["score"].setText("")
            slot["row"].show()
