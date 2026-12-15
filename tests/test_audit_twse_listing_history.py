import pytest
from scripts.research.audit_twse_listing_history import listing_rows


def test_strict_header_and_republic_date():
    html = ('<table><tr><th>公司代號</th><th>公司簡稱</th><th>股票上市買賣日期</th></tr>'
            '<tr><td>8078</td><td>華寶</td><td>92.12.09</td></tr></table>').encode()
    assert listing_rows(html) == [{'code': '8078', 'name': '華寶', 'listing_date': '2003-12-09'}]
    with pytest.raises(ValueError, match='header'):
        listing_rows(b'<table></table>')
