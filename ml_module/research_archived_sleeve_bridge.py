"""將封存報告既有前十名轉為隔離回放訊號；不宣稱完整分數或事前存在。"""
from datetime import date, datetime, time, timedelta, timezone
import gzip
import hashlib
import json
from typing import Mapping, Sequence

from ml_module.research_sleeve_backtest import Signal

TAIPEI = timezone(timedelta(hours=8))


def archived_top10_signals(raw: bytes, expected_sha256: str, *, fold: str, model: str,
                           sessions: Sequence[date], decision_stamps: Mapping[date, datetime]) -> dict:
    """僅讀封存 top 清單；時間由呼叫端假設，日期不得依結果挑選。"""
    if (hashlib.sha256(raw).hexdigest() != expected_sha256 or not sessions
            or list(sessions) != sorted(set(sessions)) or not decision_stamps):
        raise ValueError('invalid archive or calendar')
    doc = json.loads(gzip.decompress(raw))
    if (doc.get('candidate_only') is not True or doc.get('formal_pit') is not False
            or doc.get('promotion_eligible') is not False):
        raise ValueError('invalid archive scope')
    daily = doc['folds'][fold]['fits'][model]['daily']
    if not isinstance(daily, dict) or not daily:
        raise ValueError('missing daily ranking')
    days = sorted(date.fromisoformat(day) for day in daily)
    if len(days) != len(set(days)) or set(days) != set(decision_stamps):
        raise ValueError('decision coverage mismatch')
    positions = {day: i for i, day in enumerate(sessions)}
    signals = []
    for day in days:
        stamp = decision_stamps[day]
        if (stamp.utcoffset() is None or stamp.astimezone(TAIPEI).date() != day
                or stamp.astimezone(TAIPEI).time() < time(13, 30)
                or day not in positions or positions[day] + 1 >= len(sessions)):
            raise ValueError('invalid assumed clock or next session')
        symbols = daily[day.isoformat()]['top']
        if (not isinstance(symbols, list) or len(symbols) != 10 or len(set(symbols)) != 10
                or any(not isinstance(s, str) or not s.strip() for s in symbols)):
            raise ValueError('invalid archived top ten')
        signals.append(Signal(day, stamp, tuple(symbols)))
    return {'signals': signals, 'archive_sha256': expected_sha256, 'fold': fold, 'model': model,
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': '僅有封存前十名；候選全集、分數、模型預測時鐘及事前存在均未證明。時鐘為呼叫端假設。'}
