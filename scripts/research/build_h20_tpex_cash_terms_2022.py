"""對帳上櫃歷史權息明細；保留金額候選，付款及持有資格仍未知。"""
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import gzip
import hashlib
import io
import json
from pathlib import Path
import zipfile

from scripts.research.audit_twse_action_label_lineage import normalized_price
from scripts.research.build_universe_top300_diff import process_io

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
SOURCE = BASE / 'h20_action_evidence_2022_v1.json.gz'
SOURCE_SHA = 'b821125812b5b5b34ce3f1215ca5160d2ddca6724a964061967d69d83468d9ef'
ARCHIVE = ROOT / 'output/tpex_exright_history_2014_20261108_v1/tpex_exright_history_candidates.zip'
ARCHIVE_SHA = '22475c75e79a6690549877b9bc00acc8520af86ec2088d4c7ad5c7aa2ffb5a09'
OUT = BASE / 'h20_tpex_cash_terms_2022_v1.json.gz'
TERMS = ('現金股利', '每仟股無償配股', '現金增資股數', '現金增資認購價', '公開承銷股數',
         '員工認購股數', '原股東認購股數', '按持股比例仟股認購')


def number(raw):
    try:
        value = Decimal(str(raw).replace(',', '').strip())
        return value if value.is_finite() and value >= 0 else None
    except (InvalidOperation, ValueError):
        return None


def roc_day(value):
    parts = str(value).split('/')
    if len(parts) != 3:
        raise ValueError('invalid ROC date')
    return date(int(parts[0]) + 1911, int(parts[1]), int(parts[2])).isoformat()


def raw_rows(archive):
    receipts = json.loads(archive.read('annual_query_receipts.json'))
    by_key = defaultdict(list)
    for year in (2022, 2023):
        matches = [r for r in receipts if r.get('request_year') == year]
        if len(matches) != 1:
            raise ValueError('annual receipt missing')
        receipt = matches[0]
        path = f'raw/tpex_exright_result_{year}.json'
        raw = archive.read(path)
        stamp = datetime.fromisoformat(receipt['captured_at_utc'])
        if (receipt.get('status') != 'success' or receipt.get('http_status') != 200
                or receipt.get('raw_response_file') != path or stamp.utcoffset() is None
                or receipt.get('raw_response_file_sha256') != hashlib.sha256(raw).hexdigest()):
            raise ValueError('annual source receipt mismatch')
        payload = json.loads(raw)
        if str(payload.get('stat', '')).lower() != 'ok' or len(payload.get('tables', [])) != 1:
            raise ValueError('unexpected annual payload')
        table = payload['tables'][0]
        if len(table['fields']) != len(set(table['fields'])):
            raise ValueError('duplicate source fields')
        for values in table['data']:
            item = dict(zip(table['fields'], values, strict=True))
            by_key[(str(item['代號']).strip(), roc_day(item['除權息日期']))].append({
                'fields': item, 'observed_at': stamp.isoformat(), 'source_sha256': receipt['raw_response_file_sha256']})
    return by_key


def match(event, lookup):
    original = event['event']
    if original.get('source') != 'tpex.exDailyQ' or original.get('event_type') != 'ex_right_dividend':
        return {'status': 'not_tpex_exright'}
    candidates = lookup.get((str(original['symbol']), original['event_date']), [])
    if len(candidates) != 1:
        return {'status': 'missing_or_ambiguous'}
    candidate = candidates[0]
    fields = candidate['fields']
    first = (normalized_price(original.get('pre_close')), normalized_price(original.get('post_ref')))
    second = (normalized_price(fields.get('除權息前收盤價')), normalized_price(fields.get('除權息參考價')))
    if None in first or first != second:
        return {'status': 'price_mismatch_or_invalid'}
    parsed = {field: number(fields.get(field)) for field in TERMS}
    return {'status': 'retrospective_raw_match', 'label_raw': fields.get('權/息'),
            'terms': {field: str(value) if value is not None else None for field, value in parsed.items()},
            'observed_at': candidate['observed_at'], 'source_sha256': candidate['source_sha256'],
            'payment_at': None, 'entitlement_verified': False}


def assemble(doc, lookup):
    evidence = {key: match(item, lookup) for key, item in doc['events'].items()}
    counts, slots = Counter(), []
    for item in evidence.values():
        counts['events:' + item['status']] += 1
        terms = item.get('terms', {})
        if item['status'] == 'retrospective_raw_match' and terms.get('現金股利') is not None and Decimal(terms['現金股利']) > 0:
            counts['events:positive_cash_candidate'] += 1
    for slot in doc['slots']:
        for event_id in slot['event_ids']:
            if event_id not in evidence:
                raise ValueError('missing event evidence')
            item = evidence[event_id]
            if item['status'] != 'retrospective_raw_match':
                continue
            event = doc['events'][event_id]['event']
            relation = 'on_entry' if event['event_date'] == slot['entry_day'] else 'after_entry'
            if event['event_date'] < slot['entry_day'] or event['event_date'] > slot['scheduled_exit_day']:
                raise ValueError('event outside holding window')
            counts['slots:' + relation] += 1
            slots.append({'decision_day': slot['decision_day'], 'symbol': slot['symbol'],
                          'entry_day': slot['entry_day'], 'scheduled_exit_day': slot['scheduled_exit_day'],
                          'event_id': event_id, 'event_relation': relation, 'strict_state': 'pending'})
    return {'events': evidence, 'slots': slots, 'counts': dict(counts), 'candidate_only': True,
            'formal_pit': False, 'training_authorized': False, 'promotion_eligible': False,
            'limitations': ['raw source is retrospective, source and symbol identity may differ historically',
                            'cash amount is an event term candidate; payment time, eligibility and taxes unknown',
                            'on-entry ex-date is separated; no assumption of dividend entitlement',
                            'no settlement or training label is granted']}


def main():
    before = process_io()
    packed = SOURCE.read_bytes()
    if hashlib.sha256(packed).hexdigest() != SOURCE_SHA:
        raise ValueError('event evidence changed')
    doc = json.loads(gzip.decompress(packed))
    raw = ARCHIVE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != ARCHIVE_SHA:
        raise ValueError('TPEx archive changed')
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        result = assemble(doc, raw_rows(archive))
    result['input_sha256'] = {'action_evidence': SOURCE_SHA, 'tpex_archive': ARCHIVE_SHA}
    with OUT.open('xb') as target, gzip.GzipFile(fileobj=target, mode='wb', mtime=0) as zipped, \
            io.TextIOWrapper(zipped, encoding='utf8', newline='') as stream:
        json.dump(result, stream, ensure_ascii=True, sort_keys=True, separators=(',', ':'))
    saved = OUT.read_bytes()
    if json.loads(gzip.decompress(saved))['counts'] != result['counts']:
        raise ValueError('readback mismatch')
    after = process_io()
    print(json.dumps({'counts': result['counts'], 'bytes': len(saved), 'sha256': hashlib.sha256(saved).hexdigest(),
        'process_logical_read_bytes': after[0]-before[0], 'process_logical_write_bytes': after[1]-before[1],
        'candidate_only': True, 'formal_pit': False, 'training_authorized': False}, sort_keys=True))


if __name__ == '__main__':
    main()
