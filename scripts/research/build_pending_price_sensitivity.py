"""對已找回端點的舊槽位計算明示假設價格敏感度，不改原結算。"""
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_DOWN
import ctypes
import hashlib
import json
import sqlite3

from scripts.research.audit_pending_price_presence import PRICE_DB
from scripts.research.historical_issuer_crosswalk import ROOT

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
SOURCE_SHA = 'b6d95083597b850c2fbef016f7431394273c8600b55722ea6e54a3a314cc6592'
SHARES = Decimal(1000)
RATE = Decimal('0.001425')
TAX = Decimal('0.003')
CENT = Decimal('0.01')


def io_counts():
    counters = (ctypes.c_uint64 * 6)()
    if not ctypes.windll.kernel32.GetProcessIoCounters(ctypes.c_void_p(-1), ctypes.byref(counters)):
        raise OSError('process IO counters unavailable')
    return counters[3], counters[4]


def valid_price(value):
    try:
        result = Decimal(str(value).replace(',', ''))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return result if result.is_finite() and result > 0 else None


def scenario(entry, exit_price):
    """固定一千股、無最低手續費及滑價；只供事後假設情境。"""
    if not all(isinstance(p, Decimal) and p.is_finite() and p > 0 for p in (entry, exit_price)):
        raise ValueError('invalid prices')
    buy, sell = entry * SHARES, exit_price * SHARES
    buy_fee = (buy * RATE).quantize(CENT, rounding=ROUND_DOWN)
    sell_fee = (sell * RATE).quantize(CENT, rounding=ROUND_DOWN)
    tax = (sell * TAX).quantize(CENT, rounding=ROUND_DOWN)
    net = sell - sell_fee - tax
    return {'entry_price_twd': str(entry), 'exit_price_twd': str(exit_price),
            'entry_shares_assumed': 1000, 'buy_gross_twd': str(buy), 'buy_fee_twd': str(buy_fee),
            'sell_gross_twd': str(sell), 'sell_fee_twd': str(sell_fee), 'sell_tax_twd': str(tax),
            'assumed_net_return': str(net / (buy + buy_fee) - 1)}


def main():
    before = io_counts()
    raw = (BASE / 'unresolved_evidence_v1.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA:
        raise ValueError('source hash mismatch')
    source = json.loads(raw)
    if (source['schema'] != 'baldr.p0.unresolved-evidence.v1' or source['formal_pit'] is not False
            or source['promotion_eligible'] is not False or len(source['slots']) != 3757):
        raise ValueError('unexpected evidence scope')
    candidates = [row for row in source['slots'] if any(e['retrospective_official_price'] is not None
                                                        for e in row['endpoint_evidence'].values())]
    if len(candidates) != 3010:
        raise ValueError('unexpected candidate scope')
    keys = {(row['slot']['symbol'], row['slot'][role]) for row in candidates
            for role, endpoint in row['endpoint_evidence'].items() if endpoint['current_db_open'] == 'positive'}
    prices = {}
    snapshot_started = datetime.now(timezone.utc)
    with sqlite3.connect(PRICE_DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        for symbol, day in sorted(keys):
            found = db.execute('SELECT "開盤價" FROM daily_prices WHERE "證券代號"=? AND "日期"=?',
                               (symbol, day.replace('-', ''))).fetchall()
            if len(found) > 1:
                raise ValueError('ambiguous current price')
            prices[(symbol, day)] = valid_price(found[0][0]) if found else None
    snapshot_finished = datetime.now(timezone.utc)
    rows, counts = [], Counter()
    for row in candidates:
        slot, endpoints = row['slot'], {}
        for role, item in row['endpoint_evidence'].items():
            official = item['retrospective_official_price']
            if item['current_db_open'] == 'positive':
                price = prices[(slot['symbol'], slot[role])]
                endpoints[role] = {'price': price, 'source': 'current_read_only_price_store'}
            elif official is not None:
                price = valid_price(official['open_raw'])
                endpoints[role] = {'price': price, 'source': 'retrospective_official_quote',
                                   'source_sha256': official['source_sha256'], 'observed_at': official['observed_at']}
            else:
                endpoints[role] = {'price': None, 'source': 'missing'}
        if any(item['price'] is None for item in endpoints.values()):
            counts['missing_or_changed_endpoint'] += 1
            continue
        values = scenario(endpoints['entry']['price'], endpoints['scheduled_exit']['price'])
        counts['two_endpoint_scenarios'] += 1
        rows.append({'slot': slot, 'strict_state': 'pending', 'sensitivity_state': 'price_only_assumption',
                     'endpoints': {role: {**item, 'price': str(item['price'])} for role, item in endpoints.items()},
                     'scenario': values})
    result = {'schema': 'baldr.p0.pending-price-sensitivity.v1', 'rows': rows, 'counts': dict(counts),
              'source_sha256': SOURCE_SHA, 'snapshot_started_at': snapshot_started.isoformat(),
              'snapshot_finished_at': snapshot_finished.isoformat(), 'price_keys_queried': len(keys),
              'original_strict_states': source['strict_states'], 'candidate_only': True, 'formal_pit': False,
              'promotion_eligible': False, 'training_eligible': False,
              'assumptions': ['1000 shares enter and exit at supplied open prices with full liquidity',
                              'no intervening corporate actions, cash rights or symbol changes',
                              '0.1425% each commission, 0.3% sell tax, truncated to cents, no minimum or slippage'],
              'limitations': ['no-action and execution assumptions are unverified and can materially alter results',
                              'current price store is a retrospective snapshot with unproven original version or license',
                              'selected missing slots are biased and overlap; no portfolio performance is calculated',
                              'not PIT or valid training outcomes; original slots remain pending',
                              'snapshot completion is not this artifact build completion']}
    payload = (json.dumps(result, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'pending_price_sensitivity_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    after = io_counts()
    print(json.dumps({'counts': dict(counts), 'price_keys': len(keys), 'sha256': hashlib.sha256(payload).hexdigest(),
                      'bytes': len(payload), 'process_logical_read_bytes': after[0] - before[0],
                      'process_logical_write_bytes': after[1] - before[1]}))


if __name__ == '__main__':
    main()
