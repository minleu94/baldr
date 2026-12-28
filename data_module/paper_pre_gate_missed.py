"""Paper 在建立 EOD 待處理收據前已失敗的交易日零成交結案。"""
from __future__ import annotations

from datetime import datetime, timezone
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

TAIPEI = ZoneInfo("Asia/Taipei")
POLICY = "missing_open_price_before_eod_gate"


def validate_evidence(path: Path, value: dict) -> str | None:
    from data_module import paper_daily_execution_producer as producer

    try:
        result = value["result"]
        day = value["execution_date"]
        recorded = datetime.fromisoformat(value["recorded_at"]).astimezone(TAIPEI)
        if recorded.date().isoformat() <= day or result.get("formal_eligible") is not False:
            return "pre_gate_missed_clock_invalid"
        evidence = result["pre_gate_evidence"]
        documents = {}
        for key in ("capture", "gate"):
            ref = evidence[key]
            name = ref["name"]
            if Path(name).name != name:
                return "pre_gate_missed_path_invalid"
            raw = producer._read_regular_single_link_file(
                path.parent / "pre_gate_evidence" / name,
                label=key, max_bytes=producer.MAX_METADATA_BYTES,
            )
            if producer._sha256_bytes(raw) != ref["sha256"]:
                return "pre_gate_missed_evidence_hash_invalid"
            documents[key] = json.loads(raw)
        capture, gate = documents["capture"], documents["gate"]
        capture_time = datetime.fromisoformat(capture["observed_at"]).astimezone(TAIPEI)
        gate_time = datetime.fromisoformat(gate["observed_at"]).astimezone(TAIPEI)
        selection = capture["queue_selection"]
        if not (
            capture_time.date().isoformat() == day == gate_time.date().isoformat()
            and capture_time < gate_time < recorded
            and capture["status"] == "blocked" and capture["durable_capture"] is False
            and capture["source_capture_only"] is True
            and selection["reason"] == "next_official_session_due"
            and Path(selection["selected_path"]).resolve() == Path(result["recommendation"]["path"]).resolve()
            and selection.get("selected_source_file_hash", value["source_file_hash"]) == value["source_file_hash"]
            and gate["target_date"] == day and gate["ready"] is False and gate["status"] == "blocked"
            and "source_file_set_incomplete" in gate["blockers"]
            and any(str(item).endswith("market_source_capture_raw_response_open_price_invalid")
                    for item in capture["blockers"])
        ):
            return "pre_gate_missed_evidence_identity_invalid"
        source_hash = value["source_file_hash"].removeprefix("sha256:")
        if (Path(capture["durable_root"]) / day / source_hash[:16]).exists():
            return "pre_gate_missed_durable_capture_exists"
        attempts = capture["capture_attempts"]
        if not attempts or any(item.get("status") != "failed" for item in attempts):
            return "pre_gate_missed_attempt_invalid"
        for attempt in attempts:
            raw = producer._read_regular_single_link_file(
                Path(attempt["attempt_receipt_path"]), label="attempt",
                max_bytes=producer.MAX_METADATA_BYTES,
            )
            if producer._sha256_bytes(raw) != attempt["attempt_receipt_sha256"]:
                return "pre_gate_missed_attempt_hash_invalid"
            if attempt.get("raw_response_path"):
                raw = producer._read_regular_single_link_file(
                    Path(attempt["raw_response_path"]), label="raw",
                    max_bytes=producer.MAX_METADATA_BYTES,
                )
                if producer._sha256_bytes(raw) != attempt["raw_response_sha256"]:
                    return "pre_gate_missed_raw_hash_invalid"
        ledger = path.parent.parent / "paper_trade_ledger.sqlite"
        if not ledger.is_file() or ledger.is_symlink():
            return "pre_gate_missed_ledger_missing"
        with closing(sqlite3.connect(ledger.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            conn.execute("PRAGMA query_only=ON")
            conn.execute("BEGIN")
            try:
                for table in ("paper_trade_ledger", "paper_trade_transitions", "paper_trade_daily_operations"):
                    if conn.execute(
                        f'SELECT COUNT(*) FROM "{table}" WHERE event_date=? AND portfolio_id=?',
                        (day, value["portfolio_id"]),
                    ).fetchone()[0]:
                        return "pre_gate_missed_ledger_not_empty"
            finally:
                conn.rollback()
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, producer.PaperExecutionProducerError):
        return "pre_gate_missed_evidence_invalid"
    return None


def persist_pre_gate_missed(
    receipt_root: Path, capture_path: Path, gate_path: Path,
) -> Path:
    """以實際時鐘與既有擷取、gate 收據追加可重驗的無成交終態。"""
    from data_module import paper_daily_execution_producer as producer

    root = receipt_root.resolve(strict=True)
    observed = datetime.now(timezone.utc)
    capture_raw, gate_raw = capture_path.read_bytes(), gate_path.read_bytes()
    capture, gate = json.loads(capture_raw), json.loads(gate_raw)
    source = producer._load_recommendation(
        Path(capture["queue_selection"]["selected_path"]), observed=observed,
    )
    day = gate["target_date"]
    expected = root / (
        f"paper_execution_missed_pre_gate_{day}_"
        f"{producer._sha256_bytes(capture_raw + gate_raw).removeprefix('sha256:')}.json"
    )
    existing, _, _, invalid = producer._load_queue_receipts_with_historical_issues(root)
    if invalid or any(
        item.portfolio_id == source.portfolio_id
        and item.execution_date is not None and item.execution_date.isoformat() == day
        and item.path != expected and item.state != "superseded"
        for item in existing
    ):
        raise ValueError("Paper session already has a queue receipt or unresolved pending evidence")
    evidence_root = root / "pre_gate_evidence"
    evidence_root.mkdir(exist_ok=True)
    refs = {}
    for key, raw in (("capture", capture_raw), ("gate", gate_raw)):
        digest = producer._sha256_bytes(raw)
        name = f"{key}-{digest.removeprefix('sha256:')}.json"
        target = evidence_root / name
        try:
            with target.open("xb") as stream:
                stream.write(raw)
        except FileExistsError:
            if target.read_bytes() != raw:
                raise ValueError("Paper evidence conflict")
        refs[key] = {"name": name, "sha256": digest}
    recommendation = {
        "path": str(source.path), "file_hash": source.file_hash,
        "content_hash": source.content_hash, "result_id": source.result_id,
        "portfolio_id": source.portfolio_id, "decision_date": source.decision_date.isoformat(),
    }
    result = {
        "status": "missed_session_no_fill", "reason": "missed_session_no_fill",
        "source_policy": POLICY, "formal_eligible": False, "formal_credit": False,
        "broker_execution": False, "fills": [], "ledger": None,
        "decision_date": recommendation["decision_date"], "execution_date": day,
        "recommendation": recommendation, "pre_gate_evidence": refs,
    }
    body = {
        "schema_version": producer.PAPER_EXECUTION_RECEIPT_SCHEMA_VERSION,
        "recorded_at": observed.isoformat(), "status": "missed_session_no_fill",
        "queue_state": "rejected", "portfolio_id": source.portfolio_id,
        "source_file_hash": source.file_hash, "source_result_id": source.result_id,
        "decision_date": recommendation["decision_date"], "execution_date": day,
        "candidate_content_sha256": None, "candidate_file_hash": None,
        "candidate_path": None, "append_requested": False, "ledger": None, "result": result,
    }
    body["content_sha256"] = producer._payload_hash(body)
    return producer._publish_automatic_disposition(
        root, body, prior_bytes=capture_raw + gate_raw, disposition="missed_pre_gate",
    )


def recover_previous_capture_failure(receipt_root: Path, capture_path: Path) -> list[Path]:
    """下一交易日選取推薦前，處理前日已失敗卻未建立 EOD receipt 的批次。"""
    if not capture_path.is_file():
        return []
    capture = json.loads(capture_path.read_bytes())
    observed = datetime.fromisoformat(capture["observed_at"]).astimezone(TAIPEI)
    if (
        observed.date() >= datetime.now(TAIPEI).date()
        or capture.get("status") != "blocked"
        or capture.get("durable_capture") is not False
        or not any(str(item).endswith("market_source_capture_raw_response_open_price_invalid")
                   for item in capture.get("blockers", []))
    ):
        return []
    gates = receipt_root.parent / "dependency_gate"
    paths = sorted(gates.glob(f"dependency_gate_{observed:%Y%m%d}T*.json"))
    if not paths:
        return []
    gate_path = paths[-1]
    gate = json.loads(gate_path.read_bytes())
    if (
        gate.get("target_date") != observed.date().isoformat()
        or gate.get("ready") is not False
        or "source_file_set_incomplete" not in gate.get("blockers", [])
    ):
        return []
    # 已由一般 queue 收據結案的日期，維持原有處置。
    from data_module import paper_daily_execution_producer as producer
    source_path = Path(capture["queue_selection"]["selected_path"])
    source = producer._load_recommendation(source_path, observed=datetime.now(timezone.utc))
    receipts, _, _, _ = producer._load_queue_receipts_with_historical_issues(receipt_root)
    if any(item.portfolio_id == source.portfolio_id and item.execution_date == observed.date()
           and item.state != "superseded" for item in receipts):
        return []
    return [persist_pre_gate_missed(receipt_root, capture_path, gate_path)]
