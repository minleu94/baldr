"""研究用因果還原收盤價，不修改歷史價格或正式策略。"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence


def adjusted_closes(days: Sequence[str], closes: Sequence[float],
                    factors: Mapping[str, float]) -> list[float]:
    """依每日當時已生效的公司行動逐日連乘，避免使用未來價格。"""
    if len(days) != len(closes) or any(a >= b for a, b in zip(days, days[1:])):
        raise ValueError("dates must be strictly increasing and match closes")
    if any(not math.isfinite(p) or p <= 0 for p in closes):
        raise ValueError("invalid close")
    if not days:
        return []
    result = [closes[0]]
    events = sorted((day, value) for day, value in factors.items()
                    if days[0] < day <= days[-1])
    if any(not math.isfinite(value) or value <= 0 for _, value in events):
        raise ValueError("invalid factor")
    position = 0
    for i in range(1, len(days)):
        adjustment = 1.0
        while position < len(events) and events[position][0] <= days[i]:
            adjustment *= factors[events[position][0]]
            position += 1
        result.append(result[-1] * closes[i] / (closes[i - 1] * adjustment))
    return result
