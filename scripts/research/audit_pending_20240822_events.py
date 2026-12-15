"""Match frozen 2024-08-22 missing endpoints to retained TWSE event responses."""
from collections import Counter
from datetime import datetime
import hashlib
import json

from scripts.research.audit_warmup_capital_terms import OFFICIAL
from scripts.research.build_pending_research_evidence import DEST
from scripts.research.read_pending_research_evidence import MANIFEST_SHA, read_bundle


def main():
    doc = read_bundle(DEST, manifest_sha256=MANIFEST_SHA, asof=datetime.now().astimezone())
    missing = [(row['slot']['symbol'], name) for row in doc['rows'] for name, endpoint in row['endpoints'].items()
               if endpoint['day'] == '2024-08-22' and endpoint['current_db_open'] == 'missing_or_invalid'
               and endpoint['retrospective_official_price'] is None]
    if not missing:
        raise ValueError('missing slots absent')
    root = OFFICIAL.parent
    index = [json.loads(line) for line in (root.parent / 'raw_index.jsonl').read_bytes().splitlines()]
    matches = []
    for family, symbols in (('twse.TWTAWU.halt_resume', {'2887', '2888'}),
                            ('twse.TWTAUU.capital_reduction_result', {'3481'})):
        rel = f'raw/{family}/year=2024/response.json'
        records = [row for row in index if row.get('response_path') == rel]
        if len(records) != 1 or records[0].get('http_headers_used_as_publication_time') is not False:
            raise ValueError('source lineage mismatch')
        entry = records[0]
        raw = (root / family / 'year=2024' / 'response.json').read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if entry.get('response_sha256') != 'sha256:' + digest:
            raise ValueError('source hash mismatch')
        observed = datetime.fromisoformat(entry['retrieved_at'])
        if observed.utcoffset() is None:
            raise ValueError('invalid observation clock')
        payload = json.loads(raw)
        fields = payload['fields']
        symbol_field = '證券代號' if family.startswith('twse.TWTAWU') else '股票代號'
        for values in payload['data']:
            row = dict(zip(fields, values, strict=True))
            if str(row[symbol_field]).strip() in symbols:
                matches.append({'family': family, 'symbol': str(row[symbol_field]).strip(), 'row': row,
                                'source_sha256': digest, 'observed_at': observed.isoformat()})
    print(json.dumps({'day': '2024-08-22', 'missing_slots': len(missing),
                      'slots_by_symbol_endpoint': {f'{sym}:{name}': count
                                                  for (sym, name), count in Counter(missing).items()},
                      'source_rows': matches, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False, 'limitations': ['retrospective event sources',
                      'source rows require per-event date interpretation',
                      'no proof of actual fills or historical source version']}))


if __name__ == '__main__':
    main()
