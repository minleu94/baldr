"""每日補齊已到期月營收：官方數值、F22 原件、備份與正式讀回。"""

from __future__ import annotations

import argparse
from collections import defaultdict
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import time
from uuid import uuid4
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from data_module.current_monthly_revenue_materialization import (
    CurrentRevenuePlan,
    apply_current_revenue,
    current_revenue_capacity_preflight_error,
    plan_current_revenue,
)
from data_module.fundamental_data import legacy_monthly_revenue_quality_value
from data_module.monthly_revenue_backfill import (
    _compose_snapshot_source_version,
    _snapshot_session_available_date,
)
from data_module.monthly_revenue_recovery import (
    MonthlyRevenueRecoveryPlan,
    apply_monthly_revenue_recovery,
    plan_monthly_revenue_recovery,
)
from data_module.monthly_revenue_snapshot_selection import (
    _scheduled_capture_is_complete,
    expected_latest_monthly_revenue_period,
)
from scripts.capture_mops_monthly_revenue_candidate import capture_candidate
from scripts.harvest_mops_monthly_revenue_events import (
    EVENT_HEADERS,
    _build_event_rows,
    fetch_ezsearch_window,
    generate_windows,
)

TAIPEI = ZoneInfo("Asia/Taipei")
MARKETS = {"twse": "sii", "tpex": "otc"}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write_json(path: Path, payload: object) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)


def previous_period(period: str) -> str:
    return (date.fromisoformat(period + "-01") - timedelta(days=1)).strftime("%Y-%m")


def pending_periods(db: Path, expected: str) -> list[str]:
    """跨月停機不能略過整期缺洞；每次最多三期，下一自然日自動續接。"""
    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        present = {
            str(row[0])
            for row in conn.execute(
                "SELECT DISTINCT period FROM fundamental_monthly_revenues WHERE period<=?",
                (expected,),
            )
        }
    if not present:
        return [
            expected,
            previous_period(expected),
            previous_period(previous_period(expected)),
        ]
    periods = [expected]
    period = previous_period(expected)
    # 向前找最近十二期整期缺漏，最多兩個舊期在本次處理。既有長期歷史治理不隨本次改寫。
    absent = []
    earliest = min(present)
    for _ in range(12):
        if period >= earliest and period not in present:
            absent.append(period)
        period = previous_period(period)
    for period in [
        *reversed(absent),
        previous_period(expected),
        previous_period(previous_period(expected)),
    ]:
        if period not in periods:
            periods.append(period)
        if len(periods) == 3:
            break
    return periods


def period_end(period: str) -> date:
    first = date.fromisoformat(period + "-01")
    return (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(
        days=1
    )


def latest_snapshot(output: Path, period: str) -> Path | None:
    captures = output / "monthly_revenue_mops_snapshots" / "captures"
    paths = sorted(
        captures.glob(f"run_*/mops_monthly_revenue_snapshot_{period}_{period}_*.csv"),
        reverse=True,
    )
    for path in paths:
        if (
            path.parent / "scheduled_capture.json"
        ).is_file() and _scheduled_capture_is_complete(path):
            return path
    return None


def existing_codes(db: Path, period: str) -> set[str]:
    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        return {
            str(row[0])
            for row in conn.execute(
                "SELECT DISTINCT stock_code FROM fundamental_monthly_revenues WHERE period=?",
                (period,),
            )
        }


def verify_snapshot(path: Path) -> list[dict[str, str]]:
    receipt = json.loads((path.parent / "capture_receipt.json").read_bytes())
    if (
        not _scheduled_capture_is_complete(path)
        or sha(path) != receipt["candidate_csv_sha256"]
    ):
        raise ValueError("月營收候選完成標記或雜湊不符")
    custody = plan_current_revenue(path).custody
    for pin in custody["raw_artifacts"]:
        if pin["sha256"] != receipt["raw_sources"][pin["market"]]["sha256"]:
            raise ValueError("月營收原件與收據雜湊不符")
    rows = read_csv(path)
    if len({r["stock_code"] for r in rows}) != len(rows):
        raise ValueError("月營收雙市場公司代碼重複")
    return rows


def f22_windows(period: str, until: date) -> list[tuple[date, date]]:
    start = date.fromisoformat(period + "-01")
    next_month = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    windows = []
    while next_month <= until:
        windows.extend(
            generate_windows(next_month.year, next_month.month, next_month.month, until)
        )
        next_month = (next_month.replace(day=28) + timedelta(days=4)).replace(day=1)
    return windows


def get_events(
    run: Path, missing: list[dict[str, str]], period: str, until: date
) -> tuple[list[dict[str, str]], list[dict[str, object]]]:
    """市場大量缺漏走有界日期窗，零星缺漏查指定公司；保留每次請求的原件。"""
    queries = []
    windows = f22_windows(period, until)
    if not windows:
        return [], []
    if len(missing) <= 5:
        queries = [
            (MARKETS[r["market"]], windows[0][0], until, r["stock_code"])
            for r in missing
        ]
    else:
        queries = [
            (market, start, end, None)
            for market in MARKETS.values()
            for start, end in windows
        ]
    events: list[dict[str, str]] = []
    attempts: list[dict[str, object]] = []
    raw_root = run / "raw"
    raw_root.mkdir(exist_ok=False)
    for index, (market, start, end, company) in enumerate(queries):
        for attempt in range(1, 3):
            if attempts:
                time.sleep(10)
            item: dict[str, object] = {
                "query": index,
                "market": market,
                "start": str(start),
                "end": str(end),
                "company": company,
                "attempt": attempt,
            }
            raw = raw_root / f"f22-{index:03d}-{attempt}.json"

            def save_response(status: int, body: bytes) -> None:
                with raw.open("xb") as stream:
                    stream.write(body)
                item.update(
                    http_status=status,
                    raw_file=f"raw/{raw.name}",
                    sha256=sha(raw),
                    fetched_at=datetime.now(timezone.utc).isoformat(),
                )

            try:
                status, body, data = fetch_ezsearch_window(
                    market,
                    start,
                    end,
                    timeout=25,
                    company_id=company,
                    raw_callback=save_response,
                )
                if not raw.exists():
                    save_response(status, body)
                digest = sha(raw)
                if status in {403, 429}:
                    item["status"] = "rate_limited"
                    attempts.append(item)
                    return [], attempts
                if status != 200:
                    raise OSError(f"HTTP {status}")
                if len(data["data"]) >= 1000:
                    raise ValueError("F22 日期窗可能達到官方列數上限")
                label = {"sii": "上市", "otc": "上櫃"}[market]
                scoped = [row for row in data["data"] if row.get("TYPEK") == label]
                parsed, _ = _build_event_rows(
                    scoped, market, raw.name, "sha256:" + digest
                )
                events.extend(dict(zip(EVENT_HEADERS, row)) for row in parsed)
                item.update(
                    status="verified",
                    row_count=len(parsed),
                    market_mismatch_count=len(data["data"]) - len(scoped),
                )
                attempts.append(item)
                break
            except Exception as exc:
                item.update(
                    status="failed", error_type=type(exc).__name__, reason=str(exc)
                )
                attempts.append(item)
    completed = {item["query"] for item in attempts if item["status"] == "verified"}
    incomplete = {
        (market, company)
        for index, (market, _start, _end, company) in enumerate(queries)
        if index not in completed
    }
    # 未取得完整的公告日期窗可能隱藏更正事件，該市場或公司不能放行。
    return [
        e
        for e in events
        if (e["market"], None) not in incomplete
        and (e["market"], e["stock_code"]) not in incomplete
    ], attempts


def build_mapping(
    rows: list[dict[str, str]], events: list[dict[str, str]], version: str
) -> list[dict[str, str]]:
    indexed: dict[tuple[str, str, str], list[dict[str, str]]] = defaultdict(list)
    for event in events:
        if event["announcement_item"] == "F22":
            indexed[(event["market"], event["stock_code"], event["period"])].append(
                event
            )
    mapped = []
    for row in rows:
        captured = datetime.fromisoformat(row["fetched_at"].replace("Z", "+00:00"))
        if captured.tzinfo is None:
            raise ValueError("數值原件沒有時區")
        market = MARKETS[row["market"]]
        matches = []
        for event in indexed[(market, row["stock_code"], row["period"])]:
            timestamp = event["announced_at"]
            if timestamp:
                instant = datetime.fromisoformat(timestamp)
                if instant.tzinfo is not None and instant <= captured:
                    matches.append(event)
            elif (
                date.fromisoformat(event["announced_date"])
                < captured.astimezone(TAIPEI).date()
            ):
                matches.append(event)
        if not matches:
            continue
        latest_day = max(e["announced_date"] for e in matches)
        same_day = [e for e in matches if e["announced_date"] == latest_day]
        if len(same_day) > 1 and any(not e["announced_at"] for e in same_day):
            continue
        latest = max(e["announced_date"] + " " + e["announced_at"] for e in matches)
        choices = [
            e
            for e in matches
            if e["announced_date"] + " " + e["announced_at"] == latest
        ]
        # 相同時點相異公告或缺時間的多個版本不能任意挑選。
        if (
            len({(e["subject"], e["detail_url"], e["raw_sha256"]) for e in choices})
            != 1
        ):
            continue
        event = choices[0]
        available = _snapshot_session_available_date(row["fetched_at"]).isoformat()
        mapped.append(
            {
                "stock_code": row["stock_code"],
                "period": row["period"],
                "as_of_date": period_end(row["period"]).isoformat(),
                "announced_date": event["announced_date"],
                "available_date": available,
                "source": "mops.monthly_revenue_announcement",
                "source_version": f"mops-ezsearch-f22-{market}-{row['stock_code']}-{row['period']}",
                "announced_at": event["announced_at"],
                "target_source_version": _compose_snapshot_source_version(
                    version, row["source_version"]
                ),
                "availability_contract_version": "formal-availability.v2",
                "evidence_class": "official_announcement",
                "source_hash": event["raw_sha256"].removeprefix("sha256:"),
                "revision": "1",
                "parent_revision": "",
            }
        )
    return mapped


def scoped_files(
    run: Path, snapshot: Path, rows: list[dict[str, str]], mapped: list[dict[str, str]]
) -> tuple[Path, Path, Path | None]:
    keys = {f"{r['stock_code']}|{r['period']}" for r in rows}
    accepted = {f"{r['stock_code']}|{r['period']}" for r in mapped}
    excluded = sorted(keys - accepted)
    mapping, subset, scope = (
        run / "mapping.csv",
        run / "accepted.csv",
        run / "scope.json",
    )
    write_csv(mapping, mapped)
    if not excluded:
        return mapping, snapshot, None
    write_csv(
        subset, [r for r in rows if f"{r['stock_code']}|{r['period']}" in accepted]
    )

    def key_digest(items: set[str] | list[str]) -> str:
        return hashlib.sha256("\n".join(sorted(items)).encode()).hexdigest()

    write_json(
        scope,
        dict(
            candidate_file=str(snapshot.resolve()),
            candidate_rows=len(keys),
            mapping_rows=len(accepted),
            accepted_rows=len(accepted),
            excluded_rows=len(excluded),
            excluded_keys=excluded,
            candidate_file_sha256=sha(snapshot),
            accepted_file_sha256=sha(subset),
            candidate_key_sha256=key_digest(keys),
            accepted_key_sha256=key_digest(accepted),
            excluded_key_sha256=key_digest(excluded),
        ),
    )
    return mapping, subset, scope


def verify_written(db: Path, target: Path, plan: MonthlyRevenueRecoveryPlan) -> None:
    if sha(target) != plan.availability_plan.merged_sha256:
        raise ValueError("正式 availability mapping 讀回不符")
    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        for record in plan.backfill_plan.records:
            actual = conn.execute(
                "SELECT as_of_date,announced_date,available_date,revenue,source,quality FROM fundamental_monthly_revenues WHERE stock_code=? AND period=? AND source_version=?",
                (record.stock_code, record.period, record.source_version),
            ).fetchone()
            expected = (
                record.as_of_date.isoformat(),
                record.announced_date.isoformat() if record.announced_date else None,
                record.available_date.isoformat(),
                record.revenue,
                record.source,
                legacy_monthly_revenue_quality_value(record),
            )
            if (
                actual is None
                or (*actual[:3], Decimal(str(actual[3])), *actual[4:]) != expected
            ):
                raise ValueError(
                    f"正式月營收讀回不符：{record.stock_code}/{record.period}"
                )


def resume_interrupted(root: Path, db: Path, target: Path) -> list[dict[str, object]]:
    """未完成跨檔交易優先使用原 operation identity 恢復，不建立衝突的新映射。"""
    results = []
    for journal in sorted(root.glob("*/*/apply.json.journal.json")):
        payload = json.loads(journal.read_bytes())
        if payload.get("state") not in {
            "prepared",
            "mapping_applied",
            "mapping_already_applied",
            "db_committed",
            "db_committed_needs_review",
            "db_committed_evidence_pending",
        }:
            continue
        identity = payload["operation_identity"]
        evidence = Path(identity["evidence_path"])
        if (
            Path(identity["db_path"]).resolve() != db.resolve()
            or Path(identity["target_mapping_path"]).resolve() != target.resolve()
        ):
            raise ValueError("未完成月營收交易的正式路徑不符")

        def pinned(name: str) -> Path | None:
            item = identity[name]
            if item is None:
                return None
            path = Path(item["path"])
            if sha(path) != item["sha256"]:
                raise ValueError(f"未完成月營收交易輸入改動：{name}")
            return path

        mapping, snapshot, scope = (
            pinned("candidate_mapping"),
            pinned("snapshot"),
            pinned("scope_manifest"),
        )
        if mapping is None or snapshot is None:
            raise ValueError("未完成月營收交易缺少原始候選")
        if evidence.exists():
            review = journal.with_name("interrupted-readback.json")
            if not review.exists():
                plan = plan_monthly_revenue_recovery(
                    candidate_mapping_file=mapping,
                    snapshot_file=snapshot,
                    scope_manifest_file=scope,
                    target_mapping_file=target,
                    source_version=identity["source_version"],
                )
                verify_written(db, target, plan)
                write_json(
                    review,
                    {
                        "status": "verified",
                        "journal_sha256": sha(journal),
                        "evidence_sha256": sha(evidence),
                    },
                )
            receipt = json.loads(review.read_bytes())
            if receipt != {
                "status": "verified",
                "journal_sha256": sha(journal),
                "evidence_sha256": sha(evidence),
            }:
                raise ValueError("中斷月營收收據綁定不符")
            results.append(
                {"journal": str(journal), "status": "existing_evidence_verified"}
            )
            continue
        applied = apply_monthly_revenue_recovery(
            candidate_mapping_file=mapping,
            snapshot_file=snapshot,
            scope_manifest_file=scope,
            target_mapping_file=target,
            db_file=db,
            backup_dir=Path(identity["backup_dir"]),
            evidence_file=evidence,
            journal_file=journal,
            source_version=identity["source_version"],
        )
        if not applied.applied:
            raise ValueError(f"月營收未完成交易恢復失敗：{applied.error}")
        verify_written(db, target, applied.plan)
        results.append({"journal": str(journal), "status": "resumed_and_verified"})
    return results


def recover_current_month(
    run: Path, snapshot: Path, db: Path, *, apply: bool
) -> dict[str, object]:
    """現況觀測缺漏獨立補齊，保留當次來源的 capture clock，不授予 PIT。"""
    plan = plan_current_revenue(snapshot)
    periods = sorted({r["period"] for r in plan.records})
    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='fundamental_current_observations'"
        ).fetchone()
        known = (
            set(
                conn.execute(
                    "SELECT market,stock_code,item_code,period FROM fundamental_current_observations WHERE kind='monthly_revenue' AND period IN ("
                    + ",".join("?" for _ in periods)
                    + ")",
                    periods,
                )
            )
            if table
            else set()
        )
    missing = [
        r
        for r in plan.records
        if (r["market"], r["stock_code"], r["item_code"], r["period"]) not in known
    ]
    if not missing:
        return {"status": "already_complete", "missing": 0}
    if not apply:
        return {"status": "preview", "missing": len(missing)}
    capacity = current_revenue_capacity_preflight_error(db, run)
    if capacity:
        return {
            "status": "capacity_blocked",
            "reason": capacity,
            "missing": len(missing),
        }
    bounded = CurrentRevenuePlan(
        missing,
        dict(
            plan.custody,
            normalized_record_count=len(missing),
            full_snapshot_record_count=len(plan.records),
            missing_only=True,
        ),
    )
    result = apply_current_revenue(
        bounded,
        db_file=db,
        backup_dir=run / "current-backup",
        receipt_dir=run / "current-receipts",
    )
    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        for row in missing:
            actual = conn.execute(
                "SELECT value,unit,source_available_at FROM fundamental_current_observations WHERE market=? AND stock_code=? AND kind=? AND period=? AND item_code=? AND source_version=?",
                (
                    row["market"],
                    row["stock_code"],
                    row["kind"],
                    row["period"],
                    row["item_code"],
                    row["source_version"],
                ),
            ).fetchone()
            if actual != (
                row["value"],
                row["unit"],
                row.get("source_available_at") or None,
            ):
                raise ValueError(
                    f"現況月營收逐列讀回不符：{row['stock_code']}/{row['item_code']}"
                )
    return {
        "status": "recovered",
        "inserted": result["inserted_count"],
        "receipt": result["receipt_file"],
        "readback_verified": True,
    }


def recover_period(
    *,
    run: Path,
    output: Path,
    db: Path,
    target: Path,
    period: str,
    today: date,
    apply: bool,
) -> dict[str, object]:
    snapshot = latest_snapshot(output, period)
    if snapshot is None:
        captured = capture_candidate(output, period=period)
        if captured["status"] != "captured":
            return {"period": period, "status": "capture_pending", "capture": captured}
        snapshot = Path(str(captured["candidate_csv"]))
    previous = {}
    prior_paths = sorted(
        run.parent.parent.glob(f"*/{period}/result.json"), reverse=True
    )
    if prior_paths:
        previous = json.loads(prior_paths[0].read_bytes())
    rows = verify_snapshot(snapshot)
    existing = existing_codes(db, period)
    missing = [r for r in rows if r["stock_code"] not in existing]
    unresolved = set(previous.get("remaining", [])) - existing
    # 快照可能在公司下市後不再列該公司；原本缺口不能因分母縮小消失。
    missing_codes = {r["stock_code"] for r in missing} | unresolved
    if missing_codes and previous.get("snapshot_sha256") == sha(snapshot):
        last = (
            datetime.fromisoformat(previous["checked_at"])
            if previous.get("checked_at")
            else None
        )
        if last and datetime.now(timezone.utc) - last < timedelta(days=1):
            return dict(
                previous,
                status="retry_deferred",
                next_retry_not_before=(last + timedelta(days=1)).isoformat(),
            )
    capture_day = max(
        datetime.fromisoformat(r["fetched_at"].replace("Z", "+00:00"))
        .astimezone(TAIPEI)
        .date()
        for r in rows
    )
    if missing and (today - capture_day).days >= 7:
        refreshed = capture_candidate(output, period=period)
        if refreshed["status"] == "captured":
            snapshot = Path(str(refreshed["candidate_csv"]))
            rows = verify_snapshot(snapshot)
            missing = [r for r in rows if r["stock_code"] not in existing]
        else:
            return {
                "period": period,
                "status": "capture_pending",
                "capture": refreshed,
                "remaining": sorted(missing_codes),
            }
    result: dict[str, object] = {
        "period": period,
        "snapshot": str(snapshot),
        "snapshot_sha256": sha(snapshot),
        "official_rows": len(rows),
        "initial_missing": len(missing),
    }
    if period == expected_latest_monthly_revenue_period(today):
        result["current_monthly"] = recover_current_month(
            run, snapshot, db, apply=apply
        )
    if not missing:
        return dict(
            result,
            status="snapshot_issuer_missing" if missing_codes else "already_complete",
            remaining=sorted(missing_codes),
        )
    end = max(
        datetime.fromisoformat(r["fetched_at"].replace("Z", "+00:00"))
        .astimezone(TAIPEI)
        .date()
        for r in missing
    )
    events, attempts = get_events(run, missing, period, min(end, today))
    write_json(run / "f22-attempts.json", attempts)
    if any(item.get("status") == "rate_limited" for item in attempts):
        return dict(result, status="rate_limited", remaining=sorted(missing_codes))
    version = f"mops-static-snapshot-monthly-revenue-{end.isoformat()}"
    mapped = build_mapping(missing, events, version)
    remaining = sorted(
        (missing_codes | {r["stock_code"] for r in missing})
        - {r["stock_code"] for r in mapped}
    )
    result.update(remaining=remaining, mapped=len(mapped))
    if not mapped:
        return dict(result, status="announcement_pending")
    mapping, subset, scope = scoped_files(run, snapshot, rows, mapped)
    plan = plan_monthly_revenue_recovery(
        candidate_mapping_file=mapping,
        snapshot_file=subset,
        scope_manifest_file=scope,
        target_mapping_file=target,
        source_version=version,
    )
    result["plan"] = plan.to_payload()
    if not plan.formal_apply_eligible:
        return dict(result, status="plan_blocked")
    if not apply:
        return dict(result, status="preview")
    if existing_codes(db, period) != existing:
        return dict(result, status="concurrent_change_retry")
    capacity = current_revenue_capacity_preflight_error(db, run)
    if capacity:
        return dict(result, status="capacity_blocked", reason=capacity)
    applied = apply_monthly_revenue_recovery(
        candidate_mapping_file=mapping,
        snapshot_file=subset,
        scope_manifest_file=scope,
        target_mapping_file=target,
        db_file=db,
        backup_dir=run / "backup",
        evidence_file=run / "apply.json",
        source_version=version,
    )
    if not applied.applied:
        return dict(result, status="apply_failed", error=applied.error)
    verify_written(db, target, applied.plan)
    return dict(
        result,
        status="partial_recovered" if remaining else "recovered",
        inserted=len(mapped),
        readback_verified=True,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm", choices=["append-verified-missing-fundamentals"])
    args = parser.parse_args(argv)
    if args.apply and args.confirm != "append-verified-missing-fundamentals":
        parser.error("正式補回需要確認 token")
    db, target = (
        args.data_root / "sqlite/twstock.db",
        args.data_root / "meta_data/monthly_revenue_availability.csv",
    )
    today = datetime.now(TAIPEI).date()
    expected = expected_latest_monthly_revenue_period(today)
    root = args.output_root / "scheduled/fundamental_recovery"
    run = root / (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    )
    run.mkdir(parents=True, exist_ok=False)
    results = []
    if args.apply:
        try:
            resumed = resume_interrupted(root, db, target)
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
            write_json(
                run / "terminal.json",
                {"status": "recovery_journal_blocked", "error": str(exc)},
            )
            return 2
    else:
        resumed = []
    # 最新期別優先，其次前兩期，每日持續嘗試未完成工作；避免單次無界追溯。
    for period in pending_periods(db, expected):
        period_run = run / period
        period_run.mkdir()
        try:
            result = recover_period(
                run=period_run,
                output=args.output_root,
                db=db,
                target=target,
                period=period,
                today=today,
                apply=args.apply,
            )
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
            result = {
                "period": period,
                "status": "failed",
                "error_type": type(exc).__name__,
                "reason": str(exc),
            }
        result.setdefault("checked_at", datetime.now(timezone.utc).isoformat())
        results.append(result)
        write_json(period_run / "result.json", result)
        if result["status"] == "rate_limited":
            break
    write_json(
        run / "terminal.json",
        {
            "schema_version": "scheduled-fundamental-recovery.v1",
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "expected_period": expected,
            "apply_authorized": args.apply,
            "resumed": resumed,
            "results": results,
        },
    )
    print(
        json.dumps(
            {"receipt": str(run / "terminal.json"), "results": results},
            ensure_ascii=True,
        )
    )
    return (
        0
        if all(
            r["status"] in {"already_complete", "recovered", "preview"} for r in results
        )
        else 2
    )


if __name__ == "__main__":
    raise SystemExit(main())
