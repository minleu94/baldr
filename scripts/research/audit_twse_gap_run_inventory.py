"""跨現有官方擷取工作階段搜尋 2026 九月快照；只讀原始索引。"""
from collections import Counter
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path

from scripts.research.audit_twse_action_label_lineage import SOURCE_ID

RUNS = Path('F:/Min/Python/Project/FA_Data/output/release_v4/official_market_events/runs')
TAIPEI = timezone(timedelta(hours=8))


def relevant(entry: dict) -> bool:
    if entry.get('source_id') != SOURCE_ID or entry.get('request_year') != 2026:
        return False
    stamp = datetime.fromisoformat(entry['retrieved_at'])
    if stamp.utcoffset() is None:
        raise ValueError('missing capture timezone')
    return '2026-09-06' <= stamp.astimezone(TAIPEI).date().isoformat() <= '2026-09-19'


def inventory(runs: Path) -> dict:
    scanned = 0
    indexes = {}
    instances = Counter()
    versions = {}
    for run in sorted(p for p in runs.iterdir() if p.is_dir()):
        path = run / 'raw_index.jsonl'
        if not path.is_file():
            continue
        raw_index = path.read_bytes()
        scanned += 1
        index_sha = hashlib.sha256(raw_index).hexdigest()
        indexes[run.name] = index_sha
        for line in raw_index.splitlines():
            item = json.loads(line)
            if not relevant(item):
                continue
            stamp, digest = item['retrieved_at'], item['response_sha256']
            identity = (stamp, digest)
            instances[identity] += 1
            relative = Path(item['response_path'])
            target = (run / relative).resolve()
            if not target.is_relative_to(run.resolve()):
                raise ValueError('receipt path escapes run')
            if identity in versions:
                continue
            content = target.read_bytes()
            if (digest != 'sha256:' + hashlib.sha256(content).hexdigest()
                    or item.get('http_status') != 200
                    or item.get('http_headers_used_as_publication_time') is not False):
                raise ValueError('receipt mismatch')
            response = json.loads(content)
            if response.get('stat', '').upper() != 'OK':
                raise ValueError('invalid official response')
            versions[identity] = {'captured_at': stamp, 'source_sha256': digest, 'rows': len(response['data']),
                                  'run': run.name, 'index_sha256': index_sha,
                                  'lineage_only': item.get('lineage_only'), 'response_path': item['response_path']}
    result = []
    for identity, version in sorted(versions.items()):
        result.append({**version, 'index_references': instances[identity]})
    return {'run_indexes_scanned': scanned, 'unique_index_hashes': len(set(indexes.values())),
            'matching_references': sum(instances.values()), 'unique_observed_versions': len(result),
            'versions': result}


def main() -> None:
    print(json.dumps({**inventory(RUNS), 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitations': ['僅搜尋指定 runs 目錄，可能存在其他封存或未保存版本',
                                      '索引雜湊為本次計算，未驗證所有上游簽章或發行人身分',
                                      '相同原件在多次索引只計一次，不等於當時可訓練']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
