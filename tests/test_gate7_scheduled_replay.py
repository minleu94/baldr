"""隔離排程重播及封存價格的回歸測試。"""
from datetime import date
from hashlib import sha256
import json
import csv
import os
from pathlib import Path

import pandas as pd
import pytest

from app_module.gate7_scheduled_replay import replay_scheduled_rule


class Strategy:
    def generate_recommendations(self, frame, config):
        if frame.iloc[-1]['證券代號'] == '1002':
            return pd.DataFrame()
        return pd.DataFrame([{'FinalScore': 75.0}])


def bundle():
    symbols = ['1001', '1002']
    dates = pd.bdate_range(end='2026-12-16', periods=60).strftime('%Y-%m-%d').tolist()
    return {'cutoff': '2026-12-16', 'decision_session': '2026-12-17',
            'trading_sessions': dates + ['2026-12-17'],
            'available_at': '2026-12-16T21:00:00+08:00',
            'decision_at': '2026-12-17T21:00:00+08:00',
            'universe': symbols, 'config': {},
            'prices': {s: [{'日期': d, '證券代號': s, '收盤價': 10,
                            '成交股數': 1000} for d in dates]
                       for s in symbols},
            'industry': {s: {'available_at': '2026-12-16T20:00:00+08:00',
                             'data_through': '2026-12-16', 'industries': ['半導體'],
                             'first_change_percent': '1.25'}
                         for s in symbols}}


def run(data, digest=None):
    raw = json.dumps(data).encode()
    return replay_scheduled_rule(raw, digest or sha256(raw).hexdigest(),
                                 cutoff=date(2026, 12, 16),
                                 decision_session=date(2026, 12, 17), configurator=Strategy())


def test_preserves_denominator_and_no_credit():
    result = run(bundle())
    assert result['formal_credit'] is False
    assert [r['symbol'] for r in result['rows']] == ['1001', '1002']
    assert result['rows'][0]['score'] is not None
    assert result['rows'][1]['score'] is None
    assert result['top10'] == ('1001',)


def test_rejects_unbound_or_future_prices():
    with pytest.raises(ValueError, match='hash'):
        run(bundle(), 'bad')
    data = bundle()
    data['prices']['1001'][-1]['日期'] = '2026-12-17'
    with pytest.raises(ValueError, match='history dates'):
        run(data)


def test_rejects_invalid_calendar_and_availability():
    data = bundle()
    data['trading_sessions'].insert(1, '2026-12-16')
    with pytest.raises(ValueError, match='calendar'):
        run(data)
    data = bundle()
    data['available_at'] = '2026-12-17T22:00:00+08:00'
    with pytest.raises(ValueError, match='availability'):
        run(data)


def test_future_industry_context_cannot_select_candidate():
    data = bundle()
    data['industry']['1001']['available_at'] = '2026-12-17T21:00:01+08:00'
    result = run(data)
    assert '1001' not in result['top10']
    data['available_at'] = '2026-12-16T21:00:00'
    with pytest.raises(ValueError, match='availability'):
        run(data)


def test_optional_prior_csv_receipt():
    path = os.environ.get('GATE7_W05_REFERENCE_CSV')
    if not path:
        pytest.skip('set GATE7_W05_REFERENCE_CSV to verify historical reference')
    raw = Path(path).read_bytes()
    assert sha256(raw).hexdigest() == '58c4b998c632529b8a353fb58d9516cab688810968c838771bf0c67dc8296845'
    rows = list(csv.DictReader(raw.decode('utf-8-sig').splitlines()))
    assert len(rows) == len({r['symbol'] for r in rows}) == 145
    assert sum(bool(r['strategy_score']) for r in rows) == 29
    assert sum(r['offline_top10'].lower() == 'true' for r in rows) == 10
    assert all(r['formal_credit'].lower() == 'false' for r in rows)
    from app_module.gate7_scheduled_replay import replay_reference_scores
    replay = replay_reference_scores(raw)
    assert replay['context_mode'] == 'historical_price_only_industry_missing'
    assert replay['top10'] == ('3260', '2471', '3036', '3702', '7717', '3035',
                               '2395', '3661', '3081', '6526')
    assert len(replay['evaluation'].decision.assessments) == 145
    assert sum(d.scored for d in replay['evaluation'].dispositions) == 29


def test_optional_real_strategy_replay():
    path = os.environ.get('GATE7_W05_REFERENCE_CSV')
    if not path:
        pytest.skip('設定 GATE7_W05_REFERENCE_CSV 啟用歷史重播')
    from types import SimpleNamespace
    from app_module.saved_recommendation_queries import (
        build_recommendation_execution_queries, execution_result_config,
    )
    from decision_module.strategy_configurator import StrategyConfigurator

    raw = Path(path).read_bytes()
    assert sha256(raw).hexdigest() == '58c4b998c632529b8a353fb58d9516cab688810968c838771bf0c67dc8296845'
    reference = list(csv.DictReader(raw.decode('utf-8-sig').splitlines()))
    # 僅讀取指定結果的已驗證 canonical snapshot。
    root = Path('F:/Min/Python/Project/FA_Data/output')
    queries = build_recommendation_execution_queries(SimpleNamespace(output_root=root))
    saved = queries.get('rec_c68499efb9a94c82bb651e1c0db1ea80')
    assert saved is not None and saved.execution is not None
    assert saved.payload_hash == 'sha256:0c79081e2f9fc06e38808715ba2a6176a914ce71c15d7a9a1cc387d02fb2a611'
    config = execution_result_config(saved.execution)
    source = Path('output/formal_daily_publications/rule_source/clock-20261217-machine-v2-2b97416cbc61-1a3d810fecda/source/daily_price_window.json')
    price_raw = source.read_bytes()
    assert sha256(price_raw).hexdigest() == '35954a963a95a0cf21269e381b01428e957e1b047ff400c0f1d72d8b69bd03de'
    window = json.loads(price_raw)
    universe = [r['symbol'] for r in reference]
    prices = {s: [] for s in universe}
    for row in window['source_payload']['records']:
        symbol = row['證券代號']
        if symbol not in prices:
            continue
        row['日期'] = date.fromisoformat(row['日期']).isoformat()
        for key in ('開盤價', '最高價', '最低價', '收盤價', '成交股數', '成交金額', '成交筆數'):
            row[key] = pd.to_numeric([row[key]]).tolist()[0]
        for name, field in zip(('Open', 'High', 'Low', 'Close', 'Volume'),
                               ('開盤價', '最高價', '最低價', '收盤價', '成交股數')):
            row[name] = row[field]
        prices[symbol].append(row)
    assert all(len(rows) == 60 for rows in prices.values())
    sessions = sorted({r['日期'] for rows in prices.values() for r in rows})
    bundle_data = {'cutoff': '2026-12-16', 'decision_session': '2026-12-17',
                   'trading_sessions': sessions + ['2026-12-17'],
                   'available_at': window['max_available_timestamp'],
                   'decision_at': '2026-12-17T21:11:01+08:00', 'universe': universe,
                   'prices': prices, 'config': config, 'historical_price_only': True}
    encoded = json.dumps(bundle_data, ensure_ascii=False).encode()
    result = replay_scheduled_rule(encoded, sha256(encoded).hexdigest(),
                                   cutoff=date(2026, 12, 16), decision_session=date(2026, 12, 17),
                                   configurator=StrategyConfigurator())
    assert result['context_mode'] == 'historical_price_only_industry_missing'
    assert len(result['rows']) == 145
    assert sum(row['score'] is not None for row in result['rows']) == 29
    assert result['top10'] == ('3260', '2471', '3036', '3702', '7717', '3035',
                               '2395', '3661', '3081', '6526')
