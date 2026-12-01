from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import hashlib
import json

import pytest

from data_module.odd_lot_structural_evidence import SourceCapture, assess_odd_lot_only_gap


DAY = date(2026, 10, 22)
CAPTURED = datetime(2026, 11, 20, 1, tzinfo=timezone.utc)


def _capture(kind: str, shares: str, count: str, amount: str) -> SourceCapture:
    path = {'daily': 'MI_INDEX', 'intraday': 'TWTC7U', 'afterhours': 'TWT53U'}[kind]
    fields = ['證券代號', '成交股數', '成交筆數', '成交金額']
    row = ['1341', shares, count, amount]
    if kind == 'daily':
        fields += ['開盤價', '最高價', '最低價', '收盤價']
        row += ['--'] * 4
    table = {'fields': fields, 'data': [row]}
    payload = {'stat': 'OK', 'date': '20261022'}
    if kind == 'daily':
        payload['tables'] = [table]
    else:
        payload.update(table)
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    selector = 'type=ALL' if kind == 'daily' else 'selectType=ALL'
    return SourceCapture(f'https://www.twse.com.tw/exchangeReport/{path}?date=20261022&response=json&{selector}', 200, CAPTURED, body, hashlib.sha256(body).hexdigest())


def _sources():
    return {'daily': _capture('daily', '60', '4', '3,512'),
            'intraday': _capture('intraday', '60', '4', '3,512'),
            'afterhours': _capture('afterhours', '0', '0', '0')}


def test_only_complete_matched_source_evidence_is_candidate():
    result = assess_odd_lot_only_gap(symbol='1341', session=DAY, decision_at=CAPTURED, **_sources())
    assert result.status == 'candidate_odd_lot_only'
    assert result.latest_evidence_at == CAPTURED
    assert result.daily_totals == (60, 4, 3512)


def test_retrospective_capture_does_not_prove_earlier_decision():
    result = assess_odd_lot_only_gap(symbol='1341', session=DAY, decision_at=CAPTURED - timedelta(seconds=1), **_sources())
    assert result.status == 'unknown'
    assert result.reason == 'capture_outside_decision_window'


@pytest.mark.parametrize('change', ['hash', 'url', 'http', 'totals', 'no_price', 'missing_symbol', 'ambiguous', 'early', 'subset'])
def test_unverified_inputs_remain_unknown(change):
    sources = _sources()
    if change == 'hash':
        sources['daily'] = replace(sources['daily'], sha256='0' * 64)
    elif change == 'url':
        sources['daily'] = replace(sources['daily'], url='https://example.test/exchangeReport/MI_INDEX?date=20261022&response=json')
    elif change == 'http':
        sources['daily'] = replace(sources['daily'], status=503)
    elif change == 'totals':
        sources['intraday'] = _capture('intraday', '59', '4', '3,512')
    elif change == 'no_price':
        daily = sources['daily']
        payload = json.loads(daily.body)
        payload['tables'][0]['data'][0][4] = '58.50'
        body = json.dumps(payload, ensure_ascii=False).encode()
        sources['daily'] = replace(daily, body=body, sha256=hashlib.sha256(body).hexdigest())
    elif change == 'ambiguous':
        daily = sources['daily']
        payload = json.loads(daily.body)
        payload['tables'][0]['data'].append(payload['tables'][0]['data'][0])
        body = json.dumps(payload, ensure_ascii=False).encode()
        sources['daily'] = replace(daily, body=body, sha256=hashlib.sha256(body).hexdigest())
    elif change == 'early':
        sources['afterhours'] = replace(sources['afterhours'], received_at=datetime(2026, 10, 22, 5, 0, tzinfo=timezone.utc))
    elif change == 'subset':
        sources['intraday'] = replace(sources['intraday'], url=sources['intraday'].url.replace('selectType=ALL', 'selectType=STOCK'))
    else:
        result = assess_odd_lot_only_gap(symbol='1342', session=DAY, decision_at=CAPTURED, **sources)
        assert result.status == 'unknown'
        return
    result = assess_odd_lot_only_gap(symbol='1341', session=DAY, decision_at=CAPTURED, **sources)
    assert result.status == 'unknown'
