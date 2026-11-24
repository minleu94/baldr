"""唯讀核對保存月營收事實與獨立正式資料列，不補寫來源或推定缺失品質。"""

from __future__ import annotations

from contextlib import closing
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
from typing import Literal, Sequence
from zoneinfo import ZoneInfo

from app_module.sqlite_read_only import connect_read_only_sqlite
from app_module.screener_lens_projection import LensResult
from data_module.selection_fact_readers import MAX_STOCK_CODES


@dataclass(frozen=True, slots=True)
class MonthlyQualityRequest:
    stock_code: str
    period: str
    raw_source_version: str
    revenue_twd: Decimal
    source: str = "mops.monthly_revenue_static_snapshot"


@dataclass(frozen=True, slots=True)
class MonthlyQualityResult:
    stock_code: str
    state: Literal["observed", "degraded", "unknown"]
    available_date: str | None
    source_version: str | None
    reason: str
    fact_identity: str | None
    formal_rows_digest: str | None = None
    formal_source: str | None = None


@dataclass(frozen=True, slots=True)
class MonthlyQualitySnapshot:
    decision_date: str
    rows: tuple[MonthlyQualityResult, ...]
    identity_sha256: str
    source_index_identity_sha256: str | None = None

    @property
    def content_identity_sha256(self) -> str:
        """同事實品質於 exact reopen 保持不變，不包含單次工作階段身分。"""
        return _snapshot_identity(self.decision_date, self.rows, None)

    def validate_identity(self) -> None:
        if self.identity_sha256 != _snapshot_identity(self.decision_date, self.rows, self.source_index_identity_sha256):
            raise ValueError("monthly_quality_snapshot_identity_mismatch")


def _snapshot_identity(
    decision_date: str,
    rows: Sequence[MonthlyQualityResult],
    source_index_identity_sha256: str | None,
) -> str:
    payload = [(row.stock_code, row.state, row.available_date, row.source_version, row.reason,
                row.fact_identity, row.formal_rows_digest, row.formal_source) for row in rows]
    return hashlib.sha256(json.dumps([decision_date, source_index_identity_sha256, payload], ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def monthly_quality_fact_identity(request: MonthlyQualityRequest) -> str:
    payload = (request.stock_code, request.period, request.raw_source_version, str(request.revenue_twd), request.source)
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def read_formal_monthly_quality(
    db_path: str | Path, *, decision_date: date, requests: Sequence[MonthlyQualityRequest],
    check_cancel: Callable[[], None] | None = None,
) -> MonthlyQualitySnapshot:
    """以同股、同期間、同單位的精確金額比對正式資料，並保留雙方版本。

    相同 raw 版本優先直接核對；不同批次必須有可得的 observed 正式列，
    且最新可得 observed 版本的數值一致。日期或同日版本歧義均維持未知。
    """
    if len(requests) > MAX_STOCK_CODES or len({item.stock_code for item in requests}) != len(requests):
        raise ValueError("monthly_quality_population_invalid")
    results: list[MonthlyQualityResult] = []
    with closing(connect_read_only_sqlite(db_path)) as connection:
        connection.execute("BEGIN")
        for item in requests:
            if check_cancel is not None:
                check_cancel()
            if (not item.stock_code or not item.raw_source_version or type(item.revenue_twd) is not Decimal
                    or not item.revenue_twd.is_finite()):
                raise ValueError("monthly_quality_request_invalid")
            rows = connection.execute(
                "SELECT source_version, quality, available_date, revenue, source "
                "FROM fundamental_monthly_revenues WHERE stock_code=? AND period=?",
                (item.stock_code, item.period),
            ).fetchall()
            # 僅接受有具名 TWD 千元單位證據的正式來源；不同批次保持獨立來源欄位。
            formal_rows = [row for row in rows if isinstance(row[0], str) and row[4] in {
                item.source, "mops.monthly_revenue_f22_detail_revision",
            }]
            matched = [row for row in formal_rows if row[4] == item.source
                       and row[0].endswith("|snapshot=" + item.raw_source_version)]
            fact_identity = monthly_quality_fact_identity(item)
            row_payload = sorted(json.dumps([None if value is None else str(value) for value in row],
                                            ensure_ascii=False, separators=(",", ":")) for row in formal_rows)
            formal_digest = hashlib.sha256(json.dumps(row_payload, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
            if any(row[1] == "degraded" for row in matched):
                results.append(MonthlyQualityResult(item.stock_code, "degraded", None,
                                                     matched[0][0] if len(matched) == 1 else None,
                                                     "降級列排除", fact_identity, formal_digest,
                                                     item.source if len(matched) == 1 else None))
                continue
            if len(matched) != 1:
                if matched:
                    results.append(MonthlyQualityResult(item.stock_code, "unknown", None, None, "來源版本不唯一", fact_identity, formal_digest))
                    continue
                observed = []
                for row in formal_rows:
                    try:
                        available_day = date.fromisoformat(row[2])
                        amount = Decimal(str(row[3])) * Decimal(1000)
                        if (row[1] == "observed" and available_day.isoformat() == row[2]
                                and available_day <= decision_date and amount.is_finite()):
                            observed.append((available_day, amount, row))
                    except (TypeError, ValueError, InvalidOperation):
                        continue
                if observed:
                    latest_day = max(record[0] for record in observed)
                    latest = [record for record in observed if record[0] == latest_day]
                    if {record[1] for record in latest} == {item.revenue_twd}:
                        selected = min(latest, key=lambda record: (record[2][4], record[2][0]))
                        results.append(MonthlyQualityResult(item.stock_code, "observed", latest_day.isoformat(),
                                                           selected[2][0], "已核對獨立正式批次同股、同期間及同值",
                                                           fact_identity, formal_digest, selected[2][4]))
                        continue
                results.append(MonthlyQualityResult(item.stock_code, "unknown", None, None,
                                                   "無可核對的正式 observed 列或數值有歧義", fact_identity, formal_digest))
                continue
            version, quality, available, revenue, _source = matched[0]
            try:
                available_day = date.fromisoformat(available)
                amount = Decimal(str(revenue)) * Decimal(1000)
                if available_day.isoformat() != available or not amount.is_finite():
                    raise ValueError("monthly_quality_noncanonical")
            except (TypeError, ValueError, InvalidOperation):
                results.append(MonthlyQualityResult(item.stock_code, "unknown", None, version, "日期或金額無法核對", fact_identity, formal_digest, _source))
                continue
            if amount != item.revenue_twd:
                results.append(MonthlyQualityResult(item.stock_code, "unknown", available, version, "來源金額不一致", fact_identity, formal_digest, _source))
            elif quality != "observed" or available_day > decision_date:
                results.append(MonthlyQualityResult(item.stock_code, "unknown", available, version, "品質未知或尚未可得", fact_identity, formal_digest, _source))
            else:
                results.append(MonthlyQualityResult(item.stock_code, "observed", available, version, "已核對正式列", fact_identity, formal_digest, _source))
    if check_cancel is not None:
        check_cancel()
    identity = _snapshot_identity(decision_date.isoformat(), results, None)
    return MonthlyQualitySnapshot(decision_date.isoformat(), tuple(results), identity)


def read_formal_monthly_index_quality(
    db_path: str | Path, index_session: object, *, check_cancel: Callable[[], None] | None = None,
) -> MonthlyQualitySnapshot:
    """對已核驗的 V1／V2 完整月營收索引建立同母體品質快照。

    沒有當期事實、無法確認單位或不屬支援來源的股票均保留為 unknown；
    本快照本身不修改既有查詢、來源內容或 PIT 資格。
    """
    from app_module.daily_market_monthly_revenue_yoy_index_v1 import (
        DailyMarketMonthlyRevenueYoyCompactIndexV1, DailyMarketMonthlyRevenueYoyIndexEntryV1,
        DailyMarketMonthlyRevenueYoyIndexSessionV1,
    )
    from app_module.daily_market_monthly_revenue_yoy_index_v2 import (
        DailyMarketMonthlyRevenueYoyCompactIndexV2, DailyMarketMonthlyRevenueYoyIndexEntryV2,
        DailyMarketMonthlyRevenueYoyIndexSessionV2,
    )

    index: DailyMarketMonthlyRevenueYoyCompactIndexV1 | DailyMarketMonthlyRevenueYoyCompactIndexV2
    entries: tuple[DailyMarketMonthlyRevenueYoyIndexEntryV1, ...] | tuple[DailyMarketMonthlyRevenueYoyIndexEntryV2, ...]
    if type(index_session) is DailyMarketMonthlyRevenueYoyIndexSessionV1:
        index, entries = index_session.validated_index_and_entries()
    elif type(index_session) is DailyMarketMonthlyRevenueYoyIndexSessionV2:
        index, entries = index_session.index, index_session.validated_entries()
    else:
        raise ValueError("monthly_quality_index_session_invalid")
    if tuple(entry.stock_code for entry in entries) != index.declared_stock_codes:
        raise ValueError("monthly_quality_index_population_mismatch")
    decision_date = index.decision_cutoff.astimezone(ZoneInfo("Asia/Taipei")).date()
    requests: list[MonthlyQualityRequest] = []
    missing: dict[str, MonthlyQualityResult] = {}
    for entry in entries:
        if check_cancel is not None:
            check_cancel()
        current = entry.source_fact.current
        if (current is None or current.stock_code != entry.stock_code or current.unit != "TWD"
                or current.source != "mops.monthly_revenue_static_snapshot"
                or not current.raw_source_version):
            missing[entry.stock_code] = MonthlyQualityResult(
                entry.stock_code, "unknown", None, None, "當期來源事實或單位無法核對", None,
            )
            continue
        requests.append(MonthlyQualityRequest(
            current.stock_code, current.period, current.raw_source_version, current.revenue, current.source,
        ))
    checked = read_formal_monthly_quality(db_path, decision_date=decision_date, requests=requests, check_cancel=check_cancel)
    by_code = {row.stock_code: row for row in checked.rows}
    by_code.update(missing)
    rows = tuple(by_code[entry.stock_code] for entry in entries)
    source_identity = index.index_identity_sha256
    return MonthlyQualitySnapshot(
        decision_date.isoformat(), rows, _snapshot_identity(decision_date.isoformat(), rows, source_identity),
        source_identity,
    )


def bind_formal_monthly_quality(result: LensResult, snapshot: MonthlyQualitySnapshot) -> LensResult:
    """將精確核對的品質套用至已啟用月營收門檻的完整組合。"""
    snapshot.validate_identity()
    if not result.revenue_threshold_applied or snapshot.decision_date != result.source.decision_date:
        raise ValueError("monthly_quality_decision_or_threshold_mismatch")
    quality_by_code = {row.stock_code: row for row in snapshot.rows}
    if len(quality_by_code) != len(snapshot.rows) or set(quality_by_code) != {row.stock_code for row in result.candidates}:
        raise ValueError("monthly_quality_population_mismatch")
    candidates = []
    for row in result.candidates:
        quality = quality_by_code[row.stock_code]
        if row.revenue_fact_identity != quality.fact_identity:
            raise ValueError("monthly_quality_fact_identity_mismatch")
        if row.truth == "match" and quality.state == "unknown":
            candidates.append(replace(row, truth="unknown", revenue_quality="unknown",
                                      revenue_available_date=quality.available_date,
                                      warnings=(*row.warnings, quality.reason)))
        else:
            candidates.append(replace(row, revenue_quality=quality.state,
                                      revenue_available_date=quality.available_date,
                                      warnings=(*row.warnings, quality.reason)))
    return replace(result, candidates=tuple(candidates),
                   query_identity=f"{result.query_identity}:monthly-quality:{snapshot.identity_sha256}",
                   expected_match_count=sum(row.truth == "match" for row in candidates))
