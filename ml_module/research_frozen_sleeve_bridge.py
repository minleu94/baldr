"""凍結候選轉為隔離袖子訊號；不讀標籤。"""
from datetime import date, time, timedelta, timezone
from typing import Sequence

from ml_module.research_selected_evaluation import select_frozen_predictions
from ml_module.research_sleeve_backtest import Signal

TAIPEI = timezone(timedelta(hours=8))


def signals_from_frozen(raw: bytes, expected_sha256: str, *, top_n: int,
                        sessions: Sequence[date], decision_sessions: Sequence[date]) -> dict:
    """固定每日名單並檢查明示決策日集合，不使用出場結果或遞補。"""
    if (not sessions or list(sessions) != sorted(set(sessions)) or not decision_sessions
            or list(decision_sessions) != sorted(set(decision_sessions))):
        raise ValueError('invalid session calendar')
    doc, groups = select_frozen_predictions(raw, expected_sha256, top_n=top_n)
    position = {day: index for index, day in enumerate(sessions)}
    signals = []
    for stamp, selected in groups:
        local = stamp.astimezone(TAIPEI)
        day = local.date()
        if (day not in position or position[day] + 1 >= len(sessions) or local.time() < time(13, 30)):
            raise ValueError('invalid decision or missing next session')
        signals.append(Signal(day, stamp, tuple(item[0] for item in selected)))
    if [signal.decision_date for signal in signals] != list(decision_sessions):
        raise ValueError('decision coverage mismatch')
    return {'signals': signals, 'prediction_sha256': expected_sha256,
            'model_spec_sha256': doc['model_spec_sha256'], 'top_n': top_n,
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitation': '日曆、完整母體與事前預測收據仍須外部驗證；本函式未讀標籤或證明可成交'}
