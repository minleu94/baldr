"""回讀既有 Paper gate 行情檔雜湊；blocked 收據不升格為合格資料。"""
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
from pathlib import Path, PureWindowsPath

from scripts.research.colab_shards import sessions

GATES = Path('output/paper_execution_eod_replay/dependency_gate')
DATA = Path('F:/Min/Python/Project/FA_Data')
TAIPEI = timezone(timedelta(hours=8))


def choose_receipt(entries: list[dict], day: str) -> dict | None:
    cutoff = datetime.combine(date.fromisoformat(day), time(21, 20), TAIPEI)
    matches = []
    for item in entries:
        if item.get('target_date') != day:
            continue
        stamp = datetime.fromisoformat(item['observed_at'])
        if stamp.utcoffset() is None:
            raise ValueError('receipt clock missing timezone')
        if stamp.astimezone(TAIPEI).date().isoformat() == day and stamp <= cutoff:
            matches.append((stamp, item))
    if not matches:
        return None
    latest = max(stamp for stamp, _ in matches)
    chosen = [item for stamp, item in matches if stamp == latest]
    if len(chosen) != 1:
        raise ValueError('ambiguous receipt clock')
    return chosen[0]


def verify_files(receipt: dict, data: Path, day: str) -> dict:
    expected = {'daily_price': 'twse', 'daily_price_tpex': 'tpex'}
    matches = {venue: [] for venue in expected.values()}
    for item in receipt.get('source_files', []):
        raw_path = PureWindowsPath(item['path'])
        if raw_path.parent.name in expected and raw_path.name == day.replace('-', '') + '.csv':
            matches[expected[raw_path.parent.name]].append(item)
    result = {}
    for folder, venue in expected.items():
        if len(matches[venue]) != 1:
            result[venue] = 'missing_or_ambiguous_receipt'
            continue
        item = matches[venue][0]
        path = data / folder / (day.replace('-', '') + '.csv')
        if not path.is_file():
            result[venue] = 'current_raw_file_missing'
            continue
        raw = path.read_bytes()
        if len(raw) == item.get('size_bytes') and 'sha256:' + hashlib.sha256(raw).hexdigest() == item.get('sha256'):
            result[venue] = 'raw_bytes_match_receipt'
        else:
            result[venue] = 'raw_bytes_differ_or_invalid'
    return result


def main() -> None:
    decision = date(2026, 10, 1)
    days = list(sessions(decision - timedelta(days=120), decision))[-60:]
    entries = [json.loads(path.read_bytes()) for path in sorted(GATES.glob('dependency_gate_*.json'))]
    by_day, counts = {}, Counter()
    for day in days:
        receipt = choose_receipt(entries, day)
        if receipt is None:
            by_day[day] = {'status': 'no_receipt_by_cutoff'}
            counts['no_receipt_by_cutoff'] += 1
            continue
        result = verify_files(receipt, DATA, day)
        status = 'both_match' if all(value == 'raw_bytes_match_receipt' for value in result.values()) else 'incomplete_or_changed'
        counts[status] += 1
        counts['gate:' + str(receipt.get('status'))] += 1
        by_day[day] = {'status': status, 'gate_status': receipt.get('status'),
                       'observed_at': receipt['observed_at'], 'venues': result}
    print(json.dumps({'decision': decision.isoformat(), 'window_days': len(days), 'counts': dict(counts),
                      'by_day': by_day, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['僅核對 gate 收據與現存 raw 檔 bytes，未核對逐列或官方原始回應',
                                      'blocked gate 維持 blocked，雜湊相同不代表當時來源或交易資格通過',
                                      '路徑由舊 D 槽映射至目前 F 槽，收據完整性與時鐘信任仍需獨立驗證']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
