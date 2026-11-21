from __future__ import annotations

import socket
from urllib.error import HTTPError, URLError

import pytest

from scripts import capture_pit_prospective_denominator as capture


class _Response:
    status = 200
    headers = {"Content-Type": "application/json"}

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self, _limit):
        return b"{}"

    def geturl(self):
        return "https://example.test/data"


def test_dns_failure_retries_once_and_uses_successful_response(monkeypatch):
    calls = []

    def opener(*_args, **_kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise URLError(socket.gaierror(11001, "lookup failed"))
        return _Response()

    monkeypatch.setattr(capture.time, "sleep", lambda _seconds: None)
    body, metadata = capture._fetch_one(
        "https://example.test/data", timeout_seconds=1, opener=opener, kind="test"
    )
    assert body == b"{}"
    assert len(calls) == 2
    assert metadata["dns_retry_count"] == 1
    assert metadata["captured_at"]


@pytest.mark.parametrize("failure", [URLError(socket.gaierror(11001, "lookup failed")), HTTPError("https://example.test/data", 503, "unavailable", {}, None), URLError("other network failure")])
def test_dns_retry_is_bounded_and_other_failures_do_not_retry(monkeypatch, failure):
    calls = []

    def opener(*_args, **_kwargs):
        calls.append(1)
        raise failure

    monkeypatch.setattr(capture.time, "sleep", lambda _seconds: None)
    with pytest.raises(RuntimeError) as exc:
        capture._fetch_one("https://example.test/data", timeout_seconds=1, opener=opener, kind="test")
    assert len(calls) == (2 if isinstance(failure, URLError) and not isinstance(failure, HTTPError) and isinstance(failure.reason, socket.gaierror) else 1)
    assert f"dns_retries={len(calls) - 1}" in str(exc.value)
