"""Recompute scoped TWSE rights-window labels without changing the v8 parent."""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import shutil
import zipfile
from collections import Counter
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from pathlib import Path
from typing import Any, Iterable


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
TERM_PACKAGES = {
    "1101:2018-07-26": {
        "path": OUTPUT / "arena_twse_twt49u_rights_terms_1101_20180726_v1.zip",
        "sha256": "27a8d3aaf52ae0016dab884e20dcc919dd5be960065020c7f2a6de077d766595",
    },
    "3016:2022-04-21": {
        "path": OUTPUT / "arena_twse_rights_terms_3016_20220421_v1.zip",
        "sha256": "2d242376f6b39dfadd5169b0e7fb263143049772b40f4c6954b8823f0df5e85f",
    },
    "3016:2017-12-08": {
        "path": OUTPUT / "arena_twse_rights_terms_3016_20171208_v1.zip",
        "sha256": "f03c0d06f8266bd2d73155310462a7691672b64c75ec54e0d49c87e3a337bfc1",
    },
}
EXPECTED_PARENT_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
EXPECTED_PATH_SHA256 = "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd"
MATRIX_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"
RIGHTS_MEMBER = "rights_unknown_sample_events.csv.gz"
PRICE_MEMBER = "daily_prices_raw.csv.gz"
BENCHMARK_MEMBER = "benchmark_daily_endpoints.csv.gz"
SOURCE_EVENT_MEMBER_SHA256 = "6899255ebf2b2c77d40f1a7002478a4fb2c6ccd5ecdbdc794948b76888e08fb6"
OUTPUT_DIR = OUTPUT / "arena_twse_rights_label_candidates_20261110_v2"
OUTPUT_ZIP = OUTPUT_DIR.with_suffix(".zip")
READBACK_PATH = OUTPUT_DIR / "package_readback.json"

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


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_gzip_csv(archive: zipfile.ZipFile, member: str) -> Iterable[dict[str, str]]:
    with archive.open(member) as raw:
        with gzip.GzipFile(fileobj=raw) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="") as text:
                yield from csv.DictReader(text)


def round_bp(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def positive_decimal(value: str, label: str) -> Decimal:
    try:
        parsed = Decimal(value)
    except Exception as exc:
        raise RuntimeError(f"invalid decimal {label}: {value!r}") from exc
    if not parsed.is_finite() or parsed <= 0:
        raise RuntimeError(f"non-positive decimal {label}: {value!r}")
    return parsed


def compute_targets(
    stock_entry: Decimal,
    stock_exit: Decimal,
    price_entry: Decimal,
    price_exit: Decimal,
    tri_entry: Decimal,
    tri_exit: Decimal,
    factor: Decimal,
) -> dict[str, int]:
    with localcontext() as context:
        context.prec = 50
        stock_ratio = stock_exit / (stock_entry * factor)
        price_ratio = price_exit / price_entry
        tri_ratio = tri_exit / tri_entry
        return {
            "candidate_stock_total_return_bp": round_bp(
                (stock_ratio - Decimal(1)) * Decimal(10000)
            ),
            "candidate_benchmark_price_return_bp": round_bp(
                (price_ratio - Decimal(1)) * Decimal(10000)
            ),
            "candidate_forward_excess_return_price_index_bp": round_bp(
                (stock_ratio - price_ratio) * Decimal(10000)
            ),
            "candidate_benchmark_total_return_bp": round_bp(
                (tri_ratio - Decimal(1)) * Decimal(10000)
            ),
            "candidate_forward_excess_return_total_return_bp": round_bp(
                (stock_ratio - tri_ratio) * Decimal(10000)
            ),
        }


def package_event_terms() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, str]]]:
    terms_by_key: dict[str, dict[str, Any]] = {}
    pairs_by_sample: dict[str, dict[str, str]] = {}
    for event_key, spec in TERM_PACKAGES.items():
        path = spec["path"]
        actual_sha = sha256_file(path)
        if actual_sha != spec["sha256"]:
            raise RuntimeError(f"terms package hash mismatch: {event_key}")
        with zipfile.ZipFile(path) as archive:
            terms = json.loads(archive.read("event_terms_review.json").decode("utf-8"))
            rows = list(
                csv.DictReader(
                    io.StringIO(
                        archive.read("affected_sample_event_pairs.csv").decode("utf-8-sig")
                    )
                )
            )
        if terms.get("event_key") != event_key:
            raise RuntimeError(f"terms event key mismatch: {event_key}")
        if terms.get("qualification", {}).get("historical_pit_qualified") is not False:
            raise RuntimeError(f"unexpected PIT qualification: {event_key}")
        if len(rows) != 20:
            raise RuntimeError(f"expected 20 terms pairs for {event_key}, got {len(rows)}")
        terms_by_key[event_key] = {
            "terms": terms,
            "sha256": actual_sha,
            "path": path,
        }
        for row in rows:
            sample_id = row["sample_id"]
            if sample_id in pairs_by_sample:
                raise RuntimeError(f"duplicate event-sidecar sample id: {sample_id}")
            row["event_key"] = event_key
            row["terms_package_sha256"] = actual_sha
            row["terms_event_state"] = terms.get("qualification", {}).get(
                "event_terms_state", ""
            )
            pairs_by_sample[sample_id] = row
    if len(pairs_by_sample) != 60:
        raise RuntimeError(f"expected 60 unique event-sidecar samples, got {len(pairs_by_sample)}")
    return terms_by_key, pairs_by_sample


def main() -> None:
    if OUTPUT_DIR.exists() or OUTPUT_ZIP.exists():
        raise FileExistsError(f"Refusing to overwrite {OUTPUT_DIR} or {OUTPUT_ZIP}")
    if sha256_file(PARENT_ZIP) != EXPECTED_PARENT_SHA256:
        raise RuntimeError("pinned v8 parent hash mismatch")
    if sha256_file(PATH_ZIP) != EXPECTED_PATH_SHA256:
        raise RuntimeError("pinned raw path hash mismatch")

    terms_by_key, event_pairs = package_event_terms()
    sample_ids = set(event_pairs)
    matrix_rows: dict[str, dict[str, str]] = {}
    rights_rows: dict[str, dict[str, str]] = {}
    with zipfile.ZipFile(PARENT_ZIP) as parent:
        source_event_bytes = parent.read(RIGHTS_MEMBER)
        if sha256_bytes(source_event_bytes) != SOURCE_EVENT_MEMBER_SHA256:
            raise RuntimeError("pinned v8 rights-event member hash mismatch")
        for row in read_gzip_csv(parent, MATRIX_MEMBER):
            sample_id = row.get("sample_id", "")
            if sample_id in sample_ids:
                if sample_id in matrix_rows:
                    raise RuntimeError(f"duplicate parent sample_id: {sample_id}")
                matrix_rows[sample_id] = row
        for row in read_gzip_csv(parent, RIGHTS_MEMBER):
            sample_id = row.get("sample_id", "")
            if sample_id in sample_ids:
                if sample_id in rights_rows:
                    raise RuntimeError(f"duplicate v8 event pair sample_id: {sample_id}")
                rights_rows[sample_id] = row
    if set(matrix_rows) != sample_ids or set(rights_rows) != sample_ids:
        raise RuntimeError(
            f"parent join coverage mismatch: matrix={len(matrix_rows)}, events={len(rights_rows)}"
        )

    price_keys: set[tuple[str, str]] = set()
    benchmark_dates: set[str] = set()
    for sample_id, event in event_pairs.items():
        parent = matrix_rows[sample_id]
        if parent.get("label_status") != EXCLUDED_STATUS:
            raise RuntimeError(f"parent status changed for {sample_id}")
        if parent.get("forward_excess_return_total_return_bp"):
            raise RuntimeError(f"parent target is not blank for {sample_id}")
        if parent.get("label_available_at"):
            raise RuntimeError(f"parent maturity is unexpectedly populated for {sample_id}")
        if parent.get("scoped_action_candidate_label_status"):
            raise RuntimeError(f"existing scoped candidate overlap for {sample_id}")
        source_event = rights_rows[sample_id]
        event_key = event["event_key"]
        symbol, effective_date = event_key.split(":", 1)
        if source_event.get("symbol") != symbol or source_event.get("effective_date") != effective_date:
            raise RuntimeError(f"event identity mismatch for {sample_id}")
        if source_event.get("source_event_id") != event.get("source_event_id"):
            raise RuntimeError(f"source event id mismatch for {sample_id}")
        if source_event.get("label_status") != EXCLUDED_STATUS:
            raise RuntimeError(f"event-ledger parent status mismatch for {sample_id}")
        if source_event.get("sample_event_count") != "1":
            raise RuntimeError(f"holding window has multiple source actions: {sample_id}")
        if source_event.get("action_event_count_holding20") != "1":
            raise RuntimeError(f"holding window action count mismatch: {sample_id}")
        entry_date, exit_date = parent.get("entry_date", ""), parent.get("exit_date", "")
        if not (entry_date < effective_date <= exit_date):
            raise RuntimeError(f"event outside holding window: {sample_id}")
        if event.get("entry_date") != entry_date or event.get("exit_date") != exit_date:
            raise RuntimeError(f"terms pair dates differ from parent: {sample_id}")
        factor = positive_decimal(source_event.get("adjustment_factor", ""), "factor")
        if factor != positive_decimal(event.get("adjustment_factor", ""), "terms factor"):
            raise RuntimeError(f"action factor differs across parent and terms package: {sample_id}")
        price_keys.add((symbol, entry_date))
        price_keys.add((symbol, exit_date))
        benchmark_dates.update((entry_date, exit_date))

    price_rows: dict[tuple[str, str], dict[str, str]] = {}
    with zipfile.ZipFile(PATH_ZIP) as path_archive:
        for row in read_gzip_csv(path_archive, PRICE_MEMBER):
            key = (row.get("symbol", ""), row.get("date", ""))
            if key in price_keys:
                if key in price_rows:
                    raise RuntimeError(f"duplicate raw path price key: {key}")
                price_rows[key] = row
        if set(price_rows) != price_keys:
            raise RuntimeError(f"raw path price coverage mismatch: {len(price_rows)}/{len(price_keys)}")

    benchmark_rows: dict[str, dict[str, str]] = {}
    with zipfile.ZipFile(PARENT_ZIP) as parent:
        for row in read_gzip_csv(parent, BENCHMARK_MEMBER):
            session_date = row.get("session_date", "")
            if session_date in benchmark_dates:
                if session_date in benchmark_rows:
                    raise RuntimeError(f"duplicate benchmark date: {session_date}")
                benchmark_rows[session_date] = row
    if set(benchmark_rows) != benchmark_dates:
        raise RuntimeError(f"benchmark date coverage mismatch: {len(benchmark_rows)}/{len(benchmark_dates)}")

    candidate_rows: list[dict[str, Any]] = []
    event_counts: Counter[str] = Counter()
    for sample_id, event in sorted(event_pairs.items()):
        parent = matrix_rows[sample_id]
        source_event = rights_rows[sample_id]
        event_key = event["event_key"]
        symbol = parent["symbol"]
        entry_date = parent["entry_date"]
        exit_date = parent["exit_date"]
        entry = price_rows[(symbol, entry_date)]
        exit_row = price_rows[(symbol, exit_date)]
        for side, row in (("entry", entry), ("exit", exit_row)):
            if row.get("raw_ohlc_status") != "complete_positive_raw_ohlc":
                raise RuntimeError(f"raw OHLC not complete for {side} {sample_id}")
        entry_stock = positive_decimal(entry["open_raw_unadjusted"], "entry open")
        exit_stock = positive_decimal(exit_row["open_raw_unadjusted"], "exit open")
        entry_benchmark = benchmark_rows[entry_date]
        exit_benchmark = benchmark_rows[exit_date]
        entry_index = positive_decimal(entry_benchmark["taiex_price_index_open"], "entry price index open")
        exit_index = positive_decimal(exit_benchmark["taiex_price_index_open"], "exit price index open")
        entry_tri = positive_decimal(
            entry_benchmark["total_return_index_open_proxy"], "entry TRI open proxy"
        )
        exit_tri = positive_decimal(
            exit_benchmark["total_return_index_open_proxy"], "exit TRI open proxy"
        )
        factor = positive_decimal(source_event["adjustment_factor"], "action factor")
        targets = compute_targets(
            entry_stock, exit_stock, entry_index, exit_index, entry_tri, exit_tri, factor
        )
        event_terms = terms_by_key[event_key]["terms"]
        maturity = f"{exit_date}T09:05:00+08:00"
        if not parent.get("decision_at") or parent["decision_at"] >= f"{entry_date}T09:05:00+08:00":
            raise RuntimeError(f"decision time is not before entry for {sample_id}")
        if parent.get("exit_date") != event.get("exit_date"):
            raise RuntimeError(f"exit date mismatch for {sample_id}")
        candidate_rows.append(
            {
                "sample_id": sample_id,
                "decision_date": parent["decision_date"],
                "decision_at": parent["decision_at"],
                "symbol": symbol,
                "entry_date": entry_date,
                "exit_date": exit_date,
                "event_key": event_key,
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
                "terms_package_sha256": event["terms_package_sha256"],
                "terms_event_state": event["terms_event_state"],
                "historical_pit_qualified": False,
            }
        )
        event_counts[event_key] += 1

    expected_event_counts = Counter(
        {"1101:2018-07-26": 20, "3016:2022-04-21": 20, "3016:2017-12-08": 20}
    )
    if len(candidate_rows) != 60 or event_counts != expected_event_counts:
        raise RuntimeError(f"candidate event counts mismatch: {dict(event_counts)}")

    OUTPUT_DIR.mkdir(parents=True)
    candidate_path = OUTPUT_DIR / "twse_rights_label_candidates.csv"
    with candidate_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=PAIR_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(candidate_rows)
    source_dir = OUTPUT_DIR / "sources"
    source_dir.mkdir()
    source_member_hashes: dict[str, str] = {}
    for event_key, spec in TERM_PACKAGES.items():
        filename = event_key.replace(":", "_") + "_terms.zip"
        target = source_dir / filename
        shutil.copyfile(spec["path"], target)
        source_member_hashes[f"sources/{filename}"] = sha256_file(target)
    readme = (
        "# TWSE rights-window label candidates v2\n\n"
        "This sidecar contains 60 recomputed, event-scoped gross-return label candidates: 20 for 1101/2018-07-26, 20 for 3016/2022-04-21, and 20 for 3016/2017-12-08. Each window has one verified action event; all required stock open endpoints and matching benchmark dates were present in the pinned source packages.\n\n"
        "Formula: `exit_open / (entry_open * action_factor_product)` compared with the TAIEX total-return-index open proxy ratio; Decimal precision 50, integer bp rounded with ROUND_HALF_EVEN. Maturity is the existing T+21 open time (`exit_date` 09:05 +08:00).\n\n"
        "The source v8 archive and E0-E3 v4 remain unchanged. Parent rows remain excluded in v8; this sidecar is research-only, not PIT-qualified, and adds zero formally eligible labels. Global action coverage and label comparability remain false.\n"
    )
    (OUTPUT_DIR / "README.md").write_text(readme, encoding="utf-8")
    members_before_manifest = sorted(
        path for path in OUTPUT_DIR.rglob("*") if path.is_file()
    )
    member_hashes = {
        path.relative_to(OUTPUT_DIR).as_posix(): {
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
        for path in members_before_manifest
    }
    manifest = {
        "schema_version": "baldr.arena.twse_rights_label_candidates.v2",
        "parent_v8_archive_sha256": EXPECTED_PARENT_SHA256,
        "raw_forward_path_archive_sha256": EXPECTED_PATH_SHA256,
        "rights_unknown_event_member_sha256": SOURCE_EVENT_MEMBER_SHA256,
        "terms_packages": {
            key: {"archive_sha256": value["sha256"]}
            for key, value in TERM_PACKAGES.items()
        },
        "counts": {
            "candidate_rows": len(candidate_rows),
            "unique_samples": len({row["sample_id"] for row in candidate_rows}),
            "candidate_rows_by_event": dict(event_counts),
            "single_action_windows": len(candidate_rows),
            "stock_price_endpoints_expected": len(price_keys),
            "stock_price_endpoints_found": len(price_rows),
            "benchmark_dates_expected": len(benchmark_dates),
            "benchmark_dates_found": len(benchmark_rows),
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
        "formula": "exit_open / (entry_open * action_factor_product), compared with benchmark total_return_index_open_proxy exit/entry; Decimal precision 50; integer bp ROUND_HALF_EVEN",
        "maturity": "exit_date T+21 open at 09:05 Asia/Taipei; candidate maturity copied from the parent sample window rule",
        "members": member_hashes,
    }
    (OUTPUT_DIR / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    archive_hashes = dict(member_hashes)
    archive_hashes["manifest.json"] = {
        "bytes": (OUTPUT_DIR / "manifest.json").stat().st_size,
        "sha256": sha256_file(OUTPUT_DIR / "manifest.json"),
    }
    with zipfile.ZipFile(
        OUTPUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as archive:
        for path in sorted(path for path in OUTPUT_DIR.rglob("*") if path.is_file()):
            archive.write(path, path.relative_to(OUTPUT_DIR).as_posix())

    with zipfile.ZipFile(OUTPUT_ZIP) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("candidate ZIP CRC verification failed")
        for member, expected in archive_hashes.items():
            data = archive.read(member)
            if len(data) != expected["bytes"] or sha256_bytes(data) != expected["sha256"]:
                raise RuntimeError(f"candidate ZIP member mismatch: {member}")
        readback_rows = list(
            csv.DictReader(
                io.StringIO(
                    archive.read("twse_rights_label_candidates.csv").decode("utf-8-sig")
                )
            )
        )
        if len(readback_rows) != 60 or len({row["sample_id"] for row in readback_rows}) != 60:
            raise RuntimeError("candidate ZIP row count/unique sample readback mismatch")
        for row in readback_rows:
            targets = compute_targets(
                positive_decimal(row["entry_stock_open_raw"], "readback entry stock"),
                positive_decimal(row["exit_stock_open_raw"], "readback exit stock"),
                positive_decimal(row["entry_taiex_price_index_open"], "readback entry index"),
                positive_decimal(row["exit_taiex_price_index_open"], "readback exit index"),
                positive_decimal(row["entry_taiex_total_return_open_proxy"], "readback entry TRI"),
                positive_decimal(row["exit_taiex_total_return_open_proxy"], "readback exit TRI"),
                positive_decimal(row["candidate_stock_action_factor_product_decimal"], "readback factor"),
            )
            if any(str(targets[key]) != row[key] for key in targets):
                raise RuntimeError(f"candidate formula readback mismatch: {row['sample_id']}")
            if row["parent_label_status"] != EXCLUDED_STATUS:
                raise RuntimeError(f"candidate parent status changed: {row['sample_id']}")
            if row["candidate_label_available_at"] != f"{row['exit_date']}T09:05:00+08:00":
                raise RuntimeError(f"candidate maturity mismatch: {row['sample_id']}")

    readback = {
        "status": "passed",
        "artifact": str(OUTPUT_ZIP.relative_to(ROOT)).replace("\\", "/"),
        "artifact_bytes": OUTPUT_ZIP.stat().st_size,
        "artifact_sha256": sha256_file(OUTPUT_ZIP),
        "parent_v8_archive_sha256": sha256_file(PARENT_ZIP),
        "raw_forward_path_archive_sha256": sha256_file(PATH_ZIP),
        "candidate_rows": len(candidate_rows),
        "unique_samples": len({row["sample_id"] for row in candidate_rows}),
        "candidate_rows_by_event": dict(event_counts),
        "stock_price_endpoints_found": len(price_rows),
        "benchmark_dates_found": len(benchmark_rows),
        "formal_label_eligible_rows_added": 0,
        "parent_rows_or_maturity_changed": False,
        "zip_crc_verified": True,
        "candidate_formula_readback_verified": True,
        "nested_terms_archive_hashes": source_member_hashes,
    }
    (OUTPUT_DIR / "package_readback.json").write_text(
        json.dumps(readback, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(readback, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
