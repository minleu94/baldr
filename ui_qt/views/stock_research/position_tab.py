"""個股研究報告「持倉／健康狀態／退出分析」分頁建構器（無 View 反向依賴）。"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
)

from app_module.portfolio_research_stock_projection import PortfolioScenarioStockProjection
from app_module.stock_research_report_dtos import StockPositionSnapshotDTO
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.stock_research.formatters import (
    _bp_text,
    _decimal_text,
    _join_or_missing,
    _percent_text,
    _position_read_status,
)
from ui_qt.views.stock_research.tab_primitives import (
    add_table,
    missing_panel,
    scenario_label,
    scenario_value_text,
    wrapped_label,
)
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel


def render_portfolio_scenario_position(
    layout: QVBoxLayout,
    projection: PortfolioScenarioStockProjection,
) -> None:
    """渲染原封存情境對單股的唯讀投影。"""

    layout.addWidget(
        scenario_label(
            "這是原封存情境對單股的唯讀投影，屬於舊保存證據與假設；"
            "不代表今日帳本、目前行情或已成交交易，也不建立新的建議或退出分析。"
        )
    )

    reference = projection.reference
    identity_lines = (
        f"原帳種：{reference.account_kind}",
        f"原 portfolio_id：{reference.portfolio_id}",
        f"原 snapshot_id：{projection.snapshot_id}",
        f"原 artifact_id：{reference.artifact_id}",
        f"帳戶來源 hash：{projection.account_source_hash}",
        f"研究來源 hash：{projection.research_source_hash}",
        f"context 來源 hash：{projection.context_source_hash}",
        f"帳戶資料日：{projection.account_as_of_date or '未提供'}",
        f"帳戶可得時間：{projection.account_available_at or '未提供'}",
        f"決策時間：{projection.decision_at or '未提供'}",
        f"context 可得時間：{projection.context_available_at or '未提供'}",
    )
    layout.addWidget(scenario_label("\n".join(identity_lines)))

    account_group = QGroupBox("原完整帳本與此股估值欄位")
    account_layout = QVBoxLayout(account_group)
    account_rows = (
        ("股票代碼", projection.stock_code),
        ("原帳戶現金", str(projection.cash_amount)),
        ("原帳戶 NAV", str(projection.total_value)),
        ("原 snapshot 持有股數", str(projection.quantity)),
        ("原 mark_price", scenario_value_text(projection.mark_price)),
        ("原 market_value", scenario_value_text(projection.market_value)),
        ("原 current_weight", f"{projection.current_weight_bp} bp"),
        ("原健康狀態", scenario_value_text(projection.health_state)),
        ("原健康狀態已知", "是" if projection.health_known else "否"),
    )
    add_table(account_layout, ("欄位", "封存值"), account_rows, 330)
    account_layout.addWidget(
        scenario_label(
            "原 mark_price 的發布／可得時間沒有單獨欄位；帳戶及 context 時鐘不等於 mark 發布時間。"
        )
    )
    if projection.quantity == 0:
        account_layout.addWidget(
            scenario_label(
                "原完整帳戶投影已提供，此股在該 snapshot 的數量為 0；"
                "這與沒有載入封存來源不同。"
            )
        )
    layout.addWidget(account_group)

    targets_group = QGroupBox("原封存情境 targets（研究投影，不是交易指令）")
    targets_layout = QVBoxLayout(targets_group)
    target_rows = tuple(
        (
            target.scenario_kind,
            scenario_value_text(target.rule_requested_weight_bp),
            scenario_value_text(target.target_weight_bp),
            scenario_value_text(target.current_weight_bp),
            scenario_value_text(target.gap_weight_bp),
            scenario_value_text(target.executable_shares),
            scenario_value_text(target.executable_amount),
            scenario_value_text(target.estimated_cost),
        )
        for target in projection.targets
    )
    if target_rows:
        add_table(
            targets_layout,
            (
                "原情境",
                "requested bp",
                "target bp",
                "current bp",
                "gap bp",
                "數量（股）",
                "金額",
                "估計成本",
            ),
            target_rows,
            360,
            max_visible_rows=None,
        )
        for target in projection.targets:
            diagnostics = "；".join(target.diagnostics) or "無診斷列"
            targets_layout.addWidget(
                scenario_label(
                    f"{target.scenario_kind} 原診斷：{diagnostics}"
                )
            )
    else:
        targets_layout.addWidget(
            scenario_label("封存 target：未提供。")
        )
    layout.addWidget(targets_group)
    layout.addStretch()


def render_position_tab(
    layout: QVBoxLayout,
    position: StockPositionSnapshotDTO | None,
    portfolio_scenario: PortfolioScenarioStockProjection | None = None,
) -> None:
    """渲染持倉／健康狀態／退出分析分頁內容。"""

    layout.addWidget(
        QLabel(
            "封存配置投影優先呈現原保存證據；無封存投影時才顯示既有 "
            "PortfolioService、持倉健康狀態／退出分析唯讀契約。"
        )
    )
    if portfolio_scenario is not None:
        render_portfolio_scenario_position(layout, portfolio_scenario)
        return
    if position is None:
        layout.addWidget(
            missing_panel(
                "沒有此股票的持倉資料列；持倉健康狀態與退出分析不會對非持倉股票推導動作。"
            )
        )
        layout.addStretch()
        return

    summary = QGroupBox("持倉與風險速覽")
    summary.setObjectName("stockPositionRiskSummary")
    summary_layout = QVBoxLayout(summary)
    summary_layout.setContentsMargins(8, 8, 8, 8)
    summary_layout.setSpacing(6)
    cards = QGridLayout()
    cards.setContentsMargins(0, 0, 0, 0)
    cards.setHorizontalSpacing(6)
    cards.setVerticalSpacing(6)
    pnl_color = ""
    if position.unrealized_pnl is not None:
        if position.unrealized_pnl > 0:
            pnl_color = MIDNIGHT_ANALYST.market_up
        elif position.unrealized_pnl < 0:
            pnl_color = MIDNIGHT_ANALYST.market_down
    pnl_pct_color = ""
    if position.unrealized_pnl_pct is not None:
        if position.unrealized_pnl_pct > 0:
            pnl_pct_color = MIDNIGHT_ANALYST.market_up
        elif position.unrealized_pnl_pct < 0:
            pnl_pct_color = MIDNIGHT_ANALYST.market_down
    card_values = (
        (
            "未實現損益",
            _decimal_text(position.unrealized_pnl) if position.unrealized_pnl is not None else "未提供",
            "stockPositionSummaryValue_pnl",
            pnl_color,
        ),
        (
            "未實現損益率",
            _percent_text(position.unrealized_pnl_pct) if position.unrealized_pnl_pct is not None else "未提供",
            "stockPositionSummaryValue_pnlPct",
            pnl_pct_color,
        ),
        (
            "健康狀態",
            _position_read_status(
                position.health_label or position.health_status,
                raw_value=position.health_status,
            ),
            "stockPositionSummaryValue_health",
            "",
        ),
        (
            "退出分析",
            _position_read_status(position.exit_status),
            "stockPositionSummaryValue_exit",
            "",
        ),
    )
    for index, (title, value, object_name, value_color) in enumerate(card_values):
        card = QFrame()
        card.setObjectName(f"{object_name}Card")
        card.setFrameShape(QFrame.Shape.StyledPanel)
        card.setStyleSheet(
            f"QFrame#{object_name}Card {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        card.setAccessibleName(f"持倉速覽{title}卡片")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(8, 5, 8, 5)
        card_layout.setSpacing(2)
        title_label = QLabel(title)
        title_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        title_label.setAccessibleName(f"持倉速覽{title}欄位")
        value_label = QLabel(value)
        value_label.setObjectName(object_name)
        value_label.setWordWrap(True)
        value_label.setStyleSheet(
            f"color: {value_color or MIDNIGHT_ANALYST.text_primary}; font-weight: 700;"
        )
        value_label.setAccessibleName(f"本次持倉{title}原值")
        card_layout.addWidget(title_label)
        card_layout.addWidget(value_label)
        cards.addWidget(card, index // 2, index % 2)
    summary_layout.addLayout(cards)
    date_strip = QLabel(
        f"持倉：{'持有中' if position.is_holding else '非持倉'}｜"
        f"讀取日：{position.position_as_of or '未提供'}｜"
        f"行情資料日：{position.quote_data_date or '未提供'}"
    )
    date_strip.setObjectName("stockPositionSummaryDateStrip")
    date_strip.setWordWrap(True)
    date_strip.setAccessibleName("本次持倉狀態與讀取日期")
    date_strip.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
    summary_layout.addWidget(date_strip)
    summary_layout.addWidget(
        wrapped_label("僅整理本次持倉讀取值與既有狀態；缺值維持未提供，不推導交易動作。")
    )
    layout.addWidget(summary)

    health_exit_row = QHBoxLayout()
    health_exit_row.setSpacing(8)
    health = QGroupBox(
        "持倉健康狀態｜"
        + _position_read_status(
            position.health_label or position.health_status,
            raw_value=position.health_status,
        )
    )
    health_layout = QVBoxLayout(health)
    health_layout.addWidget(
        wrapped_label(_join_or_missing(position.health_reasons, "沒有持倉健康狀態理由。"))
    )
    health_exit_row.addWidget(health, 1)
    exit_group = QGroupBox(
        f"退出分析｜{_position_read_status(position.exit_status)}"
    )
    exit_layout = QVBoxLayout(exit_group)
    exit_layout.addWidget(
        wrapped_label(
            _join_or_missing(
                position.exit_reasons,
                "目前沒有可用的持倉退出分析；不推導賣出動作。",
            )
        )
    )
    exit_details = (
        ("退出分析來源", position.exit_source_id or "未提供"),
        ("退出分析可得時間", position.exit_available_at or "未提供"),
        ("研究用途限定", "是" if position.exit_research_only else "否"),
        ("允許自動動作", "是" if position.exit_auto_action_allowed else "否"),
    )
    exit_layout.addWidget(
        wrapped_label("；".join(f"{label}：{value}" for label, value in exit_details))
    )
    health_exit_row.addWidget(exit_group, 1)
    layout.addLayout(health_exit_row)

    pos_drawer = CollapsibleSectionPanel(
        "展開持倉原始欄位、成本明細與健康來源追蹤（13 欄）",
        collapsed=True,
    )
    pos_drawer.setObjectName("stockPositionRawDetailsDrawer")
    rows = (
        ("持倉狀態", "持有中" if position.is_holding else "非持倉"),
        ("持倉讀取日", position.position_as_of or "—"),
        ("持有股數", _decimal_text(position.quantity)),
        ("平均成本", _decimal_text(position.average_cost)),
        ("投入金額", _decimal_text(position.invested_amount)),
        ("持倉估值行情價格", _decimal_text(position.current_price)),
        ("行情資料日", position.quote_data_date or "—"),
        ("行情可得時間", position.quote_available_at or "來源未提供"),
        ("未實現損益", _decimal_text(position.unrealized_pnl)),
        ("未實現損益%", _percent_text(position.unrealized_pnl_pct)),
        ("曝險", _bp_text(position.exposure_bp)),
        ("來源", position.source_type or position.source_id or "—"),
        ("最後交易日", position.last_trade_date or "—"),
    )
    add_table(pos_drawer.content_layout, ("欄位", "值"), rows, 300)
    if position.health_status:
        pos_drawer.content_layout.addWidget(wrapped_label("原始狀態碼：" + position.health_status))
    if position.health_source_trace:
        pos_drawer.content_layout.addWidget(
            wrapped_label("健康狀態來源追蹤：" + "；".join(position.health_source_trace))
        )
    layout.addWidget(pos_drawer)
    if position.limitations:
        layout.addWidget(missing_panel(_join_or_missing(position.limitations, "")))
    layout.addStretch()
