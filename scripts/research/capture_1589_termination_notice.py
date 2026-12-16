"""Capture one official retrospective notice without changing any formal source."""
import hashlib
import json

from scripts.research.capture_arena_historical_issuer_sources import _capture_one
from scripts.research.historical_issuer_crosswalk import ROOT

URL = 'https://investoredu.twse.com.tw/FileSystem/FileUpload/d0048d9a-e912-42ee-9c32-7a5bbff1d010.pdf'


def main():
    out = ROOT / 'output/tasks/p0-ml-research-20261215/official_1589_termination_notice_v1'
    out.mkdir(parents=True, exist_ok=False)
    raw_dir = out / 'raw'
    raw_dir.mkdir()
    receipt = _capture_one('twse_1589_notice_20261012', URL, raw_dir)
    (out / 'receipt.json').write_text(json.dumps(receipt, sort_keys=True, ensure_ascii=True), encoding='utf8')
    if receipt.get('capture_status') != 'captured_http_200':
        raise RuntimeError('official notice capture failed; receipt preserved')
    body = (out / receipt['raw_path']).read_bytes()
    if not body.startswith(b'%PDF-') or hashlib.sha256(body).hexdigest() != receipt['sha256']:
        raise ValueError('notice body is not the captured PDF')
    print(json.dumps(receipt, ensure_ascii=True))


if __name__ == '__main__':
    main()
