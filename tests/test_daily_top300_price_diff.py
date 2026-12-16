import pytest

from scripts.research.build_daily_top300_price_diff import compare


def test_compares_same_date_and_keeps_missing_and_nonstandard():
    old = {'2022-01-03': ['2330', '2454', '0050'], '2022-01-04': ['2330']}
    prices = [('20220103', '2330'), ('20220103', '0050'), ('20220103', '2317'), ('20220104', '2330')]
    rows = compare(old, prices, {'20220103': 2, '20220104': 9})
    assert rows[0]['price_candidates'] == 2
    assert rows[0]['old_top300_matching_price_candidates'] == 1
    assert rows[0]['price_candidates_outside_old'] == 1
    assert rows[0]['old_nonstandard_codes'] == ['0050']
    assert rows[0]['old_missing_current_price'] == ['2454']
    assert rows[0]['previous_denominator_matches'] is True
    assert rows[1]['previous_denominator_matches'] is False


def test_duplicate_old_symbol_rejected():
    with pytest.raises(ValueError, match='invalid old'):
        compare({'2022-01-03': ['2330', '2330']}, [], {})
