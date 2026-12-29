"""每日盤後只保存 UI 決策研究快照，不擷取 Evidence Event。"""
from __future__ import annotations

import argparse
from datetime import datetime, time, timedelta
import json
from pathlib import Path
import sqlite3
from typing import Any, Callable
import sys
from uuid import uuid4
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app_module.decision_desk_builder_factory import build_service_backed_decision_desk_snapshot_builder
from app_module.decision_desk_snapshot_repository import DecisionDeskSnapshotRepository
from app_module.decision_desk_snapshot_storage_dtos import build_stored_decision_desk_snapshot
from app_module.evidence_event_importer_dtos import EvidenceCaptureRequest
from app_module.scheduled_writer_reservation import wait_for_scheduled_writer_reservation
from data_module.config import TWStockConfig
from data_module.ml_storage_capacity import release_heavy_chain_reservation
from data_module.official_trading_calendar import OfficialTradingCalendar

TASK = "baldr-decision-snapshot-only-daily"
TAIPEI = ZoneInfo("Asia/Taipei")


def taipei_now() -> datetime:
    return datetime.now(TAIPEI)


def _quick_preflight(config: Any, now: datetime) -> dict[str, Any]:
    """核對同日 Quick 終態與實際日價日期；不推定 PIT 或交易資格。"""
    day = now.date().isoformat()
    path = Path(config.output_root) / "scheduled" / "data_update_quick" / "latest_status.json"
    quick = json.loads(path.read_text(encoding="utf-8-sig"))
    if (quick.get("task") != "baldr-data-update-quick-daily"
            or quick.get("status") not in {"passed", "passed_with_warnings"}
            or quick.get("end_date") != day
            or Path(quick["data_root"]).resolve() != Path(config.data_root).resolve()
            or Path(quick["output_root"]).resolve() != Path(config.output_root).resolve()):
        raise ValueError("同日 Quick 尚未完成或資料根目錄不符")
    completed = datetime.fromisoformat(quick["completed_at"])
    if completed.tzinfo is None or completed.astimezone(TAIPEI).date() != now.date() or completed > now:
        raise ValueError("Quick 終態時間不符")
    key = now.strftime("%Y%m%d")
    db = Path(config.db_file).resolve()
    with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as connection:
        index = connection.execute(
            "SELECT 1 FROM market_indices WHERE 指數名稱='TAIEX' AND 日期=? AND 收盤指數>0 LIMIT 1",
            (key,),
        ).fetchone()
        stocks = connection.execute(
            "SELECT COUNT(*) FROM daily_prices WHERE 日期=? AND 收盤價>0", (key,),
        ).fetchone()[0]
    if not index or not stocks:
        raise ValueError("同日指數或個股收盤行情缺件")
    return {"quick_run_id": quick.get("run_id"), "quick_status": quick["status"],
            "market_date": day, "price_rows": stocks}


def _active(config: Any, day: str):
    repo = DecisionDeskSnapshotRepository(config, read_only=True)
    return next((row for row in repo.find_by_decision_date(day) if row.snapshot_status == "active"), None)


def run(config: Any, *, confirm: bool, clock: Callable[[], datetime] = taipei_now) -> dict[str, Any]:
    now = clock()
    day = now.date().isoformat()
    receipt: dict[str, Any] = {
        "task": TASK, "decision_date": day, "checked_at": now.isoformat(),
        "research_only": True, "preopen_authority": False, "natural_authority": False,
        "writes_evidence_events": False, "saved": False,
    }
    if now.time() < time(13, 30):
        return dict(receipt, status="blocked_before_close")
    calendar = OfficialTradingCalendar(db_path=Path(config.db_file))
    is_open, reason = calendar.is_official_trading_day(now.date())
    receipt["calendar_reason"] = reason
    if is_open is False:
        return dict(receipt, status="skipped_non_trading_day")
    if is_open is not True:
        return dict(receipt, status="blocked_calendar_unknown")
    existing = _active(config, day)
    if existing:
        return dict(receipt, status="skipped_existing", snapshot_id=existing.snapshot_id)
    receipt.update(_quick_preflight(config, now))
    if not confirm:
        return dict(receipt, status="ready_preview")
    deadline = datetime.combine(now.date() + timedelta(days=1), time.min, TAIPEI) - timedelta(minutes=5)
    acquired = wait_for_scheduled_writer_reservation(
        release_root=Path(config.output_root) / "release_v4",
        timeout_seconds=120, latest_acquire_at=deadline,
    )
    receipt["reservation"] = dict(acquired.receipt)
    if acquired.reservation is None:
        return dict(receipt, status="blocked_reservation")
    try:
        captured = clock()
        if captured.date() != now.date() or captured >= deadline:
            return dict(receipt, status="blocked_day_or_cutoff")
        receipt.update(_quick_preflight(config, captured))
        existing = _active(config, day)
        if existing:
            return dict(receipt, status="skipped_existing", snapshot_id=existing.snapshot_id)
        context = EvidenceCaptureRequest(
            source="decision-desk", decision_date=captured.date(), as_of=day,
            captured_at=captured, capture_mode="scheduled_snapshot_research",
        )
        builder = build_service_backed_decision_desk_snapshot_builder(config, clock=lambda: captured)
        snapshot = builder.build_snapshot(captured.date())
        stored = build_stored_decision_desk_snapshot(
            snapshot, decision_date=day, metadata={"capture_context": context.capture_context},
        )
        if clock().date() != captured.date() or clock() >= deadline:
            return dict(receipt, status="blocked_day_or_cutoff")
        repository = DecisionDeskSnapshotRepository(config)
        result = repository.save_snapshot(stored, preserve_existing_date=True)
        if result.snapshot_id != stored.snapshot_id or result.snapshot_status != "active":
            return dict(receipt, status="skipped_existing", snapshot_id=result.snapshot_id)
        return dict(receipt, status="saved", saved=True, snapshot_id=result.snapshot_id,
                    snapshot_hash=result.snapshot_hash, quality=result.data_quality,
                    captured_at=captured.isoformat())
    finally:
        release_heavy_chain_reservation(acquired.reservation)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--confirm", action="store_true", help="只追加當日研究快照")
    args = parser.parse_args()
    config = TWStockConfig(data_root=args.data_root, output_root=args.output_root)
    try:
        receipt = run(config, confirm=args.confirm)
    except Exception as exc:
        receipt = {"task": TASK, "status": "failed", "error_type": type(exc).__name__,
                   "error": str(exc), "saved": None, "checked_at": taipei_now().isoformat(),
                   "research_only": True, "writes_evidence_events": False}
    if args.confirm:
        root = Path(config.output_root) / "scheduled" / "decision_snapshot_only"
        root.mkdir(parents=True, exist_ok=True)
        receipt["receipt_id"] = uuid4().hex
        body = json.dumps(receipt, ensure_ascii=False, indent=2)
        (root / f"{receipt['receipt_id']}.json").write_text(body, encoding="utf-8")
        temporary = root / f".latest_{receipt['receipt_id']}.tmp"
        temporary.write_text(body, encoding="utf-8")
        temporary.replace(root / "latest_status.json")
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0 if receipt["status"] in {"saved", "skipped_existing", "skipped_non_trading_day", "ready_preview"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
