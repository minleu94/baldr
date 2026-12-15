"""逐筆比對歷史與近期來源，保留未能證明的時間及版本缺口。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

TAIPEI = timezone(timedelta(hours=8))


@dataclass(frozen=True)
class SourceObservation:
    symbol: str
    event_day: str
    value: int
    source_version: str
    available_at: datetime | None
    evidence_id: str | None


def reconcile(observations: list[SourceObservation], decision_at: datetime) -> tuple[int | None, str]:
    """僅在有效來源一致且已可得時回傳數值，保留來源衝突。"""
    if decision_at.tzinfo is None or decision_at.utcoffset() is None:
        raise ValueError("decision clock must be timezone aware")
    if not observations:
        return None, "missing"
    if len({(row.symbol, row.event_day) for row in observations}) != 1:
        raise ValueError("mixed observation keys")
    event_day = date.fromisoformat(observations[0].event_day)
    eligible = []
    for row in observations:
        if isinstance(row.value, bool) or not isinstance(row.value, int):
            raise ValueError("value must be integer")
        if not row.source_version.strip() or not row.evidence_id or not row.evidence_id.strip():
            continue
        if row.available_at is None or row.available_at.tzinfo is None or row.available_at.utcoffset() is None:
            continue
        if (event_day > decision_at.astimezone(TAIPEI).date()
                or row.available_at.astimezone(TAIPEI).date() < event_day):
            continue
        if row.available_at <= decision_at:
            eligible.append(row)
    if not eligible:
        return None, "availability_unproven"
    values = {row.value for row in eligible}
    if len(values) != 1:
        return None, "source_conflict"
    return values.pop(), "observed"
