from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app_module.stock_chart_history_projection import (
    StockChartHistoryProjectionError,
    project_current_chart_history,
)
from app_module.stock_chart_history_service import (
    StockChartHistoryReadService, stock_chart_comparison_index_identity_sha256,
)
from app_module.stock_research_report_dtos import (
    StockPricePointDTO, StockResearchReportDTO, StockReportSourceDTO,
)
from tests.test_stock_chart_history_service import _database


CURRENT = {"source_kind": "explicit_latest_stock_research", "ml_scope_mode": "current_stock_research"}


def _fixture(tmp_path):
    database = tmp_path / "market.sqlite"
    _database(database, rows=150)
    cutoff = (date(2020, 1, 1) + timedelta(days=149)).isoformat()
    history = StockChartHistoryReadService(database).read_history(
        "2330", research_context=CURRENT, saved_projection_snapshot=False,
        cutoff_date=cutoff, limit=8, warmup_points=100,
    )
    original = tuple(
        StockPricePointDTO(
            data_date=row.data_date, open_price=row.open_price, high_price=row.high_price,
            low_price=row.low_price, close_price=row.close_price, volume=row.volume,
            turnover=row.turnover, change=Decimal("1"), source_id=row.source_id,
            source_snapshot_hash=row.row_identity_sha256,
        )
        for row in history.points[-3:]
    )
    report = StockResearchReportDTO(
        stock_code="2330", as_of=cutoff, price_points=original, research_context=CURRENT,
        sources=(StockReportSourceDTO(
            source_id="sqlite.daily_prices", source_label="日價格", available_at=cutoff,
            quality="observed", freshness="current", historical_pit_eligible=True,
        ), StockReportSourceDTO(
            source_id="sqlite.technical_indicators", source_label="技術指標",
            data_as_of=cutoff,
        )),
    )
    return report, history, cutoff


def test_extension_keeps_original_rows_and_separate_warmup(tmp_path):
    report, history, cutoff = _fixture(tmp_path)
    result = project_current_chart_history(
        report, history, scope=CURRENT, saved_projection_snapshot=False, cutoff_date=cutoff,
    )

    assert len(result.report.price_points) == 8
    assert result.report.price_points[-3:] == report.price_points
    assert result.report.price_points[0].quality == "unknown"
    assert result.report.price_points[0].available_at == ""
    assert len(result.indicator_source_points) == 108
    assert result.indicator_source_points[-8:] == result.report.price_points
    assert result.source_identity_sha256 == history.source_identity_sha256
    assert any("歷史 PIT 不合格" in line for line in result.limitations)
    assert len(result.report.technical_history) == 8
    assert all(row.source_id == "sqlite.technical_indicators" for row in result.report.technical_history)
    assert len(report.price_points) == 3 and report.technical_history == ()
    assert result.report.sources[0].available_at == ""
    assert result.report.sources[0].quality == "unknown"
    assert result.report.sources[0].historical_pit_eligible is False
    assert report.sources[0].available_at == cutoff


def test_index_gaps_are_separate_from_price_rows_and_identity_is_checked(tmp_path):
    report, history, cutoff = _fixture(tmp_path)
    gap = history.points[2].data_date
    prices = (*history.points[:2], *history.points[3:])
    observed = (gap, prices[-1].data_date)
    identity = stock_chart_comparison_index_identity_sha256(
        "observed", observed, (gap,), prices[0].data_date, prices[-1].data_date,
    )
    history = replace(history, points=prices, comparison_index_status="observed",
                      comparison_index_dates=observed, comparison_gap_dates=(gap,),
                      comparison_index_identity_sha256=identity)
    projection = project_current_chart_history(report, history, scope=CURRENT,
                                                saved_projection_snapshot=False, cutoff_date=cutoff)
    assert projection.comparison_gap_dates == (gap,)
    assert gap not in {point.data_date for point in projection.report.price_points}
    assert gap not in {point.data_date for point in projection.indicator_source_points}
    assert len(report.price_points) == 3
    with pytest.raises(StockChartHistoryProjectionError, match="identity_mismatch"):
        project_current_chart_history(report, replace(history, comparison_index_identity_sha256="0" * 64),
                                      scope=CURRENT, saved_projection_snapshot=False, cutoff_date=cutoff)


@pytest.mark.parametrize("field,value", [
    ("close_price", Decimal("999")), ("volume", 77), ("turnover", Decimal("1")),
])
def test_extension_rejects_conflicting_overlap(tmp_path, field, value):
    report, history, cutoff = _fixture(tmp_path)
    changed = replace(report.price_points[-1], **{field: value})
    report = replace(report, price_points=(*report.price_points[:-1], changed))
    with pytest.raises(StockChartHistoryProjectionError, match="price_row_mismatch"):
        project_current_chart_history(report, history, scope=CURRENT,
                                      saved_projection_snapshot=False, cutoff_date=cutoff)


@pytest.mark.parametrize("scope,saved", [
    ({"source_kind": "recommendation", "result_id": "saved"}, False),
    (CURRENT, True),
    ({}, False),
    ({**CURRENT, "source_snapshot_id": "saved"}, False),
])
def test_extension_rejects_saved_or_unconfirmed_scope(tmp_path, scope, saved):
    report, history, cutoff = _fixture(tmp_path)
    with pytest.raises(StockChartHistoryProjectionError):
        project_current_chart_history(report, history, scope=scope,
                                      saved_projection_snapshot=saved, cutoff_date=cutoff)


def test_extension_rejects_change_to_technical_overlap(tmp_path):
    report, history, cutoff = _fixture(tmp_path)
    extended = project_current_chart_history(report, history, scope=CURRENT,
                                             saved_projection_snapshot=False, cutoff_date=cutoff)
    report = replace(report, technical_history=extended.report.technical_history[-3:])
    changed = replace(history.points[-1], ma20=Decimal("999"))
    history = replace(history, points=(*history.points[:-1], changed))
    with pytest.raises(StockChartHistoryProjectionError, match="technical_row_mismatch"):
        project_current_chart_history(report, history, scope=CURRENT,
                                      saved_projection_snapshot=False, cutoff_date=cutoff)


def test_extension_rejects_stale_or_wrong_stock_history(tmp_path):
    report, history, cutoff = _fixture(tmp_path)
    for mismatched in (replace(history, cutoff_date="2020-05-28"), replace(history, stock_code="2317")):
        with pytest.raises(StockChartHistoryProjectionError, match="history_identity_mismatch"):
            project_current_chart_history(report, mismatched, scope=CURRENT,
                                          saved_projection_snapshot=False, cutoff_date=cutoff)
