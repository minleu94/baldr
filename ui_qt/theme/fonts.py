from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable

from .tokens import MIDNIGHT_ANALYST, ThemeTokens

if TYPE_CHECKING:
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QWidget


_REGISTERED_FONT_FAMILIES: tuple[str, ...] = ()
_CHINESE_FONT_MARKERS = ("JhengHei", "Noto Sans TC", "MingLiU", "PMingLiU", "YaHei")

# 統一字級比例（pt）與字重規範
FONT_SCALE: dict[str, tuple[int, int]] = {
    "page-title": (MIDNIGHT_ANALYST.font_size_page_title, 700),
    "section-title": (MIDNIGHT_ANALYST.font_size_section_title, 700),
    "kpi-value": (MIDNIGHT_ANALYST.font_size_kpi, 700),
    "body": (MIDNIGHT_ANALYST.font_size_body, 400),
    "caption": (MIDNIGHT_ANALYST.font_size_caption, 400),
    "muted": (MIDNIGHT_ANALYST.font_size_caption, 400),
}


def default_chinese_font_paths() -> tuple[Path, ...]:
    windows_root = Path(os.environ.get("WINDIR", r"C:\Windows"))
    fonts_dir = windows_root / "Fonts"
    return (
        fonts_dir / "msjh.ttc",
        fonts_dir / "NotoSansTC-VF.ttf",
        fonts_dir / "mingliu.ttc",
        fonts_dir / "msyh.ttc",
    )


def register_qt_chinese_fonts(
    *,
    qfont_database: Any | None = None,
    font_paths: Iterable[Path] | None = None,
) -> tuple[str, ...]:
    """註冊支援繁體中文的字型，供 Qt 畫面與離線截圖證據使用。"""
    global _REGISTERED_FONT_FAMILIES
    use_cache = qfont_database is None and font_paths is None
    if use_cache and _REGISTERED_FONT_FAMILIES:
        return _REGISTERED_FONT_FAMILIES

    if qfont_database is None:
        from PySide6.QtGui import QFontDatabase

        qfont_database = QFontDatabase

    existing_families = tuple(str(family) for family in qfont_database.families())
    if _has_chinese_font(existing_families):
        if use_cache:
            _REGISTERED_FONT_FAMILIES = existing_families
        return existing_families

    loaded: list[str] = []
    for path in font_paths or default_chinese_font_paths():
        if not path.exists():
            continue
        font_id = qfont_database.addApplicationFont(str(path))
        if font_id < 0:
            continue
        loaded.extend(str(family) for family in qfont_database.applicationFontFamilies(font_id))

    registered_families = tuple(dict.fromkeys(loaded))
    if use_cache:
        _REGISTERED_FONT_FAMILIES = registered_families
    return registered_families


def preferred_qt_chinese_font_family(families: Iterable[str]) -> str | None:
    family_list = tuple(families)
    for marker in _CHINESE_FONT_MARKERS:
        for family in family_list:
            if marker in family:
                return family
    return family_list[0] if family_list else None


def create_tabular_mono_font(
    point_size: int | None = None,
    *,
    bold: bool = False,
    tokens: ThemeTokens = MIDNIGHT_ANALYST,
) -> QFont:
    """建立等寬對齊字體，專供股價、張數、百分比與日期欄顯示使用。"""
    from PySide6.QtGui import QFont

    font = QFont("Consolas")
    font.setFamilies(["Consolas", "Cascadia Mono", "Courier New"])
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setFixedPitch(True)
    if point_size is not None and point_size > 0:
        font.setPointSize(point_size)
    else:
        font.setPointSize(tokens.font_size_body)
    font.setBold(bold)
    return font


def apply_typography_role(widget: QWidget, role: str) -> None:
    """套用標準化字級角色屬性並重新整理樣式。"""
    widget.setProperty("role", role)
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)


def _has_chinese_font(families: Iterable[str]) -> bool:
    return any(marker in family for marker in _CHINESE_FONT_MARKERS for family in families)
