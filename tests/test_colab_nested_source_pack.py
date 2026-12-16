import base64
import gzip
import json
import pytest

from scripts.research.run_nested_colab_smoke import pack_sources, validate_test_summary


def test_remote_summary_accepts_additional_tests_but_rejects_skips():
    assert validate_test_summary('64 passed, 19 warnings in 5.38s\n')
    assert validate_test_summary('63 passed in 5.38s\n')
    assert not validate_test_summary('62 passed in 5.38s\n')
    assert not validate_test_summary('64 passed, 1 skipped in 5.38s\n')
    assert not validate_test_summary('64 passed in 5.38s\n64 passed in 5.38s\n')


def test_source_transport_roundtrip_and_determinism():
    sources = {'ml_module/a.py': b'print("test")\n', 'tests/b.py': bytes(range(256))}
    first = pack_sources(sources)
    assert first == pack_sources(dict(reversed(list(sources.items()))))
    decoded = json.loads(gzip.decompress(base64.b64decode(first)))
    assert {name: base64.b64decode(raw, validate=True) for name, raw in decoded.items()} == sources


def test_failed_suite_preserves_verified_fits_without_marking_pass(tmp_path, monkeypatch):
    from ml_module import research_trial_registry as registry
    from scripts.research.run_nested_colab_smoke import persist_verified_result
    monkeypatch.setattr(registry, '_RESEARCH_ROOT', tmp_path.resolve())
    path = tmp_path / 'master_trial_registry_v2.jsonl'
    plan = {'synthetic_only': True}
    planned = registry.make_record(run_id='s', fit_key='planned:synthetic-smoke', spec=plan,
                                   evidence={'source': 'a'}, details={'status': 'planned'})
    fit = registry.make_record(run_id='s-fit', fit_key='outer:fit_succeeded:x', spec=plan,
                               evidence={'source': 'a'}, details={'status': 'fit_succeeded'})
    registry.append_records(path, [planned])
    with pytest.raises(RuntimeError, match='failed or skipped'):
        persist_verified_result(path, planned, [fit], session='s', plan=plan, digest='a'*64, tests_passed=False)
    rows = [json.loads(line) for line in path.read_text(encoding='utf8').splitlines()]
    assert [row['fit_key'] for row in rows] == ['planned:synthetic-smoke', 'outer:fit_succeeded:x',
                                                'audit:synthetic-smoke-failed']
    assert rows[-1]['details']['status'] == 'test_failed_fit_receipts_recovered'
