"""四檔庫內信用值與事後官方相鄰報表逐欄對照，不倒填歷史時鐘。"""
from collections import Counter
from datetime import datetime
import hashlib
import json

from scripts.research.capture_official_credit_gap import ROOT, OUT
from scripts.research.read_official_credit_capture import read_report, _compare_rows

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
SOURCE_SHA = 'b38db000b2a7810157ce05e87ae5cc875a02cb4b4d371e33ebdb36acdfb27a91'
START_SHA = '0700667b4075156e5380bedbce9fdfdfdd77de7effd85da4cf4f9ad32a106ea3'
SYMBOLS = {'twse': ('2330', '2317'), 'tpex': ('6488', '8069')}


def compare(db_value, official):
    value = official['raw_value']
    if official['status'] != 'equal_raw_proxy' or type(value) is not int or type(db_value) is not int:
        return 'official_conflict_or_missing'
    if db_value == value:
        return 'raw_equal'
    if db_value == value * 1000:
        return 'database_equals_official_times_1000'
    return 'raw_different'


def main():
    raw = (BASE / 'nov17_chip_clock_candidates_v1.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA:
        raise ValueError('database candidate hash mismatch')
    source = json.loads(raw)
    db = {(r['symbol'], r['table']): r['candidate'] for r in source['rows']
          if r['decision_at'] == '2026-11-18T09:00:00+08:00'}
    expected = {(symbol, table) for symbols in SYMBOLS.values() for symbol in symbols
                for table in ('institutional_flows', 'credit_transactions')}
    if set(db) != expected or any(value is None for value in db.values()):
        raise ValueError('database candidate scope mismatch')
    later = datetime.fromisoformat('2026-12-16T06:00:00+08:00')
    earlier = datetime.fromisoformat('2026-11-18T09:00:00+08:00')
    rows = []
    for venue, symbols in SYMBOLS.items():
        first = read_report(BASE / 'official_credit_h20_start_v1', venue=venue,
                            report_date='20261117', decision_at=later, receipt_sha256=START_SHA)
        second = read_report(OUT, venue=venue, report_date='20261118', decision_at=later)
        if first is None or second is None:
            raise ValueError('retrospective official evidence unavailable')
        for symbol in symbols:
            a, b = first.get(symbol), second.get(symbol)
            values = _compare_rows(a, b)
            candidate = db[(symbol, 'credit_transactions')]
            for field, db_field in (('margin', 'margin_balance'), ('short', 'short_balance')):
                rows.append({'symbol': symbol, 'venue_candidate': venue, 'field': field,
                             'database_raw': candidate['values_raw'][db_field],
                             'database_observed_at': candidate['recorded_observed_at'],
                             'first_report_raw': a[field + '_today_raw'] if a else None,
                             'next_report_raw': b[field + '_previous_raw'] if b else None,
                             'first_report_observed_at': a['observed_at'] if a else None,
                             'next_report_observed_at': b['observed_at'] if b else None,
                             'first_report_sha256': a['source_sha256'] if a else None,
                             'next_report_sha256': b['source_sha256'] if b else None,
                             'official_pair_status': values[field]['status'],
                             'comparison': compare(candidate['values_raw'][db_field], values[field]),
                             'official_available_by_earlier_cutoff': bool(a and b and
                                 max(datetime.fromisoformat(a['observed_at']), datetime.fromisoformat(b['observed_at'])) <= earlier),
                             'formal_pit': False})
    counts = dict(Counter(row['comparison'] for row in rows))
    doc = {'schema': 'baldr.p0.nov17-credit-crosscheck.v1', 'rows': rows, 'counts': counts,
           'database_candidates_sha256': SOURCE_SHA, 'earlier_cutoff': earlier.isoformat(),
           'retrospective_cutoff': later.isoformat(), 'candidate_only': True,
           'formal_pit': False, 'promotion_eligible': False,
           'limitations': ['retrospective official bytes were not available at the earlier decision',
                           'venue is a fixed candidate and not independently verified historical identity',
                           'equal raw values do not prove units, provenance, revision history or PIT',
                           'four symbols are not a complete market denominator']}
    payload = (json.dumps(doc, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'nov17_credit_crosscheck_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('output readback mismatch')
    print(json.dumps({'rows': len(rows), 'counts': counts,
                      'official_available_early': sum(r['official_available_by_earlier_cutoff'] for r in rows),
                      'bytes': len(payload), 'sha256': hashlib.sha256(payload).hexdigest()}))


if __name__ == '__main__':
    main()
