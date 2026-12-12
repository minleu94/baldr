"""2026-12-11 排程修復定向回歸測試。

涵蓋：
1. tpex.terminated_listing 的唯讀 POST 查詢納入 520/5xx 有界重試。
2. B07 PIT taxonomy PDF 抓取對暫時性 RemoteDisconnected 進行有界重試且保留 fail-closed。
3. Paper 09:00 session-open capture 透過 extra_symbols 納入既有持倉標的，同時維持 recommendation identity 不變。
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from http.client import RemoteDisconnected
import io
import json
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

import pytest

from data_module import pit_taxonomy_source_producer as pit_mod
from data_module import paper_event_source_capture as paper_cap_mod
from scripts import refresh_current_market_status_observation as cms_mod


class _DummyResponse:
    def __init__(self, body: bytes, *, status: int = 200, url: str = "https://example.test/doc.pdf") -> None:
        self._buf = io.BytesIO(body)
        self.status = status
        self._url = url
        self.headers = {"Content-Type": "application/pdf", "Date": "Fri, 11 Dec 2026 00:00:00 GMT"}

    def read1(self, size: int = -1) -> bytes:
        return self._buf.read(size)

    def read(self, size: int = -1) -> bytes:
        return self._buf.read(size)

    def geturl(self) -> str:
        return self._url

    def __enter__(self) -> "_DummyResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


def test_current_market_status_retry_allows_post_for_520() -> None:
    captured_adapters: list[object] = []

    class _FakeSession:
        def mount(self, prefix: str, adapter: object) -> None:
            captured_adapters.append(adapter)

        def request(self, *args, **kwargs):
            resp = MagicMock()
            resp.content = b'{"stat":"ok"}'
            resp.status_code = 200
            resp.headers = {"Content-Type": "application/json"}
            resp.url = "https://www.tpex.org.tw/www/zh-tw/company/deListed"
            return resp

        def close(self) -> None:
            return None

    with patch.object(cms_mod.requests, "Session", return_value=_FakeSession()):
        body, status, *_ = cms_mod._fetch_bytes(
            "https://www.tpex.org.tw/www/zh-tw/company/deListed",
            timeout=10.0,
            method="POST",
            params={"response": "json"},
        )

    assert status == 200
    assert body == b'{"stat":"ok"}'
    assert len(captured_adapters) == 1
    retry = getattr(captured_adapters[0], "max_retries")
    assert 520 in retry.status_forcelist
    assert "POST" in retry.allowed_methods
    assert "GET" in retry.allowed_methods


def test_pit_taxonomy_fetch_retries_remote_disconnected_then_succeeds() -> None:
    calls = {"count": 0}

    def _fake_urlopen(request, timeout=30):
        calls["count"] += 1
        assert request.get_header("Connection") == "close"
        if calls["count"] == 1:
            raise RemoteDisconnected("Remote end closed connection without response")
        if calls["count"] == 2:
            raise URLError(ConnectionResetError(10054, "connection reset"))
        return _DummyResponse(b"%PDF-1.4\nok")

    with (
        patch.object(pit_mod, "urlopen", side_effect=_fake_urlopen),
        patch.object(pit_mod, "sleep", return_value=None) as sleep_mock,
    ):
        resp = pit_mod.fetch_official_pit_taxonomy_source("https://www.tpex.org.tw/storage/taxonomy.pdf")

    assert calls["count"] == 3
    assert sleep_mock.call_count == 2
    assert resp.body == b"%PDF-1.4\nok"
    assert resp.metadata["http_status"] == 200


def test_pit_taxonomy_fetch_fails_closed_after_bounded_retries() -> None:
    calls = {"count": 0}

    def _always_disconnect(request, timeout=30):
        calls["count"] += 1
        raise RemoteDisconnected("Remote end closed connection without response")

    with (
        patch.object(pit_mod, "urlopen", side_effect=_always_disconnect),
        patch.object(pit_mod, "sleep", return_value=None),
    ):
        with pytest.raises(pit_mod.PITTaxonomySourceError, match="RemoteDisconnected"):
            pit_mod.fetch_official_pit_taxonomy_source("https://www.tpex.org.tw/storage/taxonomy.pdf")

    assert calls["count"] == pit_mod.PIT_TAXONOMY_FETCH_TRANSIENT_MAX_ATTEMPTS


def test_pit_taxonomy_fetch_does_not_retry_http_error() -> None:
    calls = {"count": 0}

    def _http_500(request, timeout=30):
        calls["count"] += 1
        raise HTTPError(
            url=request.full_url,
            code=500,
            msg="Internal Server Error",
            hdrs={"Content-Type": "text/plain"},
            fp=io.BytesIO(b"error"),
        )

    with (
        patch.object(pit_mod, "urlopen", side_effect=_http_500),
        patch.object(pit_mod, "sleep", return_value=None) as sleep_mock,
    ):
        resp = pit_mod.fetch_official_pit_taxonomy_source("https://www.tpex.org.tw/storage/taxonomy.pdf")

    assert calls["count"] == 1
    assert sleep_mock.call_count == 0
    assert resp.metadata["http_status"] == 500


def test_paper_capture_for_recommendation_includes_extra_holding_symbols(tmp_path: Path) -> None:
    rec_path = tmp_path / "paper_frozen_rec.json"
    rec_path.write_text("{}", encoding="utf-8")
    durable_root = tmp_path / "event_captures"
    durable_root.mkdir()
    out_dir = tmp_path / "temp_out"
    out_dir.mkdir()

    fake_identity = {
        "path": str(rec_path),
        "file_hash": "sha256:" + "a" * 64,
        "content_hash": "sha256:" + "b" * 64,
        "result_id": "rec_test",
        "portfolio_id": "paper-main",
        "profile_id": "scheduled_daily_research_default_v1",
        "created_at": "2026-12-10T13:10:00+00:00",
        "decision_date": "2026-12-10",
        "symbols": ["1104", "1325"],
        "raw_row_count": 2,
    }
    captured_symbols: list[tuple[str, ...]] = []

    def _fake_capture(*, symbols, **kwargs):
        captured_symbols.append(tuple(symbols))
        return {
            "market_source": {"status": "captured"},
            "captured_symbols": list(symbols),
        }

    def _fake_persist(result, *, durable_root, allowed_root):
        return {
            "market_source": result["market_source"],
            "capture_path": str(durable_root / "capture.json"),
            "capture_file_hash": "sha256:" + "c" * 64,
            "raw_response_path": str(durable_root / "raw_response.bin"),
            "raw_response_hash": "sha256:" + "d" * 64,
            "manifest_path": str(durable_root / "manifest.json"),
            "manifest_file_hash": "sha256:" + "e" * 64,
            "readback_verified": True,
        }

    with (
        patch.object(paper_cap_mod, "_load_frozen_recommendation_identity", return_value=dict(fake_identity)),
        patch.object(paper_cap_mod, "capture_twse_session_open_prices", side_effect=_fake_capture),
        patch.object(paper_cap_mod, "persist_twse_event_source_capture", side_effect=_fake_persist),
    ):
        result = paper_cap_mod.capture_twse_session_open_prices_for_recommendation(
            recommendation_path=rec_path,
            execution_date=date(2026, 12, 11),
            output_dir=out_dir,
            durable_root=durable_root,
            allowed_durable_root=tmp_path,
            now=datetime(2026, 12, 11, 1, 5, tzinfo=timezone.utc),
            extra_symbols=("1435", "1104"),
        )

    # 抓價清單涵蓋推薦名單與既有持倉（去重），且 identity["symbols"] 維持原本推薦名單
    assert captured_symbols == [("1104", "1325", "1435")]
    assert result["recommendation"]["symbols"] == ["1104", "1325"]
