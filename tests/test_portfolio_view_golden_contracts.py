"""Phase 3 PortfolioView Golden Characterization Tests.

在拆分 ``ui_qt/views/portfolio_view.py`` 之前鎖定金融呈現精度、
來源身分核對、唯讀資料庫 PIT cutoff、取消冪等性與研究安全旗標契約。
所有測試僅使用記憶體物件與隔離暫存目錄，不接觸正式資料庫。
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from app_module.decision_presentation import (
    POSITION_HEALTH_PRESENTATION_SCHEMA_VERSION,
    PositionHealthPresentationDTO,
    PositionHealthReadModel,
)
from ui_qt.views import portfolio_view as pv


def _sha(char: str = "a") -> str:
    return char * 64


def test_format_recorded_trade_costs_preserves_decimal_and_missing_coverage() -> None:
    assert "來源未提供彙總" in pv._format_recorded_trade_costs(None)
    assert "目前沒有已記錄交易" in pv._format_recorded_trade_costs(
        SimpleNamespace(trade_count=0)
    )
    summary = SimpleNamespace(
        trade_count=3,
        fees_by_currency={"TWD": Decimal("142.50"), "USD": Decimal("NaN")},
        fees_recorded_count=2,
        fees_missing_count=1,
        taxes_by_currency={"TWD": Decimal("300")},
        taxes_recorded_count=3,
        taxes_missing_count=0,
    )
    text = pv._format_recorded_trade_costs(summary)
    assert "TWD 142.50" in text
    assert "NaN" not in text
    assert "已記錄 2/3 筆；1 筆缺值或格式無效" in text
    assert "交易稅 TWD 300（已記錄 3/3 筆）" in text


def test_strategy_version_backtest_summary_never_zero_fills_invalid_values() -> None:
    assert (
        pv.format_strategy_version_backtest_summary(
            {
                "total_return": Decimal("0.1234"),
                "sharpe_ratio": Decimal("1.567"),
                "max_drawdown": Decimal("-0.089"),
            }
        )
        == "總報酬: +12.3%, Sharpe: 1.57, MaxDD: -8.9%"
    )
    missing = pv.format_strategy_version_backtest_summary(
        {"total_return": True, "sharpe_ratio": Decimal("Infinity"), "max_drawdown": None}
    )
    assert missing == "總報酬: 未提供, Sharpe: 未提供, MaxDD: 未提供"


def test_status_and_diagnostic_formatters_preserve_raw_codes() -> None:
    assert pv._paper_status_text("not_configured") == "尚未配置（not_configured）"
    assert pv._paper_status_text("ready", raw=False) == "可用"
    assert "符合最近已到期官方交易日（current）" == pv._paper_freshness_status_text("current")
    assert "candidate_only" in pv._paper_mark_data_freshness_text("candidate_only")
    assert "mismatch" in pv._paper_mark_price_reconciliation_text("mismatch")
    assert "paper_trade_ledger_db_missing" in pv._paper_diagnostic_text(
        "paper_trade_ledger_db_missing"
    )
    assert pv._paper_diagnostic_text("custom_unmapped_code") == "custom_unmapped_code"
    assert pv._paper_date_range("2026-01-01", "2026-12-28") == "2026-01-01 → 2026-12-28"
    assert pv._paper_date_range(None, "2026-12-28") == "起始日未知；截至 2026-12-28"
    assert pv._paper_date_range("", "") == "無日期資料"
    assert "future_rejected" in pv._quote_freshness_status_text("future_rejected")
    assert "2330" in pv._stress_diagnostic_text("current_price_missing:2330")
    assert "原碼：scenario_requires:price_source_availability" in pv._stress_diagnostic_text(
        "scenario_requires:price_source_availability"
    )
    assert pv._position_health_status_text("unproven", dimension="lineage") == "進場來源尚無法證明"
    assert pv._position_health_status_text("opaque_code", dimension="lineage") == "opaque_code"
    assert pv._paper_fill_import_error_label("event_date_invalid") == "成交日期格式無效"
    assert "fill_id" not in pv._paper_fill_import_error_label("fill_id_missing")


def test_identity_alias_and_json_wire_strict_type_guards() -> None:
    assert pv._saved_recommendation_stock_code({"stock_code": "2330", "證券代號": "2330"}) == "2330"
    assert pv._saved_recommendation_stock_code({"stock_code": "2330", "證券代號": "2317"}) is None
    assert pv._saved_recommendation_alias_conflicts_for_code(
        {"stock_code": "2330", "證券代號": "2317"}, "2330"
    )
    assert not pv._saved_recommendation_alias_conflicts_for_code(
        {"stock_code": "2330", "證券代號": "2317"}, "2454"
    )
    assert pv._consistent_fact(["2026-12-28", date(2026, 12, 28), None, ""]) == "2026-12-28"
    assert pv._consistent_fact(["2026-12-28", "2026-12-27"]) is None
    # bool 不得被當成 int 接受
    assert not pv._json_wire_values_match({"flag": True}, {"flag": 1})
    assert pv._json_wire_values_match({"nested": [1, "a", None]}, {"nested": [1, "a", None]})
    assert pv._portfolio_source_numeric_value(Decimal("123.4500")) == "123.4500"
    with pytest.raises(ValueError, match="必須有限"):
        pv._portfolio_source_numeric_value(Decimal("NaN"))


def test_read_only_sqlite_series_and_baseline_weights_enforce_pit(tmp_path: Path) -> None:
    db_path = tmp_path / "paper_state.sqlite"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE paper_portfolio_snapshots ("
            "portfolio_id TEXT, snapshot_id TEXT, source_result_id TEXT, "
            "decision_date TEXT, total_value TEXT)"
        )
        conn.executemany(
            "INSERT INTO paper_portfolio_snapshots VALUES (?, ?, ?, ?, ?)",
            [
                ("paper-main", "s1", "res_1", "2026-12-24", "1000000.50"),
                ("paper-main", "s2", "res_1", "2026-12-28", "1012345.75"),
                # 未來資料不得穿越 latest_date
                ("paper-main", "s3", "res_1", "2026-12-29", "9999999.00"),
            ],
        )
    series_1 = pv._read_paper_nav_series(db_path, "paper-main", "2026-12-28")
    series_2 = pv._read_paper_nav_series(db_path, "paper-main", "2026-12-28")
    assert series_1 == series_2 == [
        ("2026-12-24", Decimal("1000000.50")),
        ("2026-12-28", Decimal("1012345.75")),
    ]
    assert pv._read_paper_nav_series(tmp_path / "missing.sqlite", "paper-main", "2026-12-28") == []

    # 基準權重：整數 bp 可讀，bool / 未來日期 / 身分不符皆拒收
    valid_baseline = tmp_path / "baseline_valid.json"
    valid_baseline.write_text(
        json.dumps(
            {
                "source_result_id": "res_1",
                "decision_date": "2026-12-24",
                "allocations": [
                    {"stock_code": "2330", "target_weight_bp": 6000},
                    {"stock_code": "0050", "target_weight_bp": 4000},
                ],
            }
        ),
        encoding="utf-8",
    )
    assert pv._read_baseline_target_weights_bp(
        valid_baseline,
        state_db_path=db_path,
        portfolio_id="paper-main",
        snapshot_id="s2",
        snapshot_date="2026-12-28",
    ) == {"2330": 6000, "0050": 4000}

    future_baseline = tmp_path / "baseline_future.json"
    future_baseline.write_text(
        json.dumps(
            {
                "source_result_id": "res_1",
                "decision_date": "2026-12-29",
                "allocations": [{"stock_code": "2330", "target_weight_bp": 10000}],
            }
        ),
        encoding="utf-8",
    )
    assert (
        pv._read_baseline_target_weights_bp(
            future_baseline,
            state_db_path=db_path,
            portfolio_id="paper-main",
            snapshot_id="s2",
            snapshot_date="2026-12-28",
        )
        is None
    )

    bool_baseline = tmp_path / "baseline_bool.json"
    bool_baseline.write_text(
        json.dumps(
            {
                "source_result_id": "res_1",
                "decision_date": "2026-12-24",
                "allocations": [{"stock_code": "2330", "target_weight_bp": True}],
            }
        ),
        encoding="utf-8",
    )
    assert (
        pv._read_baseline_target_weights_bp(
            bool_baseline,
            state_db_path=db_path,
            portfolio_id="paper-main",
            snapshot_id="s2",
            snapshot_date="2026-12-28",
        )
        is None
    )


def test_load_trade_history_frame_preserves_board_and_odd_lots_and_cancel() -> None:
    trades = [
        SimpleNamespace(
            trade_date="2026-12-24",
            stock_code="2330",
            stock_name="台積電",
            side="buy",
            quantity=1000,
            price=Decimal("1050.50"),
            fees=Decimal("1496"),
            taxes=Decimal("0"),
            source_id="manual",
            notes="整股",
            trade_id="t1",
        ),
        SimpleNamespace(
            trade_date="2026-12-28",
            stock_code="2330",
            stock_name="台積電",
            side="sell",
            quantity=137,
            price=Decimal("1060.00"),
            fees=Decimal("206"),
            taxes=Decimal("435"),
            source_id="",
            notes="零股",
            trade_id="t2",
        ),
    ]
    service = SimpleNamespace(list_trades=lambda: trades)
    frame = pv._load_trade_history_frame(service, "2330")
    assert list(frame["交易股數"]) == [1000, 137]
    assert list(frame["買賣"]) == ["買入", "賣出"]
    assert frame.loc[0, "單價"] == Decimal("1050.50")
    assert frame.loc[1, "稅金"] == Decimal("435")
    assert frame.loc[1, "策略來源"] == "手動"

    cancelled = pv._load_trade_history_frame(service, "2330", cancel_callback=lambda: True)
    assert cancelled.empty
    assert list(cancelled.columns) == pv._TRADE_HISTORY_COLUMNS


def test_position_health_focus_candidate_checks_safety_flags_and_sha() -> None:
    row = PositionHealthPresentationDTO(
        position_id="pos-1",
        stock_code="2330",
        decision_date="2026-12-28",
        available_at="2026-12-28T16:00:00+08:00",
        availability_by_source=(("price", "available"),),
        source_status="verified",
        quality="observed",
        source_snapshot_id="snap-1",
        cohort_key="cohort-1",
        previous_state="HEALTHY",
        proposed_state="HEALTHY",
        raw_proposed_state="HEALTHY",
        action_suitability="research_only",
        condition_status="valid",
        thesis_status="valid",
        metrics_status="verified",
        entry_lineage_status="same_snapshot_verified",
        required_human_fields=(),
        reasons=(),
        why="ok",
        why_not=(),
        proposal_event_id=None,
        input_hash=_sha("d"),
        policy_hash=_sha("e"),
        source_trace=(),
        source_hashes=(),
        review_required=False,
        research_only=True,
        auto_action_allowed=False,
        warnings=(),
        blockers=(),
    )
    model = PositionHealthReadModel(
        schema_version=POSITION_HEALTH_PRESENTATION_SCHEMA_VERSION,
        status="passed",
        decision_date="2026-12-28",
        observed_at="2026-12-28T16:00:00+08:00",
        available_at="2026-12-28T16:00:00+08:00",
        source_status="verified",
        quality="observed",
        portfolio_id="paper-main",
        source_snapshot_id="snap-1",
        source_snapshot_rows_sha256=_sha("c"),
        cohort_key="cohort-1",
        receipt_path="r.json",
        result_path="res.json",
        result_sha256=_sha("b"),
        receipt_sha256=_sha("a"),
        warnings=(),
        blockers=(),
        research_only=True,
        apply_transition=False,
        auto_action_allowed=False,
        broker_execution=False,
        formal_credit=False,
        positions=(row,),
    )
    matched, err = pv._position_health_focus_candidate(model, "pos-1")
    assert matched == row
    assert err == ""

    unsafe_model = PositionHealthReadModel(**{**model.__dict__, "broker_execution": True})
    rejected, reason = pv._position_health_focus_candidate(unsafe_model, "pos-1")
    assert rejected is None
    assert "安全旗標" in reason

    bad_sha_model = PositionHealthReadModel(**{**model.__dict__, "receipt_sha256": "short"})
    rejected_sha, sha_reason = pv._position_health_focus_candidate(bad_sha_model, "pos-1")
    assert rejected_sha is None
    assert "SHA" in sha_reason
