"""僅為一般個股研究組合有界長歷史，不改寫原報告或保存快照。"""

from __future__ import annotations

from dataclasses import dataclass, replace
from collections.abc import Mapping
from datetime import date
from app_module.stock_chart_history_service import (
    StockChartHistoryPoint, StockChartHistoryResult,
    stock_chart_comparison_index_identity_sha256,
)
from app_module.stock_research_report_dtos import (
    StockPricePointDTO,
    StockResearchReportDTO,
    StockTechnicalHistoryRowDTO,
    stock_technical_history_row_fingerprint_sha256,
    technical_history_saved_scope_limitation,
)
from app_module.stock_research_report_provider_adapters import stock_price_row_fingerprint_sha256


class StockChartHistoryProjectionError(ValueError):
    """長歷史不能與本次報告安全對齊。"""


@dataclass(frozen=True)
class StockChartHistoryProjection:
    """圖表專用報告副本及不繪製的指標暖機列。"""

    report: StockResearchReportDTO
    indicator_source_points: tuple[StockPricePointDTO, ...]
    source_identity_sha256: str
    limitations: tuple[str, ...]
    comparison_index_status: str = "unavailable"
    comparison_index_dates: tuple[str, ...] = ()
    comparison_gap_dates: tuple[str, ...] = ()
    comparison_index_identity_sha256: str = ""


def project_current_chart_history(
    report: StockResearchReportDTO,
    history: StockChartHistoryResult,
    *,
    scope: Mapping[str, object],
    saved_projection_snapshot: bool,
    cutoff_date: str,
) -> StockChartHistoryProjection:
    """核對完整重疊價格及 MA，失配時拒絕整段擴充。"""

    if saved_projection_snapshot or report.saved_technical_chart_json:
        raise StockChartHistoryProjectionError("saved_projection_forbidden")
    if technical_history_saved_scope_limitation(report.research_context):
        raise StockChartHistoryProjectionError("saved_report_scope")
    if technical_history_saved_scope_limitation(scope):
        raise StockChartHistoryProjectionError("saved_requested_scope")
    if any(
        str(context.get(key, "") or "").strip()
        for context in (scope, report.research_context)
        for key in ("result_id", "source_snapshot_id", "source_snapshot_hash")
    ):
        raise StockChartHistoryProjectionError("saved_identity_present")
    if not (
        str(scope.get("source_kind", "")) == "explicit_latest_stock_research"
        or str(scope.get("ml_scope_mode", "")) == "current_stock_research"
    ):
        raise StockChartHistoryProjectionError("current_scope_unconfirmed")
    if (
        history.stock_code != report.stock_code
        or history.cutoff_date != cutoff_date
        or report.as_of != cutoff_date
        or history.source_id != "sqlite.daily_prices"
        or history.available_at is not None
        or history.historical_pit_eligible is not False
    ):
        raise StockChartHistoryProjectionError("history_identity_mismatch")
    if not report.price_points or not history.points:
        raise StockChartHistoryProjectionError("no_report_price_overlap")

    all_history = (*history.warmup_points, *history.points)
    history_dates = tuple(point.data_date for point in all_history)
    if history_dates != tuple(sorted(set(history_dates))) or any(day > cutoff_date for day in history_dates):
        raise StockChartHistoryProjectionError("invalid_history_dates")
    display_by_date = {point.data_date: point for point in history.points}
    original_by_date = {point.data_date: point for point in report.price_points}
    if len(original_by_date) != len(report.price_points):
        raise StockChartHistoryProjectionError("duplicate_report_price_date")
    if report.price_points[-1].data_date != history.points[-1].data_date:
        raise StockChartHistoryProjectionError("latest_price_date_mismatch")
    index_status = history.comparison_index_status
    index_dates = history.comparison_index_dates
    gap_dates = history.comparison_gap_dates
    if index_status not in {"observed", "empty", "partial", "unavailable"}:
        raise StockChartHistoryProjectionError("invalid_index_comparison_status")
    for sequence in (index_dates, gap_dates):
        if sequence != tuple(sorted(set(sequence))):
            raise StockChartHistoryProjectionError("invalid_index_comparison_dates")
        for day in sequence:
            try:
                valid = date.fromisoformat(day).isoformat() == day
            except (TypeError, ValueError):
                valid = False
            if not valid or not history.points[0].data_date <= day <= history.points[-1].data_date:
                raise StockChartHistoryProjectionError("invalid_index_comparison_date")
    if index_status in {"empty", "unavailable"} and (index_dates or gap_dates):
        raise StockChartHistoryProjectionError("inconsistent_index_comparison_status")
    expected_gaps = set(index_dates) - set(display_by_date)
    if not set(gap_dates).issubset(expected_gaps):
        raise StockChartHistoryProjectionError("invalid_index_comparison_gaps")
    if index_status == "observed" and set(gap_dates) != expected_gaps:
        raise StockChartHistoryProjectionError("incomplete_index_comparison_gaps")
    expected_identity = stock_chart_comparison_index_identity_sha256(
        index_status, index_dates, gap_dates,
        history.points[0].data_date, history.points[-1].data_date,
    )
    if history.comparison_index_identity_sha256 != expected_identity:
        raise StockChartHistoryProjectionError("index_comparison_identity_mismatch")
    fields = ("open_price", "high_price", "low_price", "close_price", "volume", "turnover")
    for original in report.price_points:
        fresh = display_by_date.get(original.data_date)
        if fresh is None or original.source_id != history.source_id:
            raise StockChartHistoryProjectionError("price_source_or_date_mismatch")
        if any(getattr(original, field) != getattr(fresh, field) for field in fields):
            raise StockChartHistoryProjectionError("price_row_mismatch")
        if original.source_snapshot_hash and original.source_snapshot_hash != fresh.row_identity_sha256:
            raise StockChartHistoryProjectionError("price_row_hash_mismatch")

    original_technical = {row.data_date: row for row in report.technical_history}
    if len(original_technical) != len(report.technical_history):
        raise StockChartHistoryProjectionError("duplicate_report_technical_date")
    for day, technical_row in original_technical.items():
        fresh = display_by_date.get(day)
        if fresh is None or (
            technical_row.source_id != fresh.technical_source_id
            or technical_row.ma20 != fresh.ma20
            or technical_row.ma60 != fresh.ma60
            or technical_row.available_at != fresh.technical_available_at_raw
            or technical_row.source_row_hash != fresh.technical_row_identity_sha256
        ):
            raise StockChartHistoryProjectionError("technical_row_mismatch")

    def price_point(point: StockChartHistoryPoint) -> StockPricePointDTO:
        original = original_by_date.get(point.data_date)
        if original is not None:
            return original
        try:
            canonical_hash = stock_price_row_fingerprint_sha256(
                stock_code=report.stock_code, data_date=point.data_date,
                open_price=point.open_price, high_price=point.high_price,
                low_price=point.low_price, close_price=point.close_price,
                volume=point.volume, turnover=point.turnover,
            )
        except ValueError:
            canonical_hash = ""
        if canonical_hash and canonical_hash != point.row_identity_sha256:
            raise StockChartHistoryProjectionError("history_price_hash_mismatch")
        return StockPricePointDTO(
            data_date=point.data_date, open_price=point.open_price,
            high_price=point.high_price, low_price=point.low_price,
            close_price=point.close_price, volume=point.volume, turnover=point.turnover,
            source_id=history.source_id, source_snapshot_hash=canonical_hash, quality="unknown",
        )

    prices = tuple(price_point(point) for point in history.points)
    technical: list[StockTechnicalHistoryRowDTO] = []
    for point in history.points:
        if not point.technical_source_id and not point.technical_row_identity_sha256:
            continue
        if point.technical_source_id != "sqlite.technical_indicators":
            raise StockChartHistoryProjectionError("technical_source_mismatch")
        expected_hash = stock_technical_history_row_fingerprint_sha256(
            stock_code=report.stock_code, source_id=point.technical_source_id,
            data_date=point.data_date, ma20=point.ma20, ma60=point.ma60,
            available_at=point.technical_available_at_raw,
        )
        if expected_hash != point.technical_row_identity_sha256:
            raise StockChartHistoryProjectionError("technical_row_hash_mismatch")
        technical.append(original_technical.get(point.data_date) or StockTechnicalHistoryRowDTO(
            stock_code=report.stock_code, source_id=point.technical_source_id,
            data_date=point.data_date, source_row_hash=expected_hash,
            ma20=point.ma20, ma60=point.ma60, available_at=point.technical_available_at_raw,
        ))
    warmed = tuple(price_point(point) for point in history.warmup_points) + prices
    # 延伸列只證明本次唯讀 SQLite rowset；不能沿用原報告可能帶有的
    # 來源可得時間或品質評級，替較早日期的資料背書。
    sources = tuple(
        replace(
            source,
            quality="unknown",
            available_at="",
            freshness="unknown",
            historical_pit_eligible=False,
            limitations=(*source.limitations, "長歷史延伸列的來源品質與可得時間未核驗。"),
        )
        if source.source_id in {"sqlite.daily_prices", "sqlite.technical_indicators"}
        else source
        for source in report.sources
    )
    extended_report = replace(
        report, price_points=prices, technical_history=tuple(technical), sources=sources
    )
    return StockChartHistoryProjection(
        report=extended_report,
        indicator_source_points=warmed,
        source_identity_sha256=history.source_identity_sha256,
        limitations=history.limitations,
        comparison_index_status=index_status,
        comparison_index_dates=index_dates,
        comparison_gap_dates=gap_dates,
        comparison_index_identity_sha256=history.comparison_index_identity_sha256,
    )
