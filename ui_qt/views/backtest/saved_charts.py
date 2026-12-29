"""已保存回測的圖表來源讀取與呈現協調。"""

import pandas as pd


def update_saved_charts(run_id, chart_data_service, run_repository, result_panel, chart_widget):
    """更新所有圖表（從已保存的 run）"""
    if not chart_data_service:
        return

    if result_panel is not None:
        result_panel.ensure_chart_widgets()
        # 切換保存 run 時，舊的延遲繪圖也屬於上一個來源。
        result_panel.invalidate_current_chart_result("正在載入所選保存 run 的圖表。")

    # 每次都繪製四張圖。缺少 B 的資料時傳空容器，讓 widget 清掉 A 的曲線，
    # 再用各自的狀態標籤說明缺件，不把缺值轉成零。
    empty_series = pd.Series(dtype=float)
    chart_messages = {
        "equity_chart": "此保存 run 沒有可用的權益曲線資料。",
        "drawdown_chart": "此保存 run 沒有可用的回撤曲線資料。",
        "return_hist": "此保存 run 沒有可用的交易報酬資料。",
        "holding_hist": "此保存 run 沒有可用的持有天數資料。",
    }

    def render_chart(name: str, data_available: bool, message: str, *args) -> None:
        if result_panel is not None:
            if data_available:
                result_panel.queue_chart_plot(name, *args)
            else:
                # 清空隱藏 widget 中的舊 payload，狀態標籤留在前景。
                chart_widget(name).plot(*args)
                error_label = result_panel._chart_error_labels.get(name)
                if error_label is not None:
                    error_label.setText(message)
                    error_label.setVisible(True)
        else:
            chart_widget(name).plot(*args)

    # 1. 權益曲線
    equity_series = chart_data_service.get_equity_series(run_id)
    equity_available = equity_series is not None and len(equity_series) > 0
    if equity_available:
        # 計算 CAGR（用於顯示）
        run = run_repository.load_run(run_id)
        cagr = run.annual_return if run else None

        # 獲取基準（如果可用）
        benchmark_series = None
        if run:
            benchmark_series = chart_data_service.get_benchmark_series(
                run.start_date, run.end_date
            )

        # 獲取交易明細（用於顯示買賣點）
        trade_list = chart_data_service.get_trade_list(run_id)

        equity_args = (equity_series, benchmark_series, cagr, trade_list)
    else:
        equity_args = (empty_series, None, None, None)
    render_chart("equity_chart", equity_available, chart_messages["equity_chart"], *equity_args)

    # 2. 回撤曲線
    drawdown_series = chart_data_service.get_drawdown_series(run_id)
    drawdown_available = drawdown_series is not None and len(drawdown_series) > 0
    max_dd_info = (
        chart_data_service.get_max_drawdown_info(run_id)
        if drawdown_available else None
    )
    render_chart(
        "drawdown_chart",
        drawdown_available,
        chart_messages["drawdown_chart"],
        drawdown_series if drawdown_available else empty_series,
        max_dd_info,
    )

    # 3. 交易報酬分佈
    returns = chart_data_service.get_trade_returns(run_id)
    returns_available = returns is not None and len(returns) > 0
    stats = chart_data_service.get_trade_statistics(run_id) if returns_available else None
    render_chart(
        "return_hist",
        returns_available,
        chart_messages["return_hist"],
        returns if returns_available else [],
        stats,
    )

    # 4. 持有天數分佈
    holding_days = chart_data_service.get_holding_days(run_id)
    holding_days_available = holding_days is not None and len(holding_days) > 0
    render_chart(
        "holding_hist",
        holding_days_available,
        chart_messages["holding_hist"],
        holding_days if holding_days_available else [],
    )
