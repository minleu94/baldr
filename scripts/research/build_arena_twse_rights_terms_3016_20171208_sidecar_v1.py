"""Build the immutable-parent source review for TWSE 3016 / 2017-12-08."""

from __future__ import annotations

import csv
import gzip
import hashlib
import html
import io
import json
import re
import shutil
import zipfile
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output"
CAPTURE_DIR = OUTPUT / "arena_twse_rights_terms_review_3016_20171208_v1"
PARENT_ZIP = (
    OUTPUT
    / "ml_arena_liquid150_open_recovered_20261109_v8"
    / "arena_liquid150_full_candidate_matrix_v8.zip"
)
PACKAGE_DIR = OUTPUT / "arena_twse_rights_terms_3016_20171208_v1"
PACKAGE_ZIP = PACKAGE_DIR.with_suffix(".zip")
READBACK_PATH = PACKAGE_DIR / "package_readback.json"

EXPECTED_PARENT_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
EXPECTED_SOURCE_MEMBER_SHA256 = "6899255ebf2b2c77d40f1a7002478a4fb2c6ccd5ecdbdc794948b76888e08fb6"
EXPECTED_EVENT_ID = "sha256:96805d1fbbdd161ebd64f30c60604152d7f2ab3568266d8269589b5e40d60520"
EXPECTED_FACTOR = "0.9927899686520376175548589342"
EVENT_SYMBOL = "3016"
EVENT_DATE = "2017-12-08"
SOURCE_MEMBER = "rights_unknown_sample_events.csv.gz"
RAW_NAMES = (
    "twse_twt49u_3016_20171208.response",
    "mops_3016_roc106_announcement_list.html",
    "mops_3016_20171122_145217_detail.html",
    "mops_3016_20171201_155135_detail.html",
    "issuer_3016_2017_prospectus.pdf",
)
EXCLUDED_STATUS = "excluded_rights_consideration_unknown_in_holding_window"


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


def html_text(raw: bytes) -> str:
    decoded = raw.decode("utf-8", errors="replace")
    text = re.sub(r"(?is)<script\b.*?</script>|<style\b.*?</style>", " ", decoded)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def read_event_rows() -> tuple[list[str], list[dict[str, str]], str]:
    with zipfile.ZipFile(PARENT_ZIP) as archive:
        source_member_bytes = archive.read(SOURCE_MEMBER)
        with gzip.GzipFile(fileobj=io.BytesIO(source_member_bytes)) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="") as text:
                reader = csv.DictReader(text)
                if not reader.fieldnames:
                    raise RuntimeError("v8 source-event member has no header")
                rows = [
                    row
                    for row in reader
                    if row.get("symbol") == EVENT_SYMBOL
                    and row.get("effective_date") == EVENT_DATE
                ]
                fields = list(reader.fieldnames)
    return fields, rows, sha256_bytes(source_member_bytes)


def main() -> None:
    if PACKAGE_DIR.exists() or PACKAGE_ZIP.exists():
        raise FileExistsError(f"Refusing to overwrite {PACKAGE_DIR} or {PACKAGE_ZIP}")
    if sha256_file(PARENT_ZIP) != EXPECTED_PARENT_SHA256:
        raise RuntimeError("Pinned v8 parent ZIP hash does not match")

    capture_manifest_path = CAPTURE_DIR / "capture_manifest.json"
    capture_manifest = json.loads(capture_manifest_path.read_text(encoding="utf-8"))
    if capture_manifest.get("event_key") != f"{EVENT_SYMBOL}:{EVENT_DATE}":
        raise RuntimeError("Capture manifest event key mismatch")
    capture_records = {item["response_path"]: item for item in capture_manifest["requests"]}
    for name in RAW_NAMES:
        source = CAPTURE_DIR / "raw" / name
        if not source.is_file():
            raise FileNotFoundError(source)
        expected = capture_records[f"raw/{name}"]["response_sha256"]
        if sha256_file(source) != expected:
            raise RuntimeError(f"Capture hash mismatch: {source}")

    fields, pairs, source_member_sha256 = read_event_rows()
    if source_member_sha256 != EXPECTED_SOURCE_MEMBER_SHA256:
        raise RuntimeError("Pinned v8 source-event member hash mismatch")
    if len(pairs) != 20 or len({row.get("sample_id") for row in pairs}) != 20:
        raise RuntimeError(f"Expected 20 unique affected samples, got {len(pairs)}")
    if {row.get("source_event_id") for row in pairs} != {EXPECTED_EVENT_ID}:
        raise RuntimeError("Unexpected source-event identity")
    if {row.get("label_status") for row in pairs} != {EXCLUDED_STATUS}:
        raise RuntimeError("Unexpected parent label status")
    if {row.get("adjustment_factor") for row in pairs} != {EXPECTED_FACTOR}:
        raise RuntimeError("Unexpected v8 parent adjustment factor")
    if any(
        not (row.get("entry_date", "") < EVENT_DATE <= row.get("exit_date", ""))
        or row.get("sample_event_count") != "1"
        or row.get("action_event_count_holding20") != "1"
        for row in pairs
    ):
        raise RuntimeError("At least one affected sample window does not match the event")

    twse_payload = json.loads(
        (CAPTURE_DIR / "raw" / RAW_NAMES[0]).read_text(encoding="utf-8-sig")
    )
    twse_rows = [
        dict(zip(twse_payload["fields"], row))
        for row in twse_payload["data"]
        if len(row) == len(twse_payload["fields"]) and row[1] == EVENT_SYMBOL
    ]
    if len(twse_rows) != 1:
        raise RuntimeError("Expected one TWSE TWT49U row for 3016")
    twse_row = twse_rows[0]
    expected_twse = {
        "資料日期": "106年12月08日",
        "股票名稱": "嘉晶",
        "除權息前收盤價": "31.90",
        "除權息參考價": "31.67",
        "權值+息值": "0.229591",
        "權/息": "權",
        "詳細資料": "3016,20171208",
    }
    for field, expected in expected_twse.items():
        if twse_row.get(field) != expected:
            raise RuntimeError(f"TWSE row mismatch for {field}: {twse_row.get(field)!r}")

    list_text = html_text((CAPTURE_DIR / "raw" / RAW_NAMES[1]).read_bytes())
    initial_notice = html_text((CAPTURE_DIR / "raw" / RAW_NAMES[2]).read_bytes())
    price_notice = html_text((CAPTURE_DIR / "raw" / RAW_NAMES[3]).read_bytes())
    prospectus_bytes = (CAPTURE_DIR / "raw" / RAW_NAMES[4]).read_bytes()
    if not prospectus_bytes.startswith(b"%PDF-"):
        raise RuntimeError("Issuer prospectus capture is not a PDF")
    for key in ("106/11/22", "106/12/01"):
        if key not in list_text:
            raise RuntimeError(f"MOPS issuer list missing announcement date {key}")
    initial_compact = re.sub(r"\s+", "", initial_notice)
    price_compact = re.sub(r"\s+", "", price_notice)
    required_initial_terms = (
        "30,000,000股",
        "每股面額:新台幣10元",
        "3,000,000股由本公司員工承購",
        "24,000,000股，由原股東",
        "3,000,000股採公開申購",
        "106/12/16",
    )
    if not all(term in initial_compact for term in required_initial_terms):
        raise RuntimeError("MOPS initial notice terms failed exact text checks")
    if "每股新台幣29.80元" not in price_compact:
        raise RuntimeError("MOPS price supplement does not state NT$29.80")

    # The issuer prospectus states 244,401,315 issued shares on 2017-12-01;
    # its page text was manually source-reviewed and the exact PDF bytes are pinned.
    prior_shares = Decimal("244401315")
    new_shares = Decimal("30000000")
    issue_price = Decimal("29.80")
    preclose = Decimal(twse_row["除權息前收盤價"])
    new_share_ratio = new_shares / prior_shares
    theoretical_reference = (preclose + issue_price * new_share_ratio) / (
        Decimal(1) + new_share_ratio
    )
    theoretical_right_value = preclose - theoretical_reference
    if theoretical_reference.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) != Decimal(
        twse_row["除權息參考價"]
    ):
        raise RuntimeError("Cash-increase formula does not reproduce TWSE reference price")
    if theoretical_right_value.quantize(
        Decimal("0.000001"), rounding=ROUND_HALF_UP
    ) != Decimal(twse_row["權值+息值"]):
        raise RuntimeError("Cash-increase formula does not reproduce TWSE right value")
    published_factor = Decimal(twse_row["除權息參考價"]) / preclose
    if published_factor != Decimal(EXPECTED_FACTOR):
        raise RuntimeError("Published TWSE price factor does not match v8 parent")

    PACKAGE_DIR.mkdir(parents=True)
    raw_dir = PACKAGE_DIR / "raw"
    raw_dir.mkdir()
    for name in RAW_NAMES:
        shutil.copyfile(CAPTURE_DIR / "raw" / name, raw_dir / name)
    shutil.copyfile(capture_manifest_path, PACKAGE_DIR / "source_capture_manifest.json")

    pair_fields = fields + ["review_event_terms_state"]
    pairs_path = PACKAGE_DIR / "affected_sample_event_pairs.csv"
    with pairs_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=pair_fields, extrasaction="ignore")
        writer.writeheader()
        for parent_row in pairs:
            row = dict(parent_row)
            row["review_event_terms_state"] = "issuer_terms_and_factor_verified_candidate_only"
            writer.writerow(row)

    source_refs = [
        {
            "title": "MOPS 3016 announcement list, ROC year 106",
            "url": "https://mopsov.twse.com.tw/mops/web/ajax_t05st01?TYPEK=all&co_id=3016&encodeURIComponent=1&firstin=1&inpuType=co_id&off=1&step=1&year=106",
            "local_capture": "raw/mops_3016_roc106_announcement_list.html",
        },
        {
            "title": "MOPS 2017-11-22 cash-increase subscription record-date notice",
            "url": "https://mopsov.twse.com.tw/mops/web/ajax_t05st01",
            "request_body": "firstin=true&TYPEK=sii&co_id=3016&spoke_date=20171122&spoke_time=145217&seq_no=1&step=2",
            "local_capture": "raw/mops_3016_20171122_145217_detail.html",
        },
        {
            "title": "MOPS 2017-12-01 cash-increase issue-price supplement",
            "url": "https://mopsov.twse.com.tw/mops/web/ajax_t05st01",
            "request_body": "firstin=true&TYPEK=sii&co_id=3016&spoke_date=20171201&spoke_time=155135&seq_no=1&step=2",
            "local_capture": "raw/mops_3016_20171201_155135_detail.html",
        },
        {
            "title": "Episil 2017 cash-increase prospectus",
            "url": "https://www.epi.episil.com/uploads/03_investment/Financial_Statements/2017-Prospectus.pdf",
            "local_capture": "raw/issuer_3016_2017_prospectus.pdf",
            "reviewed_fields": {
                "shares_outstanding_as_of": "2017-12-01",
                "issued_common_shares": 244401315,
                "planned_cash_increase_shares": 30000000,
                "issue_price_ntd": "29.80",
            },
        },
        {
            "title": "TWSE TWT49U historical rights result",
            "url": "https://www.twse.com.tw/exchangeReport/TWT49U?response=json&startDate=20171208&endDate=20171208",
            "local_capture": "raw/twse_twt49u_3016_20171208.response",
        },
    ]
    terms = {
        "schema_version": "baldr.arena.twse_cash_increase_terms_review.v1",
        "event_key": f"{EVENT_SYMBOL}:{EVENT_DATE}",
        "source_event_id": EXPECTED_EVENT_ID,
        "event_type": "TWSE TWT49U 權",
        "mops_detail_keys": [
            "TYPEK=sii;co_id=3016;spoke_date=20171122;spoke_time=145217;seq_no=1",
            "TYPEK=sii;co_id=3016;spoke_date=20171201;spoke_time=155135;seq_no=1",
        ],
        "issuer_terms": {
            "issue_type": "cash capital increase",
            "total_new_shares": 30000000,
            "par_value_ntd_per_share": "10",
            "issue_price_ntd_per_share": "29.80",
            "existing_shareholder_allocation_pct": "80",
            "existing_shareholder_allocation_shares": 24000000,
            "employee_allocation_pct": "10",
            "employee_allocation_shares": 3000000,
            "public_underwriting_pct": "10",
            "public_underwriting_shares": 3000000,
            "record_date": "2017-12-16",
            "issued_common_shares_before_increase": int(prior_shares),
            "issued_common_shares_as_of": "2017-12-01",
            "formula_share_ratio_total_new_shares_over_prior_shares": str(new_share_ratio),
            "theoretical_reference_price_ntd": str(theoretical_reference),
            "theoretical_right_value_ntd": str(theoretical_right_value),
            "formula_matches_twse_rounded_reference_and_right_value": True,
            "employee_stock_bonus_to_capital_quantity": "not stated in captured terms",
        },
        "official_twse_row": {
            "pre_event_close_ntd": twse_row["除權息前收盤價"],
            "published_reference_price_ntd": twse_row["除權息參考價"],
            "published_right_value_ntd": twse_row["權值+息值"],
            "published_price_factor": str(published_factor),
            "detail_key": twse_row["詳細資料"],
        },
        "affected_parent_rows": {
            "count": len(pairs),
            "unique_samples": len({row["sample_id"] for row in pairs}),
            "sample_ids": sorted(row["sample_id"] for row in pairs),
            "parent_label_status": pairs[0]["label_status"],
            "parent_adjustment_factor": pairs[0]["adjustment_factor"],
            "parent_label_or_maturity_changed": False,
        },
        "official_sources": source_refs,
        "qualification": {
            "event_terms_state": "issuer_terms_and_factor_verified_candidate_only",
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
        "# TWSE 3016 / 2017-12-08 cash-increase rights review\n\n"
        "TWSE TWT49U reports a 2017-12-08 ex-right event with NT$31.90 pre-close, NT$31.67 reference price, and NT$0.229591 right value. The MOPS 2017-11-22 and 2017-12-01 notices report a 30,000,000-share capital increase at NT$29.80, allocated 80% to existing shareholders, 10% to employees, and 10% to public underwriting. The issuer's 2017 prospectus states 244,401,315 issued common shares as of 2017-12-01.\n\n"
        "Using total new shares divided by pre-issue shares reproduces the rounded TWSE reference price and right value; the published TWSE price factor matches the pinned v8 factor. Twenty exact immutable v8 sample-event pairs are mapped across overlapping holding windows. This source sidecar does not alter any excluded parent target or maturity and adds zero formally eligible labels. Historical PIT, global action coverage, and label-comparability gates remain false.\n",
        encoding="utf-8",
    )

    package_files = sorted(path for path in PACKAGE_DIR.rglob("*") if path.is_file())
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
        "source_event_member_sha256": source_member_sha256,
        "affected_sample_event_pairs": len(pairs),
        "label_eligible_rows_added": 0,
        "members": member_hashes,
    }
    write_json(PACKAGE_DIR / "manifest.json", package_manifest)

    archive_hashes = dict(member_hashes)
    archive_hashes["manifest.json"] = {
        "bytes": (PACKAGE_DIR / "manifest.json").stat().st_size,
        "sha256": sha256_file(PACKAGE_DIR / "manifest.json"),
    }
    with zipfile.ZipFile(
        PACKAGE_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as archive:
        for path in sorted(path for path in PACKAGE_DIR.rglob("*") if path.is_file()):
            archive.write(path, path.relative_to(PACKAGE_DIR).as_posix())

    with zipfile.ZipFile(PACKAGE_ZIP) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("ZIP CRC verification failed")
        for member, expected in archive_hashes.items():
            data = archive.read(member)
            if len(data) != expected["bytes"] or sha256_bytes(data) != expected["sha256"]:
                raise RuntimeError(f"ZIP member readback mismatch: {member}")
        readback_pairs = list(
            csv.DictReader(
                io.StringIO(
                    archive.read("affected_sample_event_pairs.csv").decode("utf-8-sig")
                )
            )
        )
        if len(readback_pairs) != 20 or len({row["sample_id"] for row in readback_pairs}) != 20:
            raise RuntimeError("ZIP pair readback mismatch")
        if any(row["label_status"] != EXCLUDED_STATUS for row in readback_pairs):
            raise RuntimeError("ZIP readback changed parent status")

    readback = {
        "status": "passed",
        "artifact": str(PACKAGE_ZIP.relative_to(ROOT)).replace("\\", "/"),
        "artifact_bytes": PACKAGE_ZIP.stat().st_size,
        "artifact_sha256": sha256_file(PACKAGE_ZIP),
        "parent_zip_sha256": sha256_file(PARENT_ZIP),
        "zip_member_count": len(archive_hashes),
        "affected_sample_event_pairs": len(pairs),
        "unique_samples": len({row["sample_id"] for row in pairs}),
        "sample_ids": sorted(row["sample_id"] for row in pairs),
        "label_eligible_rows_added": 0,
        "parent_labels_or_maturity_changed": False,
        "formula_matches_twse_rounding": True,
        "parent_factor_match": True,
        "all_manifest_member_hashes_verified": True,
        "zip_crc_verified": True,
    }
    write_json(READBACK_PATH, readback)
    print(json.dumps(readback, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
