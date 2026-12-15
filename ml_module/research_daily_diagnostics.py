"""隔離研究用日報酬診斷；不提供選股、推論或晉升決策。"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext
from itertools import combinations
from math import comb
from statistics import NormalDist
from typing import Mapping, Sequence


def _returns(values: Sequence[Decimal]) -> tuple[Decimal, ...]:
    if len(values) < 2 or any(not isinstance(x, Decimal) or not x.is_finite() or x < -1 for x in values):
        raise ValueError("日報酬須為至少兩筆有限 Decimal，且不得小於 -100%")
    return tuple(values)


def newey_west_mean(values: Sequence[Decimal], *, lags: int) -> dict:
    """Bartlett 核 HAC 均數 t；無年化，lag 使用觀測期數，非日曆日。"""
    x = _returns(values)
    n = len(x)
    if type(lags) is not int or not 0 <= lags < n:
        raise ValueError("HAC lag 必須為小於樣本數的非負整數")
    with localcontext() as ctx:
        ctx.prec = 40
        avg = sum(x) / n
        centered = [v - avg for v in x]
        long_run = sum(v * v for v in centered) / n
        for lag in range(1, lags + 1):
            covariance = sum(centered[i] * centered[i - lag] for i in range(lag, n)) / n
            long_run += 2 * (Decimal(1) - Decimal(lag) / (lags + 1)) * covariance
        if long_run <= 0:
            raise ValueError("HAC 長期變異數非正，無法計算 t 值")
        se = (long_run / n).sqrt()
        return {"n": n, "lags": lags, "mean": avg, "long_run_variance": long_run,
                "standard_error": se, "t_stat": avg / se,
                "candidate_only": True, "formal_pit": False, "promotion_eligible": False}


def sleeve_returns(result: Mapping, *, sessions: Sequence[str]) -> dict[str, Decimal]:
    """按呼叫端提供的完整日曆讀袖子結果；不證明日曆及來源真實性。"""
    if (result.get("candidate_only") is not True or result.get("formal_pit") is not False
            or result.get("promotion_eligible") is not False):
        raise ValueError("須提供隔離研究袖子結果")
    receivables, trades = result.get('open_receivables'), result.get('trade_outcomes')
    if (not isinstance(receivables, list) or not isinstance(trades, list)
            or any(not isinstance(item, Mapping) for item in trades)):
        raise ValueError('缺少明確的應收款或交易結果帳本')
    if (receivables or any(item.get('corporate_label_unresolved') is not False
                           for item in trades if 'capital_exchanges' in item)
            or any(item.get('corporate_label_unresolved') or item.get('state') == 'pending' for item in trades)):
        raise ValueError('換股應收或交易標籤尚未完成核驗')
    daily = result.get("daily")
    if not isinstance(daily, list) or len(daily) < 2:
        raise ValueError("日頻袖子結果不足")
    days = [item["day"] for item in daily]
    if len(set(days)) != len(days) or days != sorted(days) or days != list(sessions):
        raise ValueError("日報酬日期須遞增且唯一")
    for day in days:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError("日期須使用 ISO 格式")
    if any(not isinstance(item.get(key), list) for item in daily for key in ("stale_marks", "pending_exits")):
        raise ValueError("缺少明確的停牌估值或待退出狀態")
    if any(item["stale_marks"] or item["pending_exits"] for item in daily):
        raise ValueError("停牌陳舊估值或待退出部位不適合當成可實現績效")
    values = _returns([item["daily_return"] for item in daily])
    prior = result.get('initial_cash')
    if not isinstance(prior, Decimal) or not prior.is_finite() or prior <= 0:
        raise ValueError('缺少有效的初始資金')
    for item, value in zip(daily, values, strict=True):
        components = [item.get(key) for key in ('cash', 'market_value', 'receivable', 'nav')]
        if any(not isinstance(x, Decimal) or not x.is_finite() or x < 0 for x in components):
            raise ValueError('缺少有效的日淨值組成')
        cash, market, receivable, nav = components
        if nav != cash + market + receivable or prior <= 0 or value != nav / prior - 1:
            raise ValueError('日報酬與淨值帳本不一致')
        prior = nav
    return dict(zip(days, values))


def sleeve_hac(result: Mapping, *, sessions: Sequence[str], lags: int) -> dict:
    """直接消費完整日曆上的袖子回測日報酬。"""
    return newey_west_mean(list(sleeve_returns(result, sessions=sessions).values()), lags=lags)


def deflated_sharpe_sensitivity(values: Sequence[Decimal], *, independent_trials: int,
                                trial_sharpe_std: Decimal, assumption_id: str) -> dict:
    """DSR 敏感度；每期 Sharpe、母體偏態／非超額峰度，獨立性由呼叫端假設。

    標準常態 CDF 與反 CDF 使用 Python 統計函式作隔離分析；不回流交易決策。
    trial_sharpe_std 為所有試驗的每期 Sharpe 分散度，非年化值。
    """
    x = _returns(values)
    if (len(x) < 4 or type(independent_trials) is not int or not 2 <= independent_trials <= 1000000
            or not isinstance(trial_sharpe_std, Decimal) or not trial_sharpe_std.is_finite()
            or trial_sharpe_std <= 0 or not isinstance(assumption_id, str) or not assumption_id.strip()):
        raise ValueError('DSR 假設、試驗數、分散度或樣本數無效')
    n = len(x)
    with localcontext() as ctx:
        ctx.prec = 40
        mean = sum(x) / n
        centered = [v - mean for v in x]
        m2 = sum(v ** 2 for v in centered) / n
        if m2 <= 0:
            raise ValueError('報酬變異數非正')
        sharpe = mean / (sum(v ** 2 for v in centered) / (n - 1)).sqrt()
        skew = (sum(v ** 3 for v in centered) / n) / (m2 * m2.sqrt())
        kurtosis = (sum(v ** 4 for v in centered) / n) / (m2 * m2)
        normal = NormalDist()
        # 機率運算限定於研究分析邊界；輸入與輸出不作產品決策。
        z1 = Decimal(str(normal.inv_cdf(1.0 - 1.0 / independent_trials)))  # numeric-boundary: analytics
        z2 = Decimal(str(normal.inv_cdf(1.0 - 1.0 / (independent_trials * 2.718281828459045))))  # numeric-boundary: analytics
        gamma = Decimal('0.5772156649015328606065120900824024310422')
        benchmark = trial_sharpe_std * ((1 - gamma) * z1 + gamma * z2)
        adjustment = 1 - skew * sharpe + (kurtosis - 1) * sharpe * sharpe / 4
        if adjustment <= 0:
            raise ValueError('Sharpe 變異估計非正')
        z = (sharpe - benchmark) * Decimal(n - 1).sqrt() / adjustment.sqrt()
        probability = Decimal(str(normal.cdf(float(z))))  # numeric-boundary: analytics
        return {'dsr': probability, 'n': n, 'period_sharpe': sharpe, 'skewness': skew,
                'raw_kurtosis': kurtosis, 'benchmark_sharpe': benchmark,
                'independent_trials_assumed': independent_trials, 'trial_sharpe_std': trial_sharpe_std,
                'assumption_id': assumption_id, 'candidate_only': True, 'formal_pit': False,
                'promotion_eligible': False,
                'limitations': '獨立試驗數與 Sharpe 分散度為外部假設；公式未修正報酬序列相關，非晉升判定。'}


def sleeve_dsr_sensitivity(result: Mapping, *, sessions: Sequence[str], independent_trials: int,
                           trial_sharpe_std: Decimal, assumption_id: str) -> dict:
    """以完整日曆上的袖子日報酬計算 DSR 假設敏感度。"""
    values = sleeve_returns(result, sessions=sessions)
    return deflated_sharpe_sensitivity(list(values.values()), independent_trials=independent_trials,
                                       trial_sharpe_std=trial_sharpe_std, assumption_id=assumption_id)


def sleeves_cscv_pbo(results: Mapping[str, Mapping], *, sessions: Sequence[str], blocks: int,
                     max_splits: int = 10000) -> dict:
    """比較同日曆、持有期、成本及下市壓力口徑的研究袖子。"""
    required = {'holding_sessions', 'initial_cash', 'commission_bp', 'sell_tax_bp',
                'slippage_bp', 'minimum_commission', 'slippage_mode'}
    contracts = [result.get('evaluation_contract') for result in results.values()]
    if not contracts or any(not isinstance(item, Mapping) or set(item) != required for item in contracts):
        raise ValueError('缺少完整袖子比較契約')
    for item in contracts:
        if (type(item['holding_sessions']) is not int or item['holding_sessions'] <= 0
                or any(type(item[key]) is not int or not 0 <= item[key] < 10000
                       for key in ('commission_bp', 'sell_tax_bp', 'slippage_bp'))
                or any(not isinstance(item[key], Decimal) or not item[key].is_finite()
                       for key in ('initial_cash', 'minimum_commission'))
                or item['initial_cash'] <= 0 or item['minimum_commission'] < 0
                or item['slippage_mode'] not in ('fixed', 'per_trade_estimate')):
            raise ValueError('袖子比較契約無效')
    if any(item != contracts[0] for item in contracts[1:]):
        raise ValueError('候選策略持有期或成本契約不同')
    if any(result.get('initial_cash') != contract['initial_cash']
           or result.get('slippage_mode') != contract['slippage_mode']
           for result, contract in zip(results.values(), contracts, strict=True)):
        raise ValueError('袖子帳本與比較契約不一致')
    if any("delisting_stress" not in result for result in results.values()):
        raise ValueError("缺少下市壓力情境")
    stresses = {result["delisting_stress"] for result in results.values()}
    if len(stresses) != 1:
        raise ValueError("候選策略下市壓力情境不同")
    returns = {name: sleeve_returns(result, sessions=sessions) for name, result in results.items()}
    report = cscv_pbo(returns, blocks=blocks, max_splits=max_splits)
    report["delisting_stress"] = next(iter(stresses))
    report['evaluation_contract'] = dict(contracts[0])
    report["limitations"] += " 母體、來源與逐筆滑價政策可比性仍須呼叫端證明。"
    return report


def _sharpe(values: Sequence[Decimal]) -> Decimal:
    avg = sum(values) / len(values)
    variance = sum((x - avg) ** 2 for x in values) / (len(values) - 1)
    if variance <= 0:
        raise ValueError("CSCV 子樣本報酬變異數非正")
    return avg / variance.sqrt()


def cscv_pbo(returns: Mapping[str, Mapping[str, Decimal]], *, blocks: int,
             max_splits: int = 10000) -> dict:
    """固定同期間候選策略的 CSCV 診斷；不等於前瞻 OOS 驗證。"""
    if len(returns) < 2 or any(not isinstance(name, str) or not name for name in returns):
        raise ValueError("至少需要兩個具名稱的候選策略")
    if type(blocks) is not int or blocks < 2 or blocks % 2 or type(max_splits) is not int or max_splits < 1:
        raise ValueError("區塊數須為至少二的偶數，且切分上限須為正整數")
    splits = comb(blocks, blocks // 2)
    if splits > max_splits:
        raise ValueError("CSCV 組合數超過上限")
    names = sorted(returns)
    days = sorted(returns[names[0]])
    if len(days) < blocks * 2 or len(days) % blocks:
        raise ValueError("交易日數須能均分區塊且每區塊至少兩天")
    for day in days:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError("日期須使用 ISO 格式")
    data = {}
    for name in names:
        if set(returns[name]) != set(days):
            raise ValueError("候選策略必須在相同日期完整對齊")
        data[name] = _returns([returns[name][day] for day in days])
    size = len(days) // blocks
    details = []
    with localcontext() as ctx:
        ctx.prec = 40
        for chosen in combinations(range(blocks), blocks // 2):
            selected = set(chosen)
            inside = [i for i in range(len(days)) if i // size in selected]
            outside = [i for i in range(len(days)) if i // size not in selected]
            ins = {name: _sharpe([data[name][i] for i in inside]) for name in names}
            best = max(ins.values())
            winners = [name for name in names if ins[name] == best]
            if len(winners) != 1:
                raise ValueError("CSCV 訓練區塊最佳候選同分，無唯一選擇")
            winner = winners[0]
            outs = {name: _sharpe([data[name][i] for i in outside]) for name in names}
            score = outs[winner]
            lower = sum(value < score for value in outs.values())
            ties = sum(value == score for value in outs.values())
            # 排名從 1（最差）到 N（最佳），同分採平均排名。
            rank = Decimal(lower + 1) + Decimal(ties - 1) / 2
            relative = rank / (len(names) + 1)
            details.append({"in_blocks": chosen, "winner": winner, "out_relative_rank": relative,
                            "overfit": relative <= Decimal("0.5")})
        count = sum(item["overfit"] for item in details)
        return {"pbo": Decimal(count) / splits, "overfit_splits": count, "splits": splits,
                "blocks": blocks, "details": details, "candidate_only": True,
                "formal_pit": False, "promotion_eligible": False,
                "limitations": "CSCV 使用非時間順序的分割；不證明前瞻有效或涵蓋所有歷史試驗。"}
