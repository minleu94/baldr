"""為 4743／2014-08-25 建立隔離的 TPEx 權利事件標籤候選旁表。"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import shutil
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from build_arena_rights_label_candidates_v4 import (
    PAIR_FIELDS,
    UNRESOLVED_FIELDS,
    is_positive_decimal,
    read_gzip_csv,
    write_json,
)
from build_arena_twse_rights_label_candidates_v2 import (
    compute_targets,
    positive_decimal,
    sha256_bytes,
    sha256_file,
)


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output"
PARENT_ZIP = (
    OUTPUT
    / "ml_arena_liquid150_open_recovered_20261109_v8"
    / "arena_liquid150_full_candidate_matrix_v8.zip"
)
PATH_ZIP = (
    OUTPUT
    / "ml_arena_liquid150_forward_price_path_20261109_v1"
    / "arena_liquid150_forward_price_path_v1.zip"
)
TERMS_ZIP = OUTPUT / "arena_tpex_rights_terms_4743_20140825_v1.zip"
OUTPUT_DIR = OUTPUT / "arena_tpex_rights_label_candidates_4743_20140825_v1"
OUTPUT_ZIP = OUTPUT_DIR.with_suffix(".zip")
READBACK_PATH = OUTPUT_DIR / "package_readback.json"

EXPECTED_PARENT_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
EXPECTED_PATH_SHA256 = "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd"
EXPECTED_TERMS_SHA256 = "344389dca7785294cea8799ca49de528858e8a0ad2782657880a8edc5afeeb7c"
EXPECTED_RIGHTS_MEMBER_SHA256 = "6899255ebf2b2c77d40f1a7002478a4fb2c6ccd5ecdbdc794948b76888e08fb6"
MATRIX_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"
RIGHTS_MEMBER = "rights_unknown_sample_events.csv.gz"
PRICE_MEMBER = "daily_prices_raw.csv.gz"
BENCHMARK_MEMBER = "benchmark_daily_endpoints.csv.gz"
EVENT_KEY = "4743:2014-08-25"
SYMBOL = "4743"
EFFECTIVE_DATE = "2014-08-25"
EXCLUDED_STATUS = "excluded_rights_consideration_unknown_in_holding_window"
CANDIDATE_STATUS = "research_candidate_scoped_action_total_return_excess"


def read_gzip_csv(archive: zipfile.ZipFile, member: str) -> Iterable[dict[str, str]]:
    with archive.open(member) as raw:
        with gzip.GzipFile(fileobj=raw) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="") as text:
                yield from csv.DictReader(text)


def read_package_pairs() -> tuple[list[dict[str, str]], dict[str, Any]]:
    if sha256_file(TERMS_ZIP) != EXPECTED_TERMS_SHA256:
        raise RuntimeError("4743 terms ZIP hash mismatch")
    with zipfile.ZipFile(TERMS_ZIP) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("4743 terms ZIP CRC check failed")
        terms = json.loads(archive.read("event_terms_review.json").decode("utf-8"))
        pairs = list(
            csv.DictReader(
                io.StringIO(archive.read("affected_sample_event_pairs.csv").decode("utf-8-sig"))
            )
        )
    if terms.get("event_key") != EVENT_KEY:
        raise RuntimeError("unexpected 4743 terms event key")
    if terms.get("qualification", {}).get("historical_pit_qualified") is not False:
        raise RuntimeError("4743 terms unexpectedly claim PIT qualification")
    if len(pairs) != 20 or len({row["sample_id"] for row in pairs}) != 20:
        raise RuntimeError("expected 20 unique 4743 v8 event pairs")
    return pairs, terms


def main() -> None:
    if OUTPUT_DIR.exists() or OUTPUT_ZIP.exists():
        raise FileExistsError(f"Refusing to overwrite {OUTPUT_DIR} or {OUTPUT_ZIP}")
    for path, expected, label in (
        (PARENT_ZIP, EXPECTED_PARENT_SHA256, "v8 parent"),
        (PATH_ZIP, EXPECTED_PATH_SHA256, "raw forward path"),
    ):
        if sha256_file(path) != expected:
            raise RuntimeError(f"pinned {label} ZIP hash mismatch")

    event_pairs, event_terms = read_package_pairs()
    sample_ids = {row["sample_id"] for row in event_pairs}
    matrix_rows: dict[str, dict[str, str]] = {}
    rights_rows: dict[str, dict[str, str]] = {}
    benchmark_dates = {
        date for row in event_pairs for date in (row["entry_date"], row["exit_date"])
    }
    benchmark_rows: dict[str, dict[str, str]] = {}
    with zipfile.ZipFile(PARENT_ZIP) as parent:
        rights_bytes = parent.read(RIGHTS_MEMBER)
        if sha256_bytes(rights_bytes) != EXPECTED_RIGHTS_MEMBER_SHA256:
            raise RuntimeError("pinned v8 rights-event member hash mismatch")
        for row in read_gzip_csv(parent, MATRIX_MEMBER):
            sample_id = row.get("sample_id", "")
            if sample_id in sample_ids:
                if sample_id in matrix_rows:
                    raise RuntimeError(f"duplicate v8 matrix sample: {sample_id}")
                matrix_rows[sample_id] = row
        for row in read_gzip_csv(parent, RIGHTS_MEMBER):
            sample_id = row.get("sample_id", "")
            if sample_id in sample_ids:
                if sample_id in rights_rows:
                    raise RuntimeError(f"duplicate v8 rights pair: {sample_id}")
                rights_rows[sample_id] = row
        for row in read_gzip_csv(parent, BENCHMARK_MEMBER):
            date = row.get("session_date", "")
            if date in benchmark_dates:
                if date in benchmark_rows:
                    raise RuntimeError(f"duplicate benchmark endpoint: {date}")
                benchmark_rows[date] = row
    if set(matrix_rows) != sample_ids or set(rights_rows) != sample_ids:
        raise RuntimeError("4743 event pair join to v8 parent is incomplete")
    if set(benchmark_rows) != benchmark_dates:
        raise RuntimeError("4743 benchmark endpoint coverage is incomplete")

    price_keys: set[tuple[str, str]] = set()
    for event in event_pairs:
        sample_id = event["sample_id"]
        parent = matrix_rows[sample_id]
        source_event = rights_rows[sample_id]
        if event.get("symbol") != SYMBOL or event.get("effective_date") != EFFECTIVE_DATE:
            raise RuntimeError(f"unexpected event pair identity for {sample_id}")
        if parent.get("label_status") != EXCLUDED_STATUS or parent.get(
            "forward_excess_return_total_return_bp"
        ):
            raise RuntimeError(f"parent label status/target changed for {sample_id}")
        if parent.get("label_available_at") or parent.get("scoped_action_candidate_label_status"):
            raise RuntimeError(f"parent maturity/scoped candidate unexpectedly exists for {sample_id}")
        if source_event.get("source_event_id") != event_terms.get("source_event_id"):
            raise RuntimeError(f"source event id mismatch for {sample_id}")
        if source_event.get("label_status") != EXCLUDED_STATUS:
            raise RuntimeError(f"rights ledger status changed for {sample_id}")
        if source_event.get("sample_event_count") != "1" or source_event.get(
            "action_event_count_holding20"
        ) != "1":
            raise RuntimeError(f"holding window has another action for {sample_id}")
        if parent.get("entry_date") != event["entry_date"] or parent.get("exit_date") != event[
            "exit_date"
        ]:
            raise RuntimeError(f"candidate window differs from v8 for {sample_id}")
        if not (event["entry_date"] < EFFECTIVE_DATE <= event["exit_date"]):
            raise RuntimeError(f"4743 event outside holding window for {sample_id}")
        if event.get("adjustment_factor") != source_event.get("adjustment_factor"):
            raise RuntimeError(f"terms factor differs from v8 for {sample_id}")
        if not parent.get("decision_at") or parent["decision_at"] >= f"{event['entry_date']}T09:05:00+08:00":
            raise RuntimeError(f"decision time does not precede entry for {sample_id}")
        price_keys.add((SYMBOL, event["entry_date"]))
        price_keys.add((SYMBOL, event["exit_date"]))

    price_rows: dict[tuple[str, str], dict[str, str]] = {}
    with zipfile.ZipFile(PATH_ZIP) as path_archive:
        for row in read_gzip_csv(path_archive, PRICE_MEMBER):
            key = (row.get("symbol", ""), row.get("date", ""))
            if key in price_keys:
                if key in price_rows:
                    raise RuntimeError(f"duplicate raw OHLCV endpoint: {key}")
                price_rows[key] = row

    new_rows: list[dict[str, Any]] = []
    unresolved_rows: list[dict[str, str]] = []
    for event in sorted(event_pairs, key=lambda row: row["sample_id"]):
        sample_id = event["sample_id"]
        parent = matrix_rows[sample_id]
        source_event = rights_rows[sample_id]
        entry_date, exit_date = event["entry_date"], event["exit_date"]
        endpoint_keys = ((SYMBOL, entry_date), (SYMBOL, exit_date))
        missing_keys = [key for key in endpoint_keys if key not in price_rows]
        available_rows = [price_rows[key] for key in endpoint_keys if key in price_rows]
        bad_rows = [
            row
            for row in available_rows
            if row.get("raw_ohlc_status") != "complete_positive_raw_ohlc"
            or not row.get("open_raw_unadjusted")
            or not is_positive_decimal(row["open_raw_unadjusted"])
        ]
        if missing_keys or bad_rows:
            bad_keys = [(SYMBOL, row.get("date", "")) for row in bad_rows]
            unresolved_keys = sorted(set(missing_keys + bad_keys))
            unresolved_rows.append(
                {
                    "sample_id": sample_id,
                    "event_key": EVENT_KEY,
                    "symbol": SYMBOL,
                    "decision_date": parent["decision_date"],
                    "decision_at": parent["decision_at"],
                    "entry_date": entry_date,
                    "exit_date": exit_date,
                    "source_event_id": source_event["source_event_id"],
                    "missing_open_endpoint_keys": ";".join(
                        f"{symbol}:{date}" for symbol, date in unresolved_keys
                    ),
                    "observed_raw_path_status": ";".join(
                        f"{row.get('symbol','')}:{row.get('date','')}={row.get('raw_ohlc_status','unknown')}"
                        for row in bad_rows
                    ) or "no_row_in_captured_raw_path",
                    "parent_label_status": parent["label_status"],
                    "reason": "required_stock_open_endpoint_missing_or_invalid_in_captured_path",
                }
            )
            continue

        entry, exit_row = price_rows[endpoint_keys[0]], price_rows[endpoint_keys[1]]
        entry_stock = positive_decimal(entry["open_raw_unadjusted"], "entry open")
        exit_stock = positive_decimal(exit_row["open_raw_unadjusted"], "exit open")
        entry_benchmark, exit_benchmark = benchmark_rows[entry_date], benchmark_rows[exit_date]
        entry_index = positive_decimal(entry_benchmark["taiex_price_index_open"], "entry TAIEX open")
        exit_index = positive_decimal(exit_benchmark["taiex_price_index_open"], "exit TAIEX open")
        entry_tri = positive_decimal(entry_benchmark["total_return_index_open_proxy"], "entry TAIEX TRI open")
        exit_tri = positive_decimal(exit_benchmark["total_return_index_open_proxy"], "exit TAIEX TRI open")
        factor = positive_decimal(source_event["adjustment_factor"], "4743 action factor")
        targets = compute_targets(entry_stock, exit_stock, entry_index, exit_index, entry_tri, exit_tri, factor)
        new_rows.append(
            {
                "sample_id": sample_id,
                "decision_date": parent["decision_date"],
                "decision_at": parent["decision_at"],
                "symbol": SYMBOL,
                "entry_date": entry_date,
                "exit_date": exit_date,
                "event_key": EVENT_KEY,
                "source_event_id": source_event["source_event_id"],
                "event_type": source_event["event_type"],
                "action_label": source_event["action_label"],
                "effective_date": source_event["effective_date"],
                "sample_event_count": source_event["sample_event_count"],
                "entry_stock_open_raw": str(entry_stock),
                "exit_stock_open_raw": str(exit_stock),
                "entry_taiex_price_index_open": str(entry_index),
                "exit_taiex_price_index_open": str(exit_index),
                "entry_taiex_total_return_open_proxy": str(entry_tri),
                "exit_taiex_total_return_open_proxy": str(exit_tri),
                "benchmark_total_return_open_proxy_basis": entry_benchmark[
                    "total_return_index_open_proxy_basis"
                ],
                "parent_adjustment_factor": str(factor),
                "candidate_stock_action_factor_product_decimal": str(factor),
                "parent_label_status": parent["label_status"],
                "parent_forward_excess_return_total_return_bp": parent[
                    "forward_excess_return_total_return_bp"
                ],
                "candidate_label_status": CANDIDATE_STATUS,
                "candidate_label_available_at": f"{exit_date}T09:05:00+08:00",
                **targets,
                "terms_package_sha256": EXPECTED_TERMS_SHA256,
                "terms_event_state": event_terms["qualification"]["event_terms_state"],
                "historical_pit_qualified": False,
            }
        )

    if len(new_rows) + len(unresolved_rows) != 20:
        raise RuntimeError("4743 candidate/unresolved windows do not total 20")
    if len({row["sample_id"] for row in new_rows + unresolved_rows}) != 20:
        raise RuntimeError("duplicate or missing 4743 sample ids")
    candidate_counts = Counter(row["event_key"] for row in new_rows)
    unresolved_counts = Counter(row["event_key"] for row in unresolved_rows)
    if candidate_counts + unresolved_counts != Counter({EVENT_KEY: 20}):
        raise RuntimeError("4743 candidate and unresolved event counts do not reconcile")

    OUTPUT_DIR.mkdir(parents=True)
    candidate_path = OUTPUT_DIR / "rights_label_candidates.csv"
    with candidate_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=PAIR_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(new_rows)
    unresolved_path = OUTPUT_DIR / "unresolved_event_windows.csv"
    with unresolved_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=UNRESOLVED_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(unresolved_rows)
    sources_dir = OUTPUT_DIR / "sources"
    sources_dir.mkdir()
    shutil.copyfile(TERMS_ZIP, sources_dir / "tpex_4743_20140825_terms_v1.zip")
    (OUTPUT_DIR / "README.md").write_text(
        "# TPEx 4743 / 2014-08-25 rights-label candidate sidecar v1\n\n"
        f"This isolated sidecar maps the exact TPEx event terms to 20 immutable v8 parent sample-event pairs. It contains {len(new_rows)} calculated candidates and {len(unresolved_rows)} windows with missing/invalid stock-open endpoints in the captured raw path. Missing endpoints remain explicit.\n\n"
        "Candidate formula: `exit_open / (entry_open * action_factor)` compared against the TAIEX total-return-index open-proxy ratio. Candidate maturity uses the existing exit-date T+21 open at 09:05 +08:00.\n\n"
        "The event terms come from the exact official TPEx 2014 exDailyQ response; no issuer/MOPS event notice or raw daily-price response was captured for this sidecar. Parent v8 statuses, targets, maturity, E0–E3 v4 and formal DB are unchanged. Formal eligible-label increment is zero; historical PIT and global action coverage/comparability remain false.\n",
        encoding="utf-8",
    )
    member_hashes = {
        path.relative_to(OUTPUT_DIR).as_posix(): {
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
        for path in sorted(item for item in OUTPUT_DIR.rglob("*") if item.is_file())
    }
    manifest = {
        "schema_version": "baldr.arena.tpex_rights_label_candidates.v1",
        "event_key": EVENT_KEY,
        "parent_v8_archive_sha256": EXPECTED_PARENT_SHA256,
        "raw_forward_path_archive_sha256": EXPECTED_PATH_SHA256,
        "rights_unknown_event_member_sha256": EXPECTED_RIGHTS_MEMBER_SHA256,
        "terms_archive_sha256": EXPECTED_TERMS_SHA256,
        "counts": {
            "source_event_windows": 20,
            "candidate_rows": len(new_rows),
            "unresolved_windows": len(unresolved_rows),
            "stock_price_endpoints_expected": len(price_keys),
            "stock_price_endpoints_found": len(price_rows),
            "benchmark_dates_expected": len(benchmark_dates),
            "benchmark_dates_found": len(benchmark_rows),
            "formal_label_eligible_rows_added": 0,
        },
        "qualification": {
            "parent_archive_modified": False,
            "parent_statuses_changed": False,
            "formal_database_written": False,
            "historical_pit_qualified": False,
            "global_source_action_coverage_complete": False,
            "global_label_comparability_gate_passed": False,
            "training_or_cloud_upload_performed": False,
        },
        "formula": "exit_open / (entry_open * action_factor), compared with benchmark total_return_index_open_proxy exit/entry; Decimal precision 50; integer bp ROUND_HALF_EVEN",
        "maturity": "existing T+21 open maturity at 09:05 Asia/Taipei; copied from the parent sample window rule",
        "members": member_hashes,
    }
    write_json(OUTPUT_DIR / "manifest.json", manifest)
    with zipfile.ZipFile(OUTPUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(item for item in OUTPUT_DIR.rglob("*") if item.is_file()):
            archive.write(path, path.relative_to(OUTPUT_DIR).as_posix())
    with zipfile.ZipFile(OUTPUT_ZIP) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("4743 candidate ZIP CRC check failed")
        readback_rows = list(
            csv.DictReader(
                io.StringIO(archive.read("rights_label_candidates.csv").decode("utf-8-sig"))
            )
        )
        readback_unresolved = list(
            csv.DictReader(
                io.StringIO(archive.read("unresolved_event_windows.csv").decode("utf-8-sig"))
            )
        )
        if len(readback_rows) + len(readback_unresolved) != 20:
            raise RuntimeError("4743 candidate ZIP row count mismatch")
        if len(readback_rows) != len(new_rows) or len(readback_unresolved) != len(unresolved_rows):
            raise RuntimeError("4743 candidate ZIP readback count mismatch")
        if any(row["historical_pit_qualified"] != "False" for row in readback_rows):
            raise RuntimeError("4743 candidate ZIP contains a PIT-qualified row")
    readback = {
        "status": "passed",
        "archive_path": str(OUTPUT_ZIP.relative_to(ROOT)),
        "archive_sha256": sha256_file(OUTPUT_ZIP),
        "archive_bytes": OUTPUT_ZIP.stat().st_size,
        "event_key": EVENT_KEY,
        "candidate_rows": len(new_rows),
        "unresolved_windows": len(unresolved_rows),
        "stock_price_endpoints_found": len(price_rows),
        "benchmark_dates_found": len(benchmark_rows),
        "parent_v8_archive_sha256": EXPECTED_PARENT_SHA256,
        "parent_modified": False,
        "formal_label_eligible_rows_added": 0,
        "zip_crc_and_member_readback": "passed",
    }
    write_json(READBACK_PATH, readback)
    print(json.dumps(readback, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
