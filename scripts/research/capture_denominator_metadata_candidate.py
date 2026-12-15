"""保存官方資料集 metadata 候選，唯讀比較舊版，維持 gate。"""
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

from data_module.pit_prospective_denominator import _SOURCE_CONTRACTS
from scripts.capture_pit_prospective_denominator import _fetch_one


def main() -> None:
    root = Path('output/tasks/p0-ml-research-20261215/denominator_metadata_20261216_v1')
    root.mkdir(parents=True, exist_ok=False)
    baseline = Path('output/formal_daily_publications/pit_denominator/2026-12-11-run-601681112e024b45')
    results = {}
    for market in ('twse', 'tpex'):
        contract = _SOURCE_CONTRACTS[market]
        raw, http = _fetch_one(str(contract['metadata_url']), timeout_seconds=30, opener=urlopen,
                               kind=market + ' metadata')
        with (root / (market + '.json')).open('xb') as stream:
            stream.write(raw)
        prior = json.loads((baseline / ('dataset_' + str(contract['dataset_id']) + '.json')).read_bytes())['result']
        current = json.loads(raw)['result']
        keys = ('datasetId', 'identifier', 'title', 'dataProvider', 'publisherOID', 'license')
        diffs = {key: {'old': prior.get(key), 'new': current.get(key)} for key in keys
                 if prior.get(key) != current.get(key)}
        results[market] = {'sha256': hashlib.sha256(raw).hexdigest(), 'http': http,
                           'contract_field_differences': diffs,
                           'changed_top_level_keys': sorted(key for key in set(prior) | set(current)
                                                            if prior.get(key) != current.get(key))}
    summary = {'results': results, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
               'limitations': ['僅比較 metadata，未驗證來源身分變更之原因或授權', '不更改正式來源契約或 gate']}
    with (root / 'receipt.json').open('x', encoding='utf8') as stream:
        json.dump(summary, stream, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
