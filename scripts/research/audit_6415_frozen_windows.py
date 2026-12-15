"""Join frozen 6415 windows to verified retrospective issuer and TWSE evidence."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import io
import json
import re

from pypdf import PdfReader

from scripts.research.audit_official_split_references import TWSE_DIR, TWSE_SHA, archive
from scripts.research.build_pending_research_evidence import DEST
from scripts.research.capture_6415_issuer_sources import OUT
from scripts.research.read_pending_research_evidence import MANIFEST_SHA, read_bundle

ISSUER_RECEIPT_SHA = '95814f2e9fbd7bb557a398943be7660c623a107299bddc9c021221127bf92cac'


def read_issuer(asof: datetime) -> list[dict]:
    if asof.utcoffset() is None:
        raise ValueError('timezone required')
    raw_receipt = (OUT / 'receipt.json').read_bytes()
    if hashlib.sha256(raw_receipt).hexdigest() != ISSUER_RECEIPT_SHA:
        raise ValueError('issuer receipt hash mismatch')
    receipt = json.loads(raw_receipt)
    if (receipt.get('candidate_only') is not True or receipt.get('formal_pit') is not False
            or receipt.get('promotion_eligible') is not False):
        raise ValueError('invalid issuer scope')
    result = []
    for item in receipt['reports']:
        seen = datetime.fromisoformat(item['observed_at_utc'])
        if seen.utcoffset() is None:
            raise ValueError('issuer clock missing')
        if seen > asof:
            continue
        path = (OUT / (item['name'] + '.pdf')).resolve()
        if not path.is_relative_to(OUT.resolve()):
            raise ValueError('issuer path escapes')
        raw = path.read_bytes()
        if len(raw) != item['bytes'] or hashlib.sha256(raw).hexdigest() != item['sha256']:
            raise ValueError('issuer PDF hash mismatch')
        reader = PdfReader(io.BytesIO(raw))
        if len(reader.pages) != item['pages']:
            raise ValueError('PDF page count mismatch')
        hits = []
        for page in item['matching_pages_1based']:
            text = re.sub(r'\s+', ' ', reader.pages[page - 1].extract_text() or '')
            if (item['name'] == 'agenda' and 'subdivided into four Common Shares' in text and 'NT$2.50' in text
                    or item['name'] == 'annual' and '2022' in text and '7月13' in re.sub(r'\s+', '', text)
                    and '2.5' in text):
                hits.append(page)
        if hits != item['matching_pages_1based'] or not hits:
            raise ValueError('issuer evidence content mismatch')
        result.append({'name': item['name'], 'semantic_scope': item['semantic_scope'],
                       'observed_at': seen.isoformat(), 'sha256': item['sha256'], 'pages': hits})
    return result


def read_twse_reference(asof: datetime) -> dict | None:
    if asof.utcoffset() is None:
        raise ValueError('timezone required')
    with archive(TWSE_DIR / 'twse_action_type_reference_candidates_v2.zip', TWSE_SHA) as z:
        manifest = json.loads(z.read('manifest.json'))
        generated = datetime.fromisoformat(manifest['generated_at_utc'])
        if generated.utcoffset() is None:
            raise ValueError('archive generation clock missing')
        if asof < generated:
            return None
        sources = [item for item in manifest['sources']
                   if item['source_id'] == 'twse.TWTB8U.par_value_change_resumption_reference']
        if len(sources) != 1 or sources[0]['status'] != 'captured':
            raise ValueError('missing TWSE source')
        source = sources[0]
        raw = z.read('raw/TWTB8U_20140101_20261108.json')
        if len(raw) != source['response_bytes'] or hashlib.sha256(raw).hexdigest() != source['response_sha256']:
            raise ValueError('TWSE response hash mismatch')
    doc = json.loads(raw)
    fields = doc['fields']
    rows = [dict(zip(fields, row, strict=True)) for row in doc['data']
            if row[fields.index('股票代號')] == '6415' and row[fields.index('恢復買賣日期')] == '111/07/13']
    if len(rows) != 1:
        raise ValueError('missing 6415 TWSE reference')
    return {'row': rows[0], 'observed_no_later_than': generated.isoformat(),
            'request_started_at': source['captured_at_utc'], 'source_sha256': source['response_sha256']}


def main():
    now = datetime.now(timezone.utc)
    before = datetime.fromisoformat('2022-07-13T09:00:00+08:00')
    if read_issuer(before) or read_twse_reference(before) is not None:
        raise ValueError('historical source unexpectedly available')
    issuer, exchange = read_issuer(now), read_twse_reference(now)
    if len(issuer) != 2 or exchange is None:
        raise ValueError('evidence incomplete')
    base = read_bundle(DEST, manifest_sha256=MANIFEST_SHA, asof=now)
    counts, selected = Counter(), []
    for row in base['rows']:
        if row['slot']['symbol'] != '6415':
            continue
        for endpoint, item in row['endpoints'].items():
            if '2022-07-06' <= item['day'] <= '2022-07-12' and item['current_db_open'] == 'missing_or_invalid':
                counts[endpoint] += 1
                selected.append(row['slot'])
    if not selected:
        raise ValueError('no frozen windows matched')
    print(json.dumps({'matched_endpoint_slots': len(selected), 'by_endpoint': dict(counts),
                      'by_model': dict(Counter(row['model'] for row in selected)),
                      'issuer_evidence': issuer, 'twse_reference': exchange,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['source capture retrospective; not contemporaneous custody',
                                      'agenda is proposal, annual report confirms change after event',
                                      'TWSE detail key is not independently parsed stop-interval notice',
                                      'not proof of holdings, delivery, cash terms or execution']}))


if __name__ == '__main__':
    main()
