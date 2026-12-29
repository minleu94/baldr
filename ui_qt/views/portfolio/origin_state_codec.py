"""PortfolioView 來源狀態擷取與還原編解碼器。

由 ``ui_qt.views.portfolio_view`` 拆出；保存與還原頁籤、選取股票、
篩選條件與捲動位置，維持跨工作區返回契約。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import QTimer


def capture_origin_state(view) -> dict[str, Any]:
    """擷取目前持倉工作區與選列精確身份，供跨頁返回嚴格還原。"""
    account_kind = (
        str(view.portfolio_account_selector.currentData() or "manual")
        if hasattr(view, "portfolio_account_selector")
        else "manual"
    )
    if getattr(view, "_v2_section_enabled", False) and getattr(view, "_current_v2_section", None):
        section = str(view._current_v2_section)
    else:
        section = "paper" if account_kind == "paper" else "positions"

    current_tab_widget = (
        view.portfolio_detail_tabs.currentWidget()
        if hasattr(view, "portfolio_detail_tabs")
        else None
    )
    right_tab_key = ""
    if current_tab_widget is getattr(view, "_audit_tab_widget", None):
        right_tab_key = "audit"
    else:
        for key, widget in getattr(view, "_portfolio_detail_tab_widgets", {}).items():
            if widget is current_tab_widget:
                right_tab_key = key
                break

    stress_tab_index = (
        int(view.stress_workspace_tabs.currentIndex())
        if hasattr(view, "stress_workspace_tabs")
        else 0
    )

    position_id: str | None = None
    stock_code = ""
    has_selection = False
    holding_id = ""
    revision_number: int | None = None
    paper_snapshot_date = ""
    paper_snapshot_id = ""

    if account_kind == "manual":
        position = view._selected_position_for_current_row()
        if position is not None:
            has_selection = True
            pid = str(getattr(position, "position_id", "") or "").strip()
            position_id = pid or None
            stock_code = str(getattr(position, "stock_code", "") or "").strip()
        else:
            stock_code = str(getattr(view, "selected_stock_code", "") or "").strip()
    elif account_kind == "user_declared":
        row = view._selected_user_declared_row()
        if row is not None:
            has_selection = True
            holding_id = str(
                getattr(row, "holding_id", "")
                or getattr(getattr(row, "record", None), "holding_id", "")
                or ""
            ).strip()
            position_id = holding_id or None
            revision_number = getattr(getattr(row, "record", None), "revision_number", None)
            stock_code = str(getattr(row, "stock_code", "") or "").strip()
    elif account_kind == "paper":
        paper_sel = view._selected_paper_snapshot_row()
        if paper_sel is not None:
            has_selection = True
            stock_code, paper_snapshot_date = paper_sel
            readiness = getattr(view, "_paper_readiness", None)
            paper_snapshot_id = str(getattr(readiness, "latest_snapshot_id", "") or "").strip()

    ud_widget = getattr(view, "user_declared_research_widget", None)
    scroll = {
        "page": (
            int(view.portfolio_advanced_scroll.verticalScrollBar().value())
            if hasattr(view, "portfolio_advanced_scroll")
            else 0
        ),
        "positions_table": (
            int(view.positions_table.verticalScrollBar().value())
            if hasattr(view, "positions_table")
            else 0
        ),
        "paper_snapshot_table": (
            int(view.paper_snapshot_table.verticalScrollBar().value())
            if hasattr(view, "paper_snapshot_table")
            else 0
        ),
        "paper_scroll": (
            int(view.paper_scroll_area.verticalScrollBar().value())
            if hasattr(view, "paper_scroll_area")
            else 0
        ),
        "user_declared_scroll": (
            int(view.user_declared_research_scroll_area.verticalScrollBar().value())
            if hasattr(view, "user_declared_research_scroll_area")
            else 0
        ),
        "user_declared_table": (
            int(ud_widget.holdings_table.verticalScrollBar().value())
            if ud_widget is not None and hasattr(ud_widget, "holdings_table")
            else 0
        ),
    }

    return {
        "section": section,
        "subtab": {
            "right_widget": right_tab_key,
            "stress_workspace_tabs": stress_tab_index,
        },
        "account_kind": account_kind,
        "position_id": position_id,
        "stock_code": stock_code,
        "has_selection": has_selection,
        "holding_id": holding_id,
        "revision_number": revision_number,
        "paper_snapshot_date": paper_snapshot_date,
        "paper_snapshot_id": paper_snapshot_id,
        "narrow_holding_detail": bool(getattr(view, "_show_narrow_holding_detail", False)),
        "scroll": scroll,
    }


def restore_origin_state(view, state: dict[str, Any]) -> bool:
    """嚴格核對原持倉身份與子分頁狀態；若原部位已異動或移除則 fail closed 回傳 False。"""
    if not isinstance(state, Mapping):
        return False
    account_kind = str(state.get("account_kind") or "").strip()
    if account_kind not in {"manual", "user_declared", "paper"}:
        return False
    section = str(state.get("section") or "").strip()
    if not section:
        section = "paper" if account_kind == "paper" else "positions"
    subtab = state.get("subtab") if isinstance(state.get("subtab"), Mapping) else {}
    right_tab_key = str(subtab.get("right_widget") or "").strip()
    stress_tab_idx = subtab.get("stress_workspace_tabs")
    stock_code = str(state.get("stock_code") or "").strip()
    position_id = state.get("position_id")
    expected_pid = str(position_id).strip() if position_id is not None else ""
    has_selection = bool(state.get("has_selection"))

    target_row: int | None = None
    if account_kind == "manual":
        if has_selection:
            if not stock_code or not view.positions_model:
                return False
            df = view.positions_model.getDataFrame()
            if "證券代號" not in df.columns:
                return False
            matches: list[int] = []
            for row_idx in range(len(df)):
                if view.positions_table.isRowHidden(row_idx):
                    continue
                row_code = str(df.iloc[row_idx].get("證券代號", "") or "").strip()
                if row_code != stock_code:
                    continue
                pos = view._position_for_table_row(df, row_idx)
                if expected_pid:
                    pos_pid = str(getattr(pos, "position_id", "") or "").strip()
                    if pos is not None and pos_pid == expected_pid:
                        matches.append(row_idx)
                else:
                    matches.append(row_idx)
            if len(matches) != 1:
                return False
            target_row = matches[0]
    elif account_kind == "user_declared":
        ud_widget = getattr(view, "user_declared_research_widget", None)
        if ud_widget is None:
            return False
        if has_selection:
            expected_hid = str(state.get("holding_id") or expected_pid).strip()
            expected_rev = state.get("revision_number")
            model = ud_widget.table_model
            matches = []
            for row_idx in range(model.rowCount()):
                row = model.row_at(row_idx)
                if row is None or row.stock_code != stock_code:
                    continue
                row_hid = str(
                    getattr(row, "holding_id", "")
                    or getattr(getattr(row, "record", None), "holding_id", "")
                    or ""
                ).strip()
                if expected_hid and row_hid != expected_hid:
                    continue
                if expected_rev is not None and row.record.revision_number != expected_rev:
                    continue
                matches.append(row_idx)
            if len(matches) != 1:
                return False
            target_row = matches[0]
    elif account_kind == "paper":
        if has_selection:
            model = view.paper_snapshot_table.model()
            if model is None or not hasattr(model, "getDataFrame") or not stock_code:
                return False
            expected_snap_id = str(state.get("paper_snapshot_id") or "").strip()
            current_snap_id = str(
                getattr(getattr(view, "_paper_readiness", None), "latest_snapshot_id", "") or ""
            ).strip()
            if expected_snap_id and current_snap_id != expected_snap_id:
                return False
            expected_snap_date = str(state.get("paper_snapshot_date") or "").strip()
            df = model.getDataFrame()
            if "證券代號" not in df.columns:
                return False
            matches = []
            for row_idx in range(len(df)):
                row_code = str(df.iloc[row_idx].get("證券代號", "") or "").strip()
                if row_code != stock_code:
                    continue
                if expected_snap_date:
                    row_date = str(df.iloc[row_idx].get("日期", "") or "").strip()
                    if row_date != expected_snap_date:
                        continue
                matches.append(row_idx)
            if len(matches) != 1:
                return False
            target_row = matches[0]

    if not view.isVisible():
        view._preserve_state_on_next_show = True

    if getattr(view, "_v2_section_enabled", False) and section in view._V2_SECTION_TAB_KEYS:
        preferred = right_tab_key if right_tab_key else None
        if not view._activate_v2_section(
            section,
            account=account_kind,
            preferred_tab=preferred,
            defer_sync=True,
        ):
            return False
    else:
        account_index = view.portfolio_account_selector.findData(account_kind)
        if account_index >= 0 and view.portfolio_account_selector.currentIndex() != account_index:
            view.portfolio_account_selector.setCurrentIndex(account_index)
        if right_tab_key:
            view._set_portfolio_detail_tab(right_tab_key)

    if (
        isinstance(stress_tab_idx, int)
        and hasattr(view, "stress_workspace_tabs")
        and 0 <= stress_tab_idx < view.stress_workspace_tabs.count()
    ):
        view.stress_workspace_tabs.setCurrentIndex(stress_tab_idx)

    if account_kind == "manual":
        if has_selection and target_row is not None and view.positions_model is not None:
            view.positions_table.selectRow(target_row)
            view._on_position_selected(view.positions_model.index(target_row, 0))
            view._show_narrow_holding_detail = bool(state.get("narrow_holding_detail", False))
            view._sync_holding_detail_visibility()
        else:
            selection = view.positions_table.selectionModel()
            if selection is not None:
                selection.clearSelection()
            view.selected_stock_code = ""
            if hasattr(view, "btn_stock_research"):
                view.btn_stock_research.setEnabled(False)
            view._show_narrow_holding_detail = False
            view._render_selected_position_presentation()
    elif account_kind == "user_declared":
        ud_widget = view.user_declared_research_widget
        if has_selection and target_row is not None:
            ud_widget.holdings_table.selectRow(target_row)
            ud_widget._on_row_selected(ud_widget.table_model.index(target_row, 0))
        else:
            ud_widget.holdings_table.clearSelection()
            ud_widget._clear_selection_state()
        view._sync_user_declared_research_actions()
    elif account_kind == "paper":
        if has_selection and target_row is not None:
            model = view.paper_snapshot_table.model()
            view.paper_snapshot_table.selectRow(target_row)
            if model is not None:
                view.paper_snapshot_table.setCurrentIndex(model.index(target_row, 0))
        else:
            view.paper_snapshot_table.clearSelection()
        view._sync_paper_research_actions()

    scroll = state.get("scroll") if isinstance(state.get("scroll"), Mapping) else {}

    def _apply_scroll() -> None:
        if getattr(view, "_closing", False):
            return
        ud_w = getattr(view, "user_declared_research_widget", None)
        targets = (
            ("page", getattr(view, "portfolio_advanced_scroll", None)),
            ("positions_table", getattr(view, "positions_table", None)),
            ("paper_snapshot_table", getattr(view, "paper_snapshot_table", None)),
            ("paper_scroll", getattr(view, "paper_scroll_area", None)),
            ("user_declared_scroll", getattr(view, "user_declared_research_scroll_area", None)),
            (
                "user_declared_table",
                getattr(ud_w, "holdings_table", None) if ud_w is not None else None,
            ),
        )
        for key, widget in targets:
            val = scroll.get(key)
            if isinstance(val, int) and widget is not None and hasattr(widget, "verticalScrollBar"):
                widget.verticalScrollBar().setValue(val)

    _apply_scroll()
    QTimer.singleShot(0, view, _apply_scroll)
    return True
