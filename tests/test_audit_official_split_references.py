import pytest

from scripts.research.audit_official_split_references import tpex_details


def test_tpex_detail_preserves_official_ratio_and_rejects_duplicate_labels():
    html = '<table><tr><th>停止買賣日期:</th><td>114/03/20</td></tr><tr><th>變更股票面額換股率:</th><td>20.00000000</td></tr></table>'
    assert tpex_details(html)['變更股票面額換股率'] == '20.00000000'
    with pytest.raises(ValueError, match='duplicate'):
        tpex_details('<th>日期:</th><td>1</td><th>日期:</th><td>2</td>')
