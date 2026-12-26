from __future__ import annotations

import datetime as dt
import json
import io
import sys
from pathlib import Path

import pytest

from scripts import capture_ml_arena_odl_candidates as cli


def test_closed_session_redirected_to_cp1252(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def closed(*args: object) -> None:
        raise cli.SessionClosedError("休市")

    output = io.BytesIO()
    stream = io.TextIOWrapper(output, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", stream)
    monkeypatch.setattr(cli, "capture_candidate", closed)
    assert cli.main(["--output-root", str(tmp_path)]) == 0
    stream.flush()
    assert output.getvalue().decode("utf-8").strip() == "skip: 休市"


def _receipts() -> list[dict[str, object]]:
    result: list[dict[str, object]] = []
    for dataset_id in ("11761", "11549", "11755", "11871", "89748", "11677"):
        item: dict[str, object] = {
            "dataset_id": dataset_id,
            "status": "received",
            "http_status": 200,
            "schema_status": "valid",
            "error_class": None,
            "response_bytes": 100,
            "response_sha256": "a" * 64,
        }
        if dataset_id == "11871":
            item.update(status="failed", schema_status="not_checked", error_class="JSONDecodeError")
        result.append(item)
    return result


def _manifest(day: dt.date, status: str) -> dict[str, object]:
    return {
        "source_date": day.isoformat(),
        "run_status": status,
        "candidate_only": True,
        "feature_eligible": False,
        "label_eligible": False,
        "training_eligible": False,
        "source_errors": [] if status == "captured_candidate_only" else ["no_common_stock_and_index_market_data_date"],
    }


def test_retry_creates_two_complete_independent_captures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    runs: list[Path] = []

    def capture(day: dt.date, _root: Path) -> tuple[Path, dict[str, object]]:
        path = tmp_path / f"run-{len(runs) + 1}"
        path.mkdir()
        status = "captured_degraded_candidate_only" if not runs else "captured_candidate_only"
        manifest = _manifest(day, status)
        (path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (path / "source_receipts.json").write_text(json.dumps(_receipts()), encoding="utf-8")
        runs.append(path)
        return path, manifest

    monkeypatch.setattr(cli, "capture_candidate", capture)
    assert cli.main(["--output-root", str(tmp_path), "--retry-tri-json-once"]) == 0
    assert len(runs) == 2
    output = capsys.readouterr().out
    assert '"event": "retry_after_tri_json_decode"' in output
    decoder = json.JSONDecoder()
    event, end = decoder.raw_decode(output)
    final, _ = decoder.raw_decode(output[end:].lstrip())
    assert event["first_run_dir"] == str(runs[0])
    assert final["run_dir"] == str(runs[1])
    assert json.loads((runs[0] / "manifest.json").read_text())["run_status"] == "captured_degraded_candidate_only"


@pytest.mark.parametrize("change", ["tri_http", "other_failure", "other_schema", "bad_hash", "duplicate"])
def test_retry_refuses_unverified_or_other_source_failures(tmp_path: Path, change: str) -> None:
    receipts = _receipts()
    if change == "tri_http":
        receipts[3]["http_status"] = 503
    elif change == "other_failure":
        receipts[1]["status"] = "failed"
    elif change == "other_schema":
        receipts[1]["schema_status"] = "invalid"
    elif change == "bad_hash":
        receipts[3]["response_sha256"] = "not-a-hash"
    else:
        receipts[0]["dataset_id"] = "11549"
    (tmp_path / "source_receipts.json").write_text(json.dumps(receipts), encoding="utf-8")
    day = dt.date(2026, 11, 19)
    assert not cli._retryable_tri_decode(tmp_path, _manifest(day, "captured_degraded_candidate_only"), day)


def test_retry_keeps_second_degraded_result_as_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs: list[Path] = []

    def capture(day: dt.date, _root: Path) -> tuple[Path, dict[str, object]]:
        path = tmp_path / f"run-{len(runs) + 1}"
        path.mkdir()
        manifest = _manifest(day, "captured_degraded_candidate_only")
        (path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (path / "source_receipts.json").write_text(json.dumps(_receipts()), encoding="utf-8")
        runs.append(path)
        return path, manifest

    monkeypatch.setattr(cli, "capture_candidate", capture)
    assert cli.main(["--output-root", str(tmp_path), "--retry-tri-json-once"]) == 3
    assert len(runs) == 2
