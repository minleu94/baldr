from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import date, datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from data_module.pit_taxonomy_security_adapter import (  # noqa: E402
    PIT_TAXONOMY_SECURITY_ADAPTER_VERSION,
    parse_official_isin_security_source,
)


SCHEMA_VERSION = "baldr.arena.security_type_snapshot_candidate.v1"
EXPECTED_MATRIX_PREFIX = ("sample_id", "decision_date", "decision_at", "symbol")
OUTPUT_COLUMNS = (
    "symbol",
    "matrix_row_count",
    "matrix_first_decision_date",
    "matrix_last_decision_date",
    "current_snapshot_effective_from",
    "security_type_candidate",
    "type_evidence_status",
    "eligible_common_equity_candidate",
    "market_scopes",
    "sections",
    "cfi_codes",
    "security_record_count",
    "isin_identity_count",
    "evidence_row_sha256s",
    "taxonomy_identity_type",
    "taxonomy_crosscheck_status",
)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return value


def _read_matrix_prefix(path: Path) -> tuple[dict[str, dict[str, Any]], int, str, str]:
    per_symbol: dict[str, dict[str, Any]] = {}
    row_count = 0
    minimum_date = "9999-12-31"
    maximum_date = "0000-01-01"
    with gzip.open(path, mode="rt", encoding="utf-8", newline="") as stream:
        header = stream.readline().rstrip("\r\n").split(",")
        if tuple(header[:4]) != EXPECTED_MATRIX_PREFIX:
            raise ValueError(f"Unexpected matrix prefix: {header[:4]!r}")
        for line_number, line in enumerate(stream, start=2):
            prefix = line.rstrip("\r\n").split(",", 4)
            if len(prefix) != 5:
                raise ValueError(f"Malformed matrix prefix at line {line_number}")
            sample_id, decision_date, decision_at, symbol = prefix[:4]
            if not sample_id or not symbol or '"' in ",".join(prefix[:4]):
                raise ValueError(f"Quoted or empty identity field at line {line_number}")
            parsed_date = date.fromisoformat(decision_date)
            if not decision_at.startswith(decision_date + "T"):
                raise ValueError(f"decision_at/date mismatch at line {line_number}")
            item = per_symbol.setdefault(
                symbol,
                {
                    "row_count": 0,
                    "first_decision_date": decision_date,
                    "last_decision_date": decision_date,
                },
            )
            item["row_count"] += 1
            if decision_date < item["first_decision_date"]:
                item["first_decision_date"] = decision_date
            if decision_date > item["last_decision_date"]:
                item["last_decision_date"] = decision_date
            minimum_date = min(minimum_date, decision_date)
            maximum_date = max(maximum_date, decision_date)
            row_count += 1
            del parsed_date
    if row_count == 0:
        raise ValueError("Arena matrix is empty")
    return per_symbol, row_count, minimum_date, maximum_date


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def build_candidate_bundle(
    *,
    matrix_gzip: Path,
    security_source: Path,
    security_source_metadata: Path,
    capture_receipt: Path,
    taxonomy_identity: Path,
    output_dir: Path,
) -> dict[str, Any]:
    inputs = {
        "matrix_gzip": matrix_gzip.resolve(strict=True),
        "security_source": security_source.resolve(strict=True),
        "security_source_metadata": security_source_metadata.resolve(strict=True),
        "capture_receipt": capture_receipt.resolve(strict=True),
        "taxonomy_identity": taxonomy_identity.resolve(strict=True),
    }
    final_output = output_dir.resolve()
    if final_output.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {final_output}")
    if any(final_output == path or final_output in path.parents for path in inputs.values()):
        raise ValueError("Output path must not contain or replace any input file")

    matrix_sha256 = _sha256_file(inputs["matrix_gzip"])
    source_bytes = inputs["security_source"].read_bytes()
    source_sha256 = hashlib.sha256(source_bytes).hexdigest()
    metadata = _read_json(inputs["security_source_metadata"])
    receipt = _read_json(inputs["capture_receipt"])
    identity = _read_json(inputs["taxonomy_identity"])

    source_metadata_hash = str(metadata.get("raw_sha256", "")).removeprefix("sha256:")
    http_metadata = metadata.get("http_metadata")
    if not isinstance(http_metadata, dict):
        raise ValueError("Official security source HTTP metadata is missing")
    if source_sha256 != source_metadata_hash:
        raise ValueError("Official security source SHA-256 does not match its custody metadata")
    if len(source_bytes) != metadata.get("raw_bytes"):
        raise ValueError("Official security source byte count does not match custody metadata")
    if http_metadata.get("http_status") != 200 or http_metadata.get("body_truncated") is not False:
        raise ValueError("Official security source was not captured as a complete HTTP 200 response")
    if receipt.get("candidate_only") is not True or receipt.get("research_only") is not True:
        raise ValueError("Capture receipt does not mark the source as research-only candidate evidence")
    if receipt.get("formal_credit") is not False:
        raise ValueError("Capture receipt unexpectedly grants formal credit")
    if identity.get("effective_from") != receipt.get("capture_date"):
        raise ValueError("Taxonomy identity and security source effective dates differ")
    if identity.get("taxonomy_coverage_complete") is not True:
        raise ValueError("Taxonomy identity is not marked complete for its own denominator")

    per_symbol, matrix_rows, matrix_min_date, matrix_max_date = _read_matrix_prefix(
        inputs["matrix_gzip"]
    )
    records = parse_official_isin_security_source(source_bytes)
    records_by_symbol: dict[str, list[Any]] = defaultdict(list)
    matrix_symbols = set(per_symbol)
    for record in records:
        if record.symbol in matrix_symbols:
            records_by_symbol[record.symbol].append(record)

    identity_types = identity.get("security_type_by_symbol", {})
    rows: list[dict[str, str]] = []
    type_symbol_counts: Counter[str] = Counter()
    type_row_counts: Counter[str] = Counter()
    status_symbol_counts: Counter[str] = Counter()
    status_row_counts: Counter[str] = Counter()
    crosscheck_counts: Counter[str] = Counter()

    for symbol in sorted(per_symbol):
        matrix_item = per_symbol[symbol]
        evidence = records_by_symbol.get(symbol, [])
        types = sorted({record.security_type for record in evidence})
        markets = sorted({record.market_scope for record in evidence})
        sections = sorted({record.section for record in evidence})
        cfi_codes = sorted({record.cfi_code for record in evidence if record.cfi_code})
        isins = {record.isin_code for record in evidence if record.isin_code}
        evidence_hashes = sorted({record.row_hash for record in evidence if record.row_hash})
        eligibility = {record.eligible_common_equity for record in evidence}

        if not evidence:
            type_candidate = ""
            evidence_status = "missing_from_current_snapshot"
            eligible_candidate = ""
        elif len(types) != 1:
            type_candidate = ""
            evidence_status = "conflicting_security_types"
            eligible_candidate = ""
        else:
            type_candidate = types[0]
            evidence_status = "single_type_exact_symbol_match"
            eligible_candidate = str(next(iter(eligibility))).lower() if len(eligibility) == 1 else "conflict"

        identity_type = str(identity_types.get(symbol, ""))
        if not identity_type:
            crosscheck = "not_in_taxonomy_identity_denominator"
        elif not evidence:
            crosscheck = "taxonomy_match_but_raw_record_missing"
        elif len(types) != 1:
            crosscheck = "raw_source_type_conflict"
        elif identity_type == type_candidate:
            crosscheck = "match"
        else:
            crosscheck = "type_disagreement"

        item = {
            "symbol": symbol,
            "matrix_row_count": str(matrix_item["row_count"]),
            "matrix_first_decision_date": matrix_item["first_decision_date"],
            "matrix_last_decision_date": matrix_item["last_decision_date"],
            "current_snapshot_effective_from": str(identity["effective_from"]),
            "security_type_candidate": type_candidate,
            "type_evidence_status": evidence_status,
            "eligible_common_equity_candidate": eligible_candidate,
            "market_scopes": ";".join(markets),
            "sections": ";".join(sections),
            "cfi_codes": ";".join(cfi_codes),
            "security_record_count": str(len(evidence)),
            "isin_identity_count": str(len(isins)),
            "evidence_row_sha256s": ";".join(evidence_hashes),
            "taxonomy_identity_type": identity_type,
            "taxonomy_crosscheck_status": crosscheck,
        }
        rows.append(item)
        status_symbol_counts[evidence_status] += 1
        status_row_counts[evidence_status] += matrix_item["row_count"]
        crosscheck_counts[crosscheck] += 1
        if type_candidate:
            type_symbol_counts[type_candidate] += 1
            type_row_counts[type_candidate] += matrix_item["row_count"]

    if len(rows) != len(per_symbol):
        raise AssertionError("Candidate output does not cover each matrix symbol exactly once")
    if sum(item["row_count"] for item in per_symbol.values()) != matrix_rows:
        raise AssertionError("Per-symbol row counts do not reconcile to matrix row count")

    source_url = str(http_metadata.get("final_url", ""))
    available_at = str(http_metadata.get("captured_at", ""))
    created_at = datetime.now(timezone.utc).isoformat()
    summary: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "status": "snapshot_candidate_only",
        "classification_time_scope": "single_official_snapshot_only_do_not_backcast",
        "created_at_utc": created_at,
        "source_effective_from": identity["effective_from"],
        "source_available_at": available_at,
        "source_url": source_url,
        "source_capture_date": receipt.get("capture_date"),
        "source_capture_attempt_id": receipt.get("attempt_id"),
        "source_research_only": True,
        "source_formal_credit": False,
        "source_parser_version": PIT_TAXONOMY_SECURITY_ADAPTER_VERSION,
        "source_raw_sha256": source_sha256,
        "source_raw_bytes": len(source_bytes),
        "official_parsed_security_record_count": len(records),
        "taxonomy_identity_denominator_symbol_count": len(identity_types),
        "matrix_path": str(inputs["matrix_gzip"]),
        "matrix_sha256": matrix_sha256,
        "matrix_row_count": matrix_rows,
        "matrix_unique_symbol_count": len(per_symbol),
        "matrix_decision_date_min": matrix_min_date,
        "matrix_decision_date_max": matrix_max_date,
        "candidate_symbol_counts_by_type": dict(sorted(type_symbol_counts.items())),
        "candidate_row_counts_by_type": dict(sorted(type_row_counts.items())),
        "evidence_status_symbol_counts": dict(sorted(status_symbol_counts.items())),
        "evidence_status_row_counts": dict(sorted(status_row_counts.items())),
        "taxonomy_crosscheck_symbol_counts": dict(sorted(crosscheck_counts.items())),
        "limitations": [
            "This is one current security-type snapshot with effective_from bound to the source date; it does not provide historical type episodes.",
            "Do not join the snapshot type backward or forward across the matrix decision dates as if it were point-in-time history.",
            "A missing exact code in the current ISIN snapshot remains unknown; it is not inferred from code shape, company name, price history, or termination status.",
            "The source capture is explicitly research_only and formal_credit=false; this sidecar does not grant production or historical PIT qualification.",
            "This sidecar does not modify the v7 matrix, primary labels, formal database, Colab package, or training inputs.",
        ],
    }

    parent = final_output.parent
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".{final_output.name}.tmp-", dir=parent) as temp_name:
        staging = Path(temp_name)
        csv_path = staging / "security_type_snapshot_candidates.csv"
        with csv_path.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=OUTPUT_COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)

        readback: list[dict[str, str]] = []
        with csv_path.open("r", encoding="utf-8", newline="") as stream:
            readback.extend(csv.DictReader(stream))
        if len(readback) != len(rows) or {row["symbol"] for row in readback} != matrix_symbols:
            raise AssertionError("Candidate CSV readback does not match matrix symbol denominator")
        readback_row_sum = sum(int(row["matrix_row_count"]) for row in readback)
        if readback_row_sum != matrix_rows:
            raise AssertionError("Candidate CSV readback row counts do not reconcile")

        summary["candidate_csv_sha256"] = _sha256_file(csv_path)
        summary["candidate_csv_row_count"] = len(readback)
        summary["candidate_csv_matrix_row_sum"] = readback_row_sum
        summary["candidate_readback_status"] = "pass"
        _write_json(staging / "manifest.json", summary)

        report_lines = [
            "# Arena security-type snapshot candidates",
            "",
            "Status: candidate-only snapshot annotation. It is not a historical security master.",
            "",
            f"- Matrix: {matrix_rows:,} rows, {len(per_symbol):,} symbols, {matrix_min_date}–{matrix_max_date}.",
            f"- Official source: {source_url}; effective from {identity['effective_from']}; captured {available_at}.",
            f"- Official source SHA-256: `{source_sha256}`; parser `{PIT_TAXONOMY_SECURITY_ADAPTER_VERSION}` parsed {len(records):,} security records.",
            f"- Matrix SHA-256: `{matrix_sha256}`.",
            "",
            "## Exact-symbol candidate coverage",
            "",
        ]
        for status, count in sorted(status_symbol_counts.items()):
            report_lines.append(
                f"- `{status}`: {count:,} symbols / {status_row_counts[status]:,} matrix rows."
            )
        report_lines.extend(["", "## Type candidates", ""])
        for security_type, count in sorted(type_symbol_counts.items()):
            report_lines.append(
                f"- `{security_type}`: {count:,} symbols / {type_row_counts[security_type]:,} matrix rows."
            )
        report_lines.extend(
            [
                "",
                "## Limits",
                "",
                *[f"- {item}" for item in summary["limitations"]],
                "",
                "The parent v7 candidate matrix remains unchanged. Use this CSV only to inspect explicit source evidence at the stated snapshot date.",
                "",
            ]
        )
        (staging / "quality_report.md").write_text("\n".join(report_lines), encoding="utf-8")
        (staging / "README.md").write_text(
            "本資料夾是 Baldr Arena v7 的證券類別快照候選旁證。來源是 2026-10-08 的官方 ISIN 全證券原件，"
            "用既有 `official-isin-security-adapter.v1` 解析後與 v7 代碼精確比對。此來源只描述單一快照，"
            "不得將類別倒推到 2014–2026 的歷史決策日，也不得據此宣稱歷史普通股母體完整。"
            "不修改正式資料庫、v7 矩陣或訓練資料；來源收據明示 research-only、formal-credit=false。\n",
            encoding="utf-8",
        )
        summary["quality_report_sha256"] = _sha256_file(staging / "quality_report.md")
        summary["readme_sha256"] = _sha256_file(staging / "README.md")
        _write_json(staging / "manifest.json", summary)
        if final_output.exists():
            raise FileExistsError(f"Refusing to overwrite output created during build: {final_output}")
        os.replace(staging, final_output)

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="建立 Arena 目前官方證券類別快照候選旁證。")
    parser.add_argument("--matrix-gzip", type=Path, required=True)
    parser.add_argument("--security-source", type=Path, required=True)
    parser.add_argument("--security-source-metadata", type=Path, required=True)
    parser.add_argument("--capture-receipt", type=Path, required=True)
    parser.add_argument("--taxonomy-identity", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    summary = build_candidate_bundle(
        matrix_gzip=args.matrix_gzip,
        security_source=args.security_source,
        security_source_metadata=args.security_source_metadata,
        capture_receipt=args.capture_receipt,
        taxonomy_identity=args.taxonomy_identity,
        output_dir=args.output_dir,
    )
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
