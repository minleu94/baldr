"""事後公告接隔離換股模型；歷史實盤截止仍不可用。"""
from datetime import datetime, time, timezone, timedelta
from decimal import Decimal
import json

from ml_module.research_capital_exchange import CapitalExchange, apply_capital_exchange
from scripts.research.read_5371_exchange_notice import OUT, read_notice

TAIPEI = timezone(timedelta(hours=8))


def to_exchange(notice: dict) -> CapitalExchange:
    if (notice.get('candidate_only') is not True or notice.get('formal_pit') is not False
            or notice.get('promotion_eligible') is not False or notice.get('old_symbol') != '5371'
            or notice.get('new_symbol') != '3718' or notice.get('ratio') != [1, 1]):
        raise ValueError('invalid notice scope')
    event_day = datetime.fromisoformat(notice['effective_date']).date()
    opening = datetime.combine(event_day, time(9), TAIPEI)
    observed = datetime.fromisoformat(notice['observed_at'])
    if observed.utcoffset() is None:
        raise ValueError('invalid notice clock')
    # 僅測試假設無現金；不能由換股比例推斷帳戶沒有其他權益。
    return CapitalExchange('5371', opening, observed, None, 1, 1, Decimal(0),
                           'sha256:' + notice['source_sha256'], new_symbol='3718')


def main():
    before = datetime.fromisoformat('2026-09-03T09:00:00+08:00')
    after = datetime.fromisoformat('2026-12-16T09:00:00+08:00')
    if read_notice(OUT, known_at=before) is not None:
        raise ValueError('historical source unexpectedly available')
    notice = read_notice(OUT, known_at=after)
    if notice is None:
        raise ValueError('source missing after observation')
    event = to_exchange(notice)
    try:
        apply_capital_exchange(100, event, asof=before, evidence_verified=lambda item, at: True)
    except ValueError as exc:
        if str(exc) != 'event not available or effective':
            raise
    else:
        raise ValueError('look-ahead guard failed')
    later = apply_capital_exchange(100, event, asof=after, evidence_verified=lambda item, at: True)
    print(json.dumps({'historical_event_usable': False, 'later_old_shares': later['old_shares'],
                      'later_new_symbol': later['new_symbol'], 'later_new_shares': later['new_shares'],
                      'available_at': event.available_at.isoformat(), 'candidate_only': True,
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['09:00 為模型處理假設，不是公告實際生效時刻證明',
                                      '無現金只是假設，未完整驗證其他權益',
                                      'lambda 驗證器僅測接線；未核實交付、交易、價格或歷史版本']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
