import pytest

from scripts.research.capture_tpex_20220504_prices import analyze


def test_prices_require_source_day_and_trim_header_spaces():
    doc = {'stat': 'ok', 'date': '20220504', 'tables': [{'date': '111/05/04',
           'fields': ['代號', '開盤 ', '收盤 '], 'data': [['3122', '1,025', '1,030'], ['3141', '----', '----']]}]}
    result = analyze(doc, ['3122', '3141', '9999'])
    assert result['valid_open_close'] == 1 and result['missing'] == ['9999']
    assert result['states']['3141'] == 'invalid_open_close'
    doc['date'] = '20220503'
    with pytest.raises(ValueError, match='source date'):
        analyze(doc, ['3122'])
