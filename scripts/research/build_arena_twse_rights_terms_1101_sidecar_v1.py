"""Build a read-only, event-scoped TWSE rights-terms research sidecar.

The package preserves the immutable v8 parent and records issuer terms for
TWSE 1101's 2018-07-26 ex-right/ex-dividend event. It never changes labels,
features, maturity timestamps, or database records.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import shutil
import zipfile
from decimal import Decimal, ROUND_DOWN
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output"
CAPTURE_DIR = OUTPUT / "arena_twse_twt49u_rights_detail_review_20261109_1101_v1"
PARENT_ZIP = (
    OUTPUT
    / "ml_arena_liquid150_open_recovered_20261109_v8"
    / "arena_liquid150_full_candidate_matrix_v8.zip"
)
PACKAGE_DIR = OUTPUT / "arena_twse_twt49u_rights_terms_1101_20180726_v1"
PACKAGE_ZIP = PACKAGE_DIR.with_suffix(".zip")
READBACK_PATH = PACKAGE_DIR / "package_readback.json"

EXPECTED_PARENT_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
EXPECTED_EVENT_ID = (
    "sha256:e9fad9e3df84de0e2d6772b894c348f2b2f20c1e30ce4ea8f761ef2ea1db632a"
)
EVENT_SYMBOL = "1101"
EVENT_DATE = "2018-07-26"
SOURCE_MEMBER = "rights_unknown_sample_events.csv.gz"
RAW_NAMES = (
    "twse_twt48u_20180726.response",
    "twse_twt49u_20180726.response",
    "twse_twt48u_range_20180726.response",
    "tcc_dividend_history.response",
    "twse_twt49u_html_20180726.response",
    "issuer_1101_2017_annual_report.pdf",
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, payload: Any) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def read_event_rows() -> tuple[list[str], list[dict[str, str]], str]:
    with zipfile.ZipFile(PARENT_ZIP) as archive:
        source_member_bytes = archive.read(SOURCE_MEMBER)
        with gzip.GzipFile(fileobj=io.BytesIO(source_member_bytes)) as gzip_stream:
            with io.TextIOWrapper(
                gzip_stream, encoding="utf-8-sig", newline=""
            ) as text_stream:
                reader = csv.DictReader(text_stream)
                fields = reader.fieldnames
                if not fields:
                    raise RuntimeError("v8 source-event member has no header")
                rows = [
                    row
                    for row in reader
                    if row.get("symbol") == EVENT_SYMBOL
                    and row.get("effective_date") == EVENT_DATE
                ]
    return fields, rows, sha256_bytes(source_member_bytes)


def main() -> None:
    if PACKAGE_DIR.exists() or PACKAGE_ZIP.exists():
        raise FileExistsError(
            "Refusing to overwrite existing sidecar package: "
            f"{PACKAGE_DIR} or {PACKAGE_ZIP}"
        )
    if sha256_file(PARENT_ZIP) != EXPECTED_PARENT_SHA256:
        raise RuntimeError("Pinned v8 parent ZIP hash does not match")

    capture_manifest = json.loads(
        (CAPTURE_DIR / "manifest.json").read_text(encoding="utf-8")
    )
    capture_records = {item["path"]: item for item in capture_manifest["requests"]}
    for name in RAW_NAMES:
        source = CAPTURE_DIR / "raw" / name
        if not source.is_file():
            raise FileNotFoundError(source)
        expected = capture_records[f"raw/{name}"]["sha256"]
        if sha256_file(source) != expected:
            raise RuntimeError(f"Capture hash mismatch: {source}")

    fields, pairs, source_event_member_sha256 = read_event_rows()
    if len(pairs) != 20:
        raise RuntimeError(f"Expected 20 affected v8 pairs, found {len(pairs)}")
    if len({row["sample_id"] for row in pairs}) != 20:
        raise RuntimeError("Affected sample IDs are not unique")
    if {row["source_event_id"] for row in pairs} != {EXPECTED_EVENT_ID}:
        raise RuntimeError("Affected rows do not share the pinned event ID")
    if {row["label_status"] for row in pairs} != {
        "excluded_rights_consideration_unknown_in_holding_window"
    }:
        raise RuntimeError("Unexpected parent label status in affected pairs")
    if {row["adjustment_factor"] for row in pairs} != {
        "0.8787139689578713968957871397"
    }:
        raise RuntimeError("Unexpected parent adjustment factor")

    twse_payload = json.loads(
        (CAPTURE_DIR / "raw" / "twse_twt49u_20180726.response").read_text(
            encoding="utf-8-sig"
        )
    )
    twse_fields = twse_payload["fields"]
    twse_rows = [
        dict(zip(twse_fields, row))
        for row in twse_payload["data"]
        if len(row) == len(twse_fields) and row[1] == EVENT_SYMBOL
    ]
    if len(twse_rows) != 1:
        raise RuntimeError("Expected one TWSE TWT49U row for symbol 1101")
    twse_row = twse_rows[0]
    if twse_row["除權息前收盤價"] != "45.10" or twse_row["除權息參考價"] != "39.63":
        raise RuntimeError("TWSE TWT49U prices differ from reviewed evidence")
    if twse_row["權/息"] != "權息" or twse_row["詳細資料"] != "1101,20180726":
        raise RuntimeError("TWSE TWT49U event key/type differs from reviewed evidence")

    cash_dividend = Decimal("1.50")
    stock_dividend_ntd_per_share = Decimal("1.00")
    par_value = Decimal("10.00")
    stock_ratio = stock_dividend_ntd_per_share / par_value
    theoretical_reference = (
        Decimal(twse_row["除權息前收盤價"]) - cash_dividend
    ) / (Decimal(1) + stock_ratio)
    theoretical_6dp_truncated = theoretical_reference.quantize(
        Decimal("0.000001"), rounding=ROUND_DOWN
    )
    right_dividend_value = (
        Decimal(twse_row["除權息前收盤價"]) - theoretical_6dp_truncated
    )
    factor = Decimal(twse_row["除權息參考價"]) / Decimal(
        twse_row["除權息前收盤價"]
    )
    if theoretical_6dp_truncated != Decimal("39.636363"):
        raise RuntimeError("Issuer terms do not reproduce reviewed reference price")
    if right_dividend_value != Decimal(twse_row["權值+息值"]):
        raise RuntimeError("Theoretical right/dividend value differs from TWSE row")
    if factor != Decimal(pairs[0]["adjustment_factor"]):
        raise RuntimeError("Published factor differs from v8 event factor")

    PACKAGE_DIR.mkdir(parents=True)
    raw_dir = PACKAGE_DIR / "raw"
    raw_dir.mkdir()
    for name in RAW_NAMES:
        shutil.copyfile(CAPTURE_DIR / "raw" / name, raw_dir / name)
    shutil.copyfile(CAPTURE_DIR / "manifest.json", PACKAGE_DIR / "source_capture_manifest.json")

    pair_fields = fields + ["review_event_terms_state"]
    pairs_path = PACKAGE_DIR / "affected_sample_event_pairs.csv"
    with pairs_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=pair_fields, extrasaction="ignore")
        writer.writeheader()
        for row in pairs:
            output_row = dict(row)
            output_row["review_event_terms_state"] = "issuer_terms_verified_candidate_only"
            writer.writerow(output_row)

    terms = {
        "schema_version": "baldr.arena.twse_rights_terms_review.v1",
        "event_key": f"{EVENT_SYMBOL}:{EVENT_DATE}",
        "source_event_id": EXPECTED_EVENT_ID,
        "event_type": "TWSE TWT49U 權息",
        "terms": {
            "cash_dividend_ntd_per_share": "1.50",
            "stock_dividend_ntd_per_share": "1.00",
            "par_value_ntd_per_share": "10.00",
            "implied_new_shares_per_existing_share": "0.10",
            "issuer_report_says_employee_reward_distributed_in_stock": False,
        },
        "official_twse_row": {
            "pre_event_close_ntd": twse_row["除權息前收盤價"],
            "published_reference_price_ntd": twse_row["除權息參考價"],
            "published_right_and_dividend_value_ntd": twse_row["權值+息值"],
            "detail_key": twse_row["詳細資料"],
            "formula_page": "https://www.twse.com.tw/zh/announcement/ex-right/twt49u.html",
        },
        "reconciliation": {
            "formula": "(pre_event_close - cash_dividend) / (1 + stock_dividend_ntd_per_share / par_value)",
            "theoretical_reference_price_ntd_decimal": str(theoretical_reference),
            "theoretical_reference_price_ntd_truncated_6dp": str(theoretical_6dp_truncated),
            "theoretical_right_and_dividend_value_ntd": str(right_dividend_value),
            "published_reference_price_factor": str(factor),
            "matches_v8_event_factor": True,
        },
        "official_sources": [
            {
                "title": "Taiwan Cement 2017 Annual Report",
                "url": "https://media.taiwancement.com/web_tcc/en/report/annual/2017%20Annual.pdf",
                "local_capture": "raw/issuer_1101_2017_annual_report.pdf",
                "evidence": "Sections 4.7 and 4.8.3: proposed cash dividend NT$1.50/share, stock dividend NT$1.00/share; the report states no employee reward was distributed in stock.",
            },
            {
                "title": "TCC Dividend Distribution",
                "url": "https://www.tccgroupholdings.com/en/dividend",
                "local_capture": "raw/tcc_dividend_history.response",
                "evidence": "Official page lists 2017 cash dividend NT$1.50 and stock dividend NT$1.00, ex-right/ex-dividend date 2018-07-26, payment date 2018-08-24. Direct local request returned HTTP 403; this saved response records access status only.",
            },
            {
                "title": "TWSE TWT49U historical row",
                "url": "https://www.twse.com.tw/exchangeReport/TWT49U?response=json&startDate=20180726&endDate=20180726",
                "local_capture": "raw/twse_twt49u_20180726.response",
                "evidence": "Exact 2018-07-26 row for 1101 with pre-close 45.10, reference 39.63, right+dividend value 5.463637, and detail key 1101,20180726.",
            },
        ],
        "affected_parent_rows": {
            "count": len(pairs),
            "unique_samples": len({row["sample_id"] for row in pairs}),
            "parent_label_status": pairs[0]["label_status"],
            "parent_adjustment_factor": pairs[0]["adjustment_factor"],
            "parent_label_or_maturity_changed": False,
        },
        "qualification": {
            "event_terms_state": "issuer_terms_verified_candidate_only",
            "parent_status_changed": False,
            "target_recalculated": False,
            "label_eligible_rows_added": 0,
            "global_source_action_coverage_complete": False,
            "global_label_comparability_gate_passed": False,
            "historical_pit_qualified": False,
        },
    }
    write_json(PACKAGE_DIR / "event_terms_review.json", terms)
    (PACKAGE_DIR / "README.md").write_text(
        "# TWSE 1101 / 2018-07-26 rights-terms review\n\n"
        "Event-scoped research sidecar. The exact issuer terms reconcile to the official TWSE TWT49U reference row. "
        "Twenty v8 sample-event pairs are mapped without changing their parent status, target values, maturity, or eligibility. "
        "This sidecar does not establish global action coverage, label comparability, PIT status, or permission for cloud use.\n\n"
        "The `TWT48U` date-query responses are retained to show the endpoint limitation: historical date parameters return the same current preview response. "
        "Historical terms were verified from the issuer annual report/dividend page and the public historical TWT49U row. "
        "The direct issuer-page capture returned HTTP 403 and is included only as access evidence.\n",
        encoding="utf-8",
    )

    package_files = sorted(
        path for path in PACKAGE_DIR.rglob("*") if path.is_file()
    )
    member_hashes = {
        path.relative_to(PACKAGE_DIR).as_posix(): {
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
        for path in package_files
    }
    package_manifest = {
        "schema_version": "baldr.arena.twse_rights_terms_package.v1",
        "event_key": f"{EVENT_SYMBOL}:{EVENT_DATE}",
        "parent_zip": str(PARENT_ZIP.relative_to(ROOT)).replace("\\", "/"),
        "parent_zip_sha256": EXPECTED_PARENT_SHA256,
        "source_event_member_sha256": source_event_member_sha256,
        "affected_sample_event_pairs": len(pairs),
        "label_eligible_rows_added": 0,
        "members": member_hashes,
    }
    write_json(PACKAGE_DIR / "manifest.json", package_manifest)

    archive_member_hashes = dict(member_hashes)
    archive_member_hashes["manifest.json"] = {
        "bytes": (PACKAGE_DIR / "manifest.json").stat().st_size,
        "sha256": sha256_file(PACKAGE_DIR / "manifest.json"),
    }
    with zipfile.ZipFile(PACKAGE_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(path for path in PACKAGE_DIR.rglob("*") if path.is_file()):
            archive.write(path, path.relative_to(PACKAGE_DIR).as_posix())

    with zipfile.ZipFile(PACKAGE_ZIP) as archive:
        bad_member = archive.testzip()
        if bad_member is not None:
            raise RuntimeError(f"ZIP CRC failure in {bad_member}")
        for member, expected in archive_member_hashes.items():
            data = archive.read(member)
            if len(data) != expected["bytes"] or sha256_bytes(data) != expected["sha256"]:
                raise RuntimeError(f"ZIP readback mismatch: {member}")
        readback_pairs = list(
            csv.DictReader(io.StringIO(archive.read("affected_sample_event_pairs.csv").decode("utf-8-sig")))
        )
        if len(readback_pairs) != 20:
            raise RuntimeError("Packaged pair count changed during archive readback")
        if any(
            row["label_status"] != "excluded_rights_consideration_unknown_in_holding_window"
            for row in readback_pairs
        ):
            raise RuntimeError("Packaged parent statuses changed during readback")

    readback = {
        "status": "passed",
        "artifact": str(PACKAGE_ZIP.relative_to(ROOT)).replace("\\", "/"),
        "artifact_bytes": PACKAGE_ZIP.stat().st_size,
        "artifact_sha256": sha256_file(PACKAGE_ZIP),
        "parent_zip_sha256": sha256_file(PARENT_ZIP),
        "zip_member_count": len(archive_member_hashes),
        "affected_sample_event_pairs": len(pairs),
        "unique_samples": 20,
        "label_eligible_rows_added": 0,
        "parent_labels_or_maturity_changed": False,
        "all_manifest_member_hashes_verified": True,
        "zip_crc_verified": True,
    }
    write_json(READBACK_PATH, readback)
    print(json.dumps(readback, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
