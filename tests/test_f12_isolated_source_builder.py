"""在明示 C:/t 隔離根建立新的完整 F12 合成來源。"""
import hashlib
import json
import os
from pathlib import Path

import pytest

pytest_plugins = ('test_daily_market_technical_official_disposition_bundle_v1',)

from app_module.daily_market_monthly_revenue_yoy_index_v1 import DailyMarketMonthlyRevenueYoyIndexSessionV1
from app_module.daily_market_technical_official_disposition_query_reader_v1 import open_daily_market_technical_official_disposition_bundle_session_v1
from data_module.daily_market_monthly_revenue_read_session_v1 import MAX_CODES_PER_BATCH
from tests.f12_fixture_paths import validate_f12_build_root
from tests.test_daily_market_monthly_revenue_read_session_v1 import _seed_provider
from tests.test_monthly_revenue_snapshot_harvester import MOPS_SAMPLE_HTML


@pytest.fixture(scope='module', autouse=True)
def _explicit_build_root():
    requested = os.environ.get('F12_BUILD_ROOT', '').strip()
    if not requested:
        pytest.skip('需明示新的 F12_BUILD_ROOT 才建立隔離合成來源')
    validate_f12_build_root(requested, must_exist=False)


def test_build_f12_isolated_source(bundle_fixture, monkeypatch):
    root = validate_f12_build_root(os.environ['F12_BUILD_ROOT'], must_exist=True)
    assert bundle_fixture.qa_root == root / 'f17'
    # 正式 reader 同時驗證 DATA_ROOT；不可繼承經 junction 的任務輸出路徑。
    # 此目錄與來源、快照互為兄弟，仍由相同的正式 protected-root guard 驗證。
    protected_data = root / 'protected-data'
    protected_data.mkdir(exist_ok=False)
    monkeypatch.setenv('DATA_ROOT', str(protected_data))
    session = open_daily_market_technical_official_disposition_bundle_session_v1(
        bundle_output_root=bundle_fixture.bundle_root,
        bundle_identity_sha256=bundle_fixture.reference.bundle_identity_sha256,
        expected_manifest_sha256=bundle_fixture.reference.manifest_sha256,
        row_scope_filter=('included_processed', 'included_pending', 'excluded'),
    )
    codes = session.verified_declared_stock_codes()
    assert len(codes) == 258 and codes[-1] == '9999'
    html = MOPS_SAMPLE_HTML.replace('<td>2330</td>', '<td>1000</td>', 1)
    provider = _seed_provider(root / 'monthly-provider', html=html)
    index_session = DailyMarketMonthlyRevenueYoyIndexSessionV1.open(
        provider, snapshot_root=root / 'monthly-source-snapshot',
        stock_codes=codes, cutoff_at=session.query.decision_cutoff,
    )
    for offset in range(0, len(codes), MAX_CODES_PER_BATCH):
        index_session.load_batch(codes[offset:offset + MAX_CODES_PER_BATCH])
    index = index_session.finish()
    assert index.is_reader_issued and index.declared_stock_codes == codes
    assert index.entries[0].projected_fact.state == 'observed'
    assert index.entries[-1].projected_fact.state == 'unknown'
    reference = index_session.archive_source(root / 'monthly-source-archive')
    reference_path = root / 'monthly-source-reference.json'
    with reference_path.open('x', encoding='utf-8') as handle:
        handle.write(reference.to_json())
    receipt = {
        'schema': 'f12-isolated-synthetic-source.v1', 'root': str(root),
        'bundle_identity_sha256': bundle_fixture.reference.bundle_identity_sha256,
        'bundle_manifest_sha256': bundle_fixture.reference.manifest_sha256,
        'monthly_reference_sha256': hashlib.sha256(reference_path.read_bytes()).hexdigest(),
        'declared_count': len(codes),
    }
    with (root / 'f12-fixture-receipt.json').open('x', encoding='utf-8') as handle:
        json.dump(receipt, handle, sort_keys=True)


def test_f12_build_root_rejects_unapproved_path():
    with pytest.raises(ValueError):
        validate_f12_build_root(r'C:\t\not-an-approved-task\synthetic_main_42f484b9f27b47328b7d268a866cc755', must_exist=False)
