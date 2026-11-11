"""建立 TPEx 4114／2014-08-15 公司行動候選來源旁表。"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import shutil
import zipfile
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP, localcontext
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output"
TASK_EVIDENCE = (
    OUTPUT / "tasks" / "baldr-arena-data-completion-20261108-01" / "evidence"
)
TPEx_SOURCE_DIR = OUTPUT / "tpex_exright_history_2014_20261108_v1"
TPEx_RAW_PATH = TPEx_SOURCE_DIR / "raw" / "tpex_exright_result_2014.json"
TPEx_MANIFEST_PATH = TPEx_SOURCE_DIR / "manifest.json"
RANK_READBACK_PATH = TASK_EVIDENCE / "next_rights_event_priority_readback_v2.json"
PARENT_ZIP = (
    OUTPUT
    / "ml_arena_liquid150_open_recovered_20261109_v8"
    / "arena_liquid150_full_candidate_matrix_v8.zip"
)
CAPTURE_DIR = OUTPUT / "arena_tpex_rights_terms_review_4114_20140815_v1"
PACKAGE_DIR = OUTPUT / "arena_tpex_rights_terms_4114_20140815_v1"
PACKAGE_ZIP = PACKAGE_DIR.with_suffix(".zip")
READBACK_PATH = PACKAGE_DIR / "package_readback.json"

EXPECTED_PARENT_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
EXPECTED_RIGHTS_MEMBER_SHA256 = "6899255ebf2b2c77d40f1a7002478a4fb2c6ccd5ecdbdc794948b76888e08fb6"
EXPECTED_PRIORITY_SHA256 = "82ab79b37c944ccd0b56bf61ef91c13a305781c2e9e038ee144c09b2b9c2d8ca"
EXPECTED_TPEX_RAW_SHA256 = "3704804213f331441ed776b01cbd7f455f7c370e6d7f999a9ecdde98da9b3068"
EXPECTED_EVENT_ID = (
    "tpex-exdailyq:2014:322:"
    "3704804213f331441ed776b01cbd7f455f7c370e6d7f999a9ecdde98da9b3068"
)
EXPECTED_FACTOR = "0.92569721115537848605577689243027888446215139442231"
EVENT_KEY = "4114:2014-08-15"
SYMBOL = "4114"
EFFECTIVE_DATE = "2014-08-15"
PARENT_EXCLUDED_STATUS = "excluded_rights_consideration_unknown_in_holding_window"
MATRIX_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"
RIGHTS_MEMBER = "rights_unknown_sample_events.csv.gz"

ISSUER_URL = "https://www.synmosa.com.tw/tw/InvestorRelations/ugC_Dividend.asp"
ISSUER_EXTRACT = """來源：健喬信元醫藥生技股份有限公司「歷年股利分派」
來源網址：https://www.synmosa.com.tw/tw/InvestorRelations/ugC_Dividend.asp
擷取方式：網頁文字檢索／開啟結果摘錄；這不是原始 HTTP response bytes。
擷取日期：2026-11-10

2014 發放年度 | 現金股利（盈餘）0.19 | 現金股利（公積）0 | 現金合計 0.19 | 股票股利（盈餘）0.76 | 股票股利（公積）0 | 股票合計 0.76 | 股利合計 0.95（每股新台幣元）

限制：發行人頁面提供年度摘要且僅列至小數點後兩位，不能取代事件公告或 TPEx 事件列的精確配息／配股數值；本旁表以 TPEx 2014 年 exDailyQ 原始回應為事件精確來源。沒有取得該事件的 MOPS 原始公告。
"""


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


def read_gzip_csv_bytes(payload: bytes) -> Iterable[dict[str, str]]:
    with gzip.GzipFile(fileobj=io.BytesIO(payload)) as compressed:
        with io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="") as text:
            yield from csv.DictReader(text)


def read_zip_csv(archive: zipfile.ZipFile, member: str) -> Iterable[dict[str, str]]:
    with archive.open(member) as raw:
        with gzip.GzipFile(fileobj=raw) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="") as text:
                yield from csv.DictReader(text)


def parse_tpex_event(raw_bytes: bytes) -> tuple[dict[str, str], int]:
    payload = json.loads(raw_bytes.decode("utf-8"))
    tables = payload.get("tables", [])
    if payload.get("stat") != "ok" or len(tables) != 1:
        raise RuntimeError("TPEx 2014 response status/table shape mismatch")
    table = tables[0]
    fields = table.get("fields", [])
    positions = {field: index for index, field in enumerate(fields)}
    required_fields = {
        "除權息日期",
        "代號",
        "名稱",
        "除權息前收盤價",
        "除權息參考價",
        "權值",
        "息值",
        "權值+息值",
        "權/息",
        "開始交易基準價",
        "減除股利參考價",
        "現金股利",
        "每仟股無償配股",
        "員工紅利轉增資",
        "現金增資股數",
        "現金增資認購價",
        "公開承銷股數",
        "員工認購股數",
        "原股東認購股數",
        "按持股比例仟股認購",
    }
    if not required_fields.issubset(positions):
        raise RuntimeError("TPEx response is missing required event fields")
    matches: list[tuple[int, dict[str, str]]] = []
    for row_index, raw_row in enumerate(table.get("data", [])):
        if (
            raw_row[positions["代號"]] == SYMBOL
            and raw_row[positions["除權息日期"]] == "103/08/15"
        ):
            matches.append(
                (
                    row_index,
                    {field: str(raw_row[position]).strip() for field, position in positions.items()},
                )
            )
    if len(matches) != 1:
        raise RuntimeError(f"expected exactly one TPEx 4114 row, got {len(matches)}")
    return matches[0][1], matches[0][0]


def get_current_v8_pairs() -> tuple[list[dict[str, str]], str]:
    if sha256_file(PARENT_ZIP) != EXPECTED_PARENT_SHA256:
        raise RuntimeError("pinned v8 parent ZIP hash mismatch")
    with zipfile.ZipFile(PARENT_ZIP) as archive:
        rights_bytes = archive.read(RIGHTS_MEMBER)
        if sha256_bytes(rights_bytes) != EXPECTED_RIGHTS_MEMBER_SHA256:
            raise RuntimeError("pinned v8 rights-event member hash mismatch")
        rows = [
            row
            for row in read_gzip_csv_bytes(rights_bytes)
            if row.get("symbol") == SYMBOL
            and row.get("effective_date") == EFFECTIVE_DATE
        ]
        matrix_by_sample: dict[str, dict[str, str]] = {}
        wanted = {row.get("sample_id", "") for row in rows}
        for row in read_zip_csv(archive, MATRIX_MEMBER):
            sample_id = row.get("sample_id", "")
            if sample_id in wanted:
                if sample_id in matrix_by_sample:
                    raise RuntimeError(f"duplicate v8 matrix sample: {sample_id}")
                matrix_by_sample[sample_id] = row
    if len(rows) != 20 or len({row.get("sample_id") for row in rows}) != 20:
        raise RuntimeError(f"expected 20 unique v8 event pairs, got {len(rows)}")
    for row in rows:
        sample_id = row.get("sample_id", "")
        parent = matrix_by_sample.get(sample_id)
        if parent is None:
            raise RuntimeError(f"v8 matrix row missing for {sample_id}")
        if row.get("source_event_id") != EXPECTED_EVENT_ID:
            raise RuntimeError(f"unexpected v8 source event id for {sample_id}")
        if row.get("label_status") != PARENT_EXCLUDED_STATUS:
            raise RuntimeError(f"unexpected v8 event status for {sample_id}")
        if parent.get("label_status") != PARENT_EXCLUDED_STATUS:
            raise RuntimeError(f"unexpected v8 matrix status for {sample_id}")
        if parent.get("forward_excess_return_total_return_bp"):
            raise RuntimeError(f"v8 target is already populated for {sample_id}")
        if parent.get("label_available_at"):
            raise RuntimeError(f"v8 maturity is already populated for {sample_id}")
        if parent.get("scoped_action_candidate_label_status"):
            raise RuntimeError(f"v8 already has a scoped candidate for {sample_id}")
        if row.get("adjustment_factor") != EXPECTED_FACTOR:
            raise RuntimeError(f"v8 event factor differs for {sample_id}")
    return rows, sha256_bytes(rights_bytes)


def build_terms(event: dict[str, str], factor: str) -> dict[str, Any]:
    pre_close = Decimal(event["除權息前收盤價"])
    reference_price = Decimal(event["除權息參考價"])
    cash_dividend = Decimal(event["現金股利"])
    shares_per_thousand = Decimal(event["每仟股無償配股"])
    stock_ratio = shares_per_thousand / Decimal(1000)
    with localcontext() as context:
        context.prec = 50
        theoretical_reference = (pre_close - cash_dividend) / (Decimal(1) + stock_ratio)
        published_factor = reference_price / pre_close
    if theoretical_reference.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) != reference_price:
        raise RuntimeError("TPEx published reference price does not match the official formula")
    if str(published_factor) != factor:
        raise RuntimeError("v8 action factor differs from TPEx reference/pre-close ratio")
    if Decimal(event["現金增資股數"]) != 0:
        raise RuntimeError("unexpected cash increase in this TPEx event")
    if Decimal(event["員工紅利轉增資"]) != 0:
        raise RuntimeError("unexpected employee bonus-to-capital amount")
    return {
        "schema_version": "baldr.arena.tpex_rights_terms_review.v1",
        "event_key": EVENT_KEY,
        "venue": "TPEx",
        "symbol": SYMBOL,
        "issuer_name": event["名稱"],
        "effective_date": EFFECTIVE_DATE,
        "source_event_id": EXPECTED_EVENT_ID,
        "source_terms": {
            "event_type": event["權/息"],
            "pre_ex_close": event["除權息前收盤價"],
            "published_ex_right_dividend_reference_price": event["除權息參考價"],
            "published_dividend_deducted_reference_price": event["減除股利參考價"],
            "opening_trading_basis_price_after_tick_adjustment": event["開始交易基準價"],
            "rights_value": event["權值"],
            "cash_dividend_value": event["息值"],
            "rights_plus_dividend_value": event["權值+息值"],
            "cash_dividend_per_share": event["現金股利"],
            "free_stock_shares_per_1000": event["每仟股無償配股"],
            "free_stock_share_ratio": str(stock_ratio),
            "cash_increase_shares": event["現金增資股數"],
            "cash_increase_subscription_price": event["現金增資認購價"],
            "public_underwriting_shares": event["公開承銷股數"],
            "employee_subscription_shares": event["員工認購股數"],
            "existing_holder_subscription_shares": event["原股東認購股數"],
            "existing_holder_subscription_per_1000": event["按持股比例仟股認購"],
            "employee_bonus_to_capital": event["員工紅利轉增資"],
        },
        "formula_review": {
            "source": "TPEx official ex-right/ex-dividend FAQ formula; no cash capital increase applies",
            "formula": "(prior_close - cash_dividend) / (1 + free_stock_share_ratio)",
            "theoretical_reference_price_decimal": str(theoretical_reference),
            "theoretical_reference_price_rounded_to_0_01": str(
                theoretical_reference.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            ),
            "published_reference_price": str(reference_price),
            "parent_adjustment_factor": factor,
            "factor_reconstruction": "published_reference_price / prior_close",
            "v8_factor_matches_reconstruction": True,
        },
        "issuer_cross_check": {
            "source_url": ISSUER_URL,
            "source_kind": "issuer historical annual dividend table",
            "issuer_2014_cash_dividend_per_share_rounded": "0.19",
            "issuer_2014_stock_dividend_per_share_rounded": "0.76",
            "cross_check_state": "rounded_annual_summary_matches_tpex_event_terms",
            "raw_http_response_captured": False,
            "exact_mops_event_notice_captured": False,
        },
        "affected_pairs": {
            "v8_rights_member_sha256": EXPECTED_RIGHTS_MEMBER_SHA256,
            "current_v8_parent_sha256": EXPECTED_PARENT_SHA256,
            "source_event_pair_count": 20,
            "all_parent_statuses_remain_excluded": True,
        },
        "qualification": {
            "event_terms_state": "official_tpex_event_exact_issuer_annual_summary_rounded",
            "historical_pit_qualified": False,
            "formal_label_eligible_rows_added": 0,
            "parent_dataset_modified": False,
            "formal_database_written": False,
            "training_or_cloud_upload_performed": False,
            "global_source_action_coverage_complete": False,
            "global_label_comparability_gate_passed": False,
        },
        "limitations": [
            "The issuer cross-check is a current historical annual dividend page, not the original event notice.",
            "The issuer page rounds the 2014 cash and stock dividends to two decimal places.",
            "No exact MOPS event notice or original HTTP bytes for the issuer page were captured.",
            "This sidecar does not change any v8 target, label status, maturity, or formal eligibility.",
        ],
    }


def main() -> None:
    if PACKAGE_DIR.exists() or PACKAGE_ZIP.exists():
        raise FileExistsError(f"Refusing to overwrite {PACKAGE_DIR} or {PACKAGE_ZIP}")
    if sha256_file(TPEx_RAW_PATH) != EXPECTED_TPEX_RAW_SHA256:
        raise RuntimeError("captured TPEx 2014 response hash mismatch")
    if sha256_file(RANK_READBACK_PATH) != EXPECTED_PRIORITY_SHA256:
        raise RuntimeError("current-v8 event-priority readback hash mismatch")
    capture_manifest = json.loads(TPEx_MANIFEST_PATH.read_text(encoding="utf-8"))
    receipt = next(
        item for item in capture_manifest["annual_receipts"] if item["request_year"] == 2014
    )
    if (
        receipt.get("status") != "success"
        or receipt.get("http_status") != 200
        or receipt.get("raw_response_file_sha256") != EXPECTED_TPEX_RAW_SHA256
        or receipt.get("request_url") != "https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ"
    ):
        raise RuntimeError("TPEx 2014 capture receipt does not match pinned official response")
    raw_bytes = TPEx_RAW_PATH.read_bytes()
    event, row_index = parse_tpex_event(raw_bytes)
    if row_index != 321:
        raise RuntimeError(f"unexpected TPEx row index for event: {row_index}")
    pairs, rights_member_sha = get_current_v8_pairs()
    factor = pairs[0]["adjustment_factor"]
    if {row.get("adjustment_factor") for row in pairs} != {EXPECTED_FACTOR}:
        raise RuntimeError("v8 event pairs do not share the expected factor")
    priority = json.loads(RANK_READBACK_PATH.read_text(encoding="utf-8"))
    top = priority.get("top_30", [])
    if not top or top[0].get("symbol") != SYMBOL or top[0].get("effective_date") != EFFECTIVE_DATE:
        raise RuntimeError("4114/2014-08-15 is no longer the next v8-unresolved event")

    terms = build_terms(event, factor)
    CAPTURE_DIR.mkdir(parents=True, exist_ok=False)
    raw_dir = CAPTURE_DIR / "raw"
    raw_dir.mkdir()
    shutil.copyfile(TPEx_RAW_PATH, raw_dir / "tpex_exright_result_2014.json")
    (raw_dir / "synmosa_dividend_history_web_extract.txt").write_text(
        ISSUER_EXTRACT, encoding="utf-8"
    )
    capture_metadata = {
        "schema_version": "baldr.arena.source_capture_metadata.v1",
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "event_key": EVENT_KEY,
        "sources": [
            {
                "source_url": receipt["request_url"],
                "source_kind": "official TPEx annual exDailyQ JSON response",
                "local_path": "raw/tpex_exright_result_2014.json",
                "retrieval_method": "previously captured official endpoint response; exact bytes copied after SHA-256 verification",
                "request_parameters": receipt["request_parameters"],
                "response_sha256": EXPECTED_TPEX_RAW_SHA256,
                "response_bytes": receipt["response_bytes"],
                "matched_row_index_zero_based": row_index,
                "matched_source_row_number_one_based": row_index + 1,
            },
            {
                "source_url": ISSUER_URL,
                "source_kind": "issuer historical annual dividend page",
                "local_path": "raw/synmosa_dividend_history_web_extract.txt",
                "retrieval_method": "web search/open text extraction; selected 2014 table row only; original HTTP response unavailable from local network",
                "raw_http_response_captured": False,
                "sha256_of_saved_extract": sha256_file(raw_dir / "synmosa_dividend_history_web_extract.txt"),
            },
        ],
        "not_captured": ["exact MOPS event notice for 4114/2014-08-15"],
    }
    write_json(CAPTURE_DIR / "capture_manifest.json", capture_metadata)

    PACKAGE_DIR.mkdir(parents=True, exist_ok=False)
    package_raw_dir = PACKAGE_DIR / "raw"
    package_raw_dir.mkdir()
    shutil.copyfile(raw_dir / "tpex_exright_result_2014.json", package_raw_dir / "tpex_exright_result_2014.json")
    shutil.copyfile(raw_dir / "synmosa_dividend_history_web_extract.txt", package_raw_dir / "synmosa_dividend_history_web_extract.txt")
    shutil.copyfile(CAPTURE_DIR / "capture_manifest.json", PACKAGE_DIR / "source_capture_manifest.json")
    write_json(PACKAGE_DIR / "event_terms_review.json", terms)

    pair_fields = [
        "sample_id",
        "decision_date",
        "decision_at",
        "symbol",
        "entry_date",
        "exit_date",
        "source_event_id",
        "event_type",
        "action_label",
        "effective_date",
        "sample_event_count",
        "action_event_count_holding20",
        "adjustment_factor",
        "label_status",
    ]
    pair_rows = []
    for row in sorted(pairs, key=lambda item: item["sample_id"]):
        pair_rows.append({key: row.get(key, "") for key in pair_fields})
    with (PACKAGE_DIR / "affected_sample_event_pairs.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=pair_fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(pair_rows)

    readme = (
        "# TPEx 4114 / 2014-08-15 rights-terms candidate sidecar v1\n\n"
        "This source-review sidecar pins one exact 2014 TPEx exDailyQ event row and maps it to 20 current v8 sample-event pairs. TPEx reports the event-specific cash dividend, free-stock allotment, previous close, theoretical reference price, and opening basis. The theoretical reference formula reproduces NT$46.47 and the v8 factor equals reference price / prior close.\n\n"
        "Synmosa's official historical dividend page corroborates the rounded 2014 annual amounts (cash NT$0.19 and stock NT$0.76 per share). It is a web-extracted text snapshot, not original HTTP bytes; the exact MOPS event notice was not captured.\n\n"
        "The sidecar is research-only. Parent v8 rows remain excluded, no target or maturity is changed, zero formal labels are added, and this event is not PIT-qualified. Global action coverage and label comparability remain false.\n"
    )
    (PACKAGE_DIR / "README.md").write_text(readme, encoding="utf-8")

    member_hashes = {
        path.relative_to(PACKAGE_DIR).as_posix(): {
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
        for path in sorted(item for item in PACKAGE_DIR.rglob("*") if item.is_file())
    }
    manifest = {
        "schema_version": "baldr.arena.tpex_rights_terms_review.v1",
        "event_key": EVENT_KEY,
        "source_event_id": EXPECTED_EVENT_ID,
        "parent_v8_archive_sha256": EXPECTED_PARENT_SHA256,
        "v8_rights_unknown_event_member_sha256": rights_member_sha,
        "tpex_official_source_response_sha256": EXPECTED_TPEX_RAW_SHA256,
        "issuer_web_extract_sha256": member_hashes[
            "raw/synmosa_dividend_history_web_extract.txt"
        ]["sha256"],
        "counts": {
            "affected_v8_pairs": len(pair_rows),
            "unique_samples": len({row["sample_id"] for row in pair_rows}),
            "formal_label_eligible_rows_added": 0,
        },
        "qualification": terms["qualification"],
        "members": member_hashes,
    }
    write_json(PACKAGE_DIR / "manifest.json", manifest)

    with zipfile.ZipFile(
        PACKAGE_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as archive:
        for path in sorted(item for item in PACKAGE_DIR.rglob("*") if item.is_file() and item.name != "package_readback.json"):
            archive.write(path, path.relative_to(PACKAGE_DIR).as_posix())

    with zipfile.ZipFile(PACKAGE_ZIP) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("terms sidecar ZIP CRC check failed")
        zipped_terms = json.loads(archive.read("event_terms_review.json").decode("utf-8"))
        zipped_pairs = list(
            csv.DictReader(
                io.StringIO(archive.read("affected_sample_event_pairs.csv").decode("utf-8-sig"))
            )
        )
        if zipped_terms.get("event_key") != EVENT_KEY or len(zipped_pairs) != 20:
            raise RuntimeError("terms sidecar ZIP readback mismatch")
        if sha256_bytes(archive.read("raw/tpex_exright_result_2014.json")) != EXPECTED_TPEX_RAW_SHA256:
            raise RuntimeError("zipped TPEx raw response hash mismatch")
    readback = {
        "status": "passed",
        "archive_path": str(PACKAGE_ZIP.relative_to(ROOT)),
        "archive_sha256": sha256_file(PACKAGE_ZIP),
        "archive_bytes": PACKAGE_ZIP.stat().st_size,
        "event_key": EVENT_KEY,
        "affected_pairs": len(pair_rows),
        "parent_v8_archive_sha256": EXPECTED_PARENT_SHA256,
        "tpex_raw_sha256": EXPECTED_TPEX_RAW_SHA256,
        "issuer_extract_is_original_http_response": False,
        "exact_mops_notice_captured": False,
        "parent_modified": False,
        "formal_label_eligible_rows_added": 0,
        "zip_crc_and_member_readback": "passed",
    }
    write_json(READBACK_PATH, readback)
    print(json.dumps(readback, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
