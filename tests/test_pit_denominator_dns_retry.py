from __future__ import annotations

import socket
from datetime import date, datetime, timedelta, timezone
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


def test_tpex_swagger_connection_reset_retries_once_with_new_response(monkeypatch):
    calls = []

    def opener(*_args, **_kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise URLError(ConnectionResetError(10054, "connection reset"))
        return _Response()

    monkeypatch.setattr(capture.time, "sleep", lambda _seconds: None)
    body, metadata = capture._fetch_one(
        "https://example.test/data", timeout_seconds=1, opener=opener, kind="tpex official Swagger"
    )
    assert body == b"{}"
    assert len(calls) == 2
    assert metadata["dns_retry_count"] == 0
    assert metadata["connection_reset_retry_count"] == 1
    assert metadata["captured_at"]


def test_tpex_swagger_connection_reset_retry_is_bounded(monkeypatch):
    calls = []

    def opener(*_args, **_kwargs):
        calls.append(1)
        raise URLError(ConnectionResetError(10054, "connection reset"))

    monkeypatch.setattr(capture.time, "sleep", lambda _seconds: None)
    with pytest.raises(RuntimeError, match="connection_reset_retries=1"):
        capture._fetch_one("https://example.test/data", timeout_seconds=1, opener=opener, kind="tpex official Swagger")
    assert len(calls) == 2


def test_connection_reset_in_other_source_is_not_retried(monkeypatch):
    calls = []

    def opener(*_args, **_kwargs):
        calls.append(1)
        raise URLError(ConnectionResetError(10054, "connection reset"))

    monkeypatch.setattr(capture.time, "sleep", lambda _seconds: None)
    with pytest.raises(RuntimeError, match="connection_reset_retries=0"):
        capture._fetch_one("https://example.test/data", timeout_seconds=1, opener=opener, kind="twse official Swagger")
    assert len(calls) == 1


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


def test_tpex_json_body_timeout_recovers_with_bounded_backoff(monkeypatch):
    calls = []
    sleeps = []

    class TimeoutResponse(_Response):
        def read(self, _limit):
            raise TimeoutError("body timed out")

    def opener(*_args, **_kwargs):
        calls.append(1)
        return TimeoutResponse() if len(calls) < 4 else _Response()

    monkeypatch.setattr(capture.time, "sleep", sleeps.append)
    body, metadata = capture._fetch_one(
        "https://example.test/data", timeout_seconds=1, opener=opener, kind="tpex official JSON"
    )
    assert body == b"{}"
    assert len(calls) == 4 and sleeps == [2, 5, 10]
    assert metadata["transport_retry_count"] == 3
    assert len(metadata["transport_retry_errors"]) == 3


def test_tpex_json_permanent_timeout_does_not_loop(monkeypatch):
    calls = []
    def opener(*_args, **_kwargs):
        calls.append(1)
        raise URLError(TimeoutError("timeout"))
    monkeypatch.setattr(capture.time, "sleep", lambda _: None)
    with pytest.raises(RuntimeError, match="attempts=4"):
        capture._fetch_one("https://example.test/data", timeout_seconds=1, opener=opener, kind="tpex official JSON")
    assert len(calls) == 4


@pytest.mark.parametrize("kind", ["twse official JSON", "tpex official JSON"])
def test_official_json_dns_reconnect_after_two_original_failures(monkeypatch, kind):
    calls, sleeps = [], []

    def opener(*_args, **_kwargs):
        calls.append(1)
        if len(calls) < 4:
            raise URLError(socket.gaierror(11001, "lookup failed"))
        return _Response()

    monkeypatch.setattr(capture.time, "sleep", sleeps.append)
    body, meta = capture._fetch_one("https://example.test/data", timeout_seconds=1, opener=opener, kind=kind)
    assert body == b"{}"
    assert len(calls) == 4 and sleeps == [2, 5, 10]
    assert meta["dns_retry_count"] == meta["transport_retry_count"] == 3


def test_twse_dns_permanent_failure_stops_after_four_attempts(monkeypatch):
    calls = []

    def opener(*_args, **_kwargs):
        calls.append(1)
        raise URLError(socket.gaierror(11001, "lookup failed"))

    monkeypatch.setattr(capture.time, "sleep", lambda _: None)
    with pytest.raises(RuntimeError, match="attempts=4"):
        capture._fetch_one("https://example.test/data", timeout_seconds=1, opener=opener, kind="twse official JSON")
    assert len(calls) == 4


def test_denominator_refuses_network_after_deadline(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(capture, "_require_output_root", lambda _: None)
    def opener(*_args, **_kwargs):
        calls.append(1)
        return _Response()
    with pytest.raises(RuntimeError, match="pit_denominator_capture_deadline_elapsed"):
        capture.capture_live_denominator(
            output_dir=tmp_path, coverage_start=date.today(), opener=opener,
            deadline=datetime.now(timezone.utc) - timedelta(seconds=1),
        )
    assert not calls


def test_dns_retry_does_not_open_after_deadline(tmp_path, monkeypatch):
    clock = datetime(2026, 12, 29, 0, 29, 59, tzinfo=timezone.utc)
    deadline = clock + timedelta(seconds=1)
    calls = []

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock.astimezone(tz)

    def sleep(seconds):
        nonlocal clock
        clock += timedelta(seconds=seconds)

    def opener(*_args, **_kwargs):
        calls.append(1)
        raise URLError(socket.gaierror(11001, "lookup failed"))

    monkeypatch.setattr(capture, "datetime", Clock)
    monkeypatch.setattr(capture.time, "sleep", sleep)
    monkeypatch.setattr(capture, "_require_output_root", lambda _: None)
    with pytest.raises(RuntimeError, match="pit_denominator_capture_deadline_elapsed"):
        capture.capture_live_denominator(
            output_dir=tmp_path, coverage_start=date(2026, 12, 29),
            opener=opener, deadline=deadline,
        )
    assert calls == [1]


def test_unregistered_license_preserves_rejected_raw_without_candidate(tmp_path, monkeypatch):
    import hashlib
    import json

    raw = b"<html>unregistered license</html>"
    monkeypatch.setattr(capture, "_require_output_root", lambda _: None)
    monkeypatch.setattr(capture, "_fetch_one", lambda *args, **kwargs: (raw, {"http_status": 200}))
    with pytest.raises(ValueError, match="license document fingerprint"):
        capture.capture_live_denominator(output_dir=tmp_path, coverage_start=date(2026, 12, 29))
    assert (tmp_path / "rejected-license.raw.html").read_bytes() == raw
    diagnostic = json.loads((tmp_path / "rejected-license.json").read_bytes())
    assert diagnostic["raw_sha256"] == "sha256:" + hashlib.sha256(raw).hexdigest()
    assert not (tmp_path / "denominator.json").exists()
