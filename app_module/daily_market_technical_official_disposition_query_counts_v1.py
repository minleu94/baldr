"""F17 全母體統計及技術／均線條件的三值邏輯。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, cast

from app_module.daily_market_technical_official_disposition_query_common_v1 import (
    _DISPOSAL_STATE_VALUES, _MARKET_STATE_VALUES, _RULE_STATE_VALUES, _TRUTH_VALUES,
    _fail, _mapping,
)
from app_module.daily_market_technical_official_disposition_bundle_v1 import DailyMarketTechnicalOfficialDispositionFactRowV1
from app_module.daily_market_technical_official_disposition_query_v1 import (
    ConditionTruth, DailyMarketTechnicalOfficialDispositionFilterEvaluationV1,
    DailyMarketTechnicalOfficialDispositionQueryV1,
)
from app_module.daily_market_technical_parent_v4_query import DailyMarketTechnicalParentV4Row
from app_module.daily_market_technical_universe_ma_alignment_query_v1 import DailyMarketTechnicalMaAlignmentCompactEntryV1
from app_module.daily_market_technical_universe_v4_query import DailyMarketTechnicalUniverseV4Counts


@dataclass(frozen=True, slots=True)
class DailyMarketTechnicalOfficialDispositionTruthCountsV1:
    match: int
    no_match: int
    unknown: int
    not_evaluated: int
    not_applicable: int

    @property
    def total(self) -> int:
        return self.match + self.no_match + self.unknown + self.not_evaluated + self.not_applicable

    def to_dict(self) -> dict[str, int]:
        return {
            "match": self.match,
            "no_match": self.no_match,
            "unknown": self.unknown,
            "not_evaluated": self.not_evaluated,
            "not_applicable": self.not_applicable,
        }


@dataclass(frozen=True, slots=True)
class DailyMarketTechnicalOfficialDispositionMembershipCountsV1:
    matched: int
    unmatched: int

    @property
    def total(self) -> int:
        return self.matched + self.unmatched

    def to_dict(self) -> dict[str, int]:
        return {"matched": self.matched, "unmatched": self.unmatched}


@dataclass(frozen=True, slots=True)
class DailyMarketTechnicalOfficialDispositionRuleStateCountsV1:
    rule_key: str
    match: int
    no_match: int
    unknown: int

    @property
    def total(self) -> int:
        return self.match + self.no_match + self.unknown

    def to_dict(self) -> dict[str, object]:
        return {
            "rule_key": self.rule_key,
            "match": self.match,
            "no_match": self.no_match,
            "unknown": self.unknown,
        }


@dataclass(frozen=True, slots=True)
class DailyMarketTechnicalOfficialDispositionQueryCountsV1:
    """以 code 為單位的全母體分母、來源 truth 與 filter counts。"""

    population: DailyMarketTechnicalUniverseV4Counts
    unknown_rule_stock_count: int
    rule_state_counts: tuple[DailyMarketTechnicalOfficialDispositionRuleStateCountsV1, ...]
    market_state_counts: tuple[tuple[str, int], ...]
    disposal_state_counts: tuple[tuple[str, int], ...]
    truth_counts: tuple[tuple[str, DailyMarketTechnicalOfficialDispositionTruthCountsV1], ...]
    membership_counts: tuple[tuple[str, DailyMarketTechnicalOfficialDispositionMembershipCountsV1], ...]
    matching_count: int

    def __post_init__(self) -> None:
        if not isinstance(self.population, DailyMarketTechnicalUniverseV4Counts):
            _fail("query_counts_population_invalid")
        declared = self.population.declared_count
        if (
            type(self.unknown_rule_stock_count) is not int
            or not 0 <= self.unknown_rule_stock_count <= self.population.processed_count
            or type(self.matching_count) is not int
            or not 0 <= self.matching_count <= declared
        ):
            _fail("query_counts_invalid")
        if len({item.rule_key for item in self.rule_state_counts}) != len(self.rule_state_counts):
            _fail("query_counts_rule_duplicate")
        if any(item.total != self.population.processed_count for item in self.rule_state_counts):
            _fail("query_counts_rule_total_mismatch")
        if (
            sum(value for _key, value in self.market_state_counts) != declared
            or sum(value for _key, value in self.disposal_state_counts) != declared
            or len({key for key, _value in self.market_state_counts}) != len(self.market_state_counts)
            or len({key for key, _value in self.disposal_state_counts}) != len(self.disposal_state_counts)
        ):
            _fail("query_counts_source_state_mismatch")
        truth_keys = tuple(key for key, _value in self.truth_counts)
        member_keys = tuple(key for key, _value in self.membership_counts)
        if len(set(truth_keys)) != len(truth_keys) or len(set(member_keys)) != len(member_keys):
            _fail("query_counts_filter_duplicate")
        if any(value.total != declared for _key, value in self.truth_counts):
            _fail("query_counts_truth_total_mismatch")
        if any(value.total != declared for _key, value in self.membership_counts):
            _fail("query_counts_membership_total_mismatch")

    @property
    def missing_data_count(self) -> int:
        return self.population.missing_data_count

    @property
    def pending_count(self) -> int:
        return self.population.pending_count

    @property
    def declared_count(self) -> int:
        return self.population.declared_count

    def truth(self, key: str) -> DailyMarketTechnicalOfficialDispositionTruthCountsV1:
        for name, value in self.truth_counts:
            if name == key:
                return value
        _fail("query_counts_truth_key_missing")

    def membership(self, key: str) -> DailyMarketTechnicalOfficialDispositionMembershipCountsV1:
        for name, value in self.membership_counts:
            if name == key:
                return value
        _fail("query_counts_membership_key_missing")

    def to_dict(self) -> dict[str, object]:
        return {
            "population": self.population.to_dict(),
            "unknown_rule_stock_count": self.unknown_rule_stock_count,
            "rule_state_counts": [item.to_dict() for item in self.rule_state_counts],
            "market_state_counts": {key: value for key, value in self.market_state_counts},
            "disposal_state_counts": {key: value for key, value in self.disposal_state_counts},
            "truth_counts": {key: value.to_dict() for key, value in self.truth_counts},
            "membership_counts": {key: value.to_dict() for key, value in self.membership_counts},
            "matching_count": self.matching_count,
        }


class _CountsBuilder:
    def __init__(
        self,
        query: DailyMarketTechnicalOfficialDispositionQueryV1,
        expected: DailyMarketTechnicalUniverseV4Counts,
    ) -> None:
        self.query = query
        self.expected = expected
        self.roles = {"included_processed": 0, "included_pending": 0, "excluded": 0}
        self.rule_counts: dict[str, dict[str, int]] = {
            key: {state: 0 for state in _RULE_STATE_VALUES}
            for key in query.technical_query.method_rule_keys
        }
        self.market_states = {state: 0 for state in _MARKET_STATE_VALUES}
        self.disposal_states = {state: 0 for state in _DISPOSAL_STATE_VALUES}
        truth_names = ("technical", "market_assignment", "official_disposal")
        self.truth = {
            name: {state: 0 for state in _TRUTH_VALUES}
            for name in truth_names
        }
        member_names = (
            "row_scope", "outer_stock_filter", "technical_stock_filter",
            "technical_filter", "market_assignment", "official_disposal", "combined",
        )
        self.membership = {
            name: {"matched": 0, "unmatched": 0}
            for name in member_names
        }
        self.missing_data = 0
        self.unknown_rule_stocks = 0
        self.processed = 0
        self.pending = 0
        self.included = 0
        self.excluded = 0
        self.declared = 0
        self.matching = 0
        self.last_code: str | None = None

    def add(
        self,
        *,
        fact: DailyMarketTechnicalOfficialDispositionFactRowV1,
        technical_row: DailyMarketTechnicalParentV4Row | None,
        outer: DailyMarketTechnicalOfficialDispositionFilterEvaluationV1,
        technical_stock_match: bool,
        technical_match: bool,
        technical_truth: ConditionTruth,
        overall_match: bool,
    ) -> None:
        payload = fact.to_dict()
        code = fact.stock_code
        if self.last_code is not None and code <= self.last_code:
            _fail("counts_rows_not_unique_sorted")
        self.last_code = code
        role = payload.get("cohort_role")
        status = payload.get("technical_status")
        if role == "excluded" and status == "excluded":
            scope = "excluded"
            self.excluded += 1
        elif role == "included" and status == "processed":
            scope = "included_processed"
            self.included += 1
            self.processed += 1
        elif role == "included" and status == "pending":
            scope = "included_pending"
            self.included += 1
            self.pending += 1
        else:
            _fail("counts_fact_role_status_invalid")
        self.declared += 1
        self.roles[scope] += 1
        market = _mapping(payload.get("market_assignment"), "fact_market_invalid")
        disposal = _mapping(payload.get("official_disposal"), "fact_disposal_invalid")
        market_state = market.get("state")
        disposal_state = disposal.get("state")
        if market_state not in self.market_states or disposal_state not in self.disposal_states:
            _fail("fact_source_state_invalid")
        self.market_states[cast(str, market_state)] += 1
        self.disposal_states[cast(str, disposal_state)] += 1
        if technical_row is not None:
            if technical_row.has_missing_data:
                self.missing_data += 1
            if technical_row.has_unknown_rules:
                self.unknown_rule_stocks += 1
            for rule in technical_row.rules:
                if rule.key not in self.rule_counts or rule.state not in _RULE_STATE_VALUES:
                    _fail("fact_rule_state_invalid")
                self.rule_counts[rule.key][rule.state] += 1
        self._count_membership("row_scope", outer.row_scope_match)
        self._count_membership("outer_stock_filter", outer.stock_filter_match)
        self._count_membership("technical_stock_filter", technical_stock_match)
        self._count_membership("technical_filter", technical_match)
        self._count_membership("market_assignment", outer.market_assignment_match)
        self._count_membership("official_disposal", outer.official_disposal_match)
        self._count_membership("combined", overall_match)
        self._count_truth("technical", technical_truth)
        self._count_truth("market_assignment", outer.market_assignment_truth)
        self._count_truth("official_disposal", outer.official_disposal_truth)
        if overall_match:
            self.matching += 1

    def _count_membership(self, name: str, value: bool) -> None:
        self.membership[name]["matched" if value else "unmatched"] += 1

    def _count_truth(self, name: str, value: ConditionTruth) -> None:
        if value not in self.truth[name]:
            _fail("condition_truth_invalid")
        self.truth[name][value] += 1

    def finish(self) -> DailyMarketTechnicalOfficialDispositionQueryCountsV1:
        population = DailyMarketTechnicalUniverseV4Counts(
            declared_count=self.declared,
            included_count=self.included,
            excluded_count=self.excluded,
            processed_count=self.processed,
            pending_count=self.pending,
            missing_data_count=self.missing_data,
            missing_data_pending_count=self.pending,
        )
        if (
            population.declared_count != self.expected.declared_count
            or population.included_count != self.expected.included_count
            or population.excluded_count != self.expected.excluded_count
            or population.processed_count != self.expected.processed_count
            or population.pending_count != self.expected.pending_count
            or population.missing_data_count != self.expected.missing_data_count
            or population.missing_data_pending_count != self.expected.missing_data_pending_count
        ):
            _fail("population_counts_mismatch")
        rule_states = tuple(
            DailyMarketTechnicalOfficialDispositionRuleStateCountsV1(
                rule_key=key,
                match=counts["match"],
                no_match=counts["no_match"],
                unknown=counts["unknown"],
            )
            for key, counts in self.rule_counts.items()
        )
        return DailyMarketTechnicalOfficialDispositionQueryCountsV1(
            population=population,
            unknown_rule_stock_count=self.unknown_rule_stocks,
            rule_state_counts=rule_states,
            market_state_counts=tuple((key, self.market_states[key]) for key in _MARKET_STATE_VALUES),
            disposal_state_counts=tuple((key, self.disposal_states[key]) for key in _DISPOSAL_STATE_VALUES),
            truth_counts=tuple(
                (name, DailyMarketTechnicalOfficialDispositionTruthCountsV1(**values))
                for name, values in self.truth.items()
            ),
            membership_counts=tuple(
                (name, DailyMarketTechnicalOfficialDispositionMembershipCountsV1(**values))
                for name, values in self.membership.items()
            ),
            matching_count=self.matching,
        )


# Preserve the legacy reader's pickle entry points after extraction.
DailyMarketTechnicalOfficialDispositionTruthCountsV1.__module__ = "app_module.daily_market_technical_official_disposition_query_reader_v1"
DailyMarketTechnicalOfficialDispositionMembershipCountsV1.__module__ = "app_module.daily_market_technical_official_disposition_query_reader_v1"
DailyMarketTechnicalOfficialDispositionRuleStateCountsV1.__module__ = "app_module.daily_market_technical_official_disposition_query_reader_v1"
DailyMarketTechnicalOfficialDispositionQueryCountsV1.__module__ = "app_module.daily_market_technical_official_disposition_query_reader_v1"
_CountsBuilder.__module__ = "app_module.daily_market_technical_official_disposition_query_reader_v1"

def _three_valued_combine(
    values: Sequence[ConditionTruth],
    mode: Literal["AND", "OR"],
) -> ConditionTruth:
    if not values:
        return "not_applicable"
    if mode == "AND":
        if "no_match" in values:
            return "no_match"
        if "not_evaluated" in values:
            return "not_evaluated"
        if "unknown" in values:
            return "unknown"
        return "match"
    if "match" in values:
        return "match"
    if "not_evaluated" in values:
        return "not_evaluated"
    if "unknown" in values:
        return "unknown"
    return "no_match"


def _technical_filter_evaluation(
    query: DailyMarketTechnicalOfficialDispositionQueryV1,
    fact: DailyMarketTechnicalOfficialDispositionFactRowV1,
    row: DailyMarketTechnicalParentV4Row | None,
) -> tuple[bool, ConditionTruth, bool]:
    payload = fact.to_dict()
    status = payload.get("technical_status")
    if (status == "processed") != (row is not None):
        _fail("technical_row_scope_invalid")
    stock_filter = query.technical_query.stock_filter
    stock_match = not stock_filter or fact.stock_code in stock_filter
    stock_truth: ConditionTruth = (
        "not_applicable" if not stock_filter else ("match" if stock_match else "no_match")
    )
    state_filters = query.technical_query.rule_state_filters
    rule_match = True
    rule_truth: ConditionTruth = "not_applicable"
    if state_filters:
        if status == "pending":
            rule_match = False
            rule_truth = "not_evaluated"
        elif status == "excluded":
            rule_match = False
            rule_truth = "not_applicable"
        elif row is None:
            _fail("technical_row_missing")
        else:
            memberships: list[bool] = []
            truths: list[ConditionTruth] = []
            for item in state_filters:
                evidence = row.rule(item.rule_key)
                if evidence.state not in _RULE_STATE_VALUES:
                    _fail("technical_rule_state_invalid")
                memberships.append(evidence.state in item.states)
                truths.append(
                    "unknown" if evidence.state == "unknown"
                    else "match" if evidence.state in item.states
                    else "no_match"
                )
            if query.technical_query.combine_mode == "AND":
                rule_match = all(memberships)
            elif query.technical_query.combine_mode == "OR":
                rule_match = any(memberships)
            else:
                _fail("technical_combine_mode_invalid")
            rule_truth = _three_valued_combine(
                truths,
                cast(Literal["AND", "OR"], query.technical_query.combine_mode),
            )
    applied_truths = [
        truth for truth in (stock_truth, rule_truth)
        if truth != "not_applicable"
    ]
    technical_truth = _three_valued_combine(applied_truths, "AND")
    technical_match = stock_match and rule_match
    return technical_match, technical_truth, stock_match


def _ma_rule_group_truth(
    f17_query: DailyMarketTechnicalOfficialDispositionQueryV1,
    fact: DailyMarketTechnicalOfficialDispositionFactRowV1,
    row: DailyMarketTechnicalParentV4Row | None,
) -> ConditionTruth:
    filters = f17_query.technical_query.rule_state_filters
    status = fact.to_dict().get("technical_status")
    if status in {"pending", "excluded"}:
        return "not_evaluated"
    if not filters:
        return "not_applicable"
    if status != "processed" or row is None:
        _fail("ma_rule_group_row_missing")
    truths: list[ConditionTruth] = []
    for item in filters:
        evidence = row.rule(item.rule_key)
        if evidence.state not in _RULE_STATE_VALUES:
            _fail("ma_rule_group_state_invalid")
        if evidence.state == "unknown":
            truths.append("unknown")
        elif evidence.state in item.states:
            truths.append("match")
        else:
            truths.append("no_match")
    return _three_valued_combine(truths, cast(Literal["AND", "OR"], f17_query.technical_query.combine_mode))


def _ma_condition_truth(
    query: object,
    fact: DailyMarketTechnicalOfficialDispositionFactRowV1,
    entry: object | None,
) -> ConditionTruth:
    from app_module.daily_market_technical_official_disposition_ma_query_v1 import (
        DailyMarketTechnicalOfficialDispositionMaQueryV1,
    )

    if type(query) is not DailyMarketTechnicalOfficialDispositionMaQueryV1:
        _fail("ma_condition_query_invalid")
    status = fact.to_dict().get("technical_status")
    if status in {"pending", "excluded"}:
        return "not_evaluated"
    if query.ma_states is None:
        return "not_applicable"
    if status != "processed" or type(entry) is not DailyMarketTechnicalMaAlignmentCompactEntryV1:
        _fail("ma_condition_entry_missing")
    if entry.ma_state == "unknown":
        return "unknown"
    if entry.ma_state not in _RULE_STATE_VALUES:
        _fail("ma_condition_state_invalid")
    return "match" if entry.ma_state in query.ma_states else "no_match"


def _ma_composite_truth(
    query: object,
    fact: DailyMarketTechnicalOfficialDispositionFactRowV1,
    row: DailyMarketTechnicalParentV4Row | None,
    technical_truth: ConditionTruth,
    ma_truth: ConditionTruth,
) -> ConditionTruth:
    from app_module.daily_market_technical_official_disposition_ma_query_v1 import (
        DailyMarketTechnicalOfficialDispositionMaQueryV1,
    )

    if type(query) is not DailyMarketTechnicalOfficialDispositionMaQueryV1:
        _fail("ma_composite_query_invalid")
    status = fact.to_dict().get("technical_status")
    if status in {"pending", "excluded"}:
        return "not_evaluated"
    if status != "processed" or row is None:
        _fail("ma_composite_row_missing")
    active: list[ConditionTruth] = []
    if query.f17_query.technical_query.rule_state_filters:
        if technical_truth in {"not_applicable", "not_evaluated"}:
            _fail("ma_composite_technical_truth_invalid")
        active.append(technical_truth)
    if query.ma_states is not None:
        if ma_truth in {"not_applicable", "not_evaluated"}:
            _fail("ma_composite_ma_truth_invalid")
        active.append(ma_truth)
    if not active:
        return "not_applicable"
    if len(active) == 1:
        return active[0]
    return _three_valued_combine(active, cast(Literal["AND", "OR"], query.condition_combine_mode))


def _ma_policy_includes(
    query: object,
    truth: ConditionTruth,
) -> bool:
    """決定可見會員；無啟用條件時包含 hard-eligible rows，非 predicate match。"""
    from app_module.daily_market_technical_official_disposition_ma_query_v1 import (
        DailyMarketTechnicalOfficialDispositionMaQueryV1,
    )

    if type(query) is not DailyMarketTechnicalOfficialDispositionMaQueryV1:
        _fail("ma_policy_query_invalid")
    has_conditions = bool(query.f17_query.technical_query.rule_state_filters) or query.ma_states is not None
    if not has_conditions:
        return True
    if query.unknown_policy == "include":
        return truth in {"match", "unknown"}
    if query.unknown_policy == "exclude":
        return truth == "match"
    if query.unknown_policy == "only":
        return truth == "unknown"
    _fail("ma_policy_invalid")
