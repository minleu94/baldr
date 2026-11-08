from __future__ import annotations

"""Build a broad, read-only TWSE T86 candidate panel for observed local symbols.

The raw T86 captures are immutable inputs. This script emits normalized sparse
source observations plus report-date/session mappings; it does not write the
formal database, produce labels, train models, or upload anything.
"""

import argparse
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any
from zipfile import ZIP_STORED, ZipFile

from build_arena_t86_flow_candidate_bundle import (
    FIELD_NAMES,
    NORMALIZED_COLUMNS,
    _field_index,
    _parse_shares,
    _to_iso_key,
)


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OBSERVED_BUNDLE = REPO_ROOT / "output/ml_arena_observed_population_inputs_20261108_v2/arena_observed_population_inputs.zip"
DEFAULT_CAPTURE_DIR = REPO_ROOT / "output/ml_arena_historical_research_20261107_v8/t86_source"
DEFAULT_SESSIONS = REPO_ROOT / "output/ml_arena_historical_research_20261107_v9/package/taiex_price_index_daily.csv"
DEFAULT_OUTPUT = REPO_ROOT / "output/ml_arena_observed_population_t86_20261108_v1"
DEFAULT_STAGING_ROOT = REPO_ROOT / ".pytest-owned-temp/arena_t86_observed_staging"

PANEL_COLUMNS = (
    "source_report_date",
    "available_session_date",
    "symbol",
    "source_regime",
    "observation_status",
    *NORMALIZED_COLUMNS[6:],
)
REPORT_COLUMNS = (
    "source_report_date",
    "available_session_date",
    "captured_at_utc",
    "response_sha256",
    "payload_sha256",
    "schema_sha256",
    "source_row_count",
    "source_distinct_symbol_count",
    "matched_observed_symbol_rows",
    "matched_observed_symbol_count",
    "source_regime",
    "availability_mapping_status",
)
POPULATION_COLUMNS = (
    "symbol",
    "daily_price_rows",
    "first_observed_date",
    "last_observed_date",
    "rows_ge_60",
    "rows_ge_252",
    "rows_ge_756",
    "rows_with_any_ohlc_null",
    "t86_observed_report_days",
    "t86_coverage_of_capture_days_bp",
    "first_t86_report_date",
    "last_t86_report_date",
    "t86_observation_status",
)


class PanelBuildError(ValueError):
    """Invalid source, population, or output contract."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _json_sha256(value: object) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return _sha256_bytes(payload)


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise PanelBuildError(f"expected_json_object:{path.name}")
    return value


def _read_sessions(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        sessions = [_to_iso_key(row["date"]) for row in csv.DictReader(stream) if row.get("date")]
    if not sessions or sessions != sorted(sessions) or len(sessions) != len(set(sessions)):
        raise PanelBuildError("invalid_taiex_session_calendar")
    return sessions


def _read_observed_population(bundle_zip: Path) -> tuple[list[dict[str, str]], dict[str, Any]]:
    if not bundle_zip.is_file():
        raise PanelBuildError("observed_population_bundle_missing")
    with ZipFile(bundle_zip) as archive:
        names = set(archive.namelist())
        if "manifest.json" not in names or "observed_symbol_population.csv.gz" not in names:
            raise PanelBuildError("observed_population_bundle_members_missing")
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        artifacts = {str(item["path"]): item for item in manifest.get("artifacts", [])}
        population_info = artifacts.get("observed_symbol_population.csv.gz")
        if not population_info:
            raise PanelBuildError("observed_population_artifact_manifest_missing")
        population_bytes = archive.read("observed_symbol_population.csv.gz")
        if _sha256_bytes(population_bytes) != str(population_info.get("sha256") or ""):
            raise PanelBuildError("observed_population_artifact_hash_mismatch")
    rows: list[dict[str, str]] = []
    with gzip.GzipFile(fileobj=io.BytesIO(population_bytes), mode="rb") as compressed:
        with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text_stream:
            for row in csv.DictReader(text_stream):
                symbol = str(row.get("symbol") or "").strip()
                if not symbol:
                    raise PanelBuildError("empty_observed_symbol")
                rows.append({**row, "symbol": symbol})
    symbols = [row["symbol"] for row in rows]
    expected_count = int(manifest.get("daily_price_observed_symbol_count") or 0)
    if len(rows) != expected_count or len(symbols) != len(set(symbols)):
        raise PanelBuildError("observed_population_symbol_count_mismatch")
    return rows, manifest


def _validate_capture_files(capture_dir: Path, capture_report: dict[str, Any]) -> list[Path]:
    expected_count = int(capture_report.get("expected_session_count") or 0)
    successful_count = int(capture_report.get("successful_session_count") or 0)
    if capture_report.get("status") != "complete" or expected_count < 1 or expected_count != successful_count:
        raise PanelBuildError("t86_capture_report_not_complete")
    expected_files = {
        str(item.get("path")): (int(item.get("bytes") or -1), str(item.get("sha256") or ""))
        for item in capture_report.get("raw_files", [])
    }
    raw_files = sorted(capture_dir.glob("*.jsonl.gz"))
    actual_files = {path.name: (path.stat().st_size, _sha256(path)) for path in raw_files}
    if not raw_files or expected_files != actual_files:
        raise PanelBuildError("t86_raw_capture_file_manifest_mismatch")
    return raw_files


def _index_latest_reports(raw_files: list[Path]) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    payload_hashes: dict[str, set[str]] = {}
    record_counts: dict[str, int] = {}
    successful_record_count = 0
    failed_record_count = 0
    for raw_path in raw_files:
        with gzip.open(raw_path, "rt", encoding="utf-8", newline="") as stream:
            for ordinal, line in enumerate(stream, start=1):
                if not line.strip():
                    continue
                record = json.loads(line)
                day = _to_iso_key(str(record.get("requested_date") or ""))
                if record.get("capture_status") != "success":
                    failed_record_count += 1
                    continue
                successful_record_count += 1
                record_counts[day] = record_counts.get(day, 0) + 1
                payload = record.get("payload")
                if not isinstance(payload, dict):
                    raise PanelBuildError(f"t86_payload_missing:{day}")
                payload_sha = _json_sha256(payload)
                saved_payload_sha = str(record.get("payload_sha256") or "")
                if saved_payload_sha and saved_payload_sha != payload_sha:
                    raise PanelBuildError(f"t86_payload_hash_mismatch:{day}")
                payload_hashes.setdefault(day, set()).add(payload_sha)
                fields = payload.get("fields")
                data = payload.get("data")
                if not isinstance(fields, list) or not isinstance(data, list):
                    raise PanelBuildError(f"t86_payload_shape_invalid:{day}")
                schema_sha = _sha256_bytes(
                    json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                )
                if str(record.get("schema_sha256") or "") != schema_sha:
                    raise PanelBuildError(f"t86_schema_hash_mismatch:{day}")
                if int(record.get("row_count") or -1) != len(data) or int(record.get("field_count") or -1) != len(fields):
                    raise PanelBuildError(f"t86_capture_count_mismatch:{day}")
                captured = str(record.get("captured_at_utc") or "")
                response_sha = str(record.get("response_sha256") or "")
                if not captured or len(response_sha) != 64:
                    raise PanelBuildError(f"t86_capture_receipt_incomplete:{day}")
                candidate = {
                    "path_name": raw_path.name,
                    "ordinal": ordinal,
                    "captured_at_utc": captured,
                    "response_sha256": response_sha,
                    "payload_sha256": payload_sha,
                    "schema_sha256": schema_sha,
                    "source_row_count": len(data),
                }
                current = latest.get(day)
                if current is None or captured >= current["captured_at_utc"]:
                    latest[day] = candidate
    conflicts = sorted(day for day, hashes in payload_hashes.items() if len(hashes) > 1)
    if conflicts:
        raise PanelBuildError("t86_duplicate_response_conflict:" + ",".join(conflicts[:10]))
    return latest, {
        "successful_raw_record_count": successful_record_count,
        "failed_raw_record_count": failed_record_count,
        "dates_with_multiple_identical_captures": sum(value > 1 for value in record_counts.values()),
        "duplicate_capture_record_count": sum(max(0, value - 1) for value in record_counts.values()),
    }


def _normalized_values(field_index: dict[str, int], regime: str, fields: list[Any], raw_row: list[Any], *, day: str, symbol: str) -> dict[str, int | None]:
    raw_by_name = {str(name).strip(): raw_row[position] for position, name in enumerate(fields)}
    output: dict[str, int | None] = {}
    for column in NORMALIZED_COLUMNS[6:]:
        source_key = column.removesuffix("_shares")
        source_field = FIELD_NAMES.get(source_key)
        output[column] = None if source_field is None else _parse_shares(
            raw_by_name.get(source_field), day=day, symbol=symbol, field=source_field
        )
    if regime == "foreign_legacy" and output["foreign_legacy_net_shares"] is None:
        raise PanelBuildError(f"legacy_foreign_net_missing:{day}:{symbol}")
    if regime == "foreign_split_ex_dealer" and (
        output["foreign_ex_dealer_net_shares"] is None or output["foreign_dealer_net_shares"] is None
    ):
        raise PanelBuildError(f"split_foreign_net_missing:{day}:{symbol}")
    return output


def _write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def build_panel(observed_bundle: Path, capture_dir: Path, sessions_path: Path, output_dir: Path, staging_root: Path) -> dict[str, Any]:
    output_dir = output_dir if output_dir.is_absolute() else REPO_ROOT / output_dir
    output_dir = Path(os.path.abspath(os.fspath(output_dir)))
    output_root = Path(os.path.abspath(os.fspath(REPO_ROOT / "output")))
    if output_dir == output_root or not output_dir.is_relative_to(output_root):
        raise PanelBuildError("output_must_be_under_repo_output")
    if output_dir.exists():
        raise PanelBuildError("output_exists_create_only")
    if not observed_bundle.is_file() or not sessions_path.is_file():
        raise PanelBuildError("input_file_missing")

    population_rows, observed_manifest = _read_observed_population(observed_bundle)
    population = {row["symbol"]: row for row in population_rows}
    symbols = set(population)
    sessions = _read_sessions(sessions_path)
    available_by_source = {sessions[index]: sessions[index + 1] for index in range(len(sessions) - 1)}
    capture_report_path = capture_dir / "collection_report.json"
    capture_report = _read_json(capture_report_path)
    raw_files = _validate_capture_files(capture_dir, capture_report)
    latest, duplicate_stats = _index_latest_reports(raw_files)
    expected_sessions = set(sessions)
    if set(latest) != expected_sessions:
        missing = sorted(expected_sessions - set(latest))
        extra = sorted(set(latest) - expected_sessions)
        raise PanelBuildError(f"t86_report_session_set_mismatch:missing={len(missing)}:extra={len(extra)}")
    if _to_iso_key(str(capture_report.get("session_first_date") or "")) != sessions[0]:
        raise PanelBuildError("t86_capture_first_session_mismatch")
    if _to_iso_key(str(capture_report.get("session_last_date") or "")) != sessions[-1]:
        raise PanelBuildError("t86_capture_last_session_mismatch")

    staging_root.mkdir(parents=True, exist_ok=True)
    staging_dir = Path(tempfile.mkdtemp(prefix="t86-panel-", dir=staging_root))
    try:
        panel_path = staging_dir / "t86_observed_symbol_source_observations.csv.gz"
        report_path = staging_dir / "t86_source_report_sessions.csv"
        coverage_path = staging_dir / "t86_observed_symbol_coverage.csv"
        report_rows = 0
        panel_rows = 0
        panel_missing_by_column = {column: 0 for column in NORMALIZED_COLUMNS[6:]}
        coverage_count = {symbol: 0 for symbol in symbols}
        first_source = {symbol: "" for symbol in symbols}
        last_source = {symbol: "" for symbol in symbols}
        matched_symbols_by_day: dict[str, int] = {}

        with gzip.open(panel_path, "wt", encoding="utf-8", newline="", compresslevel=1) as panel_stream:
            panel_writer = csv.DictWriter(panel_stream, fieldnames=PANEL_COLUMNS, lineterminator="\n")
            panel_writer.writeheader()
            report_stream = report_path.open("w", encoding="utf-8", newline="")
            try:
                report_writer = csv.DictWriter(report_stream, fieldnames=REPORT_COLUMNS, lineterminator="\n")
                report_writer.writeheader()
                for raw_path in raw_files:
                    with gzip.open(raw_path, "rt", encoding="utf-8", newline="") as raw_stream:
                        for ordinal, line in enumerate(raw_stream, start=1):
                            if not line.strip():
                                continue
                            locator_record = None
                            try:
                                peek = json.loads(line)
                            except json.JSONDecodeError as exc:
                                raise PanelBuildError(f"invalid_capture_json:{raw_path.name}:{ordinal}") from exc
                            day = _to_iso_key(str(peek.get("requested_date") or ""))
                            selected = latest.get(day)
                            if selected and selected["path_name"] == raw_path.name and selected["ordinal"] == ordinal:
                                locator_record = peek
                            if locator_record is None:
                                continue
                            payload = locator_record.get("payload")
                            if not isinstance(payload, dict):
                                raise PanelBuildError(f"selected_payload_missing:{day}")
                            fields = payload.get("fields")
                            rows = payload.get("data")
                            if not isinstance(fields, list) or not isinstance(rows, list):
                                raise PanelBuildError(f"selected_payload_shape_invalid:{day}")
                            field_index, regime = _field_index(fields, day)
                            field_index = {str(name).strip(): position for position, name in enumerate(fields)}
                            symbol_index = field_index.get(FIELD_NAMES["symbol"])
                            if symbol_index is None:
                                raise PanelBuildError(f"t86_symbol_field_missing:{day}")
                            seen_all: set[str] = set()
                            matched_day: set[str] = set()
                            regime_by_day: str | None = None
                            for raw_row in rows:
                                if not isinstance(raw_row, list) or len(raw_row) != len(fields):
                                    raise PanelBuildError(f"t86_row_shape_mismatch:{day}")
                                symbol = str(raw_row[symbol_index]).strip()
                                if not symbol:
                                    raise PanelBuildError(f"empty_t86_symbol:{day}")
                                if symbol in seen_all:
                                    raise PanelBuildError(f"duplicate_t86_symbol:{day}:{symbol}")
                                seen_all.add(symbol)
                                if symbol not in symbols:
                                    continue
                                values = _normalized_values(field_index, regime, fields, raw_row, day=day, symbol=symbol)
                                if regime_by_day is None:
                                    regime_by_day = regime
                                elif regime_by_day != regime:
                                    raise PanelBuildError(f"mixed_t86_schema_regime:{day}")
                                available_session = available_by_source.get(day, "")
                                output_row = {
                                    "source_report_date": f"{day[:4]}-{day[4:6]}-{day[6:8]}",
                                    "available_session_date": (
                                        f"{available_session[:4]}-{available_session[4:6]}-{available_session[6:8]}"
                                        if available_session else ""
                                    ),
                                    "symbol": symbol,
                                    "source_regime": regime,
                                    "observation_status": "observed",
                                    **{column: "" if value is None else str(value) for column, value in values.items()},
                                }
                                panel_writer.writerow(output_row)
                                panel_rows += 1
                                matched_day.add(symbol)
                                coverage_count[symbol] += 1
                                first_source[symbol] = first_source[symbol] or day
                                last_source[symbol] = day
                                for column, value in values.items():
                                    if value is None:
                                        panel_missing_by_column[column] += 1
                            matched_symbols_by_day[day] = len(matched_day)
                            available_status = "next_taiex_session" if day in available_by_source else "no_next_session_in_calendar"
                            report_writer.writerow({
                                "source_report_date": f"{day[:4]}-{day[4:6]}-{day[6:8]}",
                                "available_session_date": (
                                    f"{available_by_source[day][:4]}-{available_by_source[day][4:6]}-{available_by_source[day][6:8]}"
                                    if day in available_by_source else ""
                                ),
                                "captured_at_utc": selected["captured_at_utc"],
                                "response_sha256": selected["response_sha256"],
                                "payload_sha256": selected["payload_sha256"],
                                "schema_sha256": selected["schema_sha256"],
                                "source_row_count": len(rows),
                                "source_distinct_symbol_count": len(seen_all),
                                "matched_observed_symbol_rows": len(matched_day),
                                "matched_observed_symbol_count": len(matched_day),
                                "source_regime": regime_by_day or "unknown",
                                "availability_mapping_status": available_status,
                            })
                            report_rows += 1
            finally:
                report_stream.close()

        with coverage_path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=POPULATION_COLUMNS, lineterminator="\n")
            writer.writeheader()
            for symbol in sorted(symbols):
                observed_days = coverage_count[symbol]
                source_dates = [value for value in (first_source[symbol], last_source[symbol]) if value]
                writer.writerow({
                    **population[symbol],
                    "t86_observed_report_days": observed_days,
                    "t86_coverage_of_capture_days_bp": round(observed_days * 10000 / len(sessions)),
                    "first_t86_report_date": first_source[symbol],
                    "last_t86_report_date": last_source[symbol],
                    "t86_observation_status": "observed_in_some_reports" if source_dates else "no_matching_t86_rows",
                })

        artifacts = {}
        for path in (panel_path, report_path, coverage_path):
            artifacts[path.name] = {"sha256": _sha256(path), "size_bytes": path.stat().st_size}
        manifest = {
            "schema_version": "baldr.ml_arena.observed_population_t86_panel.v1",
            "built_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "input_population_bundle": {
                "path_name": observed_bundle.name,
                "sha256": _sha256(observed_bundle),
                "observed_symbol_count": len(symbols),
                "source_daily_price_rows": int(observed_manifest.get("daily_price_row_count") or 0),
            },
            "input_t86_capture": {
                "capture_report_sha256": _sha256(capture_report_path),
                "capture_raw_file_count": len(raw_files),
                "expected_session_count": len(sessions),
                "first_report_date": sessions[0],
                "last_report_date": sessions[-1],
                **duplicate_stats,
            },
            "population_definition": "exact code strings observed in the local daily_prices table, matched against full TWSE T86 reports",
            "coverage": {
                "source_report_session_count": report_rows,
                "normalized_matched_source_observation_rows": panel_rows,
                "symbols_with_any_t86_observation": sum(count > 0 for count in coverage_count.values()),
                "symbols_with_no_t86_observation": sum(count == 0 for count in coverage_count.values()),
                "source_rows_by_report_date": matched_symbols_by_day,
                "null_or_placeholder_counts_by_flow_field": panel_missing_by_column,
            },
            "availability_mapping": {
                "rule": "source report date maps to the next TAIEX session in the captured calendar",
                "last_report_mapping": "blank when no next session exists in the captured calendar",
                "interpretation": "candidate lagged source panel; source captured-at clocks and report dates are preserved separately",
            },
            "qualification": {
                "candidate_only": True,
                "market_scope": "TWSE T86 source only; no TPEx institutional-flow observations are added",
                "missing_row_semantics": "sparse source observation absent; never interpreted as zero flow",
                "missing_value_semantics": "blank means source field absent or source placeholder; never imputed to zero",
                "historical_universe_eligibility": False,
                "labels_generated": False,
                "model_training_performed": False,
                "cloud_upload_performed": False,
                "formal_database_writes": False,
            },
            "artifacts": artifacts,
        }
        _write_json(staging_dir / "manifest.json", manifest)
        (staging_dir / "quality_report.md").write_text(_quality_report(manifest), encoding="utf-8", newline="\n")
        (staging_dir / "README_COLAB_INPUTS.md").write_text(_readme(manifest), encoding="utf-8", newline="\n")

        archive_path = staging_dir / "arena_observed_population_t86_candidates.zip"
        with ZipFile(archive_path, "w", compression=ZIP_STORED) as archive:
            for path in (panel_path, report_path, coverage_path, staging_dir / "manifest.json", staging_dir / "quality_report.md", staging_dir / "README_COLAB_INPUTS.md"):
                archive.write(path, arcname=path.name)
            archive.write(capture_report_path, arcname="raw_t86/collection_report.json")
            for raw_path in raw_files:
                archive.write(raw_path, arcname="raw_t86/" + raw_path.name)
        with ZipFile(archive_path) as archive:
            corrupt = archive.testzip()
            if corrupt:
                raise PanelBuildError(f"zip_crc_error:{corrupt}")
            archive_member_count = len(archive.namelist())
        archive_sha = _sha256(archive_path)
        (staging_dir / "arena_observed_population_t86_candidates.zip.sha256").write_text(
            f"{archive_sha}  {archive_path.name}\n", encoding="ascii", newline="\n"
        )
        report = {
            "status": "built",
            "archive_sha256": archive_sha,
            "archive_size_bytes": archive_path.stat().st_size,
            "archive_member_count": archive_member_count,
            "panel_rows": panel_rows,
            "report_rows": report_rows,
            "observed_symbols": len(symbols),
            "capture_sessions": len(sessions),
            "capture_raw_files": len(raw_files),
            "destination": str(output_dir),
        }
        _write_json(staging_dir / "source_bundle_report.json", report)
        output_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(staging_dir, output_dir)
        return report
    finally:
        shutil.rmtree(staging_dir, ignore_errors=True)


def _quality_report(manifest: dict[str, Any]) -> str:
    coverage = manifest["coverage"]
    capture = manifest["input_t86_capture"]
    return "\n".join((
        "# Arena observed-population T86 source panel quality report",
        "",
        f"- Observed local price-code strings: {manifest['input_population_bundle']['observed_symbol_count']:,}.",
        f"- Full-market TWSE T86 source reports: {capture['expected_session_count']:,} sessions ({capture['first_report_date']}–{capture['last_report_date']}); {capture['capture_raw_file_count']} hash-checked raw files.",
        f"- Normalized source observations matching local codes: {coverage['normalized_matched_source_observation_rows']:,} rows.",
        f"- Local codes with any T86 row: {coverage['symbols_with_any_t86_observation']:,}; without a matched row: {coverage['symbols_with_no_t86_observation']:,}.",
        "- `available_session_date` maps each after-close report date to the next TAIEX session; the last report has no next session in this calendar and stays blank.",
        "- Source rows are sparse. A missing code/date join is missing, not zero; source placeholders remain blank.",
        "- T86 is a TWSE source. The panel does not fill TPEx flows, labels, historical tradable-universe membership, or costs.",
        "- The original compressed T86 response captures and collection report are included in the ZIP for offline inspection.",
        "- No formal database was written; no model was trained; nothing was uploaded.",
        "",
    ))


def _readme(manifest: dict[str, Any]) -> str:
    return "\n".join((
        "# Colab inputs: observed-population T86 candidate panel",
        "",
        "This add-on contains normalized TWSE T86 source observations matched by exact code string to the local daily-price observed-code set, plus all captured raw T86 responses.",
        "",
        "## Files",
        "",
        "- `t86_observed_symbol_source_observations.csv.gz`: sparse rows with `source_report_date`, mapped next-session `available_session_date`, code, schema regime, observation status, and normalized share counts.",
        "- `t86_source_report_sessions.csv`: one row per report date with raw row counts, schema hash, response/payload hashes, and next-session mapping.",
        "- `t86_observed_symbol_coverage.csv`: local observed-code row counts and T86 report coverage counts.",
        "- `raw_t86/`: original `.jsonl.gz` captures and the capture report.",
        "",
        "## Join and missing values",
        "",
        "Join the sparse panel to price decisions by `symbol` and `available_session_date`. Blank numeric fields remain missing. A code/date pair not present in the sparse panel is not a zero-flow observation.",
        "",
        f"The input population has {manifest['input_population_bundle']['observed_symbol_count']:,} exact code strings. This source is TWSE T86 only; TPEx flows are not included. It is a research candidate and has no forward labels.",
        "",
        "No model training or upload was performed.",
        "",
    ))


def main() -> int:
    parser = argparse.ArgumentParser(description="Build an observed-population TWSE T86 research source panel")
    parser.add_argument("--observed-bundle", type=Path, default=DEFAULT_OBSERVED_BUNDLE)
    parser.add_argument("--capture-dir", type=Path, default=DEFAULT_CAPTURE_DIR)
    parser.add_argument("--sessions-csv", type=Path, default=DEFAULT_SESSIONS)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--staging-root", type=Path, default=DEFAULT_STAGING_ROOT)
    args = parser.parse_args()
    try:
        result = build_panel(args.observed_bundle, args.capture_dir, args.sessions_csv, args.output, args.staging_root)
    except (PanelBuildError, OSError, json.JSONDecodeError, csv.Error) as exc:
        print(json.dumps({"status": "rejected", "reason": str(exc)}, ensure_ascii=False, sort_keys=True), flush=True)
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
