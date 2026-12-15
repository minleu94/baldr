from datetime import datetime

import pytest

from scripts.research import read_prospective_universe as module


def test_limits_envelope_to_its_declared_day(tmp_path, monkeypatch):
    path = tmp_path / 'denominator.json'
    path.write_bytes(b'fixed')
    def validate(_path, *, now):
        assert now.utcoffset() is not None
        return {'coverage_start': '2026-10-01', 'symbols': ['1111'], 'market_by_symbol': {'1111': 'twse'},
                'sector_by_symbol': {'1111': '01'}, 'observed_at': '2026-10-01T08:00:00+08:00',
                'symbols_hash': 'hash'}
    monkeypatch.setattr(module, 'validate_prospective_pit_denominator', validate)
    result = module.read_universe(path, decision_at=datetime.fromisoformat('2026-10-01T21:20:00+08:00'))
    assert result['symbols'] == ['1111'] and result['formal_pit'] is False
    with pytest.raises(ValueError, match='decision day'):
        module.read_universe(path, decision_at=datetime.fromisoformat('2026-10-02T21:20:00+08:00'))
