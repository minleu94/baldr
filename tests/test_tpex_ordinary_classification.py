from scripts.research.build_tpex_ordinary_classification import classify


def test_only_exact_official_example_is_ordinary():
    assert classify('ESVUFR', '股票') == 'ordinary_share_observed'
    assert classify('CEOIEU', 'ETF') == 'etf_observed'
    assert classify('ESXXXX', '股票') == 'unknown_or_conflict'
    assert classify('ESVUFR', 'ETF') == 'unknown_or_conflict'
