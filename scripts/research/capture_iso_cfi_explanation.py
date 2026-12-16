"""保存 ISO 公開 CFI 範例，供已封存證券種類研究核對。"""
import hashlib
import json

from bs4 import BeautifulSoup
from scripts.research.capture_arena_historical_issuer_sources import _capture_one
from scripts.research.historical_issuer_crosswalk import ROOT

URL = 'https://committee.iso.org/sites/tc68/home/news/content-left-area/news-and-updates/add-a-post-5.html'


def main():
    out = ROOT / 'output/tasks/p0-ml-research-20261215/iso_cfi_explanation_v1'
    out.mkdir(parents=True, exist_ok=False)
    (out / 'raw').mkdir()
    receipt = _capture_one('iso_cfi', URL, out / 'raw')
    (out / 'receipt.json').write_text(json.dumps(receipt, sort_keys=True, ensure_ascii=True), encoding='utf8')
    if receipt.get('capture_status') != 'captured_http_200' or receipt.get('final_url') != URL:
        raise ValueError('ISO source unavailable or redirected')
    raw = (out / receipt['raw_path']).read_bytes()
    if hashlib.sha256(raw).hexdigest() != receipt['sha256']:
        raise ValueError('ISO source hash mismatch')
    text = ' '.join(BeautifulSoup(raw, 'html.parser').stripped_strings)
    if 'ESVUFR' not in text or 'Common/ordinary shares' not in text:
        raise ValueError('CFI example missing from source')
    print(json.dumps({'sha256': receipt['sha256'], 'observed_at': receipt['captured_at_finished_utc'],
                      'bytes': len(raw), 'url': URL}))


if __name__ == '__main__':
    main()
