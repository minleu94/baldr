"""準備回測報告的圖表資料並送交結果面板。"""

import pandas as pd


def plot_report_charts(report, result_panel, chart_data_service, source_label, logger):
    """直接從 BacktestReportDTO 繪製圖表（不需要保存）"""
    if result_panel is None or not result_panel.charts_available:
        return

    import numpy as np
    details = report.details

    # 1. 權益曲線
    equity_curve = details.get('equity_curve')
    equity_series = None
    if equity_curve is not None and isinstance(equity_curve, pd.DataFrame) and len(equity_curve) > 0:
        if 'equity' in equity_curve.columns:
            equity_series = equity_curve['equity']
        elif len(equity_curve.columns) > 0:
            equity_series = equity_curve.iloc[:, 0]

        # 確保索引是日期類型（使用共用 parse_stock_dates 避免台股 YYYYMMDD 數字日期被誤判為 1970 epoch）
        if equity_series is not None and len(equity_series) > 0:
            if not isinstance(equity_series.index, pd.DatetimeIndex):
                try:
                    from app_module.recommendation_portfolio_dates import parse_stock_dates
                    parsed = parse_stock_dates(equity_series.index)
                    if parsed.notna().all():
                        equity_series = equity_series.copy()
                        equity_series.index = pd.DatetimeIndex(parsed)
                except (ValueError, TypeError) as exc:
                    logger.warning("回測權益曲線日期索引解析失敗：%s", exc)

            # 獲取基準（如果可用）
            benchmark_series = None
            benchmark_error = False
            start_date = details.get('start_date')
            end_date = details.get('end_date')
            if start_date and end_date and chart_data_service:
                try:
                    benchmark_series = chart_data_service.get_benchmark_series(
                        start_date, end_date
                    )
                except Exception as exc:
                    benchmark_error = True
                    logger.warning("回測基準線載入失敗（%s ~ %s）：%s", start_date, end_date, exc)

            # 獲取交易明細（用於顯示買賣點）
            trade_list = details.get('trade_list')

            result_panel.queue_chart_plot(
                "equity_chart",
                equity_series,
                benchmark_series,
                report.annual_return,
                trade_list,
            )
            code_txt = getattr(report, "stock_code", "") or "單股"
            src_text = f"目前圖表來源：當次回測結果（{code_txt}）"
            if benchmark_error:
                src_text += "｜⚠ 基準線載入失敗（非無基準資料）"
            setattr(result_panel, "_pending_chart_source_text", src_text)
            if source_label is not None:
                source_label.setText(src_text)
    if hasattr(result_panel, "update_summary_equity_preview"):
        result_panel.update_summary_equity_preview(equity_series)
    elif hasattr(result_panel, "summary_equity_preview"):
        result_panel.summary_equity_preview.set_equity_series(equity_series)
    if hasattr(result_panel, "update_monthly_heatmap"):
        result_panel.update_monthly_heatmap(equity_series)
    elif hasattr(result_panel, "monthly_heatmap"):
        result_panel.monthly_heatmap.set_equity_series(equity_series)

    # 2. 回撤曲線
    if equity_series is not None and len(equity_series) > 0:
        try:
            # 計算回撤
            cummax = equity_series.cummax()
            drawdown_series = (equity_series - cummax) / cummax

            # 計算最大回撤資訊
            max_dd_value = drawdown_series.min()
            max_dd_date = drawdown_series.idxmin()

            peak_date = None
            peak_value = None
            if max_dd_date is not None:
                try:
                    before_dd = equity_series.loc[:max_dd_date]
                    if len(before_dd) > 0:
                        peak_date = before_dd.idxmax()
                        peak_value = equity_series.loc[peak_date] if peak_date else None
                except:
                    pass

            max_dd_info = {
                'max_drawdown': max_dd_value,
                'max_drawdown_date': max_dd_date,
                'peak_date': peak_date,
                'peak_value': peak_value
            }

            result_panel.queue_chart_plot(
                "drawdown_chart", drawdown_series, max_dd_info
            )
        except Exception as e:
            logger.info("[BacktestView] 繪製回撤曲線失敗: {e}")
            import traceback
            traceback.print_exc()

    # 3. 交易報酬分佈
    trade_list = details.get('trade_list')
    if trade_list is not None and isinstance(trade_list, pd.DataFrame) and len(trade_list) > 0:
        try:
            # 提取報酬率
            returns = None
            if '報酬率%' in trade_list.columns:
                returns = trade_list['報酬率%'].values
            elif 'return_pct' in trade_list.columns:
                returns = trade_list['return_pct'].values * 100

            if returns is not None and len(returns) > 0:
                # 移除 NaN 和無效值
                returns = returns[~np.isnan(returns)]
                returns = returns[np.isfinite(returns)]

                if len(returns) > 0:
                    # 圖表邊界統計；少於 20 筆不提供不穩定的 95% VaR。
                    stats = {
                        'mean': float(np.mean(returns)),
                        'median': float(np.median(returns)),
                        'std': float(np.std(returns)) if len(returns) > 1 else 0.0,
                        'var_95': (
                            float(np.percentile(returns, 5))
                            if len(returns) >= 20
                            else None
                        ),
                    }
                    result_panel.queue_chart_plot("return_hist", returns, stats)
        except Exception as e:
            logger.info("[BacktestView] 繪製報酬分佈失敗: {e}")
            import traceback
            traceback.print_exc()

    # 4. 持有天數分佈
    if trade_list is not None and isinstance(trade_list, pd.DataFrame) and len(trade_list) > 0:
        try:
            holding_days = None
            if '持有天數' in trade_list.columns:
                holding_days = trade_list['持有天數'].values
            elif 'holding_days' in trade_list.columns:
                holding_days = trade_list['holding_days'].values

            if holding_days is not None and len(holding_days) > 0:
                # 移除 NaN 和無效值
                holding_days = holding_days[~np.isnan(holding_days)]
                holding_days = holding_days[np.isfinite(holding_days)]
                # 轉換為整數
                holding_days = holding_days.astype(int)

                if len(holding_days) > 0:
                    result_panel.queue_chart_plot("holding_hist", holding_days)
        except Exception as e:
            logger.info("[BacktestView] 繪製持有天數分佈失敗: {e}")
            import traceback
            traceback.print_exc()
