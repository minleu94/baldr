from __future__ import annotations

from dataclasses import dataclass, field
from copy import deepcopy
from datetime import date, datetime
from enum import Enum
from typing import Any

from app_module.decision_desk_dto_support import _normalize_warnings
from app_module.market_data_visibility_dtos import MarketDataVisibilitySummary


class DecisionDeskQuality(str, Enum):
    OBSERVED = "observed"
    ESTIMATED = "estimated"
    DEGRADED = "degraded"
    MISSING = "missing"


def _as_dict(value: Any) -> Any:
    if isinstance(value, (DecisionDeskQuality,)):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if value.__class__.__module__.startswith("numpy") and hasattr(value, "item"):
        return _as_dict(value.item())
    if isinstance(value, (tuple, list)):
        return [_as_dict(item) for item in value]
    if isinstance(value, dict):
        return {key: _as_dict(item) for key, item in value.items()}
    return value


@dataclass(frozen=True)
class DecisionDeskSectionStatus:
    as_of_date: date | None
    quality: DecisionDeskQuality
    warnings: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.quality is None:
            raise ValueError("quality must not be None")
        object.__setattr__(self, "warnings", _normalize_warnings(self.warnings))

    def to_dict(self) -> dict[str, Any]:
        return {
            "as_of_date": self.as_of_date.isoformat() if self.as_of_date else None,
            "quality": self.quality.value,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class MarketRegimeSummary:
    as_of_date: date | None
    quality: DecisionDeskQuality
    warnings: tuple[str, ...]
    regime_label: str | None = None
    regime_score: int | None = None
    regime_confidence: int | None = None
    meta: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "warnings", _normalize_warnings(self.warnings))

    def to_dict(self) -> dict[str, Any]:
        return {
            "as_of_date": self.as_of_date.isoformat() if self.as_of_date else None,
            "quality": self.quality.value,
            "warnings": list(self.warnings),
            "regime_label": self.regime_label,
            "regime_score": self.regime_score,
            "regime_confidence": self.regime_confidence,
            "meta": _as_dict(self.meta) if self.meta is not None else None,
        }


@dataclass(frozen=True)
class MarketBreadthSummary:
    as_of_date: date | None
    quality: DecisionDeskQuality
    warnings: tuple[str, ...]
    breadth_ratio_bp: int | None = None
    advancing: int | None = None
    declining: int | None = None
    unchanged: int | None = None
    meta: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "warnings", _normalize_warnings(self.warnings))

    def to_dict(self) -> dict[str, Any]:
        return {
            "as_of_date": self.as_of_date.isoformat() if self.as_of_date else None,
            "quality": self.quality.value,
            "warnings": list(self.warnings),
            "breadth_ratio_bp": self.breadth_ratio_bp,
            "advancing": self.advancing,
            "declining": self.declining,
            "unchanged": self.unchanged,
            "meta": _as_dict(self.meta) if self.meta is not None else None,
        }


@dataclass(frozen=True)
class IndustryRepresentativeStock:
    """產業強弱摘要中的代表股；只攜帶可追溯的觀測結果。"""

    stock_code: str
    stock_name: str
    industry_name: str
    return_5d_bp: int | None = None
    return_20d_bp: int | None = None
    excess_5d_bp: int | None = None
    excess_20d_bp: int | None = None
    quality: DecisionDeskQuality = DecisionDeskQuality.OBSERVED
    warnings: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for field_name in ("stock_code", "stock_name", "industry_name"):
            object.__setattr__(self, field_name, str(getattr(self, field_name) or "").strip())
        for field_name in ("return_5d_bp", "return_20d_bp", "excess_5d_bp", "excess_20d_bp"):
            raw = getattr(self, field_name)
            object.__setattr__(self, field_name, None if raw is None else int(raw))
        if self.quality is None:
            raise ValueError("quality must not be None")
        object.__setattr__(self, "warnings", _normalize_warnings(self.warnings))

    def to_dict(self) -> dict[str, Any]:
        return {
            "stock_code": self.stock_code,
            "stock_name": self.stock_name,
            "industry_name": self.industry_name,
            "return_5d_bp": self.return_5d_bp,
            "return_20d_bp": self.return_20d_bp,
            "excess_5d_bp": self.excess_5d_bp,
            "excess_20d_bp": self.excess_20d_bp,
            "quality": self.quality.value,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class IndustryStrengthRow:
    """同層級產業的可比強弱列。"""

    industry_name: str
    index_name: str
    industry_level: str
    market_scope: str = "twse"
    index_close: str | None = None
    return_5d_bp: int | None = None
    return_20d_bp: int | None = None
    market_return_5d_bp: int | None = None
    market_return_20d_bp: int | None = None
    excess_5d_bp: int | None = None
    excess_20d_bp: int | None = None
    rank_5d: int | None = None
    rank_20d: int | None = None
    constituent_count: int = 0
    eligible_stock_count_5d: int = 0
    eligible_stock_count_20d: int = 0
    coverage_5d_bp: int | None = None
    coverage_20d_bp: int | None = None
    quality: DecisionDeskQuality = DecisionDeskQuality.OBSERVED
    warnings: tuple[str, ...] = ()
    representative_stocks: tuple[IndustryRepresentativeStock, ...] = ()

    def __post_init__(self) -> None:
        for field_name in ("industry_name", "index_name", "industry_level", "market_scope"):
            object.__setattr__(self, field_name, str(getattr(self, field_name) or "").strip())
        for field_name in (
            "return_5d_bp",
            "return_20d_bp",
            "market_return_5d_bp",
            "market_return_20d_bp",
            "excess_5d_bp",
            "excess_20d_bp",
            "rank_5d",
            "rank_20d",
            "coverage_5d_bp",
            "coverage_20d_bp",
        ):
            raw = getattr(self, field_name)
            object.__setattr__(self, field_name, None if raw is None else int(raw))
        for field_name in (
            "constituent_count",
            "eligible_stock_count_5d",
            "eligible_stock_count_20d",
        ):
            object.__setattr__(self, field_name, max(0, int(getattr(self, field_name))))
        if self.quality is None:
            raise ValueError("quality must not be None")
        object.__setattr__(self, "warnings", _normalize_warnings(self.warnings))
        object.__setattr__(self, "representative_stocks", tuple(self.representative_stocks))

    def to_dict(self) -> dict[str, Any]:
        return {
            "industry_name": self.industry_name,
            "index_name": self.index_name,
            "industry_level": self.industry_level,
            "market_scope": self.market_scope,
            "index_close": self.index_close,
            "return_5d_bp": self.return_5d_bp,
            "return_20d_bp": self.return_20d_bp,
            "market_return_5d_bp": self.market_return_5d_bp,
            "market_return_20d_bp": self.market_return_20d_bp,
            "excess_5d_bp": self.excess_5d_bp,
            "excess_20d_bp": self.excess_20d_bp,
            "rank_5d": self.rank_5d,
            "rank_20d": self.rank_20d,
            "constituent_count": self.constituent_count,
            "eligible_stock_count_5d": self.eligible_stock_count_5d,
            "eligible_stock_count_20d": self.eligible_stock_count_20d,
            "coverage_5d_bp": self.coverage_5d_bp,
            "coverage_20d_bp": self.coverage_20d_bp,
            "quality": self.quality.value,
            "warnings": list(self.warnings),
            "representative_stocks": [item.to_dict() for item in self.representative_stocks],
        }


@dataclass(frozen=True)
class IndustryStrengthSummary:
    """可比產業強弱的完整來源、日期、映射與覆蓋率摘要。"""

    as_of_date: date | None
    quality: DecisionDeskQuality
    warnings: tuple[str, ...]
    windows: tuple[int, ...] = (5, 20)
    source_id: str = "industry_strength_service"
    source_version: str = "industry-strength.current-research.v1"
    mapping_source_id: str = "meta_data.companies.csv"
    mapping_version: str = "tw-industry-explicit-map.v1"
    mapping_observed_date: date | None = None
    mapping_available_at: str | None = None
    mapping_effective_from: date | None = None
    historical_pit_eligible: bool = False
    benchmark_name: str | None = "TAIEX"
    benchmark_source_id: str = "sqlite.market_indices"
    benchmark_observed_date: date | None = None
    benchmark_available_at: str | None = None
    rows: tuple[IndustryStrengthRow, ...] = ()
    unmapped_industry_categories: tuple[str, ...] = ()
    unmapped_index_names: tuple[str, ...] = ()
    duplicate_membership_codes: tuple[str, ...] = ()
    ambiguous_membership_codes: tuple[str, ...] = ()
    coverage: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.quality is None:
            raise ValueError("quality must not be None")
        object.__setattr__(self, "warnings", _normalize_warnings(self.warnings))
        object.__setattr__(self, "windows", tuple(int(item) for item in self.windows))
        object.__setattr__(self, "source_id", str(self.source_id))
        object.__setattr__(self, "source_version", str(self.source_version))
        object.__setattr__(self, "mapping_source_id", str(self.mapping_source_id))
        object.__setattr__(self, "mapping_version", str(self.mapping_version))
        object.__setattr__(self, "historical_pit_eligible", bool(self.historical_pit_eligible))
        object.__setattr__(self, "rows", tuple(self.rows))
        for field_name in (
            "unmapped_industry_categories",
            "unmapped_index_names",
            "duplicate_membership_codes",
            "ambiguous_membership_codes",
        ):
            object.__setattr__(self, field_name, tuple(str(item) for item in getattr(self, field_name)))
        object.__setattr__(self, "coverage", dict(self.coverage))

    def to_dict(self) -> dict[str, Any]:
        return {
            "as_of_date": self.as_of_date.isoformat() if self.as_of_date else None,
            "quality": self.quality.value,
            "warnings": list(self.warnings),
            "windows": list(self.windows),
            "source_id": self.source_id,
            "source_version": self.source_version,
            "mapping_source_id": self.mapping_source_id,
            "mapping_version": self.mapping_version,
            "mapping_observed_date": self.mapping_observed_date.isoformat() if self.mapping_observed_date else None,
            "mapping_available_at": self.mapping_available_at,
            "mapping_effective_from": self.mapping_effective_from.isoformat() if self.mapping_effective_from else None,
            "historical_pit_eligible": self.historical_pit_eligible,
            "benchmark_name": self.benchmark_name,
            "benchmark_source_id": self.benchmark_source_id,
            "benchmark_observed_date": self.benchmark_observed_date.isoformat() if self.benchmark_observed_date else None,
            "benchmark_available_at": self.benchmark_available_at,
            "rows": [item.to_dict() for item in self.rows],
            "unmapped_industry_categories": list(self.unmapped_industry_categories),
            "unmapped_index_names": list(self.unmapped_index_names),
            "duplicate_membership_codes": list(self.duplicate_membership_codes),
            "ambiguous_membership_codes": list(self.ambiguous_membership_codes),
            "coverage": _as_dict(self.coverage),
        }


@dataclass(frozen=True)
class SectorRotationSummary:
    as_of_date: date | None
    quality: DecisionDeskQuality
    warnings: tuple[str, ...]
    leading_sector: str | None = None
    trailing_sector: str | None = None
    rotation_intensity_bp: int | None = None
    meta: dict[str, Any] | None = None
    industry_strength: IndustryStrengthSummary | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "warnings", _normalize_warnings(self.warnings))

    def to_dict(self) -> dict[str, Any]:
        return {
            "as_of_date": self.as_of_date.isoformat() if self.as_of_date else None,
            "quality": self.quality.value,
            "warnings": list(self.warnings),
            "leading_sector": self.leading_sector,
            "trailing_sector": self.trailing_sector,
            "rotation_intensity_bp": self.rotation_intensity_bp,
            "meta": _as_dict(self.meta) if self.meta is not None else None,
            "industry_strength": self.industry_strength.to_dict() if self.industry_strength is not None else None,
        }


@dataclass(frozen=True)
class RelativeStrengthLiquiditySummary:
    as_of_date: date | None
    quality: DecisionDeskQuality
    warnings: tuple[str, ...]
    top_strength_codes: tuple[str, ...] = ()
    weak_strength_codes: tuple[str, ...] = ()
    low_liquidity_codes: tuple[str, ...] = ()
    meta: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "warnings", _normalize_warnings(self.warnings))
        object.__setattr__(self, "top_strength_codes", tuple(str(code) for code in self.top_strength_codes))
        object.__setattr__(self, "weak_strength_codes", tuple(str(code) for code in self.weak_strength_codes))
        object.__setattr__(self, "low_liquidity_codes", tuple(str(code) for code in self.low_liquidity_codes))

    def to_dict(self) -> dict[str, Any]:
        return {
            "as_of_date": self.as_of_date.isoformat() if self.as_of_date else None,
            "quality": self.quality.value,
            "warnings": list(self.warnings),
            "top_strength_codes": list(self.top_strength_codes),
            "weak_strength_codes": list(self.weak_strength_codes),
            "low_liquidity_codes": list(self.low_liquidity_codes),
            "meta": _as_dict(self.meta) if self.meta is not None else None,
        }


@dataclass(frozen=True)
class WatchlistTriggerSummary:
    as_of_date: date | None
    quality: DecisionDeskQuality
    warnings: tuple[str, ...]
    trigger_count: int | None = None
    triggered_codes: tuple[str, ...] = ()
    top_signal: str | None = None
    meta: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "warnings", _normalize_warnings(self.warnings))
        object.__setattr__(self, "triggered_codes", tuple(str(code) for code in self.triggered_codes))

    def to_dict(self) -> dict[str, Any]:
        return {
            "as_of_date": self.as_of_date.isoformat() if self.as_of_date else None,
            "quality": self.quality.value,
            "warnings": list(self.warnings),
            "trigger_count": self.trigger_count,
            "triggered_codes": list(self.triggered_codes),
            "top_signal": self.top_signal,
            **({"meta": _as_dict(self.meta)} if self.meta is not None else {}),
        }


@dataclass(frozen=True)
class PortfolioAlertAttribution:
    stock_code: str
    source_label: str
    condition_status: str
    chip_risk_level: str
    severity: int
    reasons: tuple[str, ...] = ()
    data_quality_flags: tuple[str, ...] = ()
    chip_observed_event_count: int = 0
    chip_estimated_event_count: int = 0
    chip_unavailable_event_count: int = 0
    required_human_fields: tuple[str, ...] = ()
    user_position_verified: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "stock_code", str(self.stock_code))
        object.__setattr__(self, "source_label", str(self.source_label))
        object.__setattr__(self, "condition_status", str(self.condition_status))
        object.__setattr__(self, "chip_risk_level", str(self.chip_risk_level))
        object.__setattr__(self, "severity", int(self.severity))
        object.__setattr__(self, "reasons", tuple(str(item) for item in self.reasons))
        object.__setattr__(self, "data_quality_flags", tuple(str(item) for item in self.data_quality_flags))
        object.__setattr__(self, "chip_observed_event_count", max(0, int(self.chip_observed_event_count)))
        object.__setattr__(self, "chip_estimated_event_count", max(0, int(self.chip_estimated_event_count)))
        object.__setattr__(self, "chip_unavailable_event_count", max(0, int(self.chip_unavailable_event_count)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "stock_code": self.stock_code,
            "source_label": self.source_label,
            "condition_status": self.condition_status,
            "chip_risk_level": self.chip_risk_level,
            "severity": self.severity,
            "reasons": list(self.reasons),
            **({"required_human_fields": list(self.required_human_fields), "user_position_verified": True}
               if self.user_position_verified else {}),
            "data_quality_flags": list(self.data_quality_flags),
            "chip_observed_event_count": self.chip_observed_event_count,
            "chip_estimated_event_count": self.chip_estimated_event_count,
            "chip_unavailable_event_count": self.chip_unavailable_event_count,
        }


@dataclass(frozen=True)
class PortfolioAlertSummary:
    as_of_date: date | None
    quality: DecisionDeskQuality
    warnings: tuple[str, ...]
    alert_count: int | None = None
    alert_codes: tuple[str, ...] = ()
    alert_level: str | None = None
    attributions: tuple[PortfolioAlertAttribution, ...] = ()
    population_status: str = "unknown"

    def __post_init__(self) -> None:
        object.__setattr__(self, "warnings", _normalize_warnings(self.warnings))
        object.__setattr__(self, "alert_codes", tuple(str(code) for code in self.alert_codes))
        object.__setattr__(self, "attributions", tuple(self.attributions))
        population_status = str(self.population_status or "unknown").strip().lower()
        if population_status not in {"unknown", "has_positions", "no_positions"}:
            population_status = "unknown"
        object.__setattr__(self, "population_status", population_status)

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "as_of_date": self.as_of_date.isoformat() if self.as_of_date else None,
            "quality": self.quality.value,
            "warnings": list(self.warnings),
            "alert_count": self.alert_count,
            "alert_codes": list(self.alert_codes),
            "alert_level": self.alert_level,
            "attributions": [item.to_dict() for item in self.attributions],
        }
        # Preserve legacy snapshot payloads: an absent population marker stays
        # unknown and is never inferred from a zero alert count.
        if self.population_status != "unknown":
            payload["population_status"] = self.population_status
        return payload


@dataclass(frozen=True)
class DecisionDeskFundamentalDiagnostic:
    code: str
    factor_name: str
    stock_code: str
    message: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "code", str(self.code))
        object.__setattr__(self, "factor_name", str(self.factor_name))
        object.__setattr__(self, "stock_code", str(self.stock_code))
        object.__setattr__(self, "message", str(self.message))

    def to_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "factor_name": self.factor_name,
            "stock_code": self.stock_code,
            "message": self.message,
        }



@dataclass(frozen=True)
class DecisionDeskRiskPrompt:
    category: str
    severity: str
    source: str
    code: str | None
    title: str
    reason: str
    action_hint: str

    def __post_init__(self) -> None:
        allowed = {"info", "warning", "critical"}
        if self.severity not in allowed:
            raise ValueError(f"unsupported risk prompt severity: {self.severity}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "severity": self.severity,
            "source": self.source,
            "code": self.code,
            "title": self.title,
            "reason": self.reason,
            "action_hint": self.action_hint,
        }


@dataclass(frozen=True)
class DecisionDeskRiskPromptSummary:
    as_of_date: date | None
    quality: DecisionDeskQuality
    warnings: tuple[str, ...]
    prompts: tuple[DecisionDeskRiskPrompt, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "warnings", _normalize_warnings(self.warnings))
        object.__setattr__(self, "prompts", tuple(self.prompts))

    def to_dict(self) -> dict[str, Any]:
        return {
            "as_of_date": self.as_of_date.isoformat() if self.as_of_date else None,
            "quality": self.quality.value,
            "warnings": list(self.warnings),
            "prompts": [prompt.to_dict() for prompt in self.prompts],
        }


@dataclass(frozen=True)
class DecisionDeskActionSummary:
    action_level: str
    headline: str
    research_mode_note: str
    reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "action_level", str(self.action_level))
        object.__setattr__(self, "headline", str(self.headline))
        object.__setattr__(self, "research_mode_note", str(self.research_mode_note))
        object.__setattr__(self, "reasons", tuple(str(item) for item in self.reasons))
        object.__setattr__(self, "warnings", _normalize_warnings(self.warnings))

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_level": self.action_level,
            "headline": self.headline,
            "research_mode_note": self.research_mode_note,
            "reasons": list(self.reasons),
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class DecisionDeskSectorCard:
    sector_name: str
    role: str
    reason: str
    quality: DecisionDeskQuality
    target_tab: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "sector_name", str(self.sector_name))
        object.__setattr__(self, "role", str(self.role))
        object.__setattr__(self, "reason", str(self.reason))
        if self.quality is None:
            raise ValueError("quality must not be None")
        if self.target_tab is not None:
            object.__setattr__(self, "target_tab", str(self.target_tab))

    def to_dict(self) -> dict[str, Any]:
        return {
            "sector_name": self.sector_name,
            "role": self.role,
            "reason": self.reason,
            "quality": self.quality.value,
            "target_tab": self.target_tab,
        }


@dataclass(frozen=True)
class DecisionDeskSectorFocus:
    priority_sectors: tuple[DecisionDeskSectorCard, ...] = ()
    risk_sectors: tuple[DecisionDeskSectorCard, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "priority_sectors", tuple(self.priority_sectors))
        object.__setattr__(self, "risk_sectors", tuple(self.risk_sectors))

    def to_dict(self) -> dict[str, Any]:
        return {
            "priority_sectors": [item.to_dict() for item in self.priority_sectors],
            "risk_sectors": [item.to_dict() for item in self.risk_sectors],
        }


@dataclass(frozen=True)
class DecisionDeskStockCard:
    stock_code: str
    stock_name: str
    role: str
    reason: str
    source: str
    drilldown_target: str = "smart_money"
    quality: DecisionDeskQuality = DecisionDeskQuality.OBSERVED

    def __post_init__(self) -> None:
        object.__setattr__(self, "stock_code", str(self.stock_code))
        object.__setattr__(self, "stock_name", str(self.stock_name))
        object.__setattr__(self, "role", str(self.role))
        object.__setattr__(self, "reason", str(self.reason))
        object.__setattr__(self, "source", str(self.source))
        object.__setattr__(self, "drilldown_target", str(self.drilldown_target))
        if self.quality is None:
            raise ValueError("quality must not be None")

    def to_dict(self) -> dict[str, Any]:
        return {
            "stock_code": self.stock_code,
            "stock_name": self.stock_name,
            "role": self.role,
            "reason": self.reason,
            "source": self.source,
            "drilldown_target": self.drilldown_target,
            "quality": self.quality.value,
        }


@dataclass(frozen=True)
class DecisionDeskStockFocus:
    priority_stocks: tuple[DecisionDeskStockCard, ...] = ()
    risk_stocks: tuple[DecisionDeskStockCard, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "priority_stocks", tuple(self.priority_stocks))
        object.__setattr__(self, "risk_stocks", tuple(self.risk_stocks))

    def to_dict(self) -> dict[str, Any]:
        return {
            "priority_stocks": [item.to_dict() for item in self.priority_stocks],
            "risk_stocks": [item.to_dict() for item in self.risk_stocks],
        }


@dataclass(frozen=True)
class RecommendationDeskSummary:
    as_of_date: date | None
    quality: DecisionDeskQuality
    warnings: tuple[str, ...] = ()
    result_id: str = ""
    stock_codes: tuple[str, ...] = ()
    profile_id: str = ""
    context: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"as_of_date": self.as_of_date.isoformat() if self.as_of_date else None,
                "quality": self.quality.value, "warnings": list(self.warnings),
                "result_id": self.result_id, "stock_codes": list(self.stock_codes),
                "profile_id": self.profile_id, "context": deepcopy(self.context)}


@dataclass(frozen=True)
class DecisionDeskSnapshot:
    as_of_date: date
    generated_at: datetime
    schema_version: int
    overall_quality: DecisionDeskQuality
    market_regime: MarketRegimeSummary
    market_breadth: MarketBreadthSummary
    sector_rotation: SectorRotationSummary
    relative_strength_liquidity: RelativeStrengthLiquiditySummary
    watchlist_triggers: WatchlistTriggerSummary
    portfolio_alerts: PortfolioAlertSummary
    risk_prompts: DecisionDeskRiskPromptSummary
    action_summary: DecisionDeskActionSummary | None = None
    sector_focus: DecisionDeskSectorFocus | None = None
    stock_focus: DecisionDeskStockFocus | None = None
    market_data_visibility: MarketDataVisibilitySummary | None = None
    warnings: tuple[str, ...] = ()
    recommendations: RecommendationDeskSummary | None = None
    source_lineage: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.schema_version <= 0:
            raise ValueError("schema_version must be positive")
        if (
            self.market_regime is None
            or self.market_breadth is None
            or self.sector_rotation is None
            or self.relative_strength_liquidity is None
        ):
            raise ValueError("all decision sections must be provided")
        if self.watchlist_triggers is None or self.portfolio_alerts is None or self.risk_prompts is None:
            raise ValueError("all decision sections must be provided")
        if self.warnings is None:
            raise ValueError("warnings must not be None")
        object.__setattr__(self, "warnings", _normalize_warnings(self.warnings))

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "as_of_date": self.as_of_date.isoformat(),
            "generated_at": self.generated_at.isoformat(),
            "overall_quality": self.overall_quality.value,
            "warnings": list(self.warnings),
            "market_regime": self.market_regime.to_dict(),
            "market_breadth": self.market_breadth.to_dict(),
            "sector_rotation": self.sector_rotation.to_dict(),
            "relative_strength_liquidity": self.relative_strength_liquidity.to_dict(),
            "watchlist_triggers": self.watchlist_triggers.to_dict(),
            "portfolio_alerts": self.portfolio_alerts.to_dict(),
            "risk_prompts": self.risk_prompts.to_dict(),
            "action_summary": self.action_summary.to_dict() if self.action_summary is not None else None,
            "sector_focus": self.sector_focus.to_dict() if self.sector_focus is not None else None,
            "stock_focus": self.stock_focus.to_dict() if self.stock_focus is not None else None,
            "market_data_visibility": (
                self.market_data_visibility.to_dict()
                if self.market_data_visibility is not None
                else None
            ),
            "recommendations": self.recommendations.to_dict() if self.recommendations else None,
            "source_lineage": _as_dict(self.source_lineage),
        }


def decision_snapshot_headline(snapshot: DecisionDeskSnapshot) -> str:
    """Return a concise label derived only from fields in the saved snapshot."""

    action = snapshot.action_summary
    if action is not None and action.headline.strip():
        return action.headline.strip()

    regime = str(snapshot.market_regime.regime_label or "未知")
    breadth = snapshot.market_breadth
    advancing = breadth.advancing if breadth.advancing is not None else "未知"
    declining = breadth.declining if breadth.declining is not None else "未知"
    unchanged = breadth.unchanged if breadth.unchanged is not None else "未知"
    has_evidence = (
        snapshot.market_regime.regime_label is not None
        or breadth.advancing is not None
        or breadth.declining is not None
        or breadth.unchanged is not None
    )
    if not has_evidence:
        return "保存版尚無可讀市場摘要"
    return (
        f"保存市場摘要：{regime}；上漲 {advancing}、下跌 {declining}、"
        f"平盤 {unchanged}。此摘要不是交易建議。"
    )
