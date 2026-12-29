"""每日投資追蹤摘要的畫面呈現。"""

from ui_qt.views.workbench.formatters import (
    _compact_daily_text, _daily_candidate_surface_status, _daily_evidence_surface_line,
    _daily_learning_surface_line, _daily_quality_text, _daily_research_fallback_line,
    _daily_summary_surface_text, _home_market_reason, _home_next_action,
)
from ui_qt.views.workbench.advice_formatters import _daily_trace_sections_html


def render_daily_journey(daily, controls):
    controls._populate_daily_candidate_selector(daily)
    controls.daily_detail_button.blockSignals(True)
    controls.daily_detail_button.setChecked(False)
    controls.daily_detail_button.blockSignals(False)
    controls._toggle_daily_detail(False)
    controls.daily_trace_advanced_panel.set_collapsed(True)
    if daily is None:
        controls.daily_conclusion_label.setText("研究狀態：等待工作台資料載入。")
        controls.daily_conclusion_label.setToolTip("")
        controls.daily_state_label.setText(
            "狀態：未知｜決策日：未知｜資料日：未知；尚未取得可用資料，不推定沒有候選或風險。"
        )
        controls._style_daily_state("unknown")
        for card in (
            controls.daily_market_card,
            controls.daily_industry_card,
            controls.daily_candidate_card,
            controls.daily_portfolio_card,
        ):
            card.value_label.setText("等待")
        controls.daily_market_card.value_label.setText("市場狀態待確認")
        controls.daily_industry_card.setToolTip("產業來源尚未載入；狀態未知。")
        controls.daily_portfolio_card.setToolTip(
            "持倉來源尚未載入；狀態未知。持倉摘要若有載入，代表保存快照而非即時帳本。"
        )
        controls._render_home_market_metrics(None)
        controls.daily_journey_label.setText(
            "主要下一步：重新整理目前狀態。資料不足與缺值不代表風險已排除。"
        )
        for _card, value in controls.daily_journey_status_cards.values():
            value.setText("尚未載入；請先確認每日資料。")
            value.setToolTip(value.text())
            value.setAccessibleDescription(value.text())
        controls.daily_candidate_detail_label.setText(
            "候選資料日：未提供｜來源品質：未知｜來源識別：未提供。"
            "空白不等於沒有候選；下方可展開來源核對。"
        )
        controls._sync_daily_candidate_open_controls()
        controls.daily_watchlist_button.setEnabled(False)
        controls.daily_evidence_button.setEnabled(False)
        controls.daily_detail_button.setEnabled(False)
        controls.daily_trace_label.setText(
            _daily_trace_sections_html("每日來源詳情：尚未有可信 DTO。")
        )
        controls.daily_trace_advanced_text.setText(
            "進階來源追蹤：尚未有可信 DTO。"
        )
        return

    tone_status = daily.status
    headline = str(daily.headline or "未提供")
    for prefix in (f"{daily.decision_date}：", f"{daily.decision_date}:"):
        if headline.startswith(prefix):
            headline = headline[len(prefix):].lstrip()
            break
    stale_marker = "資料已過期｜" if (
        controls._dashboard_stale
        or str(daily.status).strip().lower() in {"stale", "future_blocked"}
    ) else ""
    controls.daily_conclusion_label.setText(
        f"研究追蹤（非市場結論）｜{stale_marker}決策日 {daily.decision_date}｜"
        f"{headline.replace('今日', '該日')}"
    )
    controls.daily_conclusion_label.setToolTip(f"來源原文：{daily.headline}")
    created_at = str(daily.decision_snapshot_created_at or "")
    created_display = created_at.replace("T", " ")[:16] or "時間未知"
    shared_snapshot_status = (
        f"與每日決策共用保存版｜保存時間 {created_display}"
        if daily.decision_snapshot_id
        else "目前沒有首頁與每日決策共用的保存版本。"
    )
    controls.daily_state_label.setText(
        f"狀態：{_daily_quality_text(daily.status)}｜"
        f"決策日：{daily.decision_date}｜資料日：{daily.data_as_of_date or '未知'}｜"
        f"候選僅供人工研究，非交易指令。\n{shared_snapshot_status}"
    )
    controls._style_daily_state(tone_status)
    controls.daily_market_card.value_label.setText(
        _compact_daily_text(_home_market_reason(daily.market_summary))
    )
    controls.daily_industry_card.value_label.setText(
        _daily_summary_surface_text(daily.industry_summary)
    )
    controls.daily_industry_card.setToolTip(
        f"來源原文：{daily.industry_summary or '未提供'}"
    )
    candidate_status = str(daily.candidate_status or "unknown").strip().lower()
    candidate_count = (
        f"{daily.candidate_count} 檔"
        if candidate_status in {"candidate", "candidate_degraded"}
        else "檔數未知"
    )
    controls.daily_candidate_card.value_label.setText(
        f"{candidate_count}\n{_daily_candidate_surface_status(daily)}"
    )
    controls.daily_portfolio_card.value_label.setText(
        _daily_summary_surface_text(daily.portfolio_summary)
    )
    controls.daily_portfolio_card.setToolTip(
        "持倉狀態來自已保存的快照，不是即時帳本。\n"
        f"來源原文：{daily.portfolio_summary or '未提供'}"
    )
    evidence_line = _daily_evidence_surface_line(daily)
    learning_line = _daily_learning_surface_line(daily.learning, daily.learning_projection)
    next_action = _home_next_action(daily.next_action)
    journey_lines = [f"主要下一步：{next_action}"]
    fallback_line = _daily_research_fallback_line(daily.research_fallback)
    controls.daily_journey_label.setText("\n".join(journey_lines))
    for key, line in (
        ("evidence", evidence_line),
        ("learning", learning_line),
        ("fallback", fallback_line or "目前沒有額外研究限制。"),
    ):
        value = controls.daily_journey_status_cards[key][1]
        value.setText(line)
        value.setToolTip(line)
        value.setAccessibleDescription(line)
    reasons = (
        "逐股原始理由請看上方候選列。"
        if daily.candidate_count or daily.candidate_symbols or daily.candidate_reasons
        else "目前無候選列或來源理由可供檢視。"
    )
    controls.daily_candidate_detail_label.setText(
        f"候選資料日：{daily.candidate_data_date or '未提供'}｜"
        f"來源品質：{_daily_quality_text(daily.candidate_quality)}｜"
        f"來源識別：{'已提供' if daily.candidate_source_id else '未提供'}。\n"
        f"{reasons} 空白不等於沒有候選。候選僅供研究，不代表已驗證、可成交或應下單。"
        + (
            "候選資料日期未提供；為保留原來源時點，不能開啟這筆個股研究。"
            if daily.candidate_symbols and not daily.candidate_data_date
            else ""
        )
    )
    controls._sync_daily_candidate_open_controls()
    controls.daily_watchlist_button.setEnabled(controls.navigate_to_watchlist_callback is not None)
    controls.daily_evidence_button.setEnabled(True)
    controls.daily_detail_button.setEnabled(
        bool(
            daily.source_trace
            or daily.diagnostics
            or daily.candidate_result_id
            or daily.candidate_source_id
            or daily.candidate_source_snapshot_id
            or daily.candidate_data_date
            or daily.candidate_requested_count is not None
            or daily.candidate_degraded_count is not None
            or daily.candidate_missing_count is not None
            or daily.candidate_exclusion_summaries
            or daily.evidence_windows
        )
    )
    controls.daily_trace_label.setText(
        _daily_trace_sections_html(controls._format_daily_trace(daily))
    )
    controls.daily_trace_advanced_text.setText(
        controls._format_daily_advanced_trace(daily)
    )
