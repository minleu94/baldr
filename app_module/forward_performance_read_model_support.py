from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

from app_module.evidence_event_dtos import EvidenceEvent, normalize_data_quality, normalize_event_type


INDUSTRY_EXCESS_NOT_APPLICABLE_TOKEN = "industry_excess_not_applicable_etf"

# 僅收錄經官方來源或既定研究原件驗證的 ETF 代號與名稱對應。
# 嚴禁以 00xx 前綴推測商品身分；普通股或未驗證標的缺產業基準時仍須保留警告。
VERIFIED_ETF_SECURITY_IDENTITIES: dict[str, frozenset[str]] = {
    "0050": frozenset({"元大台灣50"}),
    "0052": frozenset({"富邦科技"}),
    "0053": frozenset({"元大電子", "元大科技市值"}),
    "0055": frozenset({"元大MSCI金融"}),
    "0061": frozenset({"元大寶滬深"}),
}


def is_verified_etf_event(event: EvidenceEvent, outcome: Any | None = None) -> bool:
    """判定事件是否具備可驗證的 ETF 商品身分（非單一產業個股）。"""

    event_meta = event.metadata if isinstance(event.metadata, dict) else {}
    outcome_meta = (
        outcome.metadata
        if outcome is not None and isinstance(getattr(outcome, "metadata", None), dict)
        else {}
    )
    if (
        str(outcome_meta.get("instrument_type") or "").strip().lower() == "etf"
        and outcome_meta.get("industry_excess_status") == "not_applicable"
    ):
        return True
    if (
        str(event_meta.get("instrument_type") or "").strip().lower() == "etf"
        and bool(event_meta.get("instrument_identity_verified"))
    ):
        return True
    symbol = str(event.symbol or "").strip()
    verified_names = VERIFIED_ETF_SECURITY_IDENTITIES.get(symbol)
    if not verified_names:
        return False
    stock_name = str(event_meta.get("stock_name") or "").strip()
    return stock_name in verified_names


def filtered_events(repository: Any, filters: Any) -> list[EvidenceEvent]:
    events = repository.list_events(
        symbol=filters.symbol,
        event_type=filters.event_type,
        start_date=filters.start_date,
        end_date=filters.end_date,
    )
    return [
        event
        for event in events
        if matches(event.event_family, filters.event_family)
        and matches(event.source_type, filters.source_type)
        and matches(event.regime, filters.regime)
        and matches(event.sector, filters.sector)
        and matches(event.profile_id, filters.profile_id)
        and matches(event.strategy_version_id, filters.strategy_version_id)
    ]


def group_outcome_rows(
    events: Iterable[EvidenceEvent],
    outcomes: Iterable[Any],
    *,
    group_by: str,
) -> dict[tuple[str, int], list[tuple[EvidenceEvent, Any]]]:
    event_by_id = {event.event_id: event for event in events}
    grouped: dict[tuple[str, int], list[tuple[EvidenceEvent, Any]]] = defaultdict(list)
    for outcome in outcomes:
        event = event_by_id.get(outcome.event_id)
        if event is not None:
            grouped[(group_key(event, group_by), outcome.window_days)].append((event, outcome))
    return grouped


def group_key(event: EvidenceEvent, group_by: str) -> str:
    if group_by == "event_type":
        return normalize_event_type(event.event_type).value
    if group_by == "data_quality":
        return normalize_data_quality(event.data_quality).value
    if group_by == "score_percentile_bucket":
        return score_percentile_bucket(event.score_percentile_bp)
    value = getattr(event, group_by)
    return str(value) if value not in (None, "") else "missing"


def matches(actual: Any, expected: str | None) -> bool:
    return expected is None or str(actual) == expected


def score_percentile_bucket(value: int | None) -> str:
    if value is None:
        return "missing"
    parsed = int(value)
    if parsed <= 2000:
        return "0-2000"
    if parsed <= 4000:
        return "2001-4000"
    if parsed <= 6000:
        return "4001-6000"
    if parsed <= 8000:
        return "6001-8000"
    return "8001-10000"
