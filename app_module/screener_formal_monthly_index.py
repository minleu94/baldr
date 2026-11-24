"""正式月營收的唯讀 as-of 全母體索引；不借用 current 快照的月份或品質。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from calendar import monthrange
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal, DecimalException, localcontext
import hashlib
import json
from pathlib import Path
import re
from typing import Literal
from zoneinfo import ZoneInfo

from app_module.sqlite_read_only import connect_read_only_sqlite
from data_module.selection_fact_readers import MAX_STOCK_CODES


_PERIOD = re.compile(r"^\d{4}-(?:0[1-9]|1[0-2])$")
_SUPPORTED_SOURCES = frozenset({
    "mops.monthly_revenue_static_snapshot",
    "mops.monthly_revenue_f22_detail_revision",
})


@dataclass(frozen=True, slots=True)
class FormalMonthlyPoint:
    period: str
    state: Literal["observed", "degraded", "unknown"]
    available_date: str
    revenue_twd: Decimal | None
    source_versions: tuple[tuple[str, str], ...]
    evidence_sha256: str

    def to_dict(self) -> dict[str, object]:
        return {"period": self.period, "state": self.state, "available_date": self.available_date,
                "revenue_twd": str(self.revenue_twd) if self.revenue_twd is not None else None,
                "source_versions": [list(pair) for pair in self.source_versions],
                "evidence_sha256": self.evidence_sha256}


@dataclass(frozen=True, slots=True)
class FormalMonthlyYoYFact:
    stock_code: str
    state: Literal["observed", "degraded", "unknown"]
    current: FormalMonthlyPoint | None
    comparator: FormalMonthlyPoint | None
    growth_percent: Decimal | None
    reason: str

    def to_dict(self) -> dict[str, object]:
        return {"stock_code": self.stock_code, "state": self.state,
                "current": self.current.to_dict() if self.current else None,
                "comparator": self.comparator.to_dict() if self.comparator else None,
                "growth_percent": str(self.growth_percent) if self.growth_percent is not None else None,
                "reason": self.reason}

    @property
    def identity_sha256(self) -> str:
        return _digest(self.to_dict())


@dataclass(frozen=True, slots=True)
class FormalMonthlyYoYSnapshot:
    decision_date: str
    facts: tuple[FormalMonthlyYoYFact, ...]
    identity_sha256: str
    historical_pit_eligible: Literal[False] = False
    availability_basis: Literal["source_decision_date", "owner_t_plus_one"] = "source_decision_date"
    owner_cutoff_at: str | None = None

    @property
    def content_identity_sha256(self) -> str:
        return self.identity_sha256

    def validate_identity(self) -> None:
        if self.availability_basis not in {"source_decision_date", "owner_t_plus_one"}:
            raise ValueError("formal_monthly_snapshot_basis_invalid")
        if (self.availability_basis == "source_decision_date") != (self.owner_cutoff_at is None):
            raise ValueError("formal_monthly_snapshot_cutoff_mismatch")
        if self.owner_cutoff_at is not None:
            try:
                cutoff = datetime.fromisoformat(self.owner_cutoff_at)
            except ValueError as exc:
                raise ValueError("formal_monthly_snapshot_cutoff_invalid") from exc
            if (cutoff.tzinfo is None or cutoff.utcoffset() is None
                    or cutoff.astimezone(ZoneInfo("Asia/Taipei")).date().isoformat() != self.decision_date
                    or cutoff.astimezone(ZoneInfo("Asia/Taipei")).time() != time(9, 0)):
                raise ValueError("formal_monthly_snapshot_cutoff_invalid")
        if (self.historical_pit_eligible is not False
                or self.identity_sha256 != _snapshot_digest(self.decision_date, self.facts, self.availability_basis, self.owner_cutoff_at)):
            raise ValueError("formal_monthly_snapshot_identity_mismatch")


def _digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _snapshot_digest(decision_date: str, facts: Sequence[FormalMonthlyYoYFact], basis: str, cutoff: str | None) -> str:
    return _digest([decision_date, basis, cutoff, [fact.to_dict() for fact in facts]])


def _period_point(period: str, rows: list[tuple[str, str, str, str, str]]) -> FormalMonthlyPoint:
    """同一最新可得日的衝突不可依版本字串任選。"""
    available = rows[0][0]
    evidence = tuple(sorted(rows))
    versions = tuple(sorted({(row[3], row[4]) for row in rows}))
    digest = _digest([period, evidence])
    if any(row[1] == "degraded" for row in rows):
        state: Literal["observed", "degraded", "unknown"] = "degraded"
        return FormalMonthlyPoint(period, state, available, None, versions, digest)
    if any(row[1] != "observed" or row[3] not in _SUPPORTED_SOURCES for row in rows):
        return FormalMonthlyPoint(period, "unknown", available, None, versions, digest)
    try:
        if any(len(row[2]) > 96 for row in rows):
            raise ValueError("amount_too_long")
        with localcontext() as context:
            context.prec = 128
            amounts = {Decimal(row[2]) * Decimal(1000) for row in rows}
        if len(amounts) != 1 or any(not amount.is_finite() for amount in amounts):
            raise ValueError("ambiguous_or_nonfinite_amount")
        amount = next(iter(amounts))
    except (DecimalException, ValueError):
        return FormalMonthlyPoint(period, "unknown", available, None, versions, digest)
    return FormalMonthlyPoint(period, "observed", available, amount, versions, digest)


def _fact(code: str, periods: dict[str, list[tuple[str, str, str, str, str]]]) -> FormalMonthlyYoYFact:
    if not periods:
        return FormalMonthlyYoYFact(code, "unknown", None, None, None, "決策日前無正式月營收")
    latest_period = max(periods)
    current = _period_point(latest_period, periods[latest_period])
    previous_period = f"{int(latest_period[:4]) - 1:04d}-{latest_period[5:]}"
    previous_rows = periods.get(previous_period)
    comparator = _period_point(previous_period, previous_rows) if previous_rows else None
    if current.state == "degraded" or (comparator is not None and comparator.state == "degraded"):
        return FormalMonthlyYoYFact(code, "degraded", current, comparator, None, "當期或比較期為降級列")
    if current.state != "observed" or comparator is None or comparator.state != "observed":
        return FormalMonthlyYoYFact(code, "unknown", current, comparator, None, "當期或去年同期缺少可核對的 observed 正式列")
    assert current.revenue_twd is not None and comparator.revenue_twd is not None
    if comparator.revenue_twd <= 0:
        return FormalMonthlyYoYFact(code, "unknown", current, comparator, None, "去年同期營收不是正數")
    try:
        with localcontext() as context:
            context.prec = 28
            growth = (current.revenue_twd - comparator.revenue_twd) / comparator.revenue_twd * Decimal(100)
        if not growth.is_finite():
            raise ValueError("growth_not_finite")
    except (DecimalException, ValueError):
        return FormalMonthlyYoYFact(code, "unknown", current, comparator, None, "營收年增率無法計算")
    return FormalMonthlyYoYFact(code, "observed", current, comparator, growth, "正式來源月營收年增率")


def read_formal_monthly_yoy_snapshot(
    database_path: str | Path, *, decision_date: date, stock_codes: Sequence[str],
    check_cancel: Callable[[], None] | None = None,
    owner_cutoff_at: datetime | None = None,
) -> FormalMonthlyYoYSnapshot:
    """完整股票清冊在同一唯讀交易中取最新可得正式期別及去年同期。"""
    codes = tuple(stock_codes)
    if (type(decision_date) is not date or len(codes) > MAX_STOCK_CODES
            or len(set(codes)) != len(codes) or any(type(code) is not str or not code for code in codes)):
        raise ValueError("formal_monthly_snapshot_input_invalid")
    basis: Literal["source_decision_date", "owner_t_plus_one"] = "source_decision_date"
    cutoff_text = None
    if owner_cutoff_at is not None:
        if owner_cutoff_at.tzinfo is None or owner_cutoff_at.utcoffset() is None:
            raise ValueError("formal_monthly_owner_cutoff_not_aware")
        local_cutoff = owner_cutoff_at.astimezone(ZoneInfo("Asia/Taipei"))
        if local_cutoff.date() != decision_date or local_cutoff.time() != time(9, 0):
            raise ValueError("formal_monthly_owner_cutoff_invalid")
        basis, cutoff_text = "owner_t_plus_one", local_cutoff.isoformat()
    codes = tuple(sorted(codes))
    per_stock: dict[str, dict[str, list[tuple[str, str, str, str, str]]]] = {code: {} for code in codes}
    with closing(connect_read_only_sqlite(database_path)) as connection:
        connection.execute("BEGIN")
        for offset in range(0, len(codes), 900):
            if check_cancel is not None:
                check_cancel()
            chunk = codes[offset:offset + 900]
            placeholders = ",".join("?" for _ in chunk)
            cursor = connection.execute(
                "SELECT stock_code, period, available_date, quality, revenue, source, source_version "
                f"FROM fundamental_monthly_revenues WHERE stock_code IN ({placeholders}) "
                "AND available_date <= ? AND period <= ? "
                "ORDER BY stock_code ASC, period DESC, available_date DESC, source_version ASC",
                (*chunk, decision_date.isoformat(), decision_date.strftime("%Y-%m")),
            )
            for code, period, available, quality, revenue, source, version in cursor:
                if check_cancel is not None:
                    check_cancel()
                if (type(code) is not str or type(period) is not str or _PERIOD.fullmatch(period) is None
                        or any(type(value) is not str for value in (available, quality, revenue, source, version))):
                    continue
                try:
                    day = date.fromisoformat(available)
                    if day.isoformat() != available or day > decision_date:
                        continue
                    year, month = int(period[:4]), int(period[5:])
                    period_end = date(year, month, monthrange(year, month)[1])
                    if period_end > decision_date:
                        continue
                    if day < period_end and quality != "degraded":
                        quality = "invalid_available_before_period_end"
                except ValueError:
                    continue
                periods = per_stock[code]
                if not periods:
                    periods[period] = []
                current_period = next(iter(periods))
                prior_period = f"{int(current_period[:4]) - 1:04d}-{current_period[5:]}"
                if period not in {current_period, prior_period}:
                    continue
                selected = periods.setdefault(period, [])
                if not selected or selected[0][0] == available:
                    selected.append((available, quality, revenue, source, version))
    facts = tuple(_fact(code, per_stock[code]) for code in codes)
    return FormalMonthlyYoYSnapshot(
        decision_date.isoformat(), facts, _snapshot_digest(decision_date.isoformat(), facts, basis, cutoff_text),
        availability_basis=basis, owner_cutoff_at=cutoff_text,
    )
