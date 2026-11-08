from __future__ import annotations

"""建立可確認減資因子的全體觀測矩陣 target-only 候選附件。"""

import argparse
import csv
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import date, datetime, time, timezone
from decimal import Decimal, localcontext
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
from typing import Any
from zipfile import ZIP_STORED, ZipFile


REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts/research"))

import build_arena_observed_population_matrix_v10 as v10  # noqa: E402  # 載入現有還原價計算契約


V12_DIR = REPO_ROOT / "output/ml_arena_observed_population_20261108_v12"
V12_ARCHIVE = V12_DIR / "arena_observed_population_v12_colab.zip"
V12_DATA = V12_DIR / "arena_dataset.csv.gz"
BENCHMARK_ARCHIVE = (
    REPO_ROOT
    / "output/ml_arena_liquid150_benchmark_identity_colab_dataset_20261108_v5"
    / "arena_liquid150_t86_action_context_benchmark_identity_dataset_v5.zip"
)
DEFAULT_OUTPUT_DIR = (
    REPO_ROOT / ".pytest-owned-temp/baldr-arena-reduction-target-candidates-20261108-01/output_v1"
)
PACKAGE_NAME = "arena_observed_population_reduction_target_candidates_v1.zip"
TARGET_MEMBER = "reduction_target_candidates.csv.gz"
LINEAGE_MEMBER = "capital_reduction_factor_lineage.csv.gz"
SOURCE_ID = "twse.TWTAUU.capital_reduction_result"
FACTOR_EVENT_TYPE = "capital_reduction_resume_result"
UNAVAILABLE_STATUS = "action_factor_unavailable_in_holding_window"
EVENT_KEYS = {
    ("2408", "2014-09-09"),
    ("2438", "2014-11-21"),
    ("3536", "2015-03-20"),
    ("5906", "2016-07-14"),
}
EXCLUDED_EVENT_KEYS = {("3536", "2015-03-20")}
EXPECTED_PARENT_ARCHIVE_SHA256 = "7d06b5d829f2f01dc6295de29165a634b842fcee6ebdf6df95a9a64f245c32fb"
EXPECTED_PARENT_ROWS = 5_293_734
EXPECTED_PARENT_UNAVAILABLE_ROWS = 35


class BuildError(ValueError):
    """來源列或 target 候選不符合狹義契約。"""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _zip_member_sha(archive: ZipFile, member: str) -> str:
    digest = hashlib.sha256()
    with archive.open(member, "r") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_gzip_csv(path: Path, fields: tuple[str, ...], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as binary_stream:
        with gzip.GzipFile(fileobj=binary_stream, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text_stream:
                writer = csv.DictWriter(text_stream, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)


def _load_factor_lineage(v2_archive: ZipFile) -> tuple[list[dict[str, Any]], dict[tuple[str, str], dict[str, Any]]]:
    source_events: dict[tuple[str, str], dict[str, Any]] = {}
    for line in v10._read_text_from_zip(v2_archive, "corporate_action_source_events_candidate.jsonl"):
        if not line.strip():
            continue
        event = json.loads(line)
        symbol = str(event.get("symbol") or "").strip()
        if symbol not in {item[0] for item in EVENT_KEYS}:
            continue
        event_id = str(event.get("event_id") or "")
        record_hash = str(event.get("source_record_hash") or "")
        if event_id and record_hash:
            source_events[(event_id, record_hash)] = event

    rows: list[dict[str, Any]] = []
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for line_number, line in enumerate(
        v10._read_text_from_zip(v2_archive, "corporate_action_factors_candidate.jsonl"), start=1
    ):
        if not line.strip():
            continue
        factor_record = json.loads(line)
        if (
            factor_record.get("source_id") != SOURCE_ID
            or factor_record.get("event_type") != FACTOR_EVENT_TYPE
        ):
            continue
        symbol = str(factor_record.get("symbol") or "").strip()
        event_day = str(factor_record.get("effective_from") or "")[:10]
        key = (symbol, event_day)
        if key not in EVENT_KEYS:
            continue
        body = {name: value for name, value in factor_record.items() if name != "content_sha256"}
        if factor_record.get("content_sha256") != v10._canonical_hash(body):
            raise BuildError(f"factor_content_hash_mismatch:{line_number}")
        event_id = str(factor_record.get("source_event_id") or "")
        record_hash = str(factor_record.get("source_record_hash") or "")
        event = source_events.get((event_id, record_hash))
        if event is None:
            raise BuildError(f"source_event_revision_missing:{symbol}:{event_day}:{line_number}")
        source_record = event.get("source_record")
        if not isinstance(source_record, dict):
            raise BuildError(f"source_record_missing:{symbol}:{event_day}:{line_number}")
        factor = Decimal(str(factor_record.get("adjustment_factor") or ""))
        pre = Decimal(str(factor_record.get("pre_event_reference_value") or ""))
        post = Decimal(str(factor_record.get("post_event_reference_value") or ""))
        with localcontext() as context:
            context.prec = 28
            if factor <= 0 or pre <= 0 or post <= 0 or factor != post / pre:
                raise BuildError(f"factor_formula_mismatch:{symbol}:{event_day}:{line_number}")
        record = {
            "symbol": symbol,
            "effective_date": event_day,
            "source_id": SOURCE_ID,
            "event_type": FACTOR_EVENT_TYPE,
            "source_event_id": event_id,
            "event_chain_id": str(event.get("event_chain_id") or ""),
            "source_record_hash": record_hash,
            "source_version": str(factor_record.get("source_version") or ""),
            "available_at": str(factor_record.get("available_at") or ""),
            "adjustment_factor": format(factor, "f"),
            "pre_event_reference_value": format(pre, "f"),
            "post_event_reference_value": format(post, "f"),
            "source_detail_date": str(event.get("effective_at") or ""),
            "issuer_name_as_observed": str(source_record.get("名稱") or source_record.get("股票名稱") or ""),
            "source_pre_event_close": str(source_record.get("停止買賣前收盤價格") or ""),
            "source_resumption_reference_price": str(source_record.get("恢復買賣參考價") or ""),
            "source_ex_right_reference_price": str(source_record.get("除權參考價") or ""),
            "factor_candidate_eligible": False,
            "factor_candidate_reason": "",
            "source_event_json": json.dumps(event, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            "factor_record_json": json.dumps(factor_record, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        }
        rows.append(record)
        groups[key].append(record)

    if len(rows) != 9 or set(groups) != EVENT_KEYS:
        raise BuildError(f"expected_nine_factor_rows_for_four_keys:{len(rows)}:{sorted(groups)}")

    summary: dict[tuple[str, str], dict[str, Any]] = {}
    for key, group in groups.items():
        factors = {Decimal(row["adjustment_factor"]) for row in group}
        pre = {Decimal(row["pre_event_reference_value"]) for row in group}
        post = {Decimal(row["post_event_reference_value"]) for row in group}
        raw_pre = {row["source_pre_event_close"] for row in group}
        raw_ref = {row["source_resumption_reference_price"] for row in group}
        exright_ref = {row["source_ex_right_reference_price"] for row in group}
        numeric_consensus = len(factors) == len(pre) == len(post) == len(raw_pre) == len(raw_ref) == 1
        eligible = numeric_consensus and key not in EXCLUDED_EVENT_KEYS
        reason = (
            "same factor and same reduction reference inputs across revisions; all source revisions retained"
            if eligible
            else "excluded: 3536 source rows have an additional 除權參考價 discrepancy; keep factor unresolved"
            if key in EXCLUDED_EVENT_KEYS
            else "excluded: candidate factor inputs are not a single numerical value"
        )
        for row in group:
            row["factor_candidate_eligible"] = eligible
            row["factor_candidate_reason"] = reason
        summary[key] = {
            "source_rows": len(group),
            "source_record_hashes": sorted(row["source_record_hash"] for row in group),
            "source_available_at_values": sorted(row["available_at"] for row in group),
            "factor_values": sorted(format(value, "f") for value in factors),
            "pre_event_reference_values": sorted(format(value, "f") for value in pre),
            "post_event_reference_values": sorted(format(value, "f") for value in post),
            "source_ex_right_reference_values": sorted(exright_ref),
            "numeric_consensus": numeric_consensus,
            "eligible_for_target_candidate": eligible,
            "eligibility_reason": reason,
            "factor": format(next(iter(factors)), "f") if numeric_consensus else None,
        }
    return rows, summary


def _load_parent_candidates() -> tuple[list[dict[str, str]], list[str]]:
    candidates: list[dict[str, str]] = []
    fieldnames: list[str] = []
    with gzip.open(V12_DATA, "rt", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fieldnames = list(reader.fieldnames or [])
        required = {"sample_id", "symbol", "decision_date", "entry_date", "exit_date", "label_available_at", "label_status", "forward_excess_return_total_return_bp"}
        if not required.issubset(fieldnames):
            raise BuildError("parent_matrix_required_columns_missing")
        for row in reader:
            if row.get("label_status") == UNAVAILABLE_STATUS:
                candidates.append(dict(row))
    if len(candidates) != EXPECTED_PARENT_UNAVAILABLE_ROWS:
        raise BuildError(f"parent_unavailable_label_count_changed:{len(candidates)}")
    return candidates, fieldnames


def _load_stock_opens(v2_archive: ZipFile, symbols: set[str]) -> dict[tuple[str, str], Decimal]:
    prices: dict[tuple[str, str], Decimal] = {}
    counts: Counter[str] = Counter()
    for row in v10._read_gzip_csv_from_zip(v2_archive, "daily_prices_raw.csv.gz"):
        symbol = str(row.get("證券代號") or "").strip()
        if symbol not in symbols:
            continue
        day = v10.v9._date_key(str(row.get("日期") or ""))
        open_value = v10._decimal(row.get("開盤價"), "daily_prices.open", counts)
        if open_value is None or open_value <= 0:
            continue
        key = (symbol, day)
        if key in prices:
            raise BuildError(f"duplicate_stock_open:{symbol}:{day}")
        prices[key] = open_value
    return prices


def _load_benchmark_opens(archive: ZipFile) -> dict[str, Decimal]:
    result: dict[str, Decimal] = {}
    for row in v10._read_gzip_csv_from_zip(archive, "benchmark_daily_endpoints.csv.gz"):
        day = v10.v9._date_key(str(row.get("session_date") or ""))
        open_value = Decimal(str(row.get("total_return_index_open_proxy") or ""))
        if open_value <= 0 or day in result:
            raise BuildError(f"benchmark_open_invalid_or_duplicate:{day}")
        with localcontext() as context:
            context.prec = 40
            expected = (
                Decimal(str(row["total_return_index_close"]))
                * Decimal(str(row["taiex_price_index_open"]))
                / Decimal(str(row["taiex_price_index_close"]))
            )
        if open_value != expected:
            raise BuildError(f"benchmark_open_proxy_mismatch:{day}")
        result[day] = open_value
    return result


def _resolve_candidates(
    parent_rows: list[dict[str, str]],
    action_records: list[v10.ActionRecord],
    factor_summary: dict[tuple[str, str], dict[str, Any]],
    sessions: list[str],
    stock_opens: dict[tuple[str, str], Decimal],
    benchmark_opens: dict[str, Decimal],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    session_lookup = {v10.v9._iso_day(day): index for index, day in enumerate(sessions)}
    session_iso_days = [v10.v9._iso_day(day) for day in sessions]
    mapped_candidate_keys: dict[tuple[str, int], tuple[str, str]] = {}
    for source_key in factor_summary:
        source_date = source_key[1]
        event_index = session_lookup.get(source_date)
        if event_index is None:
            event_index = bisect_left(session_iso_days, source_date)
        if event_index < len(sessions):
            mapped_key = (source_key[0], event_index)
            previous = mapped_candidate_keys.get(mapped_key)
            if previous is not None and previous != source_key:
                raise BuildError(f"candidate_action_date_maps_to_same_session:{previous}:{source_key}")
            mapped_candidate_keys[mapped_key] = source_key
    overridden: list[v10.ActionRecord] = []
    for record in action_records:
        key = (record.symbol, record.event_date)
        if record.event_type == FACTOR_EVENT_TYPE and record.source_name == SOURCE_ID and key in EVENT_KEYS:
            candidate = factor_summary[key]
            if candidate["eligible_for_target_candidate"]:
                overridden.append(replace(record, factor=Decimal(candidate["factor"]), factor_status="available"))
            else:
                overridden.append(replace(record, factor=None, factor_status="ambiguous_reference_price"))
        else:
            overridden.append(record)
    records_by_key: dict[tuple[str, str], list[v10.ActionRecord]] = defaultdict(list)
    for record in overridden:
        records_by_key[(record.symbol, record.event_date)].append(record)
    actions, _ = v10._resolve_actions_for_sessions(records_by_key, sessions)

    outputs: list[dict[str, Any]] = []
    status_counts: dict[str, int] = {}
    for row in parent_rows:
        symbol = str(row["symbol"])
        decision_date = v10.v9._iso_day(v10.v9._date_key(str(row["decision_date"])))
        entry_date = v10.v9._iso_day(v10.v9._date_key(str(row["entry_date"])))
        exit_date = v10.v9._iso_day(v10.v9._date_key(str(row["exit_date"])))
        if entry_date not in session_lookup or exit_date not in session_lookup:
            raise BuildError(f"candidate_label_endpoint_date_missing:{row['sample_id']}")
        entry_index = session_lookup[entry_date]
        exit_index = session_lookup[exit_date]
        if exit_index - entry_index != 20:
            raise BuildError(f"candidate_holding_window_not_20_sessions:{row['sample_id']}")

        applied_event_keys: list[str] = []
        applied_factor_available_at_values: list[str] = []
        factor = Decimal("1")
        blocking_status = ""
        for event_index in range(entry_index + 1, exit_index + 1):
            bundle = actions.get(symbol, {}).get(event_index)
            if bundle is None:
                continue
            action_key = mapped_candidate_keys.get((symbol, event_index))
            if action_key is not None and factor_summary[action_key]["eligible_for_target_candidate"]:
                applied_event_keys.append(f"{action_key[0]}/{action_key[1]}")
                available_values = factor_summary[action_key]["source_available_at_values"]
                if not available_values:
                    blocking_status = "missing_action_factor_available_at"
                    break
                # The factor is numerically identical across retained source revisions.
                # Use the first observed valid factor time; later display revisions do
                # not make an already available numeric input become newly available.
                earliest_factor_available_at = min(datetime.fromisoformat(value) for value in available_values)
                applied_factor_available_at_values.append(
                    earliest_factor_available_at.isoformat(timespec="seconds")
                )
            if bundle.conflict:
                blocking_status = "action_factor_conflict_after_candidate_resolution"
                break
            if bundle.factor_unavailable:
                blocking_status = "action_factor_unavailable_after_candidate_resolution"
                break
            if bundle.rights_unknown:
                blocking_status = "excluded_rights_consideration_unknown_after_candidate_resolution"
                break
            if bundle.factor is None:
                blocking_status = "action_factor_missing_after_candidate_resolution"
                break
            factor *= bundle.factor

        candidate_status = blocking_status or ""
        target: int | None = None
        stock_entry = stock_opens.get((symbol, v10.v9._date_key(entry_date)))
        stock_exit = stock_opens.get((symbol, v10.v9._date_key(exit_date)))
        benchmark_entry = benchmark_opens.get(v10.v9._date_key(entry_date))
        benchmark_exit = benchmark_opens.get(v10.v9._date_key(exit_date))
        if not candidate_status and not applied_event_keys:
            candidate_status = "candidate_event_not_in_holding_window"
        if not candidate_status and any(value is None or value <= 0 for value in (stock_entry, stock_exit)):
            candidate_status = "missing_stock_open_endpoint"
        if not candidate_status and any(value is None or value <= 0 for value in (benchmark_entry, benchmark_exit)):
            candidate_status = "missing_benchmark_open_endpoint"
        if not candidate_status:
            assert stock_entry is not None and stock_exit is not None
            assert benchmark_entry is not None and benchmark_exit is not None
            with localcontext() as context:
                context.prec = 50
                stock_ratio = stock_exit / (stock_entry * factor)
                benchmark_ratio = benchmark_exit / benchmark_entry
                target = v10.v9._integer_bp((stock_ratio - benchmark_ratio) * Decimal("10000"))
            candidate_status = "research_candidate_scoped_capital_reduction_total_return_excess"

        t21_open_maturity_at = datetime.combine(
            date.fromisoformat(exit_date),
            time(9, 5),
            tzinfo=v10.TAIPEI,
        )
        candidate_label_available_at = max(
            [t21_open_maturity_at]
            + [datetime.fromisoformat(value) for value in applied_factor_available_at_values]
        ).isoformat(timespec="seconds")

        output = {
            "sample_id": row["sample_id"],
            "symbol": symbol,
            "decision_date": decision_date,
            "entry_date": entry_date,
            "exit_date": exit_date,
            "label_available_at": candidate_label_available_at,
            "parent_label_available_at": row["label_available_at"],
            "t21_open_maturity_at": t21_open_maturity_at.isoformat(timespec="seconds"),
            "applied_factor_available_at_values_json": json.dumps(applied_factor_available_at_values, ensure_ascii=False),
            "parent_label_status": row["label_status"],
            "parent_target_value": row["forward_excess_return_total_return_bp"],
            "candidate_target_bp": "" if target is None else target,
            "candidate_status": candidate_status,
            "applied_action_event_keys_json": json.dumps(applied_event_keys, ensure_ascii=False),
            "stock_open_entry": "" if stock_entry is None else format(stock_entry, "f"),
            "stock_open_exit": "" if stock_exit is None else format(stock_exit, "f"),
            "benchmark_total_return_open_proxy_entry": "" if benchmark_entry is None else format(benchmark_entry, "f"),
            "benchmark_total_return_open_proxy_exit": "" if benchmark_exit is None else format(benchmark_exit, "f"),
            "stock_action_factor_product_decimal": format(factor, "f") if target is not None else "",
            "factor_resolution_scope": "three numeric-consensus TWSE capital-reduction keys only; 3536 key excluded",
        }
        outputs.append(output)
        status_counts[candidate_status] = status_counts.get(candidate_status, 0) + 1
    return outputs, status_counts


def build(output_dir: Path) -> dict[str, Any]:
    for path in (V12_ARCHIVE, V12_DATA, BENCHMARK_ARCHIVE, v10.V2_ZIP, v10.TPEX_EXRIGHT_ZIP, v10.TPEX_REDUCTION_ZIP):
        if not path.is_file():
            raise FileNotFoundError(f"required_input_missing:{path}")
    destination = output_dir.resolve()
    if destination.exists():
        raise FileExistsError("output_exists_create_only")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.mkdir(exist_ok=False)

    parent_archive_sha = _sha256_file(V12_ARCHIVE)
    if parent_archive_sha != EXPECTED_PARENT_ARCHIVE_SHA256:
        raise BuildError("v12_parent_archive_hash_changed")
    parent_rows, _ = _load_parent_candidates()
    factor_rows: list[dict[str, Any]]
    factor_summary: dict[tuple[str, str], dict[str, Any]]
    with ZipFile(v10.V2_ZIP) as v2_archive:
        factor_rows, factor_summary = _load_factor_lineage(v2_archive)
        with ZipFile(v10.TPEX_EXRIGHT_ZIP) as tpex_exright, ZipFile(v10.TPEX_REDUCTION_ZIP) as tpex_reduction:
            _, action_records, _ = v10._load_action_records(
                v2_archive,
                {item[0] for item in EVENT_KEYS},
                tpex_exright,
                tpex_reduction,
            )
        sessions, _, _, _ = v10._load_taiex_from_bundle(v2_archive)
        stock_opens = _load_stock_opens(v2_archive, {item[0] for item in EVENT_KEYS})
        with ZipFile(V12_ARCHIVE) as v12_archive:
            v12_member_sha = _zip_member_sha(v12_archive, "arena_dataset.csv.gz")
        if v12_member_sha != _sha256_file(V12_DATA):
            raise BuildError("v12_extracted_dataset_hash_mismatch")
        with ZipFile(BENCHMARK_ARCHIVE) as benchmark_archive:
            benchmark_opens = _load_benchmark_opens(benchmark_archive)
            benchmark_member_sha = _zip_member_sha(benchmark_archive, "benchmark_daily_endpoints.csv.gz")
            top150_sample_ids = {
                str(row.get("sample_id") or "")
                for row in v10._read_gzip_csv_from_zip(benchmark_archive, "arena_liquid150_dataset.csv.gz")
                if str(row.get("symbol") or "").strip() in {item[0] for item in EVENT_KEYS}
            }
            unavailable_sample_ids = {str(row["sample_id"]) for row in parent_rows}
            top150_overlap_count = len(top150_sample_ids & unavailable_sample_ids)
            target_rows, status_counts = _resolve_candidates(
                parent_rows,
                action_records,
                factor_summary,
                sessions,
                stock_opens,
                benchmark_opens,
            )
            parent_data_sha = _sha256_file(V12_DATA)

    target_fields = (
        "sample_id", "symbol", "decision_date", "entry_date", "exit_date",
        "label_available_at", "parent_label_available_at", "t21_open_maturity_at",
        "applied_factor_available_at_values_json", "parent_label_status", "parent_target_value",
        "candidate_target_bp", "candidate_status", "applied_action_event_keys_json",
        "stock_open_entry", "stock_open_exit",
        "benchmark_total_return_open_proxy_entry", "benchmark_total_return_open_proxy_exit",
        "stock_action_factor_product_decimal", "factor_resolution_scope",
    )
    lineage_fields = tuple(factor_rows[0].keys())
    target_path = destination / TARGET_MEMBER
    lineage_path = destination / LINEAGE_MEMBER
    _write_gzip_csv(target_path, target_fields, target_rows)
    _write_gzip_csv(lineage_path, lineage_fields, factor_rows)

    manifest = {
        "schema_version": "baldr.arena.observed_population_reduction_target_candidates.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "research_candidate_target_only",
        "candidate_only": True,
        "parent_matrix": {
            "archive": V12_ARCHIVE.name,
            "archive_sha256": parent_archive_sha,
            "dataset_member": "arena_dataset.csv.gz",
            "dataset_member_sha256": parent_data_sha,
            "rows": EXPECTED_PARENT_ROWS,
            "rows_with_parent_action_factor_unavailable_status": len(parent_rows),
        },
        "source": {
            "input_archive": v10.V2_ZIP.name,
            "input_archive_sha256": _sha256_file(v10.V2_ZIP),
            "factor_source_id": SOURCE_ID,
            "factor_event_type": FACTOR_EVENT_TYPE,
            "factor_lineage_rows": len(factor_rows),
            "event_groups": {
                f"{symbol}/{event_date}": value
                for (symbol, event_date), value in sorted(factor_summary.items())
            },
        },
        "benchmark": {
            "archive": BENCHMARK_ARCHIVE.name,
            "archive_sha256": _sha256_file(BENCHMARK_ARCHIVE),
            "benchmark_daily_endpoints_member_sha256": benchmark_member_sha,
            "basis": "official TRI close with TAIEX same-session open/close derived open proxy",
        },
        "candidate_target": {
            "field": "candidate_target_bp",
            "unit": "integer_basis_points",
            "formula": "ROUND_HALF_EVEN(((stock_open_exit / (stock_open_entry * action_factor_product)) - (tri_open_proxy_exit / tri_open_proxy_entry)) * 10000)",
            "entry_exit_rule": "T+1 open to T+21 open; 20 TAIEX sessions",
            "maturity_field": "max(T+21 09:05 Asia/Taipei derived from exit_date, earliest available_at among numerically equivalent factor source revisions used)",
            "role": "target_only_not_feature_input",
        },
        "join": {
            "target_member": TARGET_MEMBER,
            "key": "sample_id",
            "lineage_member": LINEAGE_MEMBER,
            "factor_lineage_key": ["symbol", "effective_date", "source_record_hash"],
            "preserves_parent_target_and_label_status": True,
        },
        "counts": {
            "parent_candidate_rows": len(parent_rows),
            "candidate_status_counts": status_counts,
            "mature_candidate_targets": sum(bool(row["candidate_target_bp"] != "") for row in target_rows),
            "top150_parent_samples_for_these_keys": top150_overlap_count,
        },
        "artifacts": {
            TARGET_MEMBER: {"sha256": _sha256_file(target_path), "rows": len(target_rows), "columns": list(target_fields)},
            LINEAGE_MEMBER: {"sha256": _sha256_file(lineage_path), "rows": len(factor_rows), "columns": list(lineage_fields)},
        },
        "limitations": [
            "Only three keys with a single factor and matching reduction reference inputs are eligible; the 3536/2015-03-20 key remains unresolved because its raw 除權參考價 differs across source revisions.",
            "All nine raw factor rows and source event payloads are retained in the lineage member; no source revision is deleted or silently collapsed.",
            "This target-only attachment does not change the v12 matrix, Top-150 package, feature values, or parent label status.",
            "Uncollected split, reverse-split, face-value, rights consideration, trading-state, and cost fields remain outside this candidate attachment.",
        ],
        "formal_database_touched": False,
        "model_trained": False,
        "cloud_upload_performed": False,
    }
    manifest_path = destination / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    quality_lines = [
        "# 全體觀測 Arena 減資標籤候選附件 v1",
        "",
        f"- 父矩陣：v12；{EXPECTED_PARENT_ROWS:,} rows。父標籤狀態為 action_factor_unavailable 的來源列：{len(parent_rows)}。",
        f"- 因子來源：TWSE `TWTAUU`；保留 {len(factor_rows)} 筆來源修訂列、4 個事件鍵。",
        f"- 三個可用數值共識鍵：`{json.dumps({f'{k[0]}/{k[1]}': v['factor'] for k, v in factor_summary.items() if v['eligible_for_target_candidate']}, ensure_ascii=False, sort_keys=True)}`。",
        f"- 排除鍵：`{json.dumps({f'{k[0]}/{k[1]}': v['eligibility_reason'] for k, v in factor_summary.items() if not v['eligible_for_target_candidate']}, ensure_ascii=False, sort_keys=True)}`。",
        f"- target 候選狀態：`{json.dumps(status_counts, ensure_ascii=False, sort_keys=True)}`。",
        "- `label_available_at` 取依 exit_date 推導的 T+21 09:05 與本附件所用最早有效減資因子可得時間的較晚值；父值與全部修訂時間另保留。",
        "- v12 標籤、Top-150 樣本、正式 DB 均未改；附件僅供 sample_id 對接核算。",
        "",
    ]
    quality_path = destination / "quality_report.md"
    quality_path.write_text("\n".join(quality_lines), encoding="utf-8", newline="\n")
    readme_path = destination / "README.md"
    readme_path.write_text(
        "將 `reduction_target_candidates.csv.gz` 以 `sample_id` left-join 至 v12；"
        "只有 `candidate_status=research_candidate_scoped_capital_reduction_total_return_excess` "
        "且 `candidate_target_bp` 非空的列，才是此附件可用的候選標籤。"
        "`capital_reduction_factor_lineage.csv.gz` 保留原始修訂列與來源 payload。"
        "`label_available_at` 取由 `exit_date` 推導的 T+21 09:05 與數值共識因子的最早來源可得時間較晚值；"
        "`parent_label_available_at` 保留父欄位（原標籤不可用時可能為空），`t21_open_maturity_at` 保存基準成熟時間。"
        "兩份檔案都是 target/audit 用，不能作模型特徵。父矩陣與其原標籤維持不變。\n",
        encoding="utf-8",
        newline="\n",
    )
    package_path = destination / PACKAGE_NAME
    with ZipFile(package_path, mode="w", compression=ZIP_STORED, allowZip64=True) as archive:
        for path in (target_path, lineage_path, manifest_path, quality_path, readme_path):
            archive.write(path, arcname=path.name)
    with ZipFile(package_path, "r") as archive:
        bad = archive.testzip()
        if bad:
            raise BuildError(f"output_zip_corrupt:{bad}")
        if _zip_member_sha(archive, TARGET_MEMBER) != manifest["artifacts"][TARGET_MEMBER]["sha256"]:
            raise BuildError("target_member_hash_mismatch")
        if _zip_member_sha(archive, LINEAGE_MEMBER) != manifest["artifacts"][LINEAGE_MEMBER]["sha256"]:
            raise BuildError("lineage_member_hash_mismatch")
        readback_rows = list(v10._read_gzip_csv_from_zip(archive, TARGET_MEMBER))
        readback_lineage = list(v10._read_gzip_csv_from_zip(archive, LINEAGE_MEMBER))
    if len(readback_rows) != len(parent_rows) or len(readback_lineage) != 9:
        raise BuildError("output_readback_row_count_mismatch")
    if any(row["parent_target_value"] for row in readback_rows):
        raise BuildError("candidate_attachment_overwrites_parent_target")
    receipt = {
        "status": "passed",
        "package_path": str(package_path),
        "package_sha256": _sha256_file(package_path),
        "package_size_bytes": package_path.stat().st_size,
        "parent_archive_sha256": parent_archive_sha,
        "parent_data_sha256": parent_data_sha,
        "parent_rows_with_unavailable_label": len(parent_rows),
        "factor_lineage_rows": len(factor_rows),
        "target_candidate_status_counts": status_counts,
        "mature_target_candidate_rows": manifest["counts"]["mature_candidate_targets"],
        "zip_readback": {"crc_error": None, "target_rows": len(readback_rows), "lineage_rows": len(readback_lineage)},
        "formal_database_touched": False,
        "parent_matrix_modified": False,
        "model_trained": False,
        "cloud_upload_performed": False,
    }
    (destination / "build_receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description="建立全體觀測 Arena 減資標籤 target-only 候選附件")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    print(json.dumps(build(args.output_dir), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
