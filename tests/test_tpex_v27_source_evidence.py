from scripts.research.build_tpex_v27_source_evidence import classify


def test_endpoint_match_does_not_grant_historical_identity_or_eligibility():
    result = classify({'symbol': '1234'}, {'market': 'tpex'}, 2000,
                      {'status': 'equal_raw_proxy', 'raw_value': 2})
    assert result['current_listing_evidence'] == 'current_tpex_company'
    assert result['credit_end_unit_comparison'] == 'end_value_matches_x1000'
    assert result['credit_start_unit'] == 'unverified'
    assert result['historical_identity'] == 'unverified' and result['qualification'] == 'D'


def test_missing_or_conflicting_values_never_report_a_match():
    candidate = {'symbol': '1234'}
    assert classify(candidate, None, None, None)['credit_end_unit_comparison'] == 'legacy_endpoint_unavailable'
    assert classify(candidate, None, None, {'status': 'equal_raw_proxy', 'raw_value': 2})['credit_end_unit_comparison'] == 'official_share_endpoint_missing'
    assert classify(candidate, None, 9, {'status': 'equal_raw_proxy', 'raw_value': 2})['credit_end_unit_comparison'] == 'end_value_mismatch'
