import pytest

from scripts.research.capture_2371_f22_year import summarize


def test_company_and_period_scope_are_explicit():
    row = {'COMPANY_ID': '2371', 'SUBJECT': '113年6月營業收入', 'CDATE': '113/08/12', 'CTIME': '17:00:00'}
    result = summarize({'status': 'success', 'data': [row]})
    assert result['rows'] == 1 and len(result['june_subject_rows']) == 1
    assert not result['possible_row_limit']
    with pytest.raises(ValueError, match='公司'):
        summarize({'data': [{'COMPANY_ID': '6589'}]})
    assert summarize({'data': [row] * 1000})['possible_row_limit']
