from scripts.research.audit_credit_endpoint_alignment import compare


def test_raw_quantity_alignment_does_not_silently_convert_units():
    row = ["2330", "name"] + ["0"] * 14
    row[2], row[6], row[9], row[12] = "2", "1,000", "3", "4"
    candidate = [{"stock_code": "2330", "source_version": "twse-official-MI_MARGN",
                  "margin_purchase": 2, "margin_balance": 1000, "short_sale": 3, "short_balance": 4000}]
    result = compare(candidate, [row], "twse")
    assert result["common"] == 1
    assert result["fields"]["margin_balance:equal_raw"] == 1
    assert result["fields"]["short_balance:different"] == 1
