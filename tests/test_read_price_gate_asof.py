from datetime import date, datetime
import hashlib
import json

from scripts.research.read_price_gate_asof import read_amounts


def test_early_cutoff_and_blocked_gate_do_not_read_source(tmp_path):
    receipt = {'schema_version': 'paper-execution-dependency-gate.v1', 'target_date': '2026-09-21',
               'observed_at': '2026-09-21T21:00:00+08:00', 'query_only': True,
               'status': 'blocked', 'ready': False, 'source_files': []}
    path = tmp_path / 'gate.json'
    raw = json.dumps(receipt).encode()
    path.write_bytes(raw)
    args = {'receipt_sha256': hashlib.sha256(raw).hexdigest(), 'data_root': tmp_path, 'day': date(2026, 9, 21),
            'venue': 'twse', 'symbols': ['2330']}
    assert read_amounts(path, known_at=datetime.fromisoformat('2026-09-21T20:59:00+08:00'), **args)['pending']['2330'] == 'receipt_not_yet_observed'
    assert read_amounts(path, known_at=datetime.fromisoformat('2026-09-21T21:20:00+08:00'), **args)['pending']['2330'] == 'gate_not_ready'


def test_ready_source_exact_hash_and_missing_symbol(tmp_path):
    folder = tmp_path / 'daily_price'
    folder.mkdir()
    raw = '證券代號,成交金額\n2330,12345\n'.encode()
    (folder / '20260921.csv').write_bytes(raw)
    receipt = {'schema_version': 'paper-execution-dependency-gate.v1', 'target_date': '2026-09-21',
               'observed_at': '2026-09-21T21:00:00+08:00', 'query_only': True, 'status': 'ready', 'ready': True,
               'source_files': [{'path': r'D:\FA_Data\daily_price\20260921.csv', 'size_bytes': len(raw),
                                 'sha256': 'sha256:' + hashlib.sha256(raw).hexdigest()}]}
    path = tmp_path / 'gate.json'
    content = json.dumps(receipt).encode()
    path.write_bytes(content)
    result = read_amounts(path, receipt_sha256=hashlib.sha256(content).hexdigest(), data_root=tmp_path,
                          day=date(2026, 9, 21), venue='twse', symbols=['2330', '1111'],
                          known_at=datetime.fromisoformat('2026-09-21T21:20:00+08:00'))
    assert result['rows']['2330']['amount_raw_twd'] == 12345
    assert result['pending']['1111'] == 'missing_source_row'
