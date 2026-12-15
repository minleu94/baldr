from scripts.research.audit_credit_boundary_sources import compare


def test_compares_venue_specific_columns_without_implicit_unit_conversion():
    row = ['a', 'name'] + ['0'] * 18
    row[3], row[6], row[11], row[14] = '2', '3', '4', '5'
    assert set(compare((2, 3, 4, 5), row, 'tpex').values()) == {'equal_raw'}
    assert compare((2, 3000, 4, 5), row, 'tpex')['margin_balance'] == 'different'
