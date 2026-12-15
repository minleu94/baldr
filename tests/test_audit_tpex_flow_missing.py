from scripts.research.audit_tpex_flow_missing import signed_int


def test_signed_integer_parser_rejects_missing_or_invalid_values():
    assert signed_int("-1,234") == -1234
    assert signed_int("+3") == 3
    assert signed_int("--") is None
    assert signed_int("1,23") is None
