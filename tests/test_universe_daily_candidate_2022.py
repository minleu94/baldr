from decimal import Decimal

import pytest

from scripts.research.build_universe_daily_candidate_2022 import amount, make_day


def test_daily_universe_retains_missing_and_ranks_using_prior_sessions():
    history = [{'1111': Decimal('10'), '2222': Decimal('20'), '3333': Decimal('30')} for _ in range(20)]
    history[0].pop('3333')
    today = {'1111': Decimal('10'), '2222': Decimal('1'), '3333': Decimal('10'), '0050': Decimal('100')}
    result = make_day('2022-01-20', history, today, ['1111', '4444'], {'1111': 'ordinary_share_observed'})
    rows = {row['symbol']: row for row in result['rows']}
    assert rows['2222']['liquidity_rank_candidate'] == 1
    assert rows['1111']['liquidity_rank_candidate'] == 2
    assert rows['3333']['prior_amount_days_present'] == 19
    assert rows['3333']['liquidity_rank_candidate'] is None
    assert rows['0050']['liquidity_rank_candidate'] is None
    assert rows['4444']['old_top300'] and not rows['4444']['price_row_present']
    assert all(row['historical_identity'] == 'unknown' for row in rows.values())
    assert result['counts']['denominator_rows'] == 5
    assert result['counts']['old_without_price_row'] == 1
    with pytest.raises(ValueError):
        make_day('2022-01-20', history[:-1], today, [], {})


def test_nonpositive_missing_and_nonfinite_are_not_zero_filled():
    assert amount('1,234') == Decimal(1234)
    assert amount('0') is None and amount('-1') is None
    assert amount('NaN') is None and amount(None) is None
