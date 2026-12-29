"""產業題材視圖的純格式化、色彩與比例條／幾何切分輔助函式（無 View 狀態依賴）。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QSizePolicy, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST


def clear_widget_layout(layout: Any) -> None:
    """遞迴移除並排程釋放 layout 內所有子 widget 與子 layout。"""
    while layout.count():
        item = layout.takeAt(0)
        if item is None:
            continue
        sub_layout = item.layout()
        widget = item.widget()
        del item
        if sub_layout is not None:
            clear_widget_layout(sub_layout)
            sub_layout.setParent(None)
            sub_layout.deleteLater()
        elif widget is not None:
            widget.setEnabled(False)
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()


def style_secondary_toggle_button(button: QPushButton) -> None:
    """將次要展開按鈕改為緊湊左對齊輕量膠囊，避免滿寬厚重長條切割版面。"""
    button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    button.setStyleSheet(
        f"QPushButton {{ text-align: left; background: transparent; "
        f"color: {MIDNIGHT_ANALYST.text_secondary}; border: 1px solid {MIDNIGHT_ANALYST.border}; "
        "border-radius: 13px; padding: 4px 12px; font-size: 11.5px; font-weight: 600; } "
        f"QPushButton:hover {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"color: {MIDNIGHT_ANALYST.text_primary}; border-color: {MIDNIGHT_ANALYST.accent}; }} "
        f"QPushButton:checked {{ background: {MIDNIGHT_ANALYST.surface_3}; "
        f"color: {MIDNIGHT_ANALYST.text_primary}; border-color: {MIDNIGHT_ANALYST.accent}; }}"
    )


def create_proportional_bar(
    numerator: int,
    denominator: int,
    fill_color: str,
    *,
    height: int = 6,
    parent: QWidget,
) -> QFrame:
    """建立單向比例條。"""
    bar = QFrame(parent)
    bar.setFixedHeight(height)
    bar.setMinimumWidth(0)
    bar.setStyleSheet(
        f"background-color: {MIDNIGHT_ANALYST.surface_3}; border: none; border-radius: {max(2, height // 2)}px;"
    )
    layout = QHBoxLayout(bar)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    pct = 0 if denominator <= 0 else min(100, max(0, round((numerator * 100) / denominator)))
    if pct > 0:
        fill = QFrame(bar)
        fill.setStyleSheet(
            f"background-color: {fill_color}; border: none; border-radius: {max(2, height // 2)}px;"
        )
        layout.addWidget(fill, pct)
    if pct < 100:
        spacer = QFrame(bar)
        spacer.setStyleSheet("background: transparent; border: none;")
        layout.addWidget(spacer, 100 - pct)
    return bar


def create_bidirectional_bar(
    signed_pct: int,
    fill_color: str,
    *,
    height: int = 7,
    parent: QWidget,
) -> QFrame:
    """中線為零的雙向長條（正值向右延伸、負值向左延伸）。"""
    bar = QFrame(parent)
    bar.setFixedHeight(height)
    bar.setMinimumWidth(0)
    bar.setStyleSheet(
        f"background-color: {MIDNIGHT_ANALYST.surface_3}; border: none; border-radius: 3px;"
    )
    layout = QHBoxLayout(bar)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    clamped = max(-100, min(100, int(signed_pct)))
    left_fill = abs(clamped) if clamped < 0 else 0
    if 100 - left_fill > 0:
        left_empty = QFrame(bar)
        left_empty.setStyleSheet("background: transparent; border: none;")
        layout.addWidget(left_empty, 100 - left_fill)
    if left_fill > 0:
        left_bar = QFrame(bar)
        left_bar.setStyleSheet(f"background-color: {fill_color}; border: none; border-radius: 2px;")
        layout.addWidget(left_bar, left_fill)
    axis = QFrame(bar)
    axis.setFixedWidth(2)
    axis.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.border}; border: none;")
    layout.addWidget(axis, 0)
    right_fill = clamped if clamped > 0 else 0
    if right_fill > 0:
        right_bar = QFrame(bar)
        right_bar.setStyleSheet(f"background-color: {fill_color}; border: none; border-radius: 2px;")
        layout.addWidget(right_bar, right_fill)
    if 100 - right_fill > 0:
        right_empty = QFrame(bar)
        right_empty.setStyleSheet("background: transparent; border: none;")
        layout.addWidget(right_empty, 100 - right_fill)
    return bar


def create_stacked_bar(
    segments: tuple[tuple[int, str], ...],
    *,
    height: int = 7,
    parent: QWidget,
) -> QFrame:
    """建立多段堆疊比例條。"""
    bar = QFrame(parent)
    bar.setFixedHeight(height)
    bar.setMinimumWidth(0)
    bar.setStyleSheet(
        f"background-color: {MIDNIGHT_ANALYST.surface_3}; border: none; border-radius: 3px;"
    )
    layout = QHBoxLayout(bar)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(1)
    if sum(max(0, c) for c, _ in segments) <= 0:
        return bar
    for count, color in segments:
        if count <= 0:
            continue
        seg = QFrame(bar)
        seg.setStyleSheet(f"background-color: {color}; border: none; border-radius: 2px;")
        layout.addWidget(seg, count)
    return bar


def create_chain_mini_breadth_bar(
    up: int, down: int, flat: int, unknown: int, *, parent: QWidget
) -> QFrame:
    """產業鏈內各題材漲跌／未知家數比例條（紅漲綠跌，未知單獨灰色顯示）。"""
    bar = QFrame(parent)
    bar.setFixedHeight(7)
    bar.setMinimumWidth(0)
    bar_layout = QHBoxLayout(bar)
    bar_layout.setContentsMargins(0, 0, 0, 0)
    bar_layout.setSpacing(1)
    counts = (max(0, up), max(0, down), max(0, flat), max(0, unknown))
    colors = (
        MIDNIGHT_ANALYST.market_up,
        MIDNIGHT_ANALYST.market_down,
        MIDNIGHT_ANALYST.text_muted,
        MIDNIGHT_ANALYST.border,
    )
    if sum(counts) <= 0:
        empty_seg = QFrame(bar)
        empty_seg.setStyleSheet(
            f"background-color: {MIDNIGHT_ANALYST.surface_3}; border: none; border-radius: 3px;"
        )
        bar_layout.addWidget(empty_seg, 1)
        return bar
    for count, color in zip(counts, colors):
        if count <= 0:
            continue
        seg = QFrame(bar)
        seg.setStyleSheet(f"background-color: {color}; border: none; border-radius: 2px;")
        bar_layout.addWidget(seg, count)
    return bar


def heatmap_tile_colors(val: Decimal | None) -> tuple[str, str, str]:
    """依真實 Decimal 漲跌幅回傳 (背景色, 邊框色, 數值文字色)。"""
    if val is None or not val.is_finite():
        return (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.text_muted)
    if val >= Decimal("1.5"):
        return ("rgba(239, 83, 80, 0.24)", "rgba(239, 83, 80, 0.62)", MIDNIGHT_ANALYST.market_up)
    if val > Decimal("0"):
        return ("rgba(239, 83, 80, 0.12)", "rgba(239, 83, 80, 0.36)", MIDNIGHT_ANALYST.market_up)
    if val <= Decimal("-1.5"):
        return ("rgba(38, 166, 154, 0.22)", "rgba(38, 166, 154, 0.58)", MIDNIGHT_ANALYST.market_down)
    if val < Decimal("0"):
        return ("rgba(38, 166, 154, 0.11)", "rgba(38, 166, 154, 0.34)", MIDNIGHT_ANALYST.market_down)
    return (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.market_flat)


def heatmap_turnover_colors(val: Decimal | None, max_val: Decimal) -> tuple[str, str, str]:
    """依成交金額相對當期最高值比例給藍階色溫（使用 Decimal，不假設全市場占比）。"""
    if val is None or not val.is_finite() or max_val <= Decimal(0):
        return (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.text_muted)
    ratio = val / max_val
    if ratio >= Decimal("0.6"):
        return ("rgba(56, 189, 248, 0.24)", "rgba(56, 189, 248, 0.62)", MIDNIGHT_ANALYST.accent)
    if ratio >= Decimal("0.25"):
        return ("rgba(56, 189, 248, 0.13)", "rgba(56, 189, 248, 0.36)", MIDNIGHT_ANALYST.text_primary)
    return (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.text_secondary)


def heatmap_institutional_colors(val: Decimal | None) -> tuple[str, str, str]:
    """依完整覆蓋法人淨股數給紅（買超）／綠（賣超）色溫。"""
    if val is None or not val.is_finite():
        return (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.text_muted)
    if val > Decimal(0):
        return ("rgba(239, 83, 80, 0.20)", "rgba(239, 83, 80, 0.52)", MIDNIGHT_ANALYST.market_up)
    if val < Decimal(0):
        return ("rgba(38, 166, 154, 0.18)", "rgba(38, 166, 154, 0.48)", MIDNIGHT_ANALYST.market_down)
    return (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.market_flat)


def duplicate_theme_chain_labels(tiles: tuple[Any, ...]) -> dict[tuple[str, str], str]:
    """只為畫面中跨鏈同名題材產生最短可區分的鏈名標籤。"""
    chains_by_theme: dict[str, set[str]] = {}
    for tile in tiles:
        chains_by_theme.setdefault(tile.theme_name, set()).add(tile.chain_name)
    labels: dict[tuple[str, str], str] = {}
    for tile in tiles:
        chains = chains_by_theme[tile.theme_name]
        if len(chains) < 2:
            continue
        for length in range(1, len(tile.chain_name) + 1):
            candidate = tile.chain_name[:length]
            if all(
                candidate != other[:min(length, len(other))]
                for other in chains if other != tile.chain_name
            ):
                labels[(tile.chain_name, tile.theme_name)] = candidate
                break
        else:
            labels[(tile.chain_name, tile.theme_name)] = tile.chain_name
    return labels


def turnover_area_label(value: Decimal) -> str:
    """面積格的短字串；精確原值仍由提示與無障礙名稱保留。"""
    if value >= Decimal("100000000"):
        return f"約{value / Decimal('100000000'):,.1f}億"
    if value >= Decimal("10000"):
        return f"約{value / Decimal('10000'):,.0f}萬"
    return f"{value:,.2f} TWD"


def turnover_tile_tooltip(tile: Any) -> str:
    """組合金額樹狀圖磚塊的完整追溯提示。"""
    return (
        f"{tile.chain_name}／{tile.theme_name}\n原成交金額：{tile.turnover_twd} TWD\n"
        f"覆蓋：{tile.turnover_coverage} / {tile.members} 位成員\n資料日：{tile.data_date}\n"
        f"映射版本／可得：{tile.mapping_snapshot_date}／{tile.mapping_available_date}\n"
        f"讀取時間：{tile.known_at}\n原題材列相關來源識別："
        f"{'、'.join(tile.source_ids) if tile.source_ids else '未提供'}\n"
        f"版本 SHA-256：{tile.snapshot_identity}"
    )


def slice_turnover_rects(
    values: tuple[tuple[tuple[str, str], Decimal], ...], rect: QRect,
) -> dict[tuple[str, str], QRect]:
    """依原成交額切分矩形；浮點比例只用於 Qt 像素幾何。"""
    if not values or rect.width() <= 0 or rect.height() <= 0:
        return {}
    if len(values) == 1:
        return {values[0][0]: rect}
    total = sum((value for _, value in values), Decimal(0))
    running = Decimal(0)
    split = 1
    best_gap: Decimal | None = None
    for index, (_, value) in enumerate(values[:-1], start=1):
        running += value
        gap = abs(total - running * 2)
        if best_gap is None or gap < best_gap:
            best_gap = gap
            split = index
    left_values, right_values = values[:split], values[split:]
    left_total = sum((value for _, value in left_values), Decimal(0))
    fraction = float(left_total / total) if total > 0 else len(left_values) / len(values)
    if rect.width() >= rect.height():
        first_size = min(rect.width() - 1, max(1, round(rect.width() * fraction)))
        first_rect = QRect(rect.x(), rect.y(), first_size, rect.height())
        second_rect = QRect(rect.x() + first_size, rect.y(), rect.width() - first_size, rect.height())
    else:
        first_size = min(rect.height() - 1, max(1, round(rect.height() * fraction)))
        first_rect = QRect(rect.x(), rect.y(), rect.width(), first_size)
        second_rect = QRect(rect.x(), rect.y() + first_size, rect.width(), rect.height() - first_size)
    result = slice_turnover_rects(left_values, first_rect)
    result.update(slice_turnover_rects(right_values, second_rect))
    return result


def tier_accent_color(tier_text: str) -> str:
    """依供應鏈位階回傳對應的強調色。"""
    clean = str(tier_text or "").strip()
    if "上游" in clean:
        return MIDNIGHT_ANALYST.accent
    if "中游" in clean:
        return MIDNIGHT_ANALYST.info
    if "下游" in clean:
        return MIDNIGHT_ANALYST.accent_warm
    if "核心" in clean:
        return MIDNIGHT_ANALYST.success
    return MIDNIGHT_ANALYST.text_secondary


def display_decimal(value: Any, *, suffix: str = "", percentage: bool = False) -> str:
    """格式化可選 Decimal；缺值維持「未提供」。"""
    if value is None:
        return "未提供"
    format_spec = ".2%" if percentage else ",.2f"
    return format(value, format_spec) + suffix


def decimal_tooltip(value: Any, *, suffix: str = "") -> str:
    """提示保留原始精確 Decimal 字串。"""
    return "未提供" if value is None else str(value) + suffix


def display_optional_int(value: int | None) -> str:
    """格式化可選整數；缺值維持「未提供」。"""
    return "未提供" if value is None else str(value)


def integer_tooltip(value: int | None) -> str:
    """整數提示；缺值維持「未提供」。"""
    return "未提供" if value is None else str(value)


def mapping_text(mapping_row: object | None, field_name: str) -> str:
    """讀取映射列文字欄位；空白或缺少維持「未提供」。"""
    if mapping_row is None:
        return "未提供"
    value = getattr(mapping_row, field_name, None)
    if value is None or not str(value).strip():
        return "未提供"
    return str(value).strip()


def mapping_basis(mapping_row: object | None) -> str:
    """組合映射依據說明文字。"""
    if mapping_row is None:
        return "未提供"
    parts = [
        mapping_text(mapping_row, "assignment_method"),
        mapping_text(mapping_row, "source_name"),
        mapping_text(mapping_row, "source_tier"),
        mapping_text(mapping_row, "evidence_note"),
    ]
    available = [part for part in parts if part != "未提供"]
    return "；".join(available) if available else "未提供"


def coverage_label(available: int, members: int) -> str:
    """格式化成員覆蓋數文字。"""
    return f"{available} / {members} 位成員"
