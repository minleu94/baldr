"""E0–E3 跨市場真實資料包 v5 載入與完整性驗證器 (`cross_market_v5_loader.py`).

本模組負責讀取與驗證固定輸入包：
`arena_cross_market_e0_e3_input_bundle_v5.zip`
預期 SHA-256：`69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74`

核心保證：
1. 驗證外部 ZIP SHA-256、ZIP CRC、`manifest.json` schema (`baldr.arena.cross_market_experiment_input.v5`)、
   全部 10 個壓縮成員之 byte 數與 SHA-256。
2. 嚴格以 `sample_id` 唯一性與列序對齊驗證 `model_matrix`、`state_and_missingness_mask` 及 `sample_audit`；
   確認 `sample_id_sha256` 與 `feature_allowlist_sha256` 完全一致。
3. 僅允許 30 個 allowlist 模型特徵進入 E0–E3 特徵矩陣；標籤、時間、識別與 audit 欄位絕不混入模型特徵。
4. 嚴格維持四態分離：
   - `feature_candidate_present_rows` (453,450)
   - `scoped_label_candidate_present_rows` (445,867)
   - `unresolved_sample_rows` (7,583；禁止補 0 或視為合格標籤)
   - `formal_label_eligible_rows` (0)
5. 完整保留並顯式揭露已知較晚成熟時間戳例外：
   `observed-4763-2025-06-16` (`exit_date = 2025-07-15`, `label_available_at = 2025-07-15T23:59:59+08:00`)，
   絕不竄改為 `09:05:00+08:00`，亦不宣稱整包時間戳完全一致。
6. 任何雜湊、結構、欄位或計數不符時立即拋出 `ValueError`（fail-closed），絕不靜默切換為合成資料。
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

EXPECTED_BUNDLE_V5_SCHEMA = "baldr.arena.cross_market_experiment_input.v5"
EXPECTED_BUNDLE_V5_SHA256 = "69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74"
EXPECTED_FEATURE_NAMES_SHA256 = "932da7bc7ad4b008eb0e5128386e135e7e64d6f776c4b7934d4dde7419a48518"
EXPECTED_FEATURE_ALLOWLIST_SHA256 = "f1ae5eb578ccee63091f70e68b26d28bd10f585cdc819ae28fb955df480c7feb"
EXPECTED_SAMPLE_ID_SHA256 = "fd52a819ec174f2d2e9c4c7f7e0cccf09fed7d94587811f428330082a13be404"

EXPECTED_TOTAL_ROWS = 453_450
EXPECTED_SCOPED_CANDIDATE_ROWS = 445_867
EXPECTED_UNRESOLVED_ROWS = 7_583
EXPECTED_FORMAL_ELIGIBLE_ROWS = 0
EXPECTED_UNIQUE_DECISION_DATES = 3_023
EXPECTED_UNIQUE_SYMBOLS = 1_126

KNOWN_LATE_MATURITY_SAMPLE_ID = "observed-4763-2025-06-16"
KNOWN_LATE_MATURITY_EXIT_DATE = "2025-07-15"
KNOWN_LATE_MATURITY_AVAILABLE_AT = "2025-07-15T23:59:59+08:00"

E0_FEATURES: tuple[str, ...] = (
    "momentum20_adjusted_close_bp",
    "volatility20_adjusted_close_bp",
    "volume_change20_bp",
    "turnover_amount_change20_bp",
    "market_breadth_60ma_bp",
    "taiex_price_return20_bp",
    "taiex_realized_volatility20_bp",
    "taiex_price_return60_bp",
    "volume_average20_shares",
    "turnover_amount_average20_twd",
)

US_GSPC_IXIC_FEATURES: tuple[str, ...] = (
    "gspc_return_1_session_bp",
    "gspc_return_5_session_bp",
    "gspc_return_20_session_bp",
    "gspc_volatility_20_session_bp",
    "ixic_return_1_session_bp",
    "ixic_return_5_session_bp",
    "ixic_return_20_session_bp",
    "ixic_volatility_20_session_bp",
)

US_SOX_FEATURES: tuple[str, ...] = (
    "sox_return_1_session_bp",
    "sox_return_5_session_bp",
    "sox_return_20_session_bp",
    "sox_volatility_20_session_bp",
)

US_DJI_RUT_FEATURES: tuple[str, ...] = (
    "dji_return_1_session_bp",
    "dji_return_5_session_bp",
    "dji_return_20_session_bp",
    "dji_volatility_20_session_bp",
    "rut_return_1_session_bp",
    "rut_return_5_session_bp",
    "rut_return_20_session_bp",
    "rut_volatility_20_session_bp",
)

E1_FEATURES: tuple[str, ...] = E0_FEATURES + US_GSPC_IXIC_FEATURES
E2_FEATURES: tuple[str, ...] = E1_FEATURES + US_SOX_FEATURES
E3_FEATURES: tuple[str, ...] = E2_FEATURES + US_DJI_RUT_FEATURES

EXPERIMENT_GROUP_FEATURES: dict[str, tuple[str, ...]] = {
    "E0": E0_FEATURES,
    "E1": E1_FEATURES,
    "E2": E2_FEATURES,
    "E3": E3_FEATURES,
}

MODEL_MATRIX_NON_FEATURE_COLUMNS: tuple[str, ...] = (
    "sample_id",
    "symbol",
    "decision_date",
    "decision_at",
    "entry_date",
    "exit_date",
    "label_available_at",
    "label_status",
    "forward_excess_return_total_return_bp",
)

FORBIDDEN_FEATURE_COLUMN_NAMES: frozenset[str] = frozenset(
    {
        *MODEL_MATRIX_NON_FEATURE_COLUMNS,
        "parent_target_value_bp",
        "target_revision_status",
        "v6_sidecar_joined",
        "v6_sidecar_origin",
        "v6_sidecar_bucket",
        "scoped_label_origin",
        "unresolved_sample",
        "unresolved_category",
        "unresolved_blocker_detail",
        "target_missing",
        "paired_e0_e3_label_eligible",
        "historical_pit_qualified",
        "global_source_action_coverage_complete",
        "label_comparability_gate_passed",
    }
)


def compute_file_sha256(path: str | Path) -> str:
    """計算檔案之 SHA-256 十六進位摘要。"""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_aware_iso_timestamp(value: str, *, field_name: str = "timestamp") -> datetime:
    """解析具時區之 ISO-8601 時間戳，若無時區則拋出例外。"""
    if not value or not value.strip():
        raise ValueError(f"{field_name} 不得為空字串。")
    parsed = datetime.fromisoformat(value.strip())
    if parsed.tzinfo is None or parsed.tzinfo.utcoffset(parsed) is None:
        raise ValueError(f"{field_name} 必須包含明確時區資訊：{value!r}")
    return parsed


@dataclass(frozen=True)
class LateMaturityExceptionRecord:
    """記錄已知晚於同日 09:05:00+08:00 才成熟的樣本例外。"""

    sample_id: str
    symbol: str
    decision_date: str
    decision_at: str
    entry_date: str
    exit_date: str
    label_available_at: str
    target_bp: int


@dataclass(frozen=True)
class CrossMarketV5BundleSummary:
    """v5 真實輸入包之完整性與四態審計摘要。"""

    bundle_path: str
    bundle_size_bytes: int
    bundle_sha256: str
    schema_version: str
    lane: str
    total_rows: int
    unique_sample_ids: int
    sample_id_sha256: str
    unique_decision_dates: int
    decision_date_min: str
    decision_date_max: str
    scoped_candidate_decision_dates: int
    scoped_candidate_date_min: str
    scoped_candidate_date_max: str
    unique_symbols: int
    feature_allowlist_sha256: str
    feature_counts_by_group: Mapping[str, int]
    feature_missing_cells: int
    contains_audit_only_fields: bool
    feature_candidate_present_rows: int
    scoped_label_candidate_present_rows: int
    unresolved_sample_rows: int
    formal_label_eligible_rows: int
    unresolved_by_category: Mapping[str, int]
    unresolved_by_blocker_detail: Mapping[str, int]
    scoped_label_origin_counts: Mapping[str, int]
    label_available_at_time_suffix_counts: Mapping[str, int]
    late_maturity_exceptions: tuple[LateMaturityExceptionRecord, ...]
    etf_0050_total_rows: int
    etf_0050_scoped_rows: int
    qualification: Mapping[str, Any]
    verified_member_hashes: Mapping[str, Mapping[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "bundle_path": self.bundle_path,
            "bundle_size_bytes": self.bundle_size_bytes,
            "bundle_sha256": self.bundle_sha256,
            "schema_version": self.schema_version,
            "lane": self.lane,
            "total_rows": self.total_rows,
            "unique_sample_ids": self.unique_sample_ids,
            "sample_id_sha256": self.sample_id_sha256,
            "unique_decision_dates": self.unique_decision_dates,
            "decision_date_min": self.decision_date_min,
            "decision_date_max": self.decision_date_max,
            "scoped_candidate_decision_dates": self.scoped_candidate_decision_dates,
            "scoped_candidate_date_min": self.scoped_candidate_date_min,
            "scoped_candidate_date_max": self.scoped_candidate_date_max,
            "unique_symbols": self.unique_symbols,
            "feature_allowlist_sha256": self.feature_allowlist_sha256,
            "feature_counts_by_group": dict(self.feature_counts_by_group),
            "feature_missing_cells": self.feature_missing_cells,
            "contains_audit_only_fields": self.contains_audit_only_fields,
            "four_state_counts": {
                "feature_candidate_present_rows": self.feature_candidate_present_rows,
                "scoped_label_candidate_present_rows": self.scoped_label_candidate_present_rows,
                "unresolved_sample_rows": self.unresolved_sample_rows,
                "formal_label_eligible_rows": self.formal_label_eligible_rows,
            },
            "unresolved_by_category": dict(self.unresolved_by_category),
            "unresolved_by_blocker_detail": dict(self.unresolved_by_blocker_detail),
            "scoped_label_origin_counts": dict(self.scoped_label_origin_counts),
            "label_available_at_time_suffix_counts": dict(self.label_available_at_time_suffix_counts),
            "late_maturity_exceptions": [
                {
                    "sample_id": item.sample_id,
                    "symbol": item.symbol,
                    "decision_date": item.decision_date,
                    "decision_at": item.decision_at,
                    "entry_date": item.entry_date,
                    "exit_date": item.exit_date,
                    "label_available_at": item.label_available_at,
                    "target_bp": item.target_bp,
                }
                for item in self.late_maturity_exceptions
            ],
            "etf_0050_total_rows": self.etf_0050_total_rows,
            "etf_0050_scoped_rows": self.etf_0050_scoped_rows,
            "qualification": dict(self.qualification),
            "verified_member_hashes": {k: dict(v) for k, v in self.verified_member_hashes.items()},
        }


@dataclass(frozen=True)
class CrossMarketV5LoadedDataset:
    """已對齊且通過驗證之 E0–E3 v5 記憶體資料集（全數為整數特徵與整數 bp 目標）。"""

    summary: CrossMarketV5BundleSummary
    manifest: Mapping[str, Any]
    build_report: Mapping[str, Any]
    sample_id_join_report: Mapping[str, Any]
    feature_names_all: tuple[str, ...]
    # 全部 453,450 列（依 sample_id 原始順序）
    all_sample_ids: tuple[str, ...]
    all_symbols: tuple[str, ...]
    all_decision_dates: tuple[str, ...]
    all_decision_ats: tuple[str, ...]
    all_entry_dates: tuple[str, ...]
    all_exit_dates: tuple[str, ...]
    all_label_available_ats: tuple[str, ...]
    all_label_statuses: tuple[str, ...]
    all_scoped_candidate_mask: np.ndarray  # shape: (453450,), dtype=bool
    all_unresolved_mask: np.ndarray  # shape: (453450,), dtype=bool
    all_unresolved_categories: tuple[str, ...]
    all_unresolved_blocker_details: tuple[str, ...]
    all_scoped_label_origins: tuple[str, ...]
    all_features_int64: np.ndarray  # shape: (453450, 30), dtype=int64
    all_targets_bp_nullable: np.ndarray  # shape: (453450,), dtype=int64 (unresolved 列設為 np.iinfo(np.int64).min 哨兵，絕不用於訓練)
    # 僅限 445,867 列 scoped_label_candidate_present == True 之共同探索樣本索引與陣列
    scoped_indices: np.ndarray  # shape: (445867,), dtype=int64
    scoped_sample_ids: tuple[str, ...]
    scoped_symbols: tuple[str, ...]
    scoped_decision_dates: tuple[str, ...]
    scoped_decision_ats: tuple[str, ...]
    scoped_entry_dates: tuple[str, ...]
    scoped_exit_dates: tuple[str, ...]
    scoped_label_available_ats: tuple[str, ...]
    scoped_label_available_epoch_seconds: np.ndarray  # shape: (445867,), dtype=int64
    scoped_decision_epoch_seconds: np.ndarray  # shape: (445867,), dtype=int64
    scoped_features_int64: np.ndarray  # shape: (445867, 30), dtype=int64
    scoped_targets_bp: np.ndarray  # shape: (445867,), dtype=int64

    def group_feature_indices(self, group_id: str) -> tuple[int, ...]:
        """取得指定實驗組（E0/E1/E2/E3）在 30 個 allowlist 特徵中的欄位索引。"""
        if group_id not in EXPERIMENT_GROUP_FEATURES:
            raise ValueError(f"未知的實驗組別：{group_id!r}，僅支援 {sorted(EXPERIMENT_GROUP_FEATURES)}")
        cols = EXPERIMENT_GROUP_FEATURES[group_id]
        col_to_idx = {name: idx for idx, name in enumerate(self.feature_names_all)}
        indices: list[int] = []
        for col in cols:
            if col in FORBIDDEN_FEATURE_COLUMN_NAMES:
                raise ValueError(f"安全違規：禁止欄位混入模型特徵：{col}")
            if col not in col_to_idx:
                raise ValueError(f"實驗組 {group_id} 缺少特徵欄位：{col}")
            indices.append(col_to_idx[col])
        return tuple(indices)

    def select_scoped_group_matrix(
        self,
        group_id: str,
        row_selector: np.ndarray | Sequence[int] | None = None,
    ) -> tuple[np.ndarray, tuple[str, ...]]:
        """回傳指定實驗組（E0–E3）於 scoped 探索樣本上的特徵子矩陣與欄位名稱。"""
        col_indices = self.group_feature_indices(group_id)
        feature_names = EXPERIMENT_GROUP_FEATURES[group_id]
        matrix = self.scoped_features_int64[:, col_indices]
        if row_selector is not None:
            matrix = matrix[row_selector]
        return matrix, feature_names


def _verify_feature_allowlist_contract(manifest: Mapping[str, Any]) -> tuple[str, ...]:
    model_matrix_meta = manifest.get("model_matrix")
    if not isinstance(model_matrix_meta, Mapping):
        raise ValueError("manifest.json 缺少 model_matrix 區段。")
    if model_matrix_meta.get("contains_audit_only_fields") is not False:
        raise ValueError("manifest.model_matrix.contains_audit_only_fields 必須為 False。")

    feature_columns = tuple(model_matrix_meta.get("feature_columns", ()))
    if feature_columns != E3_FEATURES:
        raise ValueError(
            f"manifest.model_matrix.feature_columns 與預註冊 30 特徵 allowlist 不符：{feature_columns}"
        )
    computed_names_sha = hashlib.sha256("\n".join(feature_columns).encode("utf-8")).hexdigest()
    if computed_names_sha != EXPECTED_FEATURE_NAMES_SHA256:
        raise ValueError(
            f"feature_columns 名稱清單 SHA-256 不符：expected={EXPECTED_FEATURE_NAMES_SHA256}, actual={computed_names_sha}"
        )
    if model_matrix_meta.get("feature_allowlist_sha256") != EXPECTED_FEATURE_ALLOWLIST_SHA256:
        raise ValueError(
            f"manifest.model_matrix.feature_allowlist_sha256 不符：{model_matrix_meta.get('feature_allowlist_sha256')}"
        )

    expected_all_columns = MODEL_MATRIX_NON_FEATURE_COLUMNS + E3_FEATURES
    actual_all_columns = tuple(model_matrix_meta.get("columns", ()))
    if actual_all_columns != expected_all_columns:
        raise ValueError(f"manifest.model_matrix.columns 欄位順序或內容不符：{actual_all_columns}")

    for group_id, group_cols in EXPERIMENT_GROUP_FEATURES.items():
        overlap = FORBIDDEN_FEATURE_COLUMN_NAMES.intersection(group_cols)
        if overlap:
            raise ValueError(f"實驗組 {group_id} 混入禁止欄位：{sorted(overlap)}")
    return feature_columns


def load_cross_market_v5_bundle(
    bundle_zip_path: str | Path,
    *,
    expected_bundle_sha256: str | None = EXPECTED_BUNDLE_V5_SHA256,
    verify_audit_sample_ids: bool = True,
) -> CrossMarketV5LoadedDataset:
    """載入並完整驗證 `arena_cross_market_e0_e3_input_bundle_v5.zip`。

    若雜湊、成員、schema、`sample_id` 唯一性、四態計數或 allowlist 有任何不符，立即拋出 `ValueError`。
    """
    path = Path(bundle_zip_path)
    if not path.is_file():
        raise FileNotFoundError(f"找不到 E0–E3 v5 輸入資料包：{path}")

    bundle_size_bytes = path.stat().st_size
    bundle_sha256 = compute_file_sha256(path)
    if expected_bundle_sha256 is not None and bundle_sha256.lower() != expected_bundle_sha256.lower():
        raise ValueError(
            f"輸入資料包 SHA-256 驗證失敗（拒絕載入，禁止退回合成資料）："
            f"expected={expected_bundle_sha256}, actual={bundle_sha256}"
        )

    with zipfile.ZipFile(path, "r") as zf:
        bad_member = zf.testzip()
        if bad_member is not None:
            raise ValueError(f"ZIP CRC 驗證失敗，損毀成員：{bad_member}")

        names = set(zf.namelist())
        if "manifest.json" not in names:
            raise ValueError("ZIP 缺少 manifest.json。")

        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        if manifest.get("schema_version") != EXPECTED_BUNDLE_V5_SCHEMA:
            raise ValueError(
                f"manifest.schema_version 不符：expected={EXPECTED_BUNDLE_V5_SCHEMA}, actual={manifest.get('schema_version')}"
            )

        feature_columns = _verify_feature_allowlist_contract(manifest)

        # 驗證全部成員之 bytes 與 sha256
        manifest_members = manifest.get("members")
        if not isinstance(manifest_members, Mapping) or len(manifest_members) != 10:
            raise ValueError(f"manifest.members 必須包含 10 個成員，實際：{manifest_members}")

        verified_member_hashes: dict[str, dict[str, Any]] = {}
        for member_name, meta in manifest_members.items():
            if member_name not in names:
                raise ValueError(f"ZIP 缺少 manifest 所列成員：{member_name}")
            raw_bytes = zf.read(member_name)
            actual_len = len(raw_bytes)
            actual_sha = hashlib.sha256(raw_bytes).hexdigest()
            expected_len = int(meta["bytes"])
            expected_sha = str(meta["sha256"])
            if actual_len != expected_len or actual_sha != expected_sha:
                raise ValueError(
                    f"成員 {member_name} 校驗失敗：expected=({expected_len}, {expected_sha}), "
                    f"actual=({actual_len}, {actual_sha})"
                )
            verified_member_hashes[member_name] = {
                "bytes": actual_len,
                "sha256": actual_sha,
            }

        build_report = json.loads(zf.read("build_report.json").decode("utf-8"))
        sample_id_join_report = json.loads(zf.read("sample_id_join_report.json").decode("utf-8"))

        # 讀取 model_matrix 與 state_and_missingness_mask 並逐列對齊驗證
        expected_headers = list(MODEL_MATRIX_NON_FEATURE_COLUMNS + feature_columns)

        all_sample_ids: list[str] = []
        all_symbols: list[str] = []
        all_decision_dates: list[str] = []
        all_decision_ats: list[str] = []
        all_entry_dates: list[str] = []
        all_exit_dates: list[str] = []
        all_label_available_ats: list[str] = []
        all_label_statuses: list[str] = []
        all_scoped_candidate_mask = np.zeros(EXPECTED_TOTAL_ROWS, dtype=bool)
        all_unresolved_mask = np.zeros(EXPECTED_TOTAL_ROWS, dtype=bool)
        all_unresolved_categories: list[str] = []
        all_unresolved_blocker_details: list[str] = []
        all_scoped_label_origins: list[str] = []
        all_features_int64 = np.empty((EXPECTED_TOTAL_ROWS, len(feature_columns)), dtype=np.int64)
        sentinel_null = np.iinfo(np.int64).min
        all_targets_bp_nullable = np.full(EXPECTED_TOTAL_ROWS, sentinel_null, dtype=np.int64)

        scoped_decision_epoch_list: list[int] = []
        scoped_available_epoch_list: list[int] = []

        seen_sample_ids: set[str] = set()
        feature_matrix_digest = hashlib.sha256()
        sample_id_digest = hashlib.sha256()
        unresolved_by_category: Counter[str] = Counter()
        unresolved_by_blocker_detail: Counter[str] = Counter()
        scoped_label_origin_counts: Counter[str] = Counter()
        label_available_suffix_counts: Counter[str] = Counter()
        late_maturity_exceptions: list[LateMaturityExceptionRecord] = []
        etf_0050_total_rows = 0
        etf_0050_scoped_rows = 0
        formal_eligible_count = 0

        with (
            zf.open("arena_cross_market_e0_e3_model_matrix.csv.gz") as mm_raw,
            zf.open("arena_cross_market_e0_e3_state_and_missingness_mask.csv.gz") as sm_raw,
        ):
            mm_reader = csv.reader(gzip.open(mm_raw, "rt", encoding="utf-8", newline=""))
            sm_reader = csv.DictReader(gzip.open(sm_raw, "rt", encoding="utf-8", newline=""))

            mm_header = next(mm_reader, None)
            if mm_header != expected_headers:
                raise ValueError(f"model_matrix CSV 標頭不符：{mm_header}")

            row_idx = 0
            for mm_row, sm_row in zip(mm_reader, sm_reader):
                if row_idx >= EXPECTED_TOTAL_ROWS:
                    raise ValueError(f"model_matrix 列數超過預期 {EXPECTED_TOTAL_ROWS}")

                sample_id = mm_row[0].strip()
                symbol = mm_row[1].strip()
                decision_date = mm_row[2].strip()
                decision_at = mm_row[3].strip()
                entry_date = mm_row[4].strip()
                exit_date = mm_row[5].strip()
                label_available_at = mm_row[6].strip()
                label_status = mm_row[7].strip()
                target_str = mm_row[8].strip()

                if not sample_id or sample_id in seen_sample_ids:
                    raise ValueError(f"偵測到重複或空白的 sample_id：{sample_id!r} (row {row_idx})")
                seen_sample_ids.add(sample_id)

                # 驗證與 state_and_missingness_mask 對齊
                if sm_row["sample_id"].strip() != sample_id:
                    raise ValueError(
                        f"sample_id 未對齊 (row {row_idx})：model_matrix={sample_id}, mask={sm_row['sample_id']}"
                    )
                if (
                    sm_row["symbol"].strip() != symbol
                    or sm_row["decision_date"].strip() != decision_date
                    or sm_row["entry_date"].strip() != entry_date
                    or sm_row["exit_date"].strip() != exit_date
                    or sm_row["label_available_at"].strip() != label_available_at
                ):
                    raise ValueError(f"列 {sample_id} 之時間或標的欄位與 state mask 不一致。")

                if sm_row["e0_e3_feature_candidate_present"] != "True" or int(sm_row["e0_e3_feature_missing_count"]) != 0:
                    raise ValueError(f"列 {sample_id} 之特徵完整性遮罩異常。")

                if sm_row["paired_e0_e3_label_eligible"] == "True" or sm_row["historical_pit_qualified"] == "True":
                    formal_eligible_count += 1

                # 解析 30 個整數特徵，確保無缺失
                feat_Strings = mm_row[9:]
                if len(feat_Strings) != 30:
                    raise ValueError(f"列 {sample_id} 特徵欄數不為 30：{len(feat_Strings)}")
                for f_idx, f_val in enumerate(feat_Strings):
                    if not f_val or not f_val.strip():
                        raise ValueError(f"列 {sample_id} 特徵 {feature_columns[f_idx]} 為空值。")
                    all_features_int64[row_idx, f_idx] = int(f_val)
                feature_matrix_digest.update((sample_id + "|" + "|".join(feat_Strings) + "\n").encode("utf-8"))
                sample_id_digest.update((sample_id + "\n").encode("utf-8"))

                is_scoped = sm_row["exploratory_scoped_label_candidate_present"] == "True"
                is_unresolved = sm_row["unresolved_sample"] == "True"
                if is_scoped == is_unresolved:
                    raise ValueError(
                        f"列 {sample_id} 四態遮罩互斥性違規：scoped={is_scoped}, unresolved={is_unresolved}"
                    )

                origin = sm_row["scoped_label_origin"].strip()
                scoped_label_origin_counts[origin] += 1

                if symbol == "0050":
                    etf_0050_total_rows += 1
                    if is_scoped:
                        etf_0050_scoped_rows += 1

                decision_dt = parse_aware_iso_timestamp(decision_at, field_name="decision_at")

                if is_scoped:
                    if label_status != "research_candidate_scoped_action_total_return_excess":
                        raise ValueError(f"scoped 候選列 {sample_id} 之 label_status 異常：{label_status!r}")
                    if not target_str or sm_row["target_missing"] != "False":
                        raise ValueError(f"scoped 候選列 {sample_id} 缺少目標值。")
                    target_bp = int(target_str)
                    avail_dt = parse_aware_iso_timestamp(label_available_at, field_name="label_available_at")
                    if avail_dt <= decision_dt:
                        raise ValueError(
                            f"未來資訊違規：列 {sample_id} 之 label_available_at ({label_available_at}) <= decision_at ({decision_at})"
                        )
                    suffix = label_available_at[10:]
                    label_available_suffix_counts[suffix] += 1
                    if suffix != "T09:05:00+08:00":
                        late_maturity_exceptions.append(
                            LateMaturityExceptionRecord(
                                sample_id=sample_id,
                                symbol=symbol,
                                decision_date=decision_date,
                                decision_at=decision_at,
                                entry_date=entry_date,
                                exit_date=exit_date,
                                label_available_at=label_available_at,
                                target_bp=target_bp,
                            )
                        )

                    all_scoped_candidate_mask[row_idx] = True
                    all_targets_bp_nullable[row_idx] = target_bp
                    scoped_decision_epoch_list.append(int(decision_dt.timestamp()))
                    scoped_available_epoch_list.append(int(avail_dt.timestamp()))
                else:
                    if target_str != "" or sm_row["target_missing"] != "True":
                        raise ValueError(
                            f"未解列 {sample_id} 不得帶有目標值或補 0：target={target_str!r}"
                        )
                    if label_available_at != "":
                        raise ValueError(
                            f"未解列 {sample_id} 之 label_available_at 必須為空字串：{label_available_at!r}"
                        )
                    label_available_suffix_counts["<EMPTY>"] += 1
                    all_unresolved_mask[row_idx] = True
                    u_cat = sm_row["unresolved_category"].strip()
                    u_detail = sm_row["unresolved_blocker_detail"].strip()
                    unresolved_by_category[u_cat] += 1
                    unresolved_by_blocker_detail[u_detail] += 1

                all_sample_ids.append(sample_id)
                all_symbols.append(symbol)
                all_decision_dates.append(decision_date)
                all_decision_ats.append(decision_at)
                all_entry_dates.append(entry_date)
                all_exit_dates.append(exit_date)
                all_label_available_ats.append(label_available_at)
                all_label_statuses.append(label_status)
                all_unresolved_categories.append(sm_row["unresolved_category"].strip())
                all_unresolved_blocker_details.append(sm_row["unresolved_blocker_detail"].strip())
                all_scoped_label_origins.append(origin)
                row_idx += 1

            # 確保兩個檔案沒有多餘未讀列
            if next(mm_reader, None) is not None or next(sm_reader, None) is not None:
                raise ValueError("model_matrix 與 state_and_missingness_mask 列數不一致。")

        if row_idx != EXPECTED_TOTAL_ROWS:
            raise ValueError(f"總列數不符：expected={EXPECTED_TOTAL_ROWS}, actual={row_idx}")

        if verify_audit_sample_ids:
            with zf.open("arena_cross_market_sample_audit.csv.gz") as au_raw:
                au_reader = csv.reader(gzip.open(au_raw, "rt", encoding="utf-8", newline=""))
                au_header = next(au_reader, None)
                if not au_header or au_header[0] != "sample_id":
                    raise ValueError(f"sample_audit CSV 標頭異常：{au_header}")
                au_count = 0
                for idx, au_row in enumerate(au_reader):
                    if idx >= EXPECTED_TOTAL_ROWS or au_row[0].strip() != all_sample_ids[idx]:
                        raise ValueError(f"sample_audit 在列 {idx} 之 sample_id 未對齊。")
                    au_count += 1
                if au_count != EXPECTED_TOTAL_ROWS:
                    raise ValueError(f"sample_audit 列數不符：{au_count}")

    computed_sample_id_sha = sample_id_digest.hexdigest()
    if computed_sample_id_sha != EXPECTED_SAMPLE_ID_SHA256:
        raise ValueError(
            f"sample_id_sha256 驗證失敗：expected={EXPECTED_SAMPLE_ID_SHA256}, actual={computed_sample_id_sha}"
        )
    computed_feature_matrix_sha = feature_matrix_digest.hexdigest()
    if computed_feature_matrix_sha != EXPECTED_FEATURE_ALLOWLIST_SHA256:
        raise ValueError(
            f"feature_allowlist_sha256 矩陣串流驗證失敗：expected={EXPECTED_FEATURE_ALLOWLIST_SHA256}, actual={computed_feature_matrix_sha}"
        )

    scoped_count = int(np.sum(all_scoped_candidate_mask))
    unresolved_count = int(np.sum(all_unresolved_mask))
    if scoped_count != EXPECTED_SCOPED_CANDIDATE_ROWS:
        raise ValueError(
            f"scoped_label_candidate_present_rows 計數不符：expected={EXPECTED_SCOPED_CANDIDATE_ROWS}, actual={scoped_count}"
        )
    if unresolved_count != EXPECTED_UNRESOLVED_ROWS:
        raise ValueError(
            f"unresolved_sample_rows 計數不符：expected={EXPECTED_UNRESOLVED_ROWS}, actual={unresolved_count}"
        )
    if formal_eligible_count != EXPECTED_FORMAL_ELIGIBLE_ROWS:
        raise ValueError(f"formal_label_eligible_rows 必須為 0，實際：{formal_eligible_count}")

    # 驗證已知較晚成熟時間戳例外 observed-4763-2025-06-16
    if len(late_maturity_exceptions) != 1:
        raise ValueError(
            f"非 09:05:00+08:00 之晚熟時間戳例外筆數不符預期 (預期 1 筆)：{late_maturity_exceptions}"
        )
    late_exc = late_maturity_exceptions[0]
    if (
        late_exc.sample_id != KNOWN_LATE_MATURITY_SAMPLE_ID
        or late_exc.exit_date != KNOWN_LATE_MATURITY_EXIT_DATE
        or late_exc.label_available_at != KNOWN_LATE_MATURITY_AVAILABLE_AT
    ):
        raise ValueError(f"晚熟時間戳例外內容與預期不符：{late_exc}")

    unique_dates = sorted(set(all_decision_dates))
    unique_symbols = sorted(set(all_symbols))
    if len(unique_dates) != EXPECTED_UNIQUE_DECISION_DATES:
        raise ValueError(f"唯一決策日數不符：expected={EXPECTED_UNIQUE_DECISION_DATES}, actual={len(unique_dates)}")
    if len(unique_symbols) != EXPECTED_UNIQUE_SYMBOLS:
        raise ValueError(f"唯一標的數不符：expected={EXPECTED_UNIQUE_SYMBOLS}, actual={len(unique_symbols)}")

    scoped_indices = np.flatnonzero(all_scoped_candidate_mask).astype(np.int64)
    scoped_sample_ids = tuple(all_sample_ids[i] for i in scoped_indices)
    scoped_symbols = tuple(all_symbols[i] for i in scoped_indices)
    scoped_decision_dates = tuple(all_decision_dates[i] for i in scoped_indices)
    scoped_decision_ats = tuple(all_decision_ats[i] for i in scoped_indices)
    scoped_entry_dates = tuple(all_entry_dates[i] for i in scoped_indices)
    scoped_exit_dates = tuple(all_exit_dates[i] for i in scoped_indices)
    scoped_label_available_ats = tuple(all_label_available_ats[i] for i in scoped_indices)
    scoped_features_int64 = np.ascontiguousarray(all_features_int64[scoped_indices, :])
    scoped_targets_bp = np.ascontiguousarray(all_targets_bp_nullable[scoped_indices])

    scoped_unique_dates = sorted(set(scoped_decision_dates))

    summary = CrossMarketV5BundleSummary(
        bundle_path=str(path),
        bundle_size_bytes=bundle_size_bytes,
        bundle_sha256=bundle_sha256,
        schema_version=str(manifest["schema_version"]),
        lane=str(build_report.get("lane", "R_exploratory_date_aligned_not_pit")),
        total_rows=EXPECTED_TOTAL_ROWS,
        unique_sample_ids=len(seen_sample_ids),
        sample_id_sha256=computed_sample_id_sha,
        unique_decision_dates=len(unique_dates),
        decision_date_min=unique_dates[0],
        decision_date_max=unique_dates[-1],
        scoped_candidate_decision_dates=len(scoped_unique_dates),
        scoped_candidate_date_min=scoped_unique_dates[0],
        scoped_candidate_date_max=scoped_unique_dates[-1],
        unique_symbols=len(unique_symbols),
        feature_allowlist_sha256=EXPECTED_FEATURE_ALLOWLIST_SHA256,
        feature_counts_by_group={k: len(v) for k, v in EXPERIMENT_GROUP_FEATURES.items()},
        feature_missing_cells=0,
        contains_audit_only_fields=False,
        feature_candidate_present_rows=EXPECTED_TOTAL_ROWS,
        scoped_label_candidate_present_rows=scoped_count,
        unresolved_sample_rows=unresolved_count,
        formal_label_eligible_rows=formal_eligible_count,
        unresolved_by_category=dict(sorted(unresolved_by_category.items())),
        unresolved_by_blocker_detail=dict(sorted(unresolved_by_blocker_detail.items())),
        scoped_label_origin_counts=dict(sorted(scoped_label_origin_counts.items())),
        label_available_at_time_suffix_counts=dict(sorted(label_available_suffix_counts.items())),
        late_maturity_exceptions=tuple(late_maturity_exceptions),
        etf_0050_total_rows=etf_0050_total_rows,
        etf_0050_scoped_rows=etf_0050_scoped_rows,
        qualification=dict(manifest.get("qualification", {})),
        verified_member_hashes=verified_member_hashes,
    )

    return CrossMarketV5LoadedDataset(
        summary=summary,
        manifest=manifest,
        build_report=build_report,
        sample_id_join_report=sample_id_join_report,
        feature_names_all=feature_columns,
        all_sample_ids=tuple(all_sample_ids),
        all_symbols=tuple(all_symbols),
        all_decision_dates=tuple(all_decision_dates),
        all_decision_ats=tuple(all_decision_ats),
        all_entry_dates=tuple(all_entry_dates),
        all_exit_dates=tuple(all_exit_dates),
        all_label_available_ats=tuple(all_label_available_ats),
        all_label_statuses=tuple(all_label_statuses),
        all_scoped_candidate_mask=all_scoped_candidate_mask,
        all_unresolved_mask=all_unresolved_mask,
        all_unresolved_categories=tuple(all_unresolved_categories),
        all_unresolved_blocker_details=tuple(all_unresolved_blocker_details),
        all_scoped_label_origins=tuple(all_scoped_label_origins),
        all_features_int64=all_features_int64,
        all_targets_bp_nullable=all_targets_bp_nullable,
        scoped_indices=scoped_indices,
        scoped_sample_ids=scoped_sample_ids,
        scoped_symbols=scoped_symbols,
        scoped_decision_dates=scoped_decision_dates,
        scoped_decision_ats=scoped_decision_ats,
        scoped_entry_dates=scoped_entry_dates,
        scoped_exit_dates=scoped_exit_dates,
        scoped_label_available_ats=scoped_label_available_ats,
        scoped_label_available_epoch_seconds=np.asarray(scoped_available_epoch_list, dtype=np.int64),
        scoped_decision_epoch_seconds=np.asarray(scoped_decision_epoch_list, dtype=np.int64),
        scoped_features_int64=scoped_features_int64,
        scoped_targets_bp=scoped_targets_bp,
    )
