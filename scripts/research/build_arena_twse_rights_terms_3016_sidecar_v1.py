"""Build an immutable-parent research sidecar for TWSE 3016 / 2022-04-21."""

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
from decimal import Decimal
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output"
CAPTURE_DIR = OUTPUT / "arena_twse_rights_terms_review_3016_20220421_v1"
PARENT_ZIP = (
    OUTPUT
    / "ml_arena_liquid150_open_recovered_20261109_v8"
    / "arena_liquid150_full_candidate_matrix_v8.zip"
)
PACKAGE_DIR = OUTPUT / "arena_twse_rights_terms_3016_20220421_v1"
PACKAGE_ZIP = PACKAGE_DIR.with_suffix(".zip")
READBACK_PATH = PACKAGE_DIR / "package_readback.json"

EXPECTED_PARENT_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
EXPECTED_EVENT_ID = (
    "sha256:5ef45ee80284ac2adccee4c8d8126ac8dfe3988bdc4aa545e112178b893b3773"
)
EXPECTED_FACTOR = "0.9972769953051643192488262911"
EVENT_SYMBOL = "3016"
EVENT_DATE = "2022-04-21"
SOURCE_MEMBER = "rights_unknown_sample_events.csv.gz"
RAW_NAMES = (
    "twse_twt49u_3016_20220421.response",
    "mops_3016_roc111_announcement_list.html",
    "mops_3016_20220316_120947_detail.html",
    "mops_3016_20220414_173715_detail.html",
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


def html_text(raw: bytes) -> str:
    decoded = raw.decode("utf-8", errors="replace")
    text = re.sub(r"(?is)<script\b.*?</script>|<style\b.*?</style>", " ", decoded)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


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

    capture_manifest_path = CAPTURE_DIR / "capture_manifest.json"
    capture_manifest = json.loads(capture_manifest_path.read_text(encoding="utf-8"))
    if capture_manifest["event_key"] != f"{EVENT_SYMBOL}:{EVENT_DATE}":
        raise RuntimeError("Capture manifest event key mismatch")
    capture_records = {
        item["response_path"]: item for item in capture_manifest["requests"]
    }
    for name in RAW_NAMES:
        source = CAPTURE_DIR / "raw" / name
        if not source.is_file():
            raise FileNotFoundError(source)
        expected = capture_records[f"raw/{name}"]["response_sha256"]
        if sha256_file(source) != expected:
            raise RuntimeError(f"Capture hash mismatch: {source}")

    fields, pairs, source_event_member_sha256 = read_event_rows()
    if len(pairs) != 20 or len({row["sample_id"] for row in pairs}) != 20:
        raise RuntimeError(f"Expected 20 unique affected sample pairs, got {len(pairs)}")
    if {row["source_event_id"] for row in pairs} != {EXPECTED_EVENT_ID}:
        raise RuntimeError("Affected rows do not share the pinned event ID")
    if {row["label_status"] for row in pairs} != {
        "excluded_rights_consideration_unknown_in_holding_window"
    }:
        raise RuntimeError("Unexpected parent label status in affected pairs")
    if {row["adjustment_factor"] for row in pairs} != {EXPECTED_FACTOR}:
        raise RuntimeError("Unexpected parent adjustment factor")

    twse_payload = json.loads(
        (CAPTURE_DIR / "raw" / RAW_NAMES[0]).read_text(encoding="utf-8-sig")
    )
    twse_rows = [
        dict(zip(twse_payload["fields"], row))
        for row in twse_payload["data"]
        if len(row) == len(twse_payload["fields"]) and row[1] == EVENT_SYMBOL
    ]
    if len(twse_rows) != 1:
        raise RuntimeError("Expected one TWSE TWT49U row for symbol 3016")
    twse_row = twse_rows[0]
    expected_twse = {
        "資料日期": "111年04月21日",
        "股票名稱": "嘉晶",
        "除權息前收盤價": "106.50",
        "除權息參考價": "106.21",
        "權值+息值": "0.280714",
        "權/息": "權",
        "詳細資料": "3016,20220421",
    }
    for field, expected in expected_twse.items():
        if twse_row[field] != expected:
            raise RuntimeError(f"TWSE row mismatch for {field}: {twse_row[field]!r}")

    list_raw = (CAPTURE_DIR / "raw" / RAW_NAMES[1]).read_bytes()
    notice_1_raw = (CAPTURE_DIR / "raw" / RAW_NAMES[2]).read_bytes()
    notice_2_raw = (CAPTURE_DIR / "raw" / RAW_NAMES[3]).read_bytes()
    list_text = html_text(list_raw)
    notice_1 = html_text(notice_1_raw)
    notice_2 = html_text(notice_2_raw)
    if "111/04/14" not in list_text or "補充發行價格" not in list_text:
        raise RuntimeError("MOPS issuer list does not contain the matching supplement")
    required_initial_terms = (
        "發行股數3,300,000股",
        "每股面額:新台幣10元",
        "495,000股由本公司員工認購",
        "2,475,000股，由原股東",
        "330,000股對外公開承銷",
        "現金增資認股基準日:111/04/27",
    )
    if not all(term in notice_1 for term in required_initial_terms):
        raise RuntimeError("MOPS initial announcement terms failed exact text checks")
    if "發行價格:每股發行價為新臺幣82元整" not in notice_2:
        raise RuntimeError("MOPS price supplement does not specify NT$82")
    if "2022/04/21" not in twse_row["資料日期"] and "111年04月21日" not in twse_row["資料日期"]:
        raise RuntimeError("TWSE event date does not match 2022-04-21")

    published_factor = Decimal(twse_row["除權息參考價"]) / Decimal(
        twse_row["除權息前收盤價"]
    )
    if published_factor != Decimal(EXPECTED_FACTOR):
        raise RuntimeError("TWSE reference factor does not match v8 parent factor")

    PACKAGE_DIR.mkdir(parents=True)
    raw_dir = PACKAGE_DIR / "raw"
    raw_dir.mkdir()
    for name in RAW_NAMES:
        shutil.copyfile(CAPTURE_DIR / "raw" / name, raw_dir / name)
    shutil.copyfile(capture_manifest_path, PACKAGE_DIR / "source_capture_manifest.json")

    pairs_path = PACKAGE_DIR / "affected_sample_event_pairs.csv"
    pair_fields = fields + ["review_event_terms_state"]
    with pairs_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=pair_fields, extrasaction="ignore")
        writer.writeheader()
        for row in pairs:
            result = dict(row)
            result["review_event_terms_state"] = "issuer_terms_verified_candidate_only"
            writer.writerow(result)

    terms = {
        "schema_version": "baldr.arena.twse_cash_increase_terms_review.v1",
        "event_key": f"{EVENT_SYMBOL}:{EVENT_DATE}",
        "source_event_id": EXPECTED_EVENT_ID,
        "event_type": "TWSE TWT49U 權",
        "mops_detail_keys": [
            "TYPEK=sii;co_id=3016;spoke_date=20220316;spoke_time=120947;seq_no=1",
            "TYPEK=sii;co_id=3016;spoke_date=20220414;spoke_time=173715;seq_no=1",
        ],
        "issuer_terms": {
            "issue_type": "cash capital increase",
            "total_new_shares": 3300000,
            "par_value_ntd_per_share": "10",
            "issue_price_ntd_per_share": "82",
            "existing_shareholder_allocation_pct": "75",
            "existing_shareholder_allocation_shares": 2475000,
            "employee_allocation_pct": "15",
            "employee_allocation_shares": 495000,
            "public_underwriting_pct": "10",
            "public_underwriting_shares": 330000,
            "record_date": "2022-04-27",
            "source_terms_complete_for_issue_allocation": True,
            "existing_shareholder_per_share_entitlement_ratio_in_notice": "not stated as a per-share ratio",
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
            "parent_label_status": pairs[0]["label_status"],
            "parent_adjustment_factor": pairs[0]["adjustment_factor"],
            "parent_label_or_maturity_changed": False,
        },
        "official_sources": [
            {
                "title": "MOPS 3016 announcement list, ROC year 111",
                "url": "https://mopsov.twse.com.tw/mops/web/ajax_t05st01?TYPEK=all&co_id=3016&encodeURIComponent=1&firstin=1&inpuType=co_id&off=1&step=1&year=111",
                "local_capture": "raw/mops_3016_roc111_announcement_list.html",
            },
            {
                "title": "MOPS 2022-03-16 cash-increase announcement",
                "url": "https://mopsov.twse.com.tw/mops/web/ajax_t05st01",
                "request_body": "firstin=true&TYPEK=sii&co_id=3016&spoke_date=20220316&spoke_time=120947&seq_no=1&step=2",
                "local_capture": "raw/mops_3016_20220316_120947_detail.html",
            },
            {
                "title": "MOPS 2022-04-14 price supplement",
                "url": "https://mopsov.twse.com.tw/mops/web/ajax_t05st01",
                "request_body": "firstin=true&TYPEK=sii&co_id=3016&spoke_date=20220414&spoke_time=173715&seq_no=1&step=2",
                "local_capture": "raw/mops_3016_20220414_173715_detail.html",
            },
            {
                "title": "TWSE TWT49U historical result",
                "url": "https://www.twse.com.tw/exchangeReport/TWT49U?response=json&startDate=20220421&endDate=20220421",
                "local_capture": "raw/twse_twt49u_3016_20220421.response",
            },
        ],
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
        "# TWSE 3016 / 2022-04-21 cash-increase rights review\n\n"
        "Official MOPS notices confirm a 3,300,000-share cash increase at NT$82 per share: 75% (2,475,000 shares) reserved for existing shareholders, 15% (495,000) for employees, and 10% (330,000) for public underwriting. The record date is 2022-04-27. TWSE TWT49U reports the 2022-04-21 ex-right event, NT$106.50 pre-close, NT$106.21 reference price, and NT$0.280714 right value.\n\n"
        "The sidecar maps 20 exact immutable v8 sample-event pairs. It does not change parent labels, factors, maturity times, or eligibility. The notice does not state the existing-share entitlement as a per-share ratio; that denominator remains a separate source detail. Global source coverage, label comparability, and PIT gates remain false.\n",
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
        "source_event_member_sha256": source_event_member_sha256,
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
        if len(readback_pairs) != 20 or any(
            row["label_status"] != "excluded_rights_consideration_unknown_in_holding_window"
            for row in readback_pairs
        ):
            raise RuntimeError("ZIP pair/status readback did not preserve parent rows")

    readback = {
        "status": "passed",
        "artifact": str(PACKAGE_ZIP.relative_to(ROOT)).replace("\\", "/"),
        "artifact_bytes": PACKAGE_ZIP.stat().st_size,
        "artifact_sha256": sha256_file(PACKAGE_ZIP),
        "parent_zip_sha256": sha256_file(PARENT_ZIP),
        "zip_member_count": len(archive_hashes),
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
