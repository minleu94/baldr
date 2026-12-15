"""Match frozen pending 5820 slots against the observed official merger notice."""
from collections import Counter
from datetime import datetime, timezone
import json

from scripts.research.build_pending_research_evidence import DEST
from scripts.research.read_pending_research_evidence import MANIFEST_SHA, read_bundle
from scripts.research.read_5820_merger_notice import OUT, RECEIPT_SHA, read_notice
from scripts.research.read_5820_monthly_prices import OUT as PRICE_OUT, RECEIPT_SHA as PRICE_SHA, read_month


def main():
    now = datetime.now(timezone.utc)
    evidence = read_bundle(DEST, manifest_sha256=MANIFEST_SHA, asof=now)
    notice = read_notice(OUT, receipt_sha256=RECEIPT_SHA, asof=now)
    if notice is None:
        raise ValueError('official notice not yet observed')
    terms = notice['terms']
    price_reports = [read_month(PRICE_OUT, month=month, receipt_sha256=PRICE_SHA, asof=now)
                     for month in ('2022-09', '2022-10')]
    prices = {item['endpoint_date']: item for report in price_reports for item in report['rows']}
    rows = [row for row in evidence['rows'] if row['slot']['symbol'] == '5820']
    if not rows:
        raise ValueError('no frozen 5820 slots')
    counts, days = Counter(), set()
    for item in rows:
        slot = item['slot']
        end = slot['scheduled_exit']
        if (slot['entry'] >= terms['halt_date'] or end < terms['halt_date']
                or item['endpoints']['scheduled_exit']['current_db_open'] != 'missing_or_invalid'
                or slot['entry'] not in prices or prices[slot['entry']]['status'] != 'source_open_positive'):
            raise ValueError('unexpected frozen slot boundary')
        counts['halt_before_termination' if end < terms['termination_date'] else 'on_or_after_termination'] += 1
        days.add(end)
    latest_decision = max(item['slot']['decision'] for item in rows)
    cutoff = datetime.fromisoformat(latest_decision + 'T21:20:00+08:00')
    if read_notice(OUT, receipt_sha256=RECEIPT_SHA, asof=cutoff) is not None:
        raise ValueError('historical evidence unexpectedly available')
    print(json.dumps({'symbol': '5820', 'frozen_pending_slots': len(rows),
                      'distinct_scheduled_exit_dates': len(days), 'classification': dict(counts),
                      'retrospective_official_entry_prices_matched_slots': len(rows),
                      'distinct_official_entry_dates': len({item['slot']['entry'] for item in rows}),
                      'quote_source_sha256': [report['source_sha256'] for report in price_reports],
                      'terms': terms, 'source_sha256': notice['source_sha256'],
                      'source_observed_at': notice['observed_at'], 'url': notice['url'],
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['frozen predictions are not proof of purchases or holdings',
                                      'gross merger value is not net settlement or payment time',
                                      'official raw evidence captured retrospectively',
                                      'no outcome replaced and no performance calculated']}))


if __name__ == '__main__':
    main()
