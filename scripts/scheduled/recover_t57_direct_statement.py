"""T57 官方直接列恢復；只寫入已驗證來源及缺失自然鍵。"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from data_module.backup_retention import create_sqlite_retained_backup
from data_module.current_monthly_revenue_materialization import (
    current_revenue_capacity_preflight_error,
)
from data_module.fundamental_statement_backfill import (
    plan_statement_items_backfill,
    _insert_statement_item_records,
)
from decision_module.factors.statement_factor_adapters import (
    statement_item_quality_wire_value,
)
from scripts.build_mops_numeric_pit_candidate import parse_listing_event
from scripts.scheduled.t57_direct_statement_evidence import (
    TAIPEI,
    STATEMENT,
    capture_xbrl,
    direct_cashflow_rows,
    direct_numbered_rows,
    sha,
    write_csv,
    write_json,
    numeric_cell as numeric_cell,
    normalize_header_dates as normalize_header_dates,
    xbrl_period_facts as xbrl_period_facts,
    extract_pdf_text as extract_pdf_text,
)


def validate_direct_sources(listing, pdf_receipt, xbrl_receipt, code, quarter):
    if pdf_receipt["status"] != "verified" or xbrl_receipt["status"] != "verified":
        raise ValueError("T57／XBRL 來源未驗證")
    pdf = Path(pdf_receipt["pdf_path"])
    xbrl = Path(xbrl_receipt["path"])
    if (
        sha(pdf) != pdf_receipt["pdf_sha256"]
        or sha(listing) != pdf_receipt["listing_sha256"]
        or sha(xbrl) != xbrl_receipt["sha256"]
    ):
        raise ValueError("T57／XBRL 原件雜湊漂移")
    year, season = quarter.split("-Q")
    event = parse_listing_event(
        listing.read_bytes(),
        stock_code=code,
        roc_year=int(year) - 1911,
        season=int(season),
    )
    if event != pdf_receipt["listing_event"]:
        raise ValueError("T57 清冊事件與 PDF 收據不符")
    last_pdf = pdf_receipt["attempts"][-1]
    form = Path(last_pdf["form_raw_file"])
    if (
        last_pdf.get("status") != "verified"
        or last_pdf.get("form_http_status") != 200
        or sha(form) != last_pdf["form_sha256"]
    ):
        raise ValueError("T57 PDF 原始下載 form 證據不符")
    if "pdf_raw_file" in last_pdf:
        from bs4 import BeautifulSoup

        form_html = BeautifulSoup(form.read_bytes().decode("big5"), "html.parser")
        links = [
            a.get("href")
            for a in form_html.find_all("a")
            if a.get_text(strip=True) == event["document_filename"]
        ]
        if (
            len(links) != 1
            or last_pdf.get("pdf_http_status") != 200
            or last_pdf.get("pdf_sha256") != sha(pdf)
            or last_pdf.get("pdf_url") != "https://doc.twse.com.tw" + str(links[0])
        ):
            raise ValueError("T57 PDF 下載連結／HTTP 原件綁定失敗")
    elif sha(form) != sha(pdf):
        raise ValueError("T57 直接 PDF form response 不符")
    publication = datetime.fromisoformat(event["publication_timestamp"])
    pdf_time = datetime.fromisoformat(
        pdf_receipt["attempts"][-1].get("pdf_completed_at")
        or pdf_receipt["attempts"][-1]["form_completed_at"]
    )
    xbrl_time = datetime.fromisoformat(xbrl_receipt["completed_at"])
    if (
        not all(
            value.tzinfo is not None for value in (publication, pdf_time, xbrl_time)
        )
        or publication > min(pdf_time, xbrl_time)
        or max(pdf_time, xbrl_time) > datetime.now(timezone.utc)
    ):
        raise ValueError("T57 與 XBRL 公告／擷取時序不符")
    available = (
        max(pdf_time, xbrl_time).astimezone(TAIPEI).date() + timedelta(days=1)
    ).isoformat()
    return pdf, xbrl, event, publication, available


def recover_direct_statement(
    *,
    run: Path,
    db: Path,
    listing: Path,
    pdf_receipt: dict[str, Any],
    xbrl_receipt: dict[str, Any],
    code: str,
    quarter: str,
    statement_type: str,
    apply: bool,
) -> dict[str, Any]:
    if pdf_receipt["status"] != "verified" or xbrl_receipt["status"] != "verified":
        return {"status": "source_pending"}
    pdf, xbrl, event, publication, available = validate_direct_sources(
        listing, pdf_receipt, xbrl_receipt, code, quarter
    )
    rows, unmatched = (
        direct_cashflow_rows(pdf, listing, xbrl, code, quarter)
        if statement_type == STATEMENT
        else direct_numbered_rows(pdf, listing, xbrl, code, quarter, statement_type)
    )
    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        existing: dict[str, set[Decimal]] = {}
        existing_versions = set()
        for item, value, source_version in conn.execute(
            "SELECT item_code,value,source_version FROM fundamental_statement_items WHERE stock_code=? AND period=? AND statement_type=?",
            (code, quarter, statement_type),
        ):
            existing.setdefault(item, set()).add(Decimal(str(value)))
            existing_versions.add(str(source_version))
    conflicts = [
        row["item_code"]
        for row in rows
        if row["item_code"] in existing
        and existing[row["item_code"]] != {Decimal(row["value_twd"])}
    ]
    missing = [row for row in rows if row["item_code"] not in existing]
    result = {
        "status": "direct_preview",
        "stock_code": code,
        "period": quarter,
        "statement_type": statement_type,
        "direct_rows": len(rows),
        "missing_rows": len(missing),
        "unmatched_pdf_rows": len(unmatched),
        "existing_value_conflicts": conflicts,
        "pdf_sha256": sha(pdf),
        "listing_sha256": sha(listing),
        "xbrl_sha256": sha(xbrl),
        "historical_market": xbrl_receipt["historical_market"],
        "full_statement_scope_proven": False,
    }
    write_json(
        run / "direct-semantic-proof.json", dict(result, rows=rows, unmatched=unmatched)
    )
    if any(
        not version.startswith(f"mops-t57-ai1-{code}-{quarter.lower()}-direct-")
        for version in existing_versions
    ):
        return dict(result, status="existing_statement_requires_semantic_review")
    if conflicts:
        return dict(result, status="existing_numeric_conflict")
    if not rows:
        return dict(result, status="direct_semantic_binding_pending")
    if not missing:
        return dict(result, status="direct_rows_already_present")
    lane = "cashflow" if statement_type == STATEMENT else statement_type
    version = f"mops-t57-ai1-{code}-{quarter.lower()}-direct-{lane}-v1|pdf_sha256={sha(pdf)}|listing_sha256={sha(listing)}|xbrl_sha256={sha(xbrl)}"
    raw = run / "raw"
    raw.mkdir()
    raw_csv = raw / f"{code}_{statement_type}.csv"
    write_csv(
        raw_csv,
        [
            {
                "stock_id": code,
                "date": event["period_end"],
                "type": row["item_code"],
                "value": row["value_twd"],
                "origin_name": row["item_name"],
            }
            for row in missing
        ],
    )
    mapping = run / "statement-availability.csv"
    write_csv(
        mapping,
        [
            {
                "stock_code": code,
                "statement_type": statement_type,
                "period": quarter,
                "as_of_date": event["period_end"],
                "announced_date": publication.astimezone(TAIPEI).date().isoformat(),
                "available_date": available,
                "source": "mops.t57sb01.statement_publication",
                "source_version": f"mops-t57sb01-{code}-{quarter.lower()}-upload-{publication.astimezone(TAIPEI).date().isoformat()}",
                "target_source_version": version,
                "availability_contract_version": "formal-availability.v2",
                "evidence_class": "official_announcement",
                "source_hash": "sha256:" + sha(listing),
                "revision": "1",
                "parent_revision": "",
            }
        ],
    )
    plan = plan_statement_items_backfill(
        raw_dir=raw,
        availability_file=mapping,
        source_version=version,
        statement_types=(statement_type,),
    )
    if not plan.ready_for_apply or len(plan.records) != len(missing):
        raise ValueError("正式 T57 直接列計畫未通過")
    quality = tuple(
        statement_item_quality_wire_value(record) for record in plan.records
    )
    if set(quality) != {"observed"}:
        raise ValueError("正式 T57 直接列品質不符")
    custody = run / "validated-source-receipts.json"
    write_json(custody, {"pdf": pdf_receipt, "xbrl": xbrl_receipt})
    result.update(
        source_custody_sha256=sha(custody),
        available_date=available,
        source_version=version,
        availability_sha256=sha(mapping),
        raw_csv_sha256=sha(raw_csv),
        proof_sha256=sha(run / "direct-semantic-proof.json"),
        planned_rows=len(plan.records),
        pdf_path=str(pdf),
        listing_path=str(listing),
        xbrl_path=str(xbrl),
    )
    if not apply:
        return result
    capacity = current_revenue_capacity_preflight_error(db, run)
    if capacity:
        return dict(result, status="capacity_blocked", reason=capacity)
    backup = create_sqlite_retained_backup(
        db, run / "backup", label="verified_t57_direct_cashflow"
    )
    if backup is None:
        raise ValueError("正式財報無法建立 SQLite 備份")
    with sqlite3.connect(db) as conn:
        conn.execute("BEGIN IMMEDIATE")
        for record in plan.records:
            if (
                conn.execute(
                    "SELECT 1 FROM fundamental_statement_items WHERE stock_code=? AND statement_type=? AND period=? AND item_code=?",
                    (code, statement_type, quarter, record.item_code),
                ).fetchone()
                is not None
            ):
                raise ValueError("正式財報 natural key 已由其他 writer 補入")
        inserted = _insert_statement_item_records(conn, plan.records, quality)
        for record in plan.records:
            values = conn.execute(
                "SELECT value,available_date,announced_date,quality FROM fundamental_statement_items WHERE stock_code=? AND statement_type=? AND period=? AND item_code=? AND source_version=?",
                (code, statement_type, quarter, record.item_code, version),
            ).fetchone()
            if values is None or (Decimal(str(values[0])), *values[1:]) != (
                record.value,
                available,
                record.announced_date.isoformat(),
                "observed",
            ):
                raise ValueError("正式 T57 直接列交易內對帳失敗")
        conn.commit()
    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        actual = conn.execute(
            "SELECT COUNT(*) FROM fundamental_statement_items WHERE stock_code=? AND period=? AND statement_type=? AND source_version=?",
            (code, quarter, statement_type, version),
        ).fetchone()[0]
        if actual != inserted:
            raise ValueError("正式 T57 直接列交易後讀回不一致")
    return dict(
        result,
        status="direct_rows_recovered",
        inserted=inserted,
        backup=str(backup),
        readback_verified=True,
    )


def recover_direct_cashflow(**kwargs: Any) -> dict[str, Any]:
    return recover_direct_statement(statement_type=STATEMENT, **kwargs)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock-code", required=True)
    parser.add_argument("--period", required=True)
    parser.add_argument("--db-path", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--listing", type=Path, required=True)
    parser.add_argument("--pdf-receipt", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm", choices=["append-verified-missing-fundamentals"])
    args = parser.parse_args(argv)
    if args.apply and args.confirm != "append-verified-missing-fundamentals":
        parser.error("正式寫入需核准 token")
    run = args.output_dir.resolve()
    run.mkdir(parents=True, exist_ok=False)
    xbrl = capture_xbrl(run, args.stock_code, args.period)
    write_json(run / "xbrl-receipt.json", xbrl)
    result = recover_direct_cashflow(
        run=run,
        db=args.db_path,
        listing=args.listing.resolve(),
        pdf_receipt=json.loads(args.pdf_receipt.read_bytes()),
        xbrl_receipt=xbrl,
        code=args.stock_code,
        quarter=args.period,
        apply=args.apply,
    )
    write_json(run / "terminal.json", result)
    print(json.dumps(result, ensure_ascii=True))
    return (
        0
        if result["status"]
        in {"direct_preview", "direct_rows_recovered", "direct_rows_already_present"}
        else 2
    )


if __name__ == "__main__":
    raise SystemExit(main())
