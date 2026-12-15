import json

from scripts.research.audit_prospective_universe_envelopes import audit_one


def test_cutoff_is_start_day_and_invalid_envelope_is_reported(tmp_path):
    path = tmp_path / 'denominator.json'
    path.write_text(json.dumps({'coverage_start': '2026-10-01'}), encoding='utf8')
    def validator(_path, *, now):
        assert now.isoformat() == '2026-10-01T21:20:00+08:00'
        raise ValueError('unverified')
    result = audit_one(path, validator=validator)
    assert result['status'] == 'not_verified' and result['reason'] == 'unverified'
