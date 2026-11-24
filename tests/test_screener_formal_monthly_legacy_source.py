from decimal import Decimal
from pathlib import Path
import sqlite3

import pytest

pytest_plugins = ("test_daily_market_technical_official_disposition_revenue_source_v1",)

from app_module.daily_market_technical_official_disposition_revenue_source_v1 import (
    DailyMarketTechnicalOfficialDispositionRevenueSavedRecipeV1,
    DailyMarketTechnicalOfficialDispositionRevenueSourceV1Error,
    open_daily_market_technical_official_disposition_revenue_bundle_source_v1,
    reopen_daily_market_technical_official_disposition_revenue_from_recipe_v1,
)
from tests.screener_formal_monthly_fixtures import seed_formal_yoy_rows


def test_legacy_exact_source_keeps_formal_quality_across_recipe_and_reopen(
    bundle_fixture, monthly_source_reference, revenue_context, tmp_path: Path,
):
    source_fact = revenue_context.index_session.index.entries[0].source_fact
    current, comparator = source_fact.current, source_fact.comparator
    assert current is not None and comparator is not None and current.stock_code == "1000"
    formal = tmp_path / "formal.sqlite"
    seed_formal_yoy_rows(formal, current, comparator)
    opened = open_daily_market_technical_official_disposition_revenue_bundle_source_v1(
        bundle_output_root=bundle_fixture.bundle_root, bundle_identity_sha256=bundle_fixture.reference.bundle_identity_sha256,
        expected_manifest_sha256=bundle_fixture.reference.manifest_sha256,
        row_scope_filter=("included_processed", "included_pending", "excluded"),
        monthly_source_reference=monthly_source_reference, operation_root=tmp_path / "original",
        ma_states=("unknown",), minimum_yoy_percent=Decimal("0"), condition_combine_mode="OR",
        unknown_policy="include", formal_monthly_quality_database=formal,
    )
    try:
        recipe = DailyMarketTechnicalOfficialDispositionRevenueSavedRecipeV1.from_json(opened.saved_recipe.to_json())
        assert recipe.monthly_formal_quality_identity_sha256 == dict(opened.result.source_pins)["monthly_formal_quality_identity_sha256"]
        assert [row.stock_code for row in opened.page.rows] == ["1000"]
        with pytest.raises(DailyMarketTechnicalOfficialDispositionRevenueSourceV1Error, match="formal_quality_database_required"):
            reopen_daily_market_technical_official_disposition_revenue_from_recipe_v1(recipe, operation_root=tmp_path / "missing")
        reopened = reopen_daily_market_technical_official_disposition_revenue_from_recipe_v1(
            recipe, operation_root=tmp_path / "reopened", formal_monthly_quality_database=formal)
        try:
            assert [row.stock_code for row in reopened.page.rows] == ["1000"]
            assert reopened.saved_recipe.to_json() == recipe.to_json()
        finally:
            reopened.close()
        with sqlite3.connect(formal) as connection:
            connection.execute("UPDATE fundamental_monthly_revenues SET quality='degraded'")
        with pytest.raises(DailyMarketTechnicalOfficialDispositionRevenueSourceV1Error, match="formal_quality_changed_or_unbound"):
            reopen_daily_market_technical_official_disposition_revenue_from_recipe_v1(
                recipe, operation_root=tmp_path / "changed", formal_monthly_quality_database=formal)
    finally:
        opened.close()
