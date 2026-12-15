"""保存官方授權頁候選並與已存版本比較；不變更授權規則。"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from urllib.request import urlopen

from bs4 import BeautifulSoup
from data_module.pit_prospective_denominator import DATA_GOV_LICENSE_URL, _canonical_license_document
from scripts.capture_pit_prospective_denominator import _fetch_one


def main() -> None:
    root = Path('output/tasks/p0-ml-research-20261215/license_candidate_20261216_v1')
    root.mkdir(parents=True, exist_ok=False)
    raw, http = _fetch_one(DATA_GOV_LICENSE_URL, timeout_seconds=30, opener=urlopen, kind='data.gov license')
    with (root / 'license.html').open('xb') as stream:
        stream.write(raw)
    baseline = Path('output/formal_daily_publications/pit_denominator/2026-12-11-run-601681112e024b45/government_open_data_license.html').read_bytes()
    def content(payload):
        text = BeautifulSoup(payload.decode('utf-8', errors='replace'), 'html.parser').get_text(' ', strip=True)
        start = text.find('中華民國104年7月27日訂定')
        end = text.find('Open Government Data License, version 1.0', start)
        if start < 0 or end <= start:
            raise ValueError('license body markers not found')
        return ''.join(text[start:end].split())
    old, new = content(baseline), content(raw)
    def normalized(payload):
        result = _canonical_license_document(payload)
        result = re.sub(rb'/_nuxt/[A-Za-z0-9_-]+[.]js', b'/_nuxt/ASSET.js', result)
        return re.sub(rb'buildId:"[0-9a-f-]{36}"', b'buildId:"UUID"', result)
    summary = {'captured_at_utc': datetime.now(timezone.utc).isoformat(), 'http': http,
               'current_bytes': len(raw), 'current_sha256': hashlib.sha256(raw).hexdigest(),
               'baseline_bytes': len(baseline), 'baseline_sha256': hashlib.sha256(baseline).hexdigest(),
               'body_characters_old': len(old), 'body_characters_new': len(new),
               'body_text_equal_after_whitespace_removal': old == new,
               'complete_page_equal_after_declared_dynamic_normalization': normalized(baseline) == normalized(raw),
               'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
               'limitations': ['僅比較標記間中文可見文字與空白正規化，不代表完整 HTML 或法律審查',
                               '未變更允許雜湊、未解除原 gate']}
    with (root / 'receipt.json').open('x', encoding='utf-8') as stream:
        json.dump(summary, stream, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
