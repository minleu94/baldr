"""逐封驗證既有當期官方母體，僅診斷各自開始日的可得性。"""
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
from pathlib import Path

from data_module.pit_prospective_denominator import validate_prospective_pit_denominator

ROOT = Path('output/formal_daily_publications/pit_denominator')
TAIPEI = timezone(timedelta(hours=8))


def audit_one(path: Path, *, validator=validate_prospective_pit_denominator) -> dict:
    raw = path.read_bytes()
    payload = json.loads(raw)
    day = date.fromisoformat(payload['coverage_start'])
    cutoff = datetime.combine(day, time(21, 20), TAIPEI)
    try:
        verified = validator(path, now=cutoff)
    except ValueError as exc:
        return {'start': day.isoformat(), 'status': 'not_verified', 'reason': str(exc)[:180],
                'file_sha256': hashlib.sha256(raw).hexdigest()}
    markets = Counter(verified['market_by_symbol'].values())
    return {'start': day.isoformat(), 'status': 'verified_envelope_at_cutoff', 'cutoff': cutoff.isoformat(),
            'observed_at': verified['observed_at'], 'count': verified['symbol_count'],
            'markets': dict(markets), 'symbols_hash': verified['symbols_hash'],
            'file_sha256': hashlib.sha256(raw).hexdigest()}


def main() -> None:
    found = []
    for path in sorted(ROOT.glob('*/denominator.json')):
        result = audit_one(path)
        found.append({'run': path.parent.name, **result})
    if not found:
        raise ValueError('no stored envelopes')
    print(json.dumps({'envelopes': found, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitations': ['僅驗各封套宣告開始日，不假設後續日仍完整',
                                      '公司名錄不是普通股、可交易性或完整歷史下市母體',
                                      '未驗個股行情修訂及實際流動性，不能當作模型可訓練資料']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
