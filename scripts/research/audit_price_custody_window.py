"""盤點本機官方行情保管收據的可得時鐘；不讀取原始報表。"""
from collections import Counter
from datetime import date, datetime, timedelta
import json
from pathlib import Path

from data_module.tpex_daily_price_publication import _verified_payload
from scripts.research.colab_shards import sessions

ROOTS = (Path('F:/Min/Python/Project/FA_Data/output/scheduled/daily_price_source_custody'),
         Path('F:/Min/Python/Project/FA_Data_Shadow/scheduled/daily_price_source_custody'))
SOURCE_IDS = {'twse': 'twse.mi_index.daily_price', 'tpex': 'tpex.daily_close_quotes'}


def available_receipts(roots: tuple[Path, ...], *, venue: str, day: date, cutoff: datetime) -> list[dict]:
    if venue not in SOURCE_IDS or cutoff.utcoffset() is None:
        raise ValueError('invalid venue or clock')
    found = []
    for root in roots:
        folder = root / venue / day.strftime('%Y%m%d')
        for path in folder.glob('*/receipt.json'):
            payload = _verified_payload(path.read_bytes(), 'official-daily-price-response-capture.v1')
            stamp = datetime.fromisoformat(payload['captured_at'])
            available = datetime.fromisoformat(payload['available_at'])
            if (stamp.utcoffset() is None or available.utcoffset() is None or available != stamp
                    or payload.get('source_id') != SOURCE_IDS[venue] or payload.get('source_authority') != venue
                    or payload.get('source_date') != day.isoformat() or payload.get('formal_source_contract_eligible') is not False
                    or payload.get('response', {}).get('http_status') != 200):
                raise ValueError('invalid custody receipt')
            if stamp <= cutoff:
                raw_path = (path.parent / payload['raw_response_path']).resolve()
                if not raw_path.is_relative_to(path.parent.resolve()):
                    raise ValueError('raw path escapes custody')
                found.append({'captured_at': stamp.isoformat(), 'receipt': str(path),
                              'raw_exists': raw_path.is_file(), 'raw_sha256': payload['raw_response_sha256']})
    return sorted(found, key=lambda item: datetime.fromisoformat(item['captured_at']))


def main() -> None:
    decision = date(2026, 12, 11)
    cutoff = datetime.fromisoformat('2026-12-11T21:20:00+08:00')
    days = list(sessions(decision - timedelta(days=120), decision))[-60:]
    counts, by_day = Counter(), {}
    for day_text in days:
        day = date.fromisoformat(day_text)
        per_venue = {}
        for venue in ('twse', 'tpex'):
            found = available_receipts(ROOTS, venue=venue, day=day, cutoff=cutoff)
            usable = [item for item in found if item['raw_exists']]
            per_venue[venue] = {'receipts_by_cutoff': len(found), 'raw_exists': len(usable),
                                'earliest': usable[0]['captured_at'] if usable else None}
            counts[venue + (':candidate' if usable else ':missing')] += 1
        counts['both_candidate' if all(per_venue[venue]['raw_exists'] for venue in ('twse', 'tpex')) else 'not_both'] += 1
        by_day[day_text] = per_venue
    print(json.dumps({'decision_at': cutoff.isoformat(), 'window_days': len(days), 'counts': dict(counts),
                      'by_day': by_day, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['僅驗保管收據自身內容與 raw 路徑存在，未讀 raw、比雜湊或解析逐列',
                                      '收據記錄的實際擷取時間不是官方首版發布時間',
                                      '來源身分、修訂、日曆與用途仍須核驗']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
