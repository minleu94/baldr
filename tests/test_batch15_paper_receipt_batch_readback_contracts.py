"""第 15 批 Paper 歷史收據批次回讀與唯讀連線共用契約測試。

驗證：
1. 多筆歷史 processed 收據共用同一個 paper_trade_ledger.sqlite 時，單次掃描只開 1 次唯讀 SQLite 連線。
2. 竄改帳本列（例如 research_only=0 或遺失 fill_id）仍會逐筆檢出 processed_ledger_readback_mismatch。
3. 掃描中途帳本檔異動時，_LedgerReadbackSession 立即失效並重讀最新資料，不沿用過期快取。
"""

from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from unittest.mock import patch

from data_module import paper_daily_execution_producer as prod


def _write_canonical(path: Path, payload: object) -> tuple[str, str]:
    raw = (
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    file_hash = "sha256:" + hashlib.sha256(raw).hexdigest()
    content_hash = prod._payload_hash(payload)
    return file_hash, content_hash


def _init_ledger_db(ledger_path: Path) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(ledger_path) as conn:
        conn.execute(
            """
            CREATE TABLE paper_trade_ledger (
                fill_id TEXT PRIMARY KEY,
                order_id TEXT NOT NULL,
                portfolio_id TEXT NOT NULL,
                event_date TEXT NOT NULL,
                source_event_id TEXT NOT NULL,
                research_only INTEGER NOT NULL,
                broker_order_allowed INTEGER NOT NULL,
                auto_rebalance_allowed INTEGER NOT NULL
            )
            """
        )
        conn.commit()


def _seed_processed_receipt(
    *,
    index: int,
    rec_root: Path,
    cand_root: Path,
    receipt_root: Path,
    ledger_path: Path,
    conn: sqlite3.Connection,
) -> tuple[Path, str]:
    decision_day = date(2026, 3, 2) + timedelta(days=index)
    execution_day = decision_day + timedelta(days=1)
    created_at = datetime(decision_day.year, decision_day.month, decision_day.day, 13, 10, tzinfo=timezone.utc)
    recorded_at = datetime(execution_day.year, execution_day.month, execution_day.day, 14, 0, tzinfo=timezone.utc)
    result_id = f"rec_batch15_{index:03d}"

    rec_path = rec_root / f"paper_frozen_{result_id}.json"
    rec_payload = {
        "schema_version": "recommendation-result.v1",
        "result_id": result_id,
        "profile_id": "scheduled_daily_research_default_v1",
        "portfolio_id": prod.PAPER_PORTFOLIO_ID,
        "decision_date": decision_day.isoformat(),
        "created_at": created_at.isoformat(),
        "config": {
            "decision_date": decision_day.isoformat(),
            "configured_decision_date": decision_day.isoformat(),
            "portfolio_id": prod.PAPER_PORTFOLIO_ID,
            "profile_id": "scheduled_daily_research_default_v1",
            "source_result_id": result_id,
            "research_only": True,
            "formal_credit": False,
            "safety_boundary": {
                "confirm": False,
                "writes_evidence_db": False,
                "auto_trading": False,
                "lifecycle_action": False,
            },
        },
        "recommendations": [
            {
                "證券代號": "2330",
                "證券名稱": "台積電",
                "總分": "88.5",
                "收盤價": "950.00",
                "eligible_universe_date": decision_day.isoformat(),
            }
        ],
    }
    source_file_hash, source_content_hash = _write_canonical(rec_path, rec_payload)
    prefix = f"paper-execution:{execution_day.isoformat()}:{source_content_hash.replace('sha256:', '')[:16]}:"
    fill_id = f"{prefix}2330:buy"
    order_id = fill_id.replace("paper-execution:", "paper-order:", 1)

    conn.execute(
        "INSERT INTO paper_trade_ledger VALUES (?, ?, ?, ?, ?, 1, 0, 0)",
        (fill_id, order_id, prod.PAPER_PORTFOLIO_ID, execution_day.isoformat(), fill_id),
    )

    ledger_proj = {
        "path": str(ledger_path),
        "appended": True,
        "readback_verified": True,
        "fill_ids": [fill_id],
    }
    cand_path = cand_root / f"run_{index:03d}" / "paper_execution_candidate.json"
    cand_payload = {
        "schema_version": prod.PAPER_EXECUTION_SCHEMA_VERSION,
        "status": "machine_verified_candidate",
        "portfolio_id": prod.PAPER_PORTFOLIO_ID,
        "decision_date": decision_day.isoformat(),
        "execution_date": execution_day.isoformat(),
        "fill_count": 1,
        "recommendation": {
            "path": str(rec_path),
            "file_hash": source_file_hash,
            "content_hash": source_content_hash,
            "result_id": result_id,
            "portfolio_id": prod.PAPER_PORTFOLIO_ID,
            "decision_date": decision_day.isoformat(),
        },
        "ledger": ledger_proj,
    }
    cand_content_hash = prod._payload_hash(cand_payload)
    cand_on_disk = {**cand_payload, "content_sha256": cand_content_hash}
    cand_file_hash, _ = _write_canonical(cand_path, cand_on_disk)
    result_payload = {
        **cand_on_disk,
        "candidate_file_hash": cand_file_hash,
        "candidate_path": str(cand_path),
    }

    receipt_body = {
        "schema_version": prod.PAPER_EXECUTION_RECEIPT_SCHEMA_VERSION,
        "recorded_at": recorded_at.isoformat(),
        "queue_state": "processed",
        "portfolio_id": prod.PAPER_PORTFOLIO_ID,
        "source_file_hash": source_file_hash,
        "source_result_id": result_id,
        "decision_date": decision_day.isoformat(),
        "execution_date": execution_day.isoformat(),
        "candidate_path": str(cand_path),
        "candidate_file_hash": cand_file_hash,
        "candidate_content_sha256": cand_content_hash,
        "append_requested": True,
        "ledger": ledger_proj,
        "result": result_payload,
    }
    receipt_body["content_sha256"] = prod._payload_hash(receipt_body)
    receipt_path = receipt_root / f"paper_execution_{execution_day.isoformat()}_{index:03d}.json"
    _write_canonical(receipt_path, receipt_body)
    return receipt_path, fill_id


def test_batch_readback_reuses_single_sqlite_connection_and_detects_anomalies(tmp_path: Path) -> None:
    rec_root = tmp_path / "recs"
    cand_root = tmp_path / "candidates"
    receipt_root = tmp_path / "receipts"
    ledger_path = tmp_path / "paper_trade_ledger.sqlite"
    _init_ledger_db(ledger_path)

    seeded: list[tuple[Path, str]] = []
    with sqlite3.connect(ledger_path) as conn:
        for i in range(40):
            seeded.append(
                _seed_processed_receipt(
                    index=i,
                    rec_root=rec_root,
                    cand_root=cand_root,
                    receipt_root=receipt_root,
                    ledger_path=ledger_path,
                    conn=conn,
                )
            )
        conn.commit()

    connect_calls: list[str] = []
    real_connect = sqlite3.connect

    def _counting_connect(*args, **kwargs):
        connect_calls.append(str(args[0]) if args else "")
        return real_connect(*args, **kwargs)

    with patch.object(prod.sqlite3, "connect", side_effect=_counting_connect):
        valid, issues, recoverable, invalid_pending = prod._load_queue_receipts_with_historical_issues(
            receipt_root
        )

    assert issues == ()
    assert len(valid) == 40
    assert recoverable == ()
    assert invalid_pending == ()
    # 40 張收據共用同一個帳本：只開啟 1 次唯讀連線
    assert len(connect_calls) == 1

    # 竄改第 5 筆的 research_only 與刪除第 25 筆的 fill_id：兩筆異常都必須被檢出
    tampered_path, tampered_fill = seeded[5]
    missing_path, missing_fill = seeded[25]
    with sqlite3.connect(ledger_path) as conn:
        conn.execute(
            "UPDATE paper_trade_ledger SET research_only = 0 WHERE fill_id = ?",
            (tampered_fill,),
        )
        conn.execute(
            "DELETE FROM paper_trade_ledger WHERE fill_id = ?",
            (missing_fill,),
        )
        conn.commit()

    valid_after, issues_after, _, _ = prod._load_queue_receipts_with_historical_issues(receipt_root)
    assert len(valid_after) == 38
    assert sorted(issues_after) == sorted(
        [
            f"{tampered_path.name}:processed_ledger_readback_mismatch",
            f"{missing_path.name}:processed_ledger_readback_mismatch",
        ]
    )


def test_batch_readback_rejects_duplicate_fills_in_legacy_ledger(tmp_path: Path) -> None:
    ledger_path = tmp_path / "paper_trade_ledger.sqlite"
    receipt_root = tmp_path / "receipts"
    _init_ledger_db(ledger_path)
    with closing(sqlite3.connect(ledger_path)) as conn, conn:
        first, fill_id = _seed_processed_receipt(
            index=0, rec_root=tmp_path / "recs", cand_root=tmp_path / "candidates",
            receipt_root=receipt_root, ledger_path=ledger_path, conn=conn,
        )
        _seed_processed_receipt(
            index=1, rec_root=tmp_path / "recs", cand_root=tmp_path / "candidates",
            receipt_root=receipt_root, ledger_path=ledger_path, conn=conn,
        )
        conn.execute("ALTER TABLE paper_trade_ledger RENAME TO original_ledger")
        conn.execute("CREATE TABLE paper_trade_ledger AS SELECT * FROM original_ledger")
        conn.execute("INSERT INTO paper_trade_ledger SELECT * FROM original_ledger WHERE fill_id = ?", (fill_id,))

    raw = json.loads(first.read_text(encoding="utf-8"))
    assert prod._validate_queue_receipt(first, raw) == "processed_ledger_readback_mismatch"
    valid, issues, _, _ = prod._load_queue_receipts_with_historical_issues(receipt_root)
    assert len(valid) == 1
    assert issues == (f"{first.name}:processed_ledger_readback_mismatch",)


def test_ledger_readback_session_invalidates_when_db_changes_mid_scan(tmp_path: Path) -> None:
    ledger_path = tmp_path / "paper_trade_ledger.sqlite"
    _init_ledger_db(ledger_path)
    fid = "paper-execution:2026-04-01:0123456789abcdef:2330:buy"
    oid = fid.replace("paper-execution:", "paper-order:", 1)

    with sqlite3.connect(ledger_path) as conn:
        conn.execute(
            "INSERT INTO paper_trade_ledger VALUES (?, ?, ?, ?, ?, 1, 0, 0)",
            (fid, oid, prod.PAPER_PORTFOLIO_ID, "2026-04-01", fid),
        )
        conn.commit()

    session = prod._LedgerReadbackSession()
    try:
        resolved = ledger_path.resolve()
        session.prefetch_fill_ids(resolved, [fid])
        rows_before = session.fetch_fill_rows(resolved, [fid])
        assert rows_before is not None
        assert int(rows_before[fid]["research_only"]) == 1

        # 模擬掃描期間帳本被修改（變更大小或 mtime）
        with sqlite3.connect(ledger_path) as conn:
            conn.execute(
                "UPDATE paper_trade_ledger SET research_only = 0 WHERE fill_id = ?",
                (fid,),
            )
            conn.execute(
                "INSERT INTO paper_trade_ledger VALUES (?, ?, ?, ?, ?, 1, 0, 0)",
                (
                    "paper-execution:2026-04-02:0123456789abcdef:2317:buy",
                    "paper-order:2026-04-02:0123456789abcdef:2317:buy",
                    prod.PAPER_PORTFOLIO_ID,
                    "2026-04-02",
                    "paper-execution:2026-04-02:0123456789abcdef:2317:buy",
                ),
            )
            conn.commit()

        rows_after = session.fetch_fill_rows(resolved, [fid])
        assert rows_after is not None
        assert int(rows_after[fid]["research_only"]) == 0
    finally:
        session.close()
