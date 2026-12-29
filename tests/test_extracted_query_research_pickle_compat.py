"""Legacy pickle entry points for extracted query and research value objects."""
import pickle
from pathlib import Path

from app_module import daily_market_technical_official_disposition_query_reader_v1 as reader
from ml_module import current_restated_research_bridge as bridge
from tests.test_daily_market_technical_official_disposition_composite_query_v1 import _base_counts


def test_query_counts_and_errors_roundtrip_with_legacy_module_identity():
    values = (
        reader.DailyMarketTechnicalOfficialDispositionTruthCountsV1(1, 2, 3, 4, 5),
        reader.DailyMarketTechnicalOfficialDispositionMembershipCountsV1(1, 2),
        reader.DailyMarketTechnicalOfficialDispositionRuleStateCountsV1('rule', 1, 2, 3),
        _base_counts(),
        reader.DailyMarketTechnicalOfficialDispositionQueryReaderV1Error('example'),
        reader.DailyMarketTechnicalOfficialDispositionQueryReaderV1Cancelled('cancelled'),
    )
    for value in values:
        assert type(value).__module__ == reader.__name__
        restored = pickle.loads(pickle.dumps(value, protocol=4))
        assert type(restored) is type(value)
        if isinstance(value, Exception):
            assert restored.args == value.args
        else:
            assert restored == value


def test_research_invocation_roundtrips_with_legacy_module_identity():
    digest_fields = (
        'source_context_sha256', 'outcome_receipt_sha256', 'raw_publication_manifest_sha256',
        'raw_dataset_manifest_sha256', 'outcome_feature_registry_sha256',
        'b_consumption_receipt_sha256', 'b_candidate_manifest_sha256',
        'b_adapted_manifest_sha256', 'b_feature_registry_sha256',
        'model_manifest_sha256', 'model_bundle_sha256',
    )
    kwargs = {name: 'a' * 64 for name in digest_fields}
    kwargs.update(
        source_context_path=Path('source'), outcome_receipt_path=Path('outcome'),
        b_consumption_receipt_path=Path('receipt'), model_manifest_path=Path('model'),
        current_symbols=('2330',), current_event_date='2026-01-02',
        b_current_observation_freeze='2026-01-02T12:00:00+08:00',
        inference_at=None, output_root=Path('output'),
    )
    value = bridge.CurrentRestatedResearchInvocation(**kwargs)
    assert type(value).__module__ == bridge.__name__
    restored = pickle.loads(pickle.dumps(value, protocol=4))
    assert type(restored) is type(value)
    assert restored == value
    error = bridge.CurrentRestatedResearchError('example')
    assert type(error).__module__ == bridge.__name__
    assert type(pickle.loads(pickle.dumps(error, protocol=4))) is type(error)
