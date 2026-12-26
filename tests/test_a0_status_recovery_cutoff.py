"""A0 歷史市場狀態快照的截止時間回歸。"""

import hashlib
import importlib.util
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    not (Path(__file__).resolve().parents[1] / "output/tasks/ml-arena-a0-phase3-20261130/a0_sources.py").is_file(),
    reason="本機 A0 來源程式未安裝",
)


def test_recovery_after_cutoff_only_reuses_timely_sources(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[1] / "output/tasks/ml-arena-a0-phase3-20261130/a0_sources.py"
    spec = importlib.util.spec_from_file_location("a0_sources_cutoff_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tz = timezone(timedelta(hours=8))
    monkeypatch.setattr(module, "NOW", lambda: datetime(2026, 12, 26, tzinfo=tz))
    monkeypatch.setattr(module, "_checked_current_status", lambda *args: (_ for _ in ()).throw(module.SourceIssue("missing")))
    folder = tmp_path / "status_recovery/cms_20261222T100000Z-test"
    folder.mkdir(parents=True)
    raw_file = folder / "source.bin"
    raw_file.write_bytes(b"source")
    digest = hashlib.sha256(b"source").hexdigest()
    required = {"twse.current_roster", "tpex.current_otc_roster"} | {
        f"{venue}.{field}" for venue in ("twse", "tpex")
        for field in ("suspension_events", "disposition_current", "terminated_listing")
    }
    def write_snapshot(observed):
        snapshot = {"observed_at": observed, "source_captures": [
            {"source_id": source, "status": "captured", "raw_path": str(raw_file),
             "raw_sha256": digest, "captured_at": observed} for source in required
        ]}
        content = json.dumps(snapshot).encode()
        (folder / "snapshot.json").write_bytes(content)
        (folder / "manifest.json").write_text(json.dumps({"snapshot_sha256": hashlib.sha256(content).hexdigest()}))

    deadline = datetime(2026, 12, 23, 8, 30, tzinfo=tz)
    write_snapshot("2026-12-22T18:00:00+08:00")
    _, evidence = module.checked_status_or_capture("2026-12-22", tmp_path, deadline)
    assert evidence["reused_same_window_capture"] is True
    write_snapshot("2026-12-23T08:30:00+08:00")
    with pytest.raises(module.SourceIssue, match="missing"):
        module.checked_status_or_capture("2026-12-22", tmp_path, deadline)


def test_current_snapshot_rejects_observation_at_deadline(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[1] / "output/tasks/ml-arena-a0-phase3-20261130/a0_sources.py"
    spec = importlib.util.spec_from_file_location("a0_sources_current_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "RELEASE", tmp_path)
    tz = timezone(timedelta(hours=8))
    monkeypatch.setattr(module, "NOW", lambda: datetime(2026, 12, 26, tzinfo=tz))
    folder = tmp_path / "current_market_status/cms_20261222T100000Z-test"
    folder.mkdir(parents=True)
    snapshot = json.dumps({"observed_at": "2026-12-22T18:00:00+08:00"}).encode()
    (folder / "snapshot.json").write_bytes(snapshot)
    (folder / "manifest.json").write_text(json.dumps({"snapshot_sha256": hashlib.sha256(snapshot).hexdigest()}))
    with pytest.raises(module.SourceIssue, match="ineligible"):
        module._checked_current_status("2026-12-22", datetime(2026, 12, 22, 18, tzinfo=tz))


@pytest.mark.parametrize("defect", ["future_capture", "duplicate_source", "naive_observation", "none"])
def test_current_snapshot_requires_consistent_source_times(tmp_path, monkeypatch, defect):
    path = Path(__file__).resolve().parents[1] / "output/tasks/ml-arena-a0-phase3-20261130/a0_sources.py"
    spec = importlib.util.spec_from_file_location("a0_sources_current_time_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tz = timezone(timedelta(hours=8))
    monkeypatch.setattr(module, "NOW", lambda: datetime(2026, 12, 26, tzinfo=tz))
    monkeypatch.setattr(module, "RELEASE", tmp_path)
    folder = tmp_path / "current_market_status/cms_20261222T100000Z-test"
    folder.mkdir(parents=True)
    source = folder / "raw.bin"
    source.write_bytes(b"data")
    digest = hashlib.sha256(b"data").hexdigest()
    captures = [
        {"source_id": f"{venue}.{status}", "status": "captured", "raw_path": str(source),
         "raw_sha256": digest, "captured_at": "2026-12-22T17:59:00+08:00"}
        for venue in ("twse", "tpex")
        for status in ("suspension_events", "disposition_current", "terminated_listing")
    ]
    if defect == "future_capture":
        captures[0]["captured_at"] = "2026-12-22T18:01:00+08:00"
    if defect == "duplicate_source":
        captures.append(captures[0])
    observed = "2026-12-22T18:00:00" if defect == "naive_observation" else "2026-12-22T18:00:00+08:00"
    data = json.dumps({"observed_at": observed, "source_captures": captures}).encode()
    (folder / "snapshot.json").write_bytes(data)
    (folder / "manifest.json").write_text(json.dumps({"snapshot_sha256": hashlib.sha256(data).hexdigest()}))
    if defect == "none":
        _, reference = module._checked_current_status("2026-12-22", datetime(2026, 12, 23, 8, 30, tzinfo=tz))
        assert len(reference["raw_sources"]) == 6
    else:
        with pytest.raises(module.SourceIssue):
            module._checked_current_status("2026-12-22", datetime(2026, 12, 23, 8, 30, tzinfo=tz))


def test_current_snapshot_accepts_post_midnight_catchup_before_preopen_cutoff(tmp_path, monkeypatch):
    """StartWhenAvailable 於午夜後至次一交易日 08:30 前補跑產出的正式現況快照，仍屬盤前截止前有效觀測。"""
    path = Path(__file__).resolve().parents[1] / "output/tasks/ml-arena-a0-phase3-20261130/a0_sources.py"
    spec = importlib.util.spec_from_file_location("a0_sources_post_midnight_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tz = timezone(timedelta(hours=8))
    monkeypatch.setattr(module, "NOW", lambda: datetime(2026, 12, 26, tzinfo=tz))
    monkeypatch.setattr(module, "RELEASE", tmp_path)
    # UTC 2026-12-22T16:15Z == 台北 2026-12-23T00:15+08:00（早於 08:30 截止）
    folder = tmp_path / "current_market_status/cms_20261222T161500Z-catchup"
    folder.mkdir(parents=True)
    source = folder / "raw.bin"
    source.write_bytes(b"data")
    digest = hashlib.sha256(b"data").hexdigest()
    captures = [
        {"source_id": f"{venue}.{status}", "status": "captured", "raw_path": str(source),
         "raw_sha256": digest, "captured_at": "2026-12-23T00:14:00+08:00"}
        for venue in ("twse", "tpex")
        for status in ("suspension_events", "disposition_current", "terminated_listing")
    ]
    data = json.dumps({"observed_at": "2026-12-23T00:15:00+08:00", "source_captures": captures}).encode()
    (folder / "snapshot.json").write_bytes(data)
    (folder / "manifest.json").write_text(json.dumps({"snapshot_sha256": hashlib.sha256(data).hexdigest()}))
    _, reference = module._checked_current_status("2026-12-22", datetime(2026, 12, 23, 8, 30, tzinfo=tz))
    assert reference["observed_at"] == "2026-12-23T00:15:00+08:00"
    assert len(reference["raw_sources"]) == 6
    # 若截止設在 00:15 當下，則必須拒絕
    with pytest.raises(module.SourceIssue, match="ineligible"):
        module._checked_current_status("2026-12-22", datetime(2026, 12, 23, 0, 15, tzinfo=tz))
