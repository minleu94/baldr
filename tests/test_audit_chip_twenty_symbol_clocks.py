import pytest

from scripts.research.audit_chip_twenty_symbol_clocks import select_sample


def test_sample_is_fixed_by_earliest_ranked_lists_without_later_outcomes():
    def group(first, second):
        return {'2022-01-03': {'top': first}, '2022-01-04': {'top': second}}
    ten = [f'{i:04d}' for i in range(10)]
    later = [f'{i:04d}' for i in range(10, 20)]
    report = {'folds': {'2022': {'fits': {'hgb_combined': {'daily': group(ten, later)},
                                           'lgbm_combined': {'daily': group(ten, later)}}}}}
    assert select_sample(report, size=15) == (ten + later[:5], '2022-01-04')
    report['folds']['2022']['fits']['hgb_combined']['daily']['2022-01-05'] = {'top': ten}
    with pytest.raises(ValueError, match='日期不一致'):
        select_sample(report)
