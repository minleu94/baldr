from decimal import Decimal

import pandas as pd

from ui_qt.views.backtest.trade_projection import project_trade_row


def test_trade_projection_keeps_source_and_detects_forced_liquidation():
    frame = pd.DataFrame([{'stock_code': '2330', 'side': 'sell', 'price': Decimal('25.5'),
                           'quantity': 3, 'date': '2026-12-28 09:00', 'reason': '強制平倉'}])
    row, code, name, side, price, quantity, date, missing, forced = project_trade_row(
        frame, 0, None, lambda: 'wrong', lambda: '2026-12-29'
    )
    assert (code, name, side, price, quantity, date) == ('2330', '2330', 'sell', 25.5, 3.0, '2026-12-28')
    assert row['reason'] == '強制平倉'
    assert row['證券代號'] == '2330'
    assert missing == []
    assert forced


def test_trade_projection_flags_missing_values_and_uses_fallbacks():
    frame = pd.DataFrame([{'price': None, 'quantity': 'invalid'}])
    row, code, name, side, price, quantity, date, missing, forced = project_trade_row(
        frame, 0, {'stock_code': '0050'}, lambda: 'wrong', lambda: '2026-12-29'
    )
    assert (code, name, side, price, quantity, date) == ('0050', '0050', 'buy', 0.0, 0.0, '2026-12-29')
    assert missing == ['價格', '股數', '交易日期']
    assert row['證券代號'] == '0050'
    assert not forced
