"""依實際擷取時間唯讀上市除權息來源；只提供隔離研究證據。"""
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

from scripts.research.audit_twse_action_label_lineage import INDEX_PIN, ROOT, SOURCE_ID, event_date, normalized_price

TAIPEI = timezone(timedelta(hours=8))


def read_actions(root: Path, *, day: date, symbols: list[str], known_at: datetime,
                 max_age: timedelta) -> dict:
    """只讀截止前最新一版；缺列、重複及過舊均保留為不可判斷。"""
    if (type(day) is not date or known_at.utcoffset() is None or not symbols
            or len(set(symbols)) != len(symbols) or any(not isinstance(s, str) or not s.strip() for s in symbols)
            or not isinstance(max_age, timedelta) or max_age <= timedelta(0)
            or day >= known_at.astimezone(TAIPEI).date() or day.year != 2026):
        raise ValueError('invalid scope, decision clock or freshness')
    index = (root / 'raw_index.jsonl').read_bytes()
    if hashlib.sha256(index).hexdigest() != INDEX_PIN:
        raise ValueError('official raw index hash mismatch')
    visible = []
    for line in index.splitlines():
        receipt = json.loads(line)
        if receipt.get('source_id') != SOURCE_ID or receipt.get('request_year') != day.year:
            continue
        stamp = datetime.fromisoformat(receipt['retrieved_at'])
        if stamp.utcoffset() is None:
            raise ValueError('invalid source clock')
        if stamp <= known_at:
            visible.append((stamp, receipt))
    result = {'event_date': day.isoformat(), 'known_at': known_at.isoformat(), 'rows': {},
              'pending': {s: 'no_snapshot_by_decision' for s in symbols},
              'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
              'limitation': '僅核對實際擷取之上市來源；缺列不是無事件，完整性、身分及 PIT 資格未驗'}
    if not visible:
        return result
    latest_at = max(stamp for stamp, _ in visible)
    candidates = [receipt for stamp, receipt in visible if stamp == latest_at]
    if len(candidates) != 1:
        result['pending'] = {s: 'ambiguous_latest_snapshot' for s in symbols}
        return result
    receipt = candidates[0]
    if latest_at.astimezone(TAIPEI).date() < day or known_at - latest_at > max_age:
        result['pending'] = {s: 'snapshot_before_event_or_stale' for s in symbols}
        return result
    path = (root / receipt['response_path']).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError('source path escapes root')
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if (receipt.get('http_status') != 200 or receipt.get('http_headers_used_as_publication_time') is not False
            or receipt.get('response_sha256') != 'sha256:' + digest):
        raise ValueError('source evidence mismatch')
    response = json.loads(raw)
    if response.get('stat', '').upper() != 'OK':
        raise ValueError('invalid source response')
    fields = response['fields']
    if len(set(fields)) != len(fields) or not {'股票代號', '資料日期', '權/息', '除權息前收盤價', '除權息參考價'} <= set(fields):
        raise ValueError('invalid source schema')
    candidates_by_symbol = {s: [] for s in symbols}
    for values in response['data']:
        record = dict(zip(fields, values, strict=True))
        symbol = record['股票代號'].strip()
        if symbol in candidates_by_symbol and event_date(record['資料日期']) == day.isoformat():
            candidates_by_symbol[symbol].append(record)
    result['snapshot'] = {'observed_at': latest_at.isoformat(), 'source_sha256': digest,
                          'raw_index_sha256': INDEX_PIN, 'lineage_only': receipt.get('lineage_only')}
    for symbol, matches in candidates_by_symbol.items():
        if len(matches) != 1:
            result['pending'][symbol] = 'missing_source_row' if not matches else 'ambiguous_source_row'
            continue
        row = matches[0]
        pre, post = normalized_price(row['除權息前收盤價']), normalized_price(row['除權息參考價'])
        if row['權/息'] not in ('息', '權', '權息') or pre is None or post is None:
            result['pending'][symbol] = 'invalid_source_values'
            continue
        result['rows'][symbol] = {'label': row['權/息'], 'pre_close': str(pre), 'reference_price': str(post)}
        del result['pending'][symbol]
    return result


if __name__ == '__main__':
    import sys
    result = read_actions(ROOT, day=date.fromisoformat(sys.argv[1]), symbols=sys.argv[3:],
                          known_at=datetime.fromisoformat(sys.argv[2]), max_age=timedelta(hours=48))
    print(json.dumps(result, ensure_ascii=False))
