"""Version the retrospective crosswalk with a separately captured 1589 roster row."""
import csv
import gzip
import hashlib
import io
import json

from scripts.research.audit_termination_price_identity import FOLDER, MANIFEST_SHA
from scripts.research.historical_issuer_crosswalk import ROOT

PREVIOUS_SHA = '5639d3cc20e573e7ea4862eb79ee279b75b1b1bd353072100c4a7911cce058f9'
ROSTER_SOURCE_SHA = 'f8397da457f38725d827ddf712ec64a9e0ca962fb63d0ef18f1babc8295df2cc'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    previous = ROOT / 'output/tasks/p0-ml-research-20261215/historical_issuer_crosswalk_v2.json'
    raw = previous.read_bytes()
    if sha(raw) != PREVIOUS_SHA:
        raise ValueError('previous crosswalk hash mismatch')
    data = json.loads(raw)
    manifest_raw = (FOLDER / 'manifest.json').read_bytes()
    if sha(manifest_raw) != MANIFEST_SHA:
        raise ValueError('roster manifest hash mismatch')
    manifest = json.loads(manifest_raw)
    name = 'current_issuer_rosters.csv.gz'
    blob = (FOLDER / name).read_bytes()
    if sha(blob) != manifest['artifacts'][name]['sha256']:
        raise ValueError('roster artifact hash mismatch')
    records = list(csv.DictReader(io.StringIO(gzip.decompress(blob).decode('utf8'))))
    if len(records) != manifest['artifacts'][name]['row_count']:
        raise ValueError('roster count mismatch')
    matches = [r for r in records if r['code'] == '1589']
    if len(matches) != 1:
        raise ValueError('ambiguous roster code')
    source = matches[0]
    if (source['market'] != 'TWSE' or source['listing_date'] != '2012-04-27'
            or source['source_sha256'] != ROSTER_SOURCE_SHA
            or source['source_capture_at'] != '2026-11-08T20:22:47.034984+00:00'):
        raise ValueError('unexpected roster source')
    rows = [r for r in data['rows'] if r['symbol'] == '1589']
    if len(rows) != 1 or len(rows[0]['events']) != 1:
        raise ValueError('unexpected event')
    row, event = rows[0], rows[0]['events'][0]
    if (event['market'] != source['market'] or event['termination_name'] != source['company_name']
            or event['termination_date'] != '2026-11-18' or row['first_price_row'] != '20170103'):
        raise ValueError('candidate listing and event differ')
    event.update({'listing_date_candidate': source['listing_date'], 'listing_name': source['company_name'],
                  'listing_name_equals_termination_name': True, 'first_price_within_listing_period': True,
                  'status': 'identity_unverified', 'listing_source_id': source['source_id'],
                  'listing_source_sha256': source['source_sha256'],
                  'listing_source_capture_at': source['source_capture_at'],
                  'listing_source_report_date': source['source_report_date']})
    data.update({'schema': 'baldr.retrospective-issuer-crosswalk.v3',
                 'previous_crosswalk_sha256': PREVIOUS_SHA,
                 'listing_manifest_sha256': MANIFEST_SHA})
    dest = ROOT / 'output/tasks/p0-ml-research-20261215/historical_issuer_crosswalk_v3.json'
    payload = (json.dumps(data, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    with dest.open('xb') as stream:
        stream.write(payload)
    if dest.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'new_crosswalk_sha256': sha(payload), 'symbol': '1589',
                      'listing_date_candidate': source['listing_date'],
                      'matching_full_name': True, 'identity_verified': False,
                      'formal_pit': False}))


if __name__ == '__main__':
    main()
