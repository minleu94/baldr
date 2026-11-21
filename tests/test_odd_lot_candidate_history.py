from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json

import pandas as pd
import pytest

from app_module.recommendation.odd_lot_candidate_history import build_candidate_history
from data_module.odd_lot_structural_evidence import SourceCapture


DECISION = datetime(2026, 11, 20, 1, tzinfo=timezone.utc)
DAY = date(2026, 10, 22)


def _source(kind, counts):
    name, select = {'daily': ('MI_INDEX', 'type'), 'intraday': ('TWTC7U', 'selectType'), 'afterhours': ('TWT53U', 'selectType')}[kind]
    fields = ['證券代號', '成交股數', '成交筆數', '成交金額']
    row = ['1341', *counts]
    if kind == 'daily':
        fields += ['開盤價', '最高價', '最低價', '收盤價']
        row += ['--'] * 4
    payload = {'stat': 'OK', 'date': '20261022'}
    table = {'fields': fields, 'data': [row]}
    if kind == 'daily':
        payload['tables'] = [table]
    else:
        payload.update(table)
    body = json.dumps(payload, ensure_ascii=False).encode()
    return SourceCapture(f'https://www.twse.com.tw/exchangeReport/{name}?response=json&date=20261022&{select}=ALL', 200, DECISION, body, hashlib.sha256(body).hexdigest())


def _evidence():
    return {DAY: {'daily': _source('daily', ['60', '4', '3512']), 'intraday': _source('intraday', ['60', '4', '3512']), 'afterhours': _source('afterhours', ['0', '0', '0'])}}


def _frame():
    return pd.DataFrame([
        {'日期': '20261021', '證券代號': '1341', '開盤價': 58, '最高價': 60, '最低價': 57, '收盤價': 59, '成交股數': 1000, '成交筆數': 3, '成交金額': 59000},
        {'日期': '20261022', '證券代號': '1341', '開盤價': None, '最高價': None, '最低價': None, '收盤價': None, '成交股數': 60, '成交筆數': 4, '成交金額': 3512},
        {'日期': '20261023', '證券代號': '1341', '開盤價': 59, '最高價': 60, '最低價': 58, '收盤價': 59, '成交股數': 1000, '成交筆數': 3, '成交金額': 59000},
    ])


def test_research_history_excludes_only_verified_date_and_keeps_input():
    frame = _frame()
    result = build_candidate_history(frame=frame, symbol='1341', decision_at=DECISION, expected_market_date=date(2026, 10, 23), source_evidence=_evidence())
    assert result.excluded_sessions == ('2026-10-22',)
    assert list(result.frame['日期']) == ['20261021', '20261023']
    assert len(frame) == 3 and not result.production_bound and not result.historical_pit_eligible


def test_same_day_candidate_requires_taipei_publication_cutoff():
    frame = _frame().iloc[[0]].copy()
    frame.loc[frame.index[0], '日期'] = '20261120'
    before = datetime(2026, 11, 20, 12, 19, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match='candidate_history_before_market_publication_cutoff'):
        build_candidate_history(frame=frame, symbol='1341', decision_at=before, expected_market_date=date(2026, 11, 20), source_evidence={})
    at_cutoff = datetime(2026, 11, 20, 12, 20, tzinfo=timezone.utc)
    result = build_candidate_history(frame=frame, symbol='1341', decision_at=at_cutoff, expected_market_date=date(2026, 11, 20), source_evidence={})
    assert not result.historical_pit_eligible and not result.production_bound


@pytest.mark.parametrize('change', ['missing_evidence', 'partial_price', 'mismatch', 'late', 'duplicate', 'future', 'bad_price', 'wrong_market_day'])
def test_unknown_or_invalid_rows_never_produce_candidate(change):
    frame = _frame()
    evidence = _evidence()
    decision = DECISION
    if change == 'missing_evidence':
        evidence = {}
    elif change == 'partial_price':
        frame.loc[1, '開盤價'] = 58
    elif change == 'mismatch':
        frame.loc[1, '成交金額'] = 3513
    elif change == 'late':
        decision -= timedelta(seconds=1)
    elif change == 'duplicate':
        frame.loc[2, '日期'] = '20261022'
    elif change == 'future':
        frame.loc[2, '日期'] = '20261201'
    elif change == 'bad_price':
        frame.loc[2, '收盤價'] = -1
    else:
        frame.loc[2, '日期'] = '20261024'
    with pytest.raises(ValueError):
        build_candidate_history(frame=frame, symbol='1341', decision_at=decision, expected_market_date=date(2026, 10, 23), source_evidence=evidence)
