"""舊回測比較表的唯讀投影，保留隱藏 run identity 供排序後定位。"""

from decimal import Decimal

import pandas as pd

from ui_qt.views.backtest.presenter import saved_backtest_number, saved_backtest_percent


def build_legacy_comparison_frame(runs_data):
    rows = []
    for run_id, run in runs_data:
        rows.append({
            "_run_id": run_id,
            "執行名稱": run.run_name,
            "股票代號": run.stock_code,
            "策略": run.strategy_id,
            "總報酬率%": saved_backtest_percent(run.total_return),
            "年化報酬率%": saved_backtest_percent(run.annual_return),
            "夏普比率": saved_backtest_number(run.sharpe_ratio),
            "最大回撤%": saved_backtest_percent(run.max_drawdown),
            "勝率%": saved_backtest_percent(run.win_rate),
            "交易次數": Decimal(run.total_trades) if type(run.total_trades) is int and run.total_trades >= 0 else None,
            "期望值%": saved_backtest_percent(run.expectancy),
            "獲利因子": None,
            "獲利因子狀態": "舊保存欄位未附語意版本；未驗證",
        })
    return pd.DataFrame(rows)
