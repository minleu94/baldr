"""舊版 Tk 設定與回測入口的回歸測試。"""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from ui_app.main import TradingAnalysisApp


class Var:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


def _app():
    app = TradingAnalysisApp.__new__(TradingAnalysisApp)
    bools = 'momentum volatility trend rsi macd kd bb atr adx ma'.split()
    for name in bools:
        setattr(app, name + '_enabled', Var(False))
    fields = ('rsi_period macd_fast macd_slow macd_signal bb_window bb_std atr_period '
              'adx_period ma_windows pattern_weight technical_weight volume_weight '
              'price_change_min price_change_max volume_ratio_min rsi_min rsi_max '
              'market_cap_min market_cap_max industry_filter').split()
    for name in fields:
        setattr(app, name + '_var', Var(''))
    app.pattern_vars = {'p': Var(False)}
    app.tech_signal_vars = {'t': Var(False)}
    app.volume_condition_vars = {'v': Var(False)}
    return app


def _config():
    return {
        'technical': {
            'momentum': {'enabled': True, 'rsi': {'enabled': True, 'period': 14},
                         'macd': {'enabled': True, 'fast': 12, 'slow': 26, 'signal': 9}, 'kd': {'enabled': False}},
            'volatility': {'enabled': True, 'bollinger': {'enabled': True, 'window': 20, 'std': 2.0},
                           'atr': {'enabled': False, 'period': 14}},
            'trend': {'enabled': True, 'adx': {'enabled': True, 'period': 14},
                      'ma': {'enabled': True, 'windows': [5, 20]}},
        },
        'patterns': {'selected': ['p']},
        'signals': {'technical_indicators': ['t'], 'volume_conditions': ['v'],
                    'weights': {'pattern': .3, 'technical': .4, 'volume': .3}},
        'filters': {'price_change_min': -5.0, 'price_change_max': 5.0, 'volume_ratio_min': 1.0,
                    'rsi_min': 20.0, 'rsi_max': 80.0, 'industry': '全部', 'market_cap_min': 123.0},
    }


def test_configuration_roundtrip_and_invalid_input_is_atomic():
    app = _app()
    config = _config()
    app._apply_strategy_config(config)
    assert app._collect_strategy_config() == config
    bad = deepcopy(config)
    bad['technical']['trend']['ma']['windows'] = [0]
    with pytest.raises(ValueError):
        app._apply_strategy_config(bad)
    assert app._collect_strategy_config() == config


def test_tree_selection_uses_original_codes_for_single_and_multiple():
    app = _app()
    app.selected_stocks_var = Var('')
    app._recommendation_codes = {'one': '0050', 'two': '2330'}
    app.recommendation_tree = SimpleNamespace(selection=lambda: ('one', 'two'),
        item=lambda item: {'values': ('1', 50 if item == 'one' else 2330)})
    app.on_stock_double_click(None)
    assert app.selected_stocks_var.get() == '0050'
    app.select_from_recommendations()
    assert app.selected_stocks_var.get() == '0050,2330'


def test_failed_update_callback_keeps_error_after_exception_is_cleared():
    app = _app()
    callbacks, messages = [], []
    app.root = SimpleNamespace(after=lambda delay, callback: callbacks.append(callback))
    app._update_complete = messages.append
    import scripts.batch_update_daily_data as update
    original = update.batch_update_daily_data
    try:
        update.batch_update_daily_data = lambda *_: (_ for _ in ()).throw(OSError('failed'))
        app._update_data_thread('daily', '2026-01-01', '2026-01-02')
        callbacks[0]()
    finally:
        update.batch_update_daily_data = original
    assert messages == ['更新失敗: failed']


@pytest.mark.parametrize('other_code', [None, 'AB12'])
def test_backtest_reads_string_stock_codes_and_displays_nonfinite_as_unknown(tmp_path, monkeypatch, other_code):
    import pandas as pd
    import ui_app.main as legacy

    source = tmp_path / 'prices.csv'
    rows = [{'股票代號': '0050', '日期': '2026-01-02', 'Close': 100},
            {'股票代號': '0050', '日期': '2026-01-03', 'Close': 101}]
    if other_code:
        rows.append({'股票代號': other_code, '日期': '2026-01-02', 'Close': 20})
    pd.DataFrame(rows).to_csv(source, index=False, encoding='utf-8-sig')
    captured, text = [], []

    class Tester:
        def __init__(self, initial_capital):
            self.portfolio_value = pd.DataFrame({'Total_Value': [100, 101]})
            self.trades = []
        def run_backtest(self, frame, strategy):
            captured.append(frame)
            return {}
        def _get_column_name(self, frame, column):
            return 'Close'

    class Analyzer:
        def __init__(self, *args):
            pass
        def generate_performance_report(self):
            return {'sortino': float('nan'), 'return': 1.25}

    monkeypatch.setattr(legacy, 'StrategyTester', Tester)
    monkeypatch.setattr(legacy, 'PerformanceAnalyzer', Analyzer)
    monkeypatch.setitem(legacy.STRATEGIES, 'test', {'func': lambda *_: None})
    app = _app()
    app.root = SimpleNamespace(after=lambda delay, callback: callback())
    app.backtest_result = SimpleNamespace(insert=lambda _, message: text.append(message))
    app.config = SimpleNamespace(stock_data_file=source, get_technical_file=lambda _: tmp_path / 'absent.csv')
    app._backtest_thread('0050', '2026-01-01', '2026-01-04', 100, 'test')
    assert len(captured[0]) == 2
    assert 'sortino: 未知' in ''.join(text)
    assert 'return: 1.2500' in ''.join(text)
    assert '開始回測' not in ''.join(text)


def test_import_preserves_caller_stdout_and_stderr():
    import subprocess
    import sys
    script = ("import sys; out, err = sys.stdout, sys.stderr; "
              "import ui_app.main; "
              "assert sys.stdout is out and sys.stderr is err; "
              "assert not out.closed and not err.closed; print('streams intact')")
    result = subprocess.run([sys.executable, '-c', script], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert 'streams intact' in result.stdout
