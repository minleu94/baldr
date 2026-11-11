"""強弱個股畫面的篩選品質狀態呈現。"""

from __future__ import annotations

from collections.abc import Iterable


_QUALITY_PRESENTATION = {
    "observed": ("已觀測", "success"),
    "estimated": ("估算資料", "warning"),
    "partial": ("資料部分可用", "warning"),
    "degraded": ("來源品質降級", "warning"),
    "missing": ("來源缺件", "error"),
    "unavailable": ("來源不可用", "error"),
}


def screening_quality_presentation(
    quality: object,
    warnings: object,
) -> tuple[str, str]:
    """回傳狀態文字與等級；缺少 DTO 品質時 fail closed 為 unknown。"""

    raw_quality = str(getattr(quality, "value", quality) or "").strip().lower()
    label, level = _QUALITY_PRESENTATION.get(raw_quality, ("未知", "warning"))
    if not raw_quality:
        raw_quality = "unknown"
    suffix = f"；資料品質：{label}（{raw_quality}）"

    if isinstance(warnings, str):
        warning_values: Iterable[object] = (warnings,)
    elif isinstance(warnings, (tuple, list, set)):
        warning_values = warnings
    else:
        warning_values = ()
    normalized_warnings = tuple(
        dict.fromkeys(str(item).strip() for item in warning_values if str(item).strip())
    )
    if normalized_warnings:
        shown = normalized_warnings[:3]
        suffix += "；來源警告：" + "、".join(shown)
        if len(normalized_warnings) > len(shown):
            suffix += f"（另有 {len(normalized_warnings) - len(shown)} 項）"
        if level == "success":
            level = "warning"
    return suffix, level


def combine_screening_status_levels(*levels: str) -> str:
    """將空結果與來源品質合併，依 error > warning > success 判讀。"""

    if "error" in levels:
        return "error"
    if "warning" in levels:
        return "warning"
    return "success"
