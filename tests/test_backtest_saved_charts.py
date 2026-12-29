from unittest.mock import MagicMock

import pandas as pd

from ui_qt.views.backtest.saved_charts import update_saved_charts


def test_saved_charts_queues_available_data_and_clears_missing_plots():
    service = MagicMock()
    series = pd.Series([100, 110])
    service.get_equity_series.return_value = series
    service.get_trade_list.return_value = None
    service.get_drawdown_series.return_value = None
    service.get_trade_returns.return_value = None
    service.get_holding_days.return_value = None
    repository = MagicMock()
    repository.load_run.return_value = None
    panel = MagicMock()
    panel._chart_error_labels = {name: MagicMock() for name in ('drawdown_chart', 'return_hist', 'holding_hist')}
    widgets = {name: MagicMock() for name in panel._chart_error_labels}

    update_saved_charts('raw/B:equity-only', service, repository, panel, widgets.__getitem__)

    service.get_equity_series.assert_called_once_with('raw/B:equity-only')
    panel.invalidate_current_chart_result.assert_called_once()
    panel.queue_chart_plot.assert_called_once_with('equity_chart', series, None, None, None)
    for name in widgets:
        widgets[name].plot.assert_called_once()
        panel._chart_error_labels[name].setVisible.assert_called_once_with(True)
    assert widgets['drawdown_chart'].plot.call_args.args[0].empty
    assert widgets['return_hist'].plot.call_args.args[0] == []
    assert widgets['holding_hist'].plot.call_args.args[0] == []
