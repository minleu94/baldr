from scripts.research.build_historical_universe_diff import classification


def test_unknown_and_ambiguity_are_not_discarded():
    stock = {'security_category': '股票', 'cfi_code': 'ESVUFR'}
    assert classification([]) == 'not_in_observed_snapshot'
    assert classification([stock]) == 'ordinary_share_observed'
    assert classification([stock, stock]) == 'ambiguous_snapshot_matches'
    assert classification([{'security_category': 'ETF', 'cfi_code': 'CEOIEU'}]) == 'etf_observed'
