from scripts.research.build_tpex_isin_candidate_evidence import parse_isin


def test_parse_preserves_security_category_and_duplicate_rows():
    html = ('<table class="h4"><tr><th>header</th></tr><tr><td>股票</td></tr>'
            '<tr><td>1234　測試</td><td>TW0001234001</td><td>2020/01/01</td>'
            '<td>上櫃</td><td>其他</td><td>ESVUFR</td></tr>'
            '<tr><td>1234　測試</td><td>TW0001234001</td><td>2020/01/01</td>'
            '<td>上櫃</td><td>其他</td><td>ESVUFR</td></tr></table>').encode('ms950')
    result = parse_isin(html, {'1234'})
    assert len(result['1234']) == 2
    assert result['1234'][0]['security_category'] == '股票'
    assert result['1234'][0]['isin'] == 'TW0001234001'
