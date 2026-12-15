"""將身分候選資料轉為保守的研究母體資格。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

TAIPEI = timezone(timedelta(hours=8))


@dataclass(frozen=True)
class IssuerEpisode:
    symbol: str
    listing: date
    termination: date | None
    evidence_id: str
    coverage_through: date | None = None
    available_at: datetime | None = None


def qualify_identity(symbol: str, decision: date, episodes: list[IssuerEpisode], *,
                     decision_at: datetime | None = None, allow_retrospective: bool = False) -> IssuerEpisode | None:
    """只接受單一有證據且涵蓋決策日的發行人期間。"""
    matches = []
    if decision_at is not None and (decision_at.utcoffset() is None or decision_at.astimezone(TAIPEI).date() != decision):
        raise ValueError("invalid decision clock")
    for episode in episodes:
        if episode.symbol != symbol:
            continue
        if not episode.evidence_id.strip() or (episode.termination is not None and episode.termination < episode.listing):
            return None
        if not allow_retrospective:
            if episode.available_at is None or episode.available_at.utcoffset() is None:
                continue
            local = episode.available_at.astimezone(TAIPEI)
            if decision_at is None:
                if local.date() >= decision:
                    continue
            elif episode.available_at > decision_at:
                continue
        if (episode.listing <= decision and (episode.termination is None or decision < episode.termination)
                and (episode.coverage_through is None or decision <= episode.coverage_through)):
            matches.append(episode)
    return matches[0] if len(matches) == 1 else None
