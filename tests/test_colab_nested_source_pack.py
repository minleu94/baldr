import base64
import gzip
import json

from scripts.research.run_nested_colab_smoke import pack_sources, validate_test_summary


def test_remote_summary_accepts_additional_tests_but_rejects_skips():
    assert validate_test_summary('29 passed, 19 warnings in 5.38s\n')
    assert validate_test_summary('28 passed in 5.38s\n')
    assert not validate_test_summary('27 passed in 5.38s\n')
    assert not validate_test_summary('29 passed, 1 skipped in 5.38s\n')
    assert not validate_test_summary('29 passed in 5.38s\n29 passed in 5.38s\n')


def test_source_transport_roundtrip_and_determinism():
    sources = {'ml_module/a.py': b'print("test")\n', 'tests/b.py': bytes(range(256))}
    first = pack_sources(sources)
    assert first == pack_sources(dict(reversed(list(sources.items()))))
    decoded = json.loads(gzip.decompress(base64.b64decode(first)))
    assert {name: base64.b64decode(raw, validate=True) for name, raw in decoded.items()} == sources
