"""以實際擷取時間核對 2026 上市除權息來源，不將日後版本倒填。"""
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

from scripts.research.audit_action_label_recovery import ARCHIVE, MEMBER
from scripts.research.audit_corporate_action_schema import PIN, SOURCE
from scripts.research.audit_twse_action_label_lineage import INDEX_PIN, MEMBER_PIN, ROOT, SOURCE_ID, event_date, normalized_price
from scripts.research.probe_archived_sleeve_signals import CALENDAR, CALENDAR_SHA

TAIPEI = timezone(timedelta(hours=8))


def evaluate(event: dict, row: dict, snapshots: list[tuple[datetime, dict]], cutoff: datetime) -> str:
    """僅選截止前最新已取得快照，缺資料或版本不合即棄權。"""
    usable = [item for item in snapshots if item[0] <= cutoff]
    if not usable:
        return 'no_snapshot_by_decision'
    latest_at = max(item[0] for item in usable)
    latest = [item[1] for item in usable if item[0] == latest_at]
    if len(latest) != 1:
        return 'ambiguous_latest_snapshot'
    official = latest[0].get((event['symbol'], event['event_date']), [])
    if len(official) != 1:
        return 'official_row_missing_or_ambiguous'
    record = official[0]
    prices = (normalized_price(event['pre_close']), normalized_price(event['post_ref']))
    if (None in prices or prices != (normalized_price(row['pre_event_price']), normalized_price(row['official_reference_price']))
            or prices != (normalized_price(record['除權息前收盤價']), normalized_price(record['除權息參考價']))
            or row['action_label'] != record['權/息']):
        return 'content_mismatch'
    return 'observed_content_match'


def load_snapshots(root: Path) -> list[tuple[datetime, dict]]:
    raw = (root / 'raw_index.jsonl').read_bytes()
    if hashlib.sha256(raw).hexdigest() != INDEX_PIN:
        raise ValueError('official index mismatch')
    entries = [json.loads(line) for line in raw.splitlines()]
    selected = [r for r in entries if r.get('source_id') == SOURCE_ID and r.get('request_year') == 2026]
    if not selected:
        raise ValueError('no snapshots')
    root_resolved = root.resolve()
    snapshots = []
    for receipt in selected:
        path = (root / receipt['response_path']).resolve()
        if not path.is_relative_to(root_resolved):
            raise ValueError('receipt path outside root')
        content = path.read_bytes()
        stamp = datetime.fromisoformat(receipt['retrieved_at'])
        if (stamp.utcoffset() is None or receipt.get('http_status') != 200
                or receipt.get('http_headers_used_as_publication_time') is not False
                or receipt['response_sha256'] != 'sha256:' + hashlib.sha256(content).hexdigest()):
            raise ValueError('invalid source receipt')
        response = json.loads(content)
        if response.get('stat', '').upper() != 'OK':
            raise ValueError('invalid source response')
        records = defaultdict(list)
        for values in response['data']:
            row = dict(zip(response['fields'], values, strict=True))
            records[(row['股票代號'].strip(), event_date(row['資料日期']))].append(row)
        snapshots.append((stamp, records))
    return sorted(snapshots, key=lambda item: item[0])


def main() -> None:
    source, calendar = SOURCE.read_bytes(), CALENDAR.read_bytes()
    if hashlib.sha256(source).hexdigest() != PIN or hashlib.sha256(calendar).hexdigest() != CALENDAR_SHA:
        raise ValueError('source or calendar hash mismatch')
    with ZipFile(ARCHIVE) as archive:
        member = archive.read(MEMBER)
    if hashlib.sha256(member).hexdigest() != MEMBER_PIN:
        raise ValueError('sidecar member mismatch')
    rows = list(csv.DictReader(io.StringIO(gzip.decompress(member).decode('utf-8-sig'), newline='')))
    index = defaultdict(list)
    for row in rows:
        index[(row['symbol'], row['effective_date'])].append(row)
    sessions = sorted({date.fromisoformat(row['date']) for row in csv.DictReader(io.StringIO(gzip.decompress(calendar).decode('utf8')))})
    snapshots = load_snapshots(ROOT)
    counts, labels, by_month = Counter(), Counter(), defaultdict(Counter)
    for event in json.loads(gzip.decompress(source))['events']:
        if event.get('event_type') != 'ex_right_dividend' or event.get('source') != 'twse.TWT49U':
            continue
        day = date.fromisoformat(event['event_date'])
        if not date(2026, 7, 30) <= day <= date(2026, 10, 23):
            continue
        position = bisect_right(sessions, day)
        if position >= len(sessions):
            status = 'next_session_unknown'
        else:
            cutoff = datetime.combine(sessions[position], time(21, 20), TAIPEI)
            found = index[(event['symbol'], event['event_date'])]
            if len(found) != 1:
                status = 'sidecar_missing_or_ambiguous'
            elif found[0]['event_type'] != 'ex_right_dividend_result' or found[0]['source_name'] != SOURCE_ID:
                status = 'sidecar_scope_mismatch'
            else:
                status = evaluate(event, found[0], snapshots, cutoff)
                if status == 'observed_content_match':
                    labels[found[0]['action_label']] += 1
        counts[status] += 1
        by_month[day.isoformat()[:7]][status] += 1
    print(json.dumps({'event_scope': ['2026-07-30', '2026-10-23'], 'candidate_counts': dict(counts),
                      'matched_labels': dict(labels), 'by_month': {k: dict(v) for k, v in sorted(by_month.items())},
                      'snapshots': len(snapshots), 'earliest_capture': snapshots[0][0].isoformat(),
                      'latest_capture': snapshots[-1][0].isoformat(), 'decision_assumption': 'next session 21:20 Asia/Taipei',
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['事件候選取自事後封存，非事前完整母體', '日曆完整性未證；可能有較晚修訂或其他股數事件',
                                      '原件內容與時間對上不證明發行人身分或可直接放寬暖機']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
