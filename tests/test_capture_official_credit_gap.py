import pytest

from scripts.research.capture_official_credit_gap import validate


def test_report_date_and_unique_symbols_are_required():
    fields = ["代號", "名稱"] + ["欄"] * 14
    row = ["2330", "name"] + ["1"] * 14
    payload = {"stat": "OK", "date": "20261118", "tables": [{"fields": fields, "data": [row]}]}
    assert validate(payload, "twse", "20261118")["rows"] == 1
    with pytest.raises(ValueError, match="日期"):
        validate(payload, "twse", "20261119")
    payload["tables"][0]["data"].append(row)
    with pytest.raises(ValueError, match="重複"):
        validate(payload, "twse", "20261118")
