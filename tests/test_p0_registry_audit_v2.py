"""核對巢狀事件成對與合成資料不得猜測。"""
import pytest

from scripts.research.build_p0_registry_audit import event_categories, nested_lifecycle


def row(key, status, *, spec=None):
    return {'run_id': 'r', 'fit_key': key, 'details': {'status': status},
            'spec': spec if spec is not None else {'x': 1}}


def test_nested_pairs_and_missing_terminal_remain_unknown():
    rows = [row('outer:planned:a', 'planned'), row('outer:fit_succeeded:a', 'fit_succeeded'),
            row('outer:planned:b', 'planned'), row('outer:planned:c', 'planned'),
            row('outer:fit_failed:c', 'fit_failed')]
    assert nested_lifecycle(rows) == {'planned': 3, 'succeeded': 1, 'failed': 1,
                                      'planned_without_terminal': 1}
    assert event_categories(rows) == {'unclassified:planned': 3,
                                      'unclassified:completed_claimed': 1,
                                      'unclassified:failed_claimed': 1}
    assert event_categories([row('x', 'planned', spec={'synthetic_only': True})]) == {
        'synthetic_explicit:planned': 1}


@pytest.mark.parametrize('rows', [
    [row('outer:fit_succeeded:a', 'fit_succeeded')],
    [row('outer:planned:a', 'planned'), row('outer:fit_succeeded:a', 'fit_succeeded', spec={'x': 2})],
    [row('outer:planned:a', 'planned'), row('outer:fit_succeeded:a', 'fit_succeeded'),
     row('outer:fit_failed:a', 'fit_failed')],
    [row('outer:planned:a', 'fit_succeeded')],
])
def test_nested_invalid_lifecycle_is_rejected(rows):
    with pytest.raises(ValueError):
        nested_lifecycle(rows)
