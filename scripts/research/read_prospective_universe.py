"""讀取已驗證當期分母，僅提供同一開始日的研究候選清單。"""
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path

from data_module.pit_prospective_denominator import validate_prospective_pit_denominator

TAIPEI = timezone(timedelta(hours=8))


def read_universe(path: Path, *, decision_at: datetime) -> dict:
    if decision_at.utcoffset() is None:
        raise ValueError('decision must be timezone aware')
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    verified = validate_prospective_pit_denominator(path, now=decision_at)
    if hashlib.sha256(path.read_bytes()).hexdigest() != before:
        raise ValueError('denominator changed during validation')
    decision_day = decision_at.astimezone(TAIPEI).date().isoformat()
    if verified['coverage_start'] != decision_day:
        raise ValueError('denominator not captured for decision day')
    return {'decision_at': decision_at.isoformat(), 'coverage_start': decision_day,
            'symbols': list(verified['symbols']), 'market_by_symbol': dict(verified['market_by_symbol']),
            'sector_by_symbol': dict(verified['sector_by_symbol']), 'observed_at': verified['observed_at'],
            'denominator_sha256': before, 'symbols_hash': verified['symbols_hash'],
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitation': '當期公司名錄非已驗普通股、可交易母體或完整歷史下市母體'}


if __name__ == '__main__':
    import json
    import sys
    result = read_universe(Path(sys.argv[1]), decision_at=datetime.fromisoformat(sys.argv[2]))
    print(json.dumps({key: value for key, value in result.items()
                      if key not in ('symbols', 'market_by_symbol', 'sector_by_symbol')}
                     | {'symbol_count': len(result['symbols'])}, ensure_ascii=False))
