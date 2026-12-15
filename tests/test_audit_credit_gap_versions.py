from scripts.research.audit_credit_gap_versions import integer


def test_official_integer_parser_rejects_missing_and_bad_grouping():
    assert integer("1,234") == 1234
    assert integer("0") == 0
    assert integer("--") is None
    assert integer("1,23") is None
    assert integer("-1") is None
