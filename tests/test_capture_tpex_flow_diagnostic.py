import pytest

from scripts.research.capture_tpex_flow_diagnostic import validate


def test_date_and_unique_keys_are_required():
    row = ["2330"] + ["0"] * 23
    payload = {"date": "20261209", "stat": "ok", "tables": [{"data": [row]}]}
    assert len(validate(payload)) == 1
    payload["date"] = "20261210"
    with pytest.raises(ValueError, match="date"):
        validate(payload)
