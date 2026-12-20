"""Gate 7 同池及零股帳本契約測試。"""
from datetime import date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
import os
from pathlib import Path

import pytest

from ml_module.gate7_paper_comparison import (
    TOP_ARMS, CorporateClaim, Match, Score, build_comparison as build, comparison_from_csv, costs, entry_ledger, read_target_csv,
    settle_position, summarize,
)


def build_comparison(roster, scores, *, cutoff, signal_day):
    return build(roster, scores, cutoff=cutoff, signal_day=signal_day,
                 sessions=(signal_day, cutoff.date(), cutoff.date() + timedelta(days=1)))


def odd_match(price, shares, stamp, source, symbol, side, **kwargs):
    return Match(Decimal(price), shares, stamp, stamp, source, True, venue='intraday_odd_lot',
                 symbol=symbol, side=side, action_clear=True, **kwargs)


def sample():
    roster = tuple(f'{i:04d}' for i in range(150))
    cutoff = datetime.fromisoformat('2026-12-17T08:00:00+08:00')
    signal_day = date(2026, 12, 16)
    scores = {a: tuple(Score(s, i+1, cutoff, signal_day, cutoff) for i, s in enumerate(roster)
                       if not (j in (0, 2) and i in range(j*2, j*2+2)))
              for j, a in enumerate(TOP_ARMS)}
    return roster, scores, cutoff, signal_day


def test_common_pool_preserves_original_denominator_and_rational_weights():
    roster, scores, cutoff, day = sample()
    # 兩個策略共缺六檔，其他策略覆蓋不影響共同池
    scores['a0'] = tuple(r for r in scores['a0'] if r.symbol not in ('0002', '0003'))
    c = build_comparison(roster, scores, cutoff=cutoff, signal_day=day)
    assert len(c.roster) == 150 and len(c.common) == 144
    assert c.targets[-1].weight == Fraction(1, 144)
    for arm in (*TOP_ARMS, 'equal_weight'):
        assert sum(t.weight for t in c.targets if t.arm == arm) == 1


def test_future_score_rejected():
    roster, scores, cutoff, day = sample()
    scores[TOP_ARMS[0]] += (Score('extra', 999, datetime.fromisoformat('2026-12-17T08:00:01+08:00'), day, cutoff),)
    with pytest.raises(ValueError, match='截止'):
        build_comparison(roster, scores, cutoff=cutoff, signal_day=day)


def test_source_clock_and_t1_are_enforced():
    roster, scores, cutoff, day = sample()
    original = scores['manual_rule'][0]
    scores['manual_rule'] = (Score(original.symbol, original.rank, cutoff, day,
                                  datetime.fromisoformat('2026-12-17T08:00:01+08:00')),
                             *scores['manual_rule'][1:])
    with pytest.raises(ValueError, match='截止'):
        build_comparison(roster, scores, cutoff=cutoff, signal_day=day)
    roster, scores, cutoff, day = sample()
    scores['v27_hgb'] = tuple(r for r in scores['v27_hgb'] if r.symbol != '0002')
    with pytest.raises(ValueError, match='完整覆蓋'):
        build_comparison(roster, scores, cutoff=cutoff, signal_day=day)
    roster, scores, cutoff, day = sample()
    with pytest.raises(ValueError, match='T-1'):
        build_comparison(roster, scores, cutoff=cutoff, signal_day=cutoff.date())


def test_costs_and_unverified_prepayment_and_liquidity():
    assert costs(Decimal(100000), sell=True) == (Decimal(49), Decimal(300), Decimal(150))
    assert costs(Decimal(1000), sell=False)[0] == 20
    roster, scores, cutoff, day = sample()
    c = build_comparison(roster, scores, cutoff=cutoff, signal_day=day)
    entry_day = date(2026, 12, 18)
    stamp = datetime.fromisoformat('2026-12-18T09:10:00+08:00')
    symbol = c.targets[0].symbol
    match = odd_match(100, 3, stamp, 'source', symbol, 'buy', requires_prepayment=True)
    args = dict(capital=Decimal(100000), entry_day=entry_day, as_of=stamp,
                matches={symbol: match}, verified_sources=frozenset({'source'}))
    assert all(r['state'] == 'pending' for r in entry_ledger(c, **args))
    match = odd_match(100, 3, stamp, 'source', symbol, 'buy', prepaid=True, requires_prepayment=True)
    args['matches'] = {symbol: match}
    ledger = entry_ledger(c, **args)
    assert ledger[0]['shares'] == 3 and ledger[0]['fee'] == 20
    assert not any(r['formal_credit'] for r in ledger)
    assert ledger[0]['cash'] == Decimal(10000) - Decimal(300) - Decimal(20) - Decimal('0.45')
    assert settle_position(ledger[0], entry_day=entry_day, exit_day=date(2027, 1, 18),
                           sessions=(entry_day, date(2027, 1, 18)), as_of=stamp, match=None,
                           verified_sources=frozenset())['exit_state'] == 'pending'


def test_exit_requires_full_available_matching_and_h20():
    row = dict(state='filled', shares=3, symbol='a', entry_day=date(2026, 12, 18))
    day = date(2027, 1, 18)
    stamp = datetime.fromisoformat('2027-01-18T09:10:00+08:00')
    match = odd_match(110, 3, stamp, 'exit', 'a', 'sell')
    entry = date(2026, 12, 18)
    sessions = tuple(entry + timedelta(days=i) for i in range((day-entry).days+1))
    args = dict(entry_day=entry, exit_day=day, sessions=sessions,
                as_of=stamp, match=match, verified_sources=frozenset({'exit'}))
    assert settle_position(row, **args)['exit_state'] == 'settled'
    args['verified_sources'] = frozenset()
    assert settle_position(row, **args)['exit_state'] == 'pending'
    claim = CorporateClaim(Decimal(100), stamp, 'action', 'a')
    assert settle_position(row, **args, corporate_receivable=claim)['exit_state'] == 'pending'
    args['verified_sources'] = frozenset({'action'})
    assert settle_position(row, **args, corporate_receivable=claim)['exit_state'] == 'receivable'


def test_summary_withholds_unverified_return_and_includes_both_legs():
    roster, scores, cutoff, day = sample()
    c = build_comparison(roster, scores, cutoff=cutoff, signal_day=day)
    entry = date(2026, 12, 18)
    stamp = datetime.fromisoformat('2026-12-18T09:10:00+08:00')
    matches = {t.symbol: odd_match(100, 999, stamp, 'entry', t.symbol, 'buy') for t in c.targets}
    rows = entry_ledger(c, capital=Decimal(100000), entry_day=entry, as_of=stamp,
                        matches=matches, verified_sources=frozenset({'entry'}))
    assert summarize(c, rows, capital=Decimal(100000))['manual_rule']['net_return'] is None
    with pytest.raises(ValueError, match='缺列'):
        summarize(c, rows[:-1], capital=Decimal(100000))
    with pytest.raises(ValueError, match='重複'):
        summarize(c, rows + [rows[0]], capital=Decimal(100000))
    exit_day = entry + timedelta(days=20)
    exit_stamp = datetime.fromisoformat(exit_day.isoformat() + 'T09:10:00+08:00')
    settled = [settle_position(r, entry_day=entry, exit_day=exit_day,
                               sessions=tuple(entry + timedelta(days=i) for i in range(21)), as_of=exit_stamp,
                               match=odd_match(110, 999, exit_stamp, 'exit', r['symbol'], 'sell'),
                               verified_sources=frozenset({'exit'})) for r in rows]
    summaries = summarize(c, settled, capital=Decimal(100000))
    for arm, summary in summaries.items():
        group = [r for r in settled if r['arm'] == arm]
        assert all(r['exit_state'] == 'settled' for r in group)
        expected = (sum(r['cash'] + r['net_proceeds'] for r in group) / Decimal(100000)) - 1
        assert summary['net_return'] == expected
        assert summary['commission'] == sum(r['fee'] + r['exit_fee'] for r in group)
        assert summary['turnover'] == sum(r['budget'] - r['cash'] - r['fee'] - r['slippage']
                                           + r['exit_gross'] for r in group)


def test_real_target_csv_opt_in():
    path = os.environ.get('GATE7_W06_TARGET_CSV')
    if not path:
        pytest.skip('未提供唯讀真實目標 CSV')
    rows = read_target_csv(Path(path))
    expected = {'manual_rule': 10, 'scheduled_rule_t1_offline': 10, 'a0': 10,
                'v27_hgb_t1_research': 10, 'equal_weight': 145}
    assert {r['arm'] for r in rows} == set(expected)
    assert len({(r['arm'], r['symbol']) for r in rows}) == len(rows)
    for arm, count in expected.items():
        subset = [r for r in rows if r['arm'] == arm]
        assert len(subset) == count
        assert sum(Fraction(int(r['target_weight_numerator']), int(r['target_weight_denominator']))
                   for r in subset) == 1
        assert all(r['formal_credit'].lower() == 'false' for r in subset)
    assert {r['symbol'] for r in rows if r['observed_disposition_prefunding'] != 'none_observed'} == {
        '3529', '6274', '7717', '8046'}
    import hashlib
    import json
    locked = Path('output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/decision_20261217.json').read_bytes()
    assert hashlib.sha256(locked).hexdigest() == '44d41e08bd8fd12f6fa23be21e3ca55c01bb4f58e1fa6193b91937ca6583e8e3'
    roster = tuple(r['symbol'] for r in json.loads(locked)['roster'])
    cutoff = datetime.fromisoformat('2026-12-17T21:11:01+08:00')
    c = comparison_from_csv(Path(path), sha256='7fbffa4bf60b60f17bb495f3b8edc67b53f2a21fef786cc2137492d01e3e3545',
                            roster=roster, cutoff=cutoff, signal_day=date(2026, 12, 16),
                            sessions=(date(2026, 12, 16), date(2026, 12, 17), date(2026, 12, 18)))
    ledger = entry_ledger(c, capital=Decimal(100000), entry_day=date(2026, 12, 18), as_of=cutoff,
                          matches={}, verified_sources=frozenset())
    assert len(ledger) == 185 and all(r['state'] == 'pending' for r in ledger)
    assert c.observation_only and set(c.missing['excluded']) == {'0050', '0052', '0056', '3491', '6173'}
    assert all(v['net_return'] is None for v in summarize(c, ledger, capital=Decimal(100000)).values())
    previous = Path(path).with_name('gate7_w06_odd_lot_execution_pending_20261217.csv')
    assert hashlib.sha256(previous.read_bytes()).hexdigest() == 'e0afa3709de417383c40fb8f563ed574d0f5fcfaf20b91e52cf07f9ac433ef1e'
    pending = read_target_csv(previous)
    assert len(pending) == 165 and len({r['symbol'] for r in pending}) == 145
    for market in ('twse', 'tpex'):
        source = previous.with_name(f'gate7_w06_odd_lot_{market}_20261217.json')
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        assert {r['odd_lot_source_sha256'] for r in pending if r['market'] == market} == {digest}
    assert all(r['execution_status'] == 'pending' and not r['first_match_time']
               and not r['first_match_shares'] for r in pending)
