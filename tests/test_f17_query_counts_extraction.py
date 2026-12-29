import pytest

from app_module import daily_market_technical_official_disposition_query_common_v1 as common
from app_module import daily_market_technical_official_disposition_query_counts_v1 as counts
from app_module import daily_market_technical_official_disposition_query_reader_v1 as reader
from app_module.daily_market_technical_universe_v4_query import DailyMarketTechnicalUniverseV4Counts


def test_three_valued_combination_preserves_unknown_and_not_evaluated():
    assert counts._three_valued_combine(("match", "unknown"), "AND") == "unknown"
    assert counts._three_valued_combine(("no_match", "unknown"), "AND") == "no_match"
    assert counts._three_valued_combine(("no_match", "not_evaluated"), "OR") == "not_evaluated"
    assert counts._three_valued_combine(("match", "not_evaluated"), "OR") == "match"


def test_counts_use_same_public_error_type_and_reject_invalid_population():
    assert reader.DailyMarketTechnicalOfficialDispositionQueryCountsV1 is counts.DailyMarketTechnicalOfficialDispositionQueryCountsV1
    assert reader.DailyMarketTechnicalOfficialDispositionQueryReaderV1Error is common.DailyMarketTechnicalOfficialDispositionQueryReaderV1Error
    population = DailyMarketTechnicalUniverseV4Counts(
        declared_count=1, included_count=1, excluded_count=0,
        processed_count=1, pending_count=0, missing_data_count=0,
        missing_data_pending_count=0,
    )
    with pytest.raises(reader.DailyMarketTechnicalOfficialDispositionQueryReaderV1Error, match="query_counts_invalid"):
        counts.DailyMarketTechnicalOfficialDispositionQueryCountsV1(
            population=population, unknown_rule_stock_count=2, rule_state_counts=(),
            market_state_counts=(), disposal_state_counts=(), truth_counts=(),
            membership_counts=(), matching_count=0,
        )
