from scripts.research.audit_tpex_credit_crossformat import compare


def test_only_exact_lot_to_share_matches_are_counted():
    rows = [["1234", "name", "0", "0", "0", "0", "5"],
            ["5678", "name", "0", "0", "0", "0", "6"]]
    result = compare({"1234": 5000, "5678": 7, "9999": 1}, rows)
    assert result["counts"] == {"equal_after_times_1000": 1, "different": 1}
    assert result["tier1_only"] == 1
