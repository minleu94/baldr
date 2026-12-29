"""財報公告週窗補試與正式財報證據缺口清冊，保留每次官方原件。"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from data_module.mops_success_response_custody import (
    MOPS_SUCCESS_CUSTODY_DIRECTORY,
    read_mops_success_response_custody,
)
from scripts.scheduled.data_freshness_probe import _expected_latest_statement_period

SCOPES = {(market, item) for market in ("sii", "otc") for item in ("F26", "F27", "F28")}
T57_URL = "https://doc.twse.com.tw/server-java/t57sb01"


def capture_t57_pdf(
    run: Path, listing: Path, code: str, quarter: str
) -> dict[str, Any]:
    """以官方 T57 唯一文件列、下載 form、原件長度及 PDF magic 固定文件版本。"""
    import requests
    from bs4 import BeautifulSoup
    from scripts.build_mops_numeric_pit_candidate import parse_listing_event

    year, season = quarter.split("-Q")
    raw_listing = listing.read_bytes()
    event = parse_listing_event(
        raw_listing, stock_code=code, roc_year=int(year) - 1911, season=int(season)
    )
    filename = event["document_filename"]
    size = int(event["document_size_bytes"])
    if (
        not re.fullmatch(r"[A-Za-z0-9_\-]+\.pdf", filename)
        or not 0 < size <= 32 * 1024 * 1024
    ):
        raise ValueError("T57 PDF 檔名或大小不符")
    soup = BeautifulSoup(raw_listing.decode("big5"), "html.parser")
    form = soup.find(
        "form",
        attrs={"name": "fm2", "method": "post", "action": "/server-java/t57sb01"},
    )
    href = f'javascript:readfile2("A","{code}","{filename}");'
    if form is None or len(form.find_all("a", href=href)) != 1:
        raise ValueError("T57 無唯一官方 PDF 下載 form")
    data = {
        "colorchg": "1",
        "step": "9",
        "kind": "A",
        "co_id": code,
        "filename": filename,
        "DEBUG": "",
    }
    attempts = []
    for index in range(3):
        item = {
            "attempt": index + 1,
            "started_at": datetime.now(timezone.utc).isoformat(),
        }
        retryable = False
        try:
            headers = {
                "Referer": f"{T57_URL}?step=1&colorchg=1&mtype=A&co_id={code}&year={int(year) - 1911}",
                "User-Agent": "technical-analysis-research-readonly/1.0",
            }
            with requests.post(
                T57_URL,
                data=data,
                headers=headers,
                timeout=(10, 20),
                stream=True,
                allow_redirects=False,
            ) as response:
                raw = run / f"t57-form-attempt-{index + 1}.raw"
                total = 0
                with raw.open("xb") as stream:
                    for chunk in response.iter_content(65536):
                        total += len(chunk)
                        if total > 32 * 1024 * 1024:
                            raise ValueError("T57 PDF 下載超過上限")
                        stream.write(chunk)
                body = raw.read_bytes()
                digest = hashlib.sha256(body).hexdigest()
                item.update(
                    form_http_status=response.status_code,
                    form_final_url=response.url,
                    form_bytes=total,
                    form_sha256=digest,
                    form_raw_file=str(raw),
                    form_completed_at=datetime.now(timezone.utc).isoformat(),
                )
                retryable = response.status_code in {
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
                if response.status_code != 200 or response.url != T57_URL:
                    raise ValueError("T57 form response status or endpoint mismatch")
            pdf_url = T57_URL
            if not body.startswith(b"%PDF-"):
                html = BeautifulSoup(body.decode("big5"), "html.parser")
                stem = re.escape(filename.removesuffix(".pdf"))
                links = [
                    anchor.get("href")
                    for anchor in html.find_all("a")
                    if anchor.get_text(strip=True) == filename
                    and re.fullmatch(
                        rf"/pdf/{stem}_\d{{8}}_\d{{6}}\.pdf", str(anchor.get("href"))
                    )
                ]
                if len(links) != 1:
                    raise ValueError("T57 form 回應缺少唯一同名官方 PDF 連結")
                pdf_url = "https://doc.twse.com.tw" + str(links[0])
                with requests.get(
                    pdf_url,
                    headers=dict(headers, Referer=T57_URL),
                    timeout=(10, 20),
                    stream=True,
                    allow_redirects=False,
                ) as response:
                    raw = run / f"t57-pdf-attempt-{index + 1}.raw"
                    total = 0
                    with raw.open("xb") as stream:
                        for chunk in response.iter_content(65536):
                            total += len(chunk)
                            if total > 32 * 1024 * 1024:
                                raise ValueError("T57 PDF 下載超過上限")
                            stream.write(chunk)
                    body = raw.read_bytes()
                    digest = hashlib.sha256(body).hexdigest()
                    item.update(
                        pdf_http_status=response.status_code,
                        pdf_url=response.url,
                        pdf_bytes=total,
                        pdf_sha256=digest,
                        pdf_raw_file=str(raw),
                        pdf_completed_at=datetime.now(timezone.utc).isoformat(),
                    )
                    retryable = response.status_code in {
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
                    if response.status_code != 200 or response.url != pdf_url:
                        raise ValueError("T57 PDF HTTP 狀態或來源不符")
            if (
                len(body) == size
                and body.startswith(b"%PDF-")
                and b"%%EOF" in body[-2048:]
            ):
                item["status"] = "verified"
                attempts.append(item)
                return {
                    "status": "verified",
                    "listing_event": event,
                    "listing_sha256": hashlib.sha256(raw_listing).hexdigest(),
                    "pdf_path": str(raw),
                    "pdf_sha256": digest,
                    "pdf_url": pdf_url,
                    "attempts": attempts,
                    "formal_semantic_binding_verified": False,
                }
            item.update(
                status="rejected", reason="T57 response length or PDF identity mismatch"
            )
        except (
            requests.exceptions.Timeout,
            requests.exceptions.ConnectionError,
        ) as exc:
            retryable = True
            item.update(status="failed", reason=str(exc))
        except (OSError, ValueError) as exc:
            item.update(status="failed", reason=str(exc))
        attempts.append(item)
        if not retryable or index == 2:
            break
        time.sleep((5, 10)[index])
    return {
        "status": "pdf_pending",
        "listing_event": event,
        "listing_sha256": hashlib.sha256(raw_listing).hexdigest(),
        "attempts": attempts,
        "formal_semantic_binding_verified": False,
    }


def verify_window(artifact_path: Path, start: date, end: date) -> bool:
    try:
        artifact_path = artifact_path.resolve(strict=True)
        artifact = json.loads(artifact_path.read_bytes())
        summary = artifact["quality_summary"]
        manifest = artifact["query_manifest"]
        if (artifact["query_start_date"], artifact["query_end_date"]) != (
            str(start),
            str(end),
        ):
            return False
        if (
            len(manifest) != 6
            or {(r["market"], r["announcement_item"]) for r in manifest} != SCOPES
        ):
            return False
        if (
            summary["failed_query_count"]
            or summary["invalid_event_count"]
            or summary["successful_query_count"]
            + summary["official_no_data_query_count"]
            != 6
        ):
            return False
        custody = read_mops_success_response_custody(
            capture_root=artifact_path.parent / MOPS_SUCCESS_CUSTODY_DIRECTORY,
            artifact_path=artifact_path,
        )
        return custody.get("source_readback_status") == "verified"
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        return False


def last_complete_weeks(today: date, count: int = 4) -> list[tuple[date, date]]:
    monday = today - timedelta(days=today.weekday())
    return [
        (monday - timedelta(days=7 * (i + 1)), monday - timedelta(days=7 * i + 1))
        for i in range(count)
    ]


def formal_scope(db: Path, quarter: str) -> dict[str, Any]:
    """現況 source keys 與正式證據缺口分開；公告日不能替代數值報表版本。"""
    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        formal = conn.execute(
            "SELECT stock_code,statement_type,quality,COUNT(*) FROM fundamental_statement_items WHERE period=? GROUP BY stock_code,statement_type,quality",
            (quarter,),
        ).fetchall()
        observed = conn.execute(
            "SELECT DISTINCT market,stock_code,source FROM fundamental_current_observations WHERE kind='statement_item' AND period=?",
            (quarter,),
        ).fetchall()
        columns = {
            str(row[1])
            for row in conn.execute("PRAGMA table_info(fundamental_statement_items)")
        }
        partial_direct = (
            set(
                conn.execute(
                    "SELECT DISTINCT stock_code,statement_type FROM fundamental_statement_items WHERE period=? AND source_version LIKE 'mops-t57-ai1-%-direct-%-v1|%'",
                    (quarter,),
                )
            )
            if "source_version" in columns
            else set()
        )
    names = {
        "mops.current_statement_html.income": "income_statement",
        "mops.current_statement_html.balance": "balance_sheet",
        "mops.current_statement_html.cashflow": "cash_flows_statement",
    }
    current = {
        (market, code, names[source])
        for market, code, source in observed
        if source in names
    }
    keys = {(code, kind) for code, kind, _quality, _count in formal}
    degraded = {
        (code, kind) for code, kind, quality, _count in formal if quality != "observed"
    }
    missing = sorted([list(key) for key in current if (key[1], key[2]) not in keys])
    return {
        "period": quarter,
        "formal_rows": sum(row[3] for row in formal),
        "formal_issuer_statement_keys": len(keys),
        "current_observed_issuer_statement_keys": len(current),
        "missing_formal_keys": missing,
        "degraded_formal_keys": sorted([list(key) for key in degraded]),
        "degraded_market_keys": sorted(
            [list(key) for key in current if (key[1], key[2]) in degraded]
        ),
        "partial_direct_keys": sorted(
            [list(key) for key in current if (key[1], key[2]) in partial_direct]
        ),
        "formal_statement_recovery_status": "version_binding_and_semantic_mapping_required"
        if missing or degraded or partial_direct
        else "no_missing_keys_in_observed_scope",
        "issuer_denominator_complete": False,
        "historical_pit_credit": False,
    }


def exact_event_window(
    paths: list[Path], market: str, code: str, quarter: str
) -> tuple[date, date] | None:
    """只使用三種不同報表公告均唯一命中且原件可重驗的完整來源窗。"""
    source_market = {"twse": "sii", "tpex": "otc"}[market]
    for path in reversed(sorted(paths)):
        try:
            payload = json.loads(path.read_bytes())
            events = [
                row
                for row in payload["rows"]
                if row["stock_code"] == code
                and row["market"] == source_market
                and row["period"] == quarter
            ]
            if len(events) != 3 or {row["announcement_item"] for row in events} != {
                "F26",
                "F27",
                "F28",
            }:
                continue
            start, end = (
                date.fromisoformat(payload["query_start_date"]),
                date.fromisoformat(payload["query_end_date"]),
            )
            if verify_window(path, start, end):
                return start, end
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None


def acquire_statement_candidate(
    run: Path, root: Path, db: Path, scope: dict[str, Any]
) -> dict[str, Any]:
    """每天以現有官方 T57/T164 builder 推進一個缺漏公司的版本原件，不直接提升研究候選。"""
    quarter = str(scope["period"])
    pending = {
        (str(market), str(code)) for market, code, _kind in scope["missing_formal_keys"]
    }
    pending.update(
        (str(market), str(code))
        for market, code, _kind in scope["degraded_market_keys"]
    )
    pending.update(
        (str(market), str(code))
        for market, code, _kind in scope.get("partial_direct_keys", [])
    )
    if not pending:
        return {"status": "no_observed_formal_key_gap"}
    attempted: dict[tuple[str, str], str] = {}
    market_conflicts = set()
    captured = set()
    for receipt_path in sorted(root.glob("*/terminal.json")):
        try:
            receipt = json.loads(receipt_path.read_bytes())
            row = receipt.get("candidate_attempt") or {}
            if row.get("period") != quarter:
                continue
            key = (row["market"], row["stock_code"])
            attempted[key] = str(receipt["completed_at"])
            if "XBRL response market does not match" in str(row.get("reason", "")):
                market_conflicts.add(key)
            if row.get("status") == "candidate_verified":
                artifact = Path(row["manifest"])
                if (
                    hashlib.sha256(artifact.read_bytes()).hexdigest()
                    == row["manifest_sha256"]
                ):
                    from scripts.build_mops_statement_batch import (
                        _validate_child_artifacts,
                    )

                    (prior_child,) = [
                        item
                        for item in json.loads(
                            Path(row["batch_manifest"]).read_bytes()
                        )["child_runs"]
                        if item["status"] == "succeeded"
                    ]
                    _validate_child_artifacts(
                        prior_child, output_root=artifact.parent.parent.resolve()
                    )
                    captured.add(key)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    remaining = pending - captured
    if not remaining:
        return {
            "status": "all_named_candidates_captured_awaiting_numeric_version_qualification",
            "pending_formal_issuers": len(pending),
        }
    missing_issuers = {
        (market, code) for market, code, _kind in scope["missing_formal_keys"]
    }
    sources = list(
        (ROOT / "output/research/mops_statement_availability").glob(
            "run_*/mops-statement-availability.json"
        )
    ) + list(root.glob("*/capture/mops-statement-availability.json"))
    fallback = {
        key: window
        for key in remaining & market_conflicts
        if (window := exact_event_window(sources, key[0], key[1], quarter)) is not None
    }
    market, code = min(
        remaining,
        key=lambda key: (
            key not in fallback,
            attempted.get(key, ""),
            key not in missing_issuers,
            key,
        ),
    )
    # 固定正式目標基準供既有 candidate builder 綁定，僅唯讀，包含全部已有版本。
    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        baseline = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM fundamental_statement_items WHERE stock_code=? AND period=? ORDER BY statement_type,item_code,source_version",
                (code, quarter),
            )
        ]
    dataset = run / "canonical_dataset.json"
    manifest = run / "canonical_manifest.json"
    captured_at = datetime.now(timezone.utc).isoformat()
    natural_scope = {
        "stock_code": code,
        "period": quarter,
        "table": "fundamental_statement_items",
    }
    dataset.write_text(
        json.dumps(
            {
                "schema_version": "fundamental-statement-target-baseline.v1",
                "scope": natural_scope,
                "row_count": len(baseline),
                "rows": baseline,
                "captured_at": captured_at,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manifest.write_text(
        json.dumps(
            {
                "schema_version": "fundamental-statement-target-baseline-manifest.v1",
                "dataset_path": str(dataset.resolve()),
                "dataset_sha256": "sha256:"
                + hashlib.sha256(dataset.read_bytes()).hexdigest(),
                "scope": natural_scope,
                "row_count": len(baseline),
                "captured_at": captured_at,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    out = run / "candidate"
    batch = run / "candidate-batch.json"
    command = [
        sys.executable,
        str(ROOT / "scripts/build_mops_statement_batch.py"),
        "--request",
        f"{code}:{ {'twse': 'sii', 'tpex': 'otc'}[market] }:{quarter}",
        "--output-root",
        str(out),
        "--batch-manifest",
        str(batch),
        "--canonical-manifest",
        str(manifest),
        "--canonical-dataset",
        str(dataset),
        "--max-companies",
        "1",
        "--max-attempts-per-child",
        "2",
        "--timeout-seconds",
        "20",
        "--run-id-prefix",
        "daily-statement-recovery",
    ]
    result = {
        "stock_code": code,
        "market": market,
        "period": quarter,
        "baseline_rows": len(baseline),
        "pending_formal_issuers": len(pending),
        "status": "candidate_pending",
        "historical_pit_credit": False,
    }
    if (market, code) in fallback:
        start, end = fallback[(market, code)]
        evidence_root = run / "issuer-announcement"
        source_market = {"twse": "sii", "tpex": "otc"}[market]
        issuer_command = [
            sys.executable,
            str(ROOT / "scripts/capture_mops_ezsearch_statement_availability.py"),
            "--request",
            f"{code}:{source_market}:{quarter}",
            "--output-dir",
            str(evidence_root),
            "--start-date",
            str(start),
            "--end-date",
            str(end),
            "--timeout-seconds",
            "20",
        ]
        with (run / "issuer-announcement.log").open("xb") as stream:
            try:
                child = subprocess.run(
                    issuer_command,
                    cwd=ROOT,
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                    timeout=90,
                    check=False,
                )
                evidence = evidence_root / f"ezsearch-evidence-{code}.json"
                if child.returncode == 0:
                    from scripts.build_mops_statement_pit_candidate import (
                        _validate_saved_ezsearch_availability_evidence,
                    )

                    year, season = quarter.split("-Q")
                    _validate_saved_ezsearch_availability_evidence(
                        evidence.resolve(),
                        stock_code=code,
                        market=source_market,
                        roc_year=int(year) - 1911,
                        season=int(season),
                    )
                    command.extend(
                        [
                            "--ezsearch-availability-evidence",
                            f"{code}={evidence.resolve()}",
                        ]
                    )
                    result["market_identity_recovery_evidence"] = str(
                        evidence.resolve()
                    )
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                result["market_identity_recovery_error"] = str(exc)
    with (run / "candidate.log").open("xb") as stream:
        try:
            child = subprocess.run(
                command,
                cwd=ROOT,
                stdout=stream,
                stderr=subprocess.STDOUT,
                timeout=300,
                check=False,
            )
            result["exit_code"] = child.returncode
        except subprocess.TimeoutExpired:
            result["exit_code"] = 124
    if result["exit_code"] == 0:
        from scripts.build_mops_statement_batch import _validate_child_artifacts

        try:
            children = json.loads(batch.read_bytes())["child_runs"]
            (row,) = [item for item in children if item["status"] == "succeeded"]
            if (row["stock_code"], row["market"], row["period"]) != (
                code,
                {"twse": "sii", "tpex": "otc"}[market],
                quarter,
            ):
                raise ValueError("財報候選身份不符")
            _validate_child_artifacts(row, output_root=out.resolve())
            artifact = Path(row["manifest"]).resolve()
            result.update(
                status="candidate_verified",
                manifest=str(artifact),
                manifest_sha256=hashlib.sha256(artifact.read_bytes()).hexdigest(),
                batch_manifest=str(batch.resolve()),
            )
        except (OSError, ValueError, KeyError, TypeError):
            result["status"] = "candidate_readback_failed"
    elif batch.is_file():
        try:
            (child_row,) = json.loads(batch.read_bytes())["child_runs"]
            latest = child_row["attempts"][-1]
            result.update(
                reason=latest.get("error"),
                partial_staging=child_row.get("partial_staging"),
                partial_failure_sha256=child_row.get("partial_failure_sha256"),
            )
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            pass
    if "XBRL response market does not match" in str(result.get("reason", "")):
        # 市場衝突時不丟棄另一條官方文件發布來源；留存 T57，待完整版本橋裁決。
        try:
            from scripts.build_mops_numeric_pit_candidate import (
                _fetch_listing_response,
                parse_listing_event,
            )

            year, season = quarter.split("-Q")
            raw = _fetch_listing_response(
                stock_code=code, roc_year=int(year) - 1911, timeout_seconds=20
            )
            listing = run / "official-t57-listing.html"
            listing.write_bytes(raw)
            event = parse_listing_event(
                raw, stock_code=code, roc_year=int(year) - 1911, season=int(season)
            )
            result.update(
                t57_listing=str(listing),
                t57_listing_sha256=hashlib.sha256(raw).hexdigest(),
                t57_publication_event=event,
            )
        except (OSError, ValueError, RuntimeError) as exc:
            result["t57_listing_error"] = str(exc)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db-path", type=Path, required=True)
    parser.add_argument(
        "--evidence-root",
        type=Path,
        default=ROOT / "output/research/fundamental_announcement_recovery",
    )
    args = parser.parse_args(argv)
    today = datetime.now(ZoneInfo("Asia/Taipei")).date()
    root = args.evidence_root
    run = root / (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    )
    run.mkdir(parents=True, exist_ok=False)
    official = ROOT / "output/research/mops_statement_availability"
    candidates = list(official.glob("run_*/mops-statement-availability.json")) + list(
        root.glob("*/capture/mops-statement-availability.json")
    )
    windows = last_complete_weeks(today)
    last_attempts: dict[tuple[date, date], str] = {}
    for old in sorted(root.glob("*/terminal.json")):
        try:
            history = json.loads(old.read_bytes())
            for window in history.get("pending", []):
                point = (
                    date.fromisoformat(window["start"]),
                    date.fromisoformat(window["end"]),
                )
                if point not in windows:
                    windows.append(point)
            attempt = history.get("attempt")
            if attempt:
                last_attempts[
                    (
                        date.fromisoformat(attempt["start"]),
                        date.fromisoformat(attempt["end"]),
                    )
                ] = history["completed_at"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
    pending = []
    verified = []
    for start, end in windows:
        found = next(
            (
                path
                for path in reversed(sorted(candidates))
                if verify_window(path, start, end)
            ),
            None,
        )
        if found is None:
            pending.append((start, end))
        else:
            verified.append(
                {
                    "start": str(start),
                    "end": str(end),
                    "artifact": str(found),
                    "sha256": hashlib.sha256(found.read_bytes()).hexdigest(),
                }
            )
    attempt = None
    if pending:
        start, end = min(
            pending, key=lambda point: (last_attempts.get(point, ""), point[0])
        )
        capture = run / "capture"
        command = [
            sys.executable,
            str(ROOT / "scripts/fetch_mops_statement_availability.py"),
            "--start-date",
            str(start),
            "--end-date",
            str(end),
            "--markets",
            "sii,otc",
            "--items",
            "F26,F27,F28",
            "--query-window-days",
            "7",
            "--query-retries",
            "1",
            "--timeout-seconds",
            "25",
            "--capture-success-response-custody",
            "--output-root",
            str(capture),
        ]
        log = run / "capture.log"
        with log.open("xb") as stream:
            try:
                completed = subprocess.run(
                    command,
                    cwd=ROOT,
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                    timeout=420,
                    check=False,
                )
                exit_code = completed.returncode
            except subprocess.TimeoutExpired:
                exit_code = 124
        path = capture / "mops-statement-availability.json"
        passed = verify_window(path, start, end)
        attempt = {
            "start": str(start),
            "end": str(end),
            "exit_code": exit_code,
            "verified": passed,
            "artifact": str(path),
            "log": str(log),
        }
        if passed:
            pending.remove((start, end))
            verified.append(
                {
                    "start": str(start),
                    "end": str(end),
                    "artifact": str(path),
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                }
            )
    scope = formal_scope(args.db_path, _expected_latest_statement_period(today))
    candidate = acquire_statement_candidate(run, root, args.db_path, scope)
    receipt = {
        "schema_version": "scheduled-statement-announcement-recovery.v1",
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "verified": verified,
        "pending": [{"start": str(s), "end": str(e)} for s, e in pending],
        "attempt": attempt,
        "formal_scope": scope,
        "candidate_attempt": candidate,
    }
    with (run / "terminal.json").open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
    print(
        json.dumps(
            {
                "receipt": str(run / "terminal.json"),
                "pending_windows": len(pending),
                "attempt": attempt,
                "formal_statement_recovery_status": receipt["formal_scope"][
                    "formal_statement_recovery_status"
                ],
            },
            ensure_ascii=True,
        )
    )
    return (
        2
        if pending
        or candidate["status"] in {"candidate_pending", "candidate_readback_failed"}
        else 0
    )


if __name__ == "__main__":
    raise SystemExit(main())
