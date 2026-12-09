from __future__ import annotations

import ast
import contextlib
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3

import pytest

from app_module.corporate_action_policy import (
    CorporateActionPolicy,
    CorporateActionProvider,
)
from app_module.evidence_event_dtos import (
    EvidenceDataQuality,
    EvidenceEvent,
    EvidenceEventType,
    EvidenceOutcomeStatus,
)
from app_module.evidence_event_repository import EvidenceEventRepository
from app_module.forward_performance_service import ForwardPerformanceService
from app_module.official_maturity_calendar import OfficialMaturityCalendar
from app_module.trading_restriction_policy import (
    TradingRestrictionPolicy,
    TradingRestrictionProvider,
)
from data_module.config import TWStockConfig
from data_module.official_market_event_backfill import (
    OFFICIAL_MARKET_ENDPOINTS,
    RawOfficialResponse,
    parse_official_market_events,
)
from data_module.official_trading_calendar_cache import (
    build_twse_calendar_cache,
    write_twse_calendar_cache,
)
from data_module.p0_corporate_restriction_shadow_ingest import (
    DEFAULT_FORMAL_DATA_ROOT,
    ingest_raw_rows,
)


_OFFICIAL_FIXTURE_ROOT = (
    Path(__file__).parent / "fixtures" / "official_market_events"
)


def _endpoint_by_parser(parser_id: str):
    for endpoint in OFFICIAL_MARKET_ENDPOINTS:
        if endpoint.parser_id == parser_id:
            return endpoint
    raise AssertionError(f"missing endpoint for parser_id={parser_id}")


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


def test_empty_family_does_not_create_empty_table_and_preserves_missing_diagnostic(
    tmp_path: Path,
) -> None:
    """P1: 只寫入公司行動時，不可建立空的交易限制表，以免缺來源被誤判為無限制。"""

    candidate_db = tmp_path / "only_corp.sqlite"
    ingest_raw_rows(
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
        ],
        coverage_start_date="2026-12-01",
        coverage_end_date="2026-12-09",
    )

    # 交易限制表不應存在，provider 必須維持 source_not_ingested
    restr_policy = TradingRestrictionPolicy(TradingRestrictionProvider(candidate_db))
    assert restr_policy.check_restriction_gap("2330", "2026-12-01", "2026-12-09") == [
        "source_not_ingested"
    ]

    # 未覆蓋的標的（2317 不在 covered_symbols 且 full_market_claimed=False）必須回傳 source_coverage_incomplete
    corp_policy = CorporateActionPolicy(CorporateActionProvider(candidate_db))
    assert corp_policy.check_corporate_action_gap("2317", "2026-12-01", "2026-12-09") == [
        "source_coverage_incomplete"
    ]
    assert corp_policy.check_corporate_action_gap("2330", "2026-12-01", "2026-12-09") == [
        "corporate_action_gap_detected"
    ]


def test_pit_as_of_filtering_and_append_only_revisions(tmp_path: Path) -> None:
    """P1: 歷史查詢必須以 as_of_date 過濾 available_date，且不同修訂不可覆蓋舊版本。"""

    candidate_db = tmp_path / "pit_revisions.sqlite"
    base_row = {
        "symbol": "2330",
        "event_type": "ex_dividend",
        "event_date": "2026-12-05",
        "announcement_date": "2026-12-03",
        "available_date": "2026-12-04",
        "source_version": "twse-TWT49U-range.v1",
        "cash_dividend": "4.00",
    }
    revised_row = {
        **base_row,
        "available_date": "2026-12-06",
        "cash_dividend": "4.50",
    }

    first = ingest_raw_rows(
        candidate_db,
        source_id="corporate_action.ex_dividend_timeline",
        decision_date="2026-12-09",
        rows=[base_row],
        coverage_start_date="2026-12-01",
        coverage_end_date="2026-12-09",
    )
    second = ingest_raw_rows(
        candidate_db,
        source_id="corporate_action.ex_dividend_timeline",
        decision_date="2026-12-09",
        rows=[revised_row],
        coverage_start_date="2026-12-01",
        coverage_end_date="2026-12-09",
    )
    assert first.corporate_events_written == 1
    assert second.corporate_events_written == 1

    # 兩筆修訂都應保留（append-only，不覆蓋）
    with contextlib.closing(sqlite3.connect(candidate_db)) as conn:
        count = conn.execute("SELECT COUNT(*) FROM corporate_action_events").fetchone()[0]
        assert count == 2

    provider = CorporateActionProvider(candidate_db)
    # 站在 2026-12-03 回看，2026-12-04 才可得的事件不應外洩
    early_dates, _ = provider.get_ex_dividend_dates(
        "2330", "2026-12-01", "2026-12-09", as_of_date="2026-12-03"
    )
    assert early_dates == []
    # 站在 2026-12-05 查詢，2026-12-04 可得的事件可被查到
    visible_dates, _ = provider.get_ex_dividend_dates(
        "2330", "2026-12-01", "2026-12-09", as_of_date="2026-12-05"
    )
    assert visible_dates == ["2026-12-05"]


def test_restriction_effective_interval_overlap_and_open_ended(tmp_path: Path) -> None:
    """P2: 跨日限制區間與未定結束日（effective_to=None）均須與視窗及逐日查詢正確重疊。"""

    candidate_db = tmp_path / "restriction_interval.sqlite"
    ingest_raw_rows(
        candidate_db,
        source_id="microstructure.suspended_halt_resume",
        decision_date="2026-12-10",
        rows=[
            {
                "symbol": "2454",
                "restriction_type": "suspended",
                "effective_from": "2026-12-04",
                "effective_to": "2026-12-08",
                "available_date": "2026-12-03",
                "source_version": "twse-TWTAWU-range.v1",
            },
            {
                "symbol": "2317",
                "restriction_type": "suspended",
                "effective_from": "2026-12-04",
                "effective_to": None,
                "available_date": "2026-12-03",
                "source_version": "twse-TWTAWU-range.v1",
            },
        ],
        coverage_start_date="2026-12-01",
        coverage_end_date="2026-12-10",
    )

    provider = TradingRestrictionProvider(candidate_db)
    policy = TradingRestrictionPolicy(provider)

    # 停牌 12/04..12/08，查詢視窗 (12/05, 12/09] 必須命中重疊
    assert "trading_restriction_gap_detected" in policy.check_restriction_gap(
        "2454", "2026-12-05", "2026-12-09"
    )
    # 逐日查詢 12/06（區間中段）必須命中
    assert policy.check_restrictions("2454", "2026-12-06") == [
        "rejected_trading_restricted"
    ]
    # 超過結束日 12/09 則不再命中
    assert policy.check_restrictions("2454", "2026-12-09") == []
    # 未定結束日（effective_to=None）在 12/09 仍保守視為有效重疊
    assert policy.check_restrictions("2317", "2026-12-09") == [
        "rejected_trading_restricted"
    ]


def test_rejected_event_type_is_recorded_as_blocked_in_audit(tmp_path: Path) -> None:
    """P2: adapter 通過但被 ingest 白名單拒絕的事件，audit 必須記為 blocked 並含具體原因。"""

    candidate_db = tmp_path / "audit_blocked.sqlite"
    summary = ingest_raw_rows(
        candidate_db,
        source_id="corporate_action.ex_dividend_timeline",
        decision_date="2026-12-09",
        rows=[
            {
                "symbol": "2330",
                "event_type": "unknown_split_type",
                "event_date": "2026-12-05",
                "announcement_date": "2026-11-20",
                "available_date": "2026-11-21",
                "source_version": "twse-TWT49U-range.v1",
            }
        ],
    )
    assert summary.corporate_events_written == 0
    assert summary.blocked_observations_recorded == 1

    with contextlib.closing(sqlite3.connect(candidate_db)) as conn:
        # 不得建立空的 corporate_action_events 表
        table = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='corporate_action_events'"
        ).fetchone()
        assert table is None

        audit_row = conn.execute(
            "SELECT status, diagnostics_json FROM p0_shadow_ingest_audit"
        ).fetchone()
        assert audit_row is not None
        assert audit_row[0] == "blocked"
        assert "unsupported_corporate_event_type:unknown_split_type" in audit_row[1]


def test_official_fixture_to_forward_performance_service_end_to_end(
    tmp_path: Path,
) -> None:
    """P1: 端到端驗證 官方 TWSE fixture -> parser -> 隔離候選庫 -> ForwardPerformanceService 降級。"""

    # 1. 用真實官方 parser 解析 TWSE 除權息 (2454 @ 2024-01-04) 與停復牌 (2330 @ 2024-04-18..19) fixture
    twt49u_ep = _endpoint_by_parser("twse_twt49u.v1")
    twt49u_raw = RawOfficialResponse(
        endpoint=twt49u_ep,
        request_year=2024,
        request_parameters=(("strDate", "20240101"), ("endDate", "20241231")),
        source_url="https://www.twse.com.tw/exchangeReport/TWT49U?strDate=20240101&endDate=20241231",
        retrieved_at="2024-01-04T10:00:00+00:00",
        http_status=200,
        content_type="application/json",
        http_date=None,
        etag=None,
        last_modified=None,
        payload=(_OFFICIAL_FIXTURE_ROOT / "twse_twt49u_2024.json").read_bytes(),
    )
    parsed_corp, _ = parse_official_market_events(twt49u_raw)
    assert len(parsed_corp) == 1
    corp_event = parsed_corp[0]
    assert corp_event.symbol == "2454"
    assert corp_event.effective_at[:10] == "2024-01-04"

    twtawu_ep = _endpoint_by_parser("twse_twtawu.v1")
    twtawu_raw = RawOfficialResponse(
        endpoint=twtawu_ep,
        request_year=2024,
        request_parameters=(("strDate", "20240101"), ("endDate", "20241231")),
        source_url="https://www.twse.com.tw/exchangeReport/TWTAWU?strDate=20240101&endDate=20241231",
        retrieved_at="2024-04-18T00:00:00+00:00",
        http_status=200,
        content_type="application/json",
        http_date=None,
        etag=None,
        last_modified=None,
        payload=(_OFFICIAL_FIXTURE_ROOT / "twse_twtawu_2024.json").read_bytes(),
    )
    parsed_restr, _ = parse_official_market_events(twtawu_raw)
    assert len(parsed_restr) == 2
    halt_event = next(ev for ev in parsed_restr if ev.event_type == "trading_halt")
    resume_event = next(ev for ev in parsed_restr if ev.event_type == "trading_resume")
    assert halt_event.symbol == "2330"

    # 2. 寫入隔離 candidate_events_db（與 market/evidence DB 分離）
    candidate_db = tmp_path / "isolated_candidate_events.sqlite"
    ingest_raw_rows(
        candidate_db,
        source_id="corporate_action.ex_dividend_timeline",
        decision_date="2024-01-12",
        rows=[
            {
                "symbol": corp_event.symbol,
                "event_type": "ex_dividend",
                "event_date": corp_event.effective_at[:10],
                "announcement_date": "2024-01-02",
                "available_date": "2024-01-04",
                "source_version": twt49u_ep.source_version,
            }
        ],
        coverage_start_date="2024-01-01",
        coverage_end_date="2024-01-31",
        covered_symbols=("2454",),
    )
    ingest_raw_rows(
        candidate_db,
        source_id="microstructure.suspended_halt_resume",
        decision_date="2024-04-30",
        rows=[
            {
                "symbol": halt_event.symbol,
                "restriction_type": "suspended",
                "effective_from": halt_event.effective_at[:10],
                "effective_to": resume_event.effective_at[:10],
                "available_date": "2024-04-17",
                "source_version": twtawu_ep.source_version,
            }
        ],
        coverage_start_date="2024-04-01",
        coverage_end_date="2024-04-30",
        covered_symbols=("2330",),
    )

    # 3. 建立隔離 market + evidence DB，注入 candidate_events_db_path 執行 ForwardPerformanceService
    market_db = tmp_path / "isolated_market.sqlite"
    with contextlib.closing(sqlite3.connect(market_db)) as conn:
        conn.executescript(
            """
            CREATE TABLE daily_prices (
                證券代號 TEXT,
                日期 TEXT,
                收盤價 REAL
            );
            CREATE TABLE market_indices (
                日期 TEXT,
                指數名稱 TEXT,
                收盤指數 REAL
            );
            """
        )
        for day, price, idx in (
            ("2024-01-02", 950.0, 17800.0),
            ("2024-01-03", 953.0, 17750.0),
            ("2024-01-04", 928.4, 17700.0),
            ("2024-01-05", 930.0, 17720.0),
            ("2024-01-08", 935.0, 17760.0),
            ("2024-01-09", 940.0, 17810.0),
        ):
            conn.execute("INSERT INTO daily_prices VALUES ('2454', ?, ?)", (day, price))
            conn.execute(
                "INSERT INTO market_indices VALUES (?, '發行量加權股價指數', ?)",
                (day, idx),
            )
        conn.commit()

    config = TWStockConfig(data_root=tmp_path / "data", output_root=tmp_path / "out")
    repo = EvidenceEventRepository(config, db_path=market_db)
    event = EvidenceEvent(
        event_id="evt_2454_20240102",
        event_hash="sha256:" + "a" * 64,
        event_date="2024-01-02",
        event_family="recommendation",
        event_type=EvidenceEventType.RECOMMENDATION_INCLUDED,
        decision_date="2024-01-02",
        symbol="2454",
        source_id="test_source",
        source_snapshot_id="snap_1",
        source_type="recommendation",
        source_version="v1",
        as_of_date="2024-01-02",
        available_date="2024-01-02",
        data_quality=EvidenceDataQuality.OBSERVED,
    )
    repo.insert_event(event)

    observed_at = datetime(2024, 1, 15, 0, 0, tzinfo=timezone.utc)
    cal_root = tmp_path / "official_calendar_2024"
    cal_root.mkdir(parents=True, exist_ok=True)
    raw_cal = json.dumps(
        [{"Name": "New Year", "Date": "1130101", "Weekday": "Monday", "Description": "Holiday"}],
        separators=(",", ":"),
    ).encode("utf-8")
    cal_cache = build_twse_calendar_cache(
        calendar_year=2024,
        raw_response=raw_cal,
        requested_at=observed_at - timedelta(seconds=1),
        captured_at=observed_at,
        response_status=200,
        response_headers={"ETag": '"gate3-e2e-2024"'},
    )
    write_twse_calendar_cache(
        cal_root / "twse_holiday_schedule_2024.json",
        cal_cache,
        allowed_root=cal_root,
    )
    maturity_calendar = OfficialMaturityCalendar(cal_root, observed_at=observed_at)

    service = ForwardPerformanceService(
        config,
        repository=repo,
        db_path=market_db,
        maturity_calendar=maturity_calendar,
        candidate_events_db_path=candidate_db,
        clock=lambda: observed_at,
    )
    service.calculate(
        windows=(5,),
        dry_run=False,
        decision_date="2024-01-02",
        data_as_of_date="2024-01-15",
    )

    outcomes = repo.list_outcomes(event_id="evt_2454_20240102")
    assert len(outcomes) == 1
    outcome = outcomes[0]
    assert outcome.outcome_status == EvidenceOutcomeStatus.READY
    assert outcome.data_quality == EvidenceDataQuality.DEGRADED
    assert "corporate_action_gap_detected" in outcome.warnings
    assert "corporate_action_source_not_ingested" not in outcome.warnings
    # 2454 在交易限制表中未覆蓋，必須誠實回傳覆蓋不完整警告而非靜默視為無限制
    assert "source_coverage_incomplete" in outcome.warnings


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
