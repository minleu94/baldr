"""Regression tests for Batch 7 & Batch 8 recommendation performance contracts."""

from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timedelta
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from app_module.monthly_revenue_daily_snapshot_update import publish_daily_monthly_revenue_snapshot
from app_module.recommendation.input_preparation import (
    _stream_market_fingerprint,
    build_default_recommendation_input_preparer,
    prepare_recommendation_market,
)
from data_module.current_fundamental_snapshots import insert_observations, monthly_snapshot_rows
from data_module.daily_monthly_revenue_cohort import (
    DailyMonthlyRevenueCohortError,
    DailyMonthlyRevenueCohortReader,
    build_daily_monthly_revenue_cohort_pin,
)
from data_module.daily_source_snapshot import (
    DailySourceSnapshotError,
    DailySourceSnapshotFileReader,
    DailySourceTransportCapture,
    DailySourceUseAcceptance,
    DailySourceUseScope,
)
from data_module.fundamental_schema import apply_fundamental_schema
from data_module.fundamental_sqlite_provider import FundamentalSQLiteProvider
from data_module.recommendation_input_providers import RecommendationFundamentalInputProvider
from data_module.monthly_revenue_daily_snapshot_preparation import (
    prepare_daily_monthly_revenue_capture,
)
from data_module.monthly_revenue_snapshot_harvester import write_mops_snapshot_csv

TAIPEI = ZoneInfo("Asia/Taipei")
PERIOD = "2026-09"


def _legacy_fingerprint(canonical: pd.DataFrame) -> str:
    payload = (
        canonical.reindex(sorted(canonical.columns), axis=1)
        .astype(str)
        .to_dict("records")
    )
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def test_stream_market_fingerprint_matches_legacy_bit_for_bit() -> None:
    empty = pd.DataFrame(columns=["日期", "證券代號", "收盤價"])
    assert _stream_market_fingerprint(empty) == _legacy_fingerprint(empty)

    # Multi-chunk (> 4096 rows) with unicode, quotes, backslashes, and NaN
    n = 4205
    frame = pd.DataFrame(
        {
            "日期": pd.date_range("2015-01-01", periods=n, freq="D").strftime("%Y-%m-%d"),
            "證券代號": [f"{1000 + (i % 10):04d}" for i in range(n)],
            "證券名稱": [
                '台積"電"\\測試' if i % 7 == 0 else f"標的_{i}"
                for i in range(n)
            ],
            "收盤價": [np.nan if i % 11 == 0 else round(100.0 + i * 0.01, 2) for i in range(n)],
        }
    )
    frame["行情時間"] = pd.to_datetime(frame["日期"])
    frame.loc[n - 1, "行情時間"] += pd.Timedelta(microseconds=1)
    assert _stream_market_fingerprint(frame, chunk_size=1000) == _legacy_fingerprint(frame)
    prepared = prepare_recommendation_market(
        source_frame=frame,
        cutoff=None,
        decision_date=None,
        market_data_provider=lambda: frame,
    )
    canonical = prepared.frame.sort_values([prepared.stock_column, "日期"], kind="stable")
    assert prepared.market_data_fingerprint == _legacy_fingerprint(canonical)


def _cohort_fixture(root: Path, twse_codes: tuple[str, ...], tpex_codes: tuple[str, ...]):
    readers = {}
    batches = {}
    rows = []
    source_root = root / "source"
    source = source_root / "monthly_revenue_mops_snapshots"
    (source / "raw_html").mkdir(parents=True)
    for market, codes, hour in (("twse", twse_codes, 10), ("tpex", tpex_codes, 12)):
        market_title = "上市" if market == "twse" else "上櫃"
        headers = ("公司代號", "公司名稱", "當月營收", "上月營收", "去年當月營收", "當月累計營收", "去年累計營收")
        tr_rows = "".join(
            f"<tr><td>{code}</td><td>合成{code}</td><td>1000</td><td>900</td><td>800</td><td>9000</td><td>8000</td></tr>"
            for code in codes
        )
        html = (
            f"<html><body>{market_title}公司115年9月份 單位：新臺幣千元<table>"
            f"<tr>{''.join(f'<th>{h}</th>' for h in headers)}</tr>{tr_rows}</table></body></html>"
        )
        raw = html.encode("big5")
        scope = DailySourceUseScope(
            "fundamental_current_observations.monthly_revenue",
            "mops.monthly_revenue_static_snapshot",
            market,
            "mops-current-revenue-normalizer.v2",
            "mops-static-snapshot.v2",
            "TWD",
            "recommendation_current_fundamental",
        )
        url = f"https://mopsov.twse.com.tw/nas/t21/{'sii' if market == 'twse' else 'otc'}/t21sc03_115_9_0.html"
        acceptance = DailySourceUseAcceptance(
            scope=scope,
            acceptance_id=f"synthetic-{market}-accepted",
            accepted_at=datetime(2026, 10, 2, 8, tzinfo=TAIPEI),
            official_source_endpoint=url,
            document_chain=(url, "synthetic-only"),
            acceptance_evidence_ref="synthetic-cohort-test",
            authorization_scope="recommendation_current_fundamental synthetic_only",
        )
        capture = DailySourceTransportCapture(
            raw,
            url,
            200,
            "text/html; charset=big5",
            "big5",
            "http_content_type_charset",
            datetime(2026, 10, 2, hour, 5, tzinfo=TAIPEI),
            hashlib.sha256(raw).hexdigest(),
            True,
            len(raw),
            str(len(raw)),
            f"eof:synthetic-{market}-fixture",
        )
        clocks = iter(datetime(2026, 10, 2, hour, m, tzinfo=TAIPEI) for m in (8, 10, 20, 25, 30))
        batch_id = f"synthetic-{market}-202609"
        res = publish_daily_monthly_revenue_snapshot(
            root=root / f"{market}-snapshots",
            capture=capture,
            period=PERIOD,
            batch_id=batch_id,
            source_batch_started_at=datetime(2026, 10, 2, hour, 0, tzinfo=TAIPEI),
            use_acceptance=acceptance,
            scope=scope,
            clock=lambda: next(clocks),
            check_cancel=lambda: False,
        )
        assert res.success, res
        prepared = prepare_daily_monthly_revenue_capture(
            capture=capture, scope=scope, period=PERIOD, validation_id=f"synthetic-{market}-parse"
        )
        (source / "raw_html" / f"{market}_{PERIOD}.html").write_bytes(
            b"\xef\xbb\xbf" + prepared.canonical_source_bytes
        )
        csv_path = source / f"mops_monthly_revenue_snapshot_{market}_fixture.csv"
        write_mops_snapshot_csv(csv_path, prepared.rows)
        obs = monthly_snapshot_rows(csv_path, verified_source_versions={prepared.source_version})
        for item in obs:
            item["observed_at"] = datetime(2026, 10, 2, hour, 8, tzinfo=TAIPEI).isoformat()
        rows.extend(obs)
        readers[market] = DailySourceSnapshotFileReader(
            root / f"{market}-snapshots", trusted_acceptance=acceptance
        )
        batches[market] = batch_id

    db_path = root / "current.sqlite"
    with closing(sqlite3.connect(db_path)) as conn:
        apply_fundamental_schema(conn)
        insert_observations(conn, rows)
        conn.executemany(
            "INSERT INTO fundamental_valuation_metrics "
            "(stock_code, as_of_date, available_date, metric_name, value, source, source_version, quality) "
            "VALUES (?, '2026-10-01', '2026-10-01', 'pe', '15.2', 'fixture', 'v1', 'observed')",
            [(code,) for code in (*twse_codes, *tpex_codes)],
        )
        conn.commit()
    pin = build_daily_monthly_revenue_cohort_pin(
        period=PERIOD, required_markets=("twse", "tpex"), batch_ids=batches, readers=readers
    )
    reader = DailyMonthlyRevenueCohortReader(
        pin=pin, market_readers=readers, expected_cohort_sha256=pin.cohort_sha256
    )
    config = SimpleNamespace(db_file=db_path, output_root=source_root)
    return pin, reader, readers, batches, config


def test_session_reuses_single_ro_connection_and_cohort_while_detecting_mid_run_tamper(
    tmp_path: Path,
) -> None:
    twse_codes = ("2330", "2317", "2454")
    tpex_codes = ("6488", "3529")
    pin, reader, readers, batches, config = _cohort_fixture(tmp_path, twse_codes, tpex_codes)
    preparer = build_default_recommendation_input_preparer(
        config,
        market_data_provider=lambda: pd.DataFrame(),
        market_session_cadence_factory=lambda *_a, **_k: None,
        daily_monthly_cohort_reader=reader,
    )

    orig_connect = sqlite3.connect
    orig_verify = DailyMonthlyRevenueCohortReader.verify_cohort
    counts = {"connects": 0, "verifies": 0}

    def counting_connect(*args, **kwargs):
        counts["connects"] += 1
        return orig_connect(*args, **kwargs)

    def counting_verify(self_reader):
        counts["verifies"] += 1
        return orig_verify(self_reader)

    with patch("sqlite3.connect", side_effect=counting_connect), patch.object(
        DailyMonthlyRevenueCohortReader, "verify_cohort", counting_verify
    ):
        session = preparer.begin(config, invocation_frozen_at=pin.available_hour)
        try:
            session.resolve_cutoff(
                runtime_config={},
                as_of_date=None,
                historical_research=False,
                select_latest_available_cutoff=False,
            )
            for code in (*twse_codes, *tpex_codes):
                monthly = session.load_current_monthly_revenues(
                    stock_code=code, cutoff_at=pin.available_hour
                )
                assert monthly.status == "ready"
                assert monthly.observations[0].revenue == Decimal("1000000")
                pe = session.load_pe(stock_code=code, decision_date="2026-10-02")
                assert pe is not None and Decimal(str(pe.value)) == Decimal("15.2")

            assert counts["connects"] == 1
            assert counts["verifies"] == 1
            session.verify_consumed_daily_monthly_cohort()
            assert counts["verifies"] == 2

            # Mid-invocation tamper on TPEx manifest must invalidate cache and fail closed even for intact TWSE stock
            tampered_manifest = readers["tpex"].root / batches["tpex"] / "manifest.json"
            original = tampered_manifest.read_bytes()
            signature = reader.snapshot_file_signature()
            stat = tampered_manifest.stat()
            tampered_manifest.write_bytes(b" " + original[1:])
            os.utime(tampered_manifest, ns=(stat.st_atime_ns, stat.st_mtime_ns))
            with patch.object(
                DailyMonthlyRevenueCohortReader, "snapshot_file_signature", return_value=signature
            ), pytest.raises((DailyMonthlyRevenueCohortError, DailySourceSnapshotError)):
                session.verify_consumed_daily_monthly_cohort()
            assert counts["verifies"] == 3

            tampered_manifest.write_bytes(original + b" ")
            after_tamper = session.load_current_monthly_revenues(
                stock_code="2330", cutoff_at=pin.available_hour
            )
            assert after_tamper.status == "unavailable"
            assert not after_tamper.observations
            assert any("daily_source_cohort_rejected:" in item for item in after_tamper.diagnostics)
            assert counts["verifies"] == 4
        finally:
            session.close()
            assert not session._ro_connections


def test_shared_monthly_revenue_connection_uses_its_provider_database(tmp_path: Path) -> None:
    valuation_db = tmp_path / "valuation.sqlite"
    revenue_db = tmp_path / "revenue.sqlite"
    for db_file, revenue in ((valuation_db, "100"), (revenue_db, "200")):
        with closing(sqlite3.connect(db_file)) as conn:
            apply_fundamental_schema(conn)
            conn.execute(
                "INSERT INTO fundamental_monthly_revenues "
                "(stock_code, period, as_of_date, announced_date, available_date, "
                "revenue, source, source_version, quality) "
                "VALUES ('2330', '2026-09', '2026-09-30', '2026-10-02', "
                "'2026-10-02', ?, 'fixture', 'v1', 'observed')",
                (revenue,),
            )
            conn.commit()
    config = SimpleNamespace(db_file=valuation_db, output_root=tmp_path)
    mapping = tmp_path / "revenue_availability.csv"
    mapping.write_text(
        "stock_code,period,as_of_date,announced_date,available_date,source,source_version,"
        "availability_contract_version,evidence_class,source_hash,revision,parent_revision\n"
        "2330,2026-09,2026-09-30,2026-10-02,2026-10-02,twse.monthly_revenue_announcement,"
        f"fixture,formal-availability.v2,official_announcement,{'a' * 64},1,\n",
        encoding="utf-8",
    )
    preparer = build_default_recommendation_input_preparer(
        config,
        market_data_provider=lambda: pd.DataFrame(),
        market_session_cadence_factory=lambda *_a, **_k: None,
    )
    session = preparer.begin(config)
    session.fundamental_input_provider = RecommendationFundamentalInputProvider(
        valuation_db, FundamentalSQLiteProvider(revenue_db, monthly_revenue_availability_file=mapping)
    )
    try:
        result = session.load_monthly_revenues(stock_code="2330", decision_date=date(2026, 10, 3))
        assert result[0].revenue == Decimal("200")
        assert set(session._ro_connections) == {revenue_db.resolve()}
    finally:
        session.close()
