"""將終止事件候選與原始來源收據連結，保留事後取得時間。"""
from collections import Counter
import csv
import gzip
import hashlib
import io
import json

from scripts.research.audit_termination_price_identity import FOLDER, MANIFEST_SHA
from scripts.research.terminated_price_chip_coverage import CROSSWALK, CROSSWALK_SHA


def main():
    manifest_raw = (FOLDER / 'manifest.json').read_bytes()
    if hashlib.sha256(manifest_raw).hexdigest() != MANIFEST_SHA:
        raise ValueError('manifest hash mismatch')
    manifest = json.loads(manifest_raw)
    name = 'issuer_termination_events_2014_2026.csv.gz'
    raw = (FOLDER / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest['artifacts'][name]['sha256']:
        raise ValueError('event hash mismatch')
    records = list(csv.DictReader(io.StringIO(gzip.decompress(raw).decode('utf8'))))
    if len(records) != manifest['artifacts'][name]['row_count']:
        raise ValueError('event count mismatch')
    index = {}
    for row in records:
        key = (row['market'], row['code'], row['termination_date'])
        if key in index:
            raise ValueError('duplicate event key')
        index[key] = row
    crosswalk_raw = CROSSWALK.read_bytes()
    if hashlib.sha256(crosswalk_raw).hexdigest() != CROSSWALK_SHA:
        raise ValueError('crosswalk hash mismatch')
    crosswalk = json.loads(crosswalk_raw)
    rows, counts = [], Counter()
    for item in crosswalk['rows']:
        if len(item['events']) != 1:
            counts['no_unique_event'] += 1
            continue
        candidate = item['events'][0]
        original = index[(candidate['market'], item['symbol'], candidate['termination_date'])]
        if original['company_name'] != candidate['termination_name']:
            raise ValueError('event name mismatch')
        if not original['source_capture_at'] or not original['source_sha256']:
            raise ValueError('event provenance missing')
        rows.append({'symbol': item['symbol'], 'market': original['market'],
                     'termination_date': original['termination_date'],
                     'source_event_id': original['source_event_id'],
                     'source_id': original['source_id'],
                     'source_capture_at': original['source_capture_at'],
                     'source_sha256': original['source_sha256'],
                     'listing_date_candidate': candidate['listing_date_candidate'],
                     'listing_name_equals_termination_name': candidate['listing_name_equals_termination_name'],
                     'price_relation': candidate['price_relation'],
                     'identity_status': 'unverified', 'candidate_only': True,
                     'formal_pit': False, 'promotion_eligible': False})
        counts['linked'] += 1
    print(json.dumps({'rows': rows, 'counts': dict(counts), 'crosswalk_sha256': CROSSWALK_SHA,
                      'termination_manifest_sha256': MANIFEST_SHA,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['actual capture time is not historical publication time',
                                      'issuer continuity and ordinary-share status are not established',
                                      'listing candidate has separate provenance in crosswalk source']}))


if __name__ == '__main__':
    main()
