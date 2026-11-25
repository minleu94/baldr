"""Owner T+1 研究訓練的逐股月營收母體；不產生正式 PIT 資格。"""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from typing import Any, Iterator, Literal

from app_module.screener_formal_monthly_index import (
    FormalMonthlyYoYSnapshot,
    FormalMonthlyReadRequest,
    open_formal_monthly_read_session,
)
from app_module.screener_owner_time_policy import (
    OwnerApprovedResearchCutoff,
    approve_owner_t_plus_one_cutoff,
)


TrainingMonthlyMode = Literal["observed_monthly", "observed_yoy"]
_ISSUER = object()
_MAX_DECISION_DATES = 20_000


class _CalendarTrace:
    """在同一日曆 operation 中保存實際使用的日別判定與可讀證據。"""

    def __init__(self, calendar: Any) -> None:
        self.calendar = calendar
        self.records: tuple[dict[str, object], ...] = ()

    @contextmanager
    def read_operation(self, *, allow_online_probe: bool) -> Iterator[Any]:
        records: list[dict[str, object]] = []
        with self.calendar.read_operation(allow_online_probe=allow_online_probe) as operation:
            class TracedOperation:
                def is_official_trading_day(self, day: date) -> tuple[bool | None, str]:
                    result, reason = operation.is_official_trading_day(day)
                    evidence_fn = getattr(operation, "evidence_for", None)
                    evidence = evidence_fn(day) if callable(evidence_fn) else None
                    records.append({
                        "date": day.isoformat(), "is_trading_day": result,
                        "reason": reason, "evidence": evidence,
                    })
                    return result, reason

            yield TracedOperation()
        self.records = tuple(records)


def _digest(payload: object) -> str:
    return hashlib.sha256(json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")).hexdigest()


def _partition(
    snapshot: FormalMonthlyYoYSnapshot, mode: TrainingMonthlyMode,
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    eligible: list[str] = []
    degraded: list[str] = []
    unknown: list[str] = []
    for fact in snapshot.facts:
        if fact.current_screening_state == "degraded":
            degraded.append(fact.stock_code)
        elif (fact.current_screening_state == "observed"
              and (mode == "observed_monthly" or fact.state == "observed")):
            eligible.append(fact.stock_code)
        else:
            unknown.append(fact.stock_code)
    return tuple(eligible), tuple(degraded), tuple(unknown)


@dataclass(frozen=True, slots=True)
class OwnerResearchTrainingUniverse:
    """固定單日完整候選範圍、月營收事實與研究時間的唯讀投影。"""

    approval: OwnerApprovedResearchCutoff
    monthly_snapshot: FormalMonthlyYoYSnapshot
    mode: TrainingMonthlyMode
    eligible_codes: tuple[str, ...]
    degraded_codes: tuple[str, ...]
    unknown_codes: tuple[str, ...]
    calendar_trace_json: str
    batch_read_started_at: str
    batch_read_finished_at: str
    batch_identity_sha256: str
    identity_sha256: str
    _issuer: object

    def validate(self) -> None:
        if self._issuer is not _ISSUER or type(self.approval) is not OwnerApprovedResearchCutoff:
            raise ValueError("owner_training_universe_not_issued")
        self.approval.__post_init__()
        self.monthly_snapshot.validate_identity()
        if self.mode not in ("observed_monthly", "observed_yoy"):
            raise ValueError("owner_training_universe_mode_invalid")
        snapshot = self.monthly_snapshot
        if (snapshot.availability_basis != "owner_t_plus_one"
                or snapshot.owner_cutoff_at != self.approval.decision_at.isoformat()
                or snapshot.decision_date != self.approval.decision_at.date().isoformat()
                or snapshot.historical_pit_eligible is not False):
            raise ValueError("owner_training_universe_clock_mismatch")
        codes = tuple(fact.stock_code for fact in snapshot.facts)
        if codes != tuple(sorted(set(codes))):
            raise ValueError("owner_training_universe_population_invalid")
        if (self.eligible_codes, self.degraded_codes, self.unknown_codes) != _partition(snapshot, self.mode):
            raise ValueError("owner_training_universe_partition_mismatch")
        try:
            read_started = datetime.fromisoformat(self.batch_read_started_at)
            read_finished = datetime.fromisoformat(self.batch_read_finished_at)
        except (TypeError, ValueError) as exc:
            raise ValueError("owner_training_universe_read_clock_invalid") from exc
        if (read_started.tzinfo is None or read_started.utcoffset() is None
                or read_finished.tzinfo is None or read_finished.utcoffset() is None
                or read_finished < read_started):
            raise ValueError("owner_training_universe_read_clock_invalid")
        try:
            trace = json.loads(self.calendar_trace_json)
        except (TypeError, ValueError) as exc:
            raise ValueError("owner_training_universe_calendar_trace_invalid") from exc
        if (not isinstance(trace, list) or len(trace) < 2
                or not isinstance(trace[0], dict) or not isinstance(trace[-1], dict)
                or trace[0].get("date") != self.approval.source_date.isoformat()
                or trace[0].get("is_trading_day") is not True
                or trace[-1].get("date") != snapshot.decision_date
                or trace[-1].get("is_trading_day") is not True
                or any(not isinstance(row, dict) or row.get("date") !=
                       (self.approval.source_date + timedelta(days=index)).isoformat()
                       for index, row in enumerate(trace))
                or any(not isinstance(row, dict) or row.get("is_trading_day") is not False
                       for row in trace[1:-1])):
            raise ValueError("owner_training_universe_calendar_trace_invalid")
        if (len(self.batch_identity_sha256) != 64
                or any(character not in "0123456789abcdef" for character in self.batch_identity_sha256)):
            raise ValueError("owner_training_universe_batch_identity_invalid")
        if self.identity_sha256 != _identity(
            self.approval, snapshot, self.mode, self.calendar_trace_json,
            self.batch_read_started_at, self.batch_read_finished_at, self.batch_identity_sha256,
        ):
            raise ValueError("owner_training_universe_identity_mismatch")

    def select_candidate_codes(self, candidates: Sequence[str]) -> tuple[str, ...]:
        """須以原完整候選範圍呼叫，篩選後才可建立 teacher 與樣本。"""
        self.validate()
        if isinstance(candidates, (str, bytes)):
            raise ValueError("owner_training_universe_population_mismatch")
        supplied = tuple(candidates)
        if (any(type(code) is not str or not code for code in supplied)
                or len(supplied) != len(set(supplied))
                or set(supplied) != {fact.stock_code for fact in self.monthly_snapshot.facts}):
            raise ValueError("owner_training_universe_population_mismatch")
        eligible = frozenset(self.eligible_codes)
        return tuple(code for code in supplied if code in eligible)


def _identity(
    approval: OwnerApprovedResearchCutoff,
    snapshot: FormalMonthlyYoYSnapshot,
    mode: TrainingMonthlyMode,
    calendar_trace_json: str,
    batch_read_started_at: str,
    batch_read_finished_at: str,
    batch_identity_sha256: str,
) -> str:
    return _digest({
        "schema_version": "owner-t-plus-one-monthly-training-universe.v1",
        "source_date": approval.source_date.isoformat(),
        "decision_at": approval.decision_at.isoformat(),
        "monthly_snapshot_sha256": snapshot.identity_sha256,
        "calendar_trace": json.loads(calendar_trace_json),
        "batch_read_started_at": batch_read_started_at,
        "batch_read_finished_at": batch_read_finished_at,
        "batch_identity_sha256": batch_identity_sha256,
        "mode": mode,
        "historical_pit_eligible": False,
        "formal_training_allowed": False,
    })


@dataclass(frozen=True, slots=True)
class OwnerResearchTrainingCohort:
    """一個來源交易日及其完整候選代碼。"""

    data_date: date
    stock_codes: tuple[str, ...]


def read_owner_research_training_universes(
    database_path: str | Path,
    *,
    cohorts: Sequence[OwnerResearchTrainingCohort],
    calendar: object,
    observed_at: datetime,
    mode: TrainingMonthlyMode = "observed_monthly",
) -> tuple[OwnerResearchTrainingUniverse, ...]:
    """核全部日曆後，以同一 SQLite 唯讀交易固定每個決策日的完整候選。"""
    if mode not in ("observed_monthly", "observed_yoy"):
        raise ValueError("owner_training_universe_mode_invalid")
    if (isinstance(cohorts, (str, bytes)) or not cohorts or len(cohorts) > _MAX_DECISION_DATES
            or any(type(cohort) is not OwnerResearchTrainingCohort for cohort in cohorts)):
        raise ValueError("owner_training_universe_population_invalid")
    approved: list[tuple[OwnerApprovedResearchCutoff, str, tuple[str, ...]]] = []
    decision_dates: set[date] = set()
    for cohort in cohorts:
        if (type(cohort.data_date) is not date or type(cohort.stock_codes) is not tuple
                or not cohort.stock_codes
                or any(type(code) is not str or not code for code in cohort.stock_codes)
                or len(set(cohort.stock_codes)) != len(cohort.stock_codes)):
            raise ValueError("owner_training_universe_population_invalid")
        traced_calendar = _CalendarTrace(calendar)
        approval = approve_owner_t_plus_one_cutoff(
            cohort.data_date, calendar=traced_calendar, observed_at=observed_at,
        )
        if approval.decision_at.date() in decision_dates:
            raise ValueError("owner_training_universe_duplicate_date")
        decision_dates.add(approval.decision_at.date())
        trace = json.dumps(traced_calendar.records, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"), allow_nan=False)
        approved.append((approval, trace, tuple(sorted(cohort.stock_codes))))
    approved.sort(key=lambda item: item[0].decision_at)
    read: list[tuple[OwnerApprovedResearchCutoff, str, FormalMonthlyYoYSnapshot]] = []
    read_started = datetime.now(timezone.utc)
    with open_formal_monthly_read_session(database_path) as session:
        snapshots = session.read_many(tuple(FormalMonthlyReadRequest(
            approval.decision_at.date(), codes, approval.decision_at,
        ) for approval, _trace, codes in approved))
        for (approval, trace, _codes), snapshot in zip(approved, snapshots, strict=True):
            read.append((approval, trace, snapshot))
    read_finished = datetime.now(timezone.utc)
    if read_finished < read_started:
        raise ValueError("owner_training_universe_read_clock_invalid")
    started_text, finished_text = read_started.isoformat(), read_finished.isoformat()
    batch_identity = _digest({
        "schema_version": "owner-t-plus-one-monthly-training-batch.v1",
        "mode": mode,
        "batch_read_started_at": started_text,
        "batch_read_finished_at": finished_text,
        "snapshots": [{"source_date": approval.source_date.isoformat(),
                       "decision_at": approval.decision_at.isoformat(),
                       "monthly_snapshot_sha256": snapshot.identity_sha256,
                       "calendar_trace": json.loads(trace)} for approval, trace, snapshot in read],
        "historical_pit_eligible": False,
    })
    results: list[OwnerResearchTrainingUniverse] = []
    for approval, trace, snapshot in read:
        eligible, degraded, unknown = _partition(snapshot, mode)
        result = OwnerResearchTrainingUniverse(
            approval, snapshot, mode, eligible, degraded, unknown, trace, started_text, finished_text,
            batch_identity, _identity(approval, snapshot, mode, trace, started_text, finished_text, batch_identity), _ISSUER,
        )
        result.validate()
        results.append(result)
    return tuple(results)


def read_owner_research_training_universe(
    database_path: str | Path,
    *,
    data_date: date,
    calendar: object,
    observed_at: datetime,
    stock_codes: Sequence[str],
    mode: TrainingMonthlyMode = "observed_monthly",
) -> OwnerResearchTrainingUniverse:
    """單日便利入口；多日訓練請用同一交易的批次入口。"""
    if isinstance(stock_codes, (str, bytes)):
        raise ValueError("owner_training_universe_population_invalid")
    return read_owner_research_training_universes(
        database_path, cohorts=(OwnerResearchTrainingCohort(data_date, tuple(stock_codes)),),
        calendar=calendar, observed_at=observed_at, mode=mode,
    )[0]
