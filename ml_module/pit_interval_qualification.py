"""研究資料的逐股票、特徵與日期區間資格，預設拒絕未知資料。"""
from dataclasses import dataclass
from datetime import date
import sqlite3
from pathlib import Path
from typing import Callable, Literal

from ml_module.feature_eligibility import FeatureEligibilityRecord


Tier = Literal["A", "B", "C", "D"]


@dataclass(frozen=True)
class QualificationInterval:
    symbol: str
    feature_id: str
    start: date
    end: date
    tier: Tier
    evidence_id: str
    reason: str

    def __post_init__(self) -> None:
        if not all((self.symbol.strip(), self.feature_id.strip(), self.evidence_id.strip(), self.reason.strip())):
            raise ValueError("qualification fields must be non-empty")
        if self.start > self.end or self.tier not in ("A", "B", "C", "D"):
            raise ValueError("invalid interval or tier")


def eligible(record: FeatureEligibilityRecord, intervals: list[QualificationInterval],
             symbol: str, day: date, *, formal: bool, include_proxy: bool = False,
             evidence_verified: Callable[[QualificationInterval], bool] | None = None) -> bool:
    """欄位與區間雙重資格；A/B 必須由呼叫端驗證憑證，預設拒絕。"""
    if formal and include_proxy:
        raise ValueError("formal mode cannot include proxy data")
    matches = [item for item in intervals if item.symbol == symbol
               and item.feature_id == record.feature_id and item.start <= day <= item.end]
    if len(matches) != 1:
        return False
    item = matches[0]
    if item.tier in ("A", "B") and (evidence_verified is None or evidence_verified(item) is not True):
        return False
    if formal:
        return record.formal_training_eligible and item.tier == "A"
    accepted = ("A", "B", "C") if include_proxy else ("A", "B")
    return record.is_numeric_feature and item.tier in accepted


def _check_ledger_connection(connection: sqlite3.Connection) -> None:
    """每次寫入皆檢查連線，避免繞過初始化檢查。"""
    databases = connection.execute("PRAGMA database_list").fetchall()
    if any(row[1] not in ("main", "temp") for row in databases):
        raise ValueError("attached databases are not allowed")
    main_path = next(row[2] for row in databases if row[1] == "main")
    if main_path and Path(main_path).name != "pit_interval_qualification_ledger.sqlite":
        raise ValueError("ledger requires its dedicated database filename")
    if main_path:
        research_root = (Path(__file__).resolve().parents[1] / "output" / "tasks").resolve()
        if not Path(main_path).resolve().is_relative_to(research_root):
            raise ValueError("ledger must be in isolated task output")
    existing = {row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    if existing - {"pit_interval_qualification_ledger"}:
        raise ValueError("ledger requires a dedicated database")


def create_research_ledger(connection: sqlite3.Connection) -> None:
    """建立隔離研究帳本，呼叫端負責選擇與管理資料庫。"""
    _check_ledger_connection(connection)
    connection.execute("""CREATE TABLE IF NOT EXISTS pit_interval_qualification_ledger (
        symbol TEXT NOT NULL, feature_id TEXT NOT NULL,
        start_date TEXT NOT NULL, end_date TEXT NOT NULL,
        tier TEXT NOT NULL CHECK(tier IN ('A','B','C','D')),
        evidence_id TEXT NOT NULL, reason TEXT NOT NULL,
        CHECK(start_date <= end_date),
        PRIMARY KEY(symbol, feature_id, start_date, end_date)
    )""")
    connection.execute("""CREATE INDEX IF NOT EXISTS pit_interval_lookup
        ON pit_interval_qualification_ledger(symbol, feature_id, start_date, end_date)""")


def append_interval(connection: sqlite3.Connection, item: QualificationInterval) -> None:
    """僅新增無重疊區間，使用 SQLite 寫入鎖避免並行檢查競態。"""
    append_intervals(connection, [item])


def append_intervals(connection: sqlite3.Connection, items: list[QualificationInterval]) -> None:
    """同一交易內新增整批無重疊區間，任一衝突全批回滾。"""
    _check_ledger_connection(connection)
    if connection.in_transaction:
        raise ValueError("caller transaction already active")
    try:
        connection.execute("BEGIN IMMEDIATE")
        for item in items:
            overlap = connection.execute("""SELECT 1 FROM pit_interval_qualification_ledger
                WHERE symbol=? AND feature_id=? AND start_date<=? AND end_date>=? LIMIT 1""",
                (item.symbol, item.feature_id, item.end.isoformat(), item.start.isoformat())).fetchone()
            if overlap:
                raise ValueError("overlapping interval")
            connection.execute("INSERT INTO pit_interval_qualification_ledger VALUES (?, ?, ?, ?, ?, ?, ?)",
                               (item.symbol, item.feature_id, item.start.isoformat(), item.end.isoformat(),
                                item.tier, item.evidence_id, item.reason))
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


def lookup_intervals(connection: sqlite3.Connection, symbol: str, feature_id: str,
                     day: date) -> list[QualificationInterval]:
    """回傳所有符合區間，交由 eligibility 檢查重疊及欄位契約。"""
    rows = connection.execute("""SELECT symbol, feature_id, start_date, end_date, tier,
        evidence_id, reason FROM pit_interval_qualification_ledger
        WHERE symbol=? AND feature_id=? AND start_date<=? AND end_date>=?""",
        (symbol, feature_id, day.isoformat(), day.isoformat())).fetchall()
    return [QualificationInterval(row[0], row[1], date.fromisoformat(row[2]),
                                  date.fromisoformat(row[3]), row[4], row[5], row[6])
            for row in rows]


def coverage(connection: sqlite3.Connection,
             observations: list[tuple[FeatureEligibilityRecord, str, date]], *,
             evidence_verified: Callable[[QualificationInterval], bool] | None = None) -> dict[str, dict[str, int]]:
    """依特徵與年度統計觀測資格，不以列數推斷母體覆蓋率。"""
    result: dict[str, dict[str, int]] = {}
    seen: set[tuple[str, str, date]] = set()
    for record, symbol, day in observations:
        identity = (record.feature_id, symbol, day)
        if identity in seen:
            raise ValueError("duplicate observation")
        seen.add(identity)
        key = f"{record.feature_id}:{day.year}"
        bucket = result.setdefault(key, {"observed": 0, "formal": 0, "research": 0, "unqualified": 0})
        matches = lookup_intervals(connection, symbol, record.feature_id, day)
        formal = eligible(record, matches, symbol, day, formal=True, evidence_verified=evidence_verified)
        research = eligible(record, matches, symbol, day, formal=False, evidence_verified=evidence_verified)
        bucket["observed"] += 1
        bucket["formal"] += int(formal)
        bucket["research"] += int(research)
        bucket["unqualified"] += int(not research)
    return result


def decision_mask(connection: sqlite3.Connection, record: FeatureEligibilityRecord,
                  symbols: list[str], day: date, *, formal: bool,
                  include_proxy: bool = False,
                  evidence_verified: Callable[[QualificationInterval], bool] | None = None) -> tuple[list[int], list[str]]:
    """回傳與輸入股票順序一致的資格遮罩與拒絕原因。"""
    if formal and include_proxy:
        raise ValueError("formal mode cannot include proxy data")
    if len(set(symbols)) != len(symbols):
        raise ValueError("duplicate symbol")
    mask: list[int] = []
    reasons: list[str] = []
    for symbol in symbols:
        matches = lookup_intervals(connection, symbol, record.feature_id, day)
        if not matches:
            reason = "missing_interval"
        elif len(matches) != 1:
            reason = "overlapping_intervals"
        elif not eligible(record, matches, symbol, day, formal=formal, include_proxy=include_proxy,
                          evidence_verified=evidence_verified):
            reason = "ineligible_feature_or_tier"
        else:
            reason = "eligible"
        mask.append(int(reason == "eligible"))
        reasons.append(reason)
    return mask, reasons
