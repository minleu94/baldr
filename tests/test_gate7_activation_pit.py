"""PIT 啟動輸入的隔離與來源驗證測試。"""
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from data_module import gate7_activation_pit as pit

TAIPEI = ZoneInfo('Asia/Taipei')


def _write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')


def _fixture(tmp_path, monkeypatch, *, late=False, bad_hash=False):
    root = tmp_path / 'publication'
    day = '2026-12-18'
    archive = root / 'pit_candidate_archive' / day / 'candidate'
    archive.mkdir(parents=True)
    registry, formal, files = [], [], []
    for market in ('twse', 'tpex'):
        definition = pit.OFFICIAL_COMPANY_SOURCE_DEFINITIONS[market]
        raw = market.encode()
        digest = 'sha256:' + sha256(raw).hexdigest()
        name = market + '.json'
        (archive / name).write_bytes(raw)
        files.append({'role': 'raw:' + market, 'relative_path': name, 'archive_file_hash': digest})
        registry.append({'market': definition.market, 'source_id': definition.source_id,
                         'endpoint': definition.endpoint, 'source_hash': digest, 'raw_hash': digest,
                         'license_id': market + '-license', 'license_url': definition.endpoint,
                         'publication_at': '2026-12-17T00:00:00+08:00', 'publication_date': '2026-12-17',
                         'available_at': '2026-12-18T08:31:00+08:00' if late else '2026-12-18T08:13:00+08:00'})
        formal.append({'source_id': definition.source_id, 'endpoint_url': definition.endpoint,
                       'license_code': '1', 'publication_date': '2026-12-17',
                       'json_content_sha256': 'bad' if bad_hash else digest})
    manifest = archive / 'archive_manifest.json'
    publication = archive / 'publication.json'
    _write(manifest, {'archive_id': 'candidate-id', 'files': files})
    _write(publication, {'source_registry': registry})
    sidecar = root / 'pit_sector_membership_formal' / day / 'sidecar.json'
    _write(sidecar, {'manifest': {'source_registry': formal}})
    _write(sidecar.with_name('receipt.json'), {'fixture': True})
    sidecar_hash = 'sha256:' + sha256(sidecar.read_bytes()).hexdigest()
    monkeypatch.setattr(pit, 'consume_formal_pit_sector_sidecar',
                        lambda *a, **kw: {'consumer_verified': True, 'covered_trading_dates': [day],
                                          'selected_archive_ids': ['candidate-id'],
                                          'sidecar_file_hash': sidecar_hash,
                                          'license_scope': {'status': 'machine_scope_verified',
                                                            'formal_acceptance_granted': True, 'license_code': '1'}})
    monkeypatch.setattr(pit, '_readback_pit_candidate_archive',
                        lambda *a, **kw: {'status': 'durable_candidate_readback_verified',
                                          'effective_from': day, 'publication_path': str(publication),
                                          'archive_id': 'candidate-id'})
    return root


def test_staging_create_only(tmp_path, monkeypatch):
    root = _fixture(tmp_path, monkeypatch)
    staging = tmp_path / 'stage'
    now = datetime(2026, 12, 18, 11, tzinfo=TAIPEI)
    paths = pit.prepare_pit_inputs(root, staging, now)
    assert set(paths) == {'source_metadata', 'pit_staging_package', 'twse_raw', 'tpex_raw'}
    assert paths['twse_raw'].read_bytes() == b'twse'
    with pytest.raises(FileExistsError):
        pit.prepare_pit_inputs(root, staging, now)


@pytest.mark.parametrize('problem', ['late', 'bad_hash'])
def test_rejects_unproven_sources(tmp_path, monkeypatch, problem):
    root = _fixture(tmp_path, monkeypatch, **{problem: True})
    with pytest.raises(ValueError):
        pit.prepare_pit_inputs(root, tmp_path / 'stage', datetime(2026, 12, 18, 11, tzinfo=TAIPEI))
    assert not (tmp_path / 'stage').exists()


def test_no_backdated_staged_publication(tmp_path, monkeypatch):
    root = _fixture(tmp_path, monkeypatch)
    (root / 'pit_sector_membership_formal' / '2026-12-18' / 'receipt.json').unlink()
    with pytest.raises(ValueError, match='自然日'):
        pit.prepare_pit_inputs(root, tmp_path / 'stage', datetime(2026, 12, 18, 8, 45, tzinfo=TAIPEI))
    assert not (tmp_path / 'stage').exists()


def test_optional_real_readback(tmp_path):
    if os.environ.get('GATE7_ROUTE_B') != '1':
        pytest.skip('設定 GATE7_ROUTE_B=1 啟用唯讀原件驗證')
    # 收據綁定原始正式路徑，不能用搬移副本替代。
    root = Path('F:/Min/Python/Project/BaldrStorage/repo-output/formal_daily_publications')
    paths = pit.prepare_pit_inputs(root, tmp_path / 'stage', datetime(2026, 12, 18, 11, tzinfo=TAIPEI))
    assert all(path.is_file() for path in paths.values())
    assert paths['twse_raw'].is_file() and paths['tpex_raw'].is_file()
