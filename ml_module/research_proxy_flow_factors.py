"""逐視窗計算 C 代理法人因子，不回填觀察時間。"""
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP, localcontext
from typing import Callable, Mapping, Sequence

from ml_module.research_historical_proxy import TAIPEI

ACTORS = ('foreign', 'trust')


def flow_factors_proxy(*, symbol: str, decision_at: datetime, sessions: Sequence[date], lag: int,
                       rows: Mapping[date, Mapping], verify_row: Callable[[Mapping, str, datetime], bool],
                       evidence_mode: str = 'verified') -> dict:
    """使用共同交易日的前 5／20 筆，缺格只影響需要該格的窗口。

    verified 模式的驗證器須核對法人股數、價量單位、身分與來源用途。
    candidate 模式只供明示來源證據不足的探索，不得作合格訓練資料；
    回呼仍須核對呼叫端宣告的候選來源，不能改寫歷史觀察時間。
    """
    if (not symbol.strip() or decision_at.utcoffset() is None or lag not in (1, 2)
            or evidence_mode not in ('verified', 'candidate')
            or not callable(verify_row) or not sessions or list(sessions) != sorted(set(sessions))):
        raise ValueError('invalid factor scope')
    decision_day = decision_at.astimezone(TAIPEI).date()
    if decision_day not in sessions:
        raise ValueError('decision outside calendar')
    end = sessions.index(decision_day) - lag + 1
    if end < 0:
        raise ValueError('insufficient calendar')
    values, excluded = {}, {}
    for actor in ACTORS:
        for width in (5, 20):
            name = f'{actor}_net_turnover_ratio_{width}'
            if end < width:
                excluded[name] = 'insufficient_sessions'
                continue
            selected = []
            reason = None
            for day in sessions[end-width:end]:
                row = rows.get(day)
                if not row or row.get('symbol') != symbol or row.get('source_day') != day:
                    reason = 'missing_or_mismatched_row'
                    break
                if verify_row(row, actor, decision_at) is not True:
                    reason = 'source_unverified'
                    break
                flow, close, amount = row.get(actor + '_net_shares'), row.get('close'), row.get('amount')
                if (type(flow) is not int or not isinstance(close, Decimal) or not close.is_finite() or close <= 0
                        or not isinstance(amount, Decimal) or not amount.is_finite() or amount <= 0):
                    reason = 'invalid_value_or_unit'
                    break
                selected.append((flow, close, amount))
            if reason:
                excluded[name] = reason
                continue
            with localcontext() as ctx:
                ctx.prec = 34
                ratio = sum(Decimal(flow) * close for flow, close, _ in selected) / sum(
                    amount for _, _, amount in selected)
                values[name] = ratio.quantize(Decimal('1e-12'), rounding=ROUND_HALF_UP)
            if width == 20:
                streak = next((i for i, (flow, _, _) in enumerate(reversed(selected)) if flow <= 0), 20)
                values[f'{actor}_positive_buy_streak'] = Decimal(streak)
    return {'symbol': symbol, 'decision_at': decision_at, 'lag_sessions': lag, 'values': values,
            'excluded': excluded, 'tier': 'C_proxy_only', 'formal_pit': False,
            'promotion_eligible': False, 'training_authorized': False, 'evidence_mode': evidence_mode,
            'limitations': ['source verifier and complete calendar required',
                            'retrospective inputs may differ from historical versions']}
