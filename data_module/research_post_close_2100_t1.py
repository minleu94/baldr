"""G6→G9→Bank 隔離研究通道的明確時間與來源政策。"""
from __future__ import annotations

from datetime import date, datetime, time
import re
from typing import Any, Mapping
from zoneinfo import ZoneInfo


SOURCE_POLICY = "research_post_close_2100_t1"
TAIPEI = ZoneInfo("Asia/Taipei")
CUTOFF_TIME = time(21, 0)

APPROVED_REVISION_DATES = {
    "market_revision": "2026-09-23",
    "daily_price_repair_receipt": "2026-05-20",
    "excluded_daily_price_revision": "2026-05-20",
}

BANK_WARNINGS = (
    "technical_source_not_fully_verified",
    "corporate_action_adjustment_not_fully_verified",
    "gross_return_no_cost_is_not_formal_net_return",
)


def cutoff_at(day: date) -> datetime:
    """Return the fixed 21:00 Asia/Taipei cutoff for one local decision date."""
    if type(day) is not date:
        raise TypeError("decision date must be a date")
    return datetime.combine(day, CUTOFF_TIME, tzinfo=TAIPEI)


def policy_fields(source_policy: str | None, *, decision_date: date | None = None) -> dict[str, Any]:
    """Build explicit research-only capability flags; the default path is untouched."""
    if source_policy is None:
        return {}
    if source_policy != SOURCE_POLICY:
        raise ValueError(f"unsupported research source policy: {source_policy}")
    fields: dict[str, Any] = {
        "source_policy": SOURCE_POLICY,
        "formal_pit": False,
        "promotion_eligible": False,
    }
    if decision_date is not None:
        fields["decision_cutoff_at"] = cutoff_at(decision_date).isoformat()
    return fields


def require_after_cutoff(observed_at: datetime, decision_date: date) -> datetime:
    """Validate a same-day aware observation and return its fixed cutoff."""
    if not isinstance(observed_at, datetime) or observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("research observation clock must include a timezone")
    local = observed_at.astimezone(TAIPEI)
    if local.date() != decision_date:
        raise ValueError("research observation date differs from Taipei decision date")
    cutoff = cutoff_at(decision_date)
    if local < cutoff:
        raise ValueError("research_post_close_2100_t1 cutoff has not been reached")
    return cutoff


def validate_approved_revision_scope(summary: Mapping[str, Any]) -> tuple[dict[str, str], ...]:
    """Allow only the two Owner-approved, custody-verified historical revisions.

    This validates the already collected revision summary. It does not change
    the formal source-revision gate, and it never supplies historical
    ``available_at`` values.
    """
    if summary.get("current_restated_research") is not True:
        raise ValueError("current-restated revision evidence is required")
    if summary.get("formal_historical_PIT") is not False:
        raise ValueError("formal historical PIT must remain ineligible")
    evidence_sha = summary.get("source_revision_evidence_sha256")
    if type(evidence_sha) is not str or re.fullmatch(r"sha256:[0-9a-f]{64}", evidence_sha) is None:
        raise ValueError("validated source-revision evidence SHA is missing")
    raw_states = summary.get("validated_revision_states")
    if not isinstance(raw_states, list) or not raw_states:
        raise ValueError("validated source-revision states are missing")

    approved: list[dict[str, str]] = []
    seen_market = False
    seen_stock = False
    for row in raw_states:
        if not isinstance(row, Mapping):
            raise ValueError("validated source-revision state is malformed")
        namespace = row.get("namespace")
        state = row.get("state")
        source_start = row.get("source_start_date")
        source_end = row.get("source_end_date")
        if state == "pending":
            raise ValueError("pending source revision cannot enter isolated research")
        if state != "applied":
            continue
        if namespace == "market_revision" and source_end == "2026-09-23":
            seen_market = True
            approved.append({
                "namespace": "market_revision",
                "source_start_date": str(source_start or ""),
                "source_end_date": "2026-09-23",
            })
            continue
        if namespace in {"daily_price_repair_receipt", "excluded_daily_price_revision"} and source_start == "2026-05-20":
            seen_stock = True
            approved.append({
                "namespace": str(namespace),
                "source_start_date": "2026-05-20",
                "source_end_date": str(source_end or "2026-05-20"),
            })
            continue
        raise ValueError("source-revision state is outside the approved research scope")
    if not seen_market or not seen_stock:
        raise ValueError("both approved market and individual-stock revision receipts are required")
    return tuple(sorted(approved, key=lambda item: (item["namespace"], item["source_start_date"])))


def validate_terminal_binding(
    terminal: Mapping[str, Any],
    *,
    raw_run_id: str,
    source_date: str,
    decision_date: date,
) -> Mapping[str, Any]:
    """Require an immutable G6 terminal for this exact isolated research run."""
    if (
        terminal.get("schema_version") != "current-stock-research-cycle-terminal.v1"
        or terminal.get("status") != "completed"
        or terminal.get("source_policy") != SOURCE_POLICY
        or terminal.get("formal_pit") is not False
        or terminal.get("promotion_eligible") is not False
        or terminal.get("raw_run_id") != raw_run_id
        or terminal.get("cycle_id") != raw_run_id
        or terminal.get("source_date") != source_date
        or terminal.get("decision_cutoff_at") != cutoff_at(decision_date).isoformat()
    ):
        raise ValueError("G6 terminal does not match the isolated research policy and exact run")
    started_at = terminal.get("started_at")
    if type(started_at) is not str:
        raise ValueError("G6 terminal start clock is missing")
    try:
        require_after_cutoff(datetime.fromisoformat(started_at.replace("Z", "+00:00")), decision_date)
    except (TypeError, ValueError) as exc:
        raise ValueError("G6 terminal did not start after the 21:00 Taipei cutoff") from exc
    pins = terminal.get("same_run_pins")
    if not isinstance(pins, Mapping):
        raise ValueError("G6 terminal same-run pins are missing")
    required_sha = (
        "source_revision_evidence_sha256",
        "revision_dependency_bundle_sha256",
        "revision_namespace_bundle_sha256",
    )
    for field in required_sha:
        value = pins.get(field)
        if type(value) is not str or re.fullmatch(r"sha256:[0-9a-f]{64}", value) is None:
            raise ValueError(f"G6 terminal custody pin is missing: {field}")
    if pins.get("historical_decision_time_available_verified") is not False:
        raise ValueError("G6 terminal must not claim historical availability verification")
    approved = pins.get("approved_revision_states")
    if not isinstance(approved, list) or not approved:
        raise ValueError("G6 terminal approved revision states are missing")
    market_ok = any(
        isinstance(item, Mapping)
        and item.get("namespace") == "market_revision"
        and item.get("source_end_date") == APPROVED_REVISION_DATES["market_revision"]
        for item in approved
    )
    stock_ok = any(
        isinstance(item, Mapping)
        and item.get("namespace") in {
            "daily_price_repair_receipt",
            "excluded_daily_price_revision",
        }
        and item.get("source_start_date") == "2026-05-20"
        for item in approved
    )
    if not market_ok or not stock_ok:
        raise ValueError("G6 terminal does not retain both Owner-approved revision receipts")
    return pins


__all__ = [
    "APPROVED_REVISION_DATES",
    "BANK_WARNINGS",
    "CUTOFF_TIME",
    "SOURCE_POLICY",
    "TAIPEI",
    "cutoff_at",
    "policy_fields",
    "require_after_cutoff",
    "validate_approved_revision_scope",
    "validate_terminal_binding",
]
