from __future__ import annotations

"""將已收集的 TWSE T86 原件接到長歷史 Arena 研究資料包。"""

import argparse
import csv
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
from typing import Any, Iterable
from zipfile import ZIP_STORED, ZipFile


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BASE_DIR = REPO_ROOT / "output/ml_arena_historical_research_20261107_v7"
DEFAULT_CAPTURE_DIR = REPO_ROOT / "output/ml_arena_historical_research_20261107_v8/t86_source"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "output/ml_arena_historical_research_20261107_v8/package"

FLOW_FEATURE_IDS = (
    "foreign_legacy_net_shares_lag1",
    "foreign_ex_dealer_net_shares_lag1",
    "foreign_dealer_net_shares_lag1",
    "investment_trust_net_shares_lag1",
    "dealer_net_shares_lag1",
    "dealer_own_net_shares_lag1",
    "dealer_hedging_net_shares_lag1",
    "three_institution_net_shares_lag1",
    "foreign_legacy_net_shares_20d_z_milli_lag1",
    "foreign_ex_dealer_net_shares_20d_z_milli_lag1",
)
FLOW_METADATA_IDS = (
    "institutional_flow_source_report_date_lag1",
    "institutional_flow_available_date_lag1",
    "institutional_flow_source_regime_lag1",
    "institutional_flow_observation_status_lag1",
)
FLOW_METADATA_TO_PANEL = {
    "institutional_flow_source_report_date_lag1": "source_report_date",
    "institutional_flow_available_date_lag1": "available_session_date",
    "institutional_flow_source_regime_lag1": "source_regime",
    "institutional_flow_observation_status_lag1": "observation_status",
}
FLOW_CANDIDATE_IDS = (
    "candidate_for_total_return_price_volume_market_context_institutional_core_arena",
    "candidate_for_total_return_price_volume_market_context_foreign_legacy_arena",
    "candidate_for_total_return_price_volume_market_context_foreign_split_arena",
)

FIELD_NAMES = {
    "symbol": "證券代號",
    "name": "證券名稱",
    "foreign_legacy_buy": "外資買進股數",
    "foreign_legacy_sell": "外資賣出股數",
    "foreign_legacy_net": "外資買賣超股數",
    "foreign_ex_dealer_buy": "外陸資買進股數(不含外資自營商)",
    "foreign_ex_dealer_sell": "外陸資賣出股數(不含外資自營商)",
    "foreign_ex_dealer_net": "外陸資買賣超股數(不含外資自營商)",
    "foreign_dealer_buy": "外資自營商買進股數",
    "foreign_dealer_sell": "外資自營商賣出股數",
    "foreign_dealer_net": "外資自營商買賣超股數",
    "investment_trust_buy": "投信買進股數",
    "investment_trust_sell": "投信賣出股數",
    "investment_trust_net": "投信買賣超股數",
    "dealer_net": "自營商買賣超股數",
    "dealer_own_buy": "自營商買進股數(自行買賣)",
    "dealer_own_sell": "自營商賣出股數(自行買賣)",
    "dealer_own_net": "自營商買賣超股數(自行買賣)",
    "dealer_hedging_buy": "自營商買進股數(避險)",
    "dealer_hedging_sell": "自營商賣出股數(避險)",
    "dealer_hedging_net": "自營商買賣超股數(避險)",
    "three_institution_net": "三大法人買賣超股數",
}

NORMALIZED_COLUMNS = (
    "decision_date",
    "symbol",
    "source_report_date",
    "available_session_date",
    "source_regime",
    "observation_status",
    "foreign_legacy_buy_shares",
    "foreign_legacy_sell_shares",
    "foreign_legacy_net_shares",
    "foreign_ex_dealer_buy_shares",
    "foreign_ex_dealer_sell_shares",
    "foreign_ex_dealer_net_shares",
    "foreign_dealer_buy_shares",
    "foreign_dealer_sell_shares",
    "foreign_dealer_net_shares",
    "investment_trust_buy_shares",
    "investment_trust_sell_shares",
    "investment_trust_net_shares",
    "dealer_net_shares",
    "dealer_own_buy_shares",
    "dealer_own_sell_shares",
    "dealer_own_net_shares",
    "dealer_hedging_buy_shares",
    "dealer_hedging_sell_shares",
    "dealer_hedging_net_shares",
    "three_institution_net_shares",
)

NORMALIZED_TO_FEATURE = {
    "foreign_legacy_net_shares": FLOW_FEATURE_IDS[0],
    "foreign_ex_dealer_net_shares": FLOW_FEATURE_IDS[1],
    "foreign_dealer_net_shares": FLOW_FEATURE_IDS[2],
    "investment_trust_net_shares": FLOW_FEATURE_IDS[3],
    "dealer_net_shares": FLOW_FEATURE_IDS[4],
    "dealer_own_net_shares": FLOW_FEATURE_IDS[5],
    "dealer_hedging_net_shares": FLOW_FEATURE_IDS[6],
    "three_institution_net_shares": FLOW_FEATURE_IDS[7],
}
CORE_FLOW_FEATURES = (
    "investment_trust_net_shares_lag1",
    "dealer_net_shares_lag1",
    "three_institution_net_shares_lag1",
)
BASE_PRICE_VOLUME_CANDIDATE_COLUMNS = (
    "candidate_for_total_return_price_volume_market_context_arena",
    "candidate_for_total_return_price_volume_arena",
)
BASE_CANDIDATE_LIST_COLUMNS = (
    "candidate_for_price_volume_arena",
    "candidate_for_revenue_arena",
    "candidate_for_revenue_strict_arena",
    "candidate_for_total_return_price_volume_arena",
    "candidate_for_total_return_revenue_arena",
    "candidate_for_total_return_revenue_strict_arena",
    "candidate_for_total_return_price_volume_market_context_arena",
    "candidate_for_total_return_revenue_market_context_arena",
    "candidate_for_total_return_revenue_strict_market_context_arena",
)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="建立加入 TWSE T86 流向欄位的 Arena v8 候選包")
    parser.add_argument("--base-dir", type=Path, default=DEFAULT_BASE_DIR)
    parser.add_argument("--capture-dir", type=Path, default=DEFAULT_CAPTURE_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    return parser.parse_args()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _date_iso(day: str) -> str:
    return f"{day[:4]}-{day[4:6]}-{day[6:8]}"


def _to_iso_key(value: str) -> str:
    value = value.strip()
    if len(value) == 8 and value.isdigit():
        return value
    return value.replace("-", "")[:8]


def _read_sessions(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    sessions = [_to_iso_key(row["date"]) for row in rows if row.get("date")]
    if not sessions or len(sessions) != len(set(sessions)):
        raise ValueError("invalid_or_duplicate_taiex_sessions")
    if sessions != sorted(sessions):
        raise ValueError("taiex_sessions_not_sorted")
    return sessions


def _load_latest_reports(
    capture_dir: Path,
    cohort_symbols: set[str],
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    report_path = capture_dir / "collection_report.json"
    if not report_path.is_file():
        raise FileNotFoundError("t86_collection_report_missing")
    collection_report = json.loads(report_path.read_text(encoding="utf-8"))
    if collection_report.get("status") != "complete":
        raise ValueError("t86_capture_not_complete")
    expected_count = int(collection_report.get("expected_session_count") or 0)
    if expected_count < 1 or expected_count != int(collection_report.get("successful_session_count") or 0):
        raise ValueError("t86_capture_session_count_mismatch")

    latest: dict[str, dict[str, Any]] = {}
    hashes_by_date: dict[str, set[str]] = {}
    successful_record_count = 0
    raw_files = sorted(capture_dir.glob("*.jsonl.gz"))
    if not raw_files:
        raise FileNotFoundError("t86_raw_year_files_missing")
    for raw_path in raw_files:
        with gzip.open(raw_path, "rt", encoding="utf-8", newline="") as stream:
            for line in stream:
                if not line.strip():
                    continue
                record = json.loads(line)
                day = str(record.get("requested_date") or "")
                if record.get("capture_status") != "success" or not day:
                    continue
                successful_record_count += 1
                payload = record.get("payload")
                if not isinstance(payload, dict):
                    raise ValueError(f"t86_raw_payload_missing:{day}")
                payload_sha256 = hashlib.sha256(
                    json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
                ).hexdigest()
                stored_payload_sha256 = str(record.get("payload_sha256") or "")
                if stored_payload_sha256 and stored_payload_sha256 != payload_sha256:
                    raise ValueError(f"t86_raw_payload_hash_mismatch:{day}")
                hashes_by_date.setdefault(day, set()).add(payload_sha256)
                normalized_rows, regime = _normalized_source_rows(record, cohort_symbols, day)
                compact_record = {
                    "captured_at_utc": record.get("captured_at_utc"),
                    "response_sha256": record.get("response_sha256"),
                    "payload_sha256": payload_sha256,
                    "schema_sha256": record.get("schema_sha256"),
                    "row_count": record.get("row_count"),
                    "schema_regime": regime,
                    "normalized_rows": normalized_rows,
                }
                current = latest.get(day)
                if current is None or str(record.get("captured_at_utc") or "") >= str(
                    current.get("captured_at_utc") or ""
                ):
                    latest[day] = compact_record

    conflicts = sorted(day for day, values in hashes_by_date.items() if len(values) > 1)
    return latest, {
        "collection_report": collection_report,
        "raw_files": raw_files,
        "duplicate_response_conflict_dates": conflicts,
        "successful_raw_record_count": successful_record_count,
    }


def _parse_shares(value: Any, *, day: str, symbol: str, field: str) -> int | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", "")
    if text in {"", "-", "--", "—"}:
        return None
    try:
        return int(text)
    except ValueError as exc:
        raise ValueError(f"invalid_share_value:{day}:{symbol}:{field}:{value}") from exc


def _field_index(fields: list[Any], day: str) -> tuple[dict[str, int], str]:
    names = [str(name).strip() for name in fields]
    if len(names) != len(set(names)):
        raise ValueError(f"duplicate_t86_fields:{day}")
    index = {name: position for position, name in enumerate(names)}
    required = {
        FIELD_NAMES["symbol"],
        FIELD_NAMES["investment_trust_net"],
        FIELD_NAMES["dealer_net"],
        FIELD_NAMES["three_institution_net"],
    }
    if not required.issubset(index):
        raise ValueError(f"t86_required_field_missing:{day}")
    legacy = FIELD_NAMES["foreign_legacy_net"] in index
    split = FIELD_NAMES["foreign_ex_dealer_net"] in index
    if legacy == split:
        raise ValueError(f"t86_foreign_regime_ambiguous:{day}")
    if day < "20171218" and not legacy:
        raise ValueError(f"t86_foreign_regime_boundary_mismatch:{day}:expected_legacy")
    if day >= "20171218" and not split:
        raise ValueError(f"t86_foreign_regime_boundary_mismatch:{day}:expected_split")
    has_dealer_components = (
        FIELD_NAMES["dealer_own_net"] in index
        and FIELD_NAMES["dealer_hedging_net"] in index
    )
    if day < "20141201" and has_dealer_components:
        raise ValueError(f"t86_dealer_component_boundary_mismatch:{day}:unexpected_components")
    if day >= "20141201" and not has_dealer_components:
        raise ValueError(f"t86_dealer_component_boundary_mismatch:{day}:components_missing")
    regime = "foreign_legacy" if legacy else "foreign_split_ex_dealer"
    return index, regime


def _normalized_source_rows(
    report: dict[str, Any],
    cohort_symbols: set[str],
    day: str,
) -> tuple[dict[str, dict[str, Any]], str]:
    payload = report.get("payload")
    if not isinstance(payload, dict):
        raise ValueError(f"missing_t86_payload:{day}")
    fields = payload.get("fields")
    rows = payload.get("data")
    if not isinstance(fields, list) or not isinstance(rows, list):
        raise ValueError(f"invalid_t86_payload:{day}")
    index, regime = _field_index(fields, day)
    selected: dict[str, dict[str, Any]] = {}
    for raw_row in rows:
        if not isinstance(raw_row, list) or len(raw_row) != len(fields):
            raise ValueError(f"t86_row_shape_mismatch:{day}")
        symbol = str(raw_row[index[FIELD_NAMES["symbol"]]]).strip()
        if symbol not in cohort_symbols:
            continue
        if symbol in selected:
            raise ValueError(f"duplicate_t86_symbol:{day}:{symbol}")
        raw_by_name = {str(name).strip(): raw_row[position] for position, name in enumerate(fields)}
        values: dict[str, Any] = {
            "source_regime": regime,
            "observation_status": "observed",
        }
        for key, source_field in FIELD_NAMES.items():
            if key in {"symbol", "name"}:
                continue
            parsed_value = _parse_shares(
                raw_by_name.get(source_field), day=day, symbol=symbol, field=source_field
            )
            values[key] = parsed_value
            values[f"{key}_shares"] = parsed_value
        if regime == "foreign_legacy" and values["foreign_legacy_net"] is None:
            raise ValueError(f"legacy_foreign_net_missing:{day}:{symbol}")
        if regime == "foreign_split_ex_dealer" and (
            values["foreign_ex_dealer_net"] is None or values["foreign_dealer_net"] is None
        ):
            raise ValueError(f"split_foreign_net_missing:{day}:{symbol}")
        selected[symbol] = values
    return selected, regime


def _rolling_foreign_z_by_source(
    sessions: list[str],
    cohort_symbols: set[str],
    normalized_by_source: dict[str, dict[str, dict[str, Any]]],
) -> dict[tuple[str, str, str], int | None]:
    """計算各 schema 內最近 20 個來源交易日的母體 z-score，以 milli-z 整數保存。"""
    output: dict[tuple[str, str, str], int | None] = {}
    series = (
        ("foreign_legacy_net_shares", "foreign_legacy"),
        ("foreign_ex_dealer_net_shares", "foreign_split_ex_dealer"),
    )
    for symbol in cohort_symbols:
        for value_key, expected_regime in series:
            history: list[int | None] = []
            for source_day in sessions:
                row = normalized_by_source.get(source_day, {}).get(symbol)
                value = None
                if row is not None and row.get("source_regime") == expected_regime:
                    raw_value = row.get(value_key)
                    if raw_value is not None:
                        value = int(raw_value)
                history.append(value)
                if len(history) < 20 or any(item is None for item in history[-20:]):
                    output[(source_day, symbol, value_key)] = None
                    continue
                window = history[-20:]
                values = [Decimal(item) for item in window if item is not None]
                with localcontext() as context:
                    context.prec = 50
                    mean = sum(values, Decimal("0")) / Decimal(20)
                    variance = sum(((item - mean) ** 2 for item in values), Decimal("0")) / Decimal(20)
                    std = variance.sqrt()
                    if std == 0:
                        output[(source_day, symbol, value_key)] = None
                    else:
                        z_milli = ((values[-1] - mean) / std * Decimal(1000)).quantize(
                            Decimal("1"), rounding=ROUND_HALF_EVEN
                        )
                        output[(source_day, symbol, value_key)] = int(z_milli)
    return output


def _empty_flow_record(decision_date: str, symbol: str, source_date: str | None, status: str) -> dict[str, Any]:
    output: dict[str, Any] = {
        "decision_date": decision_date,
        "symbol": symbol,
        "source_report_date": source_date or "",
        "available_session_date": "",
        "source_regime": "",
        "observation_status": status,
    }
    output.update({column: "" for column in NORMALIZED_COLUMNS[6:]})
    return output


def _build_flow_panel(
    *,
    sessions: list[str],
    cohort_symbols: set[str],
    reports: dict[str, dict[str, Any]],
    decision_keys: set[tuple[str, str]],
) -> tuple[dict[tuple[str, str], dict[str, Any]], dict[str, Any]]:
    previous_by_decision = {sessions[index]: sessions[index - 1] for index in range(1, len(sessions))}
    normalized_by_source: dict[str, dict[str, dict[str, Any]]] = {}
    schema_counts: dict[str, int] = {}
    row_count_by_source: dict[str, int] = {}
    for source_day, report in reports.items():
        normalized_by_source[source_day] = report["normalized_rows"]
        regime = report["schema_regime"]
        schema_counts[regime] = schema_counts.get(regime, 0) + 1
        row_count_by_source[source_day] = int(report.get("row_count") or 0)
    rolling_z = _rolling_foreign_z_by_source(sessions, cohort_symbols, normalized_by_source)

    panel: dict[tuple[str, str], dict[str, Any]] = {}
    for decision_date, symbol in sorted(decision_keys):
        source_date = previous_by_decision.get(decision_date)
        if source_date is None:
            panel[(decision_date, symbol)] = _empty_flow_record(
                _date_iso(decision_date), symbol, None, "no_prior_session"
            )
            continue
        decision_iso = _date_iso(decision_date)
        source_iso = _date_iso(source_date)
        source_rows = normalized_by_source.get(source_date)
        if source_rows is None:
            panel[(decision_date, symbol)] = _empty_flow_record(
                decision_iso, symbol, source_iso, "previous_session_report_missing"
            )
            continue
        source_row = source_rows.get(symbol)
        if source_row is None:
            panel[(decision_date, symbol)] = _empty_flow_record(
                decision_iso, symbol, source_iso, "security_not_reported"
            )
            continue
        output: dict[str, Any] = {
            "decision_date": decision_iso,
            "symbol": symbol,
            "source_report_date": source_iso,
            "available_session_date": decision_iso,
            "source_regime": source_row["source_regime"],
            "observation_status": source_row["observation_status"],
        }
        for source_key, feature_id in NORMALIZED_TO_FEATURE.items():
            output[feature_id] = source_row.get(source_key)
        legacy_z = rolling_z.get((source_date, symbol, "foreign_legacy_net_shares"))
        split_z = rolling_z.get((source_date, symbol, "foreign_ex_dealer_net_shares"))
        output[FLOW_FEATURE_IDS[8]] = legacy_z
        output[FLOW_FEATURE_IDS[9]] = split_z
        for key in NORMALIZED_COLUMNS[6:]:
            output[key] = source_row.get(key.removesuffix("_shares"))
        panel[(decision_date, symbol)] = output

    return panel, {
        "schema_regime_report_counts": schema_counts,
        "source_report_row_count_min": min(row_count_by_source.values()) if row_count_by_source else 0,
        "source_report_row_count_max": max(row_count_by_source.values()) if row_count_by_source else 0,
        "source_report_row_count_total": sum(row_count_by_source.values()),
        "source_report_count": len(normalized_by_source),
    }


def _bool(value: Any) -> bool:
    return str(value or "").strip().lower() in {"true", "1", "yes"}


def _copy_base_files(base_dir: Path, output_dir: Path) -> list[str]:
    output_dir.mkdir(parents=True, exist_ok=False)
    copied: list[str] = []
    for path in sorted(base_dir.iterdir()):
        if not path.is_file() or path.name in {
            "arena_dataset_colab_research.zip",
            "arena_dataset_colab_research.zip.sha256",
        }:
            continue
        shutil.copy2(path, output_dir / path.name)
        copied.append(path.name)
    return copied


def _write_flow_sidecar(path: Path, records: Iterable[dict[str, Any]]) -> int:
    count = 0
    with gzip.open(path, "wt", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=NORMALIZED_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for record in records:
            writer.writerow({key: record.get(key, "") for key in NORMALIZED_COLUMNS})
            count += 1
    return count


def _augment_dataset(
    base_path: Path,
    output_path: Path,
    panel: dict[tuple[str, str], dict[str, Any]],
) -> dict[str, Any]:
    candidate_counts = {name: 0 for name in FLOW_CANDIDATE_IDS}
    missing_cells = {name: 0 for name in FLOW_FEATURE_IDS}
    status_counts: dict[str, int] = {}
    base_candidate_row_count = 0
    feature_sets = {
        "candidate_for_total_return_price_volume_market_context_institutional_core_arena": lambda core, legacy, split: core,
        "candidate_for_total_return_price_volume_market_context_foreign_legacy_arena": lambda core, legacy, split: legacy,
        "candidate_for_total_return_price_volume_market_context_foreign_split_arena": lambda core, legacy, split: split,
    }
    with gzip.open(base_path, "rt", encoding="utf-8-sig", newline="") as input_stream:
        reader = csv.DictReader(input_stream)
        base_fields = list(reader.fieldnames or [])
        if not base_fields:
            raise ValueError("base_dataset_header_missing")
        required = {
            "decision_date", "symbol",
            "forward_excess_return_total_return_bp",
        }
        if not required.issubset(base_fields):
            raise ValueError("base_dataset_required_columns_missing")
        base_candidate_column = next(
            (name for name in BASE_PRICE_VOLUME_CANDIDATE_COLUMNS if name in base_fields),
            None,
        )
        if base_candidate_column is None:
            raise ValueError("base_dataset_price_volume_candidate_column_missing")
        if set(FLOW_FEATURE_IDS + FLOW_METADATA_IDS + FLOW_CANDIDATE_IDS) & set(base_fields):
            raise ValueError("base_dataset_already_has_flow_columns")
        output_fields = base_fields + list(FLOW_FEATURE_IDS) + list(FLOW_METADATA_IDS) + list(FLOW_CANDIDATE_IDS)
        with gzip.open(output_path, "wt", encoding="utf-8", newline="") as output_stream:
            writer = csv.DictWriter(output_stream, fieldnames=output_fields, extrasaction="ignore")
            writer.writeheader()
            row_count = 0
            seen_keys: set[tuple[str, str]] = set()
            for row in reader:
                day = _to_iso_key(row["decision_date"])
                symbol = str(row["symbol"]).strip()
                key = (day, symbol)
                if key in seen_keys:
                    raise ValueError(f"duplicate_arena_decision_symbol:{day}:{symbol}")
                seen_keys.add(key)
                flow = panel.get(key)
                if flow is None:
                    raise ValueError(f"institutional_flow_panel_key_missing:{day}:{symbol}")
                enriched = dict(row)
                for feature in FLOW_FEATURE_IDS:
                    value = flow.get(feature)
                    enriched[feature] = "" if value is None else str(value)
                    if value is None:
                        missing_cells[feature] += 1
                for field in FLOW_METADATA_IDS:
                    source_key = FLOW_METADATA_TO_PANEL[field]
                    enriched[field] = flow.get(source_key, "")
                status = str(flow.get("observation_status") or "unknown")
                status_counts[status] = status_counts.get(status, 0) + 1
                core_complete = all(flow.get(feature) is not None for feature in CORE_FLOW_FEATURES)
                legacy_complete = (
                    core_complete
                    and flow.get("foreign_legacy_net_shares_lag1") is not None
                    and flow.get("foreign_legacy_net_shares_20d_z_milli_lag1") is not None
                )
                split_complete = (
                    core_complete
                    and flow.get("foreign_ex_dealer_net_shares_lag1") is not None
                    and flow.get("foreign_dealer_net_shares_lag1") is not None
                    and flow.get("foreign_ex_dealer_net_shares_20d_z_milli_lag1") is not None
                )
                base_candidate = _bool(row[base_candidate_column])
                if base_candidate:
                    base_candidate_row_count += 1
                states = {"core": core_complete, "legacy": legacy_complete, "split": split_complete}
                for candidate_name, predicate in feature_sets.items():
                    selected = base_candidate and predicate(
                        states["core"], states["legacy"], states["split"]
                    )
                    enriched[candidate_name] = selected
                    if selected:
                        candidate_counts[candidate_name] += 1
                writer.writerow(enriched)
                row_count += 1
    candidate_list_path = output_path.with_name("research_candidate_sample_list.csv")
    candidate_list_temp = candidate_list_path.with_name(candidate_list_path.name + ".tmp")
    candidate_list_fields = (
        "sample_id",
        "decision_date",
        "symbol",
        "label_available_at",
        "forward_excess_return_bp",
        "forward_excess_return_total_return_bp",
        *(name for name in BASE_CANDIDATE_LIST_COLUMNS if name in base_fields),
        *FLOW_CANDIDATE_IDS,
    )
    candidate_row_count = 0
    with gzip.open(output_path, "rt", encoding="utf-8-sig", newline="") as data_stream:
        with candidate_list_temp.open("w", encoding="utf-8-sig", newline="") as candidate_stream:
            candidate_writer = csv.DictWriter(
                candidate_stream,
                fieldnames=candidate_list_fields,
                extrasaction="ignore",
            )
            candidate_writer.writeheader()
            for row in csv.DictReader(data_stream):
                if not row.get("forward_excess_return_bp"):
                    continue
                candidate_writer.writerow(row)
                candidate_row_count += 1
    os.replace(candidate_list_temp, candidate_list_path)
    if base_candidate_row_count and candidate_counts[FLOW_CANDIDATE_IDS[0]] == 0:
        raise ValueError("institutional_core_candidate_rows_zero_for_nonempty_base_population")
    return {
        "sample_row_count": row_count,
        "base_candidate_column": base_candidate_column,
        "base_candidate_row_count": base_candidate_row_count,
        "candidate_sample_row_count": candidate_row_count,
        "flow_observation_status_counts": status_counts,
        "flow_missing_feature_cells": missing_cells,
        "flow_candidate_row_counts": candidate_counts,
    }


def _update_manifest(
    manifest: dict[str, Any],
    *,
    output_dir: Path,
    capture_report: dict[str, Any],
    raw_file_hashes: list[dict[str, Any]],
    flow_metadata: dict[str, Any],
    augmentation: dict[str, Any],
    panel_row_count: int,
) -> dict[str, Any]:
    manifest = dict(manifest)
    manifest["schema_version"] = "baldr-arena-historical-research.v3"
    manifest["status"] = "research_candidate_with_lagged_institutional_flow"
    manifest["experiment_scope"] = "fixed_17_symbol_price_volume_taiex_revenue_and_lagged_twse_t86_flow_candidates"
    features = dict(manifest.get("features") or {})
    feature_descriptions = {
        FLOW_FEATURE_IDS[0]: "Pre-2017-12-18 legacy foreign net-buy shares, shifted one TWSE session; separate regime, not continuous with the newer ex-dealer field.",
        FLOW_FEATURE_IDS[1]: "From 2017-12-18, foreign/mainland net-buy shares excluding foreign dealers, shifted one TWSE session.",
        FLOW_FEATURE_IDS[2]: "From 2017-12-18, foreign-dealer net-buy shares, shifted one TWSE session; this category is reported separately and is included within dealer aggregate.",
        FLOW_FEATURE_IDS[3]: "Investment-trust net-buy shares, shifted one TWSE session.",
        FLOW_FEATURE_IDS[4]: "Official dealer aggregate net-buy shares, shifted one TWSE session; do not add its subcomponents again.",
        FLOW_FEATURE_IDS[5]: "Dealer proprietary-trading net-buy shares, shifted one TWSE session; available from the 2014-12-01 report schema onward.",
        FLOW_FEATURE_IDS[6]: "Dealer hedging net-buy shares, shifted one TWSE session; available from the 2014-12-01 report schema onward.",
        FLOW_FEATURE_IDS[7]: "Official three-major-investor aggregate net-buy shares, shifted one TWSE session; use as a separate aggregate, not a sum with its components.",
        FLOW_FEATURE_IDS[8]: "20-session rolling population z-score of legacy foreign net-buy shares, computed through the previous TWSE session and stored as integer milli-z; null when the regime window is incomplete or has zero variance.",
        FLOW_FEATURE_IDS[9]: "20-session rolling population z-score of foreign/mainland net-buy shares excluding foreign dealers, computed through the previous TWSE session and stored as integer milli-z; null when the regime window is incomplete or has zero variance.",
    }
    features.update(feature_descriptions)
    manifest["features"] = features
    sets = dict(manifest.get("feature_id_sets") or {})
    base_features = list(sets.get("price_volume_market_context") or [])
    core_set = [*base_features, *CORE_FLOW_FEATURES]
    legacy_set = [
        *core_set,
        "foreign_legacy_net_shares_lag1",
        "foreign_legacy_net_shares_20d_z_milli_lag1",
    ]
    split_set = [
        *core_set,
        "foreign_ex_dealer_net_shares_lag1",
        "foreign_dealer_net_shares_lag1",
        "foreign_ex_dealer_net_shares_20d_z_milli_lag1",
    ]
    sets.update(
        {
            "price_volume_market_context_institutional_core_lag1": core_set,
            "price_volume_market_context_foreign_legacy_lag1": legacy_set,
            "price_volume_market_context_foreign_split_lag1": split_set,
        }
    )
    manifest["feature_id_sets"] = sets
    manifest["feature_ids"] = list(dict.fromkeys([*(manifest.get("feature_ids") or []), *FLOW_FEATURE_IDS]))
    manifest["target_only_column_ids"] = list(manifest.get("target_only_column_ids") or [])
    candidate_only = list(manifest.get("candidate_selection_only_column_ids") or [])
    manifest["candidate_selection_only_column_ids"] = list(
        dict.fromkeys([*candidate_only, *FLOW_CANDIDATE_IDS])
    )
    manifest["counts"] = {
        **dict(manifest.get("counts") or {}),
        "institutional_flow_panel_rows": panel_row_count,
        **augmentation["flow_candidate_row_counts"],
    }
    manifest["missing_feature_cells"] = {
        **dict(manifest.get("missing_feature_cells") or {}),
        **augmentation["flow_missing_feature_cells"],
    }
    data_sources = dict(manifest.get("data_sources") or {})
    data_sources["twse_t86_institutional_flow"] = {
        "endpoint": "https://www.twse.com.tw/rwd/zh/fund/T86",
        "selection": "ALLBUT0999",
        "session_first_date": capture_report["session_first_date"],
        "session_last_date": capture_report["session_last_date"],
        "successful_session_count": capture_report["successful_session_count"],
        "source_publication_timestamp_captured": False,
        "http_response_body_bytes_persisted": False,
        "response_sha256_role": "capture-time SHA-256 of the source HTTP response bytes; original HTTP bytes are not persisted",
        "payload_sha256_role": "recomputed from the persisted parsed JSON payload during packaging; older capture records may not store this field",
        "feature_lag_sessions": 1,
        "values_unit": "shares; no monetary amount inferred",
        "raw_artifact_files": [value["path"] for value in raw_file_hashes],
        "raw_artifact_file_hashes": raw_file_hashes,
        "normalized_cohort_artifact": "cohort_institutional_flows.csv.gz",
        "normalized_cohort_rows": panel_row_count,
        "schema_regime_report_counts": flow_metadata["schema_regime_report_counts"],
        "source_report_row_count_min": flow_metadata["source_report_row_count_min"],
        "source_report_row_count_max": flow_metadata["source_report_row_count_max"],
        "source_report_row_count_total": flow_metadata["source_report_row_count_total"],
        "duplicate_response_conflict_dates": flow_metadata.get("duplicate_response_conflict_dates", []),
        "capture_status": capture_report["status"],
        "availability_policy": capture_report["availability_policy"],
    }
    manifest["data_sources"] = data_sources
    domains = dict(manifest.get("feature_domain_readiness") or {})
    domains["foreign_investor_flow"] = "official_twse_t86_candidates_captured_2014_to_2026; one_session_lag; pre_and_post_2017_foreign_regimes_kept_separate; fixed_17_symbol_features_only"
    manifest["feature_domain_readiness"] = domains
    limitations = list(manifest.get("limitations") or [])
    limitations = [
        item for item in limitations
        if "long-history foreign flows" not in item and "foreign flows" not in item
    ]
    limitations.extend(
        [
            "The T86 source is complete only for the TWSE endpoint's reported security rows; a missing security row remains missing and is never filled with zero.",
            "T86 features use the immediately previous TAIEX session so an after-close institutional report is not used in the same session's 17:00 decision.",
            "Exact historical T86 publication timestamps are not included; the one-session lag is the conservative availability rule.",
            "The legacy foreign net field before 2017-12-18 and the ex-foreign-dealer field from 2017-12-18 onward are separate feature regimes and must not be concatenated as one continuous measure.",
            "T86 fields are share counts, not transaction amounts; no flow notional or normalized ownership ratio is inferred.",
        ]
    )
    manifest["limitations"] = limitations
    manifest["institutional_flow_quality"] = {
        "base_candidate_column": augmentation["base_candidate_column"],
        "base_candidate_row_count": augmentation["base_candidate_row_count"],
        "panel_row_count": panel_row_count,
        "observation_status_counts": augmentation["flow_observation_status_counts"],
        "missing_feature_cells": augmentation["flow_missing_feature_cells"],
        "candidate_row_counts": augmentation["flow_candidate_row_counts"],
        "source_report_count": flow_metadata["source_report_count"],
    }
    manifest["artifact_sha256"] = dict(manifest.get("artifact_sha256") or {})
    return manifest


def _write_quality_report(path: Path, *, capture_report: dict[str, Any], flow_metadata: dict[str, Any], augmentation: dict[str, Any]) -> None:
    content = path.read_text(encoding="utf-8")
    content += "\n\n## TWSE T86 歷史法人流向候選 sidecar\n\n"
    content += f"- 來源端點：`{capture_report['endpoint']}`，查詢範圍 `{capture_report['session_first_date']}`–`{capture_report['session_last_date']}`。\n"
    content += f"- 成功交易日：{capture_report['successful_session_count']:,}/{capture_report['expected_session_count']:,}；缺日：{capture_report['missing_session_count']:,}。\n"
    content += f"- 原始報表列數：{flow_metadata['source_report_row_count_total']:,}，單日列數範圍 {flow_metadata['source_report_row_count_min']:,}–{flow_metadata['source_report_row_count_max']:,}。\n"
    content += f"- 17 檔候選 panel：{augmentation['panel_row_count']:,} 列；觀測狀態：`{json.dumps(augmentation['flow_observation_status_counts'], ensure_ascii=False, sort_keys=True)}`。\n"
    content += f"- schema regime 報表日數：`{json.dumps(flow_metadata['schema_regime_report_counts'], ensure_ascii=False, sort_keys=True)}`。\n"
    content += f"- 候選列數：`{json.dumps(augmentation['flow_candidate_row_counts'], ensure_ascii=False, sort_keys=True)}`。\n"
    content += f"- 流向候選母體使用 base dataset 欄位 `{augmentation['base_candidate_column']}`，合格列 {augmentation['base_candidate_row_count']:,}。\n"
    content += "- 原始買賣欄位是股數；沒有把它乘價格推成交易金額。特徵只用決策日的前一個 TAIEX 交易日報表。外資 20 日 z-score 用 Decimal 計算、以 milli-z 整數保存。\n"
    content += "- 缺證券列／缺值仍為 missing；前期 `外資買賣超股數` 與 2017-12-18 起的 `外陸資（不含外資自營商）` 保持不同欄位。\n"
    content += "- 封裝逐日保留解析後的 T86 JSON payload（fields/data）、capture report 與壓縮檔 SHA-256。HTTP response SHA-256 是擷取當下的收據；原始 HTTP bytes 未保存，逐列 payload 可由封存 JSON 重新計算。\n"
    path.write_text(content, encoding="utf-8", newline="\n")


def _write_readme(path: Path) -> None:
    content = path.read_text(encoding="utf-8")
    content += "\n\n## T86 法人流向選配欄位（v8）\n\n"
    content += "資料包另含 TWSE T86 逐日 JSON payload 與 17 檔 cohort 的 `cohort_institutional_flows.csv.gz`。股數報表與決策列以 `decision_date`／`symbol` 對齊；特徵採前一個 TAIEX 交易日的報表，避免使用當日收盤後發布的法人資料。原始 HTTP bytes 未封存；response SHA-256 是擷取當下收據，payload 可從封存 JSON 重算。\n\n"
    content += "可由 manifest 選擇三個不同特徵集：`price_volume_market_context_institutional_core_lag1`（投信、整體自營商、三大法人合計）；`price_volume_market_context_foreign_legacy_lag1`（只用 2017-12-18 前的舊外資口徑與其 20 日 milli-z）；`price_volume_market_context_foreign_split_lag1`（只用 2017-12-18 起的外陸資不含外資自營商、外資自營商分項與外陸資 20 日 milli-z）。不要把舊／新外資欄位接成同一個連續序列。\n\n"
    content += "T86 原始欄位是股數。沒有證券列、來源缺值及無法映射的資料皆不得填 0；本包沒有計算淨買賣金額或流通股比率。\n\n"
    content += "```python\n"
    content += "import json\nimport pandas as pd\n\n"
    content += "df = pd.read_csv(\"arena_dataset.csv.gz\")\n"
    content += "with open(\"manifest.json\", encoding=\"utf-8\") as stream:\n    manifest = json.load(stream)\n"
    content += "features = manifest[\"feature_id_sets\"][\"price_volume_market_context_institutional_core_lag1\"]\n"
    content += "candidate = df[\n    df[\"candidate_for_total_return_price_volume_market_context_institutional_core_arena\"]\n    & df[\"forward_excess_return_total_return_bp\"].notna()\n].copy()\n"
    content += "X = candidate[features]\ny = candidate[\"forward_excess_return_total_return_bp\"]\n```\n"
    path.write_text(content, encoding="utf-8", newline="\n")


def _write_package_hashes(output_dir: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for path in sorted(output_dir.iterdir()):
        if path.is_file() and path.name not in {"manifest.json", "arena_dataset_colab_research.zip", "arena_dataset_colab_research.zip.sha256"}:
            hashes[path.name] = f"sha256:{_sha256(path)}"
    return hashes


def build_bundle(base_dir: Path, capture_dir: Path, output_dir: Path) -> dict[str, Any]:
    base_dir = base_dir.resolve()
    capture_dir = capture_dir.resolve()
    destination_dir = output_dir.resolve()
    if destination_dir.exists():
        raise FileExistsError("output_exists_create_only")
    run_suffix = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    staging_dir = destination_dir.with_name(f".{destination_dir.name}.staging-{run_suffix}")
    capture_report = json.loads((capture_dir / "collection_report.json").read_text(encoding="utf-8"))
    if capture_report.get("status") != "complete":
        raise ValueError("t86_capture_not_complete")
    manifest = json.loads((base_dir / "manifest.json").read_text(encoding="utf-8"))
    cohort_symbols = {str(value) for value in manifest.get("data_sources", {}).get("cohort_symbols", [])}
    if len(cohort_symbols) != 17:
        raise ValueError(f"expected_fixed_17_symbol_cohort:{len(cohort_symbols)}")
    latest_reports, source_meta = _load_latest_reports(capture_dir, cohort_symbols)
    expected_raw_files = {
        str(item.get("path")): (int(item.get("bytes") or -1), str(item.get("sha256") or ""))
        for item in capture_report.get("raw_files", [])
    }
    actual_raw_files = {
        path.name: (path.stat().st_size, _sha256(path))
        for path in source_meta["raw_files"]
    }
    if expected_raw_files != actual_raw_files:
        raise ValueError("t86_raw_source_hash_or_size_mismatch")
    sessions = _read_sessions(base_dir / "taiex_price_index_daily.csv")
    if len(latest_reports) != len(sessions) or set(latest_reports) != set(sessions):
        raise ValueError("t86_success_date_set_does_not_match_taiex_sessions")
    if capture_report.get("session_first_date") != sessions[0] or capture_report.get("session_last_date") != sessions[-1]:
        raise ValueError("t86_capture_date_range_does_not_match_taiex_sessions")
    decision_keys: set[tuple[str, str]] = set()
    dataset_symbols: set[str] = set()
    with gzip.open(base_dir / "arena_dataset.csv.gz", "rt", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            symbol = str(row["symbol"]).strip()
            dataset_symbols.add(symbol)
            key = (_to_iso_key(row["decision_date"]), symbol)
            if key in decision_keys:
                raise ValueError(f"duplicate_arena_decision_symbol:{key[0]}:{symbol}")
            decision_keys.add(key)
    if dataset_symbols != cohort_symbols:
        raise ValueError(
            "dataset_symbol_set_does_not_match_manifest_cohort:"
            f"missing={','.join(sorted(cohort_symbols - dataset_symbols))}:"
            f"unexpected={','.join(sorted(dataset_symbols - cohort_symbols))}"
        )
    decision_dates = {day for day, _ in decision_keys}
    if not decision_dates.issubset(set(sessions)):
        raise ValueError(f"arena_decision_dates_outside_taiex_sessions:{len(decision_dates - set(sessions))}")
    panel, flow_metadata = _build_flow_panel(
        sessions=sessions,
        cohort_symbols=cohort_symbols,
        reports=latest_reports,
        decision_keys=decision_keys,
    )
    if len(panel) != len(decision_keys):
        raise ValueError("flow_panel_sample_count_mismatch")

    output_dir = staging_dir
    copied_files = _copy_base_files(base_dir, output_dir)
    flow_panel_path = output_dir / "cohort_institutional_flows.csv.gz"
    panel_rows = _write_flow_sidecar(flow_panel_path, (panel[key] for key in sorted(panel)))
    augmentation = _augment_dataset(
        base_dir / "arena_dataset.csv.gz",
        output_dir / "arena_dataset.csv.gz",
        panel,
    )
    augmentation["panel_row_count"] = panel_rows
    expected_base_candidate_rows = int(
        (manifest.get("counts") or {}).get("total_return_price_volume_market_context_candidate_rows") or -1
    )
    if expected_base_candidate_rows < 0 or expected_base_candidate_rows != augmentation["base_candidate_row_count"]:
        raise ValueError(
            "base_price_volume_market_context_candidate_count_mismatch:"
            f"manifest={expected_base_candidate_rows}:csv={augmentation['base_candidate_row_count']}"
        )
    if augmentation["sample_row_count"] != len(decision_keys) or panel_rows != len(decision_keys):
        raise ValueError("arena_dataset_or_flow_panel_row_count_mismatch")

    raw_files = sorted(capture_dir.glob("*.jsonl.gz"))
    raw_file_hashes = [
        {"path": path.name, "bytes": path.stat().st_size, "sha256": f"sha256:{_sha256(path)}"}
        for path in raw_files
    ]
    if source_meta["duplicate_response_conflict_dates"]:
        raise ValueError("t86_duplicate_response_conflict_dates")
    updated_manifest = _update_manifest(
        manifest,
        output_dir=output_dir,
        capture_report=capture_report,
        raw_file_hashes=raw_file_hashes,
        flow_metadata=source_meta | flow_metadata,
        augmentation=augmentation,
        panel_row_count=panel_rows,
    )
    _write_quality_report(
        output_dir / "quality_report.md",
        capture_report=capture_report,
        flow_metadata=source_meta | flow_metadata,
        augmentation=augmentation,
    )
    _write_readme(output_dir / "README_COLAB_DATA.md")
    (output_dir / "t86_collection_report.json").write_text(
        json.dumps(capture_report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    updated_manifest["artifact_sha256"] = _write_package_hashes(output_dir)
    (output_dir / "manifest.json").write_text(
        json.dumps(updated_manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    archive_path = output_dir / "arena_dataset_colab_research.zip"
    with ZipFile(archive_path, "w", ZIP_STORED) as archive:
        for path in sorted(output_dir.iterdir()):
            if path.is_file() and path.name not in {
                "arena_dataset_colab_research.zip",
                "arena_dataset_colab_research.zip.sha256",
            }:
                archive.write(path, arcname=path.name)
        for path in raw_files:
            archive.write(path, arcname=f"t86_source/{path.name}")
        state_path = capture_dir / "capture_state.json"
        if state_path.is_file():
            archive.write(state_path, arcname="t86_source/capture_state.json")
    zip_hash = _sha256(archive_path)
    (output_dir / "arena_dataset_colab_research.zip.sha256").write_text(
        f"{zip_hash}  arena_dataset_colab_research.zip\n",
        encoding="ascii",
        newline="\n",
    )
    result = {
        "status": "research_candidate",
        "output_dir": str(destination_dir),
        "sample_rows": augmentation["sample_row_count"],
        "base_candidate_column": augmentation["base_candidate_column"],
        "base_candidate_rows": augmentation["base_candidate_row_count"],
        "institutional_flow_panel_rows": panel_rows,
        "institutional_flow_observation_status_counts": augmentation["flow_observation_status_counts"],
        "institutional_flow_feature_missing_cells": augmentation["flow_missing_feature_cells"],
        "institutional_flow_candidate_rows": augmentation["flow_candidate_row_counts"],
        "schema_regime_report_counts": flow_metadata["schema_regime_report_counts"],
        "t86_source_report_count": flow_metadata["source_report_count"],
        "t86_raw_files": raw_file_hashes,
        "zip_sha256": zip_hash,
        "zip_bytes": archive_path.stat().st_size,
        "copied_base_files": copied_files,
        "model_training_performed": False,
        "cloud_upload_performed": False,
        "receipt_packaging_policy": "bundle_build_report.json is a post-ZIP external receipt; it cites the finalized ZIP SHA-256 and is intentionally excluded from the ZIP.",
    }
    (output_dir / "bundle_build_report.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    staging_dir.rename(destination_dir)
    return result


def main() -> int:
    args = _parse_args()
    result = build_bundle(args.base_dir, args.capture_dir, args.output_dir)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
