from datetime import datetime

import pytest

from scripts.research import read_credit_gap_series as series


def test_full_gap_keeps_november_then_december(monkeypatch):
    monkeypatch.setattr(series, 'daily_credit_candidates', lambda venue, decision: iter([{'report_date': '20261130'}]))
    monkeypatch.setattr(series, 'december_credit_candidates', lambda venue, decision: iter([{'report_date': '20261201'}]))
    result = list(series.full_gap_candidates('twse', datetime.fromisoformat('2026-12-16T06:00:00+08:00')))
    assert [row['report_date'] for row in result] == ['20261130', '20261201']


def test_fixed_scope_and_nine_pairs(monkeypatch):
    calls = []

    def fake(folder, **kwargs):
        calls.append((folder, kwargs))
        return {symbol: {'values': {'margin': {'status': 'missing', 'raw_value': None}}, 'sources': [None, None]}
                for symbol in kwargs['symbols']}

    monkeypatch.setattr(series, 'reconcile_report_pair', fake)
    cutoff = datetime.fromisoformat('2026-12-14T21:20:00+08:00')
    result = series.read_gap_series(venue='twse', symbols=['2330', '2317'], decision_at=cutoff)
    assert len(calls) == 9
    assert list(result['series']) == list(series.DAYS)
    assert calls[-1][1]['next_report_date'] == '20261201'
    assert calls[-1][1]['next_receipt_sha256'] == series.NEXT_SHA
    assert all('next_folder' not in args for _, args in calls[:-1])
    assert all(args['decision_at'] == cutoff and args['include_evidence'] for _, args in calls)
    assert result['series'][series.DAYS[0]]['2330']['values']['margin']['raw_value'] is None
    assert result['candidate_only'] and not result['formal_pit'] and not result['promotion_eligible']


@pytest.mark.parametrize('venue,symbols,cutoff', [
    ('invalid', ['2330'], '2026-12-14T21:20:00+08:00'),
    ('twse', ['2330', '2330'], '2026-12-14T21:20:00+08:00'),
    ('twse', [], '2026-12-14T21:20:00+08:00'),
    ('twse', [''], '2026-12-14T21:20:00+08:00'),
    ('twse', ['2330'], '2026-12-14T21:20:00'),
])
def test_invalid_scope(venue, symbols, cutoff):
    with pytest.raises(ValueError):
        series.read_gap_series(venue=venue, symbols=symbols, decision_at=datetime.fromisoformat(cutoff))
def test_daily_credit_additions_and_missing_followup(monkeypatch):
    from datetime import datetime
    from scripts.research import read_credit_gap_series as gap
    def read(folder, *, report_date, **kwargs):
        if report_date not in gap.DAYS[1:3]:
            return {}
        return {'new': dict(report_date=report_date, observed_at='2026-12-16T01:00:00+08:00',
                            source_sha256='a'*64, margin_today_raw=0, margin_previous_raw=0,
                            short_today_raw=1, short_previous_raw=2)}
    monkeypatch.setattr(gap, 'read_report', read)
    a, b = gap.daily_credit_candidates('twse', datetime.fromisoformat('2026-12-16T09:00:00+08:00'))
    assert a['values']['margin']['raw_value'] == 0 and a['values']['short']['raw_value'] is None
    assert b['tier'] == 'D' and b['available_at'] is None


