"""UpdateView 資料總覽看板建構、摘要同步與唯讀決策／題材快照摘要。

由 ``ui_qt.views.update_view`` 拆出；維持唯讀 SQLite 存取與
無假綠燈狀態徽章。
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.update.update_formatters import format_status_token


def _safe_nonnegative_int(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _create_core_domain_card(
    key: str,
    title: str,
    parent: QWidget,
) -> dict[str, Any]:
    """建立核心資料領域高對比摘要卡（純展示投影，不儲存或修改狀態）。"""

    frame = QFrame(parent)
    frame.setObjectName(f"updateCoreCard_{key}")
    frame.setMinimumWidth(0)
    frame.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    frame.setStyleSheet(
        f"QFrame#updateCoreCard_{key} {{"
        f" background-color: {MIDNIGHT_ANALYST.surface_2};"
        f" border: 1px solid {MIDNIGHT_ANALYST.border};"
        f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
        "}"
    )
    vbox = QVBoxLayout(frame)
    vbox.setContentsMargins(10, 6, 10, 6)
    vbox.setSpacing(2)

    top_row = QHBoxLayout()
    top_row.setSpacing(6)
    title_lbl = QLabel(title, frame)
    title_lbl.setStyleSheet(
        f"font-size: 12px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};"
    )
    title_lbl.setMinimumWidth(0)
    title_lbl.setWordWrap(True)
    badge_lbl = QLabel("尚未檢查", frame)
    badge_lbl.setObjectName(f"updateCoreCardBadge_{key}")
    badge_lbl.setStyleSheet(
        f"font-size: 10px; font-weight: bold; padding: 2px 6px;"
        f" border-radius: 4px; background-color: {MIDNIGHT_ANALYST.surface_3};"
        f" color: {MIDNIGHT_ANALYST.text_secondary};"
    )
    badge_lbl.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    top_row.addWidget(title_lbl, 1)
    top_row.addWidget(badge_lbl, 0)
    vbox.addLayout(top_row)

    date_lbl = QLabel("資料日：未知", frame)
    date_lbl.setObjectName(f"updateCoreCardDate_{key}")
    date_lbl.setStyleSheet(
        f"font-size: 14px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};"
    )
    date_lbl.setWordWrap(True)
    date_lbl.setMinimumWidth(0)
    vbox.addWidget(date_lbl)

    detail_lbl = QLabel("等待檢查狀態", frame)
    detail_lbl.setObjectName(f"updateCoreCardDetail_{key}")
    detail_lbl.setStyleSheet(
        f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_secondary};"
    )
    detail_lbl.setWordWrap(True)
    detail_lbl.setMinimumWidth(0)
    vbox.addWidget(detail_lbl)

    return {
        "frame": frame,
        "title": title_lbl,
        "badge": badge_lbl,
        "date": date_lbl,
        "detail": detail_lbl,
    }


def _build_update_overview_dashboard(
    view,
    all_page: QWidget,
    all_layout: QVBoxLayout,
) -> None:
    """在六張詳細卡片上方建立四象限核心狀態卡、領域表、下一步與步驟鏈。"""

    hero_container = QWidget(all_page)
    hero_container.setObjectName("updateCoreDomainHeroRow")
    hero_container.setMinimumWidth(0)
    hero_container.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    view._core_cards_layout = QGridLayout(hero_container)
    view._core_cards_layout.setContentsMargins(0, 0, 0, 0)
    view._core_cards_layout.setSpacing(10)

    view._core_domain_cards = {
        "market": view._create_core_domain_card("market", "最新行情", hero_container),
        "industry": view._create_core_domain_card("industry", "產業與技術", hero_container),
        "decision": view._create_core_domain_card("decision", "每日決策快照", hero_container),
        "theme": view._create_core_domain_card("theme", "題材版本", hero_container),
    }
    view._core_domain_cards["market"]["title"].setToolTip("股價與大盤指數")
    view._core_domain_cards["industry"]["title"].setToolTip("產業指數與技術指標")
    view._core_domain_cards["decision"]["title"].setToolTip("已保存的每日決策快照（唯讀）")
    view._core_domain_cards["theme"]["title"].setToolTip("已保存的產業題材版本（唯讀）")
    view._core_card_widgets = [
        card["frame"] for card in view._core_domain_cards.values()
    ]
    view._reflow_grid(view._core_cards_layout, view._core_card_widgets, columns=4)
    all_layout.addWidget(hero_container)

    # 中段雙欄：左為領域狀態表，右為下一步引導
    matrix_row = QWidget(all_page)
    matrix_row.setObjectName("updateDomainMatrixRow")
    matrix_row.setMinimumWidth(0)
    matrix_row.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    view._domain_matrix_layout = QBoxLayout(QBoxLayout.LeftToRight, matrix_row)
    view._domain_matrix_layout.setContentsMargins(0, 0, 0, 0)
    view._domain_matrix_layout.setSpacing(10)

    matrix_left = QFrame(matrix_row)
    matrix_left.setObjectName("updateDomainOverviewCard")
    matrix_left.setMinimumWidth(0)
    matrix_left.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    matrix_left.setStyleSheet(
        f"QFrame#updateDomainOverviewCard {{"
        f" background-color: {MIDNIGHT_ANALYST.surface_2};"
        f" border: 1px solid {MIDNIGHT_ANALYST.border};"
        f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
        "}"
    )
    left_vbox = QVBoxLayout(matrix_left)
    left_vbox.setContentsMargins(8, 6, 8, 6)
    left_vbox.setSpacing(4)
    matrix_title = QLabel("資料領域狀態對照（區分「實際資料日」與「檢查／排程時間」）", matrix_left)
    matrix_title.setStyleSheet(
        f"font-size: 12px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};"
    )
    matrix_title.setWordWrap(True)
    left_vbox.addWidget(matrix_title)

    view.domain_overview_table = QTableWidget(4, 4, matrix_left)
    view.domain_overview_table.setObjectName("updateDomainOverviewTable")
    view.domain_overview_table.setHorizontalHeaderLabels(
        ("資料領域", "實際資料日", "狀態與時間", "建議下一步")
    )
    view.domain_overview_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    view.domain_overview_table.setSelectionBehavior(QAbstractItemView.SelectRows)
    view.domain_overview_table.setSelectionMode(QAbstractItemView.SingleSelection)
    view.domain_overview_table.setAlternatingRowColors(True)
    view.domain_overview_table.verticalHeader().setVisible(False)
    view.domain_overview_table.verticalHeader().setSectionResizeMode(
        QHeaderView.ResizeToContents
    )
    view.domain_overview_table.setWordWrap(True)
    view.domain_overview_table.setTextElideMode(Qt.ElideNone)
    dom_header = view.domain_overview_table.horizontalHeader()
    dom_header.setStretchLastSection(False)
    dom_header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
    dom_header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
    dom_header.setSectionResizeMode(2, QHeaderView.Stretch)
    dom_header.setSectionResizeMode(3, QHeaderView.Stretch)
    view.domain_overview_table.setMinimumHeight(140)
    view.domain_overview_table.setMaximumHeight(420)
    # 長文字／高 DPI 超過表格高度時仍可捲動，不能把資料列裁掉。
    view.domain_overview_table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    left_vbox.addWidget(view.domain_overview_table)
    view.domain_selected_action = QPushButton("選取行情或產業列以查看資料來源", matrix_left)
    view.domain_selected_action.setObjectName("updateDomainSelectedAction")
    view.domain_selected_action.setProperty("variant", "secondary")
    view.domain_selected_action.setEnabled(False)
    view.domain_selected_action.clicked.connect(view._open_selected_domain)
    view.domain_overview_table.currentCellChanged.connect(view._domain_selection_changed)
    view.domain_overview_table.cellDoubleClicked.connect(
        lambda _row, _column: view._open_selected_domain()
    )
    left_vbox.addWidget(view.domain_selected_action, 0, Qt.AlignmentFlag.AlignLeft)

    view.domain_honest_history_note = QLabel(
        "覆蓋說明：目前系統未保存逐日 30 天更新成功矩陣，故不繪製假熱力方格；"
        "「排程執行失敗或未產生快照」不等同基礎股價損壞。"
    )
    view.domain_honest_history_note.setProperty("role", "muted")
    view.domain_honest_history_note.setStyleSheet("font-size: 11px;")
    view.domain_honest_history_note.setWordWrap(True)
    left_vbox.addWidget(view.domain_honest_history_note)

    view.next_step_card = QFrame(matrix_row)
    view.next_step_card.setObjectName("updateNextStepActionCard")
    view.next_step_card.setMinimumWidth(0)
    view.next_step_card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    view.next_step_card.setStyleSheet(
        f"QFrame#updateNextStepActionCard {{"
        f" background-color: {MIDNIGHT_ANALYST.surface_2};"
        f" border: 1px solid {MIDNIGHT_ANALYST.border};"
        f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
        "}"
    )
    right_vbox = QVBoxLayout(view.next_step_card)
    right_vbox.setContentsMargins(10, 8, 10, 8)
    right_vbox.setSpacing(6)
    next_title = QLabel("下一步與獨立流程邊界", view.next_step_card)
    next_title.setStyleSheet(
        f"font-size: 14px; font-weight: bold; color: {MIDNIGHT_ANALYST.accent};"
    )
    right_vbox.addWidget(next_title)

    view.next_step_guidance_label = QLabel(
        "依領域的實際資料日與檢查結果，選擇要補齊的來源。",
        view.next_step_card,
    )
    view.next_step_guidance_label.setObjectName("updateNextStepGuidanceLabel")
    view.next_step_guidance_label.setWordWrap(True)
    view.next_step_guidance_label.setStyleSheet(
        f"font-size: 13px; color: {MIDNIGHT_ANALYST.text_secondary};"
    )
    right_vbox.addWidget(view.next_step_guidance_label)

    boundary_note = QLabel(
        "獨立保護：行情更新只寫入價格／籌碼表，不會自動重算每日決策快照或觸發未授權排程。",
        view.next_step_card,
    )
    boundary_note.setProperty("role", "muted")
    boundary_note.setWordWrap(True)
    boundary_note.setStyleSheet("font-size: 10px;")
    right_vbox.addWidget(boundary_note)
    right_vbox.addStretch(1)

    view._domain_matrix_layout.addWidget(matrix_left, 5)
    view._domain_matrix_layout.addWidget(view.next_step_card, 2)
    all_layout.addWidget(matrix_row)

    # 三步檢查與更新步驟鏈
    view.step_chain_card = QFrame(all_page)
    view.step_chain_card.setObjectName("updateStepChainCard")
    view.step_chain_card.setMinimumWidth(0)
    view.step_chain_card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    view.step_chain_card.setStyleSheet(
        f"QFrame#updateStepChainCard {{"
        f" background-color: {MIDNIGHT_ANALYST.surface_2};"
        f" border: 1px solid {MIDNIGHT_ANALYST.border};"
        f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
        "}"
    )
    chain_vbox = QVBoxLayout(view.step_chain_card)
    chain_vbox.setContentsMargins(10, 8, 10, 8)
    chain_vbox.setSpacing(6)
    chain_title = QLabel(
        "建議核對順序（人工分項檢查；箭頭僅表建議步驟，並非自動串接管線）",
        view.step_chain_card,
    )
    chain_title.setStyleSheet(
        f"font-size: 12px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};"
    )
    chain_title.setWordWrap(True)
    chain_vbox.addWidget(chain_title)

    steps_row = QHBoxLayout()
    steps_row.setSpacing(8)
    view._step_chain_labels: dict[str, QLabel] = {}
    for idx, (skey, stitle) in enumerate((
        ("step1", "① 基礎行情與大盤日線"),
        ("step2", "② 產業指數、指標與月營收"),
        ("step3", "③ 排程與決策／題材快照（唯讀）"),
    )):
        if idx > 0:
            arrow = QLabel("➔", view.step_chain_card)
            arrow.setStyleSheet(
                f"font-size: 14px; font-weight: bold; color: {MIDNIGHT_ANALYST.accent};"
            )
            arrow.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            steps_row.addWidget(arrow)
        step_box = QFrame(view.step_chain_card)
        step_box.setMinimumWidth(0)
        step_box.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        step_box.setStyleSheet(
            f"background-color: {MIDNIGHT_ANALYST.surface_1};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
        )
        step_layout = QVBoxLayout(step_box)
        step_layout.setContentsMargins(8, 6, 8, 6)
        step_layout.setSpacing(2)
        head = QLabel(stitle, step_box)
        head.setStyleSheet(
            f"font-size: 11px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};"
        )
        head.setWordWrap(True)
        body = QLabel("待檢查", step_box)
        body.setObjectName(f"updateStepChainBody_{skey}")
        body.setStyleSheet(
            f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        body.setWordWrap(True)
        step_layout.addWidget(head)
        step_layout.addWidget(body)
        steps_row.addWidget(step_box, 1)
        view._step_chain_labels[skey] = body
    chain_vbox.addLayout(steps_row)
    view._add_update_details(all_layout, view.step_chain_card, "建議核對順序")

    view._sync_update_overview_dashboard(None)


def _jump_to_nav_key(view, target_key: str) -> None:
    """從導引按鈕切換到左側指定導覽項目。"""
    for idx, (key, _label) in enumerate(getattr(view, "_nav_items", ())):
        if key == target_key:
            view.nav_list.setCurrentRow(idx)
            break


def _read_decision_and_theme_readonly_summary(view) -> dict[str, Any]:
    """以唯讀方式讀取決策快照與題材研究版本摘要；路徑不存在時回傳未連接。"""

    result: dict[str, Any] = {
        "decision_date": None,
        "decision_rows": None,
        "decision_status": "尚未產生或未連接（唯讀）",
        "theme_version": None,
        "theme_status": "請至「產業與題材」頁核對版本",
    }
    config = getattr(view.update_service, "config", None)
    db_file = getattr(config, "db_file", None)
    if isinstance(db_file, (str, Path)):
        db_path = Path(db_file)
        if db_path.exists() and db_path.is_file():
            try:
                conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
                try:
                    cur = conn.cursor()
                    has_tbl = cur.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='decision_desk_snapshots'"
                    ).fetchone()
                    if has_tbl:
                        row = cur.execute(
                            'SELECT MAX("decision_date"), COUNT(*) FROM "decision_desk_snapshots" '
                            'WHERE "snapshot_status" = ? AND "decision_date" <= ?',
                            ("active", datetime.now(timezone(timedelta(hours=8))).date().isoformat()),
                        ).fetchone()
                        if row and row[0]:
                            result["decision_date"] = str(row[0])
                            result["decision_rows"] = int(row[1] or 0)
                            result["decision_status"] = "已讀取有效保存快照"
                finally:
                    conn.close()
            except Exception:
                result["decision_status"] = "唯讀檢查失敗"
    return result


def _apply_core_badge(badge: QLabel, text: str, level: str) -> None:
    palette = {
        "success": (MIDNIGHT_ANALYST.status_success, "#0b2624"),
        "warning": (MIDNIGHT_ANALYST.status_warning, "#221a10"),
        "error": (MIDNIGHT_ANALYST.status_error, "#27162d"),
        "info": (MIDNIGHT_ANALYST.status_info, "#0b1c27"),
        "muted": (MIDNIGHT_ANALYST.text_secondary, MIDNIGHT_ANALYST.surface_3),
    }
    fg, bg = palette.get(level, palette["muted"])
    badge.setText(text)
    badge.setStyleSheet(
        f"font-size: 10px; font-weight: bold; padding: 2px 6px;"
        f" border-radius: 4px; border: 1px solid {fg};"
        f" background-color: {bg}; color: {fg};"
    )


def _sync_update_overview_dashboard(
    view,
    status: Dict[str, Any] | None,
    *,
    error_msg: str = "",
) -> None:
    """依最近一次狀態檢查結果同步四象限摘要卡、領域狀態表與步驟鏈。"""

    if not hasattr(view, "_core_domain_cards"):
        return

    payload = status if isinstance(status, dict) else {}
    has_checked = bool(payload or error_msg)
    if has_checked:
        ro_meta = view._read_decision_and_theme_readonly_summary()
    else:
        ro_meta = {
            "decision_date": None,
            "decision_rows": 0,
            "decision_status": "尚未讀取保存狀態",
        }

    def _entry_summary(key: str) -> tuple[str, str, int, str]:
        raw = payload.get(key)
        if not isinstance(raw, dict):
            return ("未知", "error" if error_msg else "muted", 0, "尚未檢查")
        latest = str(raw.get("latest_date") or "").strip() or "未知"
        cnt = _safe_nonnegative_int(raw.get("total_records"))
        st = str(raw.get("status") or "").strip().lower()
        freshness = str(raw.get("freshness_status") or "").strip().lower()
        if st.startswith("error") or st in {"failed", "failure", "invalid", "blocked"}:
            return (latest, "error", cnt, format_status_token(st))
        if freshness in {"stale", "lagging", "partial", "degraded"}:
            return (latest, "warning", cnt, format_status_token(freshness))
        if freshness in {"failed", "error", "blocked", "invalid"}:
            return (latest, "error", cnt, format_status_token(freshness))
        if st in {"ok", "current", "passed", "success", "completed"}:
            if freshness == "current" or st == "current":
                return (latest, "success", cnt, "已檢查")
            return (latest, "info", cnt, "已檢查；新鮮度未確認")
        if st in {"stale", "degraded", "partial"}:
            return (latest, "warning", cnt, format_status_token(st))
        return (latest, "info" if payload else "muted", cnt, format_status_token(st) if st else "未知")

    daily_d, daily_lv, daily_cnt, daily_st = _entry_summary("daily_data")
    mkt_d, mkt_lv, mkt_cnt, _ = _entry_summary("market_index")
    ind_d, ind_lv, ind_cnt, _ = _entry_summary("industry_index")
    tech_d, tech_lv, tech_cnt, _ = _entry_summary("technical_indicators")
    rev_d, _, _, _ = _entry_summary("monthly_revenue")

    badge_text_map = {
        "success": "已檢查",
        "warning": "已落後／部分",
        "error": "檢查異常",
        "info": "已讀取",
        "muted": "待檢查",
    }

    # Card 1: 行情
    c_mkt = view._core_domain_cards["market"]
    if error_msg:
        c_mkt["date"].setText("檢查失敗")
        c_mkt["detail"].setText(f"錯誤：{error_msg[:80]}")
        view._apply_core_badge(c_mkt["badge"], "異常", "error")
    else:
        c_mkt["date"].setText(f"股價：{daily_d}")
        c_mkt["detail"].setText(f"大盤指數：{mkt_d}｜筆數 {daily_cnt:,}／{mkt_cnt:,}")
        lv = next((level for level in ("error", "warning", "muted", "info", "success")
                   if level in (daily_lv, mkt_lv)), "muted")
        view._apply_core_badge(c_mkt["badge"], badge_text_map.get(lv, "待檢查"), lv)

    # Card 2: 產業與技術
    c_ind = view._core_domain_cards["industry"]
    if error_msg:
        c_ind["date"].setText("檢查失敗")
        c_ind["detail"].setText("請先排除上方資料庫或網路檢查錯誤")
        view._apply_core_badge(c_ind["badge"], "異常", "error")
    else:
        c_ind["date"].setText(f"產業：{ind_d}")
        c_ind["detail"].setText(f"技術指標：{tech_d}｜筆數 {ind_cnt:,}／{tech_cnt:,}")
        lv2 = next((level for level in ("error", "warning", "muted", "info", "success")
                    if level in (ind_lv, tech_lv)), "muted")
        view._apply_core_badge(c_ind["badge"], badge_text_map.get(lv2, "待檢查"), lv2)

    # Card 3: 每日決策快照（唯讀）
    c_dec = view._core_domain_cards["decision"]
    dec_date = ro_meta.get("decision_date")
    dec_rows = ro_meta.get("decision_rows")
    if not has_checked:
        c_dec["date"].setText("待檢查")
        c_dec["detail"].setText(str(ro_meta.get("decision_status") or "待檢查"))
        view._apply_core_badge(c_dec["badge"], "待檢查", "muted")
    elif dec_date:
        is_behind = daily_d not in {"未知", ""} and str(dec_date).replace("-", "") < str(daily_d).replace("-", "")
        c_dec["date"].setText(f"快照日：{dec_date}")
        c_dec["detail"].setText(
            f"已保存 {dec_rows:,} 筆｜"
            + ("落後目前股價資料日（不自動重算）" if is_behind else "與行情更新獨立保存")
        )
        view._apply_core_badge(c_dec["badge"], "落後股價日" if is_behind else "已保存", "warning" if is_behind else "info")
    else:
        c_dec["date"].setText("未連結快照")
        c_dec["detail"].setText(str(ro_meta.get("decision_status") or "尚未產生"))
        view._apply_core_badge(c_dec["badge"], "唯讀未知", "muted")

    # Card 4: 產業題材版本（唯讀）
    c_thm = view._core_domain_cards["theme"]
    theme_note_full = "題材分類為獨立研究版本，不隨每日行情更新自動覆寫"
    c_thm["detail"].setToolTip(theme_note_full)
    if not has_checked:
        c_thm["date"].setText("待檢查")
        c_thm["detail"].setText("獨立研究版本，不隨行情覆寫")
        view._apply_core_badge(c_thm["badge"], "待檢查", "muted")
    else:
        c_thm["date"].setText("依研究快照版本")
        c_thm["detail"].setText("獨立研究版本，不隨行情覆寫")
        view._apply_core_badge(c_thm["badge"], "獨立版本", "info")

    # 領域狀態對照表
    timeline = payload.get("data_update_timeline")
    timeline = timeline if isinstance(timeline, dict) else {}
    timeline_st = str(timeline.get("status") or "unknown").strip().lower()
    checked_at = timeline.get("last_success_at") or timeline.get("checked_at") or "尚未讀取"
    table_rows = [
        (
            "每日股價與大盤",
            daily_d if not error_msg else "檢查異常",
            f"來源狀態：{daily_st}｜收據完成時間：{checked_at}",
            "點選「快速更新」補齊最近行情" if daily_lv != "success" else "行情已檢視，可核對下方卡片",
        ),
        (
            "產業指數與技術指標",
            ind_d if not error_msg else "檢查異常",
            f"技術指標資料日：{tech_d}",
            "若落後於股價日，請從左側進入分項維護",
        ),
        (
            "每日決策快照（獨立）",
            dec_date or "未知／未產生",
            "唯讀核對：決策結論僅在產出快照當下固定",
            "至「今日總覽」檢視快照原因",
        ),
        (
            "產業題材版本（獨立）",
            "由題材頁載入版本決定",
            "不與每日行情混用時間基準",
            "至「產業與題材」查看版本與資料日期",
        ),
    ]
    for r, cols in enumerate(table_rows):
        for c, val in enumerate(cols):
            item = QTableWidgetItem(val)
            item.setToolTip(val)
            view.domain_overview_table.setItem(r, c, item)
    view._fit_domain_overview_table_height()

    # 下一步引導
    if error_msg:
        view.next_step_guidance_label.setText(
            f"上輪狀態檢查失敗（{error_msg[:90]}）；建議先查看排程狀態與日誌再重試。"
        )
    elif timeline_st in {"failed", "failure", "error", "blocked", "stale"}:
        view.next_step_guidance_label.setText(
            "偵測到排程更新未完整完成或已過期。請查看排程狀態，核對未完成的步驟。"
        )
    elif daily_lv == "success" and mkt_lv == "success":
        view.next_step_guidance_label.setText(
            f"已讀取基礎行情（最新資料日 {daily_d}）；如需更新缺漏天數可執行快速更新，或查看排程紀錄。"
        )
    else:
        view.next_step_guidance_label.setText(
            "檢查完成後，可依各領域的實際資料日找出待更新的來源。"
        )

    # 步驟鏈
    if "step1" in getattr(view, "_step_chain_labels", {}):
        view._step_chain_labels["step1"].setText(
            f"股價 {daily_d}｜大盤 {mkt_d}" if not error_msg else "檢查異常，待重試"
        )
        view._step_chain_labels["step2"].setText(
            f"產業 {ind_d}｜技術 {tech_d}｜月營收 {rev_d}" if not error_msg else "待步驟①恢復"
        )
        view._step_chain_labels["step3"].setText(
            f"決策快照 {dec_date or '未連結'}｜排程 {format_status_token(timeline_st)}"
        )


def _reflow_grid(
    layout: QGridLayout,
    widgets: list[QWidget],
    *,
    columns: int,
) -> None:
    """以固定欄數重排狀態卡，避免窄版六欄被壓成不可讀細條。"""

    while layout.count():
        layout.takeAt(0)
    for column in range(8):
        layout.setColumnStretch(column, 0)
    for column in range(columns):
        layout.setColumnStretch(column, 1)
    for index, widget in enumerate(widgets):
        layout.addWidget(widget, index // columns, index % columns)


def _fit_domain_overview_table_height(view) -> None:
    """依實際欄寬重算資料領域對照表列高，避免多行文字在中途遭裁切。"""
    table = getattr(view, "domain_overview_table", None)
    if table is None or view._shutdown_requested:
        return
    table.resizeRowsToContents()
    rows_h = sum(max(table.rowHeight(i), 28) + 2 for i in range(table.rowCount()))
    header = table.horizontalHeader()
    hdr_h = max(30, header.height(), header.sizeHint().height())
    hbar = table.horizontalScrollBar()
    hbar_h = hbar.sizeHint().height() if hbar is not None and hbar.isVisible() else 0
    fitted_h = max(148, min(420, hdr_h + rows_h + hbar_h + 2 * table.frameWidth() + 8))
    table.setMinimumHeight(fitted_h)
    table.setMaximumHeight(fitted_h)
    table.updateGeometry()
    if hasattr(view, "all_page"):
        view.all_page.updateGeometry()
    if hasattr(view, "content_stack"):
        view.content_stack.updateGeometry()
