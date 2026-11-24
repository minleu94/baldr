from decimal import Decimal
from pathlib import Path
import sqlite3

import pytest

pytest_plugins = ("test_daily_market_technical_official_disposition_bundle_v1",)

from app_module.daily_market_monthly_revenue_yoy_index_v2 import DailyMarketMonthlyRevenueYoyIndexSessionV2
from app_module.daily_market_technical_official_disposition_revenue_source_v2 import (
    DailyMarketTechnicalOfficialDispositionRevenueSavedRecipeV2,
    DailyMarketTechnicalOfficialDispositionRevenueSourceV2Error,
    reopen_daily_market_technical_official_disposition_revenue_from_recipe_v2,
)
from tests.test_baldr_completion_p03_sources import CUTOFF
from tests.test_daily_market_technical_official_disposition_revenue_query_v2 import _daily_f17_environment
from tests.test_daily_market_technical_official_disposition_revenue_source_v2 import _open_bundle, _PROTECTED_ROOTS
from tests.screener_formal_monthly_fixtures import seed_formal_yoy_rows


def test_formal_quality_is_pinned_across_exact_source_recipe_and_reopen(bundle_fixture, tmp_path: Path):
    provider, reader, _, _, _ = _daily_f17_environment(tmp_path / "daily")
    probe = DailyMarketMonthlyRevenueYoyIndexSessionV2.open(
        provider, daily_monthly_cohort_reader=reader, snapshot_root=tmp_path / "probe",
        stock_codes=("1000",), cutoff_at=CUTOFF,
    )
    try:
        probe.load_batch(("1000",))
        source_fact = probe.finish().entries[0].source_fact
        current, comparator = source_fact.current, source_fact.comparator
        assert current is not None and comparator is not None
    finally:
        probe.close()
    formal = tmp_path / "formal.sqlite"
    seed_formal_yoy_rows(formal, current, comparator)
    artifacts = tmp_path / "artifacts"
    original = _open_bundle(bundle_fixture, provider=provider, reader=reader, operation_root=tmp_path / "original",
                            artifact_root=artifacts, artifact_id="first", formal_monthly_quality_database=formal)
    try:
        recipe = original.saved_recipe
        decoded = DailyMarketTechnicalOfficialDispositionRevenueSavedRecipeV2.from_json(recipe.to_json())
        assert decoded.monthly_formal_quality_identity_sha256 == dict(original.result.source_pins)["monthly_formal_quality_identity_sha256"]
        assert [row.stock_code for row in original.page.rows] == ["1000"]
        common = dict(monthly_provider=provider, daily_monthly_cohort_reader=reader,
                      monthly_reference_artifact_root=artifacts, protected_roots=_PROTECTED_ROOTS,
                      expected_descriptor_sha256=recipe.artifact_descriptor_external_sha256,
                      expected_monthly_source_reference_sha256=recipe.monthly_source_reference_external_sha256)
        with pytest.raises(DailyMarketTechnicalOfficialDispositionRevenueSourceV2Error, match="formal_quality_database_required"):
            reopen_daily_market_technical_official_disposition_revenue_from_recipe_v2(
                decoded, operation_root=tmp_path / "missing", artifact_id="missing", **common)
        reopened = reopen_daily_market_technical_official_disposition_revenue_from_recipe_v2(
            decoded, operation_root=tmp_path / "reopened", artifact_id="reopened",
            formal_monthly_quality_database=formal, **common)
        try:
            assert [row.stock_code for row in reopened.page.rows] == ["1000"]
            assert reopened.saved_recipe.monthly_formal_quality_identity_sha256 == decoded.monthly_formal_quality_identity_sha256
        finally:
            reopened.close()
        with sqlite3.connect(formal) as connection:
            connection.execute("UPDATE fundamental_monthly_revenues SET quality='degraded'")
        with pytest.raises(DailyMarketTechnicalOfficialDispositionRevenueSourceV2Error, match="formal_quality_changed_or_unbound"):
            reopen_daily_market_technical_official_disposition_revenue_from_recipe_v2(
                decoded, operation_root=tmp_path / "changed", artifact_id="changed",
                formal_monthly_quality_database=formal, **common)
    finally:
        original.close()
