"""核對上市除權息候選與固定官方原件；不回填歷史可得時間。"""
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
from zipfile import ZipFile

from scripts.research.audit_action_label_recovery import ARCHIVE, MEMBER
from scripts.research.audit_corporate_action_schema import PIN, SOURCE

ROOT = Path('F:/Min/Python/Project/FA_Data/output/release_v4/official_market_events/runs/'
            'official-market-events-7f720e66aa7a1001a2b8f014')
INDEX_PIN = '28b0d4c4f1b446fb442e3275b3e13c8d6b4a9a979cced32cae407856b6bbac09'
MEMBER_PIN = '26b69f6e7a866ca441991d1e13bca699e8a50e168ae1aff5ad67371341a3dc8d'
SOURCE_ID = 'twse.TWT49U.ex_right_dividend_result'


def event_date(raw: str) -> str:
    match = re.fullmatch(r'(\d{2,3})年(\d{2})月(\d{2})日', raw)
    if not match:
        raise ValueError('invalid official date')
    year, month, day = map(int, match.groups())
    return date(year + 1911, month, day).isoformat()


def normalized_price(raw: object) -> Decimal | None:
    try:
        number = Decimal(str(raw).replace(',', ''))
        return number if number.is_finite() and number > 0 else None
    except InvalidOperation:
        return None


def compare(events: list[dict], rows: list[dict], official: dict) -> dict:
    candidates = defaultdict(list)
    for row in rows:
        candidates[(row['symbol'], row['effective_date'])].append(row)
    result, labels, clocks = Counter(), Counter(), Counter()
    for event in events:
        if event.get('event_type') != 'ex_right_dividend' or event.get('source') != 'twse.TWT49U':
            continue
        key = (event['symbol'], event['event_date'])
        matches = candidates[key]
        if not matches:
            result['no_sidecar_key'] += 1
            continue
        if len(matches) != 1:
            result['ambiguous_sidecar_key'] += 1
            continue
        row = matches[0]
        if row['event_type'] != 'ex_right_dividend_result' or row['source_name'] != SOURCE_ID:
            result['sidecar_scope_mismatch'] += 1
            continue
        prices = (normalized_price(event['pre_close']), normalized_price(event['post_ref']))
        if None in prices or prices != (normalized_price(row['pre_event_price']), normalized_price(row['official_reference_price'])):
            result['sidecar_price_mismatch'] += 1
            continue
        actual = official.get(key, [])
        if len(actual) != 1:
            result['official_missing_or_ambiguous'] += 1
            continue
        record, captured = actual[0]
        if (prices != (normalized_price(record['除權息前收盤價']), normalized_price(record['除權息參考價']))
                or row['action_label'] != record['權/息']):
            result['official_content_mismatch'] += 1
            continue
        result['official_content_match'] += 1
        labels[row['action_label']] += 1
        captured_at = datetime.fromisoformat(captured)
        if captured_at.utcoffset() is None:
            raise ValueError('missing capture timezone')
        clocks['capture_after_event_date'] += int(captured_at.date() > date.fromisoformat(key[1]))
        clocks['capture_on_or_before_event_date'] += int(captured_at.date() <= date.fromisoformat(key[1]))
    return {'counts': dict(result), 'matched_labels': dict(labels), 'capture_clock_counts_utc': dict(clocks)}


def load_official(root: Path) -> dict:
    raw_index = (root / 'raw_index.jsonl').read_bytes()
    if hashlib.sha256(raw_index).hexdigest() != INDEX_PIN:
        raise ValueError('official raw index hash mismatch')
    entries = [json.loads(line) for line in raw_index.splitlines()]
    result = defaultdict(list)
    for year in range(2017, 2027):
        relative = f'raw/{SOURCE_ID}/year={year}/response.json'
        matches = [entry for entry in entries if entry.get('response_path') == relative]
        if len(matches) != 1:
            raise ValueError('official annual receipt missing or ambiguous')
        receipt = matches[0]
        raw = (root / relative).read_bytes()
        if (receipt.get('response_sha256') != 'sha256:' + hashlib.sha256(raw).hexdigest()
                or receipt.get('http_status') != 200 or receipt.get('http_headers_used_as_publication_time') is not False):
            raise ValueError('official annual receipt mismatch')
        response = json.loads(raw)
        if response.get('stat', '').upper() != 'OK':
            raise ValueError('official response failed')
        fields = response['fields']
        for values in response['data']:
            item = dict(zip(fields, values, strict=True))
            key = (item['股票代號'].strip(), event_date(item['資料日期']))
            result[key].append((item, receipt['retrieved_at']))
    return result


def main() -> None:
    raw = SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError('action source mismatch')
    with ZipFile(ARCHIVE) as archive:
        member = archive.read(MEMBER)
    if hashlib.sha256(member).hexdigest() != MEMBER_PIN:
        raise ValueError('sidecar member mismatch')
    rows = list(csv.DictReader(io.StringIO(gzip.decompress(member).decode('utf-8-sig'), newline='')))
    result = compare(json.loads(gzip.decompress(raw))['events'], rows, load_official(ROOT))
    print(json.dumps({'official_index_sha256': INDEX_PIN, 'member_sha256': MEMBER_PIN, **result,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['僅上市 TWT49U 事後原件，未證首版、股數或其他公司行動',
                                      '相同股票代號未證發行人歷史身分，未放寬暖機或訓練']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
