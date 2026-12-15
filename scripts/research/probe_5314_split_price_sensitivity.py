"""Retrospective price-only illustration for frozen 5314 pending slots."""
from datetime import datetime, timezone
from decimal import Decimal
import json

from scripts.research.build_pending_research_evidence import DEST
from scripts.research.read_pending_research_evidence import MANIFEST_SHA, read_bundle
from scripts.research.read_5314_monthly_prices import OUT as PRICES, RECEIPT_SHA as PRICE_RECEIPT, read_month
from scripts.research.read_5314_official_notice import OUT as NOTICE, RECEIPT_SHA as NOTICE_RECEIPT, read_notice


def illustrate(slots, prices, terms):
    if (terms['symbol'] != '5314' or terms['new_shares_per_old'] != 20
            or terms['resume_date'] != '2025-03-31' or terms['cash_terms'] is not None):
        raise ValueError('unexpected event terms')
    exit_price = prices.get(terms['resume_date'])
    if not isinstance(exit_price, Decimal) or not exit_price.is_finite() or exit_price <= 0:
        raise ValueError('missing resumption quote')
    result = []
    for slot in slots:
        entry = prices.get(slot['entry'])
        if (slot['symbol'] != '5314' or slot['horizon'] != 20 or slot['model'] != 'lgbm'
                or not terms['pause_start'] <= slot['scheduled_exit'] <= terms['pause_end']
                or not isinstance(entry, Decimal) or not entry.is_finite() or entry <= 0):
            raise ValueError('invalid frozen slot or entry quote')
        result.append({'decision': slot['decision'], 'entry': slot['entry'],
                       'scheduled_exit': slot['scheduled_exit'], 'entry_open': str(entry),
                       'resumption_open': str(exit_price), 'illustrative_gross_price_return':
                       str(exit_price * terms['new_shares_per_old'] / entry - 1),
                       'outcome_status': 'pending'})
    if not result:
        raise ValueError('no frozen slots')
    return result


def main():
    now = datetime.now(timezone.utc)
    base = read_bundle(DEST, manifest_sha256=MANIFEST_SHA, asof=now)
    notice = read_notice(NOTICE, receipt_sha256=NOTICE_RECEIPT, asof=now)
    reports = [read_month(PRICES, month=month, asof=now, receipt_sha256=PRICE_RECEIPT)
               for month in ('2025-02', '2025-03')]
    if notice is None or any(not report['observed'] for report in reports):
        raise ValueError('retrospective sources not available')
    prices = {row['endpoint_date']: Decimal(row['raw_open'].replace(',', ''))
              for report in reports for row in report['rows']}
    slots = [row['slot'] for row in base['rows'] if row['slot']['symbol'] == '5314'
             and row['slot']['horizon'] == 20 and row['slot']['model'] == 'lgbm']
    output = illustrate(slots, prices, notice['terms'])
    print(json.dumps({'slots': output, 'count': len(output), 'notice_sha256': notice['body_sha256'],
                      'price_sources': [{'sha256': r['source_sha256'], 'observed_at': r['observed_at']}
                                        for r in reports], 'base_manifest_sha256': MANIFEST_SHA,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['retrospective price-only arithmetic, not a trade or return label',
                                      'assumes entry and resumption opens are executable',
                                      'ignores costs, cash entitlements, delivery and position sizing',
                                      'retrospective source custody cannot be backdated',
                                      'selected pending slots are not representative or independent']}))


if __name__ == '__main__':
    main()
