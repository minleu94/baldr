"""Read and align pinned v8, Yahoo, and action/label-disposition v3 candidates."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from typing import Any
import zipfile


V8_SCHEMA = "baldr.arena.liquid150_open_recovered_candidate.v8"
SIDECAR_SCHEMA = "baldr.arena.cross_market_yahoo_feature_sidecar.v1"
ACTION_DISPOSITION_SCHEMA = "baldr.arena.liquid150_action_label_disposition.v3"
V8_ARCHIVE_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
SIDECAR_ARCHIVE_SHA256 = "21f9f03124d2d430c2eaaaf9d84bcabf8e5399ac821bcb1a530985525b52aca9"
ACTION_DISPOSITION_ARCHIVE_SHA256 = "f01962fd52cd4d0bd2eff64123486a84e5cca79a7191f1dec3a3862b49d23deb"
MATURE_LABEL_STATUS = "research_candidate_scoped_action_total_return_excess"
ACTION_DISPOSITION_MEMBER = "arena_liquid150_action_label_disposition.csv.gz"
TICKER_FEATURES = {
    "gspc": [
        "gspc_return_1_session_bp",
        "gspc_return_5_session_bp",
        "gspc_return_20_session_bp",
        "gspc_volatility_20_session_bp",
    ],
    "ixic": [
        "ixic_return_1_session_bp",
        "ixic_return_5_session_bp",
        "ixic_return_20_session_bp",
        "ixic_volatility_20_session_bp",
    ],
    "sox": [
        "sox_return_1_session_bp",
        "sox_return_5_session_bp",
        "sox_return_20_session_bp",
        "sox_volatility_20_session_bp",
    ],
    "dji": [
        "dji_return_1_session_bp",
        "dji_return_5_session_bp",
        "dji_return_20_session_bp",
        "dji_volatility_20_session_bp",
    ],
    "rut": [
        "rut_return_1_session_bp",
        "rut_return_5_session_bp",
        "rut_return_20_session_bp",
        "rut_volatility_20_session_bp",
    ],
}
GROUP_TICKERS = {
    "E0": [],
    "E1": ["gspc", "ixic"],
    "E2": ["gspc", "ixic", "sox"],
    "E3": ["gspc", "ixic", "sox", "dji", "rut"],
}
GROUP_ADDITIONS = {
    "E0": [],
    "E1": ["^GSPC", "^IXIC"],
    "E2": ["^SOX"],
    "E3": ["^DJI", "^RUT"],
}
IDENTITY_COLUMNS = [
    "sample_id",
    "symbol",
    "decision_date",
    "decision_at",
    "entry_date",
    "exit_date",
    "label_available_at",
    "label_status",
]
SOURCE_AUDIT_FIELDS = [
    "source_trade_date",
    "source_timestamp",
    "source_timezone",
    "source_timezone_basis",
    "source_id",
    "source_downloaded_at_utc",
    "source_record_sha256",
    "source_pit_eligibility",
    "source_available_at",
    "session_close_at",
    "age_calendar_days",
    "source_close",
    "feature_status",
]
ACTION_DISPOSITION_AUDIT_FIELDS = [
    "label_disposition",
    "exploratory_candidate_label_present",
    "source_coverage_completeness",
    "action_adjustment_applied",
    "action_adjustment_status",
    "raw_price_path_status",
    "raw_ohlc_complete_window",
    "external_twse_mature_parent_label_event_count",
    "no_captured_event_does_not_prove_no_action",
    "row_label_comparability_established",
    "tpex_resolution_event_count",
    "tpex_resolution_event_keys_json",
    "tpex_resolution_source_event_ids_json",
    "tpex_resolution_methods_json",
    "rights_unknown_group_count_after_tpex_resolution",
    "tpex_resolution_exact_group_match",
    "tpex_resolution_parent_target_match_status",
]


@dataclass(frozen=True)
class ArenaCrossMarketInputs:
    """E0-E3 feature-paired mature label candidates plus separate row audit; no training.

    `paired_e0_e3_eligible` in `sample_inventory` means feature-complete paired
    candidate coverage only. It is not corporate-action label qualification.
    """

    all_rows: Any
    full_e0: Any
    group_specific: dict[str, Any]
    paired: dict[str, Any]
    sample_inventory: Any
    source_audit: Any
    report: dict[str, Any]


def _file_sha256(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _bytes_sha256(payload: bytes) -> str:
    return sha256(payload).hexdigest()


def _read_json_member(archive: zipfile.ZipFile, member: str) -> dict[str, Any]:
    try:
        value = json.loads(archive.read(member).decode("utf-8-sig"))
    except KeyError as exc:
        raise ValueError(f"package_member_missing:{member}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"package_manifest_not_object:{member}")
    return value


def _verify_archive(path: Path, expected_sha256: str) -> zipfile.ZipFile:
    actual = _file_sha256(path)
    if actual != expected_sha256:
        raise ValueError(f"archive_sha256_mismatch:{path.name}:{actual}")
    archive = zipfile.ZipFile(path, "r")
    damaged = archive.testzip()
    if damaged is not None:
        archive.close()
        raise ValueError(f"archive_crc_failure:{path.name}:{damaged}")
    names = archive.namelist()
    if len(names) != len(set(names)):
        archive.close()
        raise ValueError(f"archive_duplicate_members:{path.name}")
    return archive


def _expected_groups(core_features: list[str]) -> dict[str, list[str]]:
    return {
        group: [
            *core_features,
            *(feature for ticker in tickers for feature in TICKER_FEATURES[ticker]),
        ]
        for group, tickers in GROUP_TICKERS.items()
    }


def _ordered_sample_hash(values: Any) -> str:
    digest = sha256()
    for value in values:
        digest.update(str(value).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def load_cross_market_inputs(
    v8_zip: str | Path,
    sidecar_zip: str | Path,
    disposition_zip: str | Path,
    *,
    materialize_comparison_frames: bool = True,
) -> ArenaCrossMarketInputs:
    """載入 v8、Yahoo 特徵及標籤裁決旁表，回傳 E0-E3 配對候選資料。

    此入口驗封包、做 decision_date join、選出 E0-E3 特徵欄，並另外保留
    全部樣本的標籤／公司行動納入稽核及 Yahoo 列級來源追溯；
    `paired_e0_e3_eligible` 僅代表成熟候選標籤及 E0-E3 特徵完整，不能當作
    標籤可比性資格。資料目前所有 `row_label_comparability_established` 均為 false。
    不補值、不標準化、不切 fold、不訓練，也不宣告 Yahoo 時間為 PIT。
    設 `materialize_comparison_frames=False` 時，只驗算覆蓋與 sample_id hash，
    `full_e0` 為 None，`group_specific` 與 `paired` 為空 dict。
    """
    try:
        import pandas as pd
    except ImportError as exc:
        raise RuntimeError("pandas_required_for_cross_market_loader") from exc

    v8_path = Path(v8_zip).expanduser().resolve()
    sidecar_path = Path(sidecar_zip).expanduser().resolve()
    disposition_path = Path(disposition_zip).expanduser().resolve()
    with _verify_archive(v8_path, V8_ARCHIVE_SHA256) as v8_archive:
        v8_manifest = _read_json_member(v8_archive, "manifest.json")
        if v8_manifest.get("schema_version") != V8_SCHEMA:
            raise ValueError("unexpected_v8_schema")
        compact_name = "arena_liquid150_dataset.csv.gz"
        compact_bytes = v8_archive.read(compact_name)
        expected_compact_hash = v8_manifest["artifacts"][compact_name]["sha256"]
        if _bytes_sha256(compact_bytes) != expected_compact_hash:
            raise ValueError("v8_compact_matrix_member_hash_mismatch")

    with _verify_archive(sidecar_path, SIDECAR_ARCHIVE_SHA256) as sidecar_archive:
        sidecar_manifest = _read_json_member(sidecar_archive, "manifest.json")
        sample_report = _read_json_member(sidecar_archive, "common_sample_report.json")
        if sidecar_manifest.get("schema_version") != SIDECAR_SCHEMA:
            raise ValueError("unexpected_sidecar_schema")
        if sidecar_manifest.get("status") != "complete_local_exploratory_candidate_not_pit":
            raise ValueError("sidecar_not_local_exploratory_candidate")
        if sidecar_manifest.get("qualification", {}).get("pit_qualified") is not False:
            raise ValueError("sidecar_pit_status_missing_or_unexpected")
        parent = sidecar_manifest.get("parent_taiwan_dataset", {})
        if parent.get("schema_version") != V8_SCHEMA or parent.get("archive_sha256") != V8_ARCHIVE_SHA256:
            raise ValueError("sidecar_parent_v8_identity_mismatch")
        sidecar_name = "yahoo_index_features_by_decision_date.csv.gz"
        sidecar_bytes = sidecar_archive.read(sidecar_name)
        if _bytes_sha256(sidecar_bytes) != sidecar_manifest["artifact_hashes"][sidecar_name]:
            raise ValueError("sidecar_member_hash_mismatch")

    core_features = list(v8_manifest["feature_id_sets"]["core_price_volume_market_context"])
    if core_features != sidecar_manifest["feature_groups"]["E0"]["features"]:
        raise ValueError("E0_feature_allowlist_mismatch")
    expected_features = _expected_groups(core_features)
    for group in GROUP_TICKERS:
        actual_tickers = sidecar_manifest["feature_groups"].get(group, {}).get("adds_tickers", [])
        if actual_tickers != GROUP_ADDITIONS[group]:
            raise ValueError(f"feature_group_ticker_mismatch:{group}")
        if len(expected_features[group]) != len(set(expected_features[group])):
            raise ValueError(f"invalid_feature_group_definition:{group}")

    sidecar_dtypes = {"decision_date": "string"}
    for ticker, features in TICKER_FEATURES.items():
        for field in SOURCE_AUDIT_FIELDS:
            if field == "age_calendar_days":
                sidecar_dtypes[f"{ticker}_{field}"] = "Int64"
            else:
                sidecar_dtypes[f"{ticker}_{field}"] = "string"
        sidecar_dtypes.update({feature: "Int64" for feature in features})
    sidecar = pd.read_csv(
        BytesIO(sidecar_bytes),
        compression="gzip",
        dtype=sidecar_dtypes,
    )
    if len(sidecar) != int(sidecar_manifest["row_count"]):
        raise ValueError("sidecar_row_count_mismatch")
    if sidecar["decision_date"].isna().any() or sidecar["decision_date"].duplicated().any():
        raise ValueError("sidecar_decision_date_not_unique")
    if not sidecar["asof_method"].eq(
        "latest_source_trade_date_strictly_before_taiwan_decision_date"
    ).all():
        raise ValueError("unexpected_sidecar_asof_method")
    for ticker in TICKER_FEATURES:
        if not sidecar[f"{ticker}_source_pit_eligibility"].eq("ineligible").all():
            raise ValueError(f"yahoo_source_pit_flag_changed:{ticker}")
        if not sidecar[f"{ticker}_source_trade_date"].lt(sidecar["decision_date"]).all():
            raise ValueError(f"yahoo_source_date_not_strictly_prior:{ticker}")

    source_audit_columns = ["decision_date", "asof_method"] + [
        f"{ticker}_{field}"
        for ticker in TICKER_FEATURES
        for field in SOURCE_AUDIT_FIELDS
    ]
    if not set(source_audit_columns).issubset(sidecar.columns):
        raise ValueError("sidecar_source_audit_schema_incomplete")
    source_audit = sidecar[source_audit_columns].copy().reset_index(drop=True)

    compact = pd.read_csv(
        BytesIO(compact_bytes),
        compression="gzip",
        dtype={
            "sample_id": "string",
            "symbol": "string",
            "decision_date": "string",
            "decision_at": "string",
            "entry_date": "string",
            "exit_date": "string",
            "label_available_at": "string",
            "label_status": "string",
            v8_manifest["primary_target"]["field"]: "Int64",
        },
    )
    if len(compact) != int(v8_manifest["artifacts"][compact_name]["row_count"]):
        raise ValueError("v8_compact_matrix_row_count_mismatch")
    if compact["sample_id"].isna().any() or compact["sample_id"].duplicated().any():
        raise ValueError("v8_sample_id_not_unique")

    with _verify_archive(disposition_path, ACTION_DISPOSITION_ARCHIVE_SHA256) as disposition_archive:
        disposition_manifest = _read_json_member(disposition_archive, "manifest.json")
        if disposition_manifest.get("schema_version") != ACTION_DISPOSITION_SCHEMA:
            raise ValueError("unexpected_action_disposition_schema")
        if disposition_manifest.get("status") != "complete_research_candidate_not_label_recalculation":
            raise ValueError("action_disposition_status_missing_or_unexpected")
        if disposition_manifest.get("parent_v8", {}).get("archive_sha256") != V8_ARCHIVE_SHA256:
            raise ValueError("action_disposition_parent_v8_identity_mismatch")
        qualification = disposition_manifest.get("qualification", {})
        if any(
            qualification.get(field) is not False
            for field in (
                "source_action_coverage_complete",
                "label_comparability_gate_passed",
                "row_label_comparability_established",
                "p1_portfolio_performance_eligible",
                "net_return_computable",
            )
        ):
            raise ValueError("action_disposition_qualification_guard_changed")
        disposition_bytes = disposition_archive.read(ACTION_DISPOSITION_MEMBER)
        expected_disposition_hash = disposition_manifest["artifacts"][ACTION_DISPOSITION_MEMBER]["sha256"]
        if _bytes_sha256(disposition_bytes) != expected_disposition_hash:
            raise ValueError("action_disposition_member_hash_mismatch")

    disposition_dtypes = {
        "sample_id": "string",
        "symbol": "string",
        "decision_date": "string",
        "decision_at": "string",
        "entry_date": "string",
        "exit_date": "string",
        "label_available_at": "string",
        "label_status": "string",
        "target_candidate_value_bp": "Int64",
        **{field: "string" for field in ACTION_DISPOSITION_AUDIT_FIELDS},
    }
    disposition_columns = [
        "sample_id",
        "symbol",
        "decision_date",
        "decision_at",
        "entry_date",
        "exit_date",
        "label_available_at",
        "label_status",
        "target_candidate_value_bp",
        *ACTION_DISPOSITION_AUDIT_FIELDS,
    ]
    disposition = pd.read_csv(
        BytesIO(disposition_bytes),
        compression="gzip",
        dtype=disposition_dtypes,
        usecols=disposition_columns,
    )
    expected_disposition_rows = int(disposition_manifest["artifacts"][ACTION_DISPOSITION_MEMBER]["row_count"])
    if len(disposition) != expected_disposition_rows or len(disposition) != len(compact):
        raise ValueError("action_disposition_row_count_mismatch")
    if disposition["sample_id"].isna().any() or disposition["sample_id"].duplicated().any():
        raise ValueError("action_disposition_sample_id_not_unique")
    if not disposition["sample_id"].reset_index(drop=True).equals(
        compact["sample_id"].reset_index(drop=True)
    ):
        raise ValueError("action_disposition_sample_order_mismatch")
    for field in IDENTITY_COLUMNS[1:]:
        left = disposition[field].astype("string").fillna("")
        right = compact[field].astype("string").fillna("")
        if not left.equals(right):
            raise ValueError(f"action_disposition_identity_mismatch:{field}")
    if not disposition["target_candidate_value_bp"].equals(
        compact[v8_manifest["primary_target"]["field"]].astype("Int64")
    ):
        raise ValueError("action_disposition_target_copy_mismatch")
    if not disposition["row_label_comparability_established"].eq("false").all():
        raise ValueError("row_label_comparability_guard_changed")
    disposition_audit = disposition[["sample_id", *ACTION_DISPOSITION_AUDIT_FIELDS]].copy()

    available_sidecar_columns = set(sidecar.columns)
    all_yahoo_features = [feature for ticker in TICKER_FEATURES for feature in TICKER_FEATURES[ticker]]
    if not set(all_yahoo_features).issubset(available_sidecar_columns):
        raise ValueError("sidecar_feature_schema_incomplete")
    joined = compact.merge(
        sidecar[["decision_date", *all_yahoo_features]],
        on="decision_date",
        how="left",
        validate="many_to_one",
        sort=False,
        indicator=True,
    )
    if len(joined) != len(compact) or not joined["_merge"].eq("both").all():
        raise ValueError("v8_to_sidecar_date_join_incomplete")
    joined = joined.drop(columns=["_merge"])

    target = v8_manifest["primary_target"]["field"]
    mature_status = joined["label_status"].eq(MATURE_LABEL_STATUS)
    target_present = joined[target].notna()
    mature = mature_status & target_present
    base_complete = mature & joined[core_features].notna().all(axis=1)
    group_masks: dict[str, Any] = {}
    for group, features in expected_features.items():
        group_masks[group] = base_complete & joined[features].notna().all(axis=1)
    common_mask = group_masks["E3"]
    report_specific = sample_report["group_specific_coverage"]
    report_paired = sample_report["paired_comparison_sample"]

    sample_inventory = joined[[*IDENTITY_COLUMNS, target]].copy()
    sample_inventory["mature_candidate_status"] = mature_status
    sample_inventory["target_value_present"] = target_present
    sample_inventory["mature_candidate_target_present"] = mature
    sample_inventory["core_features_complete"] = joined[core_features].notna().all(axis=1)
    sample_inventory["e0_e3_features_complete"] = joined[expected_features["E3"]].notna().all(axis=1)
    sample_inventory["paired_e0_e3_eligible"] = common_mask

    eligibility_reason = pd.Series(
        "label_status_not_mature_candidate", index=joined.index, dtype="string"
    )
    eligibility_reason.loc[mature_status & ~target_present] = "mature_candidate_target_missing"
    eligibility_reason.loc[mature & ~sample_inventory["core_features_complete"]] = (
        "mature_candidate_core_feature_missing"
    )
    eligibility_reason.loc[base_complete & ~sample_inventory["e0_e3_features_complete"]] = (
        "mature_candidate_e0_e3_feature_missing"
    )
    eligibility_reason.loc[common_mask] = "eligible_for_e0_e3_paired_candidate"
    sample_inventory["paired_eligibility_reason"] = eligibility_reason

    label_available_at = pd.to_datetime(joined["label_available_at"], errors="coerce", utc=True)
    expected_maturity = pd.to_datetime(
        joined["exit_date"].astype("string") + "T09:05:00+08:00",
        errors="coerce",
        utc=True,
    )
    label_available_late = label_available_at.gt(expected_maturity).fillna(False)
    sample_inventory["label_available_after_exit_plus_0905"] = label_available_late
    sample_inventory = sample_inventory.merge(
        disposition_audit,
        on="sample_id",
        how="left",
        validate="one_to_one",
        sort=False,
        indicator=True,
    )
    if len(sample_inventory) != len(compact) or not sample_inventory["_merge"].eq("both").all():
        raise ValueError("action_disposition_sample_join_incomplete")
    if not sample_inventory["sample_id"].reset_index(drop=True).equals(
        compact["sample_id"].reset_index(drop=True)
    ):
        raise ValueError("action_disposition_sample_join_order_changed")
    sample_inventory = sample_inventory.drop(columns=["_merge"])

    def _counts(series: Any, *, missing_name: str = "<missing>") -> dict[str, int]:
        values = series.astype("string").fillna(missing_name).value_counts(dropna=False)
        return {str(key): int(value) for key, value in values.items()}

    yahoo_source_audit_by_ticker: dict[str, dict[str, Any]] = {}
    for ticker in TICKER_FEATURES:
        age = pd.to_numeric(sidecar[f"{ticker}_age_calendar_days"], errors="coerce")
        yahoo_source_audit_by_ticker[ticker] = {
            "decision_date_rows": len(sidecar),
            "unique_source_trade_dates": int(sidecar[f"{ticker}_source_trade_date"].nunique()),
            "source_timestamp_missing_rows": int(sidecar[f"{ticker}_source_timestamp"].isna().sum()),
            "source_row_hash_missing_rows": int(sidecar[f"{ticker}_source_record_sha256"].isna().sum()),
            "source_available_at_unknown_rows": int(sidecar[f"{ticker}_source_available_at"].isna().sum()),
            "session_close_at_unknown_rows": int(sidecar[f"{ticker}_session_close_at"].isna().sum()),
            "pit_eligibility_counts": _counts(sidecar[f"{ticker}_source_pit_eligibility"]),
            "feature_status_counts": _counts(sidecar[f"{ticker}_feature_status"]),
            "age_calendar_days": {
                "min": int(age.min()) if age.notna().any() else None,
                "max": int(age.max()) if age.notna().any() else None,
                "missing_rows": int(age.isna().sum()),
            },
        }

    def make_frame(mask: Any, group: str) -> Any:
        features = expected_features[group]
        columns = [*IDENTITY_COLUMNS, target, *features]
        return joined.loc[mask, columns].copy().reset_index(drop=True)

    all_yahoo_features = [feature for ticker in TICKER_FEATURES for feature in TICKER_FEATURES[ticker]]
    all_rows = joined[[*IDENTITY_COLUMNS, target, *core_features, *all_yahoo_features]].copy()

    full_e0_rows = int(group_masks["E0"].sum())
    if full_e0_rows != int(report_specific["E0"]["mature_rows"]):
        raise ValueError("full_e0_coverage_report_mismatch")
    group_specific_rows: dict[str, int] = {}
    paired_common_rows: dict[str, int] = {}
    common_hash = _ordered_sample_hash(joined.loc[common_mask, "sample_id"])
    for group in expected_features:
        mask = group_masks[group]
        expected_count = int(report_specific[group]["mature_rows"])
        actual_count = int(mask.sum())
        group_specific_rows[group] = actual_count
        if actual_count != expected_count:
            raise ValueError(f"group_specific_coverage_report_mismatch:{group}")
        if _ordered_sample_hash(joined.loc[mask, "sample_id"]) != report_specific[group]["sample_id_sha256_in_matrix_order"]:
            raise ValueError(f"group_specific_sample_hash_report_mismatch:{group}")
        paired_entry = report_paired[group]
        paired_count = int(common_mask.sum())
        paired_common_rows[group] = paired_count
        if paired_count != int(paired_entry["mature_rows"]):
            raise ValueError(f"paired_coverage_report_mismatch:{group}")
        if joined.loc[common_mask, expected_features[group]].isna().any().any():
            raise ValueError(f"paired_features_have_missing_values:{group}")
        if common_hash != paired_entry["sample_id_sha256_in_matrix_order"]:
            raise ValueError(f"paired_sample_hash_report_mismatch:{group}")
    if _ordered_sample_hash(joined.loc[group_masks["E0"], "sample_id"]) != report_specific["E0"]["sample_id_sha256_in_matrix_order"]:
        raise ValueError("full_e0_sample_hash_report_mismatch")

    if materialize_comparison_frames:
        full_e0 = make_frame(group_masks["E0"], "E0")
        group_specific = {group: make_frame(mask, group) for group, mask in group_masks.items()}
        paired = {group: make_frame(common_mask, group) for group in expected_features}
    else:
        full_e0 = None
        group_specific = {}
        paired = {}

    report = {
        "status": "passed_readonly_cross_market_input_load",
        "v8_schema_version": V8_SCHEMA,
        "sidecar_schema_version": SIDECAR_SCHEMA,
        "action_disposition_schema_version": ACTION_DISPOSITION_SCHEMA,
        "v8_archive_sha256": V8_ARCHIVE_SHA256,
        "sidecar_archive_sha256": SIDECAR_ARCHIVE_SHA256,
        "action_disposition_archive_sha256": ACTION_DISPOSITION_ARCHIVE_SHA256,
        "v8_rows": len(compact),
        "sidecar_decision_dates": len(sidecar),
        "mature_target_field": target,
        "mature_label_rows": int(mature.sum()),
        "sample_inventory_rows": len(sample_inventory),
        "all_sample_feature_rows": len(all_rows),
        "label_status_counts": _counts(joined["label_status"]),
        "label_disposition_counts_all_rows": _counts(sample_inventory["label_disposition"]),
        "label_disposition_counts_candidate_target_rows": _counts(
            sample_inventory.loc[mature, "label_disposition"]
        ),
        "row_label_comparability_established_rows": int(
            sample_inventory["row_label_comparability_established"].eq("true").sum()
        ),
        "paired_eligibility_reason_counts": _counts(sample_inventory["paired_eligibility_reason"]),
        "mature_candidate_target_missing_rows": int((mature_status & ~target_present).sum()),
        "label_available_at_missing_rows": int(joined["label_available_at"].isna().sum()),
        "mature_label_available_after_exit_plus_0905_rows": int(
            (mature & label_available_late).sum()
        ),
        "full_e0_rows": full_e0_rows,
        "group_specific_rows": group_specific_rows,
        "paired_common_rows": paired_common_rows,
        "paired_common_sample_id_sha256": common_hash,
        "comparison_frames_materialized": materialize_comparison_frames,
        "model_feature_columns_by_group": expected_features,
        "all_model_feature_columns": [*core_features, *all_yahoo_features],
        "source_audit_rows": len(source_audit),
        "yahoo_source_audit_by_ticker": yahoo_source_audit_by_ticker,
        "development_only_2025_rows": int(
            joined.loc[common_mask, "decision_date"].str.startswith("2025-").sum()
        ),
        "0050_paired_mature_rows": int(joined.loc[common_mask, "symbol"].eq("0050").sum()),
        "lane": "R_exploratory_date_aligned_not_pit",
        "training_performed": False,
        "formal_database_written": False,
    }
    return ArenaCrossMarketInputs(
        all_rows=all_rows.reset_index(drop=True),
        full_e0=full_e0,
        group_specific=group_specific,
        paired=paired,
        sample_inventory=sample_inventory.reset_index(drop=True),
        source_audit=source_audit,
        report=report,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="唯讀核對並載入 Baldr 跨市場 E0-E3 資料。")
    parser.add_argument("--v8-zip", required=True, type=Path)
    parser.add_argument("--sidecar-zip", required=True, type=Path)
    parser.add_argument("--disposition-zip", required=True, type=Path)
    args = parser.parse_args()
    prepared = load_cross_market_inputs(args.v8_zip, args.sidecar_zip, args.disposition_zip)
    print(json.dumps(prepared.report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
