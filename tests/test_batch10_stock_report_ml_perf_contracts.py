"""Batch 10 回歸契約測試：個股研究報告單次連線／manifest 重用與 ML Registry 延遲大檔核驗。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from typing import Any

import pytest

from app_module.daily_market_research_screener import SQLiteDailyMarketSnapshotSource
from app_module.daily_market_snapshot_producer import (
    DailyMarketSnapshotInput,
    DailyMarketSnapshotProducer,
)
from app_module.daily_market_snapshot_repository import DailyMarketSnapshotRepository
import app_module.stock_research_report_provider_adapters as adapters
import app_module.stock_research_report_service as report_module
from app_module.stock_research_report_provider_adapters import (
    CurrentRestatedMLRegistryError,
    CurrentRestatedMLRunRegistry,
)
from app_module.stock_research_report_service import StockResearchReportReadService
from data_module.db_manager import DBManager
from data_module.fundamental_schema import apply_fundamental_schema


def _build_synthetic_report_env(tmp_path: Path) -> tuple[Path, Path, date, Any, list[str]]:
    db_dir = tmp_path / "sqlite"
    db_dir.mkdir(parents=True, exist_ok=True)
    (tmp_path / "logs").mkdir(parents=True, exist_ok=True)
    db_path = db_dir / "twstock.db"
    db_mgr = DBManager(SimpleNamespace(db_file=db_path, log_dir=tmp_path / "logs"))  # type: ignore[arg-type]
    db_mgr.ensure_phase3c_candidate_tables()
    for handler in list(db_mgr.logger.handlers):
        handler.close()
        db_mgr.logger.removeHandler(handler)

    codes = ["2301", "2302", "2303", "2304"]
    base_day = date(2026, 8, 1)
    days = [base_day + timedelta(days=i) for i in range(40)]
    cutoff = days[-1]

    with closing(sqlite3.connect(db_path)) as conn, conn:
        apply_fundamental_schema(conn)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS company_master "
            "(symbol TEXT, abbreviation TEXT, industry_name TEXT)"
        )
        conn.executemany(
            "INSERT INTO company_master VALUES (?, ?, ?)",
            [(c, f"測試公司{c}", "電子業") for c in codes],
        )
        conn.execute("ALTER TABLE technical_indicators ADD COLUMN MA5 REAL")
        conn.execute("ALTER TABLE technical_indicators ADD COLUMN MA20 REAL")
        conn.execute("ALTER TABLE technical_indicators ADD COLUMN MA60 REAL")
        conn.execute("ALTER TABLE technical_indicators ADD COLUMN RSI_14 REAL")
        price_rows = []
        tech_rows = []
        for idx, d in enumerate(days):
            ds = d.isoformat()
            for s_i, code in enumerate(codes):
                close = 80.0 + s_i * 10.0 + idx * 0.5
                price_rows.append(
                    (
                        ds, code, f"測試公司{code}", 2_000_000, 500, 160_000_000,
                        close - 0.5, close + 1.0, close - 1.0, close, "+", 0.5,
                        close, 10, close + 0.5, 10, 14.0,
                    )
                )
                tech_rows.append((ds, code, close - 1.0, close - 2.0, close - 4.0, 55.0))
        conn.executemany(
            "INSERT INTO daily_prices VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            price_rows,
        )
        conn.executemany(
            "INSERT INTO technical_indicators (日期, 證券代號, MA5, MA20, MA60, RSI_14) VALUES (?,?,?,?,?,?)",
            tech_rows,
        )

    snap_root = tmp_path / "daily_snapshots"
    taipei_tz = timezone(timedelta(hours=8))
    cutoff_dt = datetime(cutoff.year, cutoff.month, cutoff.day, 15, 0, tzinfo=taipei_tz)
    with SQLiteDailyMarketSnapshotSource(db_path, cutoff) as source:
        def _loader(sc: str, _req: date) -> DailyMarketSnapshotInput:
            return source.load_input(sc)

        producer = DailyMarketSnapshotProducer(
            snap_root,
            clock=lambda: datetime(cutoff.year, cutoff.month, cutoff.day, 16, 0, tzinfo=taipei_tz),
        )
        published = producer.produce(
            cohort_id="b10-cohort",
            decision_cutoff=cutoff_dt,
            stock_codes=codes,
            source_loader=_loader,
        )
    assert published.published is True
    return db_path, snap_root, cutoff, published, codes


def test_read_report_reuses_single_sqlite_connection_and_pinned_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path, snap_root, cutoff, published, _codes = _build_synthetic_report_env(tmp_path)
    cfg = SimpleNamespace(
        db_file=db_path,
        sqlite_db_file=db_path,
        data_root=tmp_path,
        meta_data_dir=tmp_path / "meta_data",
        output_dir=tmp_path / "output",
    )
    svc = StockResearchReportReadService(
        cfg,
        clock=lambda: datetime(cutoff.year, cutoff.month, cutoff.day, 18, 0, tzinfo=timezone(timedelta(hours=8))),
    )
    context = {
        "source_kind": "daily_market_research_snapshot",
        "stock_code": "2301",
        "decision_date": cutoff.isoformat(),
        "data_date": cutoff.isoformat(),
        "daily_snapshot_root": str(snap_root),
        "daily_snapshot_cohort_id": "b10-cohort",
        "source_snapshot_hash": published.manifest_sha256,
        "source_snapshot_id": published.manifest_identity_sha256,
        "daily_snapshot_condition_keys": "close_above_ma20",
        "daily_snapshot_combine_mode": "and",
    }

    orig_connect = sqlite3.connect
    orig_load_manifest = DailyMarketSnapshotRepository.load_manifest
    opened_conns: list[sqlite3.Connection] = []
    manifest_calls = 0

    def spy_connect(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        conn = orig_connect(*args, **kwargs)
        opened_conns.append(conn)
        return conn

    def spy_load_manifest(self: DailyMarketSnapshotRepository, *args: Any, **kwargs: Any) -> Any:
        nonlocal manifest_calls
        manifest_calls += 1
        return orig_load_manifest(self, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", spy_connect)
    monkeypatch.setattr(DailyMarketSnapshotRepository, "load_manifest", spy_load_manifest)

    dto = svc.read_report("2301", as_of_date=cutoff, context=context)

    assert len(opened_conns) == 1
    assert manifest_calls == 1
    assert dto.stock_code == "2301"
    assert dto.shared_daily_features["readback"]["mode"] == "verified_pinned_daily_market_research_snapshot"
    # 離開 read_report 後連線必須已關閉
    with pytest.raises(sqlite3.ProgrammingError):
        opened_conns[0].execute("SELECT 1")


def test_read_report_still_fails_closed_on_snapshot_input_hash_mismatch_and_tamper(
    tmp_path: Path,
) -> None:
    db_path, snap_root, cutoff, published, _codes = _build_synthetic_report_env(tmp_path)
    cfg = SimpleNamespace(
        db_file=db_path,
        sqlite_db_file=db_path,
        data_root=tmp_path,
        meta_data_dir=tmp_path / "meta_data",
        output_dir=tmp_path / "output",
    )
    svc = StockResearchReportReadService(
        cfg,
        clock=lambda: datetime(cutoff.year, cutoff.month, cutoff.day, 18, 0, tzinfo=timezone(timedelta(hours=8))),
    )
    context = {
        "source_kind": "daily_market_research_snapshot",
        "stock_code": "2301",
        "decision_date": cutoff.isoformat(),
        "data_date": cutoff.isoformat(),
        "daily_snapshot_root": str(snap_root),
        "daily_snapshot_cohort_id": "b10-cohort",
        "source_snapshot_hash": published.manifest_sha256,
        "source_snapshot_id": published.manifest_identity_sha256,
        "daily_snapshot_condition_keys": "close_above_ma20",
        "daily_snapshot_combine_mode": "and",
    }

    # 1. 發布後資料庫價格變動 -> 仍必須以 snapshot_input_hash_mismatch fail-closed
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute(
            "UPDATE daily_prices SET 收盤價 = 收盤價 + 9.0 WHERE 證券代號 = '2301' AND 日期 = ?",
            (cutoff.isoformat(),),
        )
    dto_mismatch = svc.read_report("2301", as_of_date=cutoff, context=context)
    assert dto_mismatch.shared_daily_features["projection_status"] == "failed"
    assert dto_mismatch.shared_daily_features["projection_error_code"] == "snapshot_input_hash_mismatch"

    # 2. 直接竄改快照物件 JSON -> 仍必須在讀取期攔下
    obj_files = list((snap_root / "objects").glob("*.json"))
    assert obj_files
    obj_files[0].write_bytes(obj_files[0].read_bytes() + b" ")
    dto_tampered = svc.read_report("2302", as_of_date=cutoff, context={**context, "stock_code": "2302"})
    assert dto_tampered.shared_daily_features["projection_status"] == "failed"


def test_read_report_daily_snapshot_repository_skips_second_load_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path, snap_root, cutoff, _published, _codes = _build_synthetic_report_env(tmp_path)
    cfg = SimpleNamespace(
        db_file=db_path,
        sqlite_db_file=db_path,
        data_root=tmp_path,
        meta_data_dir=tmp_path / "meta_data",
        output_dir=tmp_path / "output",
    )
    svc = StockResearchReportReadService(
        cfg,
        clock=lambda: datetime(cutoff.year, cutoff.month, cutoff.day, 18, 0, tzinfo=timezone(timedelta(hours=8))),
        daily_market_snapshot_root=snap_root,
        daily_market_snapshot_cohort_id="b10-cohort",
    )

    orig_load_manifest = DailyMarketSnapshotRepository.load_manifest
    manifest_calls = 0

    def spy_load_manifest(self: DailyMarketSnapshotRepository, *args: Any, **kwargs: Any) -> Any:
        nonlocal manifest_calls
        manifest_calls += 1
        return orig_load_manifest(self, *args, **kwargs)

    monkeypatch.setattr(DailyMarketSnapshotRepository, "load_manifest", spy_load_manifest)
    dto = svc.read_report("2301", as_of_date=cutoff)
    assert manifest_calls == 1
    assert dto.shared_daily_features["readback"]["mode"] == "verified_published_research_snapshot"

    artifact = next((snap_root / "objects").rglob("*.json"))
    original = artifact.read_bytes()
    fingerprint = report_module.daily_market_feature_input_fingerprint

    def change_artifact_after_load(*args: Any, **kwargs: Any) -> str:
        artifact.write_bytes(original[:2] + b"X" + original[3:])
        return fingerprint(*args, **kwargs)

    with monkeypatch.context() as mutation:
        mutation.setattr(report_module, "daily_market_feature_input_fingerprint", change_artifact_after_load)
        dto_changed = svc.read_report("2301", as_of_date=cutoff)
    assert dto_changed.shared_daily_features["projection_status"] == "failed"
    assert dto_changed.shared_daily_features["projection_error_code"] == "snapshot_artifact_hash_mismatch"
    artifact.write_bytes(original)

    # 若資料庫已漂移，verify_snapshot_expected_input_hashes 仍須拒絕
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute(
            "UPDATE daily_prices SET 收盤價 = 收盤價 + 5.0 WHERE 證券代號 = '2301' AND 日期 = ?",
            (cutoff.isoformat(),),
        )
    dto_drift = svc.read_report("2301", as_of_date=cutoff)
    assert dto_drift.shared_daily_features["projection_status"] == "failed"
    assert dto_drift.shared_daily_features["projection_error_code"] == "snapshot_input_hash_mismatch"


def test_read_report_concurrent_threads_isolate_sessions(tmp_path: Path) -> None:
    db_path, snap_root, cutoff, published, codes = _build_synthetic_report_env(tmp_path)
    cfg = SimpleNamespace(
        db_file=db_path,
        sqlite_db_file=db_path,
        data_root=tmp_path,
        meta_data_dir=tmp_path / "meta_data",
        output_dir=tmp_path / "output",
    )
    svc = StockResearchReportReadService(
        cfg,
        clock=lambda: datetime(cutoff.year, cutoff.month, cutoff.day, 18, 0, tzinfo=timezone(timedelta(hours=8))),
    )

    def _run(code: str) -> tuple[str, str, str]:
        dto = svc.read_report(
            code,
            as_of_date=cutoff,
            context={
                "source_kind": "daily_market_research_snapshot",
                "stock_code": code,
                "decision_date": cutoff.isoformat(),
                "data_date": cutoff.isoformat(),
                "daily_snapshot_root": str(snap_root),
                "daily_snapshot_cohort_id": "b10-cohort",
                "source_snapshot_hash": published.manifest_sha256,
                "source_snapshot_id": published.manifest_identity_sha256,
                "daily_snapshot_condition_keys": "close_above_ma20",
                "daily_snapshot_combine_mode": "and",
            },
        )
        return (
            dto.stock_code,
            str(dto.shared_daily_features.get("stock_code", "")),
            str(dto.shared_daily_features.get("readback", {}).get("mode", "")),
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_run, codes))
    assert results == [(c, c, "verified_pinned_daily_market_research_snapshot") for c in codes]
    assert svc._read_session.get() is None


def test_ml_registry_verifies_newest_bundle_only_and_falls_back_or_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reg = CurrentRestatedMLRunRegistry(
        repository_root=tmp_path,
        now_provider=lambda: datetime(2026, 10, 4, 12, 0, tzinfo=timezone.utc),
    )
    runs_dir = reg.registry_root / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    models_dir = reg.research_root / "models"
    models_dir.mkdir(parents=True, exist_ok=True)

    obs_path = reg.research_root / "obs.bin"
    obs_bytes = b"OBS" * 1024
    obs_path.write_bytes(obs_bytes)
    obs_sha = hashlib.sha256(obs_bytes).hexdigest()

    fp = "a" * 64
    bundle_paths: list[Path] = []
    record_paths: list[Path] = []
    index_lines: list[str] = []
    for idx in range(5):
        run_dir = models_dir / f"run_{idx:02d}"
        run_dir.mkdir(parents=True, exist_ok=True)
        b_path = run_dir / "model.bundle"
        b_bytes = f"bundle-payload-{idx}".encode("ascii") * 1024
        b_path.write_bytes(b_bytes)
        bundle_paths.append(b_path)
        b_sha = hashlib.sha256(b_bytes).hexdigest()

        manifest_obj = {
            "model_bundle": {"filename": "model.bundle", "model_keys": ["ridge"]},
            "target_definitions": [
                {
                    "target_metric": adapters._TARGET_METRIC,
                    "round_trip_cost_bp": 80,
                    "buy_side_cost_bp": 20,
                    "sell_side_cost_bp": 60,
                }
            ],
        }
        m_bytes = json.dumps(manifest_obj, sort_keys=True).encode("utf-8")
        m_path = run_dir / "manifest.json"
        m_path.write_bytes(m_bytes)
        m_sha = hashlib.sha256(m_bytes).hexdigest()

        run_id = f"run-{idx:02d}"
        inf_at = datetime(2026, 10, 4, 1, idx, tzinfo=timezone.utc).isoformat()
        rec = {
            "schema_version": adapters._REGISTRY_SCHEMA,
            "run_id": run_id,
            "cycle_id": f"cycle-{idx:02d}",
            "status": "verified_research_sidecar",
            "scope_mode": "current_stock_research",
            "event_date": "2026-10-02",
            "symbols": ["2330"],
            "research_only": True,
            "historical_pit_eligible": False,
            "formal_calibration_performed": False,
            "formal_qualified": False,
            "production_action_allowed": False,
            "context_identity": {"source_kind": "current_stock_research"},
            "source_context_sha256": "c" * 64,
            "source_pins": {"direct_manifest_sha256": "d" * 64},
            "current_price_row_fingerprint_sha256_by_symbol": {"2330": fp},
            "current_price_rows_source_path": str(obs_path.resolve()),
            "current_price_rows_source_sha256": obs_sha,
            "model_manifest_path": str(m_path.resolve()),
            "model_manifest_sha256": m_sha,
            "model_bundle_sha256": b_sha,
            "model_available_at": datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc).isoformat(),
            "inference_at": inf_at,
            "available_at": inf_at,
            "generated_at": inf_at,
            "rows_by_symbol": {
                "2330": {
                    "target_metric": adapters._TARGET_METRIC,
                    "predicted_benchmark_excess_return_bp": {"ridge": 100 + idx},
                    "input_quality_summary": {"observed_count": 19},
                    "core19_numeric_vector_sha256": "e" * 64,
                    "h5": {"status": "not_mature_as_of_cutoff", "horizon": 5},
                }
            },
        }
        rec_bytes = json.dumps(rec, sort_keys=True).encode("utf-8")
        rec_path = runs_dir / f"{run_id}.json"
        rec_path.write_bytes(rec_bytes)
        record_paths.append(rec_path)
        index_lines.append(
            json.dumps(
                {
                    "schema_version": adapters._INDEX_SCHEMA,
                    "run_id": run_id,
                    "record_path": str(rec_path.relative_to(reg.registry_root).as_posix()),
                    "record_sha256": hashlib.sha256(rec_bytes).hexdigest(),
                }
            )
        )
    reg.index_path.write_text("\n".join(index_lines) + "\n", encoding="utf-8")

    ctx = {
        "stock_code": "2330",
        "ml_scope_mode": "current_stock_research",
        "current_event_date": "2026-10-02",
        "current_price_row_fingerprint_sha256": fp,
    }

    orig_read = adapters._read_stable_bytes
    bundle_reads: list[Path] = []
    obs_reads: list[Path] = []

    def spy_read(path: Path, *, role: str, max_bytes: int) -> bytes:
        if "model bundle" in role:
            bundle_reads.append(path)
        elif "price-row" in role:
            obs_reads.append(path)
        return orig_read(path, role=role, max_bytes=max_bytes)

    monkeypatch.setattr(adapters, "_read_stable_bytes", spy_read)

    # 1. 正常情境：5 筆歷史 run 只讀最新 1 筆 bundle 與 1 筆 obs
    picked = reg("2330", date(2026, 10, 4), ctx)
    assert picked is not None
    assert picked["run_id"] == "run-04"
    assert len(bundle_reads) == 1
    assert len(obs_reads) == 1

    # 2. 最新 run-04 的 bundle 被竄改 -> 略過 run-04，改回傳已核驗的次新 run-03
    bundle_reads.clear()
    obs_reads.clear()
    bundle_paths[4].write_bytes(b"corrupted-bundle")
    fallback = reg("2330", date(2026, 10, 4), ctx)
    assert fallback is not None
    assert fallback["run_id"] == "run-03"
    assert len(bundle_reads) == 2

    original = record_paths[0].read_bytes()
    entry = json.loads(index_lines[0])

    def replace_old_record(**changes: Any) -> None:
        record = json.loads(original)
        record.update(changes)
        data = json.dumps(record, sort_keys=True).encode("utf-8")
        record_paths[0].write_bytes(data)
        updated_entry = {**entry, "record_sha256": hashlib.sha256(data).hexdigest()}
        reg.index_path.write_text(
            "\n".join([json.dumps(updated_entry), *index_lines[1:]]) + "\n", encoding="utf-8"
        )

    replace_old_record(current_price_rows_source_sha256="invalid")
    with pytest.raises(CurrentRestatedMLRegistryError, match="pinned price-row projection SHA"):
        reg("2330", date(2026, 10, 4), ctx)

    replace_old_record(
        current_price_rows_source_sha256="f" * 64,
        context_identity=None,
    )
    fallback = reg("2330", date(2026, 10, 4), ctx)
    assert fallback is not None and fallback["run_id"] == "run-03"
    reg.index_path.write_text("\n".join(index_lines) + "\n", encoding="utf-8")

    # 3. 較舊 run-00 的 registry record 本身遭竄改 -> Pass 1 仍必須 fail-closed 拋錯
    record_paths[0].write_bytes(record_paths[0].read_bytes() + b" ")
    with pytest.raises(CurrentRestatedMLRegistryError, match="record actual-byte SHA mismatch"):
        reg("2330", date(2026, 10, 4), ctx)
