from __future__ import annotations

import datetime as dt
import json
from zoneinfo import ZoneInfo

from data_module import ml_arena_odl_capture as capture


def test_calendar_rows_normalize_official_field_array_payload() -> None:
    rows = capture._calendar_rows({
        "stat": "ok",
        "date": "20260101",
        "fields": ["日期", "名稱", "說明"],
        "data": [["2026-12-25", "行憲紀念日", "依規定放假1日。"]],
    })

    assert rows == [{
        "Date": "2026-12-25",
        "Name": "行憲紀念日",
        "Description": "依規定放假1日。",
        "Weekday": "五",
    }]
    assert capture._schema_status(capture.CALENDAR_SPEC, rows) == ("valid", [])


def test_calendar_fetch_requests_current_year_from_official_rwd_endpoint(monkeypatch) -> None:
    class FakeResponse:
        status = 200
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def geturl(self):
            return capture.CALENDAR_SPEC.endpoint

        def read(self, _limit):
            return json.dumps({
                "stat": "ok",
                "date": "20260101",
                "fields": ["日期", "名稱", "說明"],
                "data": [["2026-12-25", "行憲紀念日", "依規定放假1日。"]],
            }).encode("utf-8")

    observed = {}

    def fake_urlopen(request, timeout):
        observed["url"] = request.full_url
        observed["body"] = request.data.decode("ascii")
        observed["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(capture.urllib.request, "urlopen", fake_urlopen)
    receipt, rows = capture._fetch(capture.CALENDAR_SPEC)

    current_year = dt.datetime.now(ZoneInfo("Asia/Taipei")).year
    assert observed["url"] == capture.CALENDAR_SPEC.endpoint
    assert observed["body"] == f"response=json&date={current_year}0101"
    assert receipt["status"] == "received"
    assert receipt["http_status"] == 200
    assert receipt["request_method"] == "POST"
    assert receipt["request_parameters"]["date"] == f"{current_year}0101"
    assert rows[0]["Date"] == "2026-12-25"

