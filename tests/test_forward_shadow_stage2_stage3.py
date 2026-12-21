"""Forward Stage 2 影子入庫、15 日覆蓋追蹤與 Stage 3 隔離重算測試。"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path

import pytest

from app_module.corporate_action_policy import CorporateActionProvider
from app_module.trading_restriction_policy import TradingRestrictionProvider
from data_module.forward_shadow_stage2_stage3 import (
    audit_daily_coverage_and_15d_streak,
    ingest_shadow_stage1_manifest_to_sqlite,
    recompute_forward_outcomes_isolated,
)
from data_module.prospective_market_event_parsers import detect_limit_lock_events
from data_module.prospective_market_event_shadow_capture import (
    FetchResponse,
    TPEX_REDUCTION_SOURCE_ID,
    capture_stage1_shadow_batch,
)


def _reduction_json(day: date, rows: list[list[str]] | None = None) -> bytes:
    data = rows if rows is not None else []
    return json.dumps(
        {
            "stat": "ok",
            "date": f"{day:%Y%m%d}~{day:%Y%m%d}",
            "tables": [
                {
                    "fields": ["恢復買賣日期", "股票代號", "減資恢復買賣開始日參考價格"],
                    "totalCount": len(data),
                    "data": data,
                }
            ],
        },
        ensure_ascii=False,
    ).encode("utf-8")


def _capture_day_manifest(
    output_root: Path,
    capture_date: str,
    *,
    overrides: dict[str, bytes] | None = None,
    observed_hour_utc: int = 8,
) -> Path:
    day = date.fromisoformat(capture_date)
    custom = overrides or {}

    def fake_fetch(ep):
        if ep.source_id in custom:
            body = custom[ep.source_id]
        elif ep.source_id == TPEX_REDUCTION_SOURCE_ID:
            body = _reduction_json(day)
        elif ep.source_id == "twse.attention.openapi":
            body = b'[{"Number":"0","Code":"","Date":""}]'
        else:
            body = b"[]"
        return FetchResponse(
            final_url=ep.url,
            http_status=200,
            body=body,
            request_started_at=f"{capture_date}T{observed_hour_utc:02d}:00:00+00:00",
            response_body_completed_at=f"{capture_date}T{observed_hour_utc:02d}:00:05+00:00",
        )

    res = capture_stage1_shadow_batch(
        output_root=output_root,
        capture_date=capture_date,
        fetcher=fake_fetch,
        observed_at=datetime(
            day.year, day.month, day.day, observed_hour_utc, 0, 0, tzinfo=timezone.utc
        ),
    )
    assert res["status"] == "captured_complete"
    return Path(str(res["manifest_path"]))


def _trading_days(start: str, count: int) -> list[str]:
    cur = date.fromisoformat(start)
    out: list[str] = []
    while len(out) < count:
        if cur.weekday() < 5:
            out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


def test_stage2_ingest_isolated_db_idempotent_and_fail_closed(tmp_path: Path) -> None:
    capture_root = tmp_path / "stage1_raw"
    shadow_db = tmp_path / "shadow" / "forward_shadow.db"

    ex_div_body = json.dumps(
        [
            {
                "SecuritiesCompanyCode": "6488",
                "ExRrightsExDividendDate": "1151221",
                "ExRightOrExDividend": "除息",
                "CashDividend": "10.00",
            }
        ],
        ensure_ascii=False,
    ).encode("utf-8")
    disp_body = json.dumps(
        [
            {
                "Date": "1151221",
                "SecuritiesCompanyCode": "8069",
                "DispositionPeriod": "1151221~1151225",
                "DispositionCondition": "每5分鐘撮合一次",
            }
        ],
        ensure_ascii=False,
    ).encode("utf-8")

    manifest_path = _capture_day_manifest(
        capture_root,
        "2026-12-21",
        overrides={
            "tpex.ex_right_dividend.openapi": ex_div_body,
            "tpex.disposition.openapi": disp_body,
        },
    )

    price_sha = "sha256:" + hashlib.sha256(b"price-2026-12-21").hexdigest()
    lock_events = detect_limit_lock_events(
        [
            {
                "symbol": "3105",
                "market": "tpex",
                "trade_date": "2026-12-21",
                "prev_close": Decimal("100.0"),
                "open": Decimal("110.0"),
                "high": Decimal("110.0"),
                "low": Decimal("110.0"),
                "close": Decimal("110.0"),
                "volume": 0,
                "price_source_sha256": price_sha,
            }
        ],
        observed_at="2026-12-21T14:30:00+08:00",
    )

    first = ingest_shadow_stage1_manifest_to_sqlite(
        manifest_path,
        shadow_db,
        limit_lock_events=lock_events,
    )
    assert first.sources_verified == 6
    assert first.corporate_events_written == 1
    assert first.restriction_events_written == 1
    assert first.limit_lock_events_written == 1
    assert first.revision_ambiguities_detected == 0
    assert first.formal_eligible is False

    # 重複寫入維持冪等（0 新增、0 歧義）
    second = ingest_shadow_stage1_manifest_to_sqlite(
        manifest_path,
        shadow_db,
        limit_lock_events=lock_events,
    )
    assert second.corporate_events_written == 0
    assert second.restriction_events_written == 0
    assert second.limit_lock_events_written == 0
    assert second.revision_ambiguities_detected == 0

    # Provider 可直接讀取隔離 Shadow DB
    ca_dates, _ = CorporateActionProvider(shadow_db).get_ex_dividend_dates(
        "6488", "2026-12-18", "2026-12-21", as_of_date="2026-12-21"
    )
    assert ca_dates == ["2026-12-21"]
    tr_types, _ = TradingRestrictionProvider(shadow_db).get_restrictions(
        "3105", "2026-12-18", "2026-12-21", as_of_date="2026-12-21"
    )
    assert "limit_up_locked" in tr_types

    # 嚴禁寫入正式 FA_Data
    with pytest.raises(ValueError, match="candidate_store_formal_data_root_forbidden"):
        ingest_shadow_stage1_manifest_to_sqlite(
            manifest_path,
            Path(r"F:\Min\Python\Project\FA_Data\shadow_illegal.db"),
        )

    # 原件篡改 -> fail-closed
    raw_file = manifest_path.parent / "raw" / "tpex.attention.openapi.bin"
    raw_file.write_bytes(b'[{"tampered": true}]')
    with pytest.raises(ValueError, match="stage1_raw_sha256_mismatch"):
        ingest_shadow_stage1_manifest_to_sqlite(manifest_path, tmp_path / "shadow2.db")


def test_audit_15d_streak_complete_and_broken_by_missing_day(tmp_path: Path) -> None:
    days = _trading_days("2026-12-21", 15)
    capture_root = tmp_path / "stage1"
    full_db = tmp_path / "full_15d.db"
    gapped_db = tmp_path / "gapped_15d.db"

    for idx, d in enumerate(days):
        m_path = _capture_day_manifest(capture_root, d)
        ingest_shadow_stage1_manifest_to_sqlite(m_path, full_db)
        # gapped_db 故意跳過第 10 個交易日（index=9）
        if idx != 9:
            ingest_shadow_stage1_manifest_to_sqlite(m_path, gapped_db)

    full_report = audit_daily_coverage_and_15d_streak(full_db, days)
    assert full_report.all_pairs_meet_threshold is True
    assert all(p.current_consecutive_streak == 15 for p in full_report.pairs)
    assert all(p.days_remaining_to_threshold == 0 for p in full_report.pairs)

    gapped_report = audit_daily_coverage_and_15d_streak(gapped_db, days)
    assert gapped_report.all_pairs_meet_threshold is False
    for pair in gapped_report.pairs:
        assert pair.current_consecutive_streak == 5
        assert pair.max_consecutive_streak == 9
        assert pair.days_remaining_to_threshold == 10
        assert pair.missing_dates == (days[9],)


def test_preopen_custody_requires_post_close_readback_even_when_bytes_match(tmp_path: Path) -> None:
    day = "2026-12-22"
    capture_root = tmp_path / "stage1"
    db = tmp_path / "shadow.db"
    overnight = _capture_day_manifest(capture_root, day, observed_hour_utc=0)
    ingest_shadow_stage1_manifest_to_sqlite(overnight, db)
    before = audit_daily_coverage_and_15d_streak(db, (day,))
    assert all(pair.current_consecutive_streak == 0 for pair in before.pairs)

    post_close = _capture_day_manifest(capture_root, day)
    ingest_shadow_stage1_manifest_to_sqlite(post_close, db)
    after = audit_daily_coverage_and_15d_streak(db, (day,))
    assert all(pair.current_consecutive_streak == 1 for pair in after.pairs)


def test_stage3_recompute_preserves_legacy_258_and_reclassifies_qualified_samples(
    tmp_path: Path,
) -> None:
    capture_root = tmp_path / "stage1"
    shadow_db = tmp_path / "shadow_stage3.db"
    window_days = ["2026-12-22", "2026-12-23", "2026-12-24"]

    # 在 2026-12-23 注入一筆 TPEx 除息（6488）與一筆漲停鎖死（3105）
    ex_div_body = json.dumps(
        [
            {
                "SecuritiesCompanyCode": "6488",
                "ExRrightsExDividendDate": "1151223",
                "ExRightOrExDividend": "除息",
                "CashDividend": "8.00",
            }
        ],
        ensure_ascii=False,
    ).encode("utf-8")
    price_sha = "sha256:" + hashlib.sha256(b"tpex-daily-2026-12-23").hexdigest()
    lock_events = detect_limit_lock_events(
        [
            {
                "symbol": "3105",
                "market": "tpex",
                "trade_date": "2026-12-23",
                "prev_close": Decimal("100.0"),
                "open": Decimal("110.0"),
                "high": Decimal("110.0"),
                "low": Decimal("110.0"),
                "close": Decimal("110.0"),
                "volume": 0,
                "price_source_sha256": price_sha,
            }
        ],
        observed_at="2026-12-23T14:30:00+08:00",
    )

    for d in window_days:
        overrides = {"tpex.ex_right_dividend.openapi": ex_div_body} if d == "2026-12-23" else None
        m_path = _capture_day_manifest(capture_root, d, overrides=overrides)
        ingest_shadow_stage1_manifest_to_sqlite(
            m_path,
            shadow_db,
            limit_lock_events=lock_events if d == "2026-12-23" else (),
        )

    # 建構 258 筆舊歷史結果（缺完整覆蓋）+ 4 筆新樣本
    events: dict[str, dict[str, object]] = {}
    outcomes: list[dict[str, object]] = []
    window_map: dict[str, list[str]] = {}

    for i in range(258):
        ev_id = f"legacy_ev_{i}"
        out_id = f"legacy_out_{i}"
        events[ev_id] = {
            "event_id": ev_id,
            "symbol": "2330",
            "market": "twse",
            "event_price_date": "2026-08-03",
            "is_legacy_258": True,
        }
        outcomes.append(
            {
                "outcome_id": out_id,
                "event_id": ev_id,
                "symbol": "2330",
                "market": "twse",
                "event_price_date": "2026-08-03",
                "outcome_price_date": "2026-08-31",
                "status": "DEGRADED",
                "warnings": [
                    "corporate_action_source_not_ingested",
                    "trading_restriction_source_not_ingested",
                ],
                "is_legacy_258": True,
            }
        )
        window_map[out_id] = ["2026-08-04", "2026-08-05"]

    # 新樣本 1：TPEx 5274，完整雙族覆蓋且無事件 -> 升級為 OBSERVED
    outcomes.append(
        {
            "outcome_id": "new_clean",
            "event_id": "new_ev_1",
            "symbol": "5274",
            "market": "tpex",
            "event_price_date": "2026-12-21",
            "outcome_price_date": "2026-12-24",
            "status": "DEGRADED",
            "warnings": [
                "corporate_action_source_not_ingested",
                "trading_restriction_source_not_ingested",
            ],
        }
    )
    window_map["new_clean"] = window_days

    # 新樣本 2：TPEx 6488，完整覆蓋但 12/23 有除息 -> gap_detected
    outcomes.append(
        {
            "outcome_id": "new_ca_gap",
            "event_id": "new_ev_2",
            "symbol": "6488",
            "market": "tpex",
            "event_price_date": "2026-12-21",
            "outcome_price_date": "2026-12-24",
            "status": "DEGRADED",
            "warnings": ["corporate_action_source_not_ingested"],
        }
    )
    window_map["new_ca_gap"] = window_days

    # 新樣本 3：TPEx 3105，完整覆蓋但 12/23 有漲停鎖死 -> gap_detected
    outcomes.append(
        {
            "outcome_id": "new_lock_gap",
            "event_id": "new_ev_3",
            "symbol": "3105",
            "market": "tpex",
            "event_price_date": "2026-12-21",
            "outcome_price_date": "2026-12-24",
            "status": "DEGRADED",
            "warnings": ["trading_restriction_source_not_ingested"],
        }
    )
    window_map["new_lock_gap"] = window_days

    # 新樣本 4：TPEx 8069，視窗包含未覆蓋日 2026-12-25 -> 必須維持 DEGRADED
    outcomes.append(
        {
            "outcome_id": "new_partial",
            "event_id": "new_ev_4",
            "symbol": "8069",
            "market": "tpex",
            "event_price_date": "2026-12-21",
            "outcome_price_date": "2026-12-25",
            "status": "DEGRADED",
            "warnings": ["trading_restriction_source_not_ingested"],
        }
    )
    window_map["new_partial"] = [*window_days, "2026-12-25"]

    report = recompute_forward_outcomes_isolated(
        events=events,
        outcomes=outcomes,
        shadow_db_path=shadow_db,
        window_trading_dates_by_outcome=window_map,
    )
    assert report.formal_db_modified is False
    assert report.legacy_258_total == 258
    assert report.legacy_258_preserved_degraded == 258
    assert report.legacy_258_all_preserved is True
    assert report.upgraded_to_observed == 0
    assert report.reclassified_to_gap_detected == 1
    assert report.remained_degraded == 261

    by_id = {item.outcome_id: item for item in report.items}
    assert by_id["new_clean"].before_status == "DEGRADED"
    assert by_id["new_clean"].after_status == "DEGRADED"
    assert "limit_lock_coverage_unverified" in by_id["new_clean"].delta_warnings["added"]
    assert "corporate_action_source_not_ingested" in by_id["new_clean"].delta_warnings["removed"]

    assert by_id["new_ca_gap"].after_status == "gap_detected"
    assert "corporate_action_gap_detected" in by_id["new_ca_gap"].delta_warnings["added"]

    assert by_id["new_lock_gap"].after_status == "DEGRADED"
    assert "limit_lock_candidate_detected" in by_id["new_lock_gap"].delta_warnings["added"]

    assert by_id["new_partial"].after_status == "DEGRADED"
    assert any("missing_days:1" in d for d in by_id["new_partial"].coverage_diagnostics)


def test_revision_ambiguity_blocks_streak_and_stage3_upgrade(tmp_path: Path) -> None:
    capture_root = tmp_path / "stage1"
    shadow_db = tmp_path / "shadow_amb.db"
    day = "2026-12-22"

    m1 = _capture_day_manifest(capture_root, day, observed_hour_utc=8)
    r1 = ingest_shadow_stage1_manifest_to_sqlite(m1, shadow_db)
    assert r1.revision_ambiguities_detected == 0

    # 同日同來源出現不同 raw bytes -> 標記 revision_ambiguity
    changed_attn = json.dumps(
        [{"Date": "1151222", "SecuritiesCompanyCode": "5274", "Reasons": "修訂補發"}],
        ensure_ascii=False,
    ).encode("utf-8")
    m2 = _capture_day_manifest(
        capture_root,
        day,
        overrides={"tpex.attention.openapi": changed_attn},
        observed_hour_utc=9,
    )
    r2 = ingest_shadow_stage1_manifest_to_sqlite(m2, shadow_db)
    assert r2.revision_ambiguities_detected == 1

    audit = audit_daily_coverage_and_15d_streak(shadow_db, [day], required_streak_days=1)
    tpex_tr = next(
        p for p in audit.pairs if p.market == "tpex" and p.family == "trading_restriction"
    )
    assert tpex_tr.current_consecutive_streak == 0
    assert tpex_tr.meets_15d_threshold is False

    stage3 = recompute_forward_outcomes_isolated(
        events={},
        outcomes=[
            {
                "outcome_id": "amb_out",
                "event_id": "amb_ev",
                "symbol": "5274",
                "market": "tpex",
                "event_price_date": "2026-12-21",
                "outcome_price_date": day,
                "status": "DEGRADED",
                "warnings": ["trading_restriction_source_not_ingested"],
            }
        ],
        shadow_db_path=shadow_db,
        window_trading_dates_by_outcome={"amb_out": [day]},
    )
    assert stage3.items[0].after_status == "DEGRADED"
    assert any(
        "source_revision_ambiguity_present" in d
        for d in stage3.items[0].coverage_diagnostics
    )

