import base64
import gzip
import hashlib
import hmac
import json
from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace
import sys

import pytest

from scripts.research import run_horizon_label_colab as runner


def test_payload_uses_only_authorized_projection(monkeypatch):
    blob = gzip.compress(b'[["anonymous",100,101]]', mtime=0)
    monkeypatch.setattr(runner, 'project', lambda *args: (blob, 1, 999))
    payload = runner.make_payload({'items': [['2026-12-01', 'key']]}, {'key': ('source',)}, b'secret')
    row, = json.loads(gzip.decompress(payload))
    assert base64.b64decode(row['blob']) == blob
    assert row['sha256'] == hashlib.sha256(blob).hexdigest() and row['count'] == 1
    assert b'secret' not in gzip.decompress(payload) and b'source' not in gzip.decompress(payload)


def test_summary_reconciles_candidates_and_rejects_missing_counts():
    day = {'day': '2026-12-01', 'decisions': 10, 'matured': 3, 'entry_missing': 1,
           'exit_missing': 2, 'pending': 4, 'unresolved': 2}
    part = {'daily': [day], 'decisions': 10, 'matured': 3, 'entry_missing': 1, 'exit_missing': 2,
            'action_clear': 0, 'action_seen': 0, 'action_unknown': 3,
            'action_entry_only': 0, 'action_after_entry': 0, 'reference_factor_calculated': 0}
    report = {'5': deepcopy(part), '20': deepcopy(part)}
    runner.validate_summary(report, ['2026-12-01'])
    report['5']['daily'][0]['pending'] = 3
    with pytest.raises(ValueError, match='reconcile'):
        runner.validate_summary(report, ['2026-12-01'])


def test_action_leads_are_pseudonymized_and_bound_to_source(monkeypatch, tmp_path):
    doc = {'stat': 'OK', 'fields': ['股票代號', '資料日期', '權/息'],
           'data': [['2330', '115年11月23日', '息']]}
    raw = json.dumps(doc, ensure_ascii=False).encode()
    receipt = {'endpoint': runner.ACTION_URL, 'params': runner.PARAMS,
               'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
               'started_at_utc': '2026-12-15T20:00:00+00:00',
               'finished_at_utc': '2026-12-15T20:01:00+00:00',
               'response_sha256': hashlib.sha256(raw).hexdigest(), 'response_bytes': len(raw), 'rows': 1}
    (tmp_path / 'response.json').write_bytes(raw)
    (tmp_path / 'receipt.json').write_text(json.dumps(receipt), encoding='utf8')
    monkeypatch.setattr(runner, 'ACTION_DIR', tmp_path)
    payload = json.loads(runner.action_leads(b'secret'))
    alias = hmac.digest(b'secret', b'2330', 'sha256')[:16].hex()
    assert payload['pairs'] == [['2026-11-23', alias, None]] and '2330' not in json.dumps(payload)
    tpex_dir = tmp_path / 'tpex'
    tpex_dir.mkdir()
    tpex_doc = {'stat': 'ok', 'date': '20261120~20261214', 'tables': [
        {'fields': ['代號', '除權息日期'], 'totalCount': 1, 'data': [['6488', '115/11/24']]}]}
    tpex_raw = json.dumps(tpex_doc, ensure_ascii=False).encode()
    tpex_receipt = {**receipt, 'endpoint': runner.TPEX_URL, 'params': runner.TPEX_PARAMS,
                    'response_sha256': hashlib.sha256(tpex_raw).hexdigest(), 'response_bytes': len(tpex_raw),
                    'finished_at_utc': '2026-12-15T20:02:00+00:00'}
    (tpex_dir / 'response.json').write_bytes(tpex_raw)
    (tpex_dir / 'receipt.json').write_text(json.dumps(tpex_receipt), encoding='utf8')
    monkeypatch.setattr(runner, 'TPEX_DIR', tpex_dir)
    combined = json.loads(runner.action_leads(b'secret', include_tpex=True))
    assert len(combined['pairs']) == 2 and len(combined['sources']) == 2
    assert combined['observed_at'] == '2026-12-15T20:02:00+00:00'
    (tmp_path / 'response.json').write_bytes(b'tampered')
    with pytest.raises(ValueError, match='source mismatch'):
        runner.action_leads(b'secret')


def test_failed_allocation_does_not_read_price_shards(monkeypatch, tmp_path):
    (tmp_path / 'output/colab_incremental').mkdir(parents=True)
    (tmp_path / 'output/colab_incremental/identity.dpapi').write_bytes(b'protected')
    (tmp_path / 'output/tasks/colab-budget-20261215').mkdir(parents=True)
    source = tmp_path / 'worker.py'
    source.write_text('pass', encoding='utf8')
    monkeypatch.setattr(runner, 'ROOT', tmp_path)
    monkeypatch.setattr(runner, 'SOURCE', source)
    monkeypatch.setitem(sys.modules, 'win32crypt', SimpleNamespace(CryptUnprotectData=lambda *args: ('', b'k' * 32)))
    monkeypatch.setattr(sys, 'argv', ['runner'])
    monkeypatch.setattr(runner, 'inventory', lambda *args: ({'items': [['2026-11-20', 'key']]}, {}))
    monkeypatch.setattr(runner, 'usage', lambda: (Decimal('10'), Decimal(0), 0))
    monkeypatch.setattr(runner, 'make_payload', lambda *args: pytest.fail('price shards read before allocation'))
    def invoke(args, *other, **kwargs):
        if args[0] == 'new':
            raise RuntimeError('allocation refused')
        return ''
    monkeypatch.setattr(runner, 'invoke', invoke)
    with pytest.raises(RuntimeError, match='allocation refused'):
        runner.main()
