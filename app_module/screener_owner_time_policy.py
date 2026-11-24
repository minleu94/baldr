"""Owner 核准的 T+1 研究時間口徑；不宣稱來源歷史發布時間已核驗。"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from dataclasses import dataclass, field
from typing import Any, Protocol
from zoneinfo import ZoneInfo


class TradingDayCheck(Protocol):
    def __call__(self, day: date) -> bool | None: ...


_OWNER_CUTOFF_ISSUER = object()


@dataclass(frozen=True, slots=True)
class OwnerApprovedResearchCutoff:
    """由本次官方日曆核對發行的研究時間，非歷史 PIT 實證。"""

    source_date: date
    decision_at: datetime
    _issuer: object = field(repr=False, compare=False)
    _issued_values: tuple[date, datetime] = field(repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._issuer is not _OWNER_CUTOFF_ISSUER or self._issued_values != (self.source_date, self.decision_at):
            raise ValueError("owner_t_plus_one_cutoff_not_calendar_issued")


def owner_t_plus_one_cutoff(
    data_date: date, *, is_trading_day: TradingDayCheck, observed_at: datetime,
) -> datetime:
    """回傳下一已確認交易日 09:00；未知日曆或尚未到時均拒絕。"""
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("owner_t_plus_one_observation_clock_naive")
    source_day = is_trading_day(data_date)
    if source_day is not True and source_day is not False:
        raise ValueError("owner_t_plus_one_calendar_unknown")
    if source_day is not True:
        raise ValueError("owner_t_plus_one_source_not_trading_day")
    for offset in range(1, 32):
        candidate = data_date + timedelta(days=offset)
        state = is_trading_day(candidate)
        if state is not True and state is not False:
            raise ValueError("owner_t_plus_one_calendar_unknown")
        if state is True:
            cutoff = datetime.combine(candidate, time(9, 0), tzinfo=ZoneInfo("Asia/Taipei"))
            if observed_at < cutoff:
                raise ValueError("owner_t_plus_one_not_yet_available")
            return cutoff
    raise ValueError("owner_t_plus_one_calendar_exhausted")


def owner_t_plus_one_calendar_cutoff(
    data_date: date, *, calendar: Any, observed_at: datetime,
) -> datetime:
    """以正式日曆核下一交易日；離線未知時才允許來源自行線上查證。"""
    for allow_online in (False, True):
        try:
            with calendar.read_operation(allow_online_probe=allow_online) as operation:
                def check(day: date) -> bool | None:
                    state, _reason = operation.is_official_trading_day(day)
                    return state  # type: ignore[no-any-return]
                return owner_t_plus_one_cutoff(data_date, is_trading_day=check, observed_at=observed_at)
        except ValueError as exc:
            if allow_online or str(exc) != "owner_t_plus_one_calendar_unknown":
                raise
    raise ValueError("owner_t_plus_one_calendar_unknown")


def approve_owner_t_plus_one_cutoff(
    data_date: date, *, calendar: Any, observed_at: datetime,
) -> OwnerApprovedResearchCutoff:
    cutoff = owner_t_plus_one_calendar_cutoff(data_date, calendar=calendar, observed_at=observed_at)
    return OwnerApprovedResearchCutoff(data_date, cutoff, _OWNER_CUTOFF_ISSUER, (data_date, cutoff))
