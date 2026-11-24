from decimal import Decimal
import sqlite3

import pytest
from tests.screener_formal_monthly_fixtures import seed_formal_yoy_rows

pytest_plugins = (
    "test_daily_market_technical_official_disposition_revenue_query_reader_v1",
    "test_daily_market_technical_official_disposition_revenue_query_v2",
)


@pytest.mark.parametrize("version", [1, 2])
def test_formal_quality_gates_full_query_and_pages_before_unknown_or_policy(tmp_path, request, version):
    if version == 1:
        context = request.getfixturevalue("revenue_context")
        source = context.session
        monthly = context.index_session
    else:
        context = request.getfixturevalue("revenue_index_environment")
        ma = request.getfixturevalue("ma_context")
        monthly = context.session
        source = ma.session.with_monthly_revenue_yoy_index_v2(monthly)

    index = monthly.index
    source_fact = next(entry.source_fact for entry in index.entries if entry.stock_code == "1000")
    current, comparator = source_fact.current, source_fact.comparator
    assert current is not None and comparator is not None
    db_path = tmp_path / "formal.sqlite"
    seed_formal_yoy_rows(db_path, current, comparator)
    def previous_month(period):
        year, month = int(period[:4]), int(period[5:])
        return f"{year - int(month == 1):04d}-{(month - 2) % 12 + 1:02d}"
    formal_period = previous_month(current.period)
    with sqlite3.connect(db_path) as connection:
        connection.execute("UPDATE fundamental_monthly_revenues SET period=?, revenue=?, source_version=? WHERE period=?",
                           (formal_period, str(comparator.revenue / Decimal(1000) * 2), "independent-formal-current", current.period))
        connection.execute("UPDATE fundamental_monthly_revenues SET period=? WHERE period=?",
                           (previous_month(comparator.period), comparator.period))
        connection.executemany("INSERT INTO fundamental_monthly_revenues VALUES (?, ?, ?, ?, ?, ?, ?)", [
            ("1001", formal_period, "formal-1001-current", "observed", current.period + "-01", "250", current.source),
            ("1001", previous_month(comparator.period), "formal-1001-prior", "observed", comparator.period + "-01", "100", current.source),
            ("1002", formal_period, "formal-1002-late", "observed", "2026-10-08", "300", current.source),
        ])
    qualified = source.with_formal_monthly_quality(db_path)
    make_query = qualified.create_revenue_query_v1 if version == 1 else qualified.create_revenue_query_v2
    execute = qualified.execute_revenue_query_v1 if version == 1 else qualified.execute_revenue_query_v2
    if version == 1:
        from app_module.daily_market_technical_official_disposition_ma_query_v1 import DailyMarketTechnicalOfficialDispositionMaSortClauseV1 as SortClause
    else:
        from app_module.daily_market_technical_official_disposition_revenue_query_v2 import DailyMarketTechnicalOfficialDispositionRevenueSortClauseV2 as SortClause
    query = make_query(minimum_yoy_percent=Decimal("50"), ma_states=("unknown",),
                       condition_combine_mode="OR", unknown_policy="include",
                       sort_clauses=(SortClause("monthly_revenue_yoy_percent", "desc"), SortClause("stock_code", "asc")))
    result = execute(query)
    assert result.counts.declared_count == len(index.declared_stock_codes)
    assert [key.stock_code for key in result.ordered_sort_keys] == ["1001", "1000"]
    page_row = result.read_page(1, 1).rows[0]
    assert page_row.stock_code == "1000"
    assert page_row.formal_monthly_fact is not None and page_row.formal_monthly_fact.current is not None
    assert page_row.formal_monthly_fact.current.period == formal_period != current.period
    assert page_row.formal_monthly_fact.growth_percent == Decimal("100")
    assert page_row.revenue_condition_truth == "match"
    formal_only = result.read_page(0, 1).rows[0]
    assert formal_only.stock_code == "1001" and formal_only.monthly_entry.projected_fact.state == "unknown"
    assert formal_only.formal_monthly_fact is not None and formal_only.formal_monthly_fact.growth_percent == Decimal("150")
    assert formal_only.revenue_condition_truth == "match"
    quality_pin = dict(result.source_pins)["monthly_formal_quality_identity_sha256"]

    with sqlite3.connect(db_path) as connection:
        connection.execute("UPDATE fundamental_monthly_revenues SET quality='degraded'")
    degraded = source.with_formal_monthly_quality(db_path)
    execute_degraded = degraded.execute_revenue_query_v1 if version == 1 else degraded.execute_revenue_query_v2
    blocked = execute_degraded(query)
    assert blocked.counts.visible_count == 0
    assert blocked.counts.hard_eligible_count == 0
    assert dict(blocked.source_pins)["monthly_formal_quality_identity_sha256"] != quality_pin
    browse_query = (degraded.create_revenue_query_v1 if version == 1 else degraded.create_revenue_query_v2)(
        minimum_yoy_percent=None,
    )
    browse = execute_degraded(browse_query)
    assert "1000" not in {key.stock_code for key in browse.ordered_sort_keys}
    # V2 fixture's F17 scope also excludes the explicit excluded source row.
    assert browse.counts.visible_count == len(index.declared_stock_codes) - (2 if version == 1 else 3)
    # Existing result is pinned to the earlier read snapshot, never silently updated.
    assert [row.stock_code for row in result.read_page(0, 1).rows] == ["1001"]
