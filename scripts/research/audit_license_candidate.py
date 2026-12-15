"""唯讀比對授權頁固定版本與新候選；不修改驗證規則。"""
import hashlib
import json
from pathlib import Path
import re

from data_module.pit_prospective_denominator import _canonical_license_document


def normalize(raw: bytes) -> bytes:
    data = _canonical_license_document(raw)
    data = re.sub(rb'/_nuxt/[A-Za-z0-9_-]+[.]js', b'/_nuxt/ASSET.js', data)
    return re.sub(rb'buildId:"[0-9a-f-]{36}"', b'buildId:"UUID"', data)


def main() -> None:
    old = Path('output/formal_daily_publications/pit_denominator/2026-12-11-run-601681112e024b45/government_open_data_license.html').read_bytes()
    new = Path('output/tasks/p0-ml-research-20261215/license_candidate_20261216_v1/license.html').read_bytes()
    left, right = normalize(old), normalize(new)
    print(json.dumps({'complete_page_equal_after_declared_normalization': left == right,
                      'old_normalized_sha256': hashlib.sha256(left).hexdigest(),
                      'new_normalized_sha256': hashlib.sha256(right).hexdigest(),
                      'old_bytes': len(old), 'new_bytes': len(new),
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['此比對不改正式允許清單，也不構成獨立授權審查']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
