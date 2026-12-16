"""以公告與價格建立 5483 股利應收敏感度，保留真實來源時鐘。"""
from datetime import datetime, timezone
from decimal import Decimal
import gzip
import hashlib
import html
import json
from pathlib import Path
import re

from scripts.research.build_pending_price_sensitivity import scenario

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
ANNOUNCEMENT = BASE / 'mops_5483_dividend_2021_v1'
DETAIL_SHA = '0d820d096c78c4f56088287c659cca9dc066a87ebe110beff9737dda80c8a166'
RECEIPT_SHA = 'aeb8fbbed96ea281062d24318ee3f8ca3fc1e8a20e9c89a50912f76b850d48d8'
PRICES = BASE / 'h20_oldpool_price_scenarios_2022_v1.json.gz'
PRICES_SHA = 'd2d4d7d8b6e0f986eabeadd1bb2491f0c10dd92fbde8cb5d5db7e54d375f1b37'
TERMS = BASE / 'h20_tpex_cash_terms_2022_v1.json.gz'
TERMS_SHA = '5c96bf5eac0724cf8dce03f247086d27f4cce98ff921a3257b616836144e2ca1'
EVENT = '4d5b358708a37707ac3b03467b38298ecdbcb00efed780656f4ddd9c683d1fc0'
OUT = BASE / '5483_dividend_scenarios_2022_v1.json'


def pinned(path, expected, compressed=False):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('input hash mismatch')
    return json.loads(gzip.decompress(raw) if compressed else raw)


def hypothetical(entry, exit_price, ex_day, entry_day, pay_day):
    """股利權益與售股所得分列；稅、入帳及可交易性均為未知。"""
    if not entry_day < ex_day < pay_day:
        raise ValueError('invalid hypothetical entitlement timing')
    values = scenario(entry, exit_price)
    denominator = Decimal(values['buy_gross_twd']) + Decimal(values['buy_fee_twd'])
    proceeds = Decimal(values['sell_gross_twd']) - Decimal(values['sell_fee_twd']) - Decimal(values['sell_tax_twd'])
    entitlement = Decimal('3.5') * 1000
    return {'price_only_net_return_assumed': values['assumed_net_return'],
            'gross_dividend_entitlement_assumed_twd': str(entitlement),
            'gross_dividend_plus_net_trade_return_before_dividend_tax_assumed': str((proceeds + entitlement) / denominator - 1),
            'announced_payment_date': pay_day, 'payment_time': None,
            'entitlement_verified': False, 'payment_verified': False}


def main():
    receipt = pinned(ANNOUNCEMENT / 'detail_receipt.json', RECEIPT_SHA)
    detail = (ANNOUNCEMENT / 'detail.html').read_bytes()
    if hashlib.sha256(detail).hexdigest() != DETAIL_SHA or receipt['sha256'] != DETAIL_SHA:
        raise ValueError('announcement hash mismatch')
    observed = datetime.fromisoformat(receipt['observed_at_utc'])
    if observed.utcoffset() is None or observed > datetime.now(timezone.utc):
        raise ValueError('invalid announcement clock')
    plain = re.sub(r'\s+', '', html.unescape(re.sub(r'<[^>]+>', '', detail.decode('utf-8-sig'))))
    expected = ('每股配發0.1067元', '每股配發3.3933元', '除權（息）交易日:111/01/13',
                '現金股利發放日期:111/02/18', '現金股利預計於111年2月18日')
    if not all(value in plain for value in expected) or Decimal('0.1067') + Decimal('3.3933') != Decimal('3.5'):
        raise ValueError('announcement terms mismatch')
    terms = pinned(TERMS, TERMS_SHA, True)
    if (terms['events'][EVENT]['terms']['現金股利'] != '3.50000000'
            or terms['events'][EVENT]['status'] != 'retrospective_raw_match'):
        raise ValueError('official event terms mismatch')
    prices = pinned(PRICES, PRICES_SHA, True)
    prices_observed = datetime.fromisoformat(prices['metadata']['source_read_finished_at_utc'])
    if prices_observed.utcoffset() is None or prices_observed > datetime.now(timezone.utc):
        raise ValueError('invalid price clock')
    slots, excluded = [], []
    for day in prices['days']:
        for row in day['rows']:
            if row['symbol'] != '5483' or '2022-01-13' not in row['recorded_action_days']:
                continue
            key = {'decision_day': row['decision_day'], 'entry_day': row['entry_day'],
                   'scheduled_exit_day': row['scheduled_exit_day'], 'symbol': '5483'}
            if (row['entry_day'] >= '2022-01-13' or row['recorded_action_days'] != ['2022-01-13']
                    or row['entry_open'] is None or row['scheduled_exit_open'] is None):
                excluded.append({**key, 'reasons': row['reasons'], 'strict_state': 'pending'})
                continue
            estimate = hypothetical(Decimal(row['entry_open']), Decimal(row['scheduled_exit_open']),
                                    '2022-01-13', row['entry_day'], '2022-02-18')
            slots.append({**key, **estimate, 'payment_after_scheduled_exit': '2022-02-18' > row['scheduled_exit_day'],
                          'strict_state': 'pending'})
    result = {'schema': 'baldr.p0.5483-dividend-scenarios.v1', 'event_id': EVENT, 'rows': slots,
              'excluded': excluded, 'announcement_observed_at': observed.isoformat(),
              'price_source_read_finished_at': prices_observed.isoformat(),
              'input_sha256': {'announcement': DETAIL_SHA, 'receipt': RECEIPT_SHA, 'terms': TERMS_SHA, 'prices': PRICES_SHA},
              'candidate_only': True, 'formal_pit': False, 'training_authorized': False, 'promotion_eligible': False,
              'limitations': ['announcement states expected payment, not actual receipt',
                  'assumes 1000 shares before ex date, full fills, no other actions and gross dividend',
                  'dividend tax, transfer fees and actual entitlement are unknown',
                  'after-exit payment cannot fund trades before it is received',
                  'retrospective scenario is neither verified label nor portfolio performance']}
    payload = (json.dumps(result, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    with OUT.open('xb') as output:
        output.write(payload)
    if OUT.read_bytes() != payload:
        raise ValueError('output readback mismatch')
    print(json.dumps({'rows': len(slots), 'excluded': len(excluded),
        'payment_after_exit': sum(row['payment_after_scheduled_exit'] for row in slots),
        'sha256': hashlib.sha256(payload).hexdigest(), 'bytes': len(payload), 'formal_pit': False,
        'training_authorized': False}, sort_keys=True))


if __name__ == '__main__':
    main()
