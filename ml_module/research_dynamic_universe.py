"""研究用決策時點流動性母體，未知身分與缺行情不納入。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from ml_module.historical_contracts import HistoricalUniversePolicy
from ml_module.research_issuer_identity import IssuerEpisode, qualify_identity


@dataclass(frozen=True)
class UniverseCandidate:
    symbol: str
    listing_date: date
    delisting_date: date | None
    identity_evidence: str
    amounts: tuple[tuple[date, int], ...]
    tradability: str = "unknown"


def candidate_from_episodes(symbol: str, decision: date, episodes: list[IssuerEpisode],
                            amounts: tuple[tuple[date, int], ...], *, decision_at: datetime | None = None,
                            allow_retrospective: bool = False) -> UniverseCandidate | None:
    """無法唯一判定歷史身分時不建立候選股票。"""
    episode = qualify_identity(symbol, decision, episodes, decision_at=decision_at,
                               allow_retrospective=allow_retrospective)
    if episode is None:
        return None
    return UniverseCandidate(symbol, episode.listing, episode.termination, episode.evidence_id, amounts)


def select_universe(candidates: list[UniverseCandidate], decision: date, *,
                    trading_calendar: tuple[date, ...], window: int = 60, limit: int = 300,
                    require_verified_tradability: bool = True) -> list[str]:
    """依截至決策日完整窗口的成交金額排名，同分依代號排序。"""
    return diagnose_universe(candidates, decision, trading_calendar=trading_calendar, window=window,
                             limit=limit, require_verified_tradability=require_verified_tradability)['selected']


def diagnose_universe(candidates: list[UniverseCandidate], decision: date, *,
                      trading_calendar: tuple[date, ...], window: int = 60, limit: int = 300,
                      require_verified_tradability: bool = True) -> dict:
    """回傳同一候選集合的入選結果及逐股排除原因；不證明來源與母體完整。"""
    if window <= 0 or limit <= 0:
        raise ValueError("invalid universe parameters")
    if any(a >= b for a, b in zip(trading_calendar, trading_calendar[1:])):
        raise ValueError("invalid trading calendar")
    days = [day for day in trading_calendar if day <= decision]
    if len(days) < window or days[-1] != decision:
        raise ValueError("incomplete calendar")
    required = days[-window:]
    symbols = [candidate.symbol for candidate in candidates]
    if len(set(symbols)) != len(symbols):
        raise ValueError("duplicate symbol")
    policy = HistoricalUniversePolicy(minimum_history_trading_days=window)
    ranked = []
    excluded = {}
    for candidate in candidates:
        if not candidate.symbol.strip() or not candidate.identity_evidence.strip():
            excluded[candidate.symbol] = 'identity_missing'
            continue
        if candidate.tradability not in ("tradable", "suspended", "unknown"):
            raise ValueError("invalid tradability state")
        if candidate.tradability == "suspended" or (require_verified_tradability and candidate.tradability != "tradable"):
            excluded[candidate.symbol] = 'suspended' if candidate.tradability == 'suspended' else 'tradability_unknown'
            continue
        if candidate.delisting_date is not None and decision >= candidate.delisting_date:
            excluded[candidate.symbol] = 'delisted'
            continue
        observed = [(day, amount) for day, amount in candidate.amounts if day <= decision]
        if len({day for day, _ in observed}) != len(observed):
            raise ValueError("duplicate trading day")
        if not policy.is_eligible(decision_date=decision, listing_date=candidate.listing_date,
                                  delisting_date=candidate.delisting_date,
                                  observed_history_trading_days=len(observed)):
            excluded[candidate.symbol] = 'listing_or_history_ineligible'
            continue
        values = sorted(observed)[-window:]
        if [day for day, _ in values] != required:
            excluded[candidate.symbol] = 'incomplete_window'
            continue
        if any(isinstance(v, bool) or not isinstance(v, int) or v <= 0 for _, v in values):
            excluded[candidate.symbol] = 'invalid_amount'
            continue
        ranked.append((sum(value for _, value in values), candidate.symbol))
    ordered = sorted(ranked, key=lambda row: (-row[0], row[1]))
    selected = [symbol for _, symbol in ordered[:limit]]
    for _, symbol in ordered[limit:]:
        excluded[symbol] = 'outside_liquidity_limit'
    return {'selected': selected, 'excluded': excluded, 'candidate_count': len(candidates),
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}
