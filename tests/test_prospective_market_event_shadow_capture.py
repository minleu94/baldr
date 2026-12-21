from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

import pytest

from data_module.prospective_market_event_shadow_capture import (
    FetchResponse,
    STAGE1_ENDPOINTS,
    TPEX_REDUCTION_SOURCE_ID,
    capture_stage1_shadow_batch,
    evaluate_full_window_coverage,
)


def test_stage1_shadow_capture_persists_raw_custody_create_only(tmp_path: Path) -> None:
    def fake_fetch(ep):
        body = b"[]"
        if ep.source_id == TPEX_REDUCTION_SOURCE_ID:
            assert dict(ep.request_form) == {
                "startDate": "2026/12/21",
                "endDate": "2026/12/21",
                "response": "json",
            }
            body = _reduction_response("20261221~20261221")
        elif ep.source_id == "twse.attention.openapi":
            body = b'[{"Number":"0","Code":"","Date":""}]'
        return FetchResponse(
            final_url=ep.url,
            http_status=200,
            body=body,
            request_started_at="2026-12-21T12:00:00+00:00",
            response_body_completed_at="2026-12-21T12:00:01+00:00",
        )

    result = capture_stage1_shadow_batch(
        output_root=tmp_path,
        capture_date="2026-12-21",
        fetcher=fake_fetch,
        observed_at=datetime(2026, 12, 21, 12, 0, 2, tzinfo=timezone.utc),
    )
    assert result["status"] == "captured_complete"
    assert result["writes_sqlite"] is False
    assert result["formal_credit"] is False
    assert result["historical_pit_eligible"] is False
    assert len(result["entries"]) == len(STAGE1_ENDPOINTS)
    assert Path(str(result["manifest_path"])).is_file()
    manifest = json.loads(Path(str(result["manifest_path"])).read_bytes())
    assert all(entry["row_count"] == 0 for entry in manifest["entries"])


def _reduction_response(day_range: str, rows: list | None = None) -> bytes:
    data = rows if rows is not None else []
    return json.dumps({
        "stat": "ok",
        "date": day_range,
        "tables": [{
            "fields": ["恢復買賣日期", "股票代號", "減資恢復買賣開始日參考價格"],
            "totalCount": len(data),
            "data": data,
        }],
    }).encode("utf-8")


@pytest.mark.parametrize(
    ("body", "expected_status"),
    [
        (_reduction_response("20261221~20261221", [["1151221", "1234", "42"]]), "captured_complete"),
        (_reduction_response("20261220~20261220"), "partial_failed"),
        (_reduction_response("20261221~20261221", [["1151220", "1234", "42"]]), "partial_failed"),
        (b"<html>error</html>", "partial_failed"),
    ],
)
def test_stage1_reduction_requires_matching_date_and_keeps_raw(
    tmp_path: Path, body: bytes, expected_status: str,
) -> None:
    endpoint = next(ep for ep in STAGE1_ENDPOINTS if ep.source_id == TPEX_REDUCTION_SOURCE_ID)
    result = capture_stage1_shadow_batch(
        output_root=tmp_path,
        capture_date="2026-12-21",
        endpoints=(endpoint,),
        fetcher=lambda ep: FetchResponse(ep.url, 200, body, "", ""),
    )
    assert result["status"] == expected_status
    manifest_path = Path(str(result["manifest_path"]))
    assert (manifest_path.parent / "raw" / f"{endpoint.source_id}.bin").read_bytes() == body


def test_evaluate_full_window_coverage_rejects_partial_window_and_ambiguity() -> None:
    ok, diags = evaluate_full_window_coverage(
        market="tpex",
        family="corporate_action",
        window_trading_dates=("2026-12-18", "2026-12-21"),
        verified_custody_dates={("tpex", "corporate_action"): ("2026-12-18",)},
        outcome_price_date="2026-12-21",
    )
    assert ok is False
    assert "source_coverage_incomplete:missing_days:1" in diags

    ok_amb, diags_amb = evaluate_full_window_coverage(
        market="twse",
        family="corporate_action",
        window_trading_dates=("2026-12-18", "2026-12-21"),
        verified_custody_dates={("twse", "corporate_action"): ("2026-12-18", "2026-12-21")},
        outcome_price_date="2026-12-21",
        revision_ambiguity_count=1,
    )
    assert ok_amb is False
    assert "source_revision_ambiguity_present" in diags_amb

    ok_full, diags_full = evaluate_full_window_coverage(
        market="twse",
        family="corporate_action",
        window_trading_dates=("2026-12-18", "2026-12-21"),
        verified_custody_dates={("twse", "corporate_action"): ("2026-12-18", "2026-12-21")},
        outcome_price_date="2026-12-21",
    )
    assert ok_full is True
    assert diags_full == ()
def test_stage1_rejects_formal_output_before_fetch(tmp_path: Path, monkeypatch) -> None:
    formal_root = tmp_path / "formal"
    monkeypatch.setenv("DATA_ROOT", str(formal_root))
    with pytest.raises(ValueError, match="candidate_store_formal_data_root_forbidden"):
        capture_stage1_shadow_batch(
            output_root=formal_root,
            capture_date="2026-12-22",
            fetcher=lambda _: pytest.fail("正式目錄拒絕前不應送出請求"),
        )
    assert not formal_root.exists()
