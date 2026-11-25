"""同一已核驗來源的組合結果投影，不讀取或變更資料來源。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal


class LensProjectionError(ValueError):
    """無法確認跨組合彙整所需的來源或結果契約。"""


LensTruth = Literal["match", "no_match", "unknown", "not_evaluated", "not_applicable"]
RevenueQuality = Literal["observed", "degraded", "unknown"]


def _identifier(value: str, field: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise LensProjectionError(f"{field}:missing_or_invalid")
    return value


def _date(value: str, field: str) -> date:
    if not isinstance(value, str):
        raise LensProjectionError(f"{field}:missing_or_invalid")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise LensProjectionError(f"{field}:missing_or_invalid") from exc
    if parsed.isoformat() != value:
        raise LensProjectionError(f"{field}:noncanonical")
    return parsed


@dataclass(frozen=True, slots=True)
class LensSourcePin:
    """由來源 owner 提供的精確身份和日期；本型別不代替來源核驗。"""

    source_key: str
    identity: str
    decision_date: str
    data_date: str
    source_decision_date: str | None = None
    availability_basis: Literal["verified", "owner_t_plus_one"] = "verified"

    def __post_init__(self) -> None:
        _identifier(self.source_key, "source_key")
        _identifier(self.identity, "identity")
        decision = _date(self.decision_date, "decision_date")
        if _date(self.data_date, "data_date") > decision:
            raise LensProjectionError("data_date:after_decision_date")
        if self.availability_basis not in ("verified", "owner_t_plus_one"):
            raise LensProjectionError("availability_basis:invalid")
        if self.source_decision_date is not None:
            if _date(self.source_decision_date, "source_decision_date") > decision:
                raise LensProjectionError("source_decision_date:after_decision_date")
        if self.availability_basis == "owner_t_plus_one" and self.source_decision_date != self.data_date:
            raise LensProjectionError("source_decision_date:policy_mismatch")
        if self.availability_basis == "owner_t_plus_one" and _date(self.data_date, "data_date") >= decision:
            raise LensProjectionError("owner_t_plus_one:decision_not_after_source")


@dataclass(frozen=True, slots=True)
class LensCandidate:
    stock_code: str
    truth: LensTruth
    revenue_quality: RevenueQuality | None = None
    revenue_available_date: str | None = None
    reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    revenue_fact_identity: str | None = None

    def __post_init__(self) -> None:
        _identifier(self.stock_code, "stock_code")
        if self.truth not in ("match", "no_match", "unknown", "not_evaluated", "not_applicable"):
            raise LensProjectionError("truth:invalid")
        if self.revenue_quality not in (None, "observed", "degraded", "unknown"):
            raise LensProjectionError("revenue_quality:invalid")
        if self.revenue_available_date is not None:
            _date(self.revenue_available_date, "revenue_available_date")
        if self.revenue_fact_identity is not None:
            _identifier(self.revenue_fact_identity, "revenue_fact_identity")
        for values in (self.reasons, self.warnings):
            if not isinstance(values, tuple) or any(not isinstance(item, str) or not item.strip() for item in values):
                raise LensProjectionError("candidate_evidence:invalid")


@dataclass(frozen=True, slots=True)
class LensResult:
    """已完成的全母體結果；由上游適配器驗證 pin 及完整性後建立。"""

    lens_id: str
    lens_name: str
    query_identity: str
    source: LensSourcePin
    candidates: tuple[LensCandidate, ...]
    expected_candidate_count: int
    expected_match_count: int
    complete: bool
    source_verified: bool
    # True 表示符合來源實證或明示的 Owner 研究口徑；不代表歷史 PIT 已核驗。
    availability_verified: bool
    revenue_threshold_applied: bool = False
    revenue_quality_filter_applied: bool = False

    def __post_init__(self) -> None:
        _identifier(self.lens_id, "lens_id")
        _identifier(self.lens_name, "lens_name")
        _identifier(self.query_identity, "query_identity")
        if not isinstance(self.source, LensSourcePin):
            raise LensProjectionError("source:invalid")
        if not isinstance(self.candidates, tuple) or any(
            not isinstance(candidate, LensCandidate) for candidate in self.candidates
        ):
            raise LensProjectionError("candidates:invalid")
        if (
            type(self.expected_candidate_count) is not int
            or type(self.expected_match_count) is not int
            or self.expected_candidate_count < 0
            or self.expected_match_count < 0
            or self.expected_candidate_count != len(self.candidates)
            or self.expected_match_count != sum(candidate.truth == "match" for candidate in self.candidates)
        ):
            raise LensProjectionError("candidates:count_mismatch")
        if any(type(value) is not bool for value in (
            self.complete, self.source_verified, self.availability_verified,
            self.revenue_threshold_applied, self.revenue_quality_filter_applied,
        )):
            raise LensProjectionError("result_flags:invalid")
        codes = tuple(candidate.stock_code for candidate in self.candidates)
        if len(codes) != len(set(codes)):
            raise LensProjectionError("candidates:duplicate_stock")


@dataclass(frozen=True, slots=True)
class CombinedLensHit:
    lens_id: str
    lens_name: str
    reasons: tuple[str, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CombinedCandidate:
    stock_code: str
    lens_ids: tuple[str, ...]
    lens_names: tuple[str, ...]
    lens_total: int
    evidence: tuple[CombinedLensHit, ...]
    unknown_lens_names: tuple[str, ...]

    @property
    def hit_count(self) -> int:
        return len(self.lens_ids)


@dataclass(frozen=True, slots=True)
class CombinedLensProjection:
    source: LensSourcePin
    lens_counts: tuple[tuple[str, int], ...]
    lens_labels: tuple[tuple[str, str], ...]
    candidates: tuple[CombinedCandidate, ...]
    revenue_quality_checked_for_matches: bool = False


def project_combined_lenses(results: tuple[LensResult, ...]) -> CombinedLensProjection:
    """只合併可核對完整集合；輸入順序決定組合標籤次序。"""
    if not isinstance(results, tuple) or not results:
        raise LensProjectionError("results:empty_or_invalid")
    if any(not isinstance(result, LensResult) for result in results):
        raise LensProjectionError("results:invalid")
    source = results[0].source
    if len({result.lens_id for result in results}) != len(results):
        raise LensProjectionError("results:duplicate_lens")
    hits: dict[str, list[CombinedLensHit]] = {}
    unknowns: dict[str, list[str]] = {}
    lens_counts: list[tuple[str, int]] = []
    universe = {candidate.stock_code for candidate in results[0].candidates}
    # 同一個合併母體只要任一來源已明示降級，不能靠其他組合繞回聯集。
    degraded_codes = {
        candidate.stock_code
        for result in results
        for candidate in result.candidates
        if candidate.revenue_quality == "degraded"
    }
    for result in results:
        if not result.complete:
            raise LensProjectionError("results:incomplete")
        if not result.source_verified:
            raise LensProjectionError("results:source_unverified")
        if not result.availability_verified:
            raise LensProjectionError("results:availability_unverified")
        if result.source != source:
            raise LensProjectionError("results:source_or_dates_mismatch")
        if {candidate.stock_code for candidate in result.candidates} != universe:
            raise LensProjectionError("results:population_mismatch")
        count = 0
        for candidate in result.candidates:
            if candidate.truth in ("unknown", "not_evaluated", "not_applicable"):
                unknowns.setdefault(candidate.stock_code, []).append(result.lens_name)
                continue
            if candidate.truth != "match":
                continue
            if candidate.stock_code in degraded_codes:
                unknowns.setdefault(candidate.stock_code, []).append(result.lens_name)
                continue
            if result.revenue_threshold_applied or result.revenue_quality_filter_applied:
                if candidate.revenue_quality != "observed" or candidate.revenue_available_date is None:
                    raise LensProjectionError("revenue:quality_or_availability_unknown")
                if _date(candidate.revenue_available_date, "revenue_available_date") > _date(source.decision_date, "decision_date"):
                    raise LensProjectionError("revenue:available_after_decision")
            hits.setdefault(candidate.stock_code, []).append(
                CombinedLensHit(result.lens_id, result.lens_name, candidate.reasons, candidate.warnings)
            )
            count += 1
        lens_counts.append((result.lens_id, count))
    candidates = tuple(sorted((
        CombinedCandidate(code, tuple(item.lens_id for item in groups), tuple(item.lens_name for item in groups),
                          len(results), tuple(groups), tuple(unknowns.get(code, ())))
        for code, groups in hits.items()
    ), key=lambda candidate: (-candidate.hit_count, candidate.stock_code)))
    return CombinedLensProjection(
        source, tuple(lens_counts),
        tuple((result.lens_id, result.lens_name) for result in results), candidates,
        all(result.revenue_threshold_applied or result.revenue_quality_filter_applied for result in results),
    )
