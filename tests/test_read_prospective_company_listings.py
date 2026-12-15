from datetime import date

from scripts.research.read_prospective_company_listings import parse_rows


def test_missing_duplicate_invalid_and_non_four_digit_are_isolated():
    rows = [{'公司代號': '1111', '上市日期': '20000101'},
            {'公司代號': '2222', '上市日期': '20000101'}, {'公司代號': '2222', '上市日期': '20000101'},
            {'公司代號': '3333', '上市日期': '20990101'}]
    good, bad = parse_rows(rows, market='twse', expected={'1111', '2222', '3333', '4444', '999999'},
                           day=date(2026, 10, 1))
    assert good == {'1111': {'market': 'twse', 'listing_date': '2000-01-01'}}
    assert bad == {'2222': 'missing_or_ambiguous_company_row', '3333': 'invalid_or_future_listing_date',
                   '4444': 'missing_or_ambiguous_company_row', '999999': 'non_four_digit_company'}
