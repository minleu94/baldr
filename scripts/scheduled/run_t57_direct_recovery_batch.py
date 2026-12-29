"""每日有界掃描缺少的正式季報；每批只建立一次 SQLite 備份並原子追加可驗證直接列。"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, time as clock_time, timezone
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import sys
import time
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from data_module.backup_retention import create_sqlite_retained_backup
from data_module.current_monthly_revenue_materialization import (
    current_revenue_capacity_preflight_error,
)
from data_module.fundamental_statement_backfill import (
    _insert_statement_item_records,
    plan_statement_items_backfill,
)
from decision_module.factors.statement_factor_adapters import (
    statement_item_quality_wire_value,
)
from scripts.build_mops_numeric_pit_candidate import _listing_url, parse_listing_event
from scripts.scheduled.data_freshness_probe import _expected_latest_statement_period
from scripts.scheduled.recover_statement_announcement_windows import (
    capture_t57_pdf,
    formal_scope,
)
from scripts.scheduled.recover_t57_direct_statement import (
    capture_xbrl,
    recover_direct_statement,
    validate_direct_sources,
    direct_cashflow_rows,
    direct_numbered_rows,
    STATEMENT,
    sha,
    write_json,
)

TAIPEI = ZoneInfo("Asia/Taipei")


def in_window(now: datetime) -> bool:
    return clock_time(15, 30) <= now.astimezone(TAIPEI).time() < clock_time(15, 45)


def capture_listing(run: Path, code: str, quarter: str) -> dict[str, Any]:
    import requests

    year, season = quarter.split("-Q")
    url = _listing_url(stock_code=code, roc_year=int(year) - 1911)
    attempts = []
    for index in range(3):
        item = {
            "attempt": index + 1,
            "started_at": datetime.now(timezone.utc).isoformat(),
        }
        retry = False
        try:
            with requests.get(
                url,
                headers={"User-Agent": "technical-analysis-research-readonly/1.0"},
                timeout=(10, 20),
                stream=True,
                allow_redirects=False,
            ) as response:
                path = run / f"t57-listing-attempt-{index + 1}.raw"
                length = 0
                with path.open("xb") as stream:
                    for chunk in response.iter_content(65536):
                        length += len(chunk)
                        if length > 4 * 1024 * 1024:
                            raise ValueError("T57 listing 超過上限")
                        stream.write(chunk)
                item.update(
                    http_status=response.status_code,
                    source_url=response.url,
                    path=str(path),
                    sha256=sha(path),
                    bytes=length,
                    completed_at=datetime.now(timezone.utc).isoformat(),
                )
                retry = response.status_code in {
                    429,
                    500,
                    502,
                    503,
                    504,
                    520,
                    522,
                    524,
                    525,
                }
                if response.status_code != 200 or response.url != url:
                    raise ValueError("T57 listing HTTP／URL 不符")
                try:
                    publication = parse_listing_event(
                        path.read_bytes(),
                        stock_code=code,
                        roc_year=int(year) - 1911,
                        season=int(season),
                    )
                except ValueError:
                    from bs4 import BeautifulSoup

                    soup = BeautifulSoup(
                        path.read_bytes().decode("big5"), "html.parser"
                    )
                    period_label = (
                        f"{int(year) - 1911}年第{'一二三四'[int(season) - 1]}季"
                    )
                    records = [
                        [
                            "".join(cell.get_text(" ", strip=True).split())
                            for cell in tr.find_all("td", recursive=False)
                        ]
                        for tr in soup.find_all("tr")
                    ]
                    individual = [
                        row
                        for row in records
                        if len(row) >= 11
                        and row[0] == code
                        and period_label in row[1]
                        and row[5] == "IFRSs個別財報"
                    ]
                    consolidated = [
                        row
                        for row in records
                        if len(row) >= 11
                        and row[0] == code
                        and period_label in row[1]
                        and row[5] == "IFRSs合併財報"
                    ]
                    if individual and not consolidated:
                        item.update(
                            status="individual_report_only",
                            reason="正式舊 schema 採合併報表，個別財報不得混入",
                        )
                        attempts.append(item)
                        return {
                            "status": "individual_report_only",
                            "attempts": attempts,
                        }
                    raise
                attempts.append(dict(item, status="verified"))
                return {
                    "status": "verified",
                    "path": str(path),
                    "sha256": sha(path),
                    "publication": publication,
                    "attempts": attempts,
                }
        except (
            requests.exceptions.Timeout,
            requests.exceptions.ConnectionError,
        ) as exc:
            retry = True
            item.update(status="failed", reason=str(exc))
        except (OSError, ValueError) as exc:
            item.update(status="failed", reason=str(exc))
        attempts.append(item)
        if not retry or index == 2:
            break
        time.sleep((5, 10)[index])
    return {"status": "listing_pending", "attempts": attempts}


def verify_plan_inputs(path: Path, result: dict[str, Any]):
    kind = result["statement_type"]
    raw = path / "raw"
    mapping = path / "statement-availability.csv"
    csv_file = raw / f"{result['stock_code']}_{kind}.csv"
    custody = path / "validated-source-receipts.json"
    pins = [
        (custody, result["source_custody_sha256"]),
        (Path(result["pdf_path"]), result["pdf_sha256"]),
        (Path(result["listing_path"]), result["listing_sha256"]),
        (Path(result["xbrl_path"]), result["xbrl_sha256"]),
        (mapping, result["availability_sha256"]),
        (csv_file, result["raw_csv_sha256"]),
        (path / "direct-semantic-proof.json", result["proof_sha256"]),
    ]
    if any(sha(file) != digest for file, digest in pins):
        raise ValueError("批次直接列來源或候選雜湊漂移")
    plan = plan_statement_items_backfill(
        raw_dir=raw,
        availability_file=mapping,
        source_version=result["source_version"],
        statement_types=(kind,),
    )
    if not plan.ready_for_apply or len(plan.records) != result["planned_rows"]:
        raise ValueError("批次正式直接列計畫失效")
    receipts = json.loads(custody.read_bytes())
    code, period = result["stock_code"], result["period"]
    listing = Path(result["listing_path"])
    pdf, xbrl, event, publication, available = validate_direct_sources(
        listing, receipts["pdf"], receipts["xbrl"], code, period
    )
    verified, _ = (
        direct_cashflow_rows(pdf, listing, xbrl, code, period)
        if kind == STATEMENT
        else direct_numbered_rows(pdf, listing, xbrl, code, period, kind)
    )
    exact_rows = {
        (row["item_code"], Decimal(row["value_twd"]), row["item_name"])
        for row in verified
    }
    for record in plan.records:
        if (
            (record.item_code, record.value, record.item_name) not in exact_rows
            or record.stock_code != code
            or record.period != period
            or record.available_date.isoformat() != available
            or record.announced_date != publication.astimezone(TAIPEI).date()
        ):
            raise ValueError("正式候選逐列原件／公告重新驗證失敗")
    quality = tuple(
        statement_item_quality_wire_value(record) for record in plan.records
    )
    if set(quality) != {"observed"}:
        raise ValueError("正式直接列品質不符")
    return plan, quality


def apply_batch(
    run: Path,
    db: Path,
    prepared: list[tuple[Path, dict[str, Any]]],
    backup_root: Path | None = None,
) -> dict[str, Any]:
    if not prepared:
        return {"status": "nothing_qualified", "inserted": 0}
    plans = [
        (path, result, *verify_plan_inputs(path, result)) for path, result in prepared
    ]
    manifest = [{"path": str(path), "plan": result} for path, result, _, _ in plans]
    write_json(run / "batch-plan.json", manifest)
    capacity = current_revenue_capacity_preflight_error(db, run)
    if capacity:
        return {"status": "capacity_blocked", "reason": capacity, "inserted": 0}
    backup = create_sqlite_retained_backup(
        db, backup_root or run / "backup", label="verified_t57_direct_statements"
    )
    if backup is None:
        raise ValueError("正式批次備份失敗")
    write_json(
        run / "backup-receipt.json",
        {"backup": str(backup), "batch_plan_sha256": sha(run / "batch-plan.json")},
    )
    applied = []
    skipped = []
    with sqlite3.connect(db) as conn:
        conn.execute("BEGIN IMMEDIATE")
        for _path, result, plan, quality in plans:
            code, quarter, kind = (
                result["stock_code"],
                result["period"],
                result["statement_type"],
            )
            existing = conn.execute(
                "SELECT item_code,value,source_version FROM fundamental_statement_items "
                "WHERE stock_code=? AND period=? AND statement_type=?",
                (code, quarter, kind),
            ).fetchall()
            planned_keys = {record.item_code for record in plan.records}
            proof = json.loads((_path / "direct-semantic-proof.json").read_bytes())
            verified = {
                row["item_code"]: Decimal(row["value_twd"]) for row in proof["rows"]
            }
            prefix = f"mops-t57-ai1-{code}-{quarter.lower()}-direct-"
            if any(
                item in planned_keys
                or not version.startswith(prefix)
                or (item in verified and Decimal(str(value)) != verified[item])
                for item, value, version in existing
            ):
                skipped.append(
                    {
                        "stock_code": code,
                        "period": quarter,
                        "statement_type": kind,
                        "reason": "concurrent_or_conflicting_statement",
                    }
                )
                continue
            inserted = _insert_statement_item_records(conn, plan.records, quality)
            for record in plan.records:
                value = conn.execute(
                    "SELECT value,available_date,announced_date,quality FROM fundamental_statement_items WHERE stock_code=? AND statement_type=? AND period=? AND item_code=? AND source_version=?",
                    (code, kind, quarter, record.item_code, record.source_version),
                ).fetchone()
                if value is None or (Decimal(str(value[0])), *value[1:]) != (
                    record.value,
                    record.available_date.isoformat(),
                    record.announced_date.isoformat(),
                    "observed",
                ):
                    raise ValueError("正式直接列批次對帳失敗")
            applied.append(
                dict(result, status="direct_rows_recovered", inserted=inserted)
            )
        conn.commit()
    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        applied_keys = {
            (row["stock_code"], row["period"], row["statement_type"]) for row in applied
        }
        for _path, result, plan, _quality in plans:
            if (
                result["stock_code"],
                result["period"],
                result["statement_type"],
            ) not in applied_keys:
                continue
            for record in plan.records:
                value = conn.execute(
                    "SELECT value,available_date,announced_date,quality FROM fundamental_statement_items WHERE stock_code=? AND statement_type=? AND period=? AND item_code=? AND source_version=?",
                    (
                        record.stock_code,
                        record.statement_type,
                        record.period,
                        record.item_code,
                        record.source_version,
                    ),
                ).fetchone()
                if value is None or (Decimal(str(value[0])), *value[1:]) != (
                    record.value,
                    record.available_date.isoformat(),
                    record.announced_date.isoformat(),
                    "observed",
                ):
                    raise ValueError("正式直接列批次提交後對帳失敗")
    return {
        "status": "batch_verified",
        "backup": str(backup),
        "inserted": sum(row["inserted"] for row in applied),
        "applied": applied,
        "skipped": skipped,
        "readback_verified": True,
    }


def reconcile_interrupted(root: Path, db: Path) -> list[dict[str, Any]]:
    """程序在 commit 後中斷時，逐筆讀回原批次，另建恢復證據而不是再插入。"""
    reconciled = []
    for plan_path in sorted(root.glob("*/batch-plan.json")):
        run = plan_path.parent
        review = run / "interrupted-readback.json"
        if (run / "terminal.json").exists() or review.exists():
            continue
        entries = json.loads(plan_path.read_bytes())
        outcomes = []
        with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
            for entry in entries:
                result = entry["plan"]
                plan, _quality = verify_plan_inputs(Path(entry["path"]), result)
                seen = 0
                for record in plan.records:
                    value = conn.execute(
                        "SELECT value,available_date,announced_date,quality FROM fundamental_statement_items WHERE stock_code=? AND period=? AND statement_type=? AND item_code=? AND source_version=?",
                        (
                            record.stock_code,
                            record.period,
                            record.statement_type,
                            record.item_code,
                            record.source_version,
                        ),
                    ).fetchone()
                    if value is None:
                        continue
                    if (Decimal(str(value[0])), *value[1:]) != (
                        record.value,
                        record.available_date.isoformat(),
                        record.announced_date.isoformat(),
                        "observed",
                    ):
                        raise ValueError("中斷批次正式列與來源 proof 不符")
                    seen += 1
                if seen not in {0, len(plan.records)}:
                    raise ValueError("中斷批次存在不完整正式報表交易")
                outcomes.append(
                    {
                        "stock_code": result["stock_code"],
                        "period": result["period"],
                        "statement_type": result["statement_type"],
                        "committed_rows": seen,
                        "planned_rows": len(plan.records),
                    }
                )
        payload = {
            "status": "verified",
            "batch_plan_sha256": sha(plan_path),
            "outcomes": outcomes,
            "verified_at": datetime.now(timezone.utc).isoformat(),
        }
        write_json(review, payload)
        reconciled.append({"receipt": str(review), "sha256": sha(review)})
    return reconciled


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--max-issuers", type=int, default=32, choices=range(1, 33))
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm", choices=["append-verified-missing-fundamentals"])
    parser.add_argument("--scheduled-window", action="store_true")
    parser.add_argument(
        "--retain-new-backups",
        action="store_true",
        help="僅專用新備份目錄依既有五日期政策保留",
    )
    args = parser.parse_args(argv)
    if args.apply and args.confirm != "append-verified-missing-fundamentals":
        parser.error("正式追加需核准 token")
    now = datetime.now(timezone.utc)
    db = args.data_root / "sqlite/twstock.db"
    root = args.output_root / "scheduled/statement_direct_recovery"
    run = root / (now.strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8])
    run.mkdir(parents=True, exist_ok=False)
    if args.scheduled_window and not in_window(now):
        write_json(
            run / "terminal.json",
            {"status": "deferred_outside_safe_window", "started_at": now.isoformat()},
        )
        return 0
    reconciled = reconcile_interrupted(root, db) if args.apply else []
    quarter = _expected_latest_statement_period(now.astimezone(TAIPEI).date())
    scope = formal_scope(db, quarter)
    missing = defaultdict(set)
    missing_keys = scope["missing_formal_keys"]
    partial_keys = scope["partial_direct_keys"]
    for market, code, kind in missing_keys + partial_keys:
        missing[(market, code)].add(kind)
    attempted = {}
    for old in sorted(root.glob("*/terminal.json")):
        try:
            receipt = json.loads(old.read_bytes())
            if receipt.get("period") != quarter:
                continue
            for row in receipt.get("issuers", []):
                attempted[(row["market"], row["stock_code"])] = receipt["completed_at"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
    missing_issuers = {(market, code) for market, code, _kind in missing_keys}
    queue = sorted(
        missing,
        key=lambda key: (
            attempted.get(key, ""),
            key not in missing_issuers,
            -len(missing[key]),
            key,
        ),
    )
    prepared = []
    issuers = []
    deadline = time.monotonic() + 2100
    for number, (market, code) in enumerate(queue[: args.max_issuers]):
        if time.monotonic() + 180 >= deadline:
            break
        if number:
            time.sleep(5)
        issuer = run / f"{market}-{code}"
        issuer.mkdir()
        result = {
            "market": market,
            "stock_code": code,
            "period": quarter,
            "requested_statements": sorted(missing[(market, code)]),
        }
        try:
            listing = capture_listing(issuer, code, quarter)
            write_json(issuer / "listing-receipt.json", listing)
            result["listing_status"] = listing["status"]
            if listing["status"] != "verified":
                raise ValueError("T57 清冊未取得")
            time.sleep(2)
            pdf = capture_t57_pdf(issuer, Path(listing["path"]), code, quarter)
            write_json(issuer / "pdf-receipt.json", pdf)
            result["pdf_status"] = pdf["status"]
            if pdf["status"] != "verified":
                raise ValueError("T57 PDF 未取得或版本未驗")
            time.sleep(2)
            xbrl = capture_xbrl(issuer, code, quarter)
            write_json(issuer / "xbrl-receipt.json", xbrl)
            result["xbrl_status"] = xbrl["status"]
            if xbrl["status"] != "verified":
                raise ValueError("官方 XBRL 未驗")
            outcomes = []
            for kind in sorted(missing[(market, code)]):
                target = issuer / kind
                target.mkdir()
                try:
                    attempt = recover_direct_statement(
                        run=target,
                        db=db,
                        listing=Path(listing["path"]),
                        pdf_receipt=pdf,
                        xbrl_receipt=xbrl,
                        code=code,
                        quarter=quarter,
                        statement_type=kind,
                        apply=False,
                    )
                except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
                    attempt = {
                        "statement_type": kind,
                        "status": "direct_semantic_binding_pending",
                        "reason": str(exc),
                    }
                write_json(target / "preview.json", attempt)
                outcomes.append(attempt)
                if attempt["status"] == "direct_preview":
                    prepared.append((target, attempt))
            result.update(status="source_verified", statement_outcomes=outcomes)
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
            result.update(status="pending", reason=str(exc))
        write_json(issuer / "result.json", result)
        issuers.append(result)
    applied = (
        apply_batch(
            run, db, prepared, root / "backups" if args.retain_new_backups else None
        )
        if args.apply
        else {"status": "preview", "inserted": 0, "qualified": len(prepared)}
    )
    source_failures = sum(issuer["status"] == "pending" for issuer in issuers)
    status = "progress_pending" if queue else "completed_observed_scope"
    if applied["status"] not in {"batch_verified", "nothing_qualified", "preview"} or (
        source_failures == len(issuers) and source_failures > 0
    ):
        status = "pending"
    receipt = {
        "schema_version": "scheduled-t57-direct-recovery.v1",
        "period": quarter,
        "started_at": now.isoformat(),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "initial_missing_issuers": len(missing_issuers),
        "initial_pending_issuers": len(queue),
        "partial_direct_keys": len(partial_keys),
        "attempted_issuers": len(issuers),
        "source_failures": source_failures,
        "issuers": issuers,
        "apply": applied,
        "interrupted_reviews": reconciled,
        "status": status,
        "formal_scope_complete": False,
    }
    write_json(run / "terminal.json", receipt)
    print(
        json.dumps(
            {
                "receipt": str(run / "terminal.json"),
                "period": quarter,
                "initial_missing_issuers": len(queue),
                "attempted_issuers": len(issuers),
                "inserted": applied["inserted"],
                "status": receipt["status"],
            },
            ensure_ascii=True,
        )
    )
    return 2 if receipt["status"] == "pending" else 0


if __name__ == "__main__":
    raise SystemExit(main())
