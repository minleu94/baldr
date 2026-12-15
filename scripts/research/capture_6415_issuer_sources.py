"""Capture issuer materials about 6415 par-value change; no PIT upgrade."""
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
from urllib.parse import urlparse

from pypdf import PdfReader
import requests

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/official_6415_issuer_sources_v1'
SOURCES = {'agenda': 'https://www.silergy.com/data/upload/1/202204/211608150360bt9.pdf',
           'annual': 'https://www.silergy.com/data/upload/1/202304/2509581606868fho.pdf'}


def summarize(raw: bytes, name: str) -> dict:
    reader = PdfReader(io.BytesIO(raw))
    found = []
    for index, page in enumerate(reader.pages):
        text = re.sub(r'\s+', ' ', page.extract_text() or '')
        if name == 'agenda':
            if 'subdivided into four Common Shares' in text and 'NT$2.50' in text:
                found.append(index + 1)
        elif '2022' in text and '7月13' in re.sub(r'\s+', '', text) and '2.5' in text:
            found.append(index + 1)
    return {'pages': len(reader.pages), 'matching_pages_1based': found,
            'semantic_scope': 'proposal' if name == 'agenda' else 'post_event_issuer_confirmation'}


def main():
    if OUT.exists():
        raise FileExistsError('capture destination exists')
    OUT.mkdir(parents=True, exist_ok=False)
    reports = []
    for name, url in SOURCES.items():
        started = datetime.now(timezone.utc)
        response = requests.get(url, headers={'User-Agent': 'Mozilla/5.0 BaldrResearch/1.0'}, timeout=40)
        response.raise_for_status()
        if urlparse(response.url).hostname not in ('www.silergy.com', 'silergy.com'):
            raise ValueError('unexpected source redirect')
        raw = response.content
        observed = datetime.now(timezone.utc)
        if len(raw) > 12000000 or not raw.startswith(b'%PDF-'):
            raise ValueError('invalid PDF')
        with (OUT / (name + '.pdf')).open('xb') as stream:
            stream.write(raw)
        summary = summarize(raw, name)
        reports.append({'name': name, 'url': url, 'resolved_url': response.url,
                        'started_at_utc': started.isoformat(), 'observed_at_utc': observed.isoformat(),
                        'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(), **summary})
    receipt = {'reports': reports, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
               'limitations': ['agenda is a proposal and English translation',
                               'annual report is post-event confirmation',
                               'actual retrieval is retrospective, not historical custody',
                               'not account-level settlement or evidence of fills']}
    with (OUT / 'receipt.json').open('x', encoding='utf8') as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
    print(json.dumps(receipt))


if __name__ == '__main__':
    main()
