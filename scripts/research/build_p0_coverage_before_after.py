"""由既有受控證據建立逐日同分母覆蓋交付，不讀寫正式資料庫。"""
from collections import defaultdict
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
INPUTS = (
    'evidence/price-chip-coverage-2017-v1/coverage.log',
    'evidence/price-chip-coverage-2018-2025-v3/coverage.log',
    'evidence/price-chip-coverage-2026early-v1/coverage.log',
    'evidence/price-chip-coverage-v3/coverage.log',
)
PROXY = 'evidence/price-credit-proxy-v2/coverage.log'
FIELDS = {'institutional_flows': ('foreign_investor_net', 'investment_trust_net', 'dealer_net'),
          'credit_transactions': ('margin_balance', 'short_balance')}


def build(coverage_documents, proxy_document):
    """拒絕分母不一致或重疊的未經逐列核對來源，保留未知資格。"""
    by_day = {}
    for document in coverage_documents:
        if document.get('formal_pit') is not False or document.get('candidate_only') is not True:
            raise ValueError('coverage scope not candidate only')
        coverage = document['coverage']
        if set(coverage) != set(FIELDS):
            raise ValueError('unexpected fields')
        tables = {}
        for table, rows in coverage.items():
            indexed = {r['day']: r for r in rows}
            if len(indexed) != len(rows):
                raise ValueError('duplicate day')
            tables[table] = indexed
        if set(tables['institutional_flows']) != set(tables['credit_transactions']):
            raise ValueError('source days differ')
        for day in sorted(tables['institutional_flows']):
            if day in by_day:
                raise ValueError('overlapping source batches')
            flow, credit = tables['institutional_flows'][day], tables['credit_transactions'][day]
            n = flow['price_candidates']
            if type(n) is not int or n < 0 or credit['price_candidates'] != n:
                raise ValueError('denominator mismatch')
            fields = {}
            for table, row in (('institutional_flows', flow), ('credit_transactions', credit)):
                if set(row['field_present']) != set(FIELDS[table]):
                    raise ValueError('unexpected source field')
                for name, value in row['field_present'].items():
                    if type(value) is not int or not 0 <= value <= n:
                        raise ValueError('invalid field count')
                    fields[name] = {'raw_present': value, 'raw_missing': n - value,
                                    'qualified': None, 'proxy_candidate_added': 0}
            by_day[day] = {'day': day, 'price_candidates': n, 'fields': fields}
    if proxy_document.get('formal_pit') is not False or proxy_document.get('candidate_only') is not True:
        raise ValueError('proxy scope not candidate only')
    proxy_days = set()
    if not isinstance(proxy_document['days'], dict):
        raise ValueError('proxy days must be keyed by date')
    for day, row in proxy_document['days'].items():
        if day in proxy_days or day not in by_day:
            raise ValueError('duplicate or unmatched proxy day')
        proxy_days.add(day)
        target = by_day[day]
        if row['price_candidates'] != target['price_candidates']:
            raise ValueError('proxy denominator mismatch')
        for field, source_field in (('margin_balance', 'margin'), ('short_balance', 'short')):
            cell = target['fields'][field]
            count = row.get(source_field + ':equal_raw_proxy', 0)
            conflict = row.get(source_field + ':source_conflict', 0)
            if cell['raw_present'] != 0:
                raise ValueError('overlap requires row-level deduplication')
            if any(type(x) is not int or x < 0 for x in (count, conflict)) or count + conflict > target['price_candidates']:
                raise ValueError('invalid proxy counts')
            cell.update({'proxy_candidate_added': count, 'proxy_source_conflicts': conflict,
                         'raw_or_proxy_candidate': count,
                         'no_accepted_candidate': target['price_candidates'] - count})
    annual = defaultdict(lambda: {'observed_days': 0, 'price_candidate_days': 0, 'fields': defaultdict(lambda: defaultdict(int))})
    for row in by_day.values():
        bucket = annual[row['day'][:4]]
        bucket['observed_days'] += 1
        bucket['price_candidate_days'] += row['price_candidates']
        for field, cell in row['fields'].items():
            for key in ('raw_present', 'raw_missing', 'proxy_candidate_added'):
                bucket['fields'][field][key] += cell[key]
    return {'schema': 'baldr.p0.coverage-before-after.v1', 'days': [by_day[d] for d in sorted(by_day)],
            'annual': annual, 'proxy_days': len(proxy_days),
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': ['candidate price denominator is retrospective and not ordinary-share verified',
                            'raw presence does not establish units, identity or PIT',
                            'proxy candidates are not qualified C until identity and units are verified',
                            'qualified counts, market breakdown and full calendar completeness remain unknown',
                            'raw-or-proxy comparison is provided only for days proven to have no raw overlap']}


def main():
    sources = {}
    documents = []
    for relative in (*INPUTS, PROXY):
        raw = (BASE / relative).read_bytes()
        sources[relative] = hashlib.sha256(raw).hexdigest()
        documents.append(json.loads(raw))
    result = build(documents[:-1], documents[-1])
    result['source_sha256'] = sources
    if len(result['days']) != 2423 or result['proxy_days'] != 19:
        raise ValueError('unexpected evidence scope')
    target = BASE / 'coverage_before_after_v1.json'
    payload = (json.dumps(result, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'days': len(result['days']), 'proxy_days': result['proxy_days'],
                      'sha256': hashlib.sha256(payload).hexdigest(), 'annual': result['annual'],
                      'formal_pit': False}, ensure_ascii=True))


if __name__ == '__main__':
    main()
