import json
import pytest

from scripts.research.capture_twse_action_window_20261120 import parse


def test_capture_parser_filters_range_and_checks_schema():
    doc = {'stat': 'OK', 'fields': ['股票代號', '資料日期', '權/息'],
           'data': [['2330', '115年11月23日', '息'], ['2317', '115年11月19日', '權']]}
    assert parse(json.dumps(doc, ensure_ascii=False).encode()) == [
        {'day': '2026-11-23', 'symbol': '2330', 'kind': '息', 'pre_close': None, 'reference_price': None}]
    doc['fields'][0] = 'wrong'
    with pytest.raises(ValueError, match='fields'):
        parse(json.dumps(doc, ensure_ascii=False).encode())
