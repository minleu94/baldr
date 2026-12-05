"""推薦記錄執行前來源索引時，不將存在誤判為消費或 PIT。"""
from datetime import datetime, timezone
from pathlib import Path

import pytest

from scripts.scheduled.run_scheduled_recommendation_snapshot import (
    _observe_quick_source_bundle_before_invocation,
    _quick_bundle_current_universe,
    _verify_quick_bundle_consumed_by_recommendation,
)


@pytest.mark.parametrize("completed,status,reason", [
    ("2026-11-19T12:48:08+00:00", "ready", "immutable_bundle_pinned_before_recommendation"),
    ("2026-11-19T13:11:00+00:00", "unknown", "bundle_completed_after_invocation_started"),
])
def test_quick_bundle_observation_respects_invocation_clock(monkeypatch, tmp_path: Path, completed, status, reason):
    import data_module.daily_price_source_bundle as source
    seen = []

    def loader(**kwargs):
        seen.append(kwargs)
        return {
            "status": "captured",
            "reference": {"relative_path": "runs/example.json", "sha256": "sha256:" + "a" * 64},
            "descriptors": {
                "twse.mi_index.daily_price": {}, "tpex.daily_close_quotes": {},
                "twse.taiex.market_index": {},
            },
            "latest_common_source_date": "20261119",
            "bundle": {
                "quick_run_id": "quick-1", "completed_at": completed,
                "database_identity": {"device": 1, "inode": 2},
                "quick_execution_passed": True,
            },
        }

    monkeypatch.setattr(source, "load_daily_price_source_bundle", loader)
    observed = _observe_quick_source_bundle_before_invocation(
        output_root=tmp_path / "output", data_root=tmp_path,
        database_path=tmp_path / "sqlite/twstock.db",
        invocation_started_at=datetime(2026, 11, 19, 13, 10, tzinfo=timezone.utc),
    )
    assert observed["status"] == status and observed["reason"] == reason
    assert observed["source_consumption_proven"] is False
    assert observed["historical_pit_eligible"] is False and observed["training_eligible"] is False
    assert len(seen) == 1
    if status == "ready":
        assert observed["source_families"] == [
            "tpex.daily_close_quotes", "twse.mi_index.daily_price", "twse.taiex.market_index",
        ]
        assert observed["source_date"] == "20261119"


def test_missing_bundle_is_explicitly_unknown(monkeypatch, tmp_path: Path):
    import data_module.daily_price_source_bundle as source
    monkeypatch.setattr(source, "load_daily_price_source_bundle", lambda **_: {
        "status": "unknown", "reason_code": "bundle_missing",
    })
    observed = _observe_quick_source_bundle_before_invocation(
        output_root=tmp_path / "output", data_root=tmp_path, database_path=tmp_path / "db",
        invocation_started_at=datetime(2026, 11, 19, 13, 10, tzinfo=timezone.utc),
    )
    assert observed["status"] == "unknown" and observed["reason"] == "bundle_missing"
    assert observed["source_consumption_proven"] is False


def test_universe_uses_only_pinned_same_day_two_market_rows(monkeypatch, tmp_path: Path):
    import data_module.daily_price_source_bundle as source

    observation = {
        "status": "ready", "source_date": "20261202", "quick_run_id": "run",
        "bundle_schema_version": source.BUNDLE_SCHEMA,
        "reference": {"relative_path": "runs/example.json", "sha256": "sha256:" + "a" * 64},
    }
    rows = {
        "twse.mi_index.daily_price": [
            {"source_date": "20261202", "stock_code": "2330"},
            {"source_date": "20261201", "stock_code": "0053"},
        ],
        "tpex.daily_close_quotes": [{"source_date": "2026-12-02", "stock_code": "6488"}],
    }
    def load(**kwargs):
        return {"status": "captured", "reference": kwargs["descriptor"]["reference"],
                "latest_common_source_date": "20261202", "publication_rows_by_source": rows}
    monkeypatch.setattr(source, "load_daily_price_source_bundle", load)
    args = dict(observation=observation, output_root=tmp_path, data_root=tmp_path,
                database_path=tmp_path / "db")
    assert _quick_bundle_current_universe(**args) == ["2330", "6488"]
    rows["tpex.daily_close_quotes"].append({"source_date": "20261202", "stock_code": "2330"})
    with pytest.raises(ValueError, match="market_universe_overlaps"):
        _quick_bundle_current_universe(**args)


def test_bundle_missing_any_required_market_or_index_source_fails_closed(monkeypatch, tmp_path: Path):
    import data_module.daily_price_source_bundle as source
    monkeypatch.setattr(source, "load_daily_price_source_bundle", lambda **_: {
        "status": "captured", "bundle": {
            "quick_run_id": "quick-1", "completed_at": "2026-11-19T12:48:08+00:00",
            "database_identity": {"device": 1, "inode": 2}, "quick_execution_passed": True,
        }, "reference": {"relative_path": "runs/example.json", "sha256": "sha256:" + "a" * 64},
        "descriptors": {"twse.mi_index.daily_price": {}, "tpex.daily_close_quotes": {}},
        "latest_common_source_date": "20261119",
    })
    observed = _observe_quick_source_bundle_before_invocation(
        output_root=tmp_path / "output", data_root=tmp_path, database_path=tmp_path / "db",
        invocation_started_at=datetime(2026, 11, 19, 13, 10, tzinfo=timezone.utc),
    )
    assert observed["status"] == "unknown"
    assert observed["reason"] == "quick_bundle_missing_required_market_or_index_source"


def test_recommendation_consumption_rechecks_exact_cohort_and_taiex(monkeypatch, tmp_path: Path):
    import sqlite3
    from datetime import date
    from types import SimpleNamespace
    import data_module.daily_price_source_bundle as bundle
    import data_module.twse_daily_price_publication as twse
    import data_module.tpex_daily_price_publication as tpex
    import data_module.taiex_market_index_publication as index
    output = tmp_path / "output"
    data = tmp_path / "data"
    output.mkdir()
    data.mkdir()
    database = data / "market.sqlite"
    with sqlite3.connect(database) as connection:
        connection.execute('CREATE TABLE daily_prices ("日期" TEXT, "證券代號" TEXT)')
        connection.executemany('INSERT INTO daily_prices VALUES (?, ?)', [
            ("20261119", "1101"), ("20261119", "2330"),
        ])
    descriptors = {
        "twse.mi_index.daily_price": {"status": "captured"},
        "tpex.daily_close_quotes": {"status": "captured"},
        "twse.taiex.market_index": {"status": "captured"},
    }
    monkeypatch.setattr(bundle, "load_daily_price_source_bundle", lambda **kwargs: {
        "status": "captured", "reference": kwargs["descriptor"]["reference"],
        "latest_common_source_date": "20261119", "descriptors": descriptors,
        "bundle": {"database_identity": {"device": 1, "inode": 2}},
        "publication_rows_by_source": {
            "twse.mi_index.daily_price": [{"source_date": "20261119", "stock_code": "2330"}],
            "tpex.daily_close_quotes": [{"source_date": "20261119", "stock_code": "1101"}],
        },
    })
    monkeypatch.setattr(twse, "verify_fetched_daily_price_rows", lambda **kwargs: tuple(
        {"status": "source_identity_bound"} for _ in kwargs["fetched_rows"]
    ))
    monkeypatch.setattr(tpex, "verify_fetched_daily_price_rows", lambda **kwargs: tuple(
        {"status": "source_identity_bound"} for _ in kwargs["fetched_rows"]
    ))
    monkeypatch.setattr(index, "read_taiex_market_index_evidence", lambda **_: SimpleNamespace(
        status="attested", row=SimpleNamespace(source_date="20261119"),
    ))
    observation = {
        "status": "ready", "source_date": "20261119", "quick_run_id": "quick-1",
        "bundle_schema_version": "daily-price-source-bundle.v1",
        "reference": {"relative_path": "scheduled/bundle.json", "sha256": "sha256:" + "a" * 64},
        "database_identity": {"device": 1, "inode": 2},
        "source_families": sorted(descriptors),
    }
    result = _verify_quick_bundle_consumed_by_recommendation(
        observation=observation, output_root=output, data_root=data, database_path=database,
        data_as_of_date=date(2026, 11, 19), requested_symbols=("1101", "2330"),
    )
    assert result["source_consumption_proven"] is True
    assert result["verified_stock_row_count"] == 2
    assert result["verified_index_source_date"] == "20261119"

    with pytest.raises(ValueError, match="does_not_cover_recommendation_cohort"):
        _verify_quick_bundle_consumed_by_recommendation(
            observation=observation, output_root=output, data_root=data, database_path=database,
            data_as_of_date=date(2026, 11, 19), requested_symbols=("1101", "2330", "2888"),
        )
