import json
import pytest

from scripts.research.capture_tpex_action_window_20261120 import parse


def test_official_range_and_rows_must_match():
    doc = {'stat': 'ok', 'date': '20261120~20261214', 'tables': [
        {'fields': ['代號', '除權息日期'], 'totalCount': 1, 'data': [['6488', '115/11/23']]}]}
    assert parse(json.dumps(doc, ensure_ascii=False).encode()) == [
        {'day': '2026-11-23', 'symbol': '6488', 'pre_close': None, 'reference_price': None}]
    doc['tables'][0]['totalCount'] = 2
    with pytest.raises(ValueError, match='count'):
        parse(json.dumps(doc, ensure_ascii=False).encode())
