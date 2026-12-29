"""PortfolioView V2 工作區外殼、分頁路由與區段非同步讀取佇列。

由 ``ui_qt.views.portfolio_view`` 拆出；保持 showEvent/hideEvent 與
Qt Slot 留在 PortfolioView 上，以明確依賴與 callback 驅動子分頁。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QSignalBlocker, QTimer, Qt
from PySide6.QtWidgets import (
    QBoxLayout,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListView,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.portfolio.data_readers import _PortfolioSectionRead
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel
from ui_qt.workers.task_worker import TaskWorker


def _mount_v2_workspace(view) -> None:
    """重用原 view 與資料服務，將日常持倉、交易與 Paper 健康放進同一層頁籤。"""
    if view._v2_workspace_mounted:
        return
    view._v2_workspace_mounted = True
    tabs = view.portfolio_detail_tabs
    with QSignalBlocker(tabs):
        holdings = QWidget()
        layout = QVBoxLayout(holdings)
        page_layout = view._portfolio_page_layout
        page_layout.removeItem(view.portfolio_dashboard_layout)
        view.portfolio_dashboard_layout.setParent(None)
        summary_strip = QFrame()
        view._holding_summary_strip = summary_strip
        summary_strip.setObjectName("portfolioKpiStrip")
        summary_strip.setStyleSheet(
            f"QFrame#portfolioKpiStrip {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        for card in view._portfolio_metric_cards:
            card.setMinimumHeight(46)
            card.title_label.setWordWrap(True)
            card.value_label.setWordWrap(True)
            card.value_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 14px; font-weight: 700;"
            )
            card.layout().setContentsMargins(8, 4, 8, 4)
            card.setStyleSheet(
                f"QFrame#portfolioMetricCard {{ background: transparent; "
                f"border: 0; border-right: 1px solid {MIDNIGHT_ANALYST.border}; }}"
            )
        view.card_invested.title_label.setText("投入金額（毛額）")
        view.card_pnl.title_label.setText("已實現損益（毛額）")
        view.portfolio_dashboard_layout.setContentsMargins(4, 2, 4, 2)
        view.portfolio_dashboard_layout.setSpacing(4)
        summary_strip.setLayout(view.portfolio_dashboard_layout)
        layout.addWidget(summary_strip)
        view.active_positions_summary_label.hide()
        # 選股只分割明細區，快篩、缺價提示與總覽圖維持全寬。
        view._holding_overview = QWidget(holdings)
        overview_layout = QVBoxLayout(view._holding_overview)
        overview_layout.setContentsMargins(0, 0, 0, 0)
        overview_layout.setSpacing(8)
        for widget in (view._holding_search, view.positions_missing_quote_banner, view.portfolio_visual_strip):
            hidden = widget.isHidden()
            overview_layout.addWidget(widget)
            widget.setVisible(not hidden)
        layout.addWidget(view._holding_overview)
        layout.addWidget(view.manual_account_panel)
        layout.addWidget(view.floating_pnl_distribution_group)
        layout.addStretch(1)
        tabs.insertTab(0, holdings, "持倉部位")
        view._portfolio_detail_tab_widgets["holdings"] = holdings

        health = QWidget()
        health_layout = QVBoxLayout(health)
        health_layout.addWidget(view.paper_health_group, 1)
        if view._saved_health_drawer is not None:
            health_layout.addWidget(view._saved_health_drawer)
        view._portfolio_detail_tab_widgets["paper_health"] = health
        view._portfolio_detail_tab_widgets["audit"] = view._audit_tab_widget
        tabs.insertTab(tabs.indexOf(view._portfolio_detail_tab_widgets["paper"]) + 1, health, "持倉健康")
        tabs.setTabText(tabs.indexOf(view._portfolio_detail_tab_widgets["paper"]), "帳戶概覽")
        tabs.setTabText(tabs.indexOf(view._portfolio_detail_tab_widgets["allocation"]), "配置研究")
        tabs.tabBar().moveTab(tabs.indexOf(view._portfolio_detail_tab_widgets["stress"]), 2)
        tabs.setUsesScrollButtons(True)

    view.position_focus_label.hide()
    view._positions_list_title.hide()
    view.btn_stock_research.hide()
    view.selected_stock_inspector_card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
    view.selected_stock_inspector_card.installEventFilter(view)
    view.selected_stock_inspector_card.hide()
    view.positions_workspace_layout.setAlignment(view.manual_positions_list_panel, Qt.AlignTop)
    view.positions_workspace_layout.setAlignment(view.selected_stock_inspector_card, Qt.AlignTop)
    view._inspector_body_layout.setDirection(QBoxLayout.TopToBottom)
    view._inspector_body_layout.setStretch(0, 0)
    view._inspector_body_layout.setStretch(1, 0)
    view.trade_filter_input.show()
    view.trade_filter_apply_btn.show()
    source_panel = CollapsibleSectionPanel("來源與完整數值", collapsed=True)
    source_panel.content_layout.addWidget(view.position_detail_group)
    view._inspector_root.addWidget(source_panel)
    audit_layout = view._audit_tab_widget.layout()
    assert isinstance(audit_layout, QVBoxLayout)
    audit_layout.insertWidget(0, view._paper_evidence_panel)
    view._mount_product_paper_summary()
    view.position_action_layout.removeWidget(view.btn_record_trade)
    fixed_header = QWidget()
    header_layout = QVBoxLayout(fixed_header)
    header_layout.setContentsMargins(12, 8, 12, 2)
    header_layout.setSpacing(5)
    page_layout.removeItem(view.portfolio_title_layout)
    view._v2_header_grid = QGridLayout()
    view._v2_header_grid.setContentsMargins(0, 0, 0, 0)
    view._v2_header_grid.setSpacing(6)
    header_layout.addLayout(view._v2_header_grid)
    header_layout.addWidget(view.portfolio_v2_identity_banner)
    outer_layout = view.layout()
    assert isinstance(outer_layout, QVBoxLayout)
    outer_layout.insertWidget(0, fixed_header)
    view.btn_switch_to_allocation.hide()
    view._paper_overview_intro.hide()
    view.paper_status_cards.hide()
    view.paper_overview_metrics.show()
    view.paper_tools_panel.set_collapsed(True)
    view._paper_overview_layout.addStretch()
    snapshot_model = view.paper_snapshot_table.model()
    view._sync_product_paper_snapshot_layout(snapshot_model is not None and snapshot_model.rowCount() > 0)
    view._render_position_health()
    view.portfolio_account_selector.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    view.portfolio_account_selector.setMinimumContentsLength(8)
    view.portfolio_account_selector.setItemText(view.portfolio_account_selector.findData("manual"), "手動登錄帳")
    view.portfolio_account_selector.setItemText(view.portfolio_account_selector.findData("user_declared"), "聲明持倉研究")
    selector_view = view.portfolio_account_selector.view()
    if isinstance(selector_view, QListView):
        selector_view.setRowHidden(view.portfolio_account_selector.findData("paper"), True)
    view._holding_full_columns.show()
    view._configure_holding_columns()
    view._apply_positions_filter()


def _mount_product_paper_summary(view) -> None:
    layout = view._paper_overview_layout
    layout.removeItem(view.paper_workspace_columns)
    view.paper_workspace_columns.setParent(None)
    layout.insertLayout(layout.indexOf(view.paper_tools_panel), view.paper_workspace_columns)
    layout.removeWidget(view.paper_tools_panel)
    layout.addWidget(view.paper_tools_panel)
    view.paper_chart_selector = QComboBox()
    view.paper_chart_selector.setAccessibleName("切換模擬帳圖表")
    view.paper_chart_selector.addItem("淨值走勢", "nav")
    view.paper_chart_selector.addItem("持倉權重", "weights")
    view.paper_chart_selector.currentIndexChanged.connect(view._sync_product_paper_charts)
    view.paper_chart_selector.hide()

    view.paper_chart_switcher = QWidget()
    switcher_layout = QHBoxLayout(view.paper_chart_switcher)
    switcher_layout.setContentsMargins(0, 0, 0, 0)
    switcher_layout.setSpacing(6)
    switcher_label = QLabel("圖表檢視：")
    switcher_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted};")
    switcher_layout.addWidget(switcher_label)
    view._paper_chart_buttons: dict[str, QPushButton] = {}
    for chart_key, label_text in (("nav", "淨值走勢"), ("weights", "持倉權重")):
        btn = QPushButton(label_text)
        btn.setCheckable(True)
        btn.setProperty("variant", "secondary")
        btn.clicked.connect(lambda _checked=False, k=chart_key: view._select_paper_chart(k))
        switcher_layout.addWidget(btn)
        view._paper_chart_buttons[chart_key] = btn
    switcher_layout.addStretch()
    layout.insertWidget(layout.indexOf(view.paper_charts_layout), view.paper_chart_switcher)

    notice = QHBoxLayout()
    view.paper_nav_notice = QLabel()
    view.paper_nav_notice.setWordWrap(True)
    notice.addWidget(view.paper_nav_notice, 1)
    view.paper_open_audit_button = QPushButton("查看資料稽核")
    view.paper_open_audit_button.setProperty("variant", "secondary")
    view.paper_open_audit_button.clicked.connect(lambda: view._set_portfolio_detail_tab("audit"))
    notice.addWidget(view.paper_open_audit_button)
    layout.insertLayout(layout.indexOf(view.paper_overview_metrics) + 1, notice)

    view.paper_readiness_summary_label.hide()
    view.audit_freshness_label.hide()
    evidence = view._paper_evidence_panel.layout()
    assert isinstance(evidence, QVBoxLayout)
    view.paper_audit_overall = QLabel()
    view.paper_audit_overall.setWordWrap(True)
    evidence.insertWidget(0, view.paper_audit_overall)
    grid = QGridLayout()
    grid.setColumnStretch(1, 1)
    view._paper_audit_values: dict[str, QLabel] = {}
    for row, (name, action, action_label, tooltip) in enumerate((
        ("帳戶快照", view.btn_refresh_paper, "重讀全部", "只讀重讀帳戶快照、行情、等權基準、成本帳與週報，不會寫入資料。"),
        ("持倉行情", None, "", ""),
        ("等權基準", view.btn_build_paper_benchmark, "預覽等權基準", view.btn_build_paper_benchmark.toolTip()),
        ("成交成本帳", view.btn_import_paper_fills, "匯入成交 CSV", view.btn_import_paper_fills.toolTip()),
        ("週報", view.btn_refresh_paper_weekly, "計算週報", view.btn_refresh_paper_weekly.toolTip()),
    )):
        name_label = QLabel(name)
        grid.addWidget(name_label, row, 0, Qt.AlignVCenter)
        value = QLabel("未知")
        value.setWordWrap(True)
        value.setTextInteractionFlags(Qt.TextSelectableByMouse)
        value.setAccessibleName(f"{name}狀態")
        grid.addWidget(value, row, 1)
        view._paper_audit_values[name] = value
        if action is not None:
            button = QPushButton(action_label)
            button.setProperty("variant", "secondary")
            button.setToolTip(tooltip)
            button.clicked.connect(action.click)
            grid.addWidget(button, row, 2)
    evidence.insertLayout(1, grid)
    view._render_product_paper_audit(getattr(view, "_paper_readiness", None))
    weekly = getattr(view, "_paper_weekly_evidence", None)
    if weekly is not None:
        view._render_paper_weekly_evidence(weekly)
    view._sync_product_paper_charts()


def _layout_v2_header(view) -> None:
    compact = view.width() < 760
    if getattr(view, "_v2_compact_header", None) != compact:
        view._v2_compact_header = compact
        grid = view._v2_header_grid
        title, select, basis, trade, monitor, info = (
            view._portfolio_title, view.portfolio_account_selector, view.account_basis_pill,
            view.btn_record_trade, view._portfolio_monitor_menu_button, view._portfolio_info_button,
        )
        for widget in (title, select, basis, trade, monitor, info):
            view.portfolio_title_layout.removeWidget(widget)
            grid.removeWidget(widget)
        grid.setColumnStretch(2, 1)
        grid.addWidget(title, 0, 0, 1, 2 if compact else 1)
        grid.addWidget(select, 1 if compact else 0, 0 if compact else 1, 1, 3 if compact else 1)
        grid.addWidget(basis, 2 if compact else 0, 0 if compact else 2, 1, 3 if compact else 1)
        grid.addWidget(trade, 1 if compact else 0, 3, 1, 2 if compact else 1)
        grid.addWidget(monitor, 0, 3 if compact else 4)
        grid.addWidget(info, 0, 4 if compact else 5)
    view.account_basis_pill.setVisible(view._current_v2_section == "positions")


def _sync_v2_workspace_tabs(view, section: str, account: object, tab_key: str) -> None:
    tabs = view.portfolio_detail_tabs
    allowed = view._V2_SECTION_TAB_KEYS[section]
    if getattr(view, "_v2_workspace_mounted", False) and section == "positions":
        if account == "user_declared":
            allowed = ("declared",)
        else:
            allowed = ("holdings", "transactions", "stress")
            if tab_key in ("monitor", "chip"):
                allowed += (tab_key,)
    for key, widget in view._portfolio_detail_tab_widgets.items():
        index = tabs.indexOf(widget)
        if index >= 0:
            tabs.setTabVisible(index, key in allowed)


def _apply_portfolio_account_context(view, account: object) -> None:
    """更新既有帳種說明與進階區顯示，不執行帳本操作。"""
    labels = {
        "manual": "目前查看手動登錄帳；未核券商成交。成本為成交毛額，費稅另列；不合併聲明或 Paper 總值。",
        "user_declared": "目前查看聲明研究帳；成本為使用者聲明，估值日期逐列顯示。非成交證明；不合併手動或 Paper 總值。",
        "paper": "目前查看 Paper 模擬帳；估值／成本／turnover 沿原收據，缺件保持未知。非實盤績效；不合併其他帳總值。",
    }
    account_label = labels.get(account) if isinstance(account, str) else None
    view.portfolio_account_context_label.setText(
        account_label or "帳本未知；不能判讀總值。"
    )
    if hasattr(view, "account_basis_pill"):
        basis_map = {
            "manual": "手動登錄・未同步券商｜毛額未扣費稅",
            "user_declared": "口徑：使用者聲明研究帳（未核成交）｜未知不填 0",
            "paper": "口徑：Paper 模擬帳（依原收據）｜未知不填 0",
        }
        view.account_basis_pill.setText(
            basis_map.get(account, "口徑：帳本未知｜未知不填 0")
            if isinstance(account, str)
            else "口徑：帳本未知｜未知不填 0"
        )
    view._toggle_advanced_portfolio(
        view._v2_section_enabled or account != "manual"
    )


def _select_portfolio_account(view, _index: int = 0) -> None:
    """只切換既有分帳工作區，不讀取或寫入另一帳的資料。"""

    account = view.portfolio_account_selector.currentData()
    if view._v2_section_enabled and not view._v2_section_transition:
        section = "paper" if account == "paper" else "positions"
        preferred_tab = {
            "user_declared": "declared",
            "paper": "paper",
        }.get(account)
        view._activate_v2_section(
            section,
            account=account,
            preferred_tab=preferred_tab,
        )
        return

    view._apply_portfolio_account_context(account)
    if not view._v2_section_enabled and account != "manual":
        target_key = "declared" if account == "user_declared" else "paper"
        view._set_portfolio_detail_tab(target_key)


def select_v2_section(view, section: str, *, defer_sync: bool = False) -> bool:
    """選取 V2 投資分區，沿用既有子頁並依分區隱藏其他頁。"""

    account_by_section = {
        "positions": "manual",
        "paper": "paper",
        "journal": "manual",
    }
    if section not in view._V2_SECTION_TAB_KEYS:
        return False
    return view._activate_v2_section(
        section,
        account=account_by_section[section],
        defer_sync=defer_sync,
    )


def _activate_v2_section(
    view,
    section: str,
    *,
    account: object,
    preferred_tab: str | None = None,
    defer_sync: bool = False,
) -> bool:
    allowed_keys = view._V2_SECTION_TAB_KEYS.get(section)
    if not allowed_keys:
        return False

    view._v2_section_enabled = True
    view._v2_section_transition = True
    try:
        mount = getattr(view, "_mount_v2_workspace", None)
        if callable(mount):
            mount()
        account_index = view.portfolio_account_selector.findData(account)
        if (
            account_index >= 0
            and view.portfolio_account_selector.currentIndex() != account_index
        ):
            previous_blocked = view.portfolio_account_selector.blockSignals(True)
            try:
                view.portfolio_account_selector.setCurrentIndex(account_index)
            finally:
                view.portfolio_account_selector.blockSignals(previous_blocked)

        view._current_v2_section = section
        tab_key = preferred_tab
        if tab_key not in allowed_keys:
            tab_key = view._last_v2_tab_by_section.get(section)
        if tab_key not in allowed_keys:
            tab_key = allowed_keys[0]
        if section == "positions":
            if account == "user_declared":
                tab_key = "declared"
            elif tab_key == "declared":
                tab_key = "holdings"
        # Avoid a top-level layout pass per header control and account card.
        scroll = getattr(view, "portfolio_advanced_scroll", None)
        page = scroll.widget() if scroll is not None else None
        batch = (
            page is not None and page.isVisible()
            and section == "positions" and account == "manual"
            and view.manual_account_panel.isHidden()
        )
        if batch:
            page.hide()
        # 頁首已移出捲動區。切換帳戶時合併標題、選單、交易鈕的版面計算。
        header = view._v2_header_grid.parentWidget() if batch and hasattr(view, "_v2_header_grid") else None
        header_layout = header.layout() if header is not None else None
        suspend_header = header_layout is not None and header_layout.isEnabled()
        try:
            if suspend_header and header_layout is not None:
                header_layout.setEnabled(False)
            _sync_v2_workspace_tabs(view, section, account, tab_key)
            view._apply_portfolio_account_context(account)
        finally:
            if suspend_header and header_layout is not None:
                header_layout.setEnabled(True)
                header_layout.invalidate()
            if batch:
                page.show()
        sync_groups = getattr(view, "_sync_detail_group_availability", None)
        if callable(sync_groups):
            sync_groups()
        if tab_key is None or not view._set_portfolio_detail_tab(tab_key):
            return False
        view._last_v2_tab_by_section[section] = tab_key
        view._set_v2_identity_banner(section, account)
        if hasattr(view, "_set_portfolio_splitter_default_sizes"):
            view._set_portfolio_splitter_default_sizes()
        if getattr(view, "_v2_workspace_mounted", False):
            QTimer.singleShot(0, view, lambda: view._apply_responsive_layout(force=True))
        view.v2SectionChanged.emit(section)
        return True
    finally:
        view._v2_section_transition = False
        if getattr(view, "async_refresh", False) and not defer_sync:
            view._sync_secondary_tab()


def _set_v2_identity_banner(view, section: str, account: object) -> None:
    if section == "paper":
        text = "Paper 模擬｜不會下單"
        current = view.portfolio_detail_tabs.currentWidget()
        allocation = view._portfolio_detail_tab_widgets.get("allocation")
        result = getattr(view, "_paper_readiness", None)
        if allocation is not None and current is allocation:
            text = "配置研究｜依選定的原封存帳本與快照。"
        elif result is not None and result.latest_snapshot_date and current is not view._portfolio_detail_tab_widgets.get("paper"):
            account_id = getattr(view.paper_readiness_service, "portfolio_id", None)
            text += f"　{account_id or '帳戶未知'}｜快照日 {result.latest_snapshot_date}"
    elif section == "journal":
        text = "研究紀錄與覆盤：Journal／生命週期研究，不代表手動持倉或 Paper 帳本。"
    elif account == "user_declared":
        text = "使用者聲明研究帳，未與券商同步；不代表成交證明或手動持倉。"
    else:
        text = "手動紀錄持倉，未與券商同步"
    if section == "paper":
        border_style = f"1px solid {MIDNIGHT_ANALYST.accent}"
        bg_style = "rgba(79, 183, 229, 0.10)"
    elif account == "user_declared":
        border_style = f"1px solid {MIDNIGHT_ANALYST.status_warning}"
        bg_style = "rgba(246, 180, 75, 0.10)"
    else:
        border_style = f"1px solid {MIDNIGHT_ANALYST.border}"
        bg_style = MIDNIGHT_ANALYST.surface_2
    view.portfolio_v2_identity_banner.setText(text)
    view.portfolio_v2_identity_banner.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; "
        f"background-color: {bg_style}; "
        f"border: {border_style}; "
        "border-radius: 6px; padding: 4px 8px; font-weight: 600;"
    )
    view.portfolio_v2_identity_banner.setVisible(section != "positions" or account != "manual")


def _set_portfolio_detail_tab(view, tab_key: str) -> bool:
    if tab_key == "audit":
        widget = getattr(view, "_audit_tab_widget", None)
    else:
        widget = view._portfolio_detail_tab_widgets.get(tab_key)
    if widget is None or view.portfolio_detail_tabs.indexOf(widget) < 0:
        return False
    idx = view.portfolio_detail_tabs.indexOf(widget)
    if idx >= 0 and not view.portfolio_detail_tabs.isTabVisible(idx):
        view.portfolio_detail_tabs.setTabVisible(idx, True)
    view.portfolio_detail_tabs.setCurrentWidget(widget)
    sync = getattr(view, "_sync_detail_group_buttons", None)
    if callable(sync):
        sync(tab_key)
    return True


def _activate_portfolio_detail_group(view, group_key: str) -> None:
    account = (
        view.portfolio_account_selector.currentData()
        if hasattr(view, "portfolio_account_selector")
        else "manual"
    )
    if group_key == "trade_review":
        if account == "user_declared":
            target = "declared"
        elif getattr(view, "_current_v2_section", None) == "journal":
            target = "journal"
        else:
            target = "transactions"
    elif group_key == "health_monitor":
        target = "monitor"
    elif group_key == "stress":
        target = "stress"
    elif group_key == "audit":
        target = "audit"
    else:
        return
    if view._v2_section_enabled and target != "audit":
        allowed = view._V2_SECTION_TAB_KEYS.get(view._current_v2_section, ())
        if target not in allowed:
            return
    view._set_portfolio_detail_tab(target)


def _sync_detail_group_buttons(view, tab_key: str | None) -> None:
    buttons = getattr(view, "_detail_group_buttons", None)
    if not buttons:
        return
    group_map = {
        "transactions": "trade_review",
        "journal": "trade_review",
        "declared": "trade_review",
        "monitor": "health_monitor",
        "chip": "health_monitor",
        "lifecycle": "health_monitor",
        "stress": "stress",
        "audit": "audit",
    }
    active_group = group_map.get(tab_key or "", "")
    for gkey, btn in buttons.items():
        btn.setChecked(gkey == active_group)


def _sync_detail_group_availability(view) -> None:
    """不因點選分組而暗中切換至另一分帳。"""
    buttons = getattr(view, "_detail_group_buttons", {})
    if not view._v2_section_enabled:
        for button in buttons.values():
            button.setEnabled(True)
        return
    allowed = view._V2_SECTION_TAB_KEYS.get(view._current_v2_section, ())
    targets = {
        "trade_review": any(key in allowed for key in ("transactions", "journal", "declared")),
        "health_monitor": "monitor" in allowed,
        "stress": "stress" in allowed,
        "audit": True,
    }
    for key, button in buttons.items():
        button.setEnabled(targets.get(key, False))
        button.setToolTip("" if button.isEnabled() else "此功能位於其他投資分區，請先使用主導覽切換。")


def _on_portfolio_detail_tab_changed(view, index: int) -> None:
    if getattr(view, "async_refresh", False) and not view._v2_section_transition:
        view._sync_secondary_tab()
    if index >= 0 and hasattr(view, "portfolio_detail_tabs"):
        widget = view.portfolio_detail_tabs.widget(index)
        sync = getattr(view, "_sync_detail_group_buttons", None)
        if widget is getattr(view, "_audit_tab_widget", None) and not view._v2_section_enabled:
            if callable(sync):
                sync("audit")
            return
        current_key = next(
            (
                key
                for key, candidate in view._portfolio_detail_tab_widgets.items()
                if candidate is widget
            ),
            None,
        )
        if callable(sync):
            sync(current_key)
    if not view._v2_section_enabled or view._v2_section_transition or index < 0:
        return
    widget = view.portfolio_detail_tabs.widget(index)
    tab_key = next(
        (
            key
            for key, candidate in view._portfolio_detail_tab_widgets.items()
            if candidate is widget
        ),
        None,
    )
    if tab_key is None:
        return
    section = view._portfolio_detail_tab_sections.get(tab_key)
    if section is None:
        return
    if section != view._current_v2_section:
        account = {
            "paper": "paper",
            "paper_health": "paper",
            "allocation": "paper",
            "audit": "paper",
            "declared": "user_declared",
        }.get(tab_key, "manual")
        view._activate_v2_section(
            section,
            account=account,
            preferred_tab=tab_key,
        )
        return
    view._last_v2_tab_by_section[section] = tab_key
    if getattr(view, "_v2_workspace_mounted", False):
        with QSignalBlocker(view.portfolio_detail_tabs):
            view._sync_v2_workspace_tabs(
                section, view.portfolio_account_selector.currentData(), tab_key
            )
        view._set_v2_identity_banner(section, view.portfolio_account_selector.currentData())
        QTimer.singleShot(0, view, lambda: view._apply_responsive_layout(force=True))
    if hasattr(view, "_set_portfolio_splitter_default_sizes"):
        view._set_portfolio_splitter_default_sizes()


def _toggle_advanced_portfolio(view, expanded: bool) -> None:
    """切換持倉進階工作區；不改變任何既有資料或 identity。"""

    view._advanced_details_visible = bool(expanded)
    view.toggle_advanced_portfolio_btn.blockSignals(True)
    view.toggle_advanced_portfolio_btn.setChecked(bool(expanded))
    view.toggle_advanced_portfolio_btn.blockSignals(False)
    view._apply_portfolio_advanced_visibility()
    if not getattr(view, "_v2_section_transition", False):
        view._sync_secondary_tab()


def _current_secondary_tab(view) -> str | None:
    if not view.async_refresh or view._closing or not view.isVisible():
        return None
    if not view._v2_section_enabled and not view._advanced_details_visible:
        return None
    widget = view.portfolio_detail_tabs.currentWidget()
    if widget is view._audit_tab_widget:
        return "audit"
    return next((key for key, page in view._portfolio_detail_tab_widgets.items() if page is widget), None)


def _sync_secondary_tab(view) -> None:
    if view._v2_section_transition:
        return
    tab = view._current_secondary_tab()
    if tab == view._visible_secondary_tab:
        return
    if view._visible_secondary_tab is not None:
        view._discard_pending_position_health_focus("已切換持倉分頁")
    view._leave_secondary_tab()
    view._visible_secondary_tab = tab
    if tab is not None:
        from ui_qt import perf_trace
        perf_trace.count("portfolio_sync_secondary_tab")
        perf_trace.count(f"portfolio_secondary_tab:{tab}")
    if tab == "transactions":
        view._load_trades_history()
    elif tab == "journal":
        view._load_journal_entries()
    elif tab == "declared":
        view.user_declared_research_widget.refresh_research()
    elif tab in ("paper", "audit"):
        view._refresh_paper_account()
    elif tab == "paper_health":
        view._load_position_health()
    elif tab == "stress":
        view._load_stress_history()
        view._load_stress_lab(portfolio=view._last_portfolio_dto)
    elif tab in ("monitor", "chip", "lifecycle"):
        view._update_monitoring_tab(view._last_portfolio_dto)


def _leave_secondary_tab(view) -> None:
    if not view.async_refresh:
        return
    if view._visible_secondary_tab == "transactions":
        view._cancel_trade_history_requests()
        view._trade_history_applied_filter = None
    elif view._visible_secondary_tab == "declared":
        # 分點及研究紀錄返回前，restore_origin_state 仍須比對原列與修訂版。
        host = view.window()
        if getattr(host, "_opening_broker_origin", False) or getattr(host, "_opening_portfolio_timeline", False):
            view.user_declared_research_widget.cancel_refresh(preserve_rows=True)
        else:
            view.user_declared_research_widget.cancel_refresh()
    view._visible_secondary_tab = None
    keys = set(view._section_reads) | {
        running_key for running_key, _ in view._section_workers.values()
    }
    for key in tuple(keys):
        view._cancel_section_read(key)


def _queue_section_read(
    view,
    key: str,
    read: Callable[[], object],
    render: Callable[[Any], None],
    show_error: Callable[[str], None],
) -> None:
    if view._closing:
        return
    view._cancel_section_read(key)
    view._section_reads[key] = _PortfolioSectionRead(read, render, show_error)
    if not any(running_key == key for running_key, _ in view._section_workers.values()):
        view._start_section_read(key)


def _cancel_section_read(view, key: str) -> None:
    view._section_reads.pop(key, None)
    for worker, (running_key, _) in tuple(view._section_workers.items()):
        if running_key == key:
            try:
                worker.cancel(cooperative=True, wait=False)
            except RuntimeError:
                view._section_workers.pop(worker, None)


def _start_section_read(view, key: str) -> None:
    if view._closing:
        return
    request = view._section_reads.get(key)
    if request is None:
        return
    worker = TaskWorker(request.read)
    view._section_workers[worker] = (key, request)
    worker.finished.connect(view._on_section_read_result)
    worker.error.connect(view._on_section_read_error)
    worker.native_thread_finished.connect(view._on_section_read_stopped)
    try:
        worker.start()
    except Exception as exc:  # noqa: BLE001 - 啟動失敗也須清除讀取中狀態
        view._section_workers.pop(worker, None)
        view._section_reads.pop(key, None)
        try:
            worker.deleteLater()
        except RuntimeError:
            pass
        if not view._closing:
            request.show_error(str(exc))


def _current_section_read(view) -> _PortfolioSectionRead | None:
    worker = view.sender()
    if view._closing or not isinstance(worker, TaskWorker):
        return None
    running = view._section_workers.get(worker)
    if running is None:
        return None
    key, request = running
    if view._section_reads.get(key) is not request:
        return None
    view._section_reads.pop(key)
    return request


def _on_section_read_result(view, result: object) -> None:
    request = view._current_section_read()
    if request is not None:
        try:
            request.render(result)
        except Exception as exc:  # noqa: BLE001 - 呈現錯誤同樣進入該分頁的失敗狀態
            request.show_error(str(exc))


def _on_section_read_error(view, message: str) -> None:
    request = view._current_section_read()
    if request is not None:
        request.show_error(message)


def _on_section_read_stopped(view) -> None:
    worker = view.sender()
    if not isinstance(worker, TaskWorker):
        return
    running = view._section_workers.pop(worker, None)
    try:
        worker.deleteLater()
    except RuntimeError:
        pass
    if view._closing:
        return
    if running is not None:
        key, request = running
        if view._section_reads.get(key) is request:
            view._section_reads.pop(key, None)
        view._start_section_read(key)


def _apply_portfolio_advanced_visibility(view) -> None:
    """維持日常首屏精簡，讓完整研究資料由明確入口展開。"""

    expanded = bool(getattr(view, "_advanced_details_visible", False))
    manual = view.portfolio_account_selector.currentData() == "manual"
    product = view._v2_workspace_mounted
    section = view._current_v2_section
    if product:
        view._portfolio_title.setText({
            "positions": "持倉管理", "paper": "模擬帳與配置", "journal": "覆盤日誌",
        }.get(section or "", "持倉管理"))
        view._portfolio_account_label.hide()
        view.portfolio_account_selector.setVisible(section == "positions")
        view.account_basis_pill.setVisible(section == "positions")
        view._portfolio_monitor_menu_button.setVisible(section == "positions" and manual)
        view.btn_record_trade.setVisible(section == "positions" and manual)
        view.portfolio_refresh_status_label.setVisible(section == "positions" and manual)
        view.toggle_advanced_portfolio_btn.hide()
    if hasattr(view, "portfolio_detail_group_bar"):
        view.portfolio_detail_group_bar.setVisible(expanded and not product)
    for widget in (
        view.card_net_val, view.card_invested, view.card_pnl, view.card_positions,
        view.floating_pnl_distribution_group,
        view.manual_account_panel,
    ):
        widget.setVisible(manual)
    view.active_positions_summary_label.setVisible(manual and not product)
    for widget in getattr(view, "_portfolio_advanced_widgets", ()):
        widget.setVisible(expanded)
    if hasattr(view, "paper_health_group"):
        v2_allows_health = (
            (not getattr(view, "_v2_section_enabled", False))
            or getattr(view, "_current_v2_section", None) == "paper"
        )
        view.paper_health_group.setVisible(
            expanded
            and view.portfolio_account_selector.currentData() != "user_declared"
            and v2_allows_health
        )
        view.paper_health_group.setSizePolicy(
            QSizePolicy.Expanding, QSizePolicy.Preferred
        )
    if hasattr(view, "portfolio_focus_summary"):
        # 進階正文保留一行脈絡摘要；完整日常摘要仍可用同一切換鈕返回，
        # Paper blocker／評估原因則固定留在正文健康區，不因精簡首屏而消失。
        view.portfolio_focus_summary.setVisible(
            not product and not expanded and manual
        )
    if hasattr(view, "portfolio_compact_context_label"):
        view.portfolio_compact_context_label.setVisible(not product and expanded and manual)
    if hasattr(view, "toggle_advanced_portfolio_btn"):
        view.toggle_advanced_portfolio_btn.setText(
            "隱藏進階：交易歷史／日誌／模擬持倉／壓力測試"
            if expanded
            else "顯示進階：交易歷史／日誌／模擬持倉／壓力測試"
        )
    if hasattr(view, "portfolio_advanced_scroll"):
        view.portfolio_advanced_scroll.updateGeometry()
        view.portfolio_advanced_scroll.widget().adjustSize()
        # 持倉操作列已獨立於 splitter；進階切換也須立即更新操作列方向。
        view._apply_responsive_layout(force=True)
        if view.width() > 0 and not view._portfolio_splitter_user_resized:
            QTimer.singleShot(
                0, view, view._restore_portfolio_splitter_default_sizes
            )
