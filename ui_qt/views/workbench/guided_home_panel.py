"""決策工作台首頁摘要（今日優先查看與候選預覽）建構與渲染。"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app_module.machine_status_classification import MACHINE_STATUS_HUMAN_REVIEW
from app_module.workbench_dtos import WorkbenchDailyEvidence, WorkbenchDashboardDTO
from ui_qt.models.workbench_table_models import GuidedWorkbenchRow
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.workbench.formatters import (
    _candidate_reason_for_symbol,
    _daily_quality_text,
    _guided_compact,
    _guided_is_candidate_item,
    _guided_is_generic_item,
    _guided_is_market_item,
    _guided_is_portfolio_item,
    _guided_join_reasons,
    _guided_status_text,
    _guided_status_tone,
    _guided_warning_text,
    _home_market_reason,
    _home_public_text,
    _optional_date_text,
)
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel, StatusBadge


def build_guided_home(view: Any, parent_layout: QVBoxLayout) -> None:
    """以圖卡並列既有判讀；完整模型與技術欄位留在進階區。"""

    panel, view.guided_home_section_title = view._panel_with_title("今日優先查看")
    view.guided_home_panel = panel
    purpose_layout = QHBoxLayout()
    view.home_purpose_buttons = {}
    for key, label, target in (
        ("market", "看盤勢", "market_explore"),
        ("portfolio", "持倉健康", "portfolio"),
        ("selection", "選股研究", "recommendation"),
        ("stock", "個股研究", "stock_search"),
    ):
        button = QPushButton(label)
        button.setProperty("variant", "secondary")
        button.setAccessibleName(label)
        button.setEnabled(
            view.navigate_to_stock_research_callback is not None
            if target == "stock_search"
            else view._today_action_available(target)
        )
        button.clicked.connect(
            lambda checked=False, route=target: view._open_home_purpose(route)
        )
        purpose_layout.addWidget(button)
        view.home_purpose_buttons[key] = button
    search_layout = QHBoxLayout()
    search_layout.addWidget(QLabel("股票代號"))
    view.home_stock_input = QLineEdit()
    view.home_stock_input.setAccessibleName("個股研究股票代號")
    view.home_stock_input.setPlaceholderText("輸入台股代號，開啟當下研究")
    view.home_stock_input.returnPressed.connect(view._open_home_stock_search)
    search_layout.addWidget(view.home_stock_input, 1)
    view.home_stock_search_button = QPushButton("開啟當下研究")
    view.home_stock_search_button.clicked.connect(view._open_home_stock_search)
    search_layout.addWidget(view.home_stock_search_button)
    search_available = view.navigate_to_stock_research_callback is not None
    view.home_stock_input.setEnabled(search_available)
    view.home_stock_search_button.setEnabled(search_available)
    view.home_stock_search_hint = QLabel(
        "自行搜尋使用當下研究來源；原候選與保存結果仍由原列下鑽。"
    )
    view.home_stock_search_hint.setWordWrap(True)
    view.home_theme_panel = QFrame()
    view.home_theme_panel.setObjectName("homeThemeResearchCard")
    theme_entry_layout = QVBoxLayout(view.home_theme_panel)
    theme_entry_layout.setContentsMargins(9, 7, 9, 7)
    theme_title = QLabel("產業與題材｜所選研究版本")
    theme_title.setProperty("role", "section-title")
    theme_entry_layout.addWidget(theme_title)
    view.home_theme_button = QPushButton("繼續查看產業與題材")
    view.home_theme_button.setObjectName("homeThemeResearchButton")
    view.home_theme_button.setAccessibleName("繼續查看產業與題材研究")
    view.home_theme_button.setProperty("variant", "secondary")
    view.home_theme_button.setToolTip("返回目前題材研究頁；不重新載入或清除所選版本。")
    view.home_theme_button.setEnabled(view.navigate_to_industry_themes_callback is not None)
    view.home_theme_button.clicked.connect(view._open_home_industry_themes)
    view.home_theme_summary_label = QLabel(
        "尚未載入題材研究版本；請先到「產業與題材」選取本機已保存版本。"
    )
    view.home_theme_summary_label.setObjectName("homeThemeResearchSummary")
    view.home_theme_summary_label.setAccessibleName("首頁題材研究版本摘要")
    view.home_theme_summary_label.setWordWrap(True)
    view.home_theme_summary_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    theme_entry_layout.addWidget(view.home_theme_summary_label)
    view.home_theme_observation_label = QLabel("尚無可核的題材強弱觀察；不補行情。")
    view.home_theme_observation_label.setObjectName("homeThemeObservations")
    view.home_theme_observation_label.setWordWrap(True)
    view.home_theme_observation_label.setTextFormat(Qt.PlainText)
    view.home_theme_observation_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
    theme_entry_layout.addWidget(view.home_theme_observation_label)
    theme_entry_layout.addWidget(view.home_theme_button, 0, Qt.AlignLeft)
    view.guided_date_label = QLabel("判讀日期：尚未確認｜資料日期：尚未確認")
    view.guided_date_label.setWordWrap(True)
    view.guided_date_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;"
    )
    panel.layout.addWidget(view.guided_date_label)
    view.guided_conclusion_label = QLabel("判讀結論：尚未確認。")
    view.guided_conclusion_label.setProperty("role", "summary")
    conclusion_font = QFont()
    conclusion_font.setPointSize(16)
    conclusion_font.setBold(True)
    view.guided_conclusion_label.setFont(conclusion_font)
    view.guided_conclusion_label.setWordWrap(True)
    view.guided_conclusion_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; background: {MIDNIGHT_ANALYST.surface_3}; "
        f"border-left: 4px solid {MIDNIGHT_ANALYST.accent}; border-radius: 8px; padding: 10px 12px;"
    )
    panel.layout.addWidget(view.guided_conclusion_label)
    view.guided_next_action_label = QLabel("主要下一步：重新整理目前狀態。")
    view.guided_next_action_label.setWordWrap(True)
    view.guided_next_action_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: 700;"
    )
    panel.layout.addWidget(view.guided_next_action_label)

    view.guided_priority_rows = {}
    view.guided_priority_status_badges = {}
    view.guided_priority_conclusion_labels = {}
    view.guided_priority_reason_labels = {}
    view.guided_priority_action_buttons = {}
    view._guided_priority_row_indices = {}
    view.guided_cards_layout = QGridLayout()
    view.guided_cards_layout.setSpacing(10)
    panel.layout.addLayout(view.guided_cards_layout)

    row_specs = (
        ("portfolio", "持倉風險與待辦"),
        ("market", "大盤與市場"),
        ("candidates", "選股研究線索"),
        ("data", "資料影響"),
        ("other", "其他待處理"),
    )
    for key, title in row_specs:
        row = QFrame()
        row.setObjectName("guidedPriorityRow")
        row.setStyleSheet(
            f"QFrame#guidedPriorityRow {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        row_layout = QBoxLayout(
            QBoxLayout.LeftToRight if key == "other" else QBoxLayout.TopToBottom, row
        )
        row_layout.setContentsMargins(9, 7, 9, 7)
        row_layout.setSpacing(10)

        title_label = QLabel(title)
        title_label.setMinimumWidth(68)
        title_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 800;")
        card_heading = QHBoxLayout()
        card_heading.addWidget(title_label, 1)

        badge = StatusBadge("未知", "unknown")
        badge.setMinimumWidth(78)
        badge.setCursor(Qt.ArrowCursor)
        badge.setAccessibleDescription("狀態標籤，僅供辨識，不是按鈕。")
        view.guided_priority_status_badges[key] = badge
        card_heading.addWidget(badge, 0, Qt.AlignVCenter)
        row_layout.addLayout(card_heading)

        copy_layout = QVBoxLayout()
        copy_layout.setContentsMargins(0, 0, 0, 0)
        copy_layout.setSpacing(2)
        conclusion = QLabel("尚未確認。")
        conclusion.setWordWrap(True)
        conclusion.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        conclusion.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700;")
        reason = QLabel("資料尚未載入，不推定沒有風險。")
        reason.setWordWrap(True)
        reason.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        reason.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;")
        copy_layout.addWidget(conclusion)
        copy_layout.addWidget(reason)
        row_layout.addLayout(copy_layout, 1)

        action_button = QPushButton("查看")
        action_button.setProperty("variant", "secondary")
        action_button.setMinimumWidth(116)
        action_button.setStyleSheet(
            f"QPushButton:disabled {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"color: {MIDNIGHT_ANALYST.text_muted}; border-color: {MIDNIGHT_ANALYST.border}; }}"
        )
        action_button.setAccessibleName(f"查看{title}重點")
        action_button.clicked.connect(
            lambda checked=False, row_key=key: view._open_guided_priority(row_key)
        )
        view.guided_priority_action_buttons[key] = action_button
        if key == "other":
            row_layout.addWidget(action_button, 0)
        else:
            card_heading.addWidget(action_button)

        view.guided_priority_rows[key] = row
        view.guided_priority_conclusion_labels[key] = conclusion
        view.guided_priority_reason_labels[key] = reason
        card_index = len(view.guided_priority_rows) - 1
        view.guided_cards_layout.addWidget(
            row, card_index // 2, card_index % 2, 1, 2 if key == "other" else 1
        )
        if key == "candidates":
            view.home_candidate_controls_layout = QVBoxLayout()
            view.home_candidate_controls_layout.setContentsMargins(0, 0, 0, 0)
            view.home_candidate_controls_layout.setSpacing(6)
            row_layout.addLayout(view.home_candidate_controls_layout)
            view.home_candidate_preview = QWidget()
            view.home_candidate_preview.setObjectName("homeCandidatePreview")
            view.home_candidate_preview_layout = QVBoxLayout(view.home_candidate_preview)
            view.home_candidate_preview_layout.setContentsMargins(0, 0, 0, 0)
            view.home_candidate_preview_layout.setSpacing(4)
            view.home_candidate_controls_layout.addWidget(view.home_candidate_preview)
        if key == "other":
            row.setVisible(False)

    view.guided_warning_summary_label = QLabel("")
    view.guided_warning_summary_label.setWordWrap(True)
    view.guided_warning_summary_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    view.guided_warning_summary_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.warning}; font-weight: 700;"
    )
    panel.layout.addWidget(view.guided_warning_summary_label)
    view.home_followup_layout = QBoxLayout(QBoxLayout.LeftToRight)
    view.home_followup_layout.addWidget(view.home_theme_panel, 1, Qt.AlignTop)
    view.home_recent_panel = QWidget()
    view.home_recent_panel.setObjectName("homeRecentResearchSlot")
    view.home_recent_layout = QVBoxLayout(view.home_recent_panel)
    view.home_recent_layout.setContentsMargins(9, 7, 9, 7)
    view.home_recent_panel.hide()
    for card in (view.home_theme_panel, view.home_recent_panel):
        card.setStyleSheet(
            f"#{card.objectName()} {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
    view.home_followup_layout.addWidget(view.home_recent_panel, 1, Qt.AlignTop)
    panel.layout.addLayout(view.home_followup_layout)
    view.home_more_actions = CollapsibleSectionPanel(
        "更多研究入口：查股與工作區",
        collapsed=True,
        subtitle="快速輸入代號開啟當下個股研究，或切換至其他研究頁面",
    )
    view.home_more_actions.content_layout.addLayout(search_layout)
    view.home_more_actions.content_layout.addWidget(view.home_stock_search_hint)
    view.home_more_actions.content_layout.addLayout(purpose_layout)
    panel.layout.addWidget(view.home_more_actions)
    parent_layout.addWidget(panel)


def render_guided_home(view: Any, dashboard: WorkbenchDashboardDTO | None) -> None:
    """只整理已注入 DTO；不建立第二份來源或重新計算策略。"""

    if dashboard is None:
        rows: tuple[GuidedWorkbenchRow, ...] = (
            GuidedWorkbenchRow(
                "portfolio",
                "持倉",
                "unknown",
                "尚未確認持倉狀態。",
                "資料尚未載入，不推定沒有風險。",
                "檢查持倉事項",
                "portfolio_review",
            ),
            GuidedWorkbenchRow(
                "candidates",
                "候選",
                "unknown",
                "尚未確認研究候選。",
                "資料尚未載入，不推定沒有候選。",
                "查看候選研究",
                "stock_research",
            ),
            GuidedWorkbenchRow(
                "market",
                "市場",
                "unknown",
                "尚未確認市場狀態。",
                "沒有可信工作台資料。",
                "查看市場重點",
                "daily_decision",
            ),
            GuidedWorkbenchRow(
                "data",
                "資料影響",
                "missing",
                "資料狀態尚未確認。",
                "先檢查資料狀態；缺件與等待會分開標示。",
                "查看資料狀態",
                "update",
            ),
        )
        warning_text = "警示尚未載入；請先查看資料狀態。"
        view.guided_date_label.setText(
            "保存快照日：尚未確認｜行情截至：尚未確認｜台北評估日：尚未確認"
        )
        view.guided_conclusion_label.setText("判讀結論：尚未確認。")
        view.guided_next_action_label.setText("主要下一步：重新整理目前狀態。")
        view._render_home_candidate_preview(None)
    else:
        rows, warning_text = view._guided_rows_for_dashboard(dashboard)
        evaluation_date = _optional_date_text(dashboard.evaluation_date)
        daily = dashboard.daily_evidence
        shared_id = getattr(daily, "decision_snapshot_id", None) if daily else None
        if shared_id:
            headline = _guided_compact(
                _home_public_text(getattr(daily, "shared_decision_headline", "") or ""),
                "這份保存決策未包含精簡結論；請開啟市場總覽查看可核證據。",
                132,
            )
            next_action = "查看與市場總覽相同的保存決策和證據。"
            created_at = str(getattr(daily, "decision_snapshot_created_at", "") or "")
            created_display = created_at.replace("T", " ")[:16] or "時間未知"
            identity_line = (
                f"共用決策 ID：{shared_id}｜建立：{created_display}｜"
                f"資料日：{getattr(daily, 'data_as_of_date', None) or '未知'}"
            )
        else:
            headline = "目前沒有共用保存決策；舊保存內容不作為今日市場結論。"
            next_action = "先查看市場總覽的保存決策狀態。"
            identity_line = "共用決策：尚無可用保存版本｜市場結論：未知"
        view.guided_conclusion_label.setText(f"判讀結論：{headline}")
        view.guided_next_action_label.setText(f"主要下一步：{next_action}")
        view.guided_conclusion_label.setToolTip(identity_line)
        view.guided_next_action_label.setToolTip(identity_line)
        view.guided_date_label.setText(f"{identity_line}｜台北評估日：{evaluation_date or '未知'}")
        view._render_home_candidate_preview(daily, dashboard.advice_dashboard)

    view.guided_summary_model.set_rows(rows)
    view._guided_priority_row_indices = {row.key: index for index, row in enumerate(rows)}
    for row in rows:
        view._set_guided_row_widgets(row)
    for key, row_widget in view.guided_priority_rows.items():
        row_widget.setVisible(key in view._guided_priority_row_indices)
    view.guided_warning_summary_label.setText(warning_text)


def render_home_candidate_preview(
    view: Any,
    daily: WorkbenchDailyEvidence | None,
    advice: Any = None,
) -> None:
    """在首頁列出少量原候選；有可對應的來源名稱或理由時一併顯示，不自行補造。"""

    layout = view.home_candidate_preview_layout
    view._clear_vbox(layout)
    options = view._daily_candidate_open_options(daily) if daily is not None else ()
    view.home_candidate_preview.setVisible(bool(options))
    if daily is None:
        return
    summary_meta = view._parse_daily_candidate_meta(daily.stock_summary)
    advice_by_code: dict[str, Any] = {}
    if advice is not None:
        for item in tuple(getattr(advice, "recommendations", ()) or ()):
            code = str(getattr(item, "stock_code", "") or getattr(item, "code", "")).strip()
            if code and code not in advice_by_code:
                advice_by_code[code] = item
    for symbol in options[:5]:
        meta = summary_meta.get(symbol, {})
        advice_item = advice_by_code.get(symbol)
        name_text = (
            str(
                (getattr(advice_item, "stock_name", "") if advice_item is not None else "")
                or meta.get("name")
                or ""
            ).strip()
            or "名稱未提供"
        )
        why = getattr(advice_item, "why_reasons", None) if advice_item is not None else None
        advice_reason = str(why[0]).strip() if why else ""
        reason_text = (
            _candidate_reason_for_symbol(daily, symbol)
            or meta.get("reason")
            or advice_reason
            or "未提供個別說明"
        )
        line = QFrame()
        line.setObjectName("homeCandidateLine")
        row = QHBoxLayout(line)
        row.setContentsMargins(6, 4, 6, 4)
        text = QLabel(
            f"{symbol}｜{name_text}｜資料日：{daily.candidate_data_date or '未知'}\n"
            f"原來源說明：{reason_text}"
        )
        text.setWordWrap(True)
        text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        text.setAccessibleName(f"候選 {symbol} 的來源說明與資料日")
        row.addWidget(text, 1)
        layout.addWidget(line)
    if len(options) > 5:
        more = QLabel(f"另有 {len(options) - 5} 檔；完整清單可在下方明選。")
        more.setWordWrap(True)
        layout.addWidget(more)


def guided_rows_for_dashboard(
    view: Any, dashboard: WorkbenchDashboardDTO
) -> tuple[tuple[GuidedWorkbenchRow, ...], str]:
    """依 WorkbenchDashboardDTO 整理首頁優先摘要列與警示摘要文字。"""

    daily = dashboard.daily_evidence
    market_context = dashboard.market_context if isinstance(dashboard.market_context, dict) else {}
    source_status = str(market_context.get("source_status") or "unknown").strip().lower()
    warning_lines = tuple(_guided_warning_text(item) for item in dashboard.warnings)
    if daily is not None:
        warning_lines += tuple(_guided_warning_text(item) for item in daily.warnings)

    human_actions = tuple(
        item
        for item in dashboard.action_items
        if str(getattr(item, "status_classification", "")) == MACHINE_STATUS_HUMAN_REVIEW
    )
    portfolio_actions = tuple(item for item in human_actions if _guided_is_portfolio_item(item))
    candidate_actions = tuple(item for item in human_actions if _guided_is_candidate_item(item))
    generic_actions = tuple(
        item for item in human_actions if item not in portfolio_actions and item not in candidate_actions
    )
    market_review_items = tuple(
        item for item in dashboard.review_items if _guided_is_market_item(item)
    )
    candidate_review_items = tuple(
        item for item in dashboard.review_items if _guided_is_candidate_item(item)
    )
    generic_review_items = tuple(
        item
        for item in dashboard.review_items
        if item not in market_review_items and item not in candidate_review_items
    )
    health = dashboard.position_health
    health_positions = tuple(getattr(health, "positions", ()) or ()) if health else ()
    risky_positions = tuple(
        item
        for item in health_positions
        if bool(getattr(item, "review_required", False))
        or str(getattr(item, "action_suitability", "")) in {"REDUCE_CANDIDATE", "EXIT_CANDIDATE"}
    )
    if portfolio_actions:
        portfolio_status = "warning"
        portfolio_conclusion = f"有 {len(portfolio_actions)} 項持倉或風險事項待檢查。"
        portfolio_reasons = _guided_join_reasons(
            *(getattr(item, "title", "") for item in portfolio_actions),
            *(getattr(item, "summary", "") for item in portfolio_actions),
            fallback="請依既有持倉與風險來源逐項確認。",
        )
    elif health is None or str(getattr(health, "status", "unknown")).lower() in {
        "unknown",
        "missing",
        "error",
    }:
        portfolio_status = "missing"
        portfolio_conclusion = "持倉資料尚未確認。"
        portfolio_reasons = "資料缺件與股票風險分開；目前不能推定沒有風險。"
    elif risky_positions:
        portfolio_status = "warning"
        portfolio_conclusion = f"有 {len(risky_positions)} 筆持倉狀態需要留意。"
        portfolio_reasons = _guided_join_reasons(
            *(getattr(item, "why", "") for item in risky_positions),
            *(getattr(item, "why_not", ()) for item in risky_positions),
            fallback="持倉來源已提供需要複核的狀態。",
        )
    elif health_positions:
        portfolio_status = "info"
        portfolio_conclusion = f"已載入 {len(health_positions)} 筆持倉狀態。"
        portfolio_reasons = "目前沒有明確人工待處理項目；仍可查看每筆來源理由。"
    else:
        portfolio_status = "info"
        portfolio_conclusion = "目前沒有可呈現的持倉列。"
        portfolio_reasons = "空結果不等於風險已排除；可查看持倉管理確認。"

    if candidate_actions or candidate_review_items:
        candidate_status = "warning"
        candidate_total = len(candidate_actions) + len(candidate_review_items)
        candidate_conclusion = f"有 {candidate_total} 項候選或研究事項待處理。"
        if daily is not None and daily.candidate_count:
            candidate_conclusion += f"另有 {daily.candidate_count} 檔候選可查看。"
        candidate_reasons = _guided_join_reasons(
            *(getattr(item, "title", "") for item in candidate_actions),
            *(getattr(item, "summary", "") for item in candidate_actions),
            *(getattr(item, "summary", "") for item in candidate_review_items),
            fallback="請查看完整清單中的候選股票、理由與日期。",
        )
        candidate_target = "advanced"
    elif daily is None:
        candidate_status = "missing"
        candidate_conclusion = "研究候選尚未確認。"
        candidate_reasons = "資料尚未載入；空白不等於沒有候選。"
        candidate_target = "advanced"
    else:
        candidate_state = str(daily.candidate_status or "unknown").strip().lower()
        if candidate_state in {"missing", "read_failure", "future_blocked", "stale"}:
            candidate_status = "critical" if candidate_state == "read_failure" else "missing"
            candidate_conclusion = "無法確認今天的研究候選。"
            candidate_reasons = _guided_join_reasons(
                *daily.candidate_reasons,
                "影響：目前無法確認候選內容與資料日期；不代表沒有候選。",
                fallback="下一步：重新整理來源，再查看綜合選股中保存結果的原執行日期與條件。",
            )
            candidate_target = "update"
        elif daily.candidate_count > 0:
            candidate_status = (
                "warning" if candidate_state in {"candidate_degraded", "degraded"} else "info"
            )
            candidate_conclusion = f"有 {daily.candidate_count} 檔研究候選可查看。"
            matched_reasons = tuple(
                reason
                for symbol in daily.candidate_symbols
                if (reason := _candidate_reason_for_symbol(daily, symbol)) is not None
            )
            candidate_reasons = _guided_join_reasons(
                *(matched_reasons or ("原來源未提供可確認對應個股的研究理由；請回原結果查證。",)),
                "候選僅供研究，不代表可交易。",
                fallback="請逐檔查看股票、理由與日期。",
            )
            candidate_target = (
                "advanced"
                if len(daily.candidate_symbols) > 1
                else (
                    "stock_research"
                    if daily.candidate_symbols and view.navigate_to_stock_research_callback is not None
                    else "watchlist"
                )
            )
        else:
            candidate_status = "info"
            candidate_conclusion = "目前沒有可安全呈現的候選列。"
            candidate_reasons = "空結果不代表條件已通過；請查看來源與限制。"
            candidate_target = "recommendation"

    if daily is not None:
        candidate_reasons = (
            f"候選資料日：{daily.candidate_data_date or '未知'}｜"
            f"來源品質：{_daily_quality_text(daily.candidate_quality)}\n"
            + candidate_reasons
        )

    if market_review_items:
        market_status = "warning"
        market_conclusion = f"有 {len(market_review_items)} 項市場判讀待處理。"
        market_reasons = _guided_join_reasons(
            *(getattr(item, "summary", "") for item in market_review_items),
            *(getattr(item, "title", "") for item in market_review_items),
            fallback="先查看市場重點與既有風險訊號。",
        )
    elif source_status in {"", "unknown", "missing", "blocked", "outage", "error"}:
        market_status = "missing"
        market_conclusion = "市場狀態尚未完全確認。"
        market_reasons = _guided_join_reasons(
            getattr(daily, "market_summary", "") if daily else "",
            getattr(daily, "industry_summary", "") if daily else "",
            fallback="市場資料缺件；不能把空白當成安全訊號。",
        )
    elif view._dashboard_stale:
        market_status = "stale"
        market_conclusion = "市場資料保留最後可信內容，尚未確認為最新。"
        market_reasons = "來源讀取失敗；請重新整理後再判讀。"
    else:
        market_status = "info"
        market_conclusion = _guided_compact(
            getattr(daily, "market_summary", "市場資料可檢視。") if daily else "市場資料可檢視。",
            "市場資料可檢視。",
        )
        market_reasons = _guided_join_reasons(
            getattr(daily, "industry_summary", "") if daily else "",
            getattr(daily, "stock_summary", "") if daily else "",
            fallback="請查看市場重點中的主要理由。",
        )
    market_reasons = _home_market_reason(market_reasons)

    waiting_items = tuple(
        item
        for item in dashboard.daily_checklist
        if str(getattr(item, "status", "")).strip().lower() == "waiting_for_time"
    )
    data_status = "info"
    data_conclusion = "資料狀態可檢視，但仍請留意日期與警示。"
    data_reasons = "沒有可信來源時不補值；自然等待會單獨標示。"
    data_action_label = "查看資料狀態"
    data_target = "update"
    if view._dashboard_stale:
        data_status = "stale"
        data_conclusion = "資料保留最後可信內容，尚未確認為最新。"
        data_reasons = "來源本次讀取失敗；請重新整理。"
    elif source_status in {"", "unknown", "missing", "blocked", "outage", "error"}:
        data_status = "missing"
        data_conclusion = "資料有缺件，市場與候選結論需要保留。"
        data_reasons = "資料缺件與股票風險分開；先查看資料狀態。"
    elif warning_lines:
        data_status = "warning"
        data_conclusion = f"有 {len(warning_lines)} 則資料或來源警示。"
        data_reasons = _guided_join_reasons(*warning_lines, fallback="請查看完整警示與來源狀態。")
        data_action_label = "查看完整警示"
        data_target = "warnings"
        if waiting_items:
            data_reasons += f"；另有 {len(waiting_items)} 項自然等待。"
    elif waiting_items:
        data_status = "waiting_for_time"
        data_conclusion = f"有 {len(waiting_items)} 項需要等待真實時間累積。"
        data_reasons = _guided_join_reasons(
            *(getattr(item, "summary", "") for item in waiting_items),
            fallback="自然等待不等於資料讀取失敗。",
        )

    rows_list = [
        GuidedWorkbenchRow(
            "portfolio",
            "持倉",
            portfolio_status,
            portfolio_conclusion,
            portfolio_reasons,
            "查看持倉事項",
            "portfolio_review",
        ),
        GuidedWorkbenchRow(
            "candidates",
            "候選",
            candidate_status,
            candidate_conclusion,
            candidate_reasons,
            "查看候選研究",
            candidate_target,
        ),
        GuidedWorkbenchRow(
            "market",
            "市場",
            market_status,
            market_conclusion,
            market_reasons,
            "查看市場重點",
            "daily_decision",
        ),
        GuidedWorkbenchRow(
            "data",
            "資料影響",
            data_status,
            data_conclusion,
            data_reasons,
            data_action_label,
            data_target,
        ),
    ]
    generic_count = len(generic_actions) + len(generic_review_items)
    if generic_count:
        generic_reasons = _guided_join_reasons(
            *(getattr(item, "title", "") for item in generic_actions),
            *(getattr(item, "summary", "") for item in generic_actions),
            *(getattr(item, "summary", "") for item in generic_review_items),
            fallback="請展開完整工作台查看來源類別與下一步。",
        )
        rows_list.append(
            GuidedWorkbenchRow(
                "other",
                "其他待處理",
                "warning",
                f"有 {generic_count} 項待處理事項，來源尚未分組。",
                generic_reasons,
                "查看完整待處理",
                "advanced",
            )
        )
    rows = tuple(rows_list)
    if warning_lines:
        warning_text = f"警示：共 {len(warning_lines)} 則；按「查看完整警示」可查看全部內容。"
    else:
        warning_text = "目前沒有可顯示的警示；資料不足仍會維持未知或缺件狀態。"
    return rows, warning_text


def set_guided_row_widgets(view: Any, row: GuidedWorkbenchRow) -> None:
    """更新首頁優先查看卡片的狀態徽章、結論與動作按鈕。"""

    badge = view.guided_priority_status_badges[row.key]
    badge.setText(_guided_status_text(row.status))
    badge.set_quality(_guided_status_tone(row.status))
    view.guided_priority_conclusion_labels[row.key].setText(_home_public_text(row.conclusion))
    view.guided_priority_reason_labels[row.key].setText(_home_public_text(row.reasons))
    view.guided_priority_conclusion_labels[row.key].setToolTip(row.conclusion)
    view.guided_priority_reason_labels[row.key].setToolTip(row.reasons)
    button = view.guided_priority_action_buttons[row.key]
    button.setText(row.action_label)
    button.setEnabled(view._guided_target_available(row.target))
    button.setToolTip("只導覽到既有工作區或顯示既有完整來源；不會重新取得資料。")


def open_guided_priority(view: Any, key: str) -> bool:
    """點擊首頁優先摘要卡動作按鈕時，導向對應子區或下鑽頁。"""

    index = view._guided_priority_row_indices.get(key)
    row = view.guided_summary_model.row_at(index) if index is not None else None
    if row is None:
        return False
    view.home_secondary_panel.set_collapsed(False)
    if key == "market" and view.navigate_to_market_explore_callback is not None:
        return view.navigate_to_drilldown_target("market_explore")
    if key == "portfolio" and view.navigate_to_portfolio_callback is not None:
        return view.navigate_to_drilldown_target(row.target)
    if key == "data":
        view._on_summary_block_clicked("warning")
    elif key in {"portfolio", "market"} or row.target == "advanced":
        view._open_queue(view.review_table)
        if key == "portfolio":
            if not view._select_guided_model_item(
                view.action_item_model,
                view.action_item_table,
                _guided_is_portfolio_item,
            ):
                view.overview_scroll_area.ensureWidgetVisible(view.position_health_panel)
        elif key == "market":
            view._select_guided_model_item(
                view.review_model,
                view.review_table,
                _guided_is_market_item,
            )
        elif key == "candidates":
            if not view._select_guided_model_item(
                view.review_model,
                view.review_table,
                _guided_is_candidate_item,
            ):
                view._select_guided_model_item(
                    view.action_item_model,
                    view.action_item_table,
                    _guided_is_candidate_item,
                )
        else:
            if not view._select_guided_model_item(
                view.review_model,
                view.review_table,
                _guided_is_generic_item,
            ):
                view._select_guided_model_item(
                    view.action_item_model,
                    view.action_item_table,
                    _guided_is_generic_item,
                )
    if row.target in {"advanced", "warnings"}:
        return True
    return view.navigate_to_drilldown_target(row.target)
