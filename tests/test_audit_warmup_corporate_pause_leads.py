import pytest

from scripts.research.audit_warmup_corporate_pause_leads import match


def test_matches_are_symbol_and_date_bounded_and_unique():
    def row(day, symbol='3481'):
        return {'day': day, 'symbol': symbol, 'roles': ['intermediate']}
    assert len(match([row('2022-09-29'), row('2022-10-07')])) == 2
    assert not match([row('2022-09-28'), row('2022-10-08'), row('2022-09-29', '2330')])
    with pytest.raises(ValueError, match='duplicate'):
        match([row('2022-09-29'), row('2022-09-29')])
