import pytest
from scripts.research.audit_tpex_listing_history import listing_rows


def test_listing_date_is_not_application_date():
    raw = ('股票代號,公司名稱,申請日期,股票上櫃買賣日期\n'
           '1111,甲公司,20200101,20200302\n'
           '2222,乙公司,20200101,\n').encode()
    rows, skipped = listing_rows(raw)
    assert rows == [{'code': '1111', 'name': '甲公司', 'listing_date': '2020-03-02'}]
    assert skipped == {'no_listing_date': 1}
    with pytest.raises(ValueError, match='missing'):
        listing_rows(b'a,b\n1,2\n')
