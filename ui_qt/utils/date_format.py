"""全站統一台北時間日期與對話框按鈕中文化工具。"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QDialogButtonBox

TAIPEI_TZ = ZoneInfo("Asia/Taipei")


def taipei_today() -> date:
    """回傳目前台北時區（Asia/Taipei）的今日日期。"""
    return datetime.now(TAIPEI_TZ).date()


def taipei_today_str() -> str:
    """回傳統一的 YYYY-MM-DD 格式台北今日日期。"""
    return taipei_today().isoformat()


def taipei_qdate() -> QDate:
    """回傳台北今日的 QDate 物件。"""
    today = taipei_today()
    return QDate(today.year, today.month, today.day)


def localize_button_box(
    box: QDialogButtonBox,
    *,
    ok_text: str = "確認",
    cancel_text: str = "取消",
    close_text: str = "關閉",
    save_text: str = "儲存",
    primary_ok: bool = True,
) -> None:
    """將 QDialogButtonBox 內建英文按鈕統一中文化，並設定主按鈕樣式。"""
    mapping = (
        (QDialogButtonBox.StandardButton.Ok, ok_text, primary_ok),
        (QDialogButtonBox.StandardButton.Save, save_text, primary_ok),
        (QDialogButtonBox.StandardButton.Cancel, cancel_text, False),
        (QDialogButtonBox.StandardButton.Close, close_text, False),
    )
    for standard_btn, label, is_primary in mapping:
        btn = box.button(standard_btn)
        if btn is None:
            continue
        btn.setText(label)
        if is_primary:
            btn.setProperty("variant", "primary")
