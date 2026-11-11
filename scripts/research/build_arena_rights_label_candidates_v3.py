"""把 4114/2014-08-15 候選事件併入不可變 v2 標籤候選旁表。"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import shutil
import zipfile
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable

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
PREVIOUS_CANDIDATE_ZIP = OUTPUT / "arena_twse_rights_label_candidates_20261110_v2.zip"
TERMS_ZIP = OUTPUT / "arena_tpex_rights_terms_4114_20140815_v1.zip"
OUTPUT_DIR = OUTPUT / "arena_rights_label_candidates_20261110_v3"
OUTPUT_ZIP = OUTPUT_DIR.with_suffix(".zip")
READBACK_PATH = OUTPUT_DIR / "package_readback.json"

EXPECTED_PARENT_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
EXPECTED_PATH_SHA256 = "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd"
EXPECTED_PREVIOUS_CANDIDATE_SHA256 = "e96edd4683615a3a121914ad8f002caf120fc5a5e0a06ff2aae3a75294a025d4"
EXPECTED_TERMS_SHA256 = "4af263ddc8799508ff576e6f2f6e7a4a2932d35b1ad46d6b06e2f1453bc2c01a"
EXPECTED_RIGHTS_MEMBER_SHA256 = "6899255ebf2b2c77d40f1a7002478a4fb2c6ccd5ecdbdc794948b76888e08fb6"
MATRIX_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"
RIGHTS_MEMBER = "rights_unknown_sample_events.csv.gz"
PRICE_MEMBER = "daily_prices_raw.csv.gz"
BENCHMARK_MEMBER = "benchmark_daily_endpoints.csv.gz"
EXCLUDED_STATUS = "excluded_rights_consideration_unknown_in_holding_window"
CANDIDATE_STATUS = "research_candidate_scoped_action_total_return_excess"

PAIR_FIELDS = (
    "sample_id",
    "decision_date",
    "decision_at",
    "symbol",
    "entry_date",
    "exit_date",
    "event_key",
    "source_event_id",
    "event_type",
    "action_label",
    "effective_date",
    "sample_event_count",
    "entry_stock_open_raw",
    "exit_stock_open_raw",
    "entry_taiex_price_index_open",
    "exit_taiex_price_index_open",
    "entry_taiex_total_return_open_proxy",
    "exit_taiex_total_return_open_proxy",
    "benchmark_total_return_open_proxy_basis",
    "parent_adjustment_factor",
    "candidate_stock_action_factor_product_decimal",
    "parent_label_status",
    "parent_forward_excess_return_total_return_bp",
    "candidate_label_status",
    "candidate_label_available_at",
    "candidate_stock_total_return_bp",
    "candidate_benchmark_price_return_bp",
    "candidate_forward_excess_return_price_index_bp",
    "candidate_benchmark_total_return_bp",
    "candidate_forward_excess_return_total_return_bp",
    "terms_package_sha256",
    "terms_event_state",
    "historical_pit_qualified",
)
UNRESOLVED_FIELDS = (
    "sample_id",
    "event_key",
    "symbol",
    "decision_date",
    "decision_at",
    "entry_date",
    "exit_date",
    "source_event_id",
    "missing_open_endpoint_keys",
    "observed_raw_path_status",
    "parent_label_status",
    "reason",
)


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_gzip_csv(archive: zipfile.ZipFile, member: str) -> Iterable[dict[str, str]]:
    with archive.open(member) as raw:
        with gzip.GzipFile(fileobj=raw) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="") as text:
                yield from csv.DictReader(text)


def read_csv_member(archive: zipfile.ZipFile, member: str) -> tuple[list[str], list[dict[str, str]]]:
    with archive.open(member) as raw:
        with io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as text:
            reader = csv.DictReader(text)
            if not reader.fieldnames:
                raise RuntimeError(f"CSV header missing: {member}")
            return list(reader.fieldnames), list(reader)


def is_positive_decimal(value: str) -> bool:
    try:
        parsed = Decimal(value)
    except Exception:
        return False
    return parsed.is_finite() and parsed > 0


def load_4114_terms() -> tuple[list[dict[str, str]], dict[str, Any], str]:
    if sha256_file(TERMS_ZIP) != EXPECTED_TERMS_SHA256:
        raise RuntimeError("4114 terms ZIP hash mismatch")
    with zipfile.ZipFile(TERMS_ZIP) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("4114 terms ZIP CRC check failed")
        terms = json.loads(archive.read("event_terms_review.json").decode("utf-8"))
        rows = list(
            csv.DictReader(
                io.StringIO(
                    archive.read("affected_sample_event_pairs.csv").decode("utf-8-sig")
                )
            )
        )
    if terms.get("event_key") != "4114:2014-08-15":
        raise RuntimeError("unexpected terms event key")
    if terms.get("qualification", {}).get("historical_pit_qualified") is not False:
        raise RuntimeError("4114 terms must remain not PIT-qualified")
    if len(rows) != 20 or len({row["sample_id"] for row in rows}) != 20:
        raise RuntimeError("expected 20 unique 4114 event pairs")
    return rows, terms, EXPECTED_TERMS_SHA256


def main() -> None:
    if OUTPUT_DIR.exists() or OUTPUT_ZIP.exists():
        raise FileExistsError(f"Refusing to overwrite {OUTPUT_DIR} or {OUTPUT_ZIP}")
    for path, expected, label in (
        (PARENT_ZIP, EXPECTED_PARENT_SHA256, "v8 parent"),
        (PATH_ZIP, EXPECTED_PATH_SHA256, "raw path"),
        (PREVIOUS_CANDIDATE_ZIP, EXPECTED_PREVIOUS_CANDIDATE_SHA256, "candidate v2"),
    ):
        if sha256_file(path) != expected:
            raise RuntimeError(f"pinned {label} ZIP hash mismatch")

    with zipfile.ZipFile(PREVIOUS_CANDIDATE_ZIP) as previous_archive:
        if previous_archive.testzip() is not None:
            raise RuntimeError("candidate v2 ZIP CRC check failed")
        previous_manifest = json.loads(previous_archive.read("manifest.json").decode("utf-8"))
        previous_header, previous_rows = read_csv_member(
            previous_archive, "twse_rights_label_candidates.csv"
        )
    if len(previous_rows) != 60 or previous_manifest.get("counts", {}).get("candidate_rows") != 60:
        raise RuntimeError("candidate v2 must contain exactly 60 prior rows")
    if tuple(previous_header) != PAIR_FIELDS:
        raise RuntimeError("candidate v2 CSV schema differs from pinned v3 schema")

    event_pairs, event_terms, terms_sha = load_4114_terms()
    sample_ids = {row["sample_id"] for row in event_pairs}
    if any(row.get("sample_id") in {item["sample_id"] for item in previous_rows} for row in event_pairs):
        raise RuntimeError("4114 candidate overlaps the previous 60 rows")

    matrix_rows: dict[str, dict[str, str]] = {}
    rights_rows: dict[str, dict[str, str]] = {}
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
        benchmark_dates = {
            date
            for row in event_pairs
            for date in (row["entry_date"], row["exit_date"])
        }
        benchmark_rows: dict[str, dict[str, str]] = {}
        for row in read_gzip_csv(parent, BENCHMARK_MEMBER):
            date = row.get("session_date", "")
            if date in benchmark_dates:
                if date in benchmark_rows:
                    raise RuntimeError(f"duplicate benchmark endpoint: {date}")
                benchmark_rows[date] = row
    if set(matrix_rows) != sample_ids or set(rights_rows) != sample_ids:
        raise RuntimeError("4114 sample join to v8 parent is incomplete")
    if set(benchmark_rows) != benchmark_dates:
        raise RuntimeError("4114 benchmark open endpoint coverage is incomplete")

    price_keys: set[tuple[str, str]] = set()
    for event in event_pairs:
        sample_id = event["sample_id"]
        parent = matrix_rows[sample_id]
        source_event = rights_rows[sample_id]
        if parent.get("label_status") != EXCLUDED_STATUS or parent.get("forward_excess_return_total_return_bp"):
            raise RuntimeError(f"parent label status/target changed for {sample_id}")
        if parent.get("label_available_at") or parent.get("scoped_action_candidate_label_status"):
            raise RuntimeError(f"parent maturity/scoped candidate unexpectedly exists for {sample_id}")
        if source_event.get("source_event_id") != event_terms.get("source_event_id"):
            raise RuntimeError(f"source event id mismatch for {sample_id}")
        if source_event.get("label_status") != EXCLUDED_STATUS:
            raise RuntimeError(f"rights-ledger status changed for {sample_id}")
        if source_event.get("sample_event_count") != "1" or source_event.get("action_event_count_holding20") != "1":
            raise RuntimeError(f"holding window has another action for {sample_id}")
        if parent.get("entry_date") != event["entry_date"] or parent.get("exit_date") != event["exit_date"]:
            raise RuntimeError(f"term pair window differs from parent for {sample_id}")
        if not (event["entry_date"] < event["effective_date"] <= event["exit_date"]):
            raise RuntimeError(f"event outside holding window for {sample_id}")
        if event.get("adjustment_factor") != source_event.get("adjustment_factor"):
            raise RuntimeError(f"terms factor differs from v8 for {sample_id}")
        if not parent.get("decision_at") or parent["decision_at"] >= f"{event['entry_date']}T09:05:00+08:00":
            raise RuntimeError(f"decision time does not precede entry for {sample_id}")
        price_keys.add(("4114", event["entry_date"]))
        price_keys.add(("4114", event["exit_date"]))

    price_rows: dict[tuple[str, str], dict[str, str]] = {}
    with zipfile.ZipFile(PATH_ZIP) as path_archive:
        for row in read_gzip_csv(path_archive, PRICE_MEMBER):
            key = (row.get("symbol", ""), row.get("date", ""))
            if key in price_keys:
                if key in price_rows:
                    raise RuntimeError(f"duplicate raw OHLCV endpoint: {key}")
                price_rows[key] = row
    new_rows: list[dict[str, str]] = []
    unresolved_rows: list[dict[str, str]] = []
    for event in sorted(event_pairs, key=lambda row: row["sample_id"]):
        sample_id = event["sample_id"]
        parent = matrix_rows[sample_id]
        source_event = rights_rows[sample_id]
        entry_date, exit_date = event["entry_date"], event["exit_date"]
        endpoint_keys = (("4114", entry_date), ("4114", exit_date))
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
            bad_keys = [
                ("4114", row.get("date", ""))
                for row in bad_rows
            ]
            unresolved_keys = sorted(set(missing_keys + bad_keys))
            observed_status = ";".join(
                f"{row.get('symbol','')}:{row.get('date','')}={row.get('raw_ohlc_status','unknown')}"
                for row in bad_rows
            ) or "no_row_in_captured_raw_path"
            unresolved_rows.append(
                {
                    "sample_id": sample_id,
                    "event_key": "4114:2014-08-15",
                    "symbol": "4114",
                    "decision_date": parent["decision_date"],
                    "decision_at": parent["decision_at"],
                    "entry_date": entry_date,
                    "exit_date": exit_date,
                    "source_event_id": source_event["source_event_id"],
                    "missing_open_endpoint_keys": ";".join(
                        f"{symbol}:{date}" for symbol, date in unresolved_keys
                    ),
                    "observed_raw_path_status": observed_status,
                    "parent_label_status": parent["label_status"],
                    "reason": "required_stock_open_endpoint_missing_or_invalid_in_captured_path",
                }
            )
            continue
        entry = price_rows[endpoint_keys[0]]
        exit_row = price_rows[endpoint_keys[1]]
        for side, row in (("entry", entry), ("exit", exit_row)):
            if row.get("raw_ohlc_status") != "complete_positive_raw_ohlc":
                raise RuntimeError(f"raw OHLC is not complete at {side} endpoint for {sample_id}")
        entry_stock = positive_decimal(entry["open_raw_unadjusted"], "entry open")
        exit_stock = positive_decimal(exit_row["open_raw_unadjusted"], "exit open")
        entry_benchmark = benchmark_rows[entry_date]
        exit_benchmark = benchmark_rows[exit_date]
        entry_index = positive_decimal(entry_benchmark["taiex_price_index_open"], "entry TAIEX open")
        exit_index = positive_decimal(exit_benchmark["taiex_price_index_open"], "exit TAIEX open")
        entry_tri = positive_decimal(entry_benchmark["total_return_index_open_proxy"], "entry TAIEX TRI open")
        exit_tri = positive_decimal(exit_benchmark["total_return_index_open_proxy"], "exit TAIEX TRI open")
        factor = positive_decimal(source_event["adjustment_factor"], "4114 action factor")
        targets = compute_targets(entry_stock, exit_stock, entry_index, exit_index, entry_tri, exit_tri, factor)
        maturity = f"{exit_date}T09:05:00+08:00"
        new_rows.append(
            {
                "sample_id": sample_id,
                "decision_date": parent["decision_date"],
                "decision_at": parent["decision_at"],
                "symbol": "4114",
                "entry_date": entry_date,
                "exit_date": exit_date,
                "event_key": "4114:2014-08-15",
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
                "candidate_label_available_at": maturity,
                **targets,
                "terms_package_sha256": terms_sha,
                "terms_event_state": event_terms["qualification"]["event_terms_state"],
                "historical_pit_qualified": False,
            }
        )

    if len(new_rows) + len(unresolved_rows) != 20:
        raise RuntimeError(
            f"4114 candidate/missing row count mismatch: {len(new_rows)} + {len(unresolved_rows)}"
        )
    combined_rows = previous_rows + new_rows
    event_counts = Counter(row["event_key"] for row in combined_rows)
    unresolved_counts = Counter(row["event_key"] for row in unresolved_rows)
    covered_window_counts = event_counts + unresolved_counts
    expected_counts = Counter(
        {
            "1101:2018-07-26": 20,
            "3016:2017-12-08": 20,
            "3016:2022-04-21": 20,
            "4114:2014-08-15": 20,
        }
    )
    if len(combined_rows) + len(unresolved_rows) != 80 or covered_window_counts != expected_counts:
        raise RuntimeError(
            "candidate/missing windows do not reconcile to all 80 source pairs: "
            f"candidates={dict(event_counts)}, unresolved={dict(unresolved_counts)}"
        )

    OUTPUT_DIR.mkdir(parents=True)
    candidate_path = OUTPUT_DIR / "rights_label_candidates.csv"
    with candidate_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=PAIR_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(combined_rows)
    unresolved_path = OUTPUT_DIR / "unresolved_event_windows.csv"
    with unresolved_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=UNRESOLVED_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(unresolved_rows)
    sources_dir = OUTPUT_DIR / "sources"
    sources_dir.mkdir()
    shutil.copyfile(PREVIOUS_CANDIDATE_ZIP, sources_dir / "rights_label_candidates_v2.zip")
    shutil.copyfile(TERMS_ZIP, sources_dir / "tpex_4114_20140815_terms_v1.zip")
    (OUTPUT_DIR / "README.md").write_text(
        "# Rights-adjusted label candidates v3\n\n"
        f"This immutable-parent research package carries forward the 60 rows from candidate package v2 and accounts for all 20 TPEx 4114 / 2014-08-15 windows. It includes {len(new_rows)} newly calculated scoped candidates and {len(unresolved_rows)} window(s) with missing/invalid stock-open endpoints in the captured raw path. The 4114 event has one verified TPEx action in each window; missing endpoints remain explicit and are not imputed.\n\n"
        "Formula: `exit_open / (entry_open * action_factor)` compared against the TAIEX total-return-index open-proxy ratio; Decimal precision 50; integer bp uses ROUND_HALF_EVEN. Candidate maturity remains the window's T+21 open at 09:05 +08:00.\n\n"
        "The 4114 source sidecar uses the exact official TPEx event row and an issuer web-extracted rounded annual dividend cross-check. No exact MOPS event notice or raw HTTP bytes for the issuer page were obtained. All 80 source rows remain research candidates only; the v8 parent and formal DB are unchanged, zero formal labels are added, and global action coverage/label comparability remain false.\n",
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
        "schema_version": "baldr.arena.rights_label_candidates.v3",
        "parent_v8_archive_sha256": EXPECTED_PARENT_SHA256,
        "raw_forward_path_archive_sha256": EXPECTED_PATH_SHA256,
        "candidate_v2_archive_sha256": EXPECTED_PREVIOUS_CANDIDATE_SHA256,
        "rights_unknown_event_member_sha256": EXPECTED_RIGHTS_MEMBER_SHA256,
        "terms_packages": {"4114:2014-08-15": {"archive_sha256": terms_sha}},
        "counts": {
            "candidate_rows": len(combined_rows),
            "new_candidate_rows": len(new_rows),
            "source_event_windows": len(previous_rows) + len(new_rows) + len(unresolved_rows),
            "unresolved_windows": len(unresolved_rows),
            "unique_samples": len(
                {row["sample_id"] for row in combined_rows}
                | {row["sample_id"] for row in unresolved_rows}
            ),
            "candidate_rows_by_event": dict(event_counts),
            "unresolved_windows_by_event": dict(unresolved_counts),
            "new_stock_price_endpoints_expected": len(price_keys),
            "new_stock_price_endpoints_found": len(price_rows),
            "new_benchmark_dates_expected": len(benchmark_dates),
            "new_benchmark_dates_found": len(benchmark_rows),
            "formal_label_eligible_rows_added": 0,
        },
        "qualification": {
            "candidate_label_status": CANDIDATE_STATUS,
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
            raise RuntimeError("candidate v3 ZIP CRC check failed")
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
        if len(readback_rows) + len(readback_unresolved) != 80:
            raise RuntimeError("candidate v3 ZIP readback row count mismatch")
        readback_counts = Counter(row["event_key"] for row in readback_rows)
        readback_unresolved_counts = Counter(row["event_key"] for row in readback_unresolved)
        if readback_counts + readback_unresolved_counts != expected_counts:
            raise RuntimeError("candidate v3 ZIP event counts mismatch")
        if readback_counts["4114:2014-08-15"] + readback_unresolved_counts["4114:2014-08-15"] != 20:
            raise RuntimeError("candidate v3 ZIP does not account for all 4114 windows")
        if not all(row["historical_pit_qualified"] == "False" for row in readback_rows):
            raise RuntimeError("candidate v3 contains a PIT-qualified row")
    readback = {
        "status": "passed",
        "archive_path": str(OUTPUT_ZIP.relative_to(ROOT)),
        "archive_sha256": sha256_file(OUTPUT_ZIP),
        "archive_bytes": OUTPUT_ZIP.stat().st_size,
        "candidate_rows": len(combined_rows),
        "new_4114_candidate_rows": len(new_rows),
        "new_4114_unresolved_windows": len(unresolved_rows),
        "candidate_rows_by_event": dict(event_counts),
        "unresolved_windows_by_event": dict(unresolved_counts),
        "new_stock_open_endpoints": len(price_rows),
        "new_benchmark_dates": len(benchmark_rows),
        "parent_v8_archive_sha256": EXPECTED_PARENT_SHA256,
        "parent_modified": False,
        "formal_label_eligible_rows_added": 0,
        "zip_crc_and_member_readback": "passed",
    }
    write_json(READBACK_PATH, readback)
    print(json.dumps(readback, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
