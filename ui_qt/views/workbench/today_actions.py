"""今日行動區的狀態呈現與入口選擇。"""

from ui_qt.models.workbench_table_models import display_workbench_value
from ui_qt.views.workbench.formatters import _human_action_count, _machine_action_count


def render_today_actions(
    dashboard, dashboard_stale, has_stock_research, hint_label, primary_button,
    refresh_button, action_available, set_card, set_primary_target,
):
    if dashboard is None:
        hint_label.setText(
            "正在等待工作台狀態；重新整理只會讀取既有資料，不會執行任何寫入。"
        )
        primary_button.setText("重新整理目前狀態")
        primary_button.setEnabled(action_available("refresh"))
        primary_button.show()
        refresh_button.hide()
        set_primary_target("refresh")
        for key, status, body, button_text, target in (
            (
                "data", "等待狀態", "尚未取得資料狀態；檢查資料日期與品質。",
                "查看數據更新", "update",
            ),
            (
                "market", "等待狀態", "尚未取得市場判讀與今日待判讀數。",
                "開啟市場總覽", "daily_decision",
            ),
            (
                "advice", "等待狀態", "尚未取得 Advice；不把缺資料解讀為沒有風險。",
                "前往綜合選股", "recommendation",
            ),
            (
                "portfolio", "等待狀態", "尚未取得持倉覆盤項目；不假定沒有持倉風險。",
                "開啟持倉管理", "portfolio_review",
            ),
        ):
            set_card(
                key,
                status=status,
                body=body,
                tone="neutral",
                button_text=button_text,
                target=target,
            )
        return

    source_status = str(dashboard.market_context.get("source_status", "missing")).strip().lower()
    source_unavailable = source_status in {"", "missing", "blocked", "outage", "error"}
    if source_unavailable:
        set_card(
            "data",
            status="資料待確認",
            body="市場資料狀態尚未就緒；先確認更新與資料品質，再進行研究。",
            tone="warning",
            button_text="查看數據更新",
            target="update",
        )
    else:
        set_card(
            "data",
            status="資料可檢視",
            body=f"市場資料來源目前標示為 {display_workbench_value(source_status)}；仍請留意警告與日期。",
            tone="ready",
            button_text="查看數據更新",
            target="update",
        )

    review_count = len(dashboard.review_items)
    if review_count:
        set_card(
            "market",
            status=f"待判讀 {review_count} 項",
            body="先看市場總覽與既有風險訊號，再決定是否繼續研究候選。",
            tone="warning",
            button_text="開啟市場總覽",
            target="daily_decision",
        )
    else:
        set_card(
            "market",
            status="目前無待判讀",
            body="目前沒有明確人工項目；仍請查看背景機器提示、來源狀態與每日檢查清單。",
            tone="info",
            button_text="開啟市場總覽",
            target="daily_decision",
        )

    advice = dashboard.advice_dashboard
    advice_rows = tuple(getattr(advice, "recommendations", ())) if advice is not None else ()
    portfolio_rows = tuple(getattr(advice, "portfolio_rows", ())) if advice is not None else ()
    daily = dashboard.daily_evidence
    daily_candidate_count = daily.candidate_count if daily is not None else 0
    if advice is None:
        if daily_candidate_count:
            candidate_target = (
                "stock_research"
                if has_stock_research
                else "watchlist"
            )
            set_card(
                "advice",
                status=f"已有 {daily_candidate_count} 檔研究候選",
                body=(
                    "既有 scheduled snapshot 已提供研究候選，但尚未注入 AdviceDashboardDTO；"
                    "候選不是 current model、不是交易指令，請開啟個股研究報告。"
                ),
                tone=(
                    "machine_degraded"
                    if daily.candidate_status == "candidate_degraded"
                    else "machine_candidate"
                ),
                button_text=(
                    "開啟候選研究"
                    if candidate_target == "stock_research"
                    else "查看既有觀察清單"
                ),
                target=candidate_target,
            )
        else:
            set_card(
                "advice",
                status="尚未載入 Advice",
                body="尚未有 Advice DTO；可到綜合選股建立並保存研究結果，不能以空白當成結論。",
                tone="warning",
                button_text="前往綜合選股",
                target="recommendation",
            )
    elif not advice_rows and not portfolio_rows:
        set_card(
            "advice",
            status="目前無合格建議",
            body="這是正常的安全結果；請閱讀品質、限制與 Why Not，而非手動補值。",
            tone="info",
            button_text="檢視綜合選股",
            target="recommendation",
        )
    else:
        set_card(
            "advice",
            status=f"已載入 {len(advice_rows)} 筆結果",
            body="只讀呈現既有 Advice 與研究候選；請在原工作區檢閱完整理由與限制。",
            tone="ready",
            button_text="檢視綜合選股",
            target="recommendation",
        )

    action_count = _human_action_count(dashboard)
    machine_action_count = _machine_action_count(dashboard)
    if action_count:
        set_card(
            "portfolio",
            status=f"待覆盤 {action_count} 項",
            body=(
                "已有持倉或風險相關的人工事項時，優先前往持倉管理檢查。"
                f"另有機器證據狀態 {machine_action_count} 項，不需人工簽核。"
            ),
            tone="warning",
            button_text="開啟持倉管理",
            target="portfolio_review",
        )
    else:
        set_card(
            "portfolio",
            status=(
                f"目前無人工待覆盤；機器狀態 {machine_action_count} 項"
                if machine_action_count
                else "目前無待覆盤項目"
            ),
            body=(
                "目前沒有明確 human_review 項目；機器來源缺件或自然等待不會被標成人工。"
                if machine_action_count
                else "沒有 Action Item 不代表持倉風險為零；可在持倉管理進行人工確認。"
            ),
            tone="warning" if machine_action_count else "info",
            button_text="開啟持倉管理",
            target="portfolio_review",
        )

    if dashboard_stale:
        primary_label, primary_target = "重新整理目前狀態", "refresh"
    elif source_unavailable:
        primary_label, primary_target = "先確認資料狀態", "update"
    elif action_count:
        primary_label, primary_target = "先檢查持倉事項", "portfolio_review"
    elif advice is None and daily_candidate_count:
        primary_target = (
            "stock_research"
            if has_stock_research
            else "watchlist"
        )
        primary_label = "開啟今天的候選研究"
    elif review_count:
        primary_label, primary_target = f"查看 {review_count} 項今日待判讀", "daily_decision"
    elif advice is None:
        primary_label, primary_target = "建立今天的研究候選", "recommendation"
    else:
        primary_label, primary_target = "前往市場總覽", "daily_decision"
    hint_label.setText(
        f"建議下一步：{primary_label}。此入口只導覽，不會自動更新資料、執行策略或交易。"
    )
    primary_button.setText(primary_label)
    primary_button.setEnabled(action_available(primary_target))
    primary_button.show()
    refresh_button.show()
    set_primary_target(primary_target)
