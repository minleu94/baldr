from scripts.research.capture_tpex_20261211_missing_prices import missing_targets


def test_only_fixed_missing_tpex_candidates_are_selected():
    companies = {'1111': {'market': 'tpex', 'listing_date': '2020-01-01'},
                 '2222': {'market': 'twse', 'listing_date': '2020-01-01'},
                 '3333': {'market': 'tpex', 'listing_date': '2020-01-01'}}
    observed = {symbol: {'status': 'missing_symbol'} for symbol in companies}
    assert missing_targets(companies, observed, {'3333'}) == ['1111']
