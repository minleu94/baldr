import io

import pytest

from scripts.research.build_universe_top300_diff import build, extract_top300


def test_extract_stops_at_matching_object_with_escaped_quotes():
    source = io.StringIO('{"top300_by_day":{"2022-01-01":["a}b", "c\\\"d"]},"prices":{"huge":1}}')
    assert extract_top300(source) == {'2022-01-01': ['a}b', 'c"d']}


def test_join_preserves_unknown_and_old_only():
    rows = [{'symbol': 'a', 'first_price_row': '20170101', 'last_price_row': '20220101',
             'snapshot_classification': 'not_in_observed_snapshot'}]
    result = build(rows, {'2022-01-01': ['a', 'b']})
    assert result['counts']['in_both'] == 1
    assert result['old_top300_outside_current_inventory'] == ['b']
    with pytest.raises(ValueError, match='invalid daily'):
        build(rows, {'2022-01-01': ['a', 'a']})
