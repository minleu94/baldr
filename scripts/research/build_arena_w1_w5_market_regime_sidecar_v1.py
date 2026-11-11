from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[2]
V8_ARCHIVE = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
E0_E3_ARCHIVE = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261109_v2/arena_cross_market_e0_e3_input_bundle_v2.zip"
OUTPUT_DIR = ROOT / "output/ml_arena_w1_w5_market_regime_sidecar_20261109_v1"
OUTPUT_ZIP = OUTPUT_DIR / "arena_w1_w5_market_regime_sidecar_v1.zip"

EXPECTED_V8_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
EXPECTED_E0_E3_SHA256 = "4ced7847f4dfbbc5e90f112d9ec80332339300c7b1c9aa42c60cd0758179b2b6"
EXPECTED_BFI_MEMBER_SHA256 = "92837f3f6f5e2ab75e9a5e1b6c9e21e2fb801f5f23740366237adf144a69a612"

V8_MATRIX_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"
BFI_MEMBER = "bfi82u/market_bfi82u_features.csv.gz"
CROSS_MODEL_MEMBER = "arena_cross_market_e0_e3_model_matrix.csv.gz"
CORE_MARKET_COLUMNS = (
    "taiex_price_return20_bp",
    "taiex_realized_volatility20_bp",
    "market_breadth_60ma_bp",
    "taiex_price_return60_bp",
)
BFI_REGIME_COLUMNS = (
    "market_foreign_legacy_net_amount_20d_z_milli_lag1",
    "market_foreign_ex_dealer_net_amount_20d_z_milli_lag1",
)
MODEL_FEATURE_COLUMNS = (*CORE_MARKET_COLUMNS, *BFI_REGIME_COLUMNS)
OUTPUT_COLUMNS = (
    "decision_date",
    "decision_at",
    *CORE_MARKET_COLUMNS,
    *BFI_REGIME_COLUMNS,
    "bfi_source_report_date",
    "bfi_available_session_date",
    "bfi_source_regime",
    "bfi_observation_status",
    "bfi_foreign_label",
    "bfi_source_schema_sha256",
    "bfi_cutoff_eligibility",
)
NULL_TOKENS = {"", "null", "none", "na", "nan"}


def sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_stream(stream) -> str:
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(block)
    return digest.hexdigest()


def norm_date(value: str | None) -> str:
    return (value or "").replace("-", "").strip()


def normalized_value(value: str | None) -> str:
    value = (value or "").strip()
    return "" if value.casefold() in NULL_TOKENS else value


def iter_gzip_csv(archive: zipfile.ZipFile, member: str):
    binary = archive.open(member)
    gzip_stream = gzip.GzipFile(fileobj=binary, mode="rb")
    text = io.TextIOWrapper(gzip_stream, encoding="utf-8-sig", newline="")
    return csv.DictReader(text)


def validate_integer_or_missing(value: str, field: str) -> None:
    if not value:
        return
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError(f"non_integer_feature:{field}:{value!r}") from exc
    if str(parsed) != value and not (value.startswith("+") and str(parsed) == value[1:]):
        raise ValueError(f"non_canonical_integer_feature:{field}:{value!r}")


def csv_gzip_bytes(rows: list[dict[str, str]]) -> bytes:
    raw = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
        with io.TextIOWrapper(compressed, encoding="utf-8", newline="", write_through=True) as text:
            writer = csv.DictWriter(text, fieldnames=OUTPUT_COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    return raw.getvalue()


def deterministic_zip(path: Path, members: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, content in members.items():
            info = zipfile.ZipInfo(name, date_time=(2026, 11, 9, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def build() -> dict[str, object]:
    for path in (V8_ARCHIVE, E0_E3_ARCHIVE):
        if not path.is_file():
            raise FileNotFoundError(path)
    if OUTPUT_DIR.exists():
        raise FileExistsError(f"refusing_to_overwrite:{OUTPUT_DIR}")

    v8_sha256 = sha256_path(V8_ARCHIVE)
    e0_e3_sha256 = sha256_path(E0_E3_ARCHIVE)
    if v8_sha256 != EXPECTED_V8_SHA256:
        raise ValueError(f"unexpected_v8_hash:{v8_sha256}")
    if e0_e3_sha256 != EXPECTED_E0_E3_SHA256:
        raise ValueError(f"unexpected_e0_e3_hash:{e0_e3_sha256}")

    market_by_date: dict[str, dict[str, str]] = {}
    core_values_by_date: dict[str, set[tuple[str, ...]]] = {}
    decision_times_by_date: dict[str, set[str]] = {}
    symbol_counts_by_date: dict[str, int] = {}
    v8_rows = 0
    with zipfile.ZipFile(V8_ARCHIVE) as v8:
        if V8_MATRIX_MEMBER not in v8.namelist() or BFI_MEMBER not in v8.namelist():
            raise ValueError("required_v8_members_missing")
        bfi_member_sha256 = sha256_stream(v8.open(BFI_MEMBER))
        if bfi_member_sha256 != EXPECTED_BFI_MEMBER_SHA256:
            raise ValueError(f"unexpected_bfi_member_hash:{bfi_member_sha256}")

        for row in iter_gzip_csv(v8, V8_MATRIX_MEMBER):
            v8_rows += 1
            date = norm_date(row.get("decision_date"))
            if not date:
                raise ValueError("v8_row_missing_decision_date")
            values = tuple(normalized_value(row.get(field)) for field in CORE_MARKET_COLUMNS)
            for field, value in zip(CORE_MARKET_COLUMNS, values, strict=True):
                validate_integer_or_missing(value, field)
            core_values_by_date.setdefault(date, set()).add(values)
            decision_times_by_date.setdefault(date, set()).add(normalized_value(row.get("decision_at")))
            symbol_counts_by_date[date] = symbol_counts_by_date.get(date, 0) + 1
            if date not in market_by_date:
                market_by_date[date] = {
                    "decision_date": date,
                    "decision_at": normalized_value(row.get("decision_at")),
                    **dict(zip(CORE_MARKET_COLUMNS, values, strict=True)),
                }

        if not market_by_date:
            raise ValueError("empty_v8_market_context")
        if any(len(values) != 1 for values in core_values_by_date.values()):
            raise ValueError("v8_market_context_varies_within_decision_date")
        if any(len(values) != 1 for values in decision_times_by_date.values()):
            raise ValueError("v8_decision_at_varies_within_decision_date")
        if any(count != 150 for count in symbol_counts_by_date.values()):
            raise ValueError("v8_not_exactly_150_rows_per_decision_date")
        if any(not market_by_date[date][field] for date in market_by_date for field in CORE_MARKET_COLUMNS):
            raise ValueError("missing_core_market_feature")

        bfi_by_date: dict[str, dict[str, str]] = {}
        for row in iter_gzip_csv(v8, BFI_MEMBER):
            date = norm_date(row.get("decision_date"))
            if not date:
                raise ValueError("bfi_row_missing_decision_date")
            if date in bfi_by_date:
                raise ValueError(f"duplicate_bfi_decision_date:{date}")
            bfi_by_date[date] = {
                field: normalized_value(row.get(field))
                for field in (
                    "available_session_date",
                    "source_report_date",
                    "source_regime",
                    "observation_status",
                    "foreign_label",
                    "source_schema_sha256",
                    *BFI_REGIME_COLUMNS,
                )
            }

    cross_dates: set[str] = set()
    cross_rows = 0
    with zipfile.ZipFile(E0_E3_ARCHIVE) as e0_e3:
        if CROSS_MODEL_MEMBER not in e0_e3.namelist():
            raise ValueError("required_e0_e3_member_missing")
        for row in iter_gzip_csv(e0_e3, CROSS_MODEL_MEMBER):
            cross_rows += 1
            date = norm_date(row.get("decision_date"))
            if not date:
                raise ValueError("e0_e3_row_missing_decision_date")
            cross_dates.add(date)

    decision_dates = set(market_by_date)
    bfi_dates = set(bfi_by_date)
    if decision_dates - bfi_dates:
        raise ValueError(f"v8_dates_missing_bfi:{len(decision_dates - bfi_dates)}")
    if len(decision_dates) != 3023 or v8_rows != 453450:
        raise ValueError(f"unexpected_v8_shape:{v8_rows}:{len(decision_dates)}")
    if len(bfi_dates) != 3073:
        raise ValueError(f"unexpected_bfi_shape:{len(bfi_dates)}")
    if cross_rows != v8_rows or cross_dates != decision_dates:
        raise ValueError(
            f"e0_e3_v8_decision_date_mismatch:{cross_rows}:{len(cross_dates)}:{len(decision_dates)}"
        )

    output_rows: list[dict[str, str]] = []
    missing_counts = {field: 0 for field in MODEL_FEATURE_COLUMNS}
    source_regime_counts: dict[str, int] = {}
    bfi_status_counts: dict[str, int] = {}
    for date in sorted(decision_dates):
        bfi = bfi_by_date[date]
        if norm_date(bfi["available_session_date"]) != date:
            raise ValueError(f"bfi_available_session_date_mismatch:{date}")
        if bfi["observation_status"] != "observed":
            raise ValueError(f"bfi_not_observed:{date}:{bfi['observation_status']}")
        row = {
            **market_by_date[date],
            BFI_REGIME_COLUMNS[0]: bfi[BFI_REGIME_COLUMNS[0]],
            BFI_REGIME_COLUMNS[1]: bfi[BFI_REGIME_COLUMNS[1]],
            "bfi_source_report_date": bfi["source_report_date"],
            "bfi_available_session_date": bfi["available_session_date"],
            "bfi_source_regime": bfi["source_regime"],
            "bfi_observation_status": bfi["observation_status"],
            "bfi_foreign_label": bfi["foreign_label"],
            "bfi_source_schema_sha256": bfi["source_schema_sha256"],
            "bfi_cutoff_eligibility": "unknown_intraday_publication_time",
        }
        for field in MODEL_FEATURE_COLUMNS:
            value = normalized_value(row.get(field))
            validate_integer_or_missing(value, field)
            row[field] = value
            missing_counts[field] += not bool(value)
        source_regime_counts[bfi["source_regime"]] = source_regime_counts.get(bfi["source_regime"], 0) + 1
        bfi_status_counts[bfi["observation_status"]] = bfi_status_counts.get(bfi["observation_status"], 0) + 1
        output_rows.append(row)

    if len(output_rows) != len(decision_dates) or len({row["decision_date"] for row in output_rows}) != len(output_rows):
        raise ValueError("output_not_one_row_per_decision_date")

    csv_bytes = csv_gzip_bytes(output_rows)
    csv_member_sha256 = hashlib.sha256(csv_bytes).hexdigest()
    manifest = {
        "schema_version": "baldr.arena.w1_w5_market_regime_date_sidecar.v1",
        "status": "research_candidate_optional_date_level_feature_sidecar",
        "candidate_only": True,
        "row_count": len(output_rows),
        "unique_decision_dates": len(decision_dates),
        "decision_date_range": [min(decision_dates), max(decision_dates)],
        "decision_date_key": "decision_date",
        "grain": "one_row_per_v8_top150_decision_date",
        "model_feature_columns": list(MODEL_FEATURE_COLUMNS),
        "audit_only_columns": [
            "decision_date",
            "decision_at",
            "bfi_source_report_date",
            "bfi_available_session_date",
            "bfi_source_regime",
            "bfi_observation_status",
            "bfi_foreign_label",
            "bfi_source_schema_sha256",
            "bfi_cutoff_eligibility",
        ],
        "feature_definitions": {
            "taiex_price_return20_bp": {"unit": "bp", "source_scope": "market_wide", "role": "W1 regime input"},
            "taiex_realized_volatility20_bp": {"unit": "bp", "source_scope": "market_wide", "role": "W1 regime input and W5 volatility attribute"},
            "market_breadth_60ma_bp": {"unit": "bp", "source_scope": "market_wide", "role": "W1 regime input"},
            "taiex_price_return60_bp": {"unit": "bp", "source_scope": "market_wide", "role": "W5 trend attribute"},
            BFI_REGIME_COLUMNS[0]: {"unit": "integer_milli_z", "source_scope": "market_wide", "regime": "legacy", "role": "W1 foreign-flow input"},
            BFI_REGIME_COLUMNS[1]: {"unit": "integer_milli_z", "source_scope": "market_wide", "regime": "split_ex_dealer", "role": "W1 foreign-flow input"},
        },
        "coverage": {
            "v8_source_rows": v8_rows,
            "v8_rows_per_decision_date": {"min": min(symbol_counts_by_date.values()), "max": max(symbol_counts_by_date.values())},
            "v8_core_market_fields_unique_within_date": True,
            "matched_v8_decision_dates": len(decision_dates),
            "v8_dates_missing_bfi": 0,
            "bfi_source_dates_not_in_v8": len(bfi_dates - decision_dates),
            "bfi_source_date_rows": len(bfi_dates),
            "bfi_observation_status_counts": bfi_status_counts,
            "bfi_source_regime_counts": source_regime_counts,
            "missing_by_model_feature": missing_counts,
            "missing_semantics": "source missingness preserved; no zero fill",
        },
        "availability": {
            "v8_market_context": "inherited candidate fields; no separate point-in-time timestamp asserted by this sidecar",
            "bfi_available_session_date_rule": "date-level next-TWSE-session alignment",
            "bfi_intraday_publication_time": "unknown",
            "decision_cutoff": "15:00 Asia/Taipei inherited from v8",
            "asof_eligibility": False,
            "reason": "date alignment does not prove the BFI82U report was published by the 15:00 decision cutoff",
        },
        "qualification": {
            "label_included": False,
            "label_qualification": "not_applicable_to_feature_sidecar",
            "pit_qualified": False,
            "source_rights_qualified": False,
            "training_performed": False,
            "cloud_upload_performed": False,
            "formal_database_written": False,
            "merge_into_e0_e3_model_matrix": False,
        },
        "experiment_scope": {
            "prepared_for": ["future W1 date-level regime input", "future W5 date-level regime input"],
            "not_part_of": "the E0-E3 first-round ablation matrix",
            "reason_separate": "Keep the US-index feature ablation unchanged and avoid repeating a date-level regime fit once per security row.",
        },
        "inputs": {
            "v8_archive": {"path": str(V8_ARCHIVE.relative_to(ROOT)).replace("\\", "/"), "sha256": v8_sha256},
            "v8_bfi_member": {"member": BFI_MEMBER, "sha256": bfi_member_sha256},
            "e0_e3_bundle": {"path": str(E0_E3_ARCHIVE.relative_to(ROOT)).replace("\\", "/"), "sha256": e0_e3_sha256},
        },
        "artifact": {
            "member": "market_regime_by_decision_date.csv.gz",
            "row_count": len(output_rows),
            "columns": list(OUTPUT_COLUMNS),
            "sha256": csv_member_sha256,
        },
    }
    quality_report = "\n".join(
        [
            "# W1/W5 date-level market regime sidecar v1",
            "",
            f"- Rows / decision dates: {len(output_rows):,} / {len(decision_dates):,}.",
            f"- Date range: {min(decision_dates)}–{max(decision_dates)}.",
            "- Current v8 decision-date coverage: 100%; each v8 date has one BFI row.",
            f"- BFI source rows outside the v8 decision-date set: {len(bfi_dates - decision_dates)} (no selected Top-150 rows on those dates).",
            "- Core TAIEX context is unique within each date and is reduced from the 150 repeated v8 rows to one date row.",
            "- Old and split foreign-flow regimes remain separate columns; source missing values remain blank.",
            "- BFI date alignment is not an intraday publication timestamp. PIT eligibility remains false because availability by the 15:00 Taipei cutoff is unverified.",
            "- This is a future W1/W5 candidate sidecar. It is intentionally not merged into the E0–E3 first-round feature matrix.",
            "- No targets, formal database writes, model training, or cloud uploads are included.",
        ]
    ) + "\n"
    readme = "\n".join(
        [
            "# W1/W5 market-regime candidate sidecar",
            "",
            "One date-level row per decision date in the pinned Top-150 v8 parent. It carries four already-prepared TAIEX context values and separate old/split BFI82U foreign-flow z-score candidates.",
            "",
            "Use this as a separate future W1/W5 input. Do not join it into the E0–E3 first-round matrix unless a new experiment version explicitly adds market-flow features.",
            "",
            "The BFI82U sidecar aligns source reports by next-session date only. Its intraday publication time is not pinned, so this package is not PIT-qualified for the 15:00 Asia/Taipei cutoff. Empty values are unknown/missing, not zero.",
            "",
            "The archive contains candidate features and audit metadata only. It contains no labels and grants no source-use or cloud-upload qualification.",
            "",
        ]
    )

    output_root = OUTPUT_DIR.parent
    output_root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{OUTPUT_DIR.name}.", dir=output_root))
    try:
        with (staging / "manifest.json").open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(manifest, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
        (staging / "quality_report.md").write_text(quality_report, encoding="utf-8", newline="\n")
        (staging / "README.md").write_text(readme, encoding="utf-8", newline="\n")
        zip_path = staging / OUTPUT_ZIP.name
        deterministic_zip(
            zip_path,
            {
                "market_regime_by_decision_date.csv.gz": csv_bytes,
                "manifest.json": json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8") + b"\n",
                "quality_report.md": quality_report.encode("utf-8"),
                "README.md": readme.encode("utf-8"),
            },
        )
        zip_sha256 = sha256_path(zip_path)
        receipt = {
            "status": "built_candidate_sidecar",
            "output_zip": str((OUTPUT_DIR / OUTPUT_ZIP.name).relative_to(ROOT)).replace("\\", "/"),
            "output_zip_sha256": zip_sha256,
            "output_zip_bytes": zip_path.stat().st_size,
            "output_csv_member_sha256": csv_member_sha256,
            "row_count": len(output_rows),
            "unique_decision_dates": len(decision_dates),
            "v8_parent_sha256": v8_sha256,
            "e0_e3_bundle_sha256": e0_e3_sha256,
            "bfi_member_sha256": bfi_member_sha256,
            "pit_qualified": False,
            "label_qualified_rows": 0,
            "training_performed": False,
            "cloud_upload_performed": False,
        }
        with (staging / "build_receipt.json").open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(receipt, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
        if OUTPUT_DIR.exists():
            raise FileExistsError(f"refusing_to_overwrite:{OUTPUT_DIR}")
        os.replace(staging, OUTPUT_DIR)
        print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
        return receipt
    except BaseException:
        if staging.exists():
            import shutil

            shutil.rmtree(staging)
        raise


if __name__ == "__main__":
    build()
