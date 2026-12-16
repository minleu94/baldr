import pytest

from scripts.research.capture_tpex_20220119_flow import validate


def test_capture_validates_date_shape_and_unique_codes():
    row = ['6488'] + ['0'] * 23
    payload = {'date': '20220119', 'stat': 'ok', 'tables': [{'data': [row]}]}
    assert validate(payload) == [row]
    with pytest.raises(ValueError, match='date or status'):
        validate({**payload, 'date': '20220120'})
    with pytest.raises(ValueError, match='duplicate'):
        validate({**payload, 'tables': [{'data': [row, row]}]})
