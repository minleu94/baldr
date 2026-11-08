"""串流匯出本機資料庫中所有曾出現日線的代號，建立 Arena 原始輸入包。

只讀本機 SQLite 與已保存的公司行動候選原件；衍生輸出僅寫入 repo ignored
``output/``。本工具不把本機觀測代號宣稱為歷史可交易名錄，不產生調整後標籤，
也不訓練或上傳模型。
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
from typing import Any, Mapping
from zipfile import ZIP_STORED, ZipFile


ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("DATA_ROOT", "F:/Min/Python/Project/FA_Data"))
DEFAULT_DATABASE = DATA_ROOT / "sqlite" / "twstock.db"
DEFAULT_ADJUSTMENT_ROOT = DATA_ROOT / "output" / "release_v4" / "corporate_action_adjustments"
DEFAULT_V9_ZIP = Path("output/ml_arena_historical_research_20261107_v9/package/arena_dataset_colab_research.zip")
DEFAULT_OUTPUT = Path("output/ml_arena_observed_population_inputs_20261108_v2")


class BundleError(ValueError):
    """輸入來源或封裝輸出不符合研究輸入契約。"""


TABLE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "table": "daily_prices",
        "artifact": "daily_prices_raw.csv.gz",
        "columns": ("日期", "證券代號", "證券名稱", "成交股數", "成交筆數", "成交金額", "開盤價", "最高價", "最低價", "收盤價", "漲跌價差"),
        "symbol_column": "證券代號",
        "date_column": "日期",
        "where": None,
        "parameters": (),
        "readiness": "raw_price_volume_input",
        "limitation": "未還原價格；公司行動候選因子來源未證明全市場／全期間完整。",
    },
    {
        "table": "market_indices",
        "artifact": "taiex_daily_raw.csv.gz",
        "columns": ("日期", "指數名稱", "開盤價", "最高價", "最低價", "收盤價", "成交量", "漲跌點數", "漲跌百分比"),
        "symbol_column": None,
        "date_column": "日期",
        "where": "指數名稱 = ?",
        "parameters": ("TAIEX",),
        "readiness": "market_price_index_input",
        "limitation": "價格指數；市場總報酬指數開盤值不在此表。",
    },
    {
        "table": "fundamental_monthly_revenues",
        "artifact": "monthly_revenues_raw.csv.gz",
        "columns": ("stock_code", "period", "as_of_date", "announced_date", "available_date", "revenue", "source", "source_version", "quality", "created_at"),
        "symbol_column": "stock_code",
        "date_column": "period",
        "where": None,
        "parameters": (),
        "readiness": "candidate_fundamental_input",
        "limitation": "逐列保留 announced_date／available_date／quality；缺日期的列不得補值。",
    },
    {
        "table": "fundamental_statement_items",
        "artifact": "statement_items_raw.csv.gz",
        "columns": ("stock_code", "statement_type", "period", "as_of_date", "announced_date", "available_date", "item_code", "item_name", "value", "source", "source_version", "quality", "created_at"),
        "symbol_column": "stock_code",
        "date_column": "period",
        "where": None,
        "parameters": (),
        "readiness": "raw_statement_input_not_yet_feature_ready",
        "limitation": "保留原公告／可用日期欄；欄位缺失時不產生基本面特徵。",
    },
    {
        "table": "institutional_flows",
        "artifact": "institutional_flows_raw.csv.gz",
        "columns": ("stock_code", "decision_date", "available_date", "source_version", "quality", "foreign_investor_buy", "foreign_investor_sell", "foreign_investor_net", "investment_trust_buy", "investment_trust_sell", "investment_trust_net", "dealer_buy", "dealer_sell", "dealer_net", "observed_at"),
        "symbol_column": "stock_code",
        "date_column": "decision_date",
        "where": None,
        "parameters": (),
        "readiness": "partial_recent_candidate_input",
        "limitation": "歷史長度有限；available_date 缺失的列仍保留原狀。",
    },
    {
        "table": "credit_transactions",
        "artifact": "credit_transactions_raw.csv.gz",
        "columns": ("stock_code", "decision_date", "available_date", "source_version", "quality", "margin_purchase", "margin_balance", "short_sale", "short_balance", "financing", "securities_lending", "observed_at"),
        "symbol_column": "stock_code",
        "date_column": "decision_date",
        "where": None,
        "parameters": (),
        "readiness": "partial_recent_candidate_input",
        "limitation": "歷史長度有限；依原 available_date／observed_at 欄位判斷資料。",
    },
    {
        "table": "tdcc_shareholding",
        "artifact": "tdcc_shareholding_raw.csv.gz",
        "columns": ("stock_code", "decision_date", "available_date", "source_version", "quality", "shareholding_tiers", "large_holder_ratio_bp", "retail_holder_ratio_bp", "dispersion_index_bp", "observed_at"),
        "symbol_column": "stock_code",
        "date_column": "decision_date",
        "where": None,
        "parameters": (),
        "readiness": "single_snapshot_degraded_candidate_input",
        "limitation": "目前僅單一歷史快照，現有列 quality 均 degraded；不可外推成長期特徵。",
    },
    {
        "table": "broker_flows",
        "artifact": "broker_flows_raw.csv.gz",
        "columns": ("日期", "分點名稱", "證券代號", "證券名稱", "買進股數", "賣出股數", "買賣超股數", "買進金額千元", "賣出金額千元", "買賣超金額千元", "trade_type", "lots_observed", "amount_observed", "lots_rank", "amount_rank"),
        "symbol_column": "證券代號",
        "date_column": "日期",
        "where": None,
        "parameters": (),
        "readiness": "partial_recent_raw_input",
        "limitation": "來源表沒有可用時間戳欄；目前只覆蓋近期日期。",
    },
    {
        "table": "fundamental_valuation_metrics",
        "artifact": "valuation_metrics_raw.csv.gz",
        "columns": ("stock_code", "as_of_date", "available_date", "metric_name", "value", "industry", "industry_percentile_bp", "source", "source_version", "quality", "created_at"),
        "symbol_column": "stock_code",
        "date_column": "as_of_date",
        "where": None,
        "parameters": (),
        "readiness": "partial_recent_candidate_input",
        "limitation": "只有少數觀測日；保留 available_date 與 quality。",
    },
    {
        "table": "fundamental_current_observations",
        "artifact": "current_observations_raw.csv.gz",
        "columns": ("stock_code", "kind", "period", "as_of_date", "item_code", "item_name", "value", "unit", "observed_at", "source", "source_version", "market", "period_basis", "basis_verified", "aggregate_feature_eligible", "source_available_at"),
        "symbol_column": "stock_code",
        "date_column": "as_of_date",
        "where": None,
        "parameters": (),
        "readiness": "diagnostic_only_not_model_ready",
        "limitation": "目前 aggregate_feature_eligible 為 false；source_available_at 缺漏列保留 null。",
    },
)


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _hash_json(value: object) -> str:
    return "sha256:" + hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _hash_matches(path: Path, expected: object) -> bool:
    return _sha256(path) == str(expected or "").removeprefix("sha256:")


def _repo_output_path(value: Path) -> Path:
    candidate = value if value.is_absolute() else ROOT / value
    lexical = Path(os.path.abspath(os.fspath(candidate)))
    output_root = Path(os.path.abspath(os.fspath(ROOT / "output")))
    if lexical == output_root or not lexical.is_relative_to(output_root):
        raise BundleError("output_must_be_under_repo_output")
    return lexical


def _connect_read_only(database: Path) -> sqlite3.Connection:
    absolute = Path(os.path.abspath(os.fspath(database)))
    if not absolute.is_file():
        raise BundleError("database_file_missing")
    connection = sqlite3.connect(absolute.as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    return connection


def _identifier(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z_\u3400-\u9fff][A-Za-z0-9_\u3400-\u9fff]*", value):
        raise BundleError(f"unsafe_sql_identifier:{value}")
    return '"' + value.replace('"', '""') + '"'


def _export_table(connection: sqlite3.Connection, staging: Path, spec: Mapping[str, Any]) -> dict[str, Any]:
    table = str(spec["table"])
    columns = tuple(str(column) for column in spec["columns"])
    selected = ", ".join(_identifier(column) for column in columns)
    where = f" WHERE {spec['where']}" if spec.get("where") else ""
    order_columns = tuple(
        column for column in (spec.get("symbol_column"), spec.get("date_column"))
        if column is not None and column in columns
    )
    order = " ORDER BY " + ", ".join(_identifier(str(column)) for column in order_columns) if order_columns else ""
    query = f"SELECT {selected} FROM {_identifier(table)}{where}{order}"
    cursor = connection.execute(query, tuple(spec.get("parameters", ())))
    path = staging / str(spec["artifact"])
    null_counts = {column: 0 for column in columns}
    blank_counts = {column: 0 for column in columns}
    symbol_stats: dict[str, list[Any]] = {}
    first_date: str | None = None
    last_date: str | None = None
    row_count = 0
    date_column = spec.get("date_column")
    symbol_column = spec.get("symbol_column")
    with gzip.open(path, "wt", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(columns)
        while batch := cursor.fetchmany(10000):
            for row in batch:
                values = [row[column] for column in columns]
                row_map = dict(zip(columns, values, strict=True))
                for column, value in row_map.items():
                    if value is None:
                        null_counts[column] += 1
                    elif isinstance(value, str) and value.strip() in {"", "--"}:
                        blank_counts[column] += 1
                if date_column is not None and row_map.get(str(date_column)) is not None:
                    date_value = str(row_map[str(date_column)])
                    first_date = date_value if first_date is None or date_value < first_date else first_date
                    last_date = date_value if last_date is None or date_value > last_date else last_date
                if symbol_column is not None and row_map.get(str(symbol_column)) is not None:
                    symbol = str(row_map[str(symbol_column)])
                    stats = symbol_stats.setdefault(symbol, [0, None, None, 0])
                    stats[0] += 1
                    symbol_day = str(row_map.get(str(date_column)) or "")
                    if symbol_day:
                        stats[1] = symbol_day if stats[1] is None or symbol_day < stats[1] else stats[1]
                        stats[2] = symbol_day if stats[2] is None or symbol_day > stats[2] else stats[2]
                    if all(column in row_map for column in ("開盤價", "最高價", "最低價", "收盤價")) and any(
                        row_map[column] is None for column in ("開盤價", "最高價", "最低價", "收盤價")
                    ):
                        stats[3] += 1
                writer.writerow(["" if value is None else str(value) for value in values])
                row_count += 1
    return {
        "table": table,
        "artifact": path.name,
        "columns": list(columns),
        "row_count": row_count,
        "distinct_source_key_count": len(symbol_stats) if symbol_column else None,
        "first_period_or_date": first_date,
        "last_period_or_date": last_date,
        "null_counts": null_counts,
        "blank_or_placeholder_counts": blank_counts,
        "readiness": spec["readiness"],
        "limitation": spec["limitation"],
        "symbol_stats": symbol_stats,
        "sha256": _sha256(path),
        "file_size_bytes": path.stat().st_size,
    }


def _write_source_key_coverage(path: Path, table_results: list[dict[str, Any]]) -> int:
    rows = 0
    with gzip.open(path, "wt", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(("source_table", "source_key", "row_count", "first_period_or_date", "last_period_or_date"))
        for result in table_results:
            for symbol, stats in sorted(result["symbol_stats"].items()):
                writer.writerow((result["table"], symbol, stats[0], stats[1], stats[2]))
                rows += 1
    return rows


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise BundleError(f"expected_json_object:{path.name}")
    return value


def _copy_action_candidates(root: Path, staging: Path) -> dict[str, Any]:
    pointer = _read_json(root / "latest_manifest.json")
    manifest_path = Path(os.path.abspath(os.fspath(root / str(pointer.get("manifest_path") or ""))))
    if not manifest_path.is_file() or not manifest_path.is_relative_to(Path(os.path.abspath(os.fspath(root)))):
        raise BundleError("adjustment_manifest_path_invalid")
    if not _hash_matches(manifest_path, pointer.get("manifest_file_hash")):
        raise BundleError("adjustment_manifest_hash_mismatch")
    manifest = _read_json(manifest_path)
    adjustment_info = manifest.get("adjustments")
    publication = manifest.get("source_publication")
    if not isinstance(adjustment_info, Mapping) or not isinstance(publication, Mapping):
        raise BundleError("adjustment_manifest_contract_missing")
    adjustment_path = Path(os.path.abspath(os.fspath(manifest_path.parent / str(adjustment_info.get("path") or ""))))
    if not adjustment_path.is_file() or not adjustment_path.is_relative_to(Path(os.path.abspath(os.fspath(manifest_path.parent)))):
        raise BundleError("adjustment_file_path_invalid")
    if not _hash_matches(adjustment_path, adjustment_info.get("file_hash")):
        raise BundleError("adjustment_file_hash_mismatch")
    source_manifest_path = Path(str(publication.get("manifest_path") or ""))
    if not source_manifest_path.is_file() or not _hash_matches(source_manifest_path, publication.get("manifest_file_hash")):
        raise BundleError("source_publication_manifest_missing_or_hash_mismatch")
    source_manifest = _read_json(source_manifest_path)
    event_info = source_manifest.get("canonical_events")
    if not isinstance(event_info, Mapping):
        raise BundleError("canonical_event_manifest_missing")
    events_path = Path(os.path.abspath(os.fspath(source_manifest_path.parent / str(event_info.get("path") or ""))))
    if not events_path.is_file() or not events_path.is_relative_to(Path(os.path.abspath(os.fspath(source_manifest_path.parent)))):
        raise BundleError("canonical_events_path_invalid")
    if not _hash_matches(events_path, event_info.get("file_hash")):
        raise BundleError("canonical_events_hash_mismatch")

    event_ids: set[str] = set()
    with events_path.open("r", encoding="utf-8") as stream:
        for line in stream:
            event = json.loads(line)
            if isinstance(event, dict) and isinstance(event.get("event_id"), str):
                event_ids.add(event["event_id"])
    factor_count = 0
    factor_symbols: set[str] = set()
    factor_types: dict[str, int] = {}
    for line in adjustment_path.read_text(encoding="utf-8").splitlines():
        factor = json.loads(line)
        body = {key: value for key, value in factor.items() if key != "content_sha256"}
        if factor.get("content_sha256") != _hash_json(body):
            raise BundleError("adjustment_row_content_hash_mismatch")
        if str(factor.get("source_event_id") or "") not in event_ids:
            raise BundleError("adjustment_factor_source_event_missing")
        factor_count += 1
        factor_symbols.add(str(factor.get("symbol") or ""))
        event_type = str(factor.get("event_type") or "unknown")
        factor_types[event_type] = factor_types.get(event_type, 0) + 1
    if factor_count != adjustment_info.get("row_count"):
        raise BundleError("adjustment_factor_row_count_mismatch")

    copies = (
        (adjustment_path, staging / "corporate_action_factors_candidate.jsonl"),
        (events_path, staging / "corporate_action_source_events_candidate.jsonl"),
        (manifest_path, staging / "corporate_action_adjustment_manifest.json"),
        (source_manifest_path, staging / "corporate_action_source_manifest.json"),
    )
    for source, destination in copies:
        shutil.copyfile(source, destination)
    return {
        "factor_rows": factor_count,
        "symbols_with_factor_rows": len(factor_symbols),
        "factor_event_types": factor_types,
        "adjustment_manifest_hash": manifest.get("manifest_hash"),
        "source_publication_id": publication.get("publication_id"),
        "formal_source_contract_eligible": manifest.get("formal_source_contract_eligible"),
        "historical_pit_eligible": manifest.get("historical_pit_eligible"),
        "prospective_only": manifest.get("prospective_only"),
        "coverage_interpretation": "factor rows are observed candidates; no row means unknown, not no corporate action",
        "tpex_coverage": "not_present_in_this_adjustment_candidate_set",
        "artifacts": [path.name for _, path in copies],
    }


def _verify_gzip_csv(path: Path, expected_rows: int, expected_columns: list[str]) -> None:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader, None)
        if header != expected_columns:
            raise BundleError(f"artifact_header_mismatch:{path.name}")
        observed = sum(1 for _ in reader)
    if observed != expected_rows:
        raise BundleError(f"artifact_row_count_mismatch:{path.name}:{observed}:{expected_rows}")


def build_bundle(database: Path, adjustment_root: Path, v9_zip: Path, output: Path) -> dict[str, Any]:
    print("bundle_build_started", flush=True)
    destination = _repo_output_path(output)
    print(f"bundle_output_path_resolved={destination}", flush=True)
    if destination.exists():
        raise BundleError("output_exists_create_only")
    destination.parent.mkdir(parents=True, exist_ok=True)
    print("bundle_output_parent_ready", flush=True)
    staging_parent = ROOT / ".pytest-owned-temp" / "arena_observed_population_staging"
    staging_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"{destination.name}.build-", dir=str(staging_parent)) as temp_name:
        staging = Path(temp_name)
        print(f"bundle_staging_created={staging.name}", flush=True)
        connection = _connect_read_only(database)
        print("bundle_read_only_database_connected", flush=True)
        try:
            table_results = []
            for spec in TABLE_SPECS:
                print(f"source_export_started={spec['table']}", flush=True)
                result = _export_table(connection, staging, spec)
                print(f"source_export_completed={spec['table']}:{result['row_count']}", flush=True)
                table_results.append(result)
        finally:
            connection.close()

        population = next(result for result in table_results if result["table"] == "daily_prices")
        population_path = staging / "observed_symbol_population.csv.gz"
        with gzip.open(population_path, "wt", encoding="utf-8", newline="") as output_stream:
            writer = csv.writer(output_stream, lineterminator="\n")
            writer.writerow(("symbol", "daily_price_rows", "first_observed_date", "last_observed_date", "rows_ge_60", "rows_ge_252", "rows_ge_756", "rows_with_any_ohlc_null"))
            for symbol, stats in sorted(population["symbol_stats"].items()):
                count = int(stats[0])
                writer.writerow((symbol, count, stats[1], stats[2], count >= 60, count >= 252, count >= 756, stats[3]))
        population_rows = len(population["symbol_stats"])

        source_key_coverage_path = staging / "source_key_coverage.csv.gz"
        source_key_coverage_rows = _write_source_key_coverage(source_key_coverage_path, table_results)

        action_summary = _copy_action_candidates(Path(os.path.abspath(os.fspath(adjustment_root))), staging)
        v9_path = Path(os.path.abspath(os.fspath(v9_zip)))
        if not v9_path.is_file():
            raise BundleError("fixed17_v9_candidate_zip_missing")
        v9_sidecar = v9_path.with_suffix(v9_path.suffix + ".sha256")
        if v9_sidecar.is_file():
            expected = v9_sidecar.read_text(encoding="ascii").split()[0]
            if _sha256(v9_path) != expected:
                raise BundleError("fixed17_v9_candidate_zip_hash_mismatch")
        shutil.copyfile(v9_path, staging / "fixed17_v9_labeled_candidate.zip")

        for result, spec in zip(table_results, TABLE_SPECS, strict=True):
            _verify_gzip_csv(
                staging / result["artifact"],
                int(result["row_count"]),
                list(result["columns"]),
            )
        _verify_gzip_csv(
            population_path,
            population_rows,
            ["symbol", "daily_price_rows", "first_observed_date", "last_observed_date", "rows_ge_60", "rows_ge_252", "rows_ge_756", "rows_with_any_ohlc_null"],
        )
        if population_rows != population["distinct_source_key_count"]:
            raise BundleError("observed_symbol_population_count_mismatch")

        source_metadata = [
            {key: value for key, value in result.items() if key != "symbol_stats"}
            for result in table_results
        ]
        artifacts = [
            {
                "path": path.name,
                "sha256": _sha256(path),
                "size_bytes": path.stat().st_size,
            }
            for path in sorted(staging.iterdir())
            if path.is_file()
        ]
        manifest: dict[str, Any] = {
            "schema_version": "baldr-arena-observed-population-inputs.v2",
            "status": "research_candidate_source_inputs",
            "built_at_local": datetime.now().astimezone().isoformat(timespec="seconds"),
            "population_definition": "symbols with at least one row in local daily_prices",
            "population_is_historical_tradable_universe": False,
            "model_training_performed": False,
            "adjusted_label_generation_performed": False,
            "cloud_upload_performed": False,
            "source_database_name": Path(database).name,
            "daily_price_observed_symbol_count": population_rows,
            "daily_price_row_count": int(population["row_count"]),
            "source_key_coverage_row_count": source_key_coverage_rows,
            "source_row_counts": {item["table"]: item["row_count"] for item in source_metadata},
            "sources": source_metadata,
            "corporate_action_candidate_source": action_summary,
            "existing_labeled_candidate": {
                "artifact": "fixed17_v9_labeled_candidate.zip",
                "source_artifact": str(v9_path),
                "sha256": _sha256(staging / "fixed17_v9_labeled_candidate.zip"),
                "scope": "existing 17-symbol subset only; not expanded by this bundle",
            },
            "artifacts": artifacts,
            "limits": [
                "local observed symbols are not a historical tradable universe",
                "raw OHLCV is unadjusted and no adjusted stock labels are generated by this bundle",
                "missing corporate-action factor rows are unknown, not a confirmed no-action interval",
                "TAIEX sidecar is a price index; cost, slippage, and execution-limit history are absent",
            ],
        }
        (staging / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        (staging / "quality_report.md").write_text(
            _render_quality_report(manifest), encoding="utf-8", newline="\n"
        )
        readme = """# Arena observed-population source inputs\n\nThis bundle contains streamed raw local inputs for symbols observed in `daily_prices`, plus the previously built fixed 17-symbol labeled candidate ZIP. The observed population is not a historical tradable universe.\n\n## Contents\n\n- `daily_prices_raw.csv.gz`: raw OHLCV and turnover fields only; precomputed indicator columns are deliberately omitted.\n- `taiex_daily_raw.csv.gz`: TAIEX price-index OHLCV.\n- Fundamental, institutional, credit, TDCC, broker, valuation, and current-observation CSVs: raw rows with their stored dates, versions, quality and observation clocks. Missing fields remain blank.\n- `corporate_action_*_candidate.*`: integrity-checked stored factor/event candidates. Missing factor rows do not establish that no action occurred; this candidate set has no TPEx action coverage.\n- `observed_symbol_population.csv.gz` and `source_key_coverage.csv.gz`: daily-price observed population plus raw source-key coverage counts. Non-price keys are not independently validated ticker symbols.\n- `fixed17_v9_labeled_candidate.zip`: prior 17-symbol labeled research candidate, kept separate from the broader raw inputs.\n\n`manifest.json` lists row counts, source date ranges, null/blank counts, SHA-256 hashes, and qualification limits. No model was trained and nothing was uploaded.\n"""
        (staging / "README_COLAB_INPUTS.md").write_text(readme, encoding="utf-8", newline="\n")

        archive_path = staging / "arena_observed_population_inputs.zip"
        with ZipFile(archive_path, "w", ZIP_STORED) as archive:
            for path in sorted(staging.iterdir(), key=lambda item: item.name):
                if path.is_file() and path.name not in {archive_path.name, archive_path.name + ".sha256"}:
                    archive.write(path, arcname=path.name)
        with ZipFile(archive_path, "r") as archive:
            corrupt_member = archive.testzip()
            if corrupt_member is not None:
                raise BundleError(f"zip_member_crc_failed:{corrupt_member}")
        (staging / (archive_path.name + ".sha256")).write_text(
            _sha256(archive_path) + "  " + archive_path.name + "\n", encoding="ascii", newline="\n"
        )
        artifact_total = archive_path.stat().st_size
        print("bundle_local_staging_complete", flush=True)
        destination.mkdir(parents=False, exist_ok=False)
        delivery_names = (
            archive_path.name,
            archive_path.name + ".sha256",
            "manifest.json",
            "quality_report.md",
            "README_COLAB_INPUTS.md",
        )
        for name in delivery_names:
            shutil.copyfile(staging / name, destination / name)
            print(f"delivery_artifact_copied={name}", flush=True)
        if _sha256(destination / archive_path.name) != _sha256(archive_path):
            raise BundleError("delivered_archive_hash_mismatch")

    return {
        "output": str(destination),
        "archive": str(destination / "arena_observed_population_inputs.zip"),
        "archive_sha256": _sha256(destination / "arena_observed_population_inputs.zip"),
        "archive_size_bytes": artifact_total,
        "observed_symbol_count": population_rows,
        "daily_price_rows": int(population["row_count"]),
        "source_row_counts": {item["table"]: item["row_count"] for item in source_metadata},
        "action_factor_rows": action_summary["factor_rows"],
        "action_factor_symbols": action_summary["symbols_with_factor_rows"],
        "model_training_performed": False,
        "cloud_upload_performed": False,
    }


def _render_quality_report(manifest: Mapping[str, Any]) -> str:
    lines = [
        "# Arena observed-population source bundle quality report",
        "",
        "> Scope: raw research inputs from local daily-price observed symbols; not a historical tradable universe.",
        "> No model training, feature-label matrix generation, or cloud upload was performed.",
        "",
        "## Source coverage",
        "",
        "| Source table | Rows | Distinct source keys | First period/date | Last period/date | Readiness |",
        "|---|---:|---:|---|---|---|",
    ]
    for source in manifest["sources"]:
        lines.append(
            f"| `{source['table']}` | {source['row_count']:,} | "
            f"{source['distinct_source_key_count'] if source['distinct_source_key_count'] is not None else '—'} | "
            f"{source['first_period_or_date'] or '—'} | {source['last_period_or_date'] or '—'} | "
            f"`{source['readiness']}` |"
        )
    lines.extend(("", "## Missingness and current data gaps", ""))
    for source in manifest["sources"]:
        missing = [(field, count) for field, count in source["null_counts"].items() if count]
        placeholders = [(field, count) for field, count in source["blank_or_placeholder_counts"].items() if count]
        if not missing and not placeholders:
            continue
        details = [f"`{field}` null {count:,}" for field, count in missing]
        details.extend(f"`{field}` blank/placeholder {count:,}" for field, count in placeholders)
        lines.append(f"- `{source['table']}`：" + "、".join(details))
    lines.extend(
        (
            "",
            "## Interpretation",
            "",
            "- Daily prices are raw observed OHLCV/turnover rows. The adjustment sidecar is a partial candidate source; a missing factor is unknown, not proof of no corporate action.",
            "- Revenue and statement rows retain their original period, announced/available dates, source version, and quality fields. Empty clocks remain empty.",
            "- Counts for non-price source keys are raw distinct key values as stored; they are not independently validated stock-symbol counts. Institutional, credit, TDCC, broker, valuation, and current-observation tables are exported as observed. Short date coverage or missing source clocks prevent treating these as a long-history feature panel.",
            "- `fixed17_v9_labeled_candidate.zip` is included as the existing labeled research subset. Its scope does not expand with the raw observed-symbol inputs.",
            "- Costs, slippage, historical execution limits, full TPEx corporate-action coverage, and an official historical tradable denominator are not supplied by this bundle.",
            "",
        )
    )
    return "\n".join(lines)


def main() -> int:
    print("bundle_cli_started", flush=True)
    parser = argparse.ArgumentParser(description="Build a streamed local observed-population Arena input bundle")
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--adjustment-root", type=Path, default=DEFAULT_ADJUSTMENT_ROOT)
    parser.add_argument("--v9-zip", type=Path, default=DEFAULT_V9_ZIP)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    try:
        summary = build_bundle(args.database, args.adjustment_root, args.v9_zip, args.output)
    except (BundleError, OSError, sqlite3.Error, json.JSONDecodeError) as exc:
        print(_canonical_json({"status": "rejected", "reason": str(exc)}), flush=True)
        return 2
    print(_canonical_json({"status": "built", **summary}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
