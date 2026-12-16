from scripts.research.build_credit_source_conflicts import differences


def test_conflict_retains_both_values_and_does_not_fill_missing():
    first = {'2330': {'margin_today_raw': 10, 'short_today_raw': None,
                      'source_sha256': 'a', 'observed_at': '2026-12-15T00:00:00+00:00'},
             '2317': {'margin_today_raw': 4, 'short_today_raw': 2,
                      'source_sha256': 'a', 'observed_at': '2026-12-15T00:00:00+00:00'}}
    second = {'2330': {'margin_previous_raw': 12, 'short_previous_raw': 0,
                       'source_sha256': 'b', 'observed_at': '2026-12-16T00:00:00+00:00'}}
    rows = differences('twse', '20261118', '20261119', first, second)
    assert len(rows) == 1
    assert rows[0]['today_raw'] == 10 and rows[0]['next_previous_raw'] == 12
    assert rows[0]['today_source_sha256'] == 'a' and rows[0]['next_source_sha256'] == 'b'
    assert rows[0]['resolution'] == 'unresolved_conflict' and rows[0]['formal_pit'] is False
