from decimal import Decimal as D

from scripts.research.audit_f22_acceleration_scope import compare


def series(values):
    return {period: ('2024-12-01', D(value)) for period, value in values.items()}


def test_non_january_old_formula_and_corrected_difference():
    data = series({'2023-11': '120', '2022-11': '100', '2023-10': '80',
                   '2022-10': '100', '2021-10': '200'})
    status, difference = compare(data, '0.700000000000')
    assert status == 'comparable'
    assert difference == D('-0.300000000000')
    assert compare(data, '0.1')[0] == 'old_mismatch'


def test_january_boundary_and_missing_corrected_input():
    data = series({'2024-01': '120', '2023-01': '100', '2023-12': '80', '2022-12': '100'})
    assert compare(data, '0.400000000000') == ('comparable', D('0'))
    data = series({'2023-11': '120', '2022-11': '100', '2022-10': '100', '2021-10': '200'})
    assert compare(data, '0.700000000000')[0] == 'corrected_inputs_missing'
