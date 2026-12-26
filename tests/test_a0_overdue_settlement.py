"""檢查逾期結算與缺失盤前決策的執行順序。"""

import importlib.util
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    not (Path(__file__).resolve().parents[1] / "output/tasks/ml-arena-a0-phase3-20261130/a0_paper.py").is_file(),
    reason="本機 A0 排程程式未安裝",
)


def test_overdue_settlement_precedes_missing_current_decision(tmp_path, monkeypatch):
    task = Path(__file__).resolve().parents[1] / "output/tasks/ml-arena-a0-phase3-20261130"
    monkeypatch.syspath_prepend(str(task))
    spec = importlib.util.spec_from_file_location("a0_paper_order_test", task / "a0_paper.py")
    paper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(paper)
    monkeypatch.setattr(paper, "pinned", lambda *args: b"")
    monkeypatch.setattr(paper, "NOW", lambda: datetime(2026, 12, 24, 21, tzinfo=timezone(timedelta(hours=8))))
    monkeypatch.setattr(paper, "day_state", lambda day: (True, "open"))
    account = {"positions": [{"symbol": "2330"}], "claims": []}
    decision = {"stage": "decision_lock", "decision_date": "2026-12-21", "execution_date": "2026-12-22"}
    entries = {
        "decision_20261221.json": ({"receipt_sha256": "abc"}, decision),
        "settlement_20261221.json": ({}, {"stage": "settlement", "execution_date": "2026-12-21"}),
    }
    monkeypatch.setattr(paper, "manifest", lambda root, proof: (entries.copy(), "chain"))
    monkeypatch.setattr(paper, "previous_account", lambda _: account)
    monkeypatch.setattr(paper, "observed_taiex_sessions", lambda day, *args: ["2026-12-21", "2026-12-22"])
    monkeypatch.setattr(paper, "build_settlement", lambda *args: {"stage": "settlement", "status": "SETTLED", "account": account})
    writes = []

    def add_receipt(root, proof, stage, day, payload, chain):
        writes.append((stage, day))
        entries[paper.name(stage, day)] = ({}, payload)
        return "next"

    monkeypatch.setattr(paper, "add_receipt", add_receipt)
    with pytest.raises(paper.SourceIssue, match="missing_preopen_decision_with_open_holdings:2026-12-24"):
        paper.run(tmp_path, "prospective", False)
    assert writes == [("settlement", "2026-12-22")]


def test_settlement_cannot_skip_intervening_holding_session(tmp_path, monkeypatch):
    task = Path(__file__).resolve().parents[1] / "output/tasks/ml-arena-a0-phase3-20261130"
    monkeypatch.syspath_prepend(str(task))
    spec = importlib.util.spec_from_file_location("a0_paper_settlement_gap_test", task / "a0_paper.py")
    paper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(paper)
    monkeypatch.setattr(paper, "pinned", lambda *args: b"")
    monkeypatch.setattr(paper, "NOW", lambda: datetime(2026, 12, 24, 21, tzinfo=timezone(timedelta(hours=8))))
    monkeypatch.setattr(paper, "day_state", lambda day: (True, "open"))
    account = {"positions": [{"symbol": "2330"}], "claims": []}
    entries = {
        "settlement_20261221.json": ({}, {"stage": "settlement", "execution_date": "2026-12-21"}),
        "decision_20261223.json": ({}, {"stage": "decision_lock", "execution_date": "2026-12-24"}),
    }
    monkeypatch.setattr(paper, "manifest", lambda root, proof: (entries.copy(), "chain"))
    monkeypatch.setattr(paper, "previous_account", lambda _: account)
    monkeypatch.setattr(paper, "observed_taiex_sessions", lambda day, *args: [
        "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"
    ])
    with pytest.raises(paper.SourceIssue, match="unresolved_holding_sessions:2026-12-22,2026-12-23"):
        paper.run(tmp_path, "prospective", False)


@pytest.mark.parametrize("account", [
    {"positions": [{"symbol": "2330"}], "claims": []},
    {"positions": [], "claims": [{"kind": "cash"}]},
])
def test_missing_holding_session_blocks_new_decision(tmp_path, monkeypatch, account):
    task = Path(__file__).resolve().parents[1] / "output/tasks/ml-arena-a0-phase3-20261130"
    monkeypatch.syspath_prepend(str(task))
    spec = importlib.util.spec_from_file_location("a0_paper_gap_test", task / "a0_paper.py")
    paper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(paper)
    monkeypatch.setattr(paper, "pinned", lambda *args: b"")
    monkeypatch.setattr(paper, "NOW", lambda: datetime(2026, 12, 28, 8, tzinfo=timezone(timedelta(hours=8))))
    monkeypatch.setattr(paper, "day_state", lambda day: (True, "open"))
    entries = {"settlement_20261222.json": ({}, {"stage": "settlement", "execution_date": "2026-12-22", "account": account})}
    monkeypatch.setattr(paper, "manifest", lambda root, proof: (entries.copy(), "chain"))
    monkeypatch.setattr(paper, "previous_account", lambda _: account)
    monkeypatch.setattr(paper, "observed_taiex_sessions", lambda day, *args: ["2026-12-22", "2026-12-23", "2026-12-24"])
    with pytest.raises(paper.SourceIssue, match="unresolved_holding_sessions:2026-12-23,2026-12-24"):
        paper.run(tmp_path, "prospective", False)


def test_preopen_run_precaptures_ephemeral_status_before_delayed_daily_quotes_fail(tmp_path, monkeypatch):
    """即使前一晚 Quick Update 漏跑導致日線原件尚未就緒，盤前 07:50 仍須先鎖定無日期參數的即時市場狀態快照。"""
    task = Path(__file__).resolve().parents[1] / "output/tasks/ml-arena-a0-phase3-20261130"
    monkeypatch.syspath_prepend(str(task))
    spec = importlib.util.spec_from_file_location("a0_paper_precapture_test", task / "a0_paper.py")
    paper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(paper)
    tz = timezone(timedelta(hours=8))
    monkeypatch.setattr(paper, "pinned", lambda *args: b"")
    monkeypatch.setattr(paper, "NOW", lambda: datetime(2026, 12, 23, 7, 50, tzinfo=tz))
    monkeypatch.setattr(paper, "day_state", lambda day: (True, "open"))
    monkeypatch.setattr(paper, "_latest_calendar_session_before", lambda day: "2026-12-22")
    monkeypatch.setattr(paper, "next_sessions", lambda day, count: [{"date": "2026-12-23", "reason": "open"}])

    decision = {"stage": "decision_lock", "decision_date": "2026-12-21", "execution_date": "2026-12-22"}
    entries = {
        "decision_20261221.json": ({"receipt_sha256": "abc"}, decision),
        "settlement_20261221.json": ({}, {"stage": "settlement", "execution_date": "2026-12-21",
                                          "account": {"positions": [{"symbol": "2330"}], "claims": []}}),
    }
    monkeypatch.setattr(paper, "manifest", lambda root, proof: (entries.copy(), "chain"))
    precaptured = []

    def fake_checked_status_or_capture(day, raw, deadline):
        precaptured.append((day, deadline.isoformat()))
        return {"securities": []}, {"observed_at": "2026-12-23T07:50:00+08:00"}

    monkeypatch.setattr(paper, "checked_status_or_capture", fake_checked_status_or_capture)
    monkeypatch.setattr(
        paper,
        "observed_taiex_sessions",
        lambda *args: (_ for _ in ()).throw(paper.SourceIssue("official_daily_quote_custody_missing:TWSE:2026-12-22")),
    )

    with pytest.raises(paper.SourceIssue, match="official_daily_quote_custody_missing:TWSE:2026-12-22"):
        paper.run(tmp_path, "prospective", False)

    assert precaptured == [("2026-12-22", "2026-12-23T08:30:00+08:00")]


def _write_fake_cms_folder(folder: Path, observed_at: str, halted_symbols: tuple[str, ...] = ()) -> dict:
    import hashlib
    import json

    folder.mkdir(parents=True, exist_ok=True)
    required = [
        f"{venue}.{status}"
        for venue in ("twse", "tpex")
        for status in ("suspension_events", "disposition_current", "terminated_listing")
    ]
    captures = []
    raw_sources = {}
    for idx, key in enumerate(required):
        raw_path = folder / f"{idx}_{key}.raw"
        raw_bytes = f"{key}:{observed_at}".encode("utf-8")
        raw_sha = hashlib.sha256(raw_bytes).hexdigest()
        raw_path.write_bytes(raw_bytes)
        raw_sources[key] = raw_sha
        captures.append(
            {
                "source_id": key,
                "status": "captured",
                "captured_at": observed_at,
                "raw_path": str(raw_path),
                "raw_sha256": raw_sha,
            }
        )
    securities = [
        {
            "symbol": "2330",
            "market": "TWSE",
            "listing_status": "trading_halted" if "2330" in halted_symbols else "listed",
            "trading_restrictions": [],
        },
        {
            "symbol": "7717",
            "market": "TPEx",
            "listing_status": "listed",
            "trading_restrictions": [
                {
                    "source_id": "tpex.disposition_current",
                    "details": "DispositionPeriod=1151218~1151229",
                }
            ],
        },
    ]
    snap_obj = {
        "observed_at": observed_at,
        "source_captures": captures,
        "securities": securities,
    }
    snap_bytes = json.dumps(snap_obj, sort_keys=True).encode("utf-8")
    snap_sha = hashlib.sha256(snap_bytes).hexdigest()
    (folder / "snapshot.json").write_bytes(snap_bytes)
    (folder / "manifest.json").write_text(json.dumps({"snapshot_sha256": snap_sha}), encoding="utf-8")
    return {
        "folder": str(folder),
        "snapshot_path": str(folder / "snapshot.json"),
        "snapshot_sha256": snap_sha,
        "observed_at": observed_at,
        "raw_sources": raw_sources,
    }


def test_verified_bracketing_status_for_degraded_gap_accepts_identical_and_rejects_conflict(tmp_path, monkeypatch):
    """方案 A 雙端包夾快照在所有關聯標的狀態一致時放行，任一停牌／處置／下市欄位不同時必須 fail-closed。"""
    import hashlib
    import json

    task = Path(__file__).resolve().parents[1] / "output/tasks/ml-arena-a0-phase3-20261130"
    monkeypatch.syspath_prepend(str(task))
    spec = importlib.util.spec_from_file_location("a0_sources_bracketing_test", task / "a0_sources.py")
    sources = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sources)

    prior_spec = _write_fake_cms_folder(tmp_path / "cms_prior", "2026-12-21T20:52:42+08:00")
    post_ok_spec = _write_fake_cms_folder(tmp_path / "cms_post_ok", "2026-12-23T09:40:29+08:00")
    shadow_path = tmp_path / "shadow_manifest.json"
    shadow_bytes = json.dumps({"status": "captured_complete"}).encode("utf-8")
    shadow_path.write_bytes(shadow_bytes)

    auth_doc = {
        "schema_version": "a0_degraded_continuity_authorization.v1",
        "disposition_mode": "DEGRADED_CONTINUITY",
        "affected_settlement_date": "2026-12-22",
        "affected_no_decision_holding_sessions": ["2026-12-23", "2026-12-24"],
        "prospective_strict": False,
        "degraded_gap": True,
        "bracketing_official_status_evidence": {
            "prior_complete_snapshot": prior_spec,
            "post_cutoff_complete_snapshot": post_ok_spec,
            "same_morning_shadow_manifest": {
                "manifest_path": str(shadow_path),
                "manifest_sha256": hashlib.sha256(shadow_bytes).hexdigest(),
            },
        },
    }
    snap, meta = sources.verified_bracketing_status_for_degraded_gap("2026-12-22", auth_doc, {"2330", "7717"})
    assert snap["observed_at"] == "2026-12-23T09:40:29+08:00"
    assert meta["prospective_strict"] is False
    assert meta["degraded_gap"] is True
    assert meta["verified_symbol_count"] == 2

    post_conflict_spec = _write_fake_cms_folder(
        tmp_path / "cms_post_conflict", "2026-12-23T09:40:29+08:00", halted_symbols=("2330",)
    )
    conflict_auth = {
        **auth_doc,
        "bracketing_official_status_evidence": {
            **auth_doc["bracketing_official_status_evidence"],
            "post_cutoff_complete_snapshot": post_conflict_spec,
        },
    }
    with pytest.raises(sources.SourceIssue, match="degraded_gap_bracketing_status_conflict:2026-12-22:2330:is_halted"):
        sources.verified_bracketing_status_for_degraded_gap("2026-12-22", conflict_auth, {"2330", "7717"})


def test_manifest_validates_authorized_holding_reconciliation_and_rejects_unauthorized_or_buys(tmp_path, monkeypatch):
    """manifest() 僅接受具名授權且零買進的 holding_reconciliation_no_decision，未授權或含買進成交一律拒絕。"""
    task = Path(__file__).resolve().parents[1] / "output/tasks/ml-arena-a0-phase3-20261130"
    monkeypatch.syspath_prepend(str(task))
    spec = importlib.util.spec_from_file_location("a0_paper_holding_recon_test", task / "a0_paper.py")
    paper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(paper)

    monkeypatch.setattr(paper, "check_decision", lambda *args: None)
    monkeypatch.setattr(paper, "NOW", lambda: datetime(2026, 12, 27, 2, 30, tzinfo=timezone(timedelta(hours=8))))

    root = tmp_path / "prospective_isolated"
    terms = root / "terms"
    terms.mkdir(parents=True)
    auth_doc = {
        "schema_version": "a0_degraded_continuity_authorization.v1",
        "disposition_mode": "DEGRADED_CONTINUITY",
        "affected_settlement_date": "2026-12-22",
        "affected_no_decision_holding_sessions": ["2026-12-23"],
        "prospective_strict": False,
        "degraded_gap": True,
    }
    auth_sha = paper.save_new(terms, "continuity_gap_20261222.json", auth_doc)

    chain = paper.add_receipt(
        root,
        "dry_run",
        "decision",
        "2026-12-21",
        {"stage": "decision_lock", "decision_date": "2026-12-21", "execution_date": "2026-12-22"},
        None,
    )
    entries, _ = paper.manifest(root, "dry_run")
    d21_sha = entries["decision_20261221.json"][0]["receipt_sha256"]

    chain = paper.add_receipt(
        root,
        "dry_run",
        "settlement",
        "2026-12-22",
        {
            "stage": "settlement",
            "decision_date": "2026-12-21",
            "execution_date": "2026-12-22",
            "decision_sha256": d21_sha,
            "fills": [],
            "account": {"positions": [], "claims": []},
        },
        chain,
    )
    entries, _ = paper.manifest(root, "dry_run")
    s22_sha = entries["settlement_20261222.json"][0]["receipt_sha256"]

    chain = paper.add_receipt(
        root,
        "dry_run",
        "settlement",
        "2026-12-23",
        {
            "stage": "settlement",
            "settlement_kind": "holding_reconciliation_no_decision",
            "decision_date": None,
            "execution_date": "2026-12-23",
            "decision_sha256": None,
            "prior_settlement_date": "2026-12-22",
            "prior_settlement_sha256": s22_sha,
            "prospective_strict": False,
            "degraded_gap": True,
            "continuity_disposition": "DEGRADED_CONTINUITY",
            "continuity_authorization_sha256": auth_sha,
            "fills": [],
            "account": {"positions": [], "claims": []},
        },
        chain,
    )
    entries, _ = paper.manifest(root, "dry_run")
    assert len(entries) == 3

    # 未列入授權的 2026-12-24 或含買進 fills 的 holding_reconciliation_no_decision 必須被 manifest() 拒絕
    s23_sha = entries["settlement_20261223.json"][0]["receipt_sha256"]
    paper.add_receipt(
        root,
        "dry_run",
        "settlement",
        "2026-12-24",
        {
            "stage": "settlement",
            "settlement_kind": "holding_reconciliation_no_decision",
            "decision_date": None,
            "execution_date": "2026-12-24",
            "decision_sha256": None,
            "prior_settlement_date": "2026-12-23",
            "prior_settlement_sha256": s23_sha,
            "prospective_strict": False,
            "degraded_gap": True,
            "continuity_disposition": "DEGRADED_CONTINUITY",
            "continuity_authorization_sha256": auth_sha,
            "fills": [{"side": "buy", "symbol": "2330"}],
            "account": {"positions": [], "claims": []},
        },
        chain,
    )
    with pytest.raises(paper.SourceIssue, match="unauthorized_or_invalid_holding_reconciliation_settlement"):
        paper.manifest(root, "dry_run")

