"""E0 v2 價格型競技場版本化訓練與比較執行器 (`e0_v2_experiment_runner.py`).

沿用 `e0_candidate_v2_readonly_adapter.py` 的不可變資料包與 overlay 契約，
以及 `e0_e3_v7_experiment_runner.py` 的 Purged Walk-Forward、Ex-Ante Top-N、
Micro-bp Spearman Rank IC 與 Checkpoint 身分防誤用機制，提供：
1. 合成 E0 v2 資料集產生器 (`generate_synthetic_e0_v2_bundle`)，供本機與 Colab 驗證。
2. E0 v2 真實／合成資料載入器 (`load_e0_v2_dataset`)，嚴格校驗 SHA-256、鍵對齊與特徵缺值。
3. 同樣本基準與模型比較 (`run_e0_v2_experiment`)：
   - 簡單基準：`EqualWeight_Baseline`、`Momentum20_Simple_Rule`
   - 預註冊模型：`Ridge`、`HistGradientBoosting` (`early_stopping=False`)
4. 嚴格保留 `2025 = development_only`、`final_holdout = unavailable` 與 `formal_eligible_rows = 0` 邊界。
"""

from __future__ import annotations

import csv
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import gzip
import hashlib
import io
import json
from pathlib import Path
import time
from typing import Any, Mapping, Optional, Sequence
import zipfile

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from .cross_market_v5_loader import parse_aware_iso_timestamp
from .cross_market_v7_loader import SENTINEL_MISSING_TARGET_BP, compute_file_sha256
from .e0_candidate_v2_readonly_adapter import (
    CandidateBundleError,
    DATASET_MEMBER,
    E0_SCHEMA_VERSION,
    FEATURE_FIELDS,
    IDENTITY_MEMBER,
    _assert_same_keys,
    _read_external_csv,
    _required_file,
    sha256_file,
)
from .e0_e3_experiment_runner import (
    CheckpointIdentityMismatchError,
    MICRO_IC_SCALE,
    PreregisteredModelSpec,
    compute_spearman_micro_ic,
)
from .e0_e3_v7_experiment_runner import (
    compute_arena_modules_code_sha256,
    get_package_environment_signature,
    get_v7_corrected_cpu_models,
)

DEFAULT_E0_V2_RUN_ID = "baldr_e0_v2_dev_20261117_r1"
DEFAULT_E0_V2_TEST_YEARS: tuple[str, ...] = ("2020", "2021", "2022", "2023", "2024", "2025", "2026")
PERSONAL_RESEARCH = "personal_research_only"
E0_V2_CODE_DEPENDENCIES: tuple[str, ...] = (
    "__init__.py",
    "purged_walk_forward.py",
    "cross_market_v5_loader.py",
    "cross_market_v7_loader.py",
    "e0_candidate_v2_readonly_adapter.py",
    "e0_e3_experiment_runner.py",
    "e0_e3_v7_experiment_runner.py",
    "e0_v2_experiment_runner.py",
)


@dataclass(frozen=True)
class E0V2LoadedDataset:
    """已載入並通過契約驗證之 E0 v2 矩陣資料集。"""

    data_path: str
    data_sha256: str
    evidence_dir: str
    evidence_manifest_sha256: str
    schema_version: str
    total_rows: int
    candidate_rows: int
    excluded_rows: int
    overlay_applied_rows: int
    formal_eligible_rows: int
    feature_names: tuple[str, ...]
    features: np.ndarray  # shape (N, 10) int64
    target_bp: np.ndarray  # shape (N,) int64 (SENTINEL_MISSING_TARGET_BP 代表缺值)
    ex_ante_candidate_mask: np.ndarray  # shape (N,) bool
    usable_label_mask: np.ndarray  # shape (N,) bool
    sample_ids: tuple[str, ...]
    symbols: tuple[str, ...]
    decision_dates: tuple[str, ...]
    decision_at_ts: np.ndarray  # shape (N,) int64 epoch seconds
    entry_dates: tuple[str, ...]
    exit_dates: tuple[str, ...]
    label_available_at_ts: np.ndarray  # shape (N,) int64 epoch seconds (0 代表缺值)
    label_statuses: tuple[str, ...]


@dataclass(frozen=True)
class E0V2WalkForwardFold:
    """E0 v2 單一外層 Purged Walk-Forward 折定義。"""

    fold_id: str
    test_year: str
    period_role: str
    holdout_status: str
    train_labeled_indices: np.ndarray
    purged_labeled_indices: np.ndarray
    test_candidate_indices: np.ndarray
    train_date_min: str
    train_date_max: str
    train_unique_dates: int
    train_span_years: str
    purged_unique_dates: int
    test_date_min: str
    test_date_max: str
    test_unique_dates: int
    test_start_decision_at: str
    test_labeled_row_count: int
    test_missing_label_row_count: int

    def fold_spec_dict(self) -> dict[str, Any]:
        return {
            "fold_id": self.fold_id,
            "test_year": self.test_year,
            "period_role": self.period_role,
            "holdout_status": self.holdout_status,
            "train_labeled_row_count": int(self.train_labeled_indices.size),
            "purged_labeled_row_count": int(self.purged_labeled_indices.size),
            "test_candidate_row_count": int(self.test_candidate_indices.size),
            "test_labeled_row_count": self.test_labeled_row_count,
            "test_missing_label_row_count": self.test_missing_label_row_count,
            "train_date_min": self.train_date_min,
            "train_date_max": self.train_date_max,
            "train_unique_dates": self.train_unique_dates,
            "train_span_years": self.train_span_years,
            "purged_unique_dates": self.purged_unique_dates,
            "test_date_min": self.test_date_min,
            "test_date_max": self.test_date_max,
            "test_unique_dates": self.test_unique_dates,
            "test_start_decision_at": self.test_start_decision_at,
        }

    def fold_spec_sha256(self) -> str:
        canonical = json.dumps(self.fold_spec_dict(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _csv_gzip_bytes(fields: Sequence[str], rows: Sequence[Mapping[str, Any]]) -> bytes:
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=list(fields))
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return gzip.compress(buf.getvalue().encode("utf-8"), mtime=0)


def generate_synthetic_e0_v2_bundle(
    output_dir: Path,
    *,
    num_dates: int = 160,
    num_symbols: int = 25,
    seed: int = 42,
) -> tuple[Path, Path]:
    """產生完全符合 E0 v2 schema 與 overlay 契約之合成資料集，供本機與 Colab 驗證。"""
    rng = np.random.default_rng(seed)
    output_dir.mkdir(parents=True, exist_ok=True)
    base_fields = (
        "sample_id",
        "decision_date",
        "decision_at",
        "core_features_available_at",
        "core_features_available_at_basis",
        "symbol",
        "entry_date",
        "exit_date",
        "label_available_at",
        "label_status",
        "forward_excess_return_total_return_bp",
        "cost_policy_status",
        "execution_feasibility_status",
        *FEATURE_FIELDS,
    )
    identity_fields = ("sample_id", "decision_date", "symbol", "venue_assignment_status")
    key_fields = ("sample_id", "symbol", "decision_date", "entry_date", "exit_date")

    start_day = datetime(2022, 7, 1, tzinfo=timezone(timedelta(hours=8)))
    trading_days: list[datetime] = []
    cur = start_day
    while len(trading_days) < num_dates + 25:
        if cur.weekday() < 5:
            trading_days.append(cur)
        cur += timedelta(days=1)

    symbols = [f"{2300 + i}" for i in range(num_symbols)]
    base_rows: list[dict[str, Any]] = []
    identity_rows: list[dict[str, Any]] = []
    overlay_rows: list[dict[str, Any]] = []
    exclusion_rows: list[dict[str, Any]] = []

    for d_idx in range(num_dates):
        d_dt = trading_days[d_idx]
        d_str = d_dt.strftime("%Y-%m-%d")
        entry_str = trading_days[d_idx + 1].strftime("%Y-%m-%d")
        exit_dt = trading_days[d_idx + 21]
        exit_str = exit_dt.strftime("%Y-%m-%d")
        avail_str = f"{exit_str}T09:05:00+08:00"
        decision_at_str = f"{d_str}T15:00:00+08:00"
        is_tail_immature = d_idx >= num_dates - 5

        for s_idx, sym in enumerate(symbols):
            sid = f"syn-{sym}-{d_str}"
            mom = int(rng.integers(-800, 800))
            vol = int(rng.integers(50, 400))
            noise = int(rng.normal(0, 180))
            target_val = int(round(0.35 * mom - 0.15 * vol + noise))

            label_status = "research_candidate_scoped_action_total_return_excess"
            target_str = str(target_val)
            if is_tail_immature:
                label_status = "excluded_label_tail_not_mature"
                target_str = ""
            elif d_idx == 10 and s_idx == 0:
                label_status = "excluded_rights_consideration_unknown_in_holding_window"
                target_str = ""
                overlay_rows.append({
                    "sample_id": sid,
                    "symbol": sym,
                    "decision_date": d_str,
                    "entry_date": entry_str,
                    "exit_date": exit_str,
                    "candidate_label_status": "research_candidate_scoped_action_total_return_excess",
                    "candidate_label_available_at": avail_str,
                    "candidate_forward_excess_return_total_return_bp": str(target_val),
                    "historical_pit_qualified": "False",
                })
            elif d_idx == 15 and s_idx == 1:
                exclusion_rows.append({
                    "sample_id": sid,
                    "symbol": sym,
                    "decision_date": d_str,
                    "entry_date": entry_str,
                    "exit_date": exit_str,
                    "action_path_candidate_status": "captured_rights_consideration_unknown",
                })

            row = {
                "sample_id": sid,
                "decision_date": d_str,
                "decision_at": decision_at_str,
                "core_features_available_at": decision_at_str,
                "core_features_available_at_basis": "synthetic_declared_cutoff",
                "symbol": sym,
                "entry_date": entry_str,
                "exit_date": exit_str,
                "label_available_at": avail_str if not is_tail_immature else "",
                "label_status": label_status,
                "forward_excess_return_total_return_bp": target_str,
                "cost_policy_status": "not_available_gross_only",
                "execution_feasibility_status": "unknown_not_collected",
                "momentum20_adjusted_close_bp": str(mom),
                "volatility20_adjusted_close_bp": str(vol),
                "volume_change20_bp": str(int(rng.integers(-500, 500))),
                "turnover_amount_change20_bp": str(int(rng.integers(-500, 500))),
                "market_breadth_60ma_bp": str(5000 + (d_idx % 20) * 100),
                "taiex_price_return20_bp": str((d_idx % 10) * 30 - 150),
                "taiex_realized_volatility20_bp": str(100 + (d_idx % 5) * 10),
                "taiex_price_return60_bp": str((d_idx % 15) * 20 - 100),
                "volume_average20_shares": str(1_000_000 + s_idx * 50_000),
                "turnover_amount_average20_twd": str(100_000_000 + s_idx * 5_000_000),
            }
            base_rows.append(row)
            identity_rows.append({
                "sample_id": sid,
                "decision_date": d_str,
                "symbol": sym,
                "venue_assignment_status": "current_roster_listing_date_covers_decision_date",
            })

    data_path = output_dir / "synthetic_e0_v2_bundle.zip"
    with zipfile.ZipFile(data_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(DATASET_MEMBER, _csv_gzip_bytes(base_fields, base_rows))
        zf.writestr(IDENTITY_MEMBER, _csv_gzip_bytes(identity_fields, identity_rows))
        zf.writestr(
            "manifest.json",
            json.dumps(
                {
                    "schema_version": E0_SCHEMA_VERSION,
                    "qualification": {"formal_label_eligible_rows": 0},
                    "counts": {"rows": len(base_rows)},
                },
                indent=2,
            ),
        )

    evidence_dir = output_dir / "synthetic_evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    overlay_path = evidence_dir / "rights_resolved_candidate_overlay_v1.csv.gz"
    overlay_path.write_bytes(
        _csv_gzip_bytes(
            (
                *key_fields,
                "candidate_label_status",
                "candidate_label_available_at",
                "candidate_forward_excess_return_total_return_bp",
                "historical_pit_qualified",
            ),
            overlay_rows,
        )
    )
    excl_path = evidence_dir / "known_action_rights_exclusions_v1.csv.gz"
    excl_path.write_bytes(
        _csv_gzip_bytes((*key_fields, "action_path_candidate_status"), exclusion_rows)
    )
    (evidence_dir / "manifest.json").write_text(
        json.dumps({"base_e0_v2": {"sha256": sha256_file(data_path)}}, indent=2),
        encoding="utf-8",
    )
    return data_path, evidence_dir


def load_e0_v2_dataset(
    *,
    data_path: str | Path,
    evidence_dir: str | Path,
    expected_sha256: Optional[str] = None,
    personal_research: bool = False,
) -> E0V2LoadedDataset:
    """載入並嚴格驗證 E0 v2 資料包與版本化 overlay。"""
    data_file = Path(data_path)
    ev_dir = Path(evidence_dir)
    manifest_path = _required_file(ev_dir, "manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    actual_sha = sha256_file(data_file)
    manifest_sha = str(manifest.get("base_e0_v2", {}).get("sha256", ""))
    if not manifest_sha or actual_sha.casefold() != manifest_sha.casefold():
        raise CandidateBundleError("base E0 v2 SHA-256 does not match evidence manifest")
    if expected_sha256 and actual_sha.casefold() != expected_sha256.casefold():
        raise CandidateBundleError("base E0 v2 SHA-256 does not match --expected-sha256")

    overlay_path = _required_file(ev_dir, "rights_resolved_candidate_overlay_v1.csv.gz")
    exclusions_path = _required_file(ev_dir, "known_action_rights_exclusions_v1.csv.gz")
    overlay = _read_external_csv(overlay_path)
    artifacts = manifest.get("artifacts", {})
    if personal_research:
        if not expected_sha256 or not {overlay_path.name, exclusions_path.name} <= artifacts.keys():
            raise CandidateBundleError("personal research requires a pinned dataset and overlay manifest")
        for name, item in artifacts.items():
            if Path(name).name != name or sha256_file(_required_file(ev_dir, name)) != item.get("sha256"):
                raise CandidateBundleError(f"personal research evidence hash mismatch: {name}")
    declared_overlay_names = {
        name
        for name in artifacts
        if name.startswith("rights_") and "candidate_overlay" in name and name != overlay_path.name
    }
    for supp_name in sorted(declared_overlay_names):
        supp_meta = artifacts[supp_name]
        if supp_meta.get("formal_eligible") is not False:
            raise CandidateBundleError(f"supplemental overlay must be candidate-only: {supp_name}")
        supp_rows = _read_external_csv(_required_file(ev_dir, supp_name))
        if len(supp_rows) != int(supp_meta.get("rows", -1)):
            raise CandidateBundleError(f"supplemental overlay row count mismatch: {supp_name}")
        overlay.extend(supp_rows)

    exclusions = _read_external_csv(exclusions_path)
    overlay_map = {r["sample_id"]: r for r in overlay}
    exclusion_map = {r["sample_id"]: r for r in exclusions}
    if len(overlay_map) != len(overlay) or len(exclusion_map) != len(exclusions):
        raise CandidateBundleError("duplicate sample_id in overlay or exclusions")
    if overlay_map.keys() & exclusion_map.keys():
        raise CandidateBundleError("a sample cannot be both overlaid and excluded")

    features_list: list[list[int]] = []
    targets_list: list[int] = []
    ex_ante_list: list[bool] = []
    usable_list: list[bool] = []
    sample_ids: list[str] = []
    symbols: list[str] = []
    decision_dates: list[str] = []
    decision_at_ts: list[int] = []
    entry_dates: list[str] = []
    exit_dates: list[str] = []
    label_avail_ts: list[int] = []
    label_statuses: list[str] = []

    overlay_applied = 0
    excluded_applied = 0
    seen_ids: set[str] = set()

    with zipfile.ZipFile(data_file) as archive:
        bad_member = archive.testzip()
        if bad_member:
            raise CandidateBundleError(f"E0 candidate ZIP CRC failed: {bad_member}")
        package_manifest = json.loads(archive.read("manifest.json"))
        if package_manifest.get("schema_version") != E0_SCHEMA_VERSION:
            raise CandidateBundleError("unsupported E0 candidate schema version")
        formal_eligible = int(package_manifest.get("qualification", {}).get("formal_label_eligible_rows", -1))
        if formal_eligible != 0:
            raise CandidateBundleError("expected formal_label_eligible_rows == 0")

        with gzip.GzipFile(fileobj=archive.open(DATASET_MEMBER)) as ds_gz, gzip.GzipFile(
            fileobj=archive.open(IDENTITY_MEMBER)
        ) as id_gz:
            ds_reader = csv.DictReader(io.TextIOWrapper(ds_gz, encoding="utf-8-sig", newline=""))
            id_reader = csv.DictReader(io.TextIOWrapper(id_gz, encoding="utf-8-sig", newline=""))
            if not set(FEATURE_FIELDS).issubset(ds_reader.fieldnames or []):
                raise CandidateBundleError("E0 dataset is missing required feature fields")

            for row, ident in zip(ds_reader, id_reader, strict=True):
                sid = row["sample_id"]
                if not sid or sid in seen_ids:
                    raise CandidateBundleError(f"missing or duplicate sample_id: {sid!r}")
                seen_ids.add(sid)
                _assert_same_keys(row, ident, ("sample_id", "decision_date", "symbol"), "identity sidecar")

                l_status = row["label_status"]
                terms_published = None
                t_raw = row.get("forward_excess_return_total_return_bp", "").strip()
                avail_raw = row.get("label_available_at", "").strip()
                benchmark_bp = row.get("benchmark_total_return_bp", "").strip()

                if sid in overlay_map:
                    ov = overlay_map[sid]
                    _assert_same_keys(
                        row, ov, ("sample_id", "symbol", "decision_date", "entry_date", "exit_date"), "rights overlay"
                    )
                    if ov.get("historical_pit_qualified", "").casefold() != "false":
                        raise CandidateBundleError(f"overlay PIT claim not fail-closed: {sid}")
                    l_status = ov["candidate_label_status"]
                    t_raw = ov.get("candidate_forward_excess_return_total_return_bp", "").strip()
                    avail_raw = ov.get("candidate_label_available_at", "").strip()
                    if personal_research and not benchmark_bp:
                        benchmark_bp = ov.get("candidate_benchmark_total_return_bp", "").strip()
                    if personal_research and ov.get("overlay_semantics", "").startswith("mops_m14_verified_published_at="):
                        terms_published = ov["overlay_semantics"].split("=", 1)[1].split(";", 1)[0]
                    overlay_applied += 1

                is_excluded = sid in exclusion_map
                if is_excluded:
                    ex = exclusion_map[sid]
                    _assert_same_keys(
                        row, ex, ("sample_id", "symbol", "decision_date", "entry_date", "exit_date"), "action exclusion"
                    )
                    excluded_applied += 1
                elif personal_research and (
                    l_status.startswith("excluded_rights_consideration_unknown")
                    or l_status == "missing_stock_open_endpoint"
                ):
                    is_excluded = True
                    excluded_applied += 1

                feat_vals = [int(row[f]) for f in FEATURE_FIELDS]
                is_usable = (
                    (not is_excluded)
                    and l_status == "research_candidate_scoped_action_total_return_excess"
                    and bool(t_raw)
                    and bool(avail_raw)
                )

                dec_at_raw = row.get("decision_at") or f"{row['decision_date']}T15:00:00+08:00"
                dec_epoch = int(parse_aware_iso_timestamp(dec_at_raw).timestamp())
                avail_epoch = int(parse_aware_iso_timestamp(avail_raw).timestamp()) if avail_raw else 0
                if personal_research:
                    taipei = timezone(timedelta(hours=8))
                    decision = parse_aware_iso_timestamp(dec_at_raw).astimezone(taipei)
                    feature_available = parse_aware_iso_timestamp(row["core_features_available_at"])
                    if decision.date().isoformat() != row["decision_date"] or feature_available > decision:
                        raise CandidateBundleError(f"historical feature cutoff mismatch: {sid}")
                    if is_usable:
                        if not row["decision_date"] < row["entry_date"] < row["exit_date"]:
                            raise CandidateBundleError(f"invalid holding-window order: {sid}")
                        benchmark_basis = row.get("benchmark_total_return_basis")
                        recovered_proxy = (
                            not benchmark_basis
                            and row.get("candidate_source_revision") == "2024_full_affected_recovery_v2"
                            and benchmark_bp.removeprefix("-").isdigit()
                        )
                        if benchmark_basis != "derived_total_return_index_open_proxy" and not recovered_proxy:
                            raise CandidateBundleError(f"unexpected historical benchmark basis: {sid}")
                        exit_open = parse_aware_iso_timestamp(f"{row['exit_date']}T09:05:00+08:00")
                        avail_epoch = max(avail_epoch, int(exit_open.timestamp()))
                        if terms_published:
                            avail_epoch = max(avail_epoch, int(parse_aware_iso_timestamp(terms_published).timestamp()))

                features_list.append(feat_vals)
                targets_list.append(int(t_raw) if is_usable else SENTINEL_MISSING_TARGET_BP)
                ex_ante_list.append(not is_excluded)
                usable_list.append(is_usable)
                sample_ids.append(sid)
                symbols.append(row["symbol"])
                decision_dates.append(row["decision_date"])
                decision_at_ts.append(dec_epoch)
                entry_dates.append(row["entry_date"])
                exit_dates.append(row["exit_date"])
                label_avail_ts.append(avail_epoch)
                label_statuses.append("excluded_by_action_overlay" if sid in exclusion_map else l_status)

    n_total = len(sample_ids)
    if n_total != int(package_manifest.get("counts", {}).get("rows", -1)):
        raise CandidateBundleError("E0 dataset row count does not match package manifest")

    return E0V2LoadedDataset(
        data_path=str(data_file),
        data_sha256=actual_sha,
        evidence_dir=str(ev_dir),
        evidence_manifest_sha256=compute_file_sha256(manifest_path),
        schema_version=package_manifest["schema_version"],
        total_rows=n_total,
        candidate_rows=sum(1 for u in usable_list if u),
        excluded_rows=excluded_applied,
        overlay_applied_rows=overlay_applied,
        formal_eligible_rows=formal_eligible,
        feature_names=FEATURE_FIELDS,
        features=np.asarray(features_list, dtype=np.int64),
        target_bp=np.asarray(targets_list, dtype=np.int64),
        ex_ante_candidate_mask=np.asarray(ex_ante_list, dtype=bool),
        usable_label_mask=np.asarray(usable_list, dtype=bool),
        sample_ids=tuple(sample_ids),
        symbols=tuple(symbols),
        decision_dates=tuple(decision_dates),
        decision_at_ts=np.asarray(decision_at_ts, dtype=np.int64),
        entry_dates=tuple(entry_dates),
        exit_dates=tuple(exit_dates),
        label_available_at_ts=np.asarray(label_avail_ts, dtype=np.int64),
        label_statuses=tuple(label_statuses),
    )


def build_e0_v2_purged_walk_forward_folds(
    dataset: E0V2LoadedDataset,
    *,
    test_years: Sequence[str] = DEFAULT_E0_V2_TEST_YEARS,
    min_train_dates: int = 1200,
    min_train_years: float = 5.0,
) -> tuple[E0V2WalkForwardFold, ...]:
    """依決策日建立嚴格 Purged Walk-Forward 折，確保無標籤重疊或未成熟洩漏。"""
    folds: list[E0V2WalkForwardFold] = []
    all_dates = np.asarray(dataset.decision_dates)
    all_exits = np.asarray(dataset.exit_dates)
    usable = dataset.usable_label_mask
    ex_ante = dataset.ex_ante_candidate_mask

    for year in test_years:
        in_test_year = np.char.startswith(all_dates, f"{year}-") & ex_ante
        if not np.any(in_test_year):
            continue
        test_idx = np.flatnonzero(in_test_year)
        test_dates_arr = all_dates[test_idx]
        test_dates_list = test_dates_arr.tolist()
        test_date_min = min(test_dates_list)
        test_date_max = max(test_dates_list)
        test_start_ts = int(np.min(dataset.decision_at_ts[test_idx]))
        test_start_iso = datetime.fromtimestamp(test_start_ts, tz=timezone(timedelta(hours=8))).isoformat()

        before_test = (all_dates < test_date_min) & usable
        # 嚴格 purge：持有窗結束日必須嚴格早於測試起日，且 label_available_at 必須嚴格早於測試決策時點
        mature_no_overlap = before_test & (all_exits < test_date_min) & (dataset.label_available_at_ts < test_start_ts)
        purged_mask = before_test & (~mature_no_overlap)

        train_idx = np.flatnonzero(mature_no_overlap)
        purged_idx = np.flatnonzero(purged_mask)
        if train_idx.size == 0:
            raise ValueError(f"Fold {year} 經 purge 後無訓練樣本")

        train_dates_list = all_dates[train_idx].tolist()
        train_unique_dates = len(set(train_dates_list))
        train_date_min = min(train_dates_list)
        train_date_max = max(train_dates_list)
        span_days = (datetime.strptime(train_date_max, "%Y-%m-%d") - datetime.strptime(train_date_min, "%Y-%m-%d")).days
        span_years = span_days / 365.25
        if train_unique_dates < min_train_dates or span_years < min_train_years:
            raise ValueError(
                f"Fold {year} 訓練期不足：unique_dates={train_unique_dates} (<{min_train_dates}) "
                f"或 span_years={span_years:.2f} (<{min_train_years})"
            )

        period_role = "development_only" if year in {"2025", "2026"} else "walk_forward_dev_exploration"
        test_labeled = int(np.sum(usable[test_idx]))
        folds.append(
            E0V2WalkForwardFold(
                fold_id=f"fold-{year}",
                test_year=year,
                period_role=period_role,
                holdout_status="unavailable",
                train_labeled_indices=train_idx,
                purged_labeled_indices=purged_idx,
                test_candidate_indices=test_idx,
                train_date_min=train_date_min,
                train_date_max=train_date_max,
                train_unique_dates=train_unique_dates,
                train_span_years=f"{span_years:.2f}",
                purged_unique_dates=len(set(all_dates[purged_idx].tolist())),
                test_date_min=test_date_min,
                test_date_max=test_date_max,
                test_unique_dates=len(set(test_dates_arr.tolist())),
                test_start_decision_at=test_start_iso,
                test_labeled_row_count=test_labeled,
                test_missing_label_row_count=int(test_idx.size) - test_labeled,
            )
        )
    if not folds:
        raise ValueError("未產生任何有效 Walk-Forward 折")
    return tuple(folds)


def _evaluate_fold_predictions(
    *,
    dataset: E0V2LoadedDataset,
    test_idx: np.ndarray,
    scores: np.ndarray,
    top_n: int = 20,
) -> dict[str, Any]:
    """依決策日計算每日截面 Rank IC 與 Ex-Ante Top-N 毛報酬（缺標籤不遞補、不填 0）。"""
    by_date: dict[str, list[int]] = {}
    for pos, row_i in enumerate(test_idx.tolist()):
        by_date.setdefault(dataset.decision_dates[row_i], []).append(pos)

    daily_ics: list[int] = []
    daily_top_n_bp: list[Decimal] = []
    daily_eq_bp: list[Decimal] = []
    selected_slots = 0
    missing_in_top_n = 0

    for d_str in sorted(by_date.keys()):
        positions = by_date[d_str]
        # 依預測分數降冪、代碼升冪決定 ex-ante 排名
        ranked_pos = sorted(
            positions,
            key=lambda p: (-float(scores[p]), dataset.symbols[test_idx[p]]),
        )
        top_pos = ranked_pos[:top_n]
        selected_slots += len(top_pos)
        top_returns: list[int] = []
        for p in top_pos:
            row_i = int(test_idx[p])
            if dataset.usable_label_mask[row_i]:
                top_returns.append(int(dataset.target_bp[row_i]))
            else:
                missing_in_top_n += 1
        if top_returns:
            daily_top_n_bp.append(Decimal(sum(top_returns)) / Decimal(len(top_returns)))

        labeled_pos = [p for p in positions if dataset.usable_label_mask[int(test_idx[p])]]
        if len(labeled_pos) >= 3:
            s_arr = np.asarray([float(scores[p]) for p in labeled_pos], dtype=np.float64)
            t_arr = np.asarray([float(dataset.target_bp[int(test_idx[p])]) for p in labeled_pos], dtype=np.float64)
            ic = compute_spearman_micro_ic(s_arr, t_arr)
            if ic is not None:
                daily_ics.append(ic)
        if labeled_pos:
            eq_vals = [int(dataset.target_bp[int(test_idx[p])]) for p in labeled_pos]
            daily_eq_bp.append(Decimal(sum(eq_vals)) / Decimal(len(eq_vals)))

    mean_ic = (
        int((Decimal(sum(daily_ics)) / Decimal(len(daily_ics))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if daily_ics
        else None
    )
    mean_top_n_dec = (sum(daily_top_n_bp) / Decimal(len(daily_top_n_bp))) if daily_top_n_bp else None
    mean_top_n_bp = (
        str(mean_top_n_dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        if mean_top_n_dec is not None
        else None
    )
    mean_top_n_net58_5bp = (
        str((mean_top_n_dec - Decimal("58.50")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        if mean_top_n_dec is not None
        else None
    )
    mean_eq_bp = (
        str((sum(daily_eq_bp) / Decimal(len(daily_eq_bp))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        if daily_eq_bp
        else None
    )
    missing_rate = (
        float((Decimal(missing_in_top_n) / Decimal(selected_slots)).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))
        if selected_slots > 0
        else 0.0
    )
    return {
        "scored_dates": len(by_date),
        "ic_valid_dates": len(daily_ics),
        "mean_daily_rank_ic_micro_bp": mean_ic,
        "mean_daily_rank_ic": float(Decimal(mean_ic) / Decimal(MICRO_IC_SCALE)) if mean_ic is not None else None,
        "top_n": top_n,
        "mean_top_n_gross_excess_bp": mean_top_n_bp,
        "mean_top_n_net58_5bp_ref_excess_bp": mean_top_n_net58_5bp,
        "mean_equal_weight_gross_excess_bp": mean_eq_bp,
        "top_n_selected_slots": selected_slots,
        "top_n_missing_label_count": missing_in_top_n,
        "top_n_missing_label_rate": missing_rate,
    }


def _fit_and_predict_model(
    spec: PreregisteredModelSpec,
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_test: np.ndarray,
) -> np.ndarray:
    from .legacy_fit_guard import reject_unregistered_legacy_fit
    reject_unregistered_legacy_fit()
    if spec.model_id == "Ridge":
        scaler = StandardScaler()
        x_tr_s = scaler.fit_transform(x_train.astype(np.float64))
        x_te_s = scaler.transform(x_test.astype(np.float64))
        model = Ridge(**spec.hyperparameters)
        model.fit(x_tr_s, y_train.astype(np.float64))
        return np.asarray(model.predict(x_te_s), dtype=np.float64)
    if spec.model_id == "HistGradientBoosting":
        model = HistGradientBoostingRegressor(**spec.hyperparameters)
        model.fit(x_train.astype(np.float64), y_train.astype(np.float64))
        if model.early_stopping is not False:
            raise RuntimeError("HistGradientBoosting early_stopping 必須為 False")
        return np.asarray(model.predict(x_test.astype(np.float64)), dtype=np.float64)
    raise ValueError(f"不支援的模型: {spec.model_id}")


def run_e0_v2_experiment(
    *,
    data_path: str | Path,
    evidence_dir: str | Path,
    checkpoint_dir: str | Path,
    output_scorecard: str | Path,
    run_id: str = DEFAULT_E0_V2_RUN_ID,
    expected_sha256: Optional[str] = None,
    test_years: Sequence[str] = DEFAULT_E0_V2_TEST_YEARS,
    min_train_dates: int = 1200,
    min_train_years: float = 5.0,
    top_n: int = 20,
    seed: int = 42,
    limit_folds: Optional[int] = None,
    personal_research: bool = False,
) -> dict[str, Any]:
    """執行 E0 v2 版本化訓練與基準比較，支援逐折 Checkpoint 身分驗證與續跑。"""
    t0 = time.monotonic()
    dataset = load_e0_v2_dataset(
        data_path=data_path,
        evidence_dir=evidence_dir,
        expected_sha256=expected_sha256,
        personal_research=personal_research,
    )
    folds = build_e0_v2_purged_walk_forward_folds(
        dataset,
        test_years=test_years,
        min_train_dates=min_train_dates,
        min_train_years=min_train_years,
    )
    if limit_folds is not None:
        folds = folds[:limit_folds]
    if personal_research and not folds:
        raise CandidateBundleError("personal research has no eligible development folds")

    code_sha = compute_arena_modules_code_sha256(
        package_dir=Path(__file__).resolve().parent,
        module_names=E0_V2_CODE_DEPENDENCIES,
    )
    env_sig = get_package_environment_signature()
    models = get_v7_corrected_cpu_models(seed=seed)
    baselines = ("EqualWeight_AllUniverse", "FirstNBySymbol_Baseline", "Momentum20_Simple_Rule")

    ckpt_root = Path(checkpoint_dir)
    ckpt_root.mkdir(parents=True, exist_ok=True)
    fold_results: list[dict[str, Any]] = []
    reused_ckpts = 0
    executed_ckpts = 0

    for fold in folds:
        x_train = dataset.features[fold.train_labeled_indices]
        y_train = dataset.target_bp[fold.train_labeled_indices]
        x_test = dataset.features[fold.test_candidate_indices]

        fold_entry: dict[str, Any] = {
            "fold_spec": fold.fold_spec_dict(),
            "baselines": {},
            "models": {},
        }

        # 同樣本簡單基準（分開列「全體等權」與「按代號取前 N 檔」）
        eq_scores = np.zeros(x_test.shape[0], dtype=np.float64)
        first_n_eval = _evaluate_fold_predictions(
            dataset=dataset, test_idx=fold.test_candidate_indices, scores=eq_scores, top_n=top_n
        )
        fold_entry["baselines"]["FirstNBySymbol_Baseline"] = first_n_eval

        all_cand_count = int(fold.test_candidate_indices.size)
        all_missing_count = int(fold.test_missing_label_row_count)
        all_missing_rate = (
            float((Decimal(all_missing_count) / Decimal(all_cand_count)).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))
            if all_cand_count > 0
            else 0.0
        )
        eq_all_eval = dict(first_n_eval)
        eq_all_eval["top_n"] = all_cand_count
        eq_all_eval["mean_top_n_gross_excess_bp"] = first_n_eval["mean_equal_weight_gross_excess_bp"]
        eq_all_eval["mean_top_n_net58_5bp_ref_excess_bp"] = (
            str((Decimal(first_n_eval["mean_equal_weight_gross_excess_bp"]) - Decimal("58.50")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
            if first_n_eval["mean_equal_weight_gross_excess_bp"] is not None
            else None
        )
        eq_all_eval["top_n_selected_slots"] = all_cand_count
        eq_all_eval["top_n_missing_label_count"] = all_missing_count
        eq_all_eval["top_n_missing_label_rate"] = all_missing_rate
        fold_entry["baselines"]["EqualWeight_AllUniverse"] = eq_all_eval

        mom_scores = x_test[:, 0].astype(np.float64)  # FEATURE_FIELDS[0] == momentum20_adjusted_close_bp
        fold_entry["baselines"]["Momentum20_Simple_Rule"] = _evaluate_fold_predictions(
            dataset=dataset, test_idx=fold.test_candidate_indices, scores=mom_scores, top_n=top_n
        )

        for spec in models:
            model_spec_sha = hashlib.sha256(
                json.dumps(asdict(spec), sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            ckpt_identity = {
                "run_id": run_id,
                "data_sha256": dataset.data_sha256,
                "evidence_manifest_sha256": dataset.evidence_manifest_sha256,
                "code_sha256": code_sha,
                "fold_spec_sha256": fold.fold_spec_sha256(),
                "model_spec_sha256": model_spec_sha,
                "seed": seed,
                "env_signature": env_sig,
            }
            if personal_research:
                ckpt_identity["scope"] = PERSONAL_RESEARCH
            ckpt_path = ckpt_root / f"E0__{spec.model_id}__{fold.fold_id}.json"
            if ckpt_path.is_file():
                saved = json.loads(ckpt_path.read_text(encoding="utf-8"))
                saved_id = saved.get("checkpoint_identity", {})
                if saved_id != ckpt_identity:
                    raise CheckpointIdentityMismatchError(
                        f"Checkpoint 身分不符 ({ckpt_path.name})：禁止跨資料／程式／設定續跑"
                    )
                fold_entry["models"][spec.model_id] = saved["metrics"]
                reused_ckpts += 1
                continue

            preds = _fit_and_predict_model(spec, x_train, y_train, x_test)
            metrics = _evaluate_fold_predictions(
                dataset=dataset, test_idx=fold.test_candidate_indices, scores=preds, top_n=top_n
            )
            payload = {
                "checkpoint_identity": ckpt_identity,
                "metrics": metrics,
            }
            tmp_path = ckpt_path.with_suffix(".tmp")
            tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            tmp_path.replace(ckpt_path)
            fold_entry["models"][spec.model_id] = metrics
            executed_ckpts += 1

        fold_results.append(fold_entry)

    # 彙總各模型跨折平均 Rank IC、毛超額、58.5bp 參考淨值與入選缺標籤比例
    summary_by_system: dict[str, Any] = {}
    for name in (*baselines, *(m.model_id for m in models)):
        ics: list[int] = []
        top_ns: list[Decimal] = []
        net_refs: list[Decimal] = []
        total_slots = 0
        total_missing = 0
        for fr in fold_results:
            bucket = fr["baselines"] if name in fr["baselines"] else fr["models"]
            m = bucket[name]
            if m["mean_daily_rank_ic_micro_bp"] is not None:
                ics.append(int(m["mean_daily_rank_ic_micro_bp"]))
            if m["mean_top_n_gross_excess_bp"] is not None:
                top_ns.append(Decimal(m["mean_top_n_gross_excess_bp"]))
            if m.get("mean_top_n_net58_5bp_ref_excess_bp") is not None:
                net_refs.append(Decimal(m["mean_top_n_net58_5bp_ref_excess_bp"]))
            total_slots += int(m.get("top_n_selected_slots", 0))
            total_missing += int(m.get("top_n_missing_label_count", 0))
        mean_ic = int((Decimal(sum(ics)) / Decimal(len(ics))).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if ics else None
        summary_by_system[name] = {
            "folds_evaluated": len(fold_results),
            "mean_fold_rank_ic_micro_bp": mean_ic,
            "mean_fold_rank_ic": float(Decimal(mean_ic) / Decimal(MICRO_IC_SCALE)) if mean_ic is not None else None,
            "mean_fold_top_n_gross_excess_bp": (
                str((sum(top_ns) / Decimal(len(top_ns))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                if top_ns
                else None
            ),
            "mean_fold_top_n_net58_5bp_ref_excess_bp": (
                str((sum(net_refs) / Decimal(len(net_refs))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                if net_refs
                else None
            ),
            "top_n_selected_slots": total_slots,
            "top_n_missing_label_count": total_missing,
            "top_n_missing_label_rate": (
                float((Decimal(total_missing) / Decimal(total_slots)).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))
                if total_slots > 0
                else 0.0
            ),
        }

    report = {
        "runner_version": "e0_v2_experiment_runner.v1",
        "run_id": run_id,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "elapsed_seconds": round(time.monotonic() - t0, 3),
        "data_sha256": dataset.data_sha256,
        "evidence_manifest_sha256": dataset.evidence_manifest_sha256,
        "code_sha256": code_sha,
        "seed": seed,
        "total_rows": dataset.total_rows,
        "candidate_usable_rows": dataset.candidate_rows,
        "overlay_applied_rows": dataset.overlay_applied_rows,
        "excluded_rows": dataset.excluded_rows,
        "formal_eligible_rows": dataset.formal_eligible_rows,
        "final_holdout_available": False,
        "2025_policy": "development_only",
        "benchmark_basis": "TAIEX total-return index derived_total_return_index_open_proxy (gross-only)",
        "checkpoints": {"executed": executed_ckpts, "reused": reused_ckpts},
        "env_signature": env_sig,
        "summary_by_system": summary_by_system,
        "folds": fold_results,
    }
    if personal_research:
        exclusions = Counter(status for status, keep in zip(
            dataset.label_statuses, dataset.ex_ante_candidate_mask, strict=True
        ) if not keep)
        report.update({
            "scope": PERSONAL_RESEARCH,
            "eligibility": "dev_research_eligible",
            "return_basis": "gross_return_with_TRI_open_proxy",
            "2026_policy": "development_only",
            "pit_policy": "owner_declared_daily_close_cutoff_and_official_MOPS_publication",
            "label_maturity_policy": "max(T+21 09:05 Asia/Taipei, packaged action/label availability and verified overlay terms publication)",
            "excluded_rows_by_reason": dict(sorted(exclusions.items())),
            "rows_without_mature_label_by_status": dict(sorted(Counter(
                status for status, mature in zip(dataset.label_statuses, dataset.usable_label_mask, strict=True)
                if not mature
            ).items())),
        })
    out_path = Path(output_scorecard)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report
