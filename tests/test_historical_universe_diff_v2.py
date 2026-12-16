import pytest

from scripts.research.build_historical_universe_diff_v2 import assemble, possible_foreign_rename


def test_name_rule_and_crosswalk_remain_candidates():
    names = [{'name': 'F-甲', 'first_day': '2015-01-01', 'last_day': '2016-06-24', 'before_termination_rows': 2},
             {'name': '甲-KY', 'first_day': '2016-06-27', 'last_day': '2017-01-01', 'before_termination_rows': 3}]
    assert possible_foreign_rename(names)
    changed = [names[0], {**names[1], 'name': '乙-KY'}]
    assert not possible_foreign_rename(changed)
    assert not possible_foreign_rename([names[0], {**names[1], 'first_day': '2016-06-24'}])
    assert not possible_foreign_rename([{**names[0], 'last_day': '2016-06-27'}, names[1]])
    universe = {'rows': [{'symbol': '1111', 'formal_pit': False}, {'symbol': '2222', 'formal_pit': False}]}
    evidence = {'rows': [{'symbol': '1111', 'termination_date': '2019-01-01', 'observed_names': names}]}
    rows, counts = assemble(universe, evidence)
    assert counts == {'multiple_observed_names': 1, 'foreign_short_name_rule_consistent': 1}
    assert rows[1]['termination_name_evidence'] is None
    assert all(row['formal_pit'] is False for row in rows)


def test_missing_or_duplicate_symbols_rejected():
    with pytest.raises(ValueError):
        assemble({'rows': [{'symbol': '1'}]}, {'rows': [{'symbol': '2'}]})
    with pytest.raises(ValueError):
        assemble({'rows': [{'symbol': '1'}, {'symbol': '1'}]}, {'rows': []})
