"""僅盤點官方投影 manifest 的存在與時鐘，不讀原始回應或宣稱資格。"""
from collections import Counter
from datetime import date, datetime, timedelta
import hashlib
import json
from pathlib import Path

from scripts.research.colab_shards import sessions

OUTPUT = Path('F:/Min/Python/Project/FA_Data/output')


def choose_manifest(folder: Path, *, day: date, cutoff: datetime) -> dict:
    if cutoff.utcoffset() is None or day > cutoff.date():
        raise ValueError('invalid cutoff')
    visible = []
    for path in folder.glob('*.json'):
        raw = path.read_bytes()
        if path.stem != hashlib.sha256(raw).hexdigest():
            raise ValueError('projection filename hash mismatch')
        payload = json.loads(raw)
        if str(payload.get('source_date', '')).replace('-', '') != day.strftime('%Y%m%d'):
            raise ValueError('projection source date mismatch')
        observed = datetime.fromisoformat(payload['observed_at'])
        if observed.utcoffset() is None:
            raise ValueError('projection clock missing')
        if observed <= cutoff:
            visible.append((observed, path.name))
    if not visible:
        return {'status': 'no_manifest_by_cutoff'}
    earliest = min(stamp for stamp, _ in visible)
    selected = [name for stamp, name in visible if stamp == earliest]
    if len(selected) != 1:
        return {'status': 'ambiguous_earliest_manifest'}
    return {'status': 'manifest_candidate', 'observed_at': earliest.isoformat(), 'manifest_name': selected[0]}


def main() -> None:
    decision = date(2026, 12, 11)
    cutoff = datetime.fromisoformat('2026-12-11T21:20:00+08:00')
    calendar = list(sessions(decision - timedelta(days=120), decision))[-60:]
    counts, by_day = Counter(), {}
    for raw_day in calendar:
        day = date.fromisoformat(raw_day)
        day_info = {}
        for venue in ('twse', 'tpex'):
            folder = OUTPUT / 'scheduled' / (venue + '_daily_price_projection') / day.strftime('%Y%m%d')
            day_info[venue] = choose_manifest(folder, day=day, cutoff=cutoff)
            counts[venue + ':' + day_info[venue]['status']] += 1
        counts['both_candidate' if all(info['status'] == 'manifest_candidate' for info in day_info.values()) else 'not_both'] += 1
        by_day[raw_day] = day_info
    print(json.dumps({'decision_at': cutoff.isoformat(), 'window_days': len(calendar), 'counts': dict(counts),
                      'by_day': by_day, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['僅盤點 manifest 自身 SHA 與觀測時鐘，未核對原件、收據、CSV 或逐列',
                                      '檔案名稱雜湊非獨立的歷史時鐘證明；同時存在不代表可用或完整',
                                      '不補缺日、未產生模型資料或績效']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
