from __future__ import annotations

"""加入 TWSE BFI82U 市場級流向特徵，產生 Arena v9 候選資料包。"""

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
DEFAULT_BASE_DIR = REPO_ROOT / "output/ml_arena_historical_research_20261107_v8/package"
DEFAULT_CAPTURE_DIR = REPO_ROOT / "output/ml_arena_historical_research_20261107_v8/bfi82u_source"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "output/ml_arena_historical_research_20261107_v9/package"

FOREIGN_LABELS = {
    "legacy": "外資及陸資",
    "split": "外資及陸資(不含外資自營商)",
}
AMOUNT_ROLES = (
    "foreign_legacy",
    "foreign_ex_dealer",
    "foreign_dealer",
    "investment_trust",
    "dealer_proprietary",
    "dealer_hedging",
    "market_total",
)
AMOUNT_MEASURES = ("buy", "sell", "net")
MARKET_AMOUNT_COLUMNS = tuple(
    f"market_{role}_{measure}_amount_twd_lag1"
    for role in AMOUNT_ROLES for measure in AMOUNT_MEASURES
)
MARKET_Z_COLUMNS = (
    "market_foreign_legacy_net_amount_20d_z_milli_lag1",
    "market_foreign_ex_dealer_net_amount_20d_z_milli_lag1",
)
MARKET_FEATURE_COLUMNS = MARKET_AMOUNT_COLUMNS + MARKET_Z_COLUMNS
MARKET_CANDIDATE_IDS = (
    "candidate_for_total_return_price_volume_market_context_bfi82u_foreign_legacy_arena",
    "candidate_for_total_return_price_volume_market_context_bfi82u_foreign_split_arena",
)
BASE_MARKET_CANDIDATE_COLUMNS = (
    "candidate_for_total_return_price_volume_market_context_institutional_core_arena",
    "candidate_for_total_return_price_volume_market_context_arena",
    "candidate_for_total_return_price_volume_arena",
)
MARKET_METADATA_COLUMNS = (
    "decision_date",
    "source_report_date",
    "available_session_date",
    "source_regime",
    "observation_status",
    "foreign_label",
    "source_schema_sha256",
)
MARKET_DATASET_METADATA_COLUMNS = (
    "market_bfi82u_source_report_date_lag1",
    "market_bfi82u_available_session_date_lag1",
    "market_bfi82u_source_regime_lag1",
    "market_bfi82u_observation_status_lag1",
    "market_bfi82u_foreign_label_lag1",
    "market_bfi82u_source_schema_sha256_lag1",
)
ROLE_LABEL_HINTS = {
    "foreign_dealer": ("外資自營商",),
    "investment_trust": ("投信",),
    "dealer_proprietary": ("自營商", "自行"),
    "dealer_hedging": ("自營商", "避險"),
    "market_total": ("合計",),
}


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="建立加入 BFI82U 市場法人流向的 Arena v9 候選包")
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


def _to_key(value: str) -> str:
    value = str(value).strip()
    if len(value) == 8 and value.isdigit():
        return value
    return value.replace("-", "")[:8]


def _date_iso(day: str) -> str:
    return f"{day[:4]}-{day[4:6]}-{day[6:8]}"


def _read_sessions(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        sessions = [_to_key(row["date"]) for row in csv.DictReader(stream) if row.get("date")]
    if not sessions or len(sessions) != len(set(sessions)) or sessions != sorted(sessions):
        raise ValueError("invalid_or_duplicate_unsorted_taiex_sessions")
    return sessions


def _parse_amount(value: Any, *, day: str, label: str, field: str) -> int | None:
    text = str(value if value is not None else "").strip().replace(",", "")
    if text in {"", "-", "--", "—"}:
        return None
    if not text.lstrip("+-").isdigit():
        raise ValueError(f"invalid_bfi82u_amount:{day}:{label}:{field}:{value}")
    return int(text)


def _field_positions(fields: list[Any], day: str) -> tuple[int, int, int, int]:
    names = [str(value).strip() for value in fields]
    if len(names) != len(set(names)):
        raise ValueError(f"duplicate_bfi82u_fields:{day}")
    category_names = [name for name in names if name in {"單位名稱", "類別", "項目"}]
    buy_names = [name for name in names if "買進" in name and "金額" in name]
    sell_names = [name for name in names if "賣出" in name and "金額" in name]
    net_names = [name for name in names if any(token in name for token in ("買賣差額", "買賣超", "淨額"))]
    if not (len(category_names) == len(buy_names) == len(sell_names) == len(net_names) == 1):
        raise ValueError(f"bfi82u_field_contract_unrecognized:{day}:{'|'.join(names)}")
    return (
        names.index(category_names[0]),
        names.index(buy_names[0]),
        names.index(sell_names[0]),
        names.index(net_names[0]),
    )


def _role_for_label(label: str, day: str) -> str | None:
    normalized = label.strip().replace(" ", "").replace("（", "(").replace("）", ")")
    legacy_label = FOREIGN_LABELS["legacy"].replace(" ", "")
    split_label = FOREIGN_LABELS["split"].replace(" ", "")
    if normalized == legacy_label:
        return "foreign_legacy" if day < "20171218" else _raise_foreign_label_regime_error(day, label)
    if normalized == split_label:
        return "foreign_ex_dealer" if day >= "20171218" else _raise_foreign_label_regime_error(day, label)
    if normalized == "外資自營商":
        return "foreign_dealer"
    if ("外資" in normalized or "外陸資" in normalized) and not (
        "合計" in normalized or "自營商" in normalized
    ):
        raise ValueError(f"unrecognized_bfi82u_foreign_category:{day}:{label}")
    for role, hints in ROLE_LABEL_HINTS.items():
        if all(hint in normalized for hint in hints):
            return role
    return None


def _raise_foreign_label_regime_error(day: str, label: str) -> None:
    expected = FOREIGN_LABELS["legacy"] if day < "20171218" else FOREIGN_LABELS["split"]
    raise ValueError(f"bfi82u_foreign_label_regime_mismatch:{day}:{label}:expected:{expected}")


def _normalize_payload(payload: dict[str, Any], day: str, schema_hash: str) -> dict[str, Any]:
    fields = payload.get("fields")
    rows = payload.get("data")
    if not isinstance(fields, list) or not isinstance(rows, list) or not rows:
        raise ValueError(f"invalid_bfi82u_payload:{day}")
    category_index, buy_index, sell_index, net_index = _field_positions(fields, day)
    regime = "foreign_legacy" if day < "20171218" else "foreign_split_ex_dealer"
    values = {f"{role}_{measure}_amount_twd": None for role in AMOUNT_ROLES for measure in AMOUNT_MEASURES}
    seen_roles: set[str] = set()
    selected_foreign_label = ""
    mapped_labels: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, list) or len(row) != len(fields):
            raise ValueError(f"bfi82u_row_shape_mismatch:{day}")
        label = str(row[category_index]).strip()
        role = _role_for_label(label, day)
        if role is None:
            continue
        if role in seen_roles:
            raise ValueError(f"duplicate_bfi82u_category:{day}:{role}")
        seen_roles.add(role)
        mapped_labels[role] = label
        values[f"{role}_buy_amount_twd"] = _parse_amount(row[buy_index], day=day, label=label, field=fields[buy_index])
        values[f"{role}_sell_amount_twd"] = _parse_amount(row[sell_index], day=day, label=label, field=fields[sell_index])
        values[f"{role}_net_amount_twd"] = _parse_amount(row[net_index], day=day, label=label, field=fields[net_index])
        if role in {"foreign_legacy", "foreign_ex_dealer"}:
            selected_foreign_label = label
    primary_role = "foreign_legacy" if regime == "foreign_legacy" else "foreign_ex_dealer"
    if primary_role not in seen_roles:
        raise ValueError(f"bfi82u_foreign_category_missing:{day}:{regime}")
    for measure in AMOUNT_MEASURES:
        if values[f"{primary_role}_{measure}_amount_twd"] is None:
            raise ValueError(f"bfi82u_primary_foreign_amount_missing:{day}:{measure}")
    return {
        "source_regime": regime,
        "observation_status": "observed",
        "foreign_label": selected_foreign_label,
        "schema_sha256": schema_hash,
        "mapped_labels": mapped_labels,
        **values,
    }


def _load_reports(capture_dir: Path, sessions: list[str]) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    report_path = capture_dir / "collection_report.json"
    if not report_path.is_file():
        raise FileNotFoundError("bfi82u_collection_report_missing")
    capture_report = json.loads(report_path.read_text(encoding="utf-8"))
    if capture_report.get("status") != "complete":
        raise ValueError("bfi82u_capture_not_complete")
    if int(capture_report.get("expected_session_count") or 0) != len(sessions):
        raise ValueError("bfi82u_expected_session_count_mismatch")
    if int(capture_report.get("successful_session_count") or 0) != len(sessions):
        raise ValueError("bfi82u_successful_session_count_mismatch")

    raw_files = sorted(capture_dir.glob("*.jsonl.gz"))
    expected_raw_files = {
        str(item.get("path")): (int(item.get("bytes") or -1), str(item.get("sha256") or ""))
        for item in capture_report.get("raw_files", [])
    }
    actual_raw_files = {
        path.name: (path.stat().st_size, _sha256(path)) for path in raw_files
    }
    if not raw_files or expected_raw_files != actual_raw_files:
        raise ValueError("bfi82u_raw_file_hash_or_size_mismatch")

    reports: dict[str, dict[str, Any]] = {}
    hashes_by_date: dict[str, set[str]] = {}
    records_by_date: dict[str, list[dict[str, Any]]] = {}
    for raw_path in raw_files:
        with gzip.open(raw_path, "rt", encoding="utf-8", newline="") as stream:
            for line_number, line in enumerate(stream, start=1):
                if not line.strip():
                    continue
                record = json.loads(line)
                day = str(record.get("requested_date") or "")
                if record.get("capture_status") != "success":
                    continue
                if len(day) != 8 or not day.isdigit():
                    raise ValueError(f"invalid_bfi82u_raw_date:{raw_path.name}:{line_number}")
                payload = record.get("payload")
                if not isinstance(payload, dict) or str(payload.get("date") or "") != day:
                    raise ValueError(f"bfi82u_raw_payload_date_mismatch:{day}")
                if str(payload.get("stat") or "").upper() != "OK":
                    raise ValueError(f"bfi82u_raw_source_status_not_ok:{day}")
                fields = payload.get("fields")
                rows = payload.get("data")
                if not isinstance(fields, list) or not isinstance(rows, list) or not rows:
                    raise ValueError(f"bfi82u_raw_shape_invalid:{day}")
                if int(record.get("field_count") or -1) != len(fields) or int(record.get("row_count") or -1) != len(rows):
                    raise ValueError(f"bfi82u_raw_count_mismatch:{day}")
                if any(not isinstance(row, list) or len(row) != len(fields) for row in rows):
                    raise ValueError(f"bfi82u_raw_row_shape_mismatch:{day}")
                schema_hash = hashlib.sha256(
                    json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                ).hexdigest()
                if str(record.get("schema_sha256") or "") != schema_hash:
                    raise ValueError(f"bfi82u_raw_schema_hash_mismatch:{day}")
                response_hash = str(record.get("response_sha256") or "")
                if len(response_hash) != 64 or any(ch not in "0123456789abcdef" for ch in response_hash):
                    raise ValueError(f"bfi82u_raw_response_hash_missing:{day}")
                payload_sha256 = hashlib.sha256(
                    json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
                ).hexdigest()
                stored_payload_sha256 = str(record.get("payload_sha256") or "")
                if stored_payload_sha256 and stored_payload_sha256 != payload_sha256:
                    raise ValueError(f"bfi82u_raw_payload_hash_mismatch:{day}")
                compact = _normalize_payload(payload, day, schema_hash)
                compact["response_sha256"] = response_hash
                compact["payload_sha256"] = payload_sha256
                compact["captured_at_utc"] = record.get("captured_at_utc")
                hashes_by_date.setdefault(day, set()).add(payload_sha256)
                records_by_date.setdefault(day, []).append(compact)
    conflicts = sorted(day for day, hashes in hashes_by_date.items() if len(hashes) > 1)
    if conflicts:
        raise ValueError(f"bfi82u_duplicate_response_conflicts:{','.join(conflicts[:10])}")
    if set(records_by_date) != set(sessions):
        raise ValueError(
            "bfi82u_success_date_set_mismatch:"
            f"missing={len(set(sessions) - set(records_by_date))}:"
            f"unexpected={len(set(records_by_date) - set(sessions))}"
        )
    for day, items in records_by_date.items():
        reports[day] = max(items, key=lambda item: str(item.get("captured_at_utc") or ""))
    if capture_report.get("session_first_date") != sessions[0] or capture_report.get("session_last_date") != sessions[-1]:
        raise ValueError("bfi82u_session_date_range_mismatch")
    schema_regime_counts: dict[str, int] = {}
    schema_fingerprint_counts: dict[str, int] = {}
    foreign_label_counts: dict[str, dict[str, int]] = {}
    for report in reports.values():
        regime = str(report["source_regime"])
        schema_regime_counts[regime] = schema_regime_counts.get(regime, 0) + 1
        foreign_label = str(report.get("foreign_label") or "")
        by_regime = foreign_label_counts.setdefault(regime, {})
        by_regime[foreign_label] = by_regime.get(foreign_label, 0) + 1
        schema_hash = str(report["schema_sha256"])
        schema_fingerprint_counts[schema_hash] = schema_fingerprint_counts.get(schema_hash, 0) + 1
    return reports, {
        "capture_report": capture_report,
        "raw_files": raw_files,
        "raw_file_hashes": [
            {"path": path.name, "bytes": path.stat().st_size, "sha256": f"sha256:{_sha256(path)}"}
            for path in raw_files
        ],
        "schema_regime_report_counts": schema_regime_counts,
        "foreign_label_report_counts": foreign_label_counts,
        "schema_fingerprint_report_counts": schema_fingerprint_counts,
        "source_report_count": len(reports),
        "duplicate_response_conflict_dates": conflicts,
    }


def _rolling_z_by_source(sessions: list[str], reports: dict[str, dict[str, Any]]) -> dict[tuple[str, str], int | None]:
    outputs: dict[tuple[str, str], int | None] = {}
    series = (
        ("foreign_legacy_net_amount_twd", "foreign_legacy"),
        ("foreign_ex_dealer_net_amount_twd", "foreign_split_ex_dealer"),
    )
    for measure, regime in series:
        history: list[int | None] = []
        for day in sessions:
            row = reports.get(day)
            value: int | None = None
            if row is not None and row.get("source_regime") == regime:
                raw_value = row.get(measure)
                if raw_value is not None:
                    value = int(raw_value)
            history.append(value)
            if len(history) < 20 or any(item is None for item in history[-20:]):
                outputs[(day, measure)] = None
                continue
            window = history[-20:]
            values = [Decimal(item) for item in window if item is not None]
            with localcontext() as context:
                context.prec = 60
                mean = sum(values, Decimal("0")) / Decimal(20)
                variance = sum(((item - mean) ** 2 for item in values), Decimal("0")) / Decimal(20)
                std = variance.sqrt()
                if std == 0:
                    outputs[(day, measure)] = None
                else:
                    z_milli = ((values[-1] - mean) / std * Decimal(1000)).quantize(
                        Decimal("1"), rounding=ROUND_HALF_EVEN
                    )
                    outputs[(day, measure)] = int(z_milli)
    return outputs


def _build_market_panel(
    *, sessions: list[str], decision_dates: set[str], reports: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    previous_by_decision = {sessions[index]: sessions[index - 1] for index in range(1, len(sessions))}
    z_by_source = _rolling_z_by_source(sessions, reports)
    panel: dict[str, dict[str, Any]] = {}
    status_counts: dict[str, int] = {}
    for decision_date in sorted(decision_dates):
        source_date = previous_by_decision.get(decision_date)
        if source_date is None:
            status = "no_prior_session"
            source: dict[str, Any] = {}
        else:
            source = reports.get(source_date, {})
            status = str(source.get("observation_status") or "previous_session_report_missing")
        row: dict[str, Any] = {
            "decision_date": _date_iso(decision_date),
            "source_report_date": _date_iso(source_date) if source_date else "",
            "available_session_date": _date_iso(decision_date) if source_date and source else "",
            "source_regime": str(source.get("source_regime") or ""),
            "observation_status": status,
            "foreign_label": str(source.get("foreign_label") or ""),
            "source_schema_sha256": str(source.get("schema_sha256") or ""),
        }
        for column in MARKET_AMOUNT_COLUMNS:
            source_key = column.removeprefix("market_").removesuffix("_lag1")
            raw_value = source.get(source_key) if source else None
            row[column] = raw_value
        legacy_source = z_by_source.get((source_date or "", "foreign_legacy_net_amount_twd"))
        split_source = z_by_source.get((source_date or "", "foreign_ex_dealer_net_amount_twd"))
        row[MARKET_Z_COLUMNS[0]] = legacy_source
        row[MARKET_Z_COLUMNS[1]] = split_source
        status_counts[status] = status_counts.get(status, 0) + 1
        panel[decision_date] = row
    return panel, {"observation_status_counts": status_counts, "decision_date_count": len(decision_dates)}


def _copy_package_files(base_dir: Path, staging_dir: Path) -> list[str]:
    staging_dir.mkdir(parents=True, exist_ok=False)
    copied: list[str] = []
    excluded = {
        "arena_dataset_colab_research.zip",
        "arena_dataset_colab_research.zip.sha256",
        "bundle_build_report.json",
    }
    for path in sorted(base_dir.iterdir()):
        if path.is_file() and path.name not in excluded:
            shutil.copy2(path, staging_dir / path.name)
            copied.append(path.name)
    return copied


def _write_market_sidecar(path: Path, decision_dates: set[str], panel: dict[str, dict[str, Any]]) -> int:
    count = 0
    with gzip.open(path, "wt", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=MARKET_METADATA_COLUMNS + MARKET_FEATURE_COLUMNS)
        writer.writeheader()
        for decision_date in sorted(decision_dates):
            writer.writerow(panel[decision_date])
            count += 1
    return count


def _bool(value: Any) -> bool:
    return str(value or "").strip().lower() in {"true", "1", "yes"}


def _augment_dataset(base_path: Path, output_path: Path, panel: dict[str, dict[str, Any]]) -> dict[str, Any]:
    candidate_counts = {name: 0 for name in MARKET_CANDIDATE_IDS}
    missing_cells = {name: 0 for name in MARKET_FEATURE_COLUMNS}
    status_counts: dict[str, int] = {}
    base_candidate_row_count = 0
    feature_sets = {
        MARKET_CANDIDATE_IDS[0]: "market_foreign_legacy_net_amount_20d_z_milli_lag1",
        MARKET_CANDIDATE_IDS[1]: "market_foreign_ex_dealer_net_amount_20d_z_milli_lag1",
    }
    with gzip.open(base_path, "rt", encoding="utf-8-sig", newline="") as input_stream:
        reader = csv.DictReader(input_stream)
        base_fields = list(reader.fieldnames or [])
        if not base_fields:
            raise ValueError("arena_dataset_header_missing")
        required = {
            "decision_date", "symbol",
            "forward_excess_return_total_return_bp",
        }
        if not required.issubset(base_fields):
            raise ValueError("arena_dataset_required_columns_missing")
        base_candidate_column = next(
            (name for name in BASE_MARKET_CANDIDATE_COLUMNS if name in base_fields),
            None,
        )
        if base_candidate_column is None:
            raise ValueError("arena_dataset_market_context_candidate_column_missing")
        if set(MARKET_FEATURE_COLUMNS + MARKET_CANDIDATE_IDS + MARKET_DATASET_METADATA_COLUMNS) & set(base_fields):
            raise ValueError("arena_dataset_already_has_bfi82u_columns")
        output_fields = base_fields + list(MARKET_FEATURE_COLUMNS) + list(MARKET_DATASET_METADATA_COLUMNS) + list(MARKET_CANDIDATE_IDS)
        with gzip.open(output_path, "wt", encoding="utf-8", newline="") as output_stream:
            writer = csv.DictWriter(output_stream, fieldnames=output_fields, extrasaction="ignore")
            writer.writeheader()
            sample_rows = 0
            seen: set[tuple[str, str]] = set()
            for source_row in reader:
                date_key = _to_key(source_row["decision_date"])
                symbol = str(source_row["symbol"]).strip()
                key = (date_key, symbol)
                if key in seen:
                    raise ValueError(f"duplicate_arena_decision_symbol:{date_key}:{symbol}")
                seen.add(key)
                market = panel.get(date_key)
                if market is None:
                    raise ValueError(f"bfi82u_market_panel_date_missing:{date_key}")
                row = dict(source_row)
                row.update({key: value for key, value in market.items() if key != "decision_date"})
                row["market_bfi82u_source_report_date_lag1"] = market["source_report_date"]
                row["market_bfi82u_available_session_date_lag1"] = market["available_session_date"]
                row["market_bfi82u_source_regime_lag1"] = market["source_regime"]
                row["market_bfi82u_observation_status_lag1"] = market["observation_status"]
                row["market_bfi82u_foreign_label_lag1"] = market["foreign_label"]
                row["market_bfi82u_source_schema_sha256_lag1"] = market["source_schema_sha256"]
                status = str(market["observation_status"])
                status_counts[status] = status_counts.get(status, 0) + 1
                for feature in MARKET_FEATURE_COLUMNS:
                    value = market.get(feature)
                    row[feature] = "" if value is None else str(value)
                    if value is None:
                        missing_cells[feature] += 1
                base_candidate = _bool(source_row[base_candidate_column])
                if base_candidate:
                    base_candidate_row_count += 1
                for candidate_column, feature in feature_sets.items():
                    eligible = base_candidate and market.get(feature) is not None
                    row[candidate_column] = eligible
                    if eligible:
                        candidate_counts[candidate_column] += 1
                writer.writerow(row)
                sample_rows += 1
    if base_candidate_row_count and not any(candidate_counts.values()):
        raise ValueError("bfi82u_candidate_rows_zero_for_nonempty_base_population")
    return {
        "sample_rows": sample_rows,
        "base_candidate_column": base_candidate_column,
        "base_candidate_row_count": base_candidate_row_count,
        "observation_status_counts_by_sample_row": status_counts,
        "missing_feature_cells": missing_cells,
        "candidate_row_counts": candidate_counts,
    }


def _write_manifest(
    manifest: dict[str, Any], *, capture_meta: dict[str, Any], panel_meta: dict[str, Any],
    augmentation: dict[str, Any], panel_rows: int,
) -> dict[str, Any]:
    updated = dict(manifest)
    updated["schema_version"] = "baldr-arena-historical-research.v4"
    updated["status"] = "research_candidate_with_stock_and_market_institutional_flow"
    updated["experiment_scope"] = "fixed_17_symbol_price_volume_taiex_revenue_stock_t86_and_market_bfi82u_candidates"
    descriptions = dict(updated.get("features") or {})
    for role in AMOUNT_ROLES:
        for measure in AMOUNT_MEASURES:
            column = f"market_{role}_{measure}_amount_twd_lag1"
            descriptions[column] = (
                f"TWSE BFI82U {role} {measure} amount in TWD, shifted one TWSE session; "
                "blank when the source did not report that category."
            )
    descriptions[MARKET_Z_COLUMNS[0]] = "20-session population z-score of market-wide legacy foreign net amount, computed through the prior TWSE session within the legacy schema regime and stored as integer milli-z."
    descriptions[MARKET_Z_COLUMNS[1]] = "20-session population z-score of market-wide foreign net amount excluding foreign dealers, computed through the prior TWSE session within the split schema regime and stored as integer milli-z."
    updated["features"] = descriptions
    feature_ids = list(updated.get("feature_ids") or [])
    updated["feature_ids"] = list(dict.fromkeys([*feature_ids, *MARKET_FEATURE_COLUMNS]))
    sets = dict(updated.get("feature_id_sets") or {})
    market_base = [
        "taiex_price_return20_bp",
        "taiex_realized_volatility20_bp",
        "market_breadth_60ma_bp",
    ]
    sets["w1_market_regime_foreign_legacy"] = market_base + [MARKET_Z_COLUMNS[0]]
    sets["w1_market_regime_foreign_split"] = market_base + [MARKET_Z_COLUMNS[1]]
    sets["price_volume_market_context_bfi82u_foreign_legacy_lag1"] = [
        *(sets.get("price_volume_market_context") or []),
        "market_foreign_legacy_net_amount_twd_lag1",
        MARKET_Z_COLUMNS[0],
    ]
    sets["price_volume_market_context_bfi82u_foreign_split_lag1"] = [
        *(sets.get("price_volume_market_context") or []),
        "market_foreign_ex_dealer_net_amount_twd_lag1",
        MARKET_Z_COLUMNS[1],
    ]
    updated["feature_id_sets"] = sets
    candidate_only = list(updated.get("candidate_selection_only_column_ids") or [])
    updated["candidate_selection_only_column_ids"] = list(dict.fromkeys([*candidate_only, *MARKET_CANDIDATE_IDS]))
    counts = dict(updated.get("counts") or {})
    counts.update({"bfi82u_market_feature_decision_dates": panel_rows, **augmentation["candidate_row_counts"]})
    updated["counts"] = counts
    missing = dict(updated.get("missing_feature_cells") or {})
    missing.update(augmentation["missing_feature_cells"])
    updated["missing_feature_cells"] = missing
    sources = dict(updated.get("data_sources") or {})
    capture_report = capture_meta["capture_report"]
    sources["twse_bfi82u_market_flow"] = {
        "endpoint": "https://www.twse.com.tw/rwd/zh/fund/BFI82U",
        "query": "dayDate=YYYYMMDD&type=day&response=json",
        "session_first_date": capture_report["session_first_date"],
        "session_last_date": capture_report["session_last_date"],
        "successful_session_count": capture_report["successful_session_count"],
        "values_unit": "TWD; source-reported market-level aggregate amounts",
        "feature_lag_sessions": 1,
        "source_publication_timestamp_captured": False,
        "http_response_body_bytes_persisted": False,
        "response_sha256_role": "capture-time SHA-256 of the source HTTP response bytes; original HTTP bytes are not persisted",
        "payload_sha256_role": "canonical hash recomputed from the persisted parsed JSON payload; missing values in older sample records are recomputed during packaging",
        "availability_policy": capture_report["availability_policy"],
        "raw_artifact_files": [item["path"] for item in capture_meta["raw_file_hashes"]],
        "raw_artifact_file_hashes": capture_meta["raw_file_hashes"],
        "normalized_market_artifact": "market_bfi82u_features.csv.gz",
        "normalized_market_rows": panel_rows,
        "schema_regime_report_counts": capture_meta["schema_regime_report_counts"],
        "foreign_label_report_counts": capture_meta["foreign_label_report_counts"],
        "schema_fingerprint_report_counts": capture_meta["schema_fingerprint_report_counts"],
        "capture_status": capture_report["status"],
        "duplicate_response_conflict_dates": capture_meta["duplicate_response_conflict_dates"],
    }
    updated["data_sources"] = sources
    domains = dict(updated.get("feature_domain_readiness") or {})
    domains["foreign_investor_market_flow"] = "official_twse_bfi82u_market_level_twd_amounts_captured_for_all_2014_to_2026_sessions; lagged_one_session; legacy_and_split_foreign_regimes_separate"
    domains["w1_hmm_market_regime_inputs"] = "daily_index_and_foreign_flow_candidates_available; market_breadth_remains_local_observed_raw_close_proxy; no_HMM_training_or_filtered_probability_run"
    updated["feature_domain_readiness"] = domains
    limitations = list(updated.get("limitations") or [])
    limitations = [
        item for item in limitations
        if "long-history foreign flows" not in item and "foreign flows" not in item
    ]
    limitations.extend([
        "BFI82U foreign amount fields are market-level TWD aggregates and must not be joined or summed with per-security T86 share counts.",
        "The legacy foreign category before 2017-12-18 and the foreign category excluding foreign dealers from 2017-12-18 are separate schema regimes; their raw amounts are not one continuous series.",
        "BFI82U exact publication timestamps are not present in the captured JSON. The one-session lag uses the prior session's final report so the after-close amount is available by the next 17:00 decision.",
        "The market regime W1 feature sets are prepared as daily date-level inputs; fit the regime model on one row per decision date, not repeated security rows.",
        "W1 market breadth still uses the existing locally observed-symbol raw-close 60MA proxy; it is not a fully adjusted complete-market breadth series.",
    ])
    updated["limitations"] = limitations
    updated["market_institutional_flow_quality"] = {
        "decision_date_rows": panel_rows,
        "base_candidate_column": augmentation["base_candidate_column"],
        "base_candidate_row_count": augmentation["base_candidate_row_count"],
        "observation_status_counts_by_date": panel_meta["observation_status_counts"],
        "missing_feature_cells_by_security_sample": augmentation["missing_feature_cells"],
        "candidate_row_counts": augmentation["candidate_row_counts"],
        "source_report_count": capture_meta["source_report_count"],
    }
    updated["artifact_sha256"] = dict(updated.get("artifact_sha256") or {})
    return updated


def build_bundle(base_dir: Path, capture_dir: Path, output_dir: Path) -> dict[str, Any]:
    base_dir = base_dir.resolve()
    capture_dir = capture_dir.resolve()
    destination = output_dir.resolve()
    if destination.exists():
        raise FileExistsError("output_exists_create_only")
    suffix = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    staging = destination.with_name(f".{destination.name}.staging-{suffix}")
    sessions = _read_sessions(base_dir / "taiex_price_index_daily.csv")
    base_manifest = json.loads((base_dir / "manifest.json").read_text(encoding="utf-8"))
    if base_manifest.get("status") != "research_candidate_with_lagged_institutional_flow":
        raise ValueError("base_package_missing_complete_t86_candidate_status")
    base_zip = base_dir / "arena_dataset_colab_research.zip"
    if not base_zip.is_file():
        raise FileNotFoundError("base_v8_zip_missing")
    with ZipFile(base_zip, "r") as archive:
        bad_member = archive.testzip()
        if bad_member:
            raise ValueError(f"base_v8_zip_corrupt_member:{bad_member}")
        t86_members = [item.filename for item in archive.infolist() if item.filename.startswith("t86_source/")]
        if not t86_members:
            raise ValueError("base_v8_zip_missing_t86_raw_sources")

    reports, capture_meta = _load_reports(capture_dir, sessions)
    decision_dates: set[str] = set()
    with gzip.open(base_dir / "arena_dataset.csv.gz", "rt", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            decision_dates.add(_to_key(row["decision_date"]))
    if not decision_dates.issubset(set(sessions)):
        raise ValueError(f"arena_decision_dates_outside_taiex_sessions:{len(decision_dates - set(sessions))}")
    panel, panel_meta = _build_market_panel(
        sessions=sessions, decision_dates=decision_dates, reports=reports,
    )
    if len(panel) != len(decision_dates):
        raise ValueError("bfi82u_market_panel_date_count_mismatch")

    _copy_package_files(base_dir, staging)
    bfi_sidecar = staging / "market_bfi82u_features.csv.gz"
    panel_rows = _write_market_sidecar(bfi_sidecar, decision_dates, panel)
    if panel_rows != len(decision_dates):
        raise ValueError("bfi82u_market_sidecar_row_count_mismatch")
    augmentation = _augment_dataset(
        base_dir / "arena_dataset.csv.gz", staging / "arena_dataset.csv.gz", panel,
    )
    if augmentation["sample_rows"] != int(base_manifest.get("counts", {}).get("sample_rows") or -1):
        raise ValueError("bfi82u_augmented_sample_row_count_mismatch")
    expected_base_candidate_rows = int(
        (base_manifest.get("counts") or {}).get(augmentation["base_candidate_column"]) or -1
    )
    if expected_base_candidate_rows < 0 or expected_base_candidate_rows != augmentation["base_candidate_row_count"]:
        raise ValueError(
            "bfi82u_base_candidate_count_mismatch:"
            f"manifest={expected_base_candidate_rows}:csv={augmentation['base_candidate_row_count']}"
        )
    candidate_list_path = staging / "research_candidate_sample_list.csv"
    with candidate_list_path.open("r", encoding="utf-8-sig", newline="") as stream:
        original_candidate_fields = list(csv.DictReader(stream).fieldnames or [])
    candidate_fields = list(dict.fromkeys([*original_candidate_fields, *MARKET_CANDIDATE_IDS]))
    candidate_list_temp = candidate_list_path.with_name(candidate_list_path.name + ".tmp")
    candidate_sample_rows = 0
    with gzip.open(staging / "arena_dataset.csv.gz", "rt", encoding="utf-8-sig", newline="") as data_stream:
        with candidate_list_temp.open("w", encoding="utf-8-sig", newline="") as candidate_stream:
            writer = csv.DictWriter(candidate_stream, fieldnames=candidate_fields, extrasaction="ignore")
            writer.writeheader()
            for row in csv.DictReader(data_stream):
                if not row.get("forward_excess_return_bp"):
                    continue
                writer.writerow(row)
                candidate_sample_rows += 1
    os.replace(candidate_list_temp, candidate_list_path)
    quality_path = staging / "quality_report.md"
    quality_text = quality_path.read_text(encoding="utf-8")
    quality_text += "\n\n## TWSE BFI82U 市場級法人金額候選 sidecar\n\n"
    quality_text += f"- 來源：`{capture_meta['capture_report']['endpoint']}`；完整來源日 `{sessions[0]}`–`{sessions[-1]}`，成功 `{len(reports):,}/{len(sessions):,}` 日。\n"
    quality_text += f"- 市場級決策日 sidecar：`{panel_rows:,}` 列；狀態：`{json.dumps(panel_meta['observation_status_counts'], ensure_ascii=False, sort_keys=True)}`。\n"
    quality_text += f"- 外資來源 schema：`{json.dumps(capture_meta['schema_regime_report_counts'], ensure_ascii=False, sort_keys=True)}`；兩套 regime 的 20 日 z-score 各自計算，沒有跨口徑串接。\n"
    quality_text += f"- 逐日外資標籤映射計數：`{json.dumps(capture_meta['foreign_label_report_counts'], ensure_ascii=False, sort_keys=True)}`；每個決策日對應的實際來源標籤另列於 `market_bfi82u_features.csv.gz`。\n"
    quality_text += f"- JSON 欄位 schema 指紋分佈：`{json.dumps(capture_meta['schema_fingerprint_report_counts'], ensure_ascii=False, sort_keys=True)}`。\n"
    quality_text += f"- 資料集候選列數：`{json.dumps(augmentation['candidate_row_counts'], ensure_ascii=False, sort_keys=True)}`。\n"
    quality_text += f"- 市場流向候選母體使用 v8 欄位 `{augmentation['base_candidate_column']}`，合格列 {augmentation['base_candidate_row_count']:,}；列級候選清單新增 BFI82U 標記 {candidate_sample_rows:,} 列。\n"
    quality_text += "- 金額單位為新台幣元；使用前一個 TWSE session 的報表，避開當日收盤後版本晚於 17:00 決策時點的問題。市場級 BFI82U 金額與個股級 T86 股數分開保存。封存的是解析後 JSON payload；原始 HTTP bytes 未保存，response SHA-256 是擷取當下收據。\n"
    quality_path.write_text(quality_text, encoding="utf-8", newline="\n")
    readme_path = staging / "README_COLAB_DATA.md"
    readme = readme_path.read_text(encoding="utf-8")
    readme += "\n\n## 市場級外資流向（BFI82U）\n\n"
    readme += "`market_bfi82u_features.csv.gz` 是每日一列的市場級候選特徵。外資 20 日買超 z-score 的原始金額序列在 2017-12-18 前後是不同口徑，manifest 以 `w1_market_regime_foreign_legacy` 和 `w1_market_regime_foreign_split` 提供兩個 W1 輸入組。HMM 請從這個日期級 sidecar 取一列一日；不要把它當成每檔股票各自不同的特徵。\n\n"
    readme += "BFI82U 金額單位為 TWD，T86 個股流向單位為股數，兩者不能相加或互相代換。當日報表使用上一個 TWSE 交易日版本。資料包保存解析後 JSON payload；HTTP 原始 bytes 未封存，response SHA-256 是擷取當下收據。\n"
    readme_path.write_text(readme, encoding="utf-8", newline="\n")
    capture_report = capture_meta["capture_report"]
    (staging / "bfi82u_collection_report.json").write_text(
        json.dumps(capture_report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n",
    )
    updated_manifest = _write_manifest(
        base_manifest, capture_meta=capture_meta, panel_meta=panel_meta,
        augmentation=augmentation, panel_rows=panel_rows,
    )
    hashes = {}
    for path in sorted(staging.iterdir()):
        if path.is_file() and path.name not in {
            "manifest.json", "arena_dataset_colab_research.zip",
            "arena_dataset_colab_research.zip.sha256", "bundle_build_report.json",
        }:
            hashes[path.name] = f"sha256:{_sha256(path)}"
    updated_manifest["artifact_sha256"] = hashes
    (staging / "manifest.json").write_text(
        json.dumps(updated_manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n",
    )
    archive_path = staging / "arena_dataset_colab_research.zip"
    with ZipFile(archive_path, "w", ZIP_STORED) as archive:
        for path in sorted(staging.iterdir()):
            if path.is_file() and path.name not in {
                "arena_dataset_colab_research.zip", "arena_dataset_colab_research.zip.sha256",
                "bundle_build_report.json",
            }:
                archive.write(path, arcname=path.name)
        with ZipFile(base_zip, "r") as prior_archive:
            for member in prior_archive.infolist():
                if member.filename.startswith("t86_source/"):
                    archive.writestr(member, prior_archive.read(member.filename))
        for path in sorted(capture_meta["raw_files"]):
            archive.write(path, arcname=f"bfi82u_source/{path.name}")
        state_path = capture_dir / "capture_state.json"
        if state_path.is_file():
            archive.write(state_path, arcname="bfi82u_source/capture_state.json")
    zip_hash = _sha256(archive_path)
    (staging / "arena_dataset_colab_research.zip.sha256").write_text(
        f"{zip_hash}  arena_dataset_colab_research.zip\n", encoding="ascii", newline="\n",
    )
    receipt = {
        "status": "research_candidate",
        "output_dir": str(destination),
        "sample_rows": augmentation["sample_rows"],
        "base_candidate_column": augmentation["base_candidate_column"],
        "base_candidate_rows": augmentation["base_candidate_row_count"],
        "candidate_sample_rows": candidate_sample_rows,
        "market_flow_decision_dates": panel_rows,
        "market_flow_observation_status_counts": panel_meta["observation_status_counts"],
        "market_flow_missing_feature_cells": augmentation["missing_feature_cells"],
        "market_flow_candidate_row_counts": augmentation["candidate_row_counts"],
        "bfi82u_source_reports": len(reports),
        "bfi82u_schema_regime_report_counts": capture_meta["schema_regime_report_counts"],
        "bfi82u_raw_files": capture_meta["raw_file_hashes"],
        "zip_sha256": zip_hash,
        "zip_bytes": archive_path.stat().st_size,
        "model_training_performed": False,
        "cloud_upload_performed": False,
        "receipt_packaging_policy": "bundle_build_report.json is written after ZIP finalization and is intentionally outside the archive.",
    }
    (staging / "bundle_build_report.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n",
    )
    staging.rename(destination)
    return receipt


def main() -> int:
    args = _parse_args()
    result = build_bundle(args.base_dir, args.capture_dir, args.output_dir)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
