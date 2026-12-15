from scripts.research.audit_price_amount_vintage_universe import compare_status


def test_missing_or_ambiguous_values_are_not_silently_matched():
    observed = {'status': 'observed', 'value': 100}
    assert compare_status(observed, [100]) == 'equal_raw_integer'
    assert compare_status(observed, [99]) == 'different_raw_integer'
    assert compare_status(observed, [100, 100]) == 'current_db_ambiguous'
    assert compare_status({'status': 'missing_symbol'}, [100]) == 'missing_symbol_db_present'
    assert compare_status({'status': 'missing_symbol'}, []) == 'missing_symbol_db_missing'
