import pytest

from scripts.research.capture_tpex_20220120_window import validate


def test_window_checks_exact_date_header_and_unique_symbols():
    fields = ['名稱'] * 24
    fields[0] = '代號'
    fields[10] = fields[13] = '買賣超股數'
    row = ['6488'] + ['0'] * 23
    payload = {'date': '20220119', 'stat': 'ok', 'tables': [{'fields': fields, 'data': [row]}]}
    assert validate(payload, '2022-01-19') == [row]
    with pytest.raises(ValueError, match='date'):
        validate(payload, '2022-01-18')
    with pytest.raises(ValueError, match='duplicate'):
        validate({**payload, 'tables': [{'fields': fields, 'data': [row, row]}]}, '2022-01-19')
    with pytest.raises(ValueError, match='field order'):
        validate({**payload, 'tables': [{'fields': fields[:10], 'data': [row]}]}, '2022-01-19')
