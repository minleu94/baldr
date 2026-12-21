"""Prospective Ledger 連續性與開市日缺口偵測模組。

本模組提供兩項核心能力：
1. 唯讀缺口清冊盤點（`inventory_ledger_session_gaps` 與
   `inventory_ledger_session_gaps_from_sqlite`）：針對既有快照邊界日期與官方已驗證
   開市日曆進行逐日比對，精確產出每一個遺漏開市日與其前後快照邊界跨距。
2. 新 prospective Ledger 連續性追蹤器（`ProspectiveLedgerContinuityTracker`）：
   自指定 `start_date` 起要求每個官方開市日必須嚴格連貫；一旦發生任何漏日，立即標記
   `continuity_broken`，且全面禁止歷史回填（`historical_backfill_allowed = False`）。

安全邊界：
- 全程唯讀既有資料庫，嚴禁修改或回填任何既有快照與帳本。
- 不使用裸 `float` 於日期或金融計算。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
import sqlite3
from typing import Sequence


class ProspectiveLedgerContinuityError(ValueError):
    """Ledger 連續性檢查或參數驗證失敗時拋出。"""


class HistoricalBackfillForbiddenError(ProspectiveLedgerContinuityError):
    """偵測到嘗試回填歷史或亂序寫入過去交易日時拋出。"""


@dataclass(frozen=True)
class LedgerSessionGap:
    """單一遺漏開市日之缺口紀錄。

    Attributes:
        missing_date: 缺少快照邊界的官方開市日（ISO `YYYY-MM-DD`）。
        prev_snapshot_date: 該缺口之前最近一個已存在的快照日期。
        next_snapshot_date: 該缺口之後最近一個已存在的快照日期。
        boundary_span: `prev_snapshot_date` 與 `next_snapshot_date` 之間
            連續遺漏的官方開市日總數。
    """

    missing_date: str
    prev_snapshot_date: str
    next_snapshot_date: str
    boundary_span: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class LedgerGapInventoryResult:
    """既有快照邊界與官方開市日之唯讀缺口盤點結果。"""

    window_start: str | None
    window_end: str | None
    snapshot_count: int
    official_trading_days_in_window: int
    missing_count: int
    first_gap_date: str | None
    last_gap_date: str | None
    continuity_intact: bool
    gaps: tuple[LedgerSessionGap, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "window_start": self.window_start,
            "window_end": self.window_end,
            "snapshot_count": self.snapshot_count,
            "official_trading_days_in_window": self.official_trading_days_in_window,
            "missing_count": self.missing_count,
            "first_gap_date": self.first_gap_date,
            "last_gap_date": self.last_gap_date,
            "continuity_intact": self.continuity_intact,
            "gaps": [gap.to_dict() for gap in self.gaps],
        }


@dataclass(frozen=True)
class ContinuityCheckStatus:
    """Prospective Ledger 連續性追蹤器之不可變狀態快照。"""

    portfolio_id: str
    start_date: str
    status: str  # "continuous" | "continuity_broken"
    continuity_broken: bool
    last_recorded_date: str | None
    next_expected_date: str | None
    recorded_count: int
    missing_dates: tuple[str, ...]
    broken_reason: str | None
    historical_backfill_allowed: bool = False

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _parse_iso_date(value: date | str, *, field_name: str) -> date:
    """嚴格解析日期，拒絕布林值、空字串與非 ISO 格式。"""
    if isinstance(value, bool):
        raise ProspectiveLedgerContinuityError(f"{field_name} 不可為布林值")
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if len(text) == 10:
            try:
                return date.fromisoformat(text)
            except ValueError as exc:
                raise ProspectiveLedgerContinuityError(
                    f"{field_name} 非合法 ISO 日期: {value!r}"
                ) from exc
    raise ProspectiveLedgerContinuityError(f"{field_name} 型別或格式無效: {value!r}")


def _normalize_sorted_dates(
    values: Sequence[date | str], *, field_name: str
) -> tuple[date, ...]:
    """驗證並回傳去重排序後的日期序列。"""
    parsed = {_parse_iso_date(item, field_name=field_name) for item in values}
    return tuple(sorted(parsed))


def inventory_ledger_session_gaps(
    snapshot_dates: Sequence[date | str],
    official_trading_dates: Sequence[date | str],
) -> LedgerGapInventoryResult:
    """唯讀比對快照邊界日期與官方開市日，精確產出逐日缺口清冊。

    只在觀測窗 `[min(snapshot_dates), max(snapshot_dates)]` 內檢核：
    - 非官方開市日（例假日、官方臨時休市日）自動不列入缺口。
    - 每個缺口均標明 `missing_date`、`prev_snapshot_date`、`next_snapshot_date`
      與該邊界跳躍涵蓋的遺漏開市日總數 `boundary_span`。
    """
    sorted_snapshots = _normalize_sorted_dates(
        snapshot_dates, field_name="snapshot_dates"
    )
    sorted_official = _normalize_sorted_dates(
        official_trading_dates, field_name="official_trading_dates"
    )
    if not sorted_snapshots:
        return LedgerGapInventoryResult(
            window_start=None,
            window_end=None,
            snapshot_count=0,
            official_trading_days_in_window=0,
            missing_count=0,
            first_gap_date=None,
            last_gap_date=None,
            continuity_intact=True,
            gaps=(),
        )

    window_start = sorted_snapshots[0]
    window_end = sorted_snapshots[-1]
    official_in_window = tuple(
        day for day in sorted_official if window_start <= day <= window_end
    )
    snapshot_set = set(sorted_snapshots)

    # 先找出每一對相鄰快照之間遺漏的官方開市日，確保 boundary_span 精確。
    gaps: list[LedgerSessionGap] = []
    for index in range(len(sorted_snapshots) - 1):
        prev_snap = sorted_snapshots[index]
        next_snap = sorted_snapshots[index + 1]
        missing_between = [
            day
            for day in official_in_window
            if prev_snap < day < next_snap and day not in snapshot_set
        ]
        span = len(missing_between)
        if span == 0:
            continue
        prev_iso = prev_snap.isoformat()
        next_iso = next_snap.isoformat()
        for missing_day in missing_between:
            gaps.append(
                LedgerSessionGap(
                    missing_date=missing_day.isoformat(),
                    prev_snapshot_date=prev_iso,
                    next_snapshot_date=next_iso,
                    boundary_span=span,
                )
            )

    gap_tuple = tuple(gaps)
    return LedgerGapInventoryResult(
        window_start=window_start.isoformat(),
        window_end=window_end.isoformat(),
        snapshot_count=len(sorted_snapshots),
        official_trading_days_in_window=len(official_in_window),
        missing_count=len(gap_tuple),
        first_gap_date=gap_tuple[0].missing_date if gap_tuple else None,
        last_gap_date=gap_tuple[-1].missing_date if gap_tuple else None,
        continuity_intact=len(gap_tuple) == 0,
        gaps=gap_tuple,
    )


def inventory_ledger_session_gaps_from_sqlite(
    state_db_path: Path,
    official_trading_dates: Sequence[date | str],
    *,
    portfolio_id: str | None = None,
    start_date: date | str | None = None,
    end_date: date | str | None = None,
) -> LedgerGapInventoryResult:
    """以嚴格唯讀模式讀取 Paper snapshot SQLite 並產出開市日缺口清冊。

    此函式以 `?mode=ro` 與 `PRAGMA query_only=ON` 開啟連線，絕不寫入資料庫。
    """
    resolved = state_db_path.expanduser().resolve()
    if not resolved.is_file():
        raise ProspectiveLedgerContinuityError(f"找不到快照資料庫: {resolved}")

    start_bound = (
        _parse_iso_date(start_date, field_name="start_date")
        if start_date is not None
        else None
    )
    end_bound = (
        _parse_iso_date(end_date, field_name="end_date")
        if end_date is not None
        else None
    )
    if start_bound is not None and end_bound is not None and end_bound < start_bound:
        raise ProspectiveLedgerContinuityError("end_date 不可早於 start_date")

    uri = f"file:{resolved.as_posix()}?mode=ro"
    connection: sqlite3.Connection | None = None
    try:
        connection = sqlite3.connect(uri, uri=True)
        connection.execute("PRAGMA query_only=ON")
        clauses: list[str] = []
        params: list[object] = []
        if portfolio_id is not None:
            clauses.append("portfolio_id = ?")
            params.append(portfolio_id)
        if start_bound is not None:
            clauses.append("decision_date >= ?")
            params.append(start_bound.isoformat())
        if end_bound is not None:
            clauses.append("decision_date <= ?")
            params.append(end_bound.isoformat())
        where_sql = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = connection.execute(
            f"SELECT DISTINCT decision_date FROM paper_portfolio_snapshots"
            f"{where_sql} ORDER BY decision_date",
            tuple(params),
        ).fetchall()
    except sqlite3.Error as exc:
        raise ProspectiveLedgerContinuityError(
            f"唯讀讀取快照資料庫失敗: {exc}"
        ) from exc
    finally:
        if connection is not None:
            connection.close()

    snapshot_dates = [str(row[0]) for row in rows if row and row[0] is not None]
    return inventory_ledger_session_gaps(snapshot_dates, official_trading_dates)


class ProspectiveLedgerContinuityTracker:
    """新 prospective Ledger 連續起算與缺日偵測器。

    規則：
    - 必須自明確 `start_date`（需為已驗證官方開市日）開始起算。
    - 嚴格禁止歷史回填：任何早於 `start_date`、早於已記錄最新邊界日、或企圖補填
      先前漏日的動作一律拋出 `HistoricalBackfillForbiddenError`。
    - 只要 `start_date` 之後遺漏任何一個官方開市日，立即標記 `continuity_broken=True`
      且不可自行復原，必須由治理流程重新宣告新起算日。
    """

    def __init__(
        self,
        start_date: date | str,
        official_trading_dates: Sequence[date | str],
        *,
        portfolio_id: str = "paper-main",
    ) -> None:
        if not portfolio_id or not portfolio_id.strip():
            raise ProspectiveLedgerContinuityError("portfolio_id 不可為空")
        self._portfolio_id = portfolio_id.strip()
        self._start_date = _parse_iso_date(start_date, field_name="start_date")
        sorted_official = _normalize_sorted_dates(
            official_trading_dates, field_name="official_trading_dates"
        )
        if self._start_date not in sorted_official:
            raise ProspectiveLedgerContinuityError(
                f"start_date 非官方開市日: {self._start_date.isoformat()}"
            )
        self._expected_sessions: tuple[date, ...] = tuple(
            day for day in sorted_official if day >= self._start_date
        )
        self._session_index: dict[date, int] = {
            day: idx for idx, day in enumerate(self._expected_sessions)
        }
        self._recorded_hashes: dict[date, str | None] = {}
        self._last_recorded_index: int | None = None
        self._continuity_broken: bool = False
        self._missing_dates: list[str] = []
        self._broken_reason: str | None = None

    @property
    def start_date(self) -> str:
        return self._start_date.isoformat()

    @property
    def continuity_broken(self) -> bool:
        return self._continuity_broken

    @property
    def missing_dates(self) -> tuple[str, ...]:
        return tuple(self._missing_dates)

    def _next_expected_date(self) -> str | None:
        if self._last_recorded_index is None:
            return self._expected_sessions[0].isoformat()
        next_idx = self._last_recorded_index + 1
        if next_idx >= len(self._expected_sessions):
            return None
        return self._expected_sessions[next_idx].isoformat()

    def status(self) -> ContinuityCheckStatus:
        """回傳目前連續性狀態快照。"""
        last_date = (
            None
            if self._last_recorded_index is None
            else self._expected_sessions[self._last_recorded_index].isoformat()
        )
        return ContinuityCheckStatus(
            portfolio_id=self._portfolio_id,
            start_date=self._start_date.isoformat(),
            status="continuity_broken" if self._continuity_broken else "continuous",
            continuity_broken=self._continuity_broken,
            last_recorded_date=last_date,
            next_expected_date=self._next_expected_date(),
            recorded_count=len(self._recorded_hashes),
            missing_dates=tuple(self._missing_dates),
            broken_reason=self._broken_reason,
            historical_backfill_allowed=False,
        )

    def record_session_boundary(
        self,
        session_date: date | str,
        *,
        boundary_hash: str | None = None,
    ) -> ContinuityCheckStatus:
        """登錄一個新的 prospective 開市日邊界並即時檢核連續性。"""
        parsed = _parse_iso_date(session_date, field_name="session_date")
        if parsed < self._start_date:
            raise HistoricalBackfillForbiddenError(
                f"禁止歷史回填：session_date={parsed.isoformat()} 早於 "
                f"start_date={self._start_date.isoformat()}"
            )
        if parsed not in self._session_index:
            raise ProspectiveLedgerContinuityError(
                f"session_date 非已驗證官方開市日: {parsed.isoformat()}"
            )

        target_index = self._session_index[parsed]

        # 檢查重複登錄或企圖回填過去日期
        if self._last_recorded_index is not None:
            if target_index == self._last_recorded_index:
                existing_hash = self._recorded_hashes[parsed]
                if existing_hash != boundary_hash:
                    raise HistoricalBackfillForbiddenError(
                        f"禁止覆寫既有邊界：{parsed.isoformat()} 雜湊不一致"
                    )
                return self.status()
            if target_index < self._last_recorded_index:
                raise HistoricalBackfillForbiddenError(
                    f"禁止歷史回填或補寫漏日：session_date={parsed.isoformat()} "
                    f"早於最後已登錄日 {self._expected_sessions[self._last_recorded_index].isoformat()}"
                )

        # 檢查是否跳過了任何官方開市日
        expected_index = (
            0 if self._last_recorded_index is None else self._last_recorded_index + 1
        )
        if target_index > expected_index:
            skipped = [
                self._expected_sessions[idx].isoformat()
                for idx in range(expected_index, target_index)
            ]
            for day_iso in skipped:
                if day_iso not in self._missing_dates:
                    self._missing_dates.append(day_iso)
            self._continuity_broken = True
            self._broken_reason = (
                f"missing_official_trading_sessions:{','.join(self._missing_dates)}"
            )

        self._recorded_hashes[parsed] = boundary_hash
        self._last_recorded_index = target_index
        return self.status()

    def check_as_of(self, as_of_date: date | str) -> ContinuityCheckStatus:
        """以給定觀測日檢核是否已有應登錄卻遺漏的官方開市日。"""
        parsed = _parse_iso_date(as_of_date, field_name="as_of_date")
        if parsed < self._start_date:
            return self.status()

        expected_index = (
            0 if self._last_recorded_index is None else self._last_recorded_index + 1
        )
        overdue = [
            day.isoformat()
            for day in self._expected_sessions[expected_index:]
            if day <= parsed
        ]
        if overdue:
            for day_iso in overdue:
                if day_iso not in self._missing_dates:
                    self._missing_dates.append(day_iso)
            self._continuity_broken = True
            self._broken_reason = (
                f"overdue_missing_official_trading_sessions:{','.join(self._missing_dates)}"
            )
        return self.status()
