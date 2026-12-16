from datetime import date
from decimal import Decimal
import json

from scripts.research.read_official_price_custody import parse_amounts, parse_bars, parse_integer, parse_opens, parse_quote_activity


def test_parse_prices_does_not_fill_invalid_or_duplicate():
    payload = {'stat': 'OK', 'date': '20260914', 'tables': [{'fields': ['證券代號', '成交金額'],
               'data': [['1111', '1,234'], ['2222', '--'], ['3333', '50'], ['3333', '60']]}]}
    rows, pending = parse_amounts(json.dumps(payload).encode(), venue='twse', day=date(2026, 9, 14),
                                  symbols=['1111', '2222', '3333', '4444'])
    assert rows == {'1111': 1234}
    assert pending == {'2222': 'invalid_amount', '3333': 'missing_or_ambiguous_row', '4444': 'missing_or_ambiguous_row'}
    assert parse_integer('1.9') is None and parse_integer('12,34') is None


def test_tpex_raw_table_retains_integer_amount_and_missing():
    payload = {'stat': 'ok', 'date': '20260914', 'tables': [{'date': '115/09/14',
               'fields': ['代號', '成交金額(元)'], 'data': [['6488', '12,345'], ['8069', '--']]}]}
    rows, pending = parse_amounts(json.dumps(payload).encode(), venue='tpex', day=date(2026, 9, 14),
                                  symbols=['6488', '8069'])
    assert rows == {'6488': 12345} and pending == {'8069': 'invalid_amount'}


def test_official_open_quotes_reject_missing_duplicates_and_bad_format():
    payload = {'stat': 'OK', 'date': '20260914', 'tables': [{'fields': ['證券代號', '開盤價'],
               'data': [['1111', '1,234.50'], ['2222', '1,2'], ['3333', '10'], ['3333', '10']]}]}
    rows, pending = parse_opens(json.dumps(payload).encode(), venue='twse', day=date(2026, 9, 14),
                                symbols=['1111', '2222', '3333', '4444'])
    assert rows == {'1111': Decimal('1234.50')}
    assert pending == {'2222': 'invalid_open', '3333': 'missing_or_ambiguous_row', '4444': 'missing_or_ambiguous_row'}
    payload = {'stat': 'ok', 'date': '20260914', 'tables': [{'date': '115/09/14',
               'fields': ['代號', '開盤'], 'data': [['6488', '123.45'], ['8069', '--']]}]}
    rows, pending = parse_opens(json.dumps(payload).encode(), venue='tpex', day=date(2026, 9, 14),
                                symbols=['6488', '8069'])
    assert rows == {'6488': Decimal('123.45')} and pending == {'8069': 'invalid_open'}


def test_zero_volume_is_a_description_not_a_halt():
    payload = {'stat': 'OK', 'date': '20260914', 'tables': [
        {'fields': ['證券代號', '開盤價', '成交股數'],
         'data': [['1111', '--', '0'], ['2222', '--', '1,000'], ['3333', '--', '--'], ['4444', '10', '5']]}]}
    rows, pending = parse_quote_activity(json.dumps(payload).encode(), venue='twse', day=date(2026, 9, 14),
                                         symbols=['1111', '2222', '3333', '4444', '5555'])
    assert rows == {'1111': 'invalid_open_zero_volume', '2222': 'invalid_open_positive_volume',
                    '3333': 'invalid_open_unknown_volume', '4444': 'valid_open',
                    '5555': 'missing_or_ambiguous_row'}
    assert not pending
    tpex = {'stat': 'ok', 'date': '20260914', 'tables': [{'date': '115/09/14',
            'fields': ['代號', '開盤', '成交股數'], 'data': [['6488', '--', '0'], ['8069', '--', '12']]}]}
    rows, _ = parse_quote_activity(json.dumps(tpex).encode(), venue='tpex', day=date(2026, 9, 14),
                                   symbols=['6488', '8069'])
    assert rows == {'6488': 'invalid_open_zero_volume', '8069': 'invalid_open_positive_volume'}


def test_bars_preserve_venue_units_and_reject_invalid_or_duplicate():
    payload = {'stat': 'OK', 'date': '20260914', 'tables': [{'fields':
               ['證券代號', '最高價', '最低價', '收盤價', '成交股數', '成交金額'],
               'data': [['1111', '11', '9', '10', '1,000', '10,000'],
                        ['2222', '11', '9', '12', '5', '50'],
                        ['3333', '10', '9', '10', '5', '50'], ['3333', '10', '9', '10', '5', '50']]}]}
    rows, missing = parse_bars(json.dumps(payload).encode(), venue='twse', day=date(2026, 9, 14),
                               symbols=['1111', '2222', '3333', '4444'])
    assert rows['1111'].volume == Decimal(1000) and rows['1111'].amount == Decimal(10000)
    assert missing == {'2222': 'invalid_bar', '3333': 'missing_or_ambiguous_row', '4444': 'missing_or_ambiguous_row'}
    tpex = {'stat': 'ok', 'date': '20260914', 'tables': [{'date': '115/09/14',
            'fields': ['代號', '最高', '最低', '收盤', '成交股數', '成交金額(元)'],
            'data': [['6488', '11', '9', '10', '1,000', '10,000']]}]}
    rows, missing = parse_bars(json.dumps(tpex).encode(), venue='tpex', day=date(2026, 9, 14), symbols=['6488'])
    assert rows['6488'].high == Decimal(11) and rows['6488'].amount == Decimal(10000) and not missing
