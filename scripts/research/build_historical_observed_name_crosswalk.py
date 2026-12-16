"""將舊競技場當日名稱接回下市代碼候選，僅作事後身分線索。"""
from collections import Counter, defaultdict
import csv
from datetime import date
import gzip
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
CROSSWALK = BASE / 'historical_issuer_crosswalk_v3.json'
CROSSWALK_SHA = '66083dda34ce1e4634a90a88dbf1997678a8c52fd1fe60022e77bc578c03fbb4'
ARCHIVE = ROOT / ('output/ml_arena_liquid150_benchmark_identity_colab_dataset_20261108_v5/'
                  'arena_liquid150_t86_action_context_benchmark_identity_dataset_v5.zip')
ARCHIVE_SHA = 'e9cb89b591f818c2585a5528759ae964e1d4455c7547db69415e10efbe6fd70a'
MEMBER = 'issuer_name_as_observed.csv.gz'


def sha_file(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def assemble(crosswalk, records):
    candidates = {row['symbol']: row for row in crosswalk['rows']}
    if len(candidates) != len(crosswalk['rows']):
        raise ValueError('duplicate crosswalk symbol')
    observed = defaultdict(lambda: defaultdict(list))
    status_counts, seen = Counter(), set()
    for row in records:
        symbol = row['symbol']
        if symbol not in candidates:
            continue
        key = (row['sample_id'], row['decision_date'], symbol)
        if key in seen:
            raise ValueError('duplicate candidate sample')
        seen.add(key)
        day = date.fromisoformat(row['decision_date'])
        status = row['issuer_name_status']
        status_counts[status] += 1
        name = row['issuer_name_as_observed'].strip()
        if status != 'observed':
            continue
        if not name or int(row['source_record_count']) < 1:
            raise ValueError('invalid observed name')
        observed[symbol][name].append(day)
    rows = []
    for symbol, candidate in sorted(candidates.items()):
        if len(candidate['events']) != 1:
            raise ValueError('ambiguous termination candidate')
        event = candidate['events'][0]
        listing_name = event['listing_name']
        termination = date.fromisoformat(event['termination_date'])
        names = []
        for name, days in sorted(observed[symbol].items()):
            before = [day for day in days if day < termination]
            names.append({'name': name, 'sample_rows': len(days), 'first_day': min(days).isoformat(),
                          'last_day': max(days).isoformat(), 'before_termination_rows': len(before),
                          'equals_listing_name': None if not listing_name else name == listing_name})
        rows.append({'symbol': symbol, 'market_candidate': event['market'],
                     'listing_name_candidate': listing_name, 'termination_name': event['termination_name'],
                     'termination_date': event['termination_date'], 'observed_names': names,
                     'identity_status': 'unverified', 'formal_pit': False})
    counts = {'candidate_symbols': len(rows), 'symbols_with_observed_name': sum(bool(r['observed_names']) for r in rows),
              'symbols_with_listing_name_match': sum(any(n['equals_listing_name'] and n['before_termination_rows']
                                                         for n in r['observed_names']) for r in rows),
              'matched_candidate_sample_rows': len(seen), 'name_status_counts': dict(status_counts)}
    return rows, counts


def main():
    if sha_file(CROSSWALK) != CROSSWALK_SHA or sha_file(ARCHIVE) != ARCHIVE_SHA:
        raise ValueError('input hash mismatch')
    crosswalk = json.loads(CROSSWALK.read_bytes())
    with ZipFile(ARCHIVE) as archive:
        raw = archive.read(MEMBER)
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as compressed:
            with io.TextIOWrapper(compressed, encoding='utf-8', newline='') as text:
                rows, counts = assemble(crosswalk, csv.DictReader(text))
    doc = {'schema': 'baldr.p0.historical-observed-name-crosswalk.v1', 'rows': rows, 'counts': counts,
           'sources': {'crosswalk_sha256': CROSSWALK_SHA, 'archive_sha256': ARCHIVE_SHA,
                       'member': MEMBER, 'member_sha256': hashlib.sha256(raw).hexdigest()},
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
           'limitations': ['names are retrospective archive metadata, not as-of source proof',
                           'name and code matches do not prove issuer continuity or common stock',
                           'liquid top-150 subset is not the full historical universe']}
    payload = (json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'historical_observed_name_crosswalk_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('output readback mismatch')
    print(json.dumps({'counts': counts, 'sha256': hashlib.sha256(payload).hexdigest(),
                      'bytes': len(payload), 'archive_bytes': ARCHIVE.stat().st_size,
                      'member_bytes': len(raw)}, ensure_ascii=True))


if __name__ == '__main__':
    main()
