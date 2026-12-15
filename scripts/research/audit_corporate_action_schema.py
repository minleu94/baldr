"""唯讀檢查封存公司行動是否保留股數變動類別；不推定原始版本。"""
from collections import Counter
from datetime import date
import gzip
import hashlib
import json
from pathlib import Path

SOURCE = Path('output/tasks/ml-arena-routing-100-20261118/data/twse_tpex_corp_actions_2017_202611.json.gz')
PIN = '45303417d6a66f6f8fb5c5e7802e1d40980e5a079fb790d6967f9e09745427f4'


def summarize(events: list[dict]) -> dict:
    if not isinstance(events, list) or not events:
        raise ValueError('empty or invalid events')
    types, schemas, years = Counter(), Counter(), Counter()
    for event in events:
        if not isinstance(event, dict) or not all(isinstance(event.get(k), str) and event[k]
                                                  for k in ('event_date', 'event_type', 'source')):
            raise ValueError('invalid event')
        day = date.fromisoformat(event['event_date'])
        if day.isoformat() != event['event_date']:
            raise ValueError('invalid event date')
        types[event['event_type'] + '|' + event['source']] += 1
        schemas[','.join(sorted(event))] += 1
        years[str(day.year)] += 1
    return {'total_events': len(events), 'event_type_sources': dict(sorted(types.items())),
            'field_schemas': dict(sorted(schemas.items())), 'event_years': dict(sorted(years.items()))}


def main() -> None:
    raw = SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError('corporate action archive hash mismatch')
    result = summarize(json.loads(gzip.decompress(raw))['events'])
    print(json.dumps({'archive_sha256': PIN, **result, 'candidate_only': True,
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['封存欄位不代表官方原件完整內容或歷史版本',
                                      '除權除息同類不證明是否改變股數，不依係數猜測',
                                      '事件數非受影響股票日數，不能直接推算可救回樣本']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
