"""PortfolioView 持倉面板篩選、摘要載入、表格渲染與選中個股快覽協調器。"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
import logging
from typing import Any

import pandas as pd
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QAbstractItemView

from app_module.decision_presentation import (
    decision_action_label,
    format_decision_presentation,
    position_health_action_label,
)
from app_module.dtos.portfolio_dtos import PortfolioDTO
from app_module.portfolio_condition_monitor import PortfolioCurrentSnapshot
from ui_qt.models.pandas_table_model import PandasTableModel
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.portfolio_view import (
    _first_error_line,
    _position_health_focus_candidate,
)
from ui_qt.widgets.layout_helpers import ensure_visible_rows
from ui_qt.widgets.table_style import clamp_table_column_widths

logger = logging.getLogger("ui_qt.views.portfolio_view")

def apply_positions_filter(self, *_args: Any) -> None:
    """依關鍵字與損益／報價狀態篩選 positions_table 顯示列，不修改 model 資料。"""

    if not hasattr(self, "positions_table") or not self.positions_model:
        return
    df = self.positions_model.getDataFrame()
    total = len(df)
    if total == 0 or (total == 1 and str(df.iloc[0].get("證券代號", "")) == "-"):
        self._holding_pnl_delegate.set_values(())
        if hasattr(self, "positions_missing_quote_banner"):
            self.positions_missing_quote_banner.hide()
        if self._v2_section_enabled:
            self._update_positions_filter_counts({}, total=0)
        if hasattr(self, "positions_filter_count_label"):
            self.positions_filter_count_label.setText("")
        return
    query = (
        self.positions_filter_input.text().strip().lower()
        if hasattr(self, "positions_filter_input")
        else ""
    )
    mode = getattr(self, "_positions_filter_mode", "all")
    visible = 0
    pnl_values = []
    filter_counts = dict.fromkeys(("profit", "loss", "flat", "unknown"), 0)
    for row in range(total):
        series = df.iloc[row]
        code = str(series.get("證券代號", "") or "")
        name = str(series.get("證券名稱", "") or "")
        pnl = self._current_position_pnl(
            series.get("_quote_freshness_status"),
            series.get("行情資料日"),
            series.get("目前價格"),
            series.get("未實現損益（毛額，未扣費稅）"),
        )
        pnl_values.append(pnl)
        pnl_category = "unknown" if pnl is None else (
            "profit" if pnl > 0 else "loss" if pnl < 0 else "flat"
        )
        filter_counts[pnl_category] += 1
        matches_query = (not query) or (query in code.lower()) or (query in name.lower())
        matches_mode = mode in ("all", pnl_category)
        show_row = matches_query and matches_mode
        self.positions_table.setRowHidden(row, not show_row)
        if show_row:
            visible += 1
    if hasattr(self, "positions_filter_count_label"):
        self.positions_filter_count_label.setText(f"顯示 {visible}/{total} 檔")
    self._holding_pnl_delegate.set_values(pnl_values)
    self.positions_table.viewport().update()
    if self._v2_section_enabled:
        self._update_positions_filter_counts(filter_counts, total)
    if hasattr(self, "positions_missing_quote_banner"):
        missing_count = filter_counts.get("unknown", 0)
        if missing_count > 0:
            self.positions_missing_quote_label.setText(
                f"◆ 注意：目前有 {missing_count} 檔持倉缺少當期報價或日期未核實，整戶市值暫顯示未知。"
            )
            self.positions_missing_quote_btn.setText(
                "顯示全部" if mode == "unknown" else f"只看缺行情 ({missing_count}) →"
            )
            self.positions_missing_quote_banner.show()
        else:
            self.positions_missing_quote_banner.hide()
    selection = self.positions_table.selectionModel()
    if selection is not None and any(
        self.positions_table.isRowHidden(index.row()) for index in selection.selectedRows()
    ):
        selection.clearSelection()
        self.selected_stock_code = ""
        if hasattr(self, "btn_stock_research"):
            self.btn_stock_research.setEnabled(False)
        if hasattr(self, "btn_broker_research"):
            self.btn_broker_research.setEnabled(False)
        if hasattr(self, "btn_timeline_research"):
            self.btn_timeline_research.setEnabled(False)
        self._render_selected_position_presentation()


def sync_selected_stock_inspector(self) -> None:
    """同步選中持倉個股快速檢視與行動主卡；不對缺值補零，不觸發計算。"""

    if not hasattr(self, "selected_stock_inspector_card"):
        return
    position = self._selected_position_for_current_row()
    preview = getattr(self, "holding_market_preview", None)
    code = str(getattr(position, "stock_code", "") or "").strip() if position is not None else ""
    if preview is not None and code != self._holding_market_preview_code:
        self._holding_market_preview_code = code
        preview.set_stock(code)
    self._sync_holding_detail_visibility()
    account_label_map = {
        "manual": "真實／手動登錄帳（未核券商成交）",
        "user_declared": "使用者聲明研究帳",
        "paper": "Paper 模擬帳",
    }
    acct_key = self.portfolio_account_selector.currentData() if hasattr(self, "portfolio_account_selector") else "manual"
    self.inspector_account_badge.setText(account_label_map.get(acct_key, "手動登錄帳"))

    if position is None:
        self.inspector_stock_trades_btn.setEnabled(False)
        self.inspector_stock_title.setText("尚未選取持倉部位")
        self.inspector_freshness_badge.setText("請先點選表格列")
        self.inspector_freshness_badge.setStyleSheet(
            f"font-size: 10px; font-weight: bold; padding: 2px 6px; border-radius: 4px;"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" background-color: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        self.inspector_open_research_btn.setEnabled(False)
        if hasattr(self, "inspector_record_trade_btn"):
            self.inspector_record_trade_btn.setEnabled(False)
        for btn_name in (
            "inspector_broker_research_btn",
            "inspector_timeline_research_btn",
            "btn_broker_research",
            "btn_timeline_research",
        ):
            btn = getattr(self, btn_name, None)
            if btn is not None:
                btn.setEnabled(False)
        self.inspector_price_value.setText("目前價格：尚未選取")
        self.inspector_pnl_value.setText("未實現損益（毛額）：尚未選取")
        self.inspector_pnl_value.setToolTip("")
        self.inspector_pnl_value.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_secondary}; border: 0px;"
        )
        for lbl in self._inspector_metric_values.values():
            lbl.setText("—")
        self.inspector_source_context_label.setText("報價日期與來源脈絡：點選上方持倉部位列即可預覽核心數據與研究入口。")
        return

    code = str(getattr(position, "stock_code", "") or "未知")
    name = str(getattr(position, "stock_name", "") or "名稱未提供")
    self.inspector_stock_title.setText(f"{code} {name}")
    self.inspector_open_research_btn.setEnabled(bool(code and code != "未知"))
    self.inspector_stock_trades_btn.setEnabled(bool(code and code != "未知"))
    if hasattr(self, "inspector_record_trade_btn"):
        self.inspector_record_trade_btn.setEnabled(bool(code and code != "未知"))
    valid_code = bool(code and code != "未知")
    for btn_name in (
        "inspector_broker_research_btn",
        "inspector_timeline_research_btn",
        "btn_broker_research",
        "btn_timeline_research",
    ):
        btn = getattr(self, btn_name, None)
        if btn is not None:
            btn.setEnabled(valid_code)

    price = self._to_finite_decimal(getattr(position, "current_price", None))
    if price is not None:
        self.inspector_price_value.setText(f"目前價格：TWD {price:,.2f}")
    else:
        self.inspector_price_value.setText("目前價格：未知（無報價不補 0）")

    raw_quote_date = getattr(position, "quote_data_date", None)
    quote_date = self._position_quote_date_text(raw_quote_date, price)
    raw_fresh = getattr(position, "quote_freshness_status", None)
    pnl = self._to_finite_decimal(getattr(position, "unrealized_pnl", None))
    pnl_pct = self._to_finite_decimal(getattr(position, "unrealized_pnl_pct", None))
    verified_pnl = self._current_position_pnl(raw_fresh, raw_quote_date, price, pnl)
    if verified_pnl is not None:
        pct_part = f" ({(pnl_pct * Decimal(100)):+.2f}%)" if pnl_pct is not None else ""
        if verified_pnl > 0:
            arrow, color = "▲ ", MIDNIGHT_ANALYST.market_up
        elif verified_pnl < 0:
            arrow, color = "▼ ", MIDNIGHT_ANALYST.market_down
        else:
            arrow, color = "", MIDNIGHT_ANALYST.market_flat
        self.inspector_pnl_value.setText(
            f"未實現（毛額）：{arrow}{verified_pnl:+,.2f}{pct_part}"
        )
        self.inspector_pnl_value.setToolTip("")
        self.inspector_pnl_value.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {color}; border: 0px;"
        )
    else:
        if price is None or price <= 0:
            reason = "缺有效現價"
        elif pnl is None:
            reason = "未提供損益"
        elif raw_fresh == "stale" and quote_date != "未知":
            reason = "報價已過期"
        else:
            reason = "報價日期未核實"
        self.inspector_pnl_value.setText(f"未實現（毛額）：未知（{reason}）")
        self.inspector_pnl_value.setToolTip(
            f"原始未核實參考值：{pnl:+,.2f}" if pnl is not None else ""
        )
        self.inspector_pnl_value.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {MIDNIGHT_ANALYST.status_warning}; "
            "background-color: rgba(246, 180, 75, 0.12); border-radius: 4px; padding: 2px 6px;"
        )

    fresh_text = self._position_quote_status_text(raw_fresh, quote_date)
    fresh_fg = (
        MIDNIGHT_ANALYST.status_success if raw_fresh == "current" and quote_date != "未知"
        else MIDNIGHT_ANALYST.status_warning if raw_fresh != "future_rejected"
        else MIDNIGHT_ANALYST.status_error
    )
    self.inspector_freshness_badge.setText(f"{fresh_text}｜{quote_date}")
    self.inspector_freshness_badge.setStyleSheet(
        f"font-size: 10px; font-weight: bold; padding: 2px 6px; border-radius: 4px;"
        f" border: 1px solid {fresh_fg};"
        f" background-color: {MIDNIGHT_ANALYST.surface_1}; color: {fresh_fg};"
    )

    health = self._health_for_position(position)
    presentation = self._presentation_for_position(position, code)
    qty_dec = self._to_finite_decimal(getattr(position, "quantity", None))
    avg_cost_dec = self._to_finite_decimal(getattr(position, "average_cost", None))
    invested_dec = self._to_finite_decimal(getattr(position, "invested_amount", None))
    realized_dec = self._to_finite_decimal(getattr(position, "realized_pnl", None))
    self._inspector_metric_values["shares"].setText(
        (f"{int(qty_dec):,} 股" if qty_dec == qty_dec.to_integral_value() else f"{qty_dec:,f} 股")
        if qty_dec is not None
        else "未知"
    )
    self._inspector_metric_values["avg_cost"].setText(
        f"TWD {avg_cost_dec:,.2f}" if avg_cost_dec is not None else "未知"
    )
    self._inspector_metric_values["invested"].setText(
        f"TWD {invested_dec:,.2f}" if invested_dec is not None else "未知"
    )
    self._inspector_metric_values["realized"].setText(
        f"TWD {realized_dec:+,.2f}" if realized_dec is not None else "未知"
    )
    self._inspector_metric_values["action"].setText(
        health.display_action if health is not None else position_health_action_label("WATCH")
    )
    self._inspector_metric_values["health"].setText(
        f"{health.source_status} ({health.decision_date})" if health is not None else "未精確對應"
    )

    source_type = str(getattr(position, "source_type", "") or "未提供")
    source_id = str(getattr(position, "source_id", "") or "未提供")
    invalid_text = (
        "；".join(presentation.invalidation_conditions[:2])
        if presentation is not None and presentation.invalidation_conditions
        else "未提供"
    )
    self.inspector_source_context_label.setText(
        f"報價資料日：{quote_date}｜來源：{source_type} / {source_id}\n"
        f"失效條件：{invalid_text}"
    )


def apply_pending_position_health_focus(self, generation: int) -> None:
    pending = self._pending_position_health_focus
    if pending is None:
        return
    if self._closing:
        self._discard_pending_position_health_focus("持倉頁已關閉")
        return
    if pending.refresh_generation < generation:
        self._discard_pending_position_health_focus("定位輪次已過期")
        return
    if pending.refresh_generation != generation:
        return

    self._pending_position_health_focus = None
    model = self._position_health_read_model
    row, reason = _position_health_focus_candidate(model, pending.position_id)
    if row is None:
        self._set_position_health_focus_message(
            f"未定位 Paper 持倉健康列：刷新後來源不可讀或列無效（{reason}）；既有選取保留。"
        )
        return
    if model != pending.source or row != pending.row:
        self._set_position_health_focus_message(
            "未定位 Paper 持倉健康列：刷新期間來源版本或完整 read model 已改變；既有選取保留。"
        )
        return

    if self.position_health_review_filter.isChecked() and not pending.row.review_required:
        self.position_health_review_filter.setChecked(False)
    matching_rows = [
        row_index
        for row_index in range(self.position_health_model.rowCount())
        if self.position_health_model.row_at(row_index) == pending.row
    ]
    if len(matching_rows) != 1:
        self._set_position_health_focus_message(
            "未定位 Paper 持倉健康列：畫面列與核對後 read model 不唯一；既有選取保留。"
        )
        return
    paper_index = self.portfolio_account_selector.findData("paper")
    if paper_index < 0:
        self._set_position_health_focus_message(
            "未定位 Paper 持倉健康列：Paper 帳工作區不可用；既有選取保留。"
        )
        return

    if self._product_navigation or self._v2_section_enabled:
        self._activate_v2_section("paper", account="paper", preferred_tab="paper_health")
    else:
        self.portfolio_account_selector.setCurrentIndex(paper_index)
        self._toggle_advanced_portfolio(True)
    row_index = next((
        index for index in range(self.position_health_model.rowCount())
        if self.position_health_model.row_at(index) == pending.row
    ), None)
    if row_index is None:
        self._set_position_health_focus_message("未定位 Paper 持倉健康列：畫面已沒有這筆部位。")
        return
    index = self.position_health_model.index(row_index, 0)
    self.position_health_table.selectRow(row_index)
    self.position_health_table.setCurrentIndex(index)
    self._refresh_portfolio_health_geometry()
    self.position_health_table.scrollTo(
        index,
        QAbstractItemView.PositionAtCenter,
    )
    # 展開進階區會排入 splitter 版面調整；待該輪完成才定位實際資料列。
    QTimer.singleShot(
        0, self,
        lambda: self._reveal_position_health_focus(generation, pending.source, pending.row),
    )


def set_portfolio_focus_state(self, state: str, message: object = "") -> None:
    """讓摘要和刷新狀態同步；保留上次資料時明確標示不是最新。"""

    distribution_messages = {
        "loading": "持倉資料更新中；損益家數暫不顯示。",
        "error": "持倉資料讀取失敗；損益家數未知。",
        "cancelled": "持倉資料讀取已取消；損益家數未知。",
        "cancelling": "持倉資料更新取消中；損益家數暫不顯示。",
    }
    if state in distribution_messages and hasattr(
        self, "floating_pnl_distribution_status"
    ):
        self._clear_floating_pnl_distribution(distribution_messages[state])

    previous = self._last_portfolio_dto
    if hasattr(self, "portfolio_compact_context_label"):
        self._render_portfolio_compact_context(previous)
    previous_date = (
        str(getattr(previous, "updated_at", "") or "未提供")
        if previous is not None
        else "未提供"
    )
    error_text = _first_error_line(message) if message else ""
    if state == "loading":
        if previous is None:
            self.portfolio_focus_summary.set_summary(
                conclusion="正在讀取持倉資料；目前尚不能判讀。",
                reasons=("尚未取得可用的持倉。", "健康與退出條件也尚未完成讀取。"),
                next_step="等待讀取完成；若失敗，查看狀態訊息後再重試。",
                evidence="目前沒有上一份可用持倉資料。",
                risk="資料尚未完成讀取，不推測持倉結果。",
                sufficiency="最新資料尚未確認。",
                reasons_title="目前狀態",
            )
        else:
            self.portfolio_focus_summary.set_summary(
                conclusion="正在更新持倉資料；以下內容是上次可用資料。",
                reasons=(
                    "已知：畫面仍保留上次的持倉。",
                    "待確認：最新持倉與健康／退出條件尚未更新。",
                ),
                next_step="等待更新完成；若失敗，查看狀態訊息後再重試。",
                evidence=f"上次持倉資料最後更新：{previous_date}。",
                risk="更新完成前，畫面內容可能不是今天的資料。",
                sufficiency="目前只能使用上次資料，尚未確認最新狀態。",
                reasons_title="目前狀態",
            )
        return

    if state in {"cancelled", "cancelling"}:
        if previous is None:
            self.portfolio_focus_summary.set_summary(
                conclusion="持倉資料讀取已取消；目前尚不能判讀。",
                reasons=("尚未取得可用的持倉。", "健康與退出條件也沒有最新資料。"),
                next_step="需要判讀時重新整理持倉資料。",
                evidence="目前沒有上一份可用持倉資料。",
                risk="沒有資料時不推測持倉結果。",
                sufficiency="最新資料尚未確認。",
                reasons_title="目前狀態",
            )
        else:
            self.portfolio_focus_summary.set_summary(
                conclusion="持倉資料更新已取消；以下內容是上次可用資料。",
                reasons=(
                    "已知：畫面仍保留上次的持倉。",
                    "待確認：最新健康與退出條件尚未更新。",
                ),
                next_step="需要最新判讀時重新整理；歷史與日誌可由進階工作區查看。",
                evidence=f"上次持倉資料最後更新：{previous_date}。",
                risk="目前內容可能不是最新資料，不能據此補推缺漏。",
                sufficiency="最新資料尚未確認。",
                reasons_title="目前狀態",
            )
        return

    if state == "error":
        reason = f"讀取持倉資料遇到問題：{error_text}" if error_text else "讀取持倉資料遇到問題。"
        if previous is None:
            self.portfolio_focus_summary.set_summary(
                conclusion="持倉資料讀取失敗；目前沒有可判讀資料。",
                reasons=(reason, "健康與退出條件也沒有最新資料。"),
                next_step="查看下方狀態訊息後重新整理；需要時開啟進階工作區查看既有紀錄。",
                evidence="目前沒有上一份可用持倉資料。",
                risk="沒有資料時不推測持倉結果。",
                sufficiency="最新資料不可用。",
                reasons_title="目前狀態",
            )
        else:
            self.portfolio_focus_summary.set_summary(
                conclusion="持倉資料更新失敗；以下內容是上次可用資料。",
                reasons=(
                    reason,
                    "待確認：最新持倉與健康／退出條件尚未更新。",
                ),
                next_step="查看下方狀態訊息後重新整理；完整歷史與日誌可由進階工作區查看。",
                evidence=f"上次持倉資料最後更新：{previous_date}。",
                risk="目前內容可能不是最新資料，不能據此補推缺漏。",
                sufficiency="最新資料不可用；畫面暫保留上次資料。",
                reasons_title="目前狀態",
            )


def load_portfolio_summary(self, portfolio: PortfolioDTO | None = None):
    """讀取持倉摘要，並更新頂部卡片"""
    try:
        if portfolio is None:
            portfolio = self.portfolio_service.get_portfolio()
            if not isinstance(portfolio, PortfolioDTO):
                raise TypeError("PortfolioService.get_portfolio must return PortfolioDTO")
        elif hasattr(self, "_load_portfolio_summary") and not getattr(self, "_in_portfolio_summary_sync", False):
            self._in_portfolio_summary_sync = True
            try:
                self._load_portfolio_summary(portfolio)
            finally:
                self._in_portfolio_summary_sync = False
        active_count = portfolio.active_positions
        total_invested = portfolio.total_invested_amount
        realized_pnl = portfolio.total_realized_pnl
        active_positions = [
            position
            for position in getattr(portfolio, "positions", [])
            if position.is_holding
        ]
        self._render_floating_pnl_distribution(active_positions)

        # 現金帳與資產負債尚未進入 Phase 4.1 MVP，不能把投入金額加上已實現損益冒充 NAV。
        # 這裡只顯示有可用最新價格的持倉市值；缺價格時明確保留 N/A。
        marked_value = Decimal("0")
        priced_count = 0
        unpriced_codes: list[str] = []
        price_dates: set[str] = set()
        undated_count = 0
        for position in active_positions:
            raw_price = getattr(position, "current_price", None)
            try:
                quantity = Decimal(str(position.quantity))
                price = Decimal(str(raw_price)) if raw_price is not None else Decimal("NaN")
            except Exception:
                price = Decimal("NaN")
                quantity = Decimal("0")
            if not price.is_finite() or price <= 0 or not quantity.is_finite() or quantity < 0:
                unpriced_codes.append(str(position.stock_code))
                continue
            marked_value += quantity * price
            priced_count += 1
            price_date = self._valuation_date_for_position(position)
            if price_date:
                price_dates.add(price_date)
            else:
                undated_count += 1

        if unpriced_codes and self._v2_workspace_mounted:
            self.card_net_val.update_value(f"未知（{len(unpriced_codes)} 檔缺少報價）")
            self.card_net_val.set_tone(MIDNIGHT_ANALYST.status_warning, MIDNIGHT_ANALYST.status_warning)
        elif priced_count and (undated_count or len(price_dates) != 1):
            self.card_net_val.update_value("未知（估值日期缺件或不一致）")
            self.card_net_val.set_tone(MIDNIGHT_ANALYST.status_warning, MIDNIGHT_ANALYST.status_warning)
        elif priced_count and not unpriced_codes:
            marked_value = marked_value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            self.card_net_val.update_value(f"TWD {marked_value:,.2f}")
            self.card_net_val.set_tone(MIDNIGHT_ANALYST.accent, MIDNIGHT_ANALYST.text_primary)
        elif priced_count:
            self.card_net_val.update_value(f"未知（{len(unpriced_codes)} 檔缺少報價）")
            self.card_net_val.set_tone(MIDNIGHT_ANALYST.status_warning, MIDNIGHT_ANALYST.status_warning)
        elif not active_positions:
            self.card_net_val.update_value("—（尚無持倉）")
            self.card_net_val.set_tone(MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.text_muted)
        else:
            self.card_net_val.update_value("—（缺最新價格）")
            self.card_net_val.set_tone(MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.text_muted)
        self.card_invested.update_value(f"TWD {total_invested:,.2f}")

        # P&L 色彩區分
        pnl_text = f"TWD {realized_pnl:+,.2f}"
        self.card_pnl.update_value(pnl_text)
        if realized_pnl > 0:
            self.card_pnl.set_tone(MIDNIGHT_ANALYST.market_up, MIDNIGHT_ANALYST.market_up)
        elif realized_pnl < 0:
            self.card_pnl.set_tone(MIDNIGHT_ANALYST.market_down, MIDNIGHT_ANALYST.market_down)
        else:
            self.card_pnl.set_tone(MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.text_primary)

        self.card_positions.update_value(f"{active_count} 檔")
        top_symbols = "、".join(
            f"{position.stock_code} {position.stock_name}" for position in active_positions[:5]
        )
        suffix = f"｜{top_symbols}" if top_symbols else ""
        if len(active_positions) > 5:
            suffix += f" 等 {len(active_positions)} 檔"
        pricing_summary = ""
        if active_positions:
            pricing_summary = f"｜已標記市值 {priced_count}/{len(active_positions)} 檔"
            if unpriced_codes:
                pricing_summary += f"｜缺最新價：{', '.join(unpriced_codes[:3])}"
            if len(unpriced_codes) > 3:
                pricing_summary += f" 等 {len(unpriced_codes)} 檔"
            if price_dates:
                pricing_summary += f"｜價格截至 {', '.join(sorted(price_dates))}"
        self.active_positions_summary_label.setText(
            f"活躍持倉：{active_count} 檔{suffix}{pricing_summary}"
        )
    except Exception as e:
        self._clear_floating_pnl_distribution(
            "持倉摘要讀取失敗；損益家數未知。"
        )
        logger.error("Failed to load portfolio summary: %s", e)


def load_positions_table(self, portfolio: PortfolioDTO | None = None):
    """加載衍生持倉列表，並執行非同步推薦引擎 Monitor 檢查"""
    try:
        if portfolio is None:
            portfolio = self.portfolio_service.get_portfolio()
            if not isinstance(portfolio, PortfolioDTO):
                raise TypeError("PortfolioService.get_portfolio must return PortfolioDTO")
        positions = list(portfolio.positions)
        self._position_current_snapshots = {}
        self._position_presentations = {}

        if not positions:
            df = pd.DataFrame(columns=[
                "證券代號", "證券名稱", "持有股數", "平均成本", "目前價格",
                "行情資料日", "行情日期狀態",
                "投入金額（毛額，未扣費稅）", "未實現損益（毛額，未扣費稅）",
                "未實現損益%（毛額）", "已實現損益（毛額，未扣費稅）",
                "來源脈絡", "進場分數", "目前分數", "狀態監控", "監控原因",
                "動作適合度", "Advice 動作（研究）", "Position Health", "Health 來源",
                "權重差距(bp)", "失效條件", "_position_id",
                "_unrealized_pnl_pct_direction",
            ])
        else:
            data = []
            for p in positions:
                snapshot = self._current_snapshot_for_position(p.stock_code, p)
                position_id = str(getattr(p, "position_id", "") or "").strip()
                if position_id:
                    self._position_current_snapshots[position_id] = (
                        str(getattr(p, "stock_code", "") or "").strip(),
                        snapshot,
                    )
                monitor_result = self.condition_monitor.evaluate(p, snapshot)
                monitor_reason = "；".join(monitor_result.reasons)
                presentation = self.presentation_service.from_position(
                    p,
                    condition_result=monitor_result,
                )
                if position_id:
                    self._position_presentations[position_id] = presentation
                health = self._health_for_position(p)
                health_action = (
                    health.display_action
                    if health is not None
                    else position_health_action_label("WATCH")
                )
                health_source = (
                    health.source_status
                    if health is not None
                    else "未精確對應"
                )
                invalidation_text = "；".join(presentation.invalidation_conditions) or "未提供"
                presentation_text = format_decision_presentation(presentation)

                pnl_pct_str = "-"
                if p.unrealized_pnl_pct is not None:
                    pnl_pct_str = f"{p.unrealized_pnl_pct * 100:+.2f}%"

                # 這兩欄描述上方同一個 PositionDTO.current_price；不可把
                # ConditionMonitor 的另讀 snapshot 日期貼到持倉標記價格上。
                quote_data_date_text = self._position_quote_date_text(
                    getattr(p, "quote_data_date", None), self._to_finite_decimal(p.current_price)
                )
                raw_quote_status = getattr(p, "quote_freshness_status", None)
                quote_status_text = self._position_quote_status_text(raw_quote_status, quote_data_date_text)

                data.append({
                    "證券代號": p.stock_code,
                    "證券名稱": p.stock_name,
                    "持有股數": p.quantity,
                    "平均成本": p.average_cost,
                    "目前價格": p.current_price if p.current_price is not None else "-",
                    "行情資料日": quote_data_date_text,
                    "行情日期狀態": quote_status_text,
                    "_quote_freshness_status": raw_quote_status,
                    "投入金額（毛額，未扣費稅）": p.invested_amount,
                    "未實現損益（毛額，未扣費稅）": (
                        p.unrealized_pnl if p.unrealized_pnl is not None else "-"
                    ),
                    "未實現損益%（毛額）": pnl_pct_str,
                    "_unrealized_pnl_pct_direction": p.unrealized_pnl_pct,
                    "已實現損益（毛額，未扣費稅）": p.realized_pnl,
                    "來源脈絡": monitor_result.source_label,
                    "進場分數": monitor_result.entry_total_score,
                    "目前分數": monitor_result.current_total_score,
                    "狀態監控": monitor_result.label,
                    "監控原因": monitor_reason,
                    # Position Health 是本表的持倉 action authority；沒有
                    # exact receipt row 時維持 WATCH/unknown。舊 Advice
                    # 只作明確分離的研究欄位，避免悄悄填回 HOLD。
                    "動作適合度": (
                        health.display_action
                        if health is not None
                        else position_health_action_label("WATCH")
                    ),
                    "Advice 動作（研究）": decision_action_label(
                        presentation.action_suitability
                    ),
                    "Position Health": health_action,
                    "Health 來源": health_source,
                    "權重差距(bp)": presentation.weight_gap_bp if presentation.weight_gap_bp is not None else "未知",
                    "失效條件": invalidation_text,
                    # 只供返回來源時把可排序的 table row 對回同一個
                    # PositionDTO；不讓 UI 以 stock code 猜 identity。
                    "_position_id": str(p.position_id),
                    "_tooltip": presentation_text,
                })
            df = pd.DataFrame(data)

        self.positions_model = PandasTableModel(
            df,
            market_direction_columns={
                "未實現損益（毛額，未扣費稅）",
                "已實現損益（毛額，未扣費稅）",
            },
            market_direction_value_columns={
                "未實現損益%（毛額）": "_unrealized_pnl_pct_direction",
            },
        )
        # 隱藏內部輔助欄位；_position_id 讓排序後的 table row 仍能
        # 精確回到同一 PositionDTO，_tooltip 則只供畫面提示。
        internal_columns = {
            "_position_id",
            "_tooltip",
            "_unrealized_pnl_pct_direction",
            "_quote_freshness_status",
        }
        if internal_columns.intersection(df.columns):
            self.positions_model.setVisibleColumns(
                [col for col in df.columns if col not in internal_columns]
            )

        self.positions_table.setModel(self.positions_model)
        delegate = getattr(self, "_portfolio_num_delegate", None)
        if delegate is not None and hasattr(self.positions_model, "getVisibleColumns"):
            vis_cols = self.positions_model.getVisibleColumns()
            for c_idx, c_name in enumerate(vis_cols):
                if c_name in {
                    "持有股數", "平均成本", "目前價格",
                    "投入金額（毛額，未扣費稅）", "未實現損益（毛額，未扣費稅）",
                    "已實現損益（毛額，未扣費稅）", "進場分數", "目前分數",
                }:
                    self.positions_table.setItemDelegateForColumn(c_idx, delegate)
        # 排序會重排 model，但 QTableView 隱藏狀態按列號保存，必須依新順序重篩。
        self.positions_model.layoutChanged.connect(self._apply_positions_filter)
        sel_model = self.positions_table.selectionModel()
        if sel_model is not None:
            sel_model.selectionChanged.connect(
                lambda *_args: self._sync_selected_stock_inspector()
            )
        self.positions_table.resizeColumnsToContents()
        clamp_table_column_widths(self.positions_table)
        self._configure_holding_columns()
        for col_name, min_w in (
            ("投入金額（毛額，未扣費稅）", 150),
            ("未實現損益（毛額，未扣費稅）", 150),
            ("已實現損益（毛額，未扣費稅）", 140),
        ):
            if col_name in self.positions_model._visible_columns:
                c_idx = self.positions_model._visible_columns.index(col_name)
                if self.positions_table.columnWidth(c_idx) < min_w:
                    self.positions_table.setColumnWidth(c_idx, min_w)
        if "行情日期狀態" in self.positions_model._visible_columns:
            quote_status_col = self.positions_model._visible_columns.index("行情日期狀態")
            if self.positions_table.columnWidth(quote_status_col) < 220:
                self.positions_table.setColumnWidth(quote_status_col, 220)
        for p in positions:
            pid = str(getattr(p, "position_id", "") or "").strip()
            code = str(getattr(p, "stock_code", "") or "").strip()
            raw_qd = getattr(p, "quote_data_date", None)
            q_date = date.fromisoformat(str(raw_qd)) if isinstance(raw_qd, str) and raw_qd.strip() else (raw_qd if isinstance(raw_qd, date) else None)
            q_price = getattr(p, "current_price", None)
            existing = self._position_current_snapshots.get(pid) if pid else None
            if pid and code and q_date is not None and q_price is not None and (existing is None or existing[1].quote_data_date is None):
                self._position_current_snapshots[pid] = (
                    code,
                    PortfolioCurrentSnapshot(
                        current_regime=None,
                        current_total_score=None,
                        current_price=q_price,
                        quote_data_date=q_date,
                        quote_freshness_status=str(getattr(p, "quote_freshness_status", "") or "current"),
                    ),
                )
        if hasattr(self, "_load_portfolio_summary") and not getattr(self, "_in_portfolio_summary_sync", False):
            self._in_portfolio_summary_sync = True
            try:
                self._load_portfolio_summary(portfolio)
            finally:
                self._in_portfolio_summary_sync = False
        # 空帳仍保留零列模型與上方明確空狀態摘要；隱藏空表並顯示 EmptyStateCard。
        self.positions_table.setVisible(bool(positions))
        if hasattr(self, "portfolio_visual_strip"):
            self.portfolio_visual_strip.update_positions(positions)
        if hasattr(self, "positions_empty_card"):
            self.positions_empty_card.setVisible(not bool(positions))
        # 少量持倉時表格不占用大片空白，讓下方操作與證據更容易到達。
        # 保留表頭、兩列及水平捲軸；多筆持倉恢復原本可伸展的表格。
        if len(positions) <= (5 if self._v2_workspace_mounted else 2):
            visible_rows = max(2, len(positions))
            compact_height = (
                self.positions_table.horizontalHeader().sizeHint().height()
                + self.positions_table.verticalHeader().defaultSectionSize() * visible_rows
                + self.positions_table.horizontalScrollBar().sizeHint().height()
                + self.positions_table.frameWidth() * 2
                + 8
            )
            # 兩列下限由共用表格樣式維護；少量列明確使用內容高度。
            self.positions_table.setFixedHeight(max(120, compact_height))
        else:
            self.positions_table.setMinimumHeight(0)
            self.positions_table.setMaximumHeight(16777215)
            ensure_visible_rows(self.positions_table, 2)
        self._apply_positions_filter()
        self._render_selected_position_presentation()

        # 設定 Tooltip 提示以符合條件監控體驗
        # 這裡我們可以設置雙擊或滑鼠懸停 tooltip

    except Exception as e:
        logger.error("Failed to load positions table: %s", e)
        import traceback
        traceback.print_exc()


def render_selected_position_focus(self, position: object | None) -> None:
    """以選中原件摘要部位欄位；不從缺值推導或計算交易結論。"""

    if position is None:
        portfolio = self._last_portfolio_dto
        positions = tuple(getattr(portfolio, "positions", ()) or ())
        if positions:
            text = "尚未選取持倉列；表格中的部位資料尚未綁定到單一 position identity。"
        else:
            text = "目前沒有可摘要的持倉列；成本、現價、損益與 Health／Exit 均未知。"
        self.position_focus_label.setText(text)
        self.position_focus_label.setToolTip("")
        self.position_focus_label.setAccessibleDescription("")
        return

    def value_text(value: object) -> str:
        if value is None:
            return "未知"
        if isinstance(value, bool):
            return "未知"
        try:
            number = Decimal(str(value))
        except Exception:
            return "未知"
        if not number.is_finite():
            return "未知"
        return format(number, ",f")

    original_amounts: list[str] = []

    def money_text(label: str, value: object) -> str:
        if value is None or isinstance(value, bool):
            original_amounts.append(f"{label}：未知")
            return "未知"
        try:
            number = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            original_amounts.append(f"{label}：未知")
            return "未知"
        if not number.is_finite():
            original_amounts.append(f"{label}：未知")
            return "未知"

        exact_value = format(number, "f")
        original_amounts.append(f"{label}：{exact_value}")
        if number.is_zero():
            rounded = Decimal("0.00")
        else:
            parts = number.as_tuple()
            required_precision = max(
                28,
                len(parts.digits) + 2,
                number.adjusted() + 3,
            )
            try:
                with localcontext() as context:
                    context.prec = required_precision
                    rounded = number.quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
            except (InvalidOperation, OverflowError):
                # 極端精度也保留原有限值，不把格式化失敗冒充成零。
                return f"TWD {format(number, ',f')}"

        # 細於一分的非零值不可在摘要中被四捨五入成 0.00。
        if not number.is_zero() and rounded.is_zero():
            return f"TWD {format(number, ',f')}"
        rendered = f"{rounded:,.2f}"
        if rounded != number:
            return f"約 TWD {rendered}"
        return f"TWD {rendered}"

    code = str(getattr(position, "stock_code", "") or "未知")
    name = str(getattr(position, "stock_name", "") or "名稱未提供")
    quantity = value_text(getattr(position, "quantity", None))
    average_cost = money_text(
        "平均成本（TWD）", getattr(position, "average_cost", None)
    )
    current_price = money_text(
        "目前價格（TWD）", getattr(position, "current_price", None)
    )
    unrealized_pnl = money_text(
        "未實現損益（毛額，TWD）", getattr(position, "unrealized_pnl", None)
    )
    quote_date = self._cached_position_quote_date(position, code) or "未知"
    source_type = str(getattr(position, "source_type", "") or "未提供")
    source_id = str(getattr(position, "source_id", "") or "未提供")
    health = self._health_for_position(position)
    health_text = (
        f"Paper Health：{health.display_action}（{health.decision_date}；"
        f"來源狀態 {health.source_status}，唯讀）"
        if health is not None
        else "Paper Health：觀察／未知（沒有與此 position_id 精確對應的列）"
    )
    self.position_focus_label.setText(
        f"{code} {name}｜持有 {quantity} 股｜平均成本 {average_cost}｜"
        f"目前價格 {current_price}｜未實現損益（毛額）{unrealized_pnl}\n"
        f"報價資料日：{quote_date}｜持倉來源：{source_type} / {source_id}\n"
        f"{health_text}；這是來源狀態摘要，不構成交易動作。"
    )
    exact_amount_text = (
        "完整原始金額（TWD；可核對摘要顯示值）：\n"
        + "\n".join(original_amounts)
    )
    self.position_focus_label.setToolTip(exact_amount_text)
    self.position_focus_label.setAccessibleDescription(exact_amount_text)
