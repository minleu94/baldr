"""F17 查詢共用的拒絕碼、狀態與受限 mapping。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import NoReturn, cast
from app_module.daily_market_technical_official_disposition_query_v1 import ConditionTruth


_TRUTH_VALUES: tuple[ConditionTruth, ...] = (
    "match", "no_match", "unknown", "not_evaluated", "not_applicable",
)
_RULE_STATE_VALUES = ("match", "no_match", "unknown")
_MARKET_STATE_VALUES = ("assigned_twse", "assigned_tpex", "unknown")
_DISPOSAL_STATE_VALUES = (
    "reported_upcoming", "reported_active", "reported_elapsed_only", "unknown",
)


class DailyMarketTechnicalOfficialDispositionQueryReaderV1Error(ValueError):
    """F17 full-N 唯讀 join 的穩定拒絕碼。"""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class DailyMarketTechnicalOfficialDispositionQueryReaderV1Cancelled(
    DailyMarketTechnicalOfficialDispositionQueryReaderV1Error
):
    """查詢或頁面回讀被取消。"""


# Keep serialized exceptions readable by the pre-extraction module.
DailyMarketTechnicalOfficialDispositionQueryReaderV1Error.__module__ = "app_module.daily_market_technical_official_disposition_query_reader_v1"
DailyMarketTechnicalOfficialDispositionQueryReaderV1Cancelled.__module__ = "app_module.daily_market_technical_official_disposition_query_reader_v1"

def _fail(code: str) -> NoReturn:
    raise DailyMarketTechnicalOfficialDispositionQueryReaderV1Error(
        f"technical_official_query_reader_v1_{code}"
    )


def _mapping(value: object, code: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping) or any(not isinstance(key, str) for key in value):
        _fail(code)
    return cast(Mapping[str, object], value)
