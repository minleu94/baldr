from __future__ import annotations

import ast
import contextlib
from pathlib import Path
import sqlite3

import pytest

from app_module.corporate_action_policy import (
    CorporateActionPolicy,
    CorporateActionProvider,
)
from app_module.trading_restriction_policy import (
    TradingRestrictionPolicy,
    TradingRestrictionProvider,
)
from data_module.p0_corporate_restriction_shadow_ingest import (
    DEFAULT_FORMAL_DATA_ROOT,
    ingest_raw_rows,
)


def test_ingest_refuses_formal_data_root(tmp_path: Path) -> None:
    forbidden = tmp_path / "FA_Data"
    forbidden.mkdir()
    target = forbidden / "sqlite" / "twstock.db"

    with pytest.raises(ValueError, match="candidate_store_formal_data_root_forbidden"):
        ingest_raw_rows(
            target,
            source_id="corporate_action.ex_dividend_timeline",
            rows=[],
            decision_date="2026-12-09",
            forbidden_roots=(forbidden,),
        )

    with pytest.raises(ValueError, match="candidate_store_formal_data_root_forbidden"):
        ingest_raw_rows(
            DEFAULT_FORMAL_DATA_ROOT / "sqlite" / "twstock.db",
            source_id="corporate_action.ex_dividend_timeline",
            rows=[],
            decision_date="2026-12-09",
        )


def test_corporate_action_and_restriction_credibility_end_to_end(tmp_path: Path) -> None:
    candidate_db = tmp_path / "candidate_events.sqlite"

    corp_summary = ingest_raw_rows(
        candidate_db,
        source_id="corporate_action.ex_dividend_timeline",
        decision_date="2026-12-09",
        rows=[
            {
                "symbol": "2330",
                "event_type": "ex_dividend",
                "event_date": "2026-12-05",
                "announcement_date": "2026-11-20",
                "available_date": "2026-11-21",
                "source_version": "twse-TWT49U-range.v1",
            },
            # 未來可得日必須被擋下，不可寫入事件表
            {
                "symbol": "2317",
                "event_type": "ex_dividend",
                "event_date": "2026-12-06",
                "announcement_date": "2026-12-01",
                "available_date": "2026-12-15",
                "source_version": "twse-TWT49U-range.v1",
            },
        ],
    )
    assert corp_summary.corporate_events_written == 1
    assert corp_summary.blocked_observations_recorded == 1
    assert corp_summary.formal_eligible is False
    assert corp_summary.research_only is True

    restr_summary = ingest_raw_rows(
        candidate_db,
        source_id="microstructure.suspended_halt_resume",
        decision_date="2026-12-09",
        rows=[
            {
                "symbol": "2454",
                "restriction_type": "suspended",
                "effective_from": "2026-12-04",
                "effective_to": "2026-12-05",
                "available_date": "2026-12-03",
                "source_version": "twse-TWTAWU-range.v1",
            },
        ],
    )
    assert restr_summary.restriction_events_written == 1
    assert restr_summary.blocked_observations_recorded == 0

    corp_policy = CorporateActionPolicy(CorporateActionProvider(candidate_db))
    assert corp_policy.check_corporate_action_gap("2330", "2026-12-01", "2026-12-09") == [
        "corporate_action_gap_detected"
    ]
    # 2317 因 future_available_date 被擋下，不應出現在事件表
    assert corp_policy.check_corporate_action_gap("2317", "2026-12-01", "2026-12-09") == []

    restr_policy = TradingRestrictionPolicy(TradingRestrictionProvider(candidate_db))
    assert "trading_restriction_gap_detected" in restr_policy.check_restriction_gap(
        "2454", "2026-12-01", "2026-12-09"
    )
    assert restr_policy.check_restriction_gap("2330", "2026-12-01", "2026-12-09") == []

    # 驗證 lineage 與 audit 表皆有完整保存
    with contextlib.closing(sqlite3.connect(candidate_db)) as conn:
        corp_row = conn.execute(
            "SELECT source_id, source_version, available_date, raw_payload_sha256 "
            "FROM corporate_action_events WHERE stock_code='2330'"
        ).fetchone()
        assert corp_row is not None
        assert corp_row[0] == "corporate_action.ex_dividend_timeline"
        assert corp_row[1] == "twse-TWT49U-range.v1"
        assert corp_row[2] == "2026-11-21"
        assert str(corp_row[3]).startswith("sha256:")

        audit_blocked = conn.execute(
            "SELECT symbol, status, diagnostics_json FROM p0_shadow_ingest_audit WHERE status='blocked'"
        ).fetchall()
        assert len(audit_blocked) == 1
        assert audit_blocked[0][0] == "2317"
        assert "future_available_date" in audit_blocked[0][2]


def test_shadow_ingest_is_idempotent_on_repeat(tmp_path: Path) -> None:
    candidate_db = tmp_path / "candidate_idempotent.sqlite"
    row = {
        "symbol": "2330",
        "event_type": "capital_reduction",
        "event_date": "2026-12-05",
        "announcement_date": "2026-11-10",
        "available_date": "2026-11-11",
        "source_version": "twse-TWTAUU-range.v1",
    }
    first = ingest_raw_rows(
        candidate_db,
        source_id="corporate_action.reduction_split_par_value",
        rows=[row],
        decision_date="2026-12-09",
    )
    second = ingest_raw_rows(
        candidate_db,
        source_id="corporate_action.reduction_split_par_value",
        rows=[row],
        decision_date="2026-12-09",
    )
    assert first.corporate_events_written == 1
    assert second.corporate_events_written == 1

    with contextlib.closing(sqlite3.connect(candidate_db)) as conn:
        count = conn.execute("SELECT COUNT(*) FROM corporate_action_events").fetchone()[0]
        assert count == 1


def test_no_formal_decision_module_imports_shadow_ingest() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    forbidden_consumers = (
        repo_root / "decision_module",
        repo_root / "portfolio_module",
    )
    for folder in forbidden_consumers:
        if not folder.exists():
            continue
        for py_file in folder.rglob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8-sig"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert "p0_corporate_restriction_shadow_ingest" not in alias.name
                elif isinstance(node, ast.ImportFrom):
                    assert "p0_corporate_restriction_shadow_ingest" not in (node.module or "")
