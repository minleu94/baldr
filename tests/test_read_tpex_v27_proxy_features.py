from datetime import datetime, timezone
import hashlib
import json

import pytest

from scripts.research import read_tpex_v27_proxy_features as source


def fixture_artifact(tmp_path, monkeypatch):
    rows = [{'symbol': str(1000+i), 'observed_cutoff': '2026-12-16T06:00:00+08:00',
             'report_date': '2026-12-14', 'source_qualification': 'retrospective_unverified_identity_and_unit',
             'features': {'foreign_net_turnover_ratio_5': '0.1'}, 'missing_reasons': {},
             'input_series_sha256': 'b'*64, 'formal_pit': False, 'promotion_eligible': False}
            for i in range(816)]
    raw = json.dumps({'schema': 'baldr.p0.tpex-v27-proxy-features.v1', 'rows': rows,
                      'formal_pit': False, 'promotion_eligible': False}).encode()
    meta = json.dumps({'name': 'build', 'status': 'pass', 'return_code': 0, 'process_tree_closed': True,
                       'ended_at': '2026-12-16T00:26:25.466058+00:00'}).encode()
    data = tmp_path / 'data.json'
    receipt = tmp_path / 'receipt.json'
    data.write_bytes(raw)
    receipt.write_bytes(meta)
    monkeypatch.setattr(source, 'DATA_SHA', hashlib.sha256(raw).hexdigest())
    monkeypatch.setattr(source, 'RECEIPT_SHA', hashlib.sha256(meta).hexdigest())
    return data, receipt


def test_artifact_unavailable_before_build_and_tamper_rejected(tmp_path, monkeypatch):
    data, receipt = fixture_artifact(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match='not yet available'):
        source.read(asof=datetime.fromisoformat('2026-12-16T06:00:00+08:00'), data_path=data, receipt_path=receipt)
    altered = tmp_path / 'altered.json'
    altered.write_bytes(data.read_bytes() + b' ')
    with pytest.raises(ValueError, match='artifact hash'):
        source.read(asof=datetime.fromisoformat('2026-12-17T00:00:00+00:00'), data_path=altered, receipt_path=receipt)


def test_source_clock_and_unverified_scope(tmp_path, monkeypatch):
    data, receipt = fixture_artifact(tmp_path, monkeypatch)
    result = source.read(asof=datetime.fromisoformat('2026-12-17T00:00:00+00:00'), data_path=data, receipt_path=receipt)
    assert len(result['rows']) == 816
    assert result['report_date'] == '2026-12-14'
    assert result['artifact_available_at'] == datetime.fromisoformat('2026-12-16T00:26:25.466058+00:00')
    assert result['formal_pit'] is False and result['promotion_eligible'] is False


def test_v2_uses_its_own_data_hash_and_completion_clock(tmp_path, monkeypatch):
    data, receipt = fixture_artifact(tmp_path, monkeypatch)
    doc = json.loads(data.read_bytes())
    doc['schema'] = 'baldr.p0.tpex-v27-proxy-features.v2'
    data.write_text(json.dumps(doc), encoding='utf-8')
    monkeypatch.setattr(source, 'DATA_V2_SHA', hashlib.sha256(data.read_bytes()).hexdigest())
    monkeypatch.setattr(source, 'RECEIPT_V2_SHA', hashlib.sha256(receipt.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match='not yet available'):
        source.read(version='v2', asof=datetime.fromisoformat('2026-12-16T06:00:00+08:00'),
                    data_path=data, receipt_path=receipt)
    result = source.read(version='v2', asof=datetime.fromisoformat('2026-12-17T00:00:00+00:00'),
                         data_path=data, receipt_path=receipt)
    assert len(result['rows']) == 816 and result['data_sha256'] == source.DATA_V2_SHA
    with pytest.raises(ValueError, match='unsupported version'):
        source.read(version='v3', asof=datetime.now(timezone.utc))
