from decimal import Decimal

pytest_plugins = ("test_daily_market_technical_official_disposition_revenue_archived_source_v3",)

from app_module.daily_market_technical_official_disposition_revenue_archived_source_v3 import (
    open_daily_market_technical_official_disposition_revenue_archived_bundle_source_v3,
)
from app_module.daily_market_technical_official_disposition_revenue_query_v2 import (
    DailyMarketTechnicalOfficialDispositionRevenueSortClauseV2,
)
from tests.test_daily_market_technical_official_disposition_revenue_archived_source_v3 import _reopen
from tests.test_daily_market_technical_official_disposition_revenue_source_v2 import _PROTECTED_ROOTS, _ROW_SCOPES
from tests.screener_formal_monthly_fixtures import seed_formal_yoy_rows


def test_archived_source_keeps_formal_quality_across_recipe_and_reopen(archive_environment):
    env = archive_environment
    source_fact = env.exact.page.rows[0].monthly_entry.source_fact
    current, comparator = source_fact.current, source_fact.comparator
    assert current is not None and comparator is not None and current.stock_code == "1000"
    formal = env.temp / "formal.sqlite"
    seed_formal_yoy_rows(formal, current, comparator)
    opened = open_daily_market_technical_official_disposition_revenue_archived_bundle_source_v3(
        archive_parent=env.temp / "quality-archive", archived_reference_artifact_root=env.root4,
        archived_artifact_id="quality-archive", bundle_output_root=env.bundle.bundle_root,
        bundle_identity_sha256=env.bundle.reference.bundle_identity_sha256,
        expected_manifest_sha256=env.bundle.reference.manifest_sha256,
        row_scope_filter=_ROW_SCOPES, operation_root=env.temp / "quality-operation",
        monthly_provider=env.provider, daily_monthly_cohort_reader=env.reader,
        monthly_reference_artifact_root=env.root3, artifact_id="quality-original",
        protected_roots=_PROTECTED_ROOTS, ma_states=("unknown",), minimum_yoy_percent=Decimal("0"),
        condition_combine_mode="OR", unknown_policy="include",
        sort_clauses=(DailyMarketTechnicalOfficialDispositionRevenueSortClauseV2("stock_code", "asc"),),
        page_index=0, page_size=8, formal_monthly_quality_database=formal,
    )
    try:
        recipe = opened.saved_recipe
        assert [row.stock_code for row in opened.page.rows] == ["1000"]
        assert recipe.base_recipe.monthly_formal_quality_identity_sha256 is not None
        assert recipe.with_page(0, 1).base_recipe.monthly_formal_quality_identity_sha256 == recipe.base_recipe.monthly_formal_quality_identity_sha256
        reopened = _reopen(env, recipe, artifact_id="quality-reopen", formal_monthly_quality_database=formal)
        try:
            assert [row.stock_code for row in reopened.page.rows] == ["1000"]
            assert reopened.saved_recipe.to_json() == recipe.to_json()
        finally:
            reopened.close()
    finally:
        opened.close()
