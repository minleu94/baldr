from datetime import date

from scripts.research import audit_daily_price_shard_coverage as module


def test_missing_directory_and_manifest_payload_are_distinct(tmp_path, monkeypatch):
    monkeypatch.setattr(module, 'sessions', lambda start, end: ['2026-09-30', '2026-10-01'])
    folder = tmp_path / 'daily_source_rows' / '2026-10-01'
    folder.mkdir(parents=True)
    monkeypatch.setattr(module, 'select_shard', lambda folder, day: (folder / 'missing.gz', 'hash', 1, None))
    result = module.audit(tmp_path, date(2026, 10, 1), window=2)
    assert result['counts'] == {'no_day_directory': 1, 'missing_payload_file': 1}
