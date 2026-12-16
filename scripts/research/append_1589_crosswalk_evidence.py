"""Build a versioned retrospective identity crosswalk with the 1589 notice."""
from collections import Counter
from datetime import datetime
import hashlib
import json
import re

from pypdf import PdfReader
from scripts.research.historical_issuer_crosswalk import ROOT
from scripts.research.terminated_price_chip_coverage import CROSSWALK, CROSSWALK_SHA
from scripts.research.capture_1589_termination_notice import URL

SHA = '56642bf4e3f6255fd7ccdd6c51fb8c42dfbed474c83085a33c46dff26926c07c'
BASE = ROOT / 'output/tasks/p0-ml-research-20261215/official_1589_termination_notice_v1'


def main():
    raw = CROSSWALK.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CROSSWALK_SHA:
        raise ValueError('crosswalk hash mismatch')
    data = json.loads(raw)
    receipt = json.loads((BASE / 'receipt.json').read_bytes())
    if (receipt.get('requested_url') != URL or receipt.get('final_url') != URL
            or receipt.get('capture_status') != 'captured_http_200'
            or receipt.get('sha256') != SHA):
        raise ValueError('notice receipt mismatch')
    observed = datetime.fromisoformat(receipt['captured_at_finished_utc'])
    if observed.utcoffset() is None or observed.date().isoformat() != '2026-12-16':
        raise ValueError('invalid capture time')
    pdf = BASE / 'raw/twse_1589_notice_20261012.bin'
    if hashlib.sha256(pdf.read_bytes()).hexdigest() != SHA:
        raise ValueError('notice hash mismatch')
    text = re.sub(r'\s+', '', ''.join(page.extract_text() for page in PdfReader(pdf).pages))
    for phrase in ('中華民國115年10月12日', '永冠能源科技集團有限公司', '公司代號：1589',
                   '停止買賣處置日(115年4月7日)', '終止上市暨停止公開發行日期為115年11月18日'):
        if phrase not in text:
            raise ValueError('notice text mismatch')
    matches = [row for row in data['rows'] if row['symbol'] == '1589']
    if len(matches) != 1 or matches[0]['status'] != 'missing_event' or matches[0]['events']:
        raise ValueError('unexpected prior crosswalk')
    row = matches[0]
    if row['last_price_row'] != '20260402':
        raise ValueError('unexpected last observed price')
    row['events'] = [{'market': 'TWSE', 'code': '1589', 'termination_date': '2026-11-18',
                      'listing_date_candidate': None, 'listing_name': None,
                      'termination_name': '永冠能源科技集團有限公司',
                      'status': 'identity_unverified', 'candidate_only': True,
                      'formal_pit': False, 'promotion_eligible': False,
                      'price_relation': 'last_price_before_termination',
                      'listing_name_equals_termination_name': None,
                      'first_price_within_listing_period': None,
                      'source_url': URL, 'source_sha256': SHA,
                      'source_observed_at': receipt['captured_at_finished_utc'],
                      'notice_date': '2026-10-12', 'suspension_disposition_date': '2026-04-07'}]
    row['status'] = 'identity_unverified'
    output = {'schema': 'baldr.retrospective-issuer-crosswalk.v2', 'rows': data['rows'],
              'counts': dict(Counter(r['status'] for r in data['rows'])),
              'previous_crosswalk_sha256': CROSSWALK_SHA, 'new_notice_sha256': SHA,
              'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
              'limitations': ['retrospective evidence; no historical observation time',
                              'issuer continuity and security type remain unverified',
                              'suspension disposition does not prove daily tradability or recovery']}
    dest = ROOT / 'output/tasks/p0-ml-research-20261215/historical_issuer_crosswalk_v2.json'
    payload = (json.dumps(output, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    with dest.open('xb') as stream:
        stream.write(payload)
    if dest.read_bytes() != payload:
        raise ValueError('crosswalk readback mismatch')
    print(json.dumps({'counts': output['counts'], 'sha256': hashlib.sha256(payload).hexdigest(),
                      'new_candidate': '1589', 'observed_at': receipt['captured_at_finished_utc'],
                      'formal_pit': False}))


if __name__ == '__main__':
    main()
