from datetime import date, datetime
import hashlib
import json

from scripts.research.read_delayed_price_shard import select_asof


def test_late_completion_never_available_earlier(tmp_path):
    run = tmp_path / 'run'
    directory = run / 'adapter' / 'all_field_enriched'
    directory.mkdir(parents=True)
    manifest = {'decision_at': '2026-11-19T21:20:00+08:00', 'row_count': 1,
                'safety': {'research_only': True, 'candidate_only': True, 'formal_training_allowed': False,
                           'excluded_leakage_included': False, 'unreviewed_included': False},
                'shards': [{'path': 'shards/2026/observations.jsonl.gz', 'max_available_at': '2026-11-19T21:00:00+08:00',
                            'file_sha256': 'sha256:' + 'a' * 64, 'row_count': 1}]}
    raw = json.dumps(manifest).encode()
    (directory / 'manifest.json').write_bytes(raw)
    receipt = {'status': 'completed_research_only', 'event_date': '2026-11-19',
               'completed_at': '2026-11-20T06:28:00+08:00',
               'adapted_manifest_sha256': 'sha256:' + hashlib.sha256(raw).hexdigest()}
    (run / 'terminal_receipt.json').write_text(json.dumps(receipt), encoding='utf8')
    args = {'day': date(2026, 11, 19)}
    assert select_asof(tmp_path, known_at=datetime.fromisoformat('2026-11-19T21:20:00+08:00'), **args)['status'] == 'no_completed_run_by_cutoff'
    selected = select_asof(tmp_path, known_at=datetime.fromisoformat('2026-12-11T21:20:00+08:00'), **args)
    assert selected['status'] == 'candidate_available' and selected['completed_at'] == '2026-11-20T06:28:00+08:00'
