#!/usr/bin/env python3
"""
建置 W2／W6 OOF 接線契約與因果標籤成熟索引封包 v3（全面對齊 E0–E3 v7 與 v2 下游增量包）：
output/ml_arena_w2_w6_oof_wiring_schema_20261111_v3/arena_w2_w6_oof_wiring_schema_v3.zip

嚴格遵守：
1. 完整保留 W2/W6 v1、W2/W6 v2 作為不可變檔案，絕不覆寫舊 ZIP。
2. 全面改由 E0–E3 v7（460,950 列、3,073 決策日、454,426 scoped 標籤候選）重算逐日因果標籤成熟對照索引 `w6_causal_maturity_date_index.csv.gz`
   （納入 2023-12 端點解鎖 905 列與 2024-01-02..2024-01-23 重建名單 2,400 列）。
3. 延續並驗證 v2 時間文字更正：`observed-4763-2025-06-16` 於 `2025-07-15T23:59:59+08:00` 才成熟（`2025-07-15 15:00` 為 `146/147`，`2025-07-16 15:00` 為 `147/147`）。
4. 嚴格不含任何假造 OOF 預測或假 IC；上游依賴清單全面對接 E0–E3 v7、W1/W5 v2+Patch、W3 v2、W4 v2、W5 v2。
"""
from __future__ import annotations

from collections import defaultdict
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
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
E0_E3_V7_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v7/arena_cross_market_e0_e3_input_bundle_v7.zip"
E0_E3_V7_SHA = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v7/arena_cross_market_e0_e3_input_bundle_v7.zip.sha256"
W2_W6_V1_ZIP = ROOT / "output/ml_arena_w2_w6_oof_wiring_schema_20261111_v1/arena_w2_w6_oof_wiring_schema_v1.zip"
W2_W6_V2_ZIP = ROOT / "output/ml_arena_w2_w6_oof_wiring_schema_20261111_v2/arena_w2_w6_oof_wiring_schema_v2.zip"
EXPECTED_V1_SHA = "994f933f288343c114e97e96c3e7136cc118db84f5384f23139a58ff2dfc850f"
EXPECTED_V2_SHA = "d8683986a72a4f68bfa26fddf6693ffd5dae4fca6c8c350db5f89f92d6327ded"

OUTPUT_DIR = ROOT / "output/ml_arena_w2_w6_oof_wiring_schema_20261111_v3"
OUTPUT_ZIP = OUTPUT_DIR / "arena_w2_w6_oof_wiring_schema_v3.zip"

INDEX_FIELDS = (
    "decision_date",
    "decision_at",
    "decision_date_ordinal",
    "top150_candidate_rows_on_date",
    "scoped_label_rows_on_date",
    "matured_prior_decision_date_count",
    "fully_matured_prior_decision_date_count",
    "max_any_matured_prior_decision_date",
    "max_fully_matured_prior_decision_date",
    "partial_matured_boundary_dates_json",
    "cumulative_matured_scoped_samples_at_T",
    "w6_hedge_min20_matured_dates_ready",
    "recommended_w6_fallback_policy",
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _csv_gzip_bytes(fieldnames: tuple[str, ...], rows: list[dict[str, str]]) -> bytes:
    raw = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
        with io.TextIOWrapper(gz, encoding="utf-8", newline="", write_through=True) as text:
            w = csv.DictWriter(text, fieldnames=fieldnames, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
    return raw.getvalue()


def main() -> int:
    if OUTPUT_ZIP.exists():
        raise FileExistsError(f"refusing_to_overwrite:{OUTPUT_ZIP}")
    if sha256_file(W2_W6_V1_ZIP) != EXPECTED_V1_SHA:
        raise ValueError("w2_w6_v1_sha_mismatch")
    if sha256_file(W2_W6_V2_ZIP) != EXPECTED_V2_SHA:
        raise ValueError("w2_w6_v2_sha_mismatch")
    e7_sha = sha256_file(E0_E3_V7_ZIP)
    assert e7_sha == E0_E3_V7_SHA.read_text(encoding="ascii").strip().split()[0], "e7_sha_mismatch"

    total_on_date: dict[str, int] = defaultdict(int)
    decision_at_by_date: dict[str, str] = {}
    scoped_avail_by_date: dict[str, list[tuple[str, datetime]]] = defaultdict(list)
    obs_4763_meta: dict[str, str] = {}

    with ZipFile(E0_E3_V7_ZIP) as e7:
        with e7.open("arena_cross_market_e0_e3_model_matrix.csv.gz") as raw, gzip.GzipFile(fileobj=raw, mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                day = row["decision_date"].strip()
                dat_str = row["decision_at"].strip()
                total_on_date[day] += 1
                decision_at_by_date[day] = dat_str
                avail_str = (row.get("label_available_at") or "").strip()
                target_str = (row.get("forward_excess_return_total_return_bp") or "").strip()
                if target_str != "" and avail_str != "":
                    scoped_avail_by_date[day].append((row["sample_id"], datetime.fromisoformat(avail_str)))
                if row["sample_id"] == "observed-4763-2025-06-16":
                    obs_4763_meta = {
                        "sample_id": row["sample_id"],
                        "decision_date": day,
                        "entry_date": row["entry_date"],
                        "exit_date": row["exit_date"],
                        "label_available_at": avail_str,
                        "target_bp": target_str,
                    }

    assert obs_4763_meta.get("label_available_at") == "2025-07-15T23:59:59+08:00"
    decision_dates = sorted(decision_at_by_date)
    assert len(decision_dates) == 3073
    assert sum(total_on_date.values()) == 460950
    assert sum(len(v) for v in scoped_avail_by_date.values()) == 454426

    date_stats: list[tuple[str, int, datetime, datetime, list[tuple[str, datetime]]]] = []
    for d in decision_dates:
        items = scoped_avail_by_date.get(d, [])
        if items:
            ts_list = [ts for _sid, ts in items]
            date_stats.append((d, len(items), min(ts_list), max(ts_list), items))

    index_rows: list[dict[str, str]] = []
    partial_boundary_examples: list[dict[str, Any]] = []
    ready_count = 0
    row_20250715: dict[str, str] = {}
    row_20250716: dict[str, str] = {}

    for ord_idx, t_day in enumerate(decision_dates):
        t_dt = datetime.fromisoformat(decision_at_by_date[t_day])
        matured_any_cnt = 0
        matured_full_cnt = 0
        cum_matured_samples = 0
        max_any_dt = ""
        max_full_dt = ""
        partial_list: list[dict[str, Any]] = []

        for d, n_scoped, min_ts, max_ts, items in date_stats:
            if d >= t_day:
                break
            if min_ts > t_dt:
                continue
            if max_ts <= t_dt:
                matured_any_cnt += 1
                matured_full_cnt += 1
                cum_matured_samples += n_scoped
                max_any_dt = d
                max_full_dt = d
            else:
                mat_now = sum(1 for _sid, ts in items if ts <= t_dt)
                matured_any_cnt += 1
                cum_matured_samples += mat_now
                max_any_dt = d
                partial_list.append({"prior_decision_date": d, "matured_count": mat_now, "total_scoped_count": n_scoped})

        if partial_list and len(partial_boundary_examples) < 25:
            partial_boundary_examples.append({"decision_date": t_day, "boundaries": partial_list})

        is_ready = matured_any_cnt >= 20
        if is_ready:
            ready_count += 1
        rec = {
            "decision_date": t_day,
            "decision_at": decision_at_by_date[t_day],
            "decision_date_ordinal": str(ord_idx + 1),
            "top150_candidate_rows_on_date": str(total_on_date[t_day]),
            "scoped_label_rows_on_date": str(len(scoped_avail_by_date.get(t_day, []))),
            "matured_prior_decision_date_count": str(matured_any_cnt),
            "fully_matured_prior_decision_date_count": str(matured_full_cnt),
            "max_any_matured_prior_decision_date": max_any_dt,
            "max_fully_matured_prior_decision_date": max_full_dt,
            "partial_matured_boundary_dates_json": json.dumps(partial_list, ensure_ascii=False),
            "cumulative_matured_scoped_samples_at_T": str(cum_matured_samples),
            "w6_hedge_min20_matured_dates_ready": "1" if is_ready else "0",
            "recommended_w6_fallback_policy": "hedge_active_use_matured_ic_only" if is_ready else "fallback_to_equal_weights_warmup",
        }
        index_rows.append(rec)
        if t_day == "2025-07-15":
            row_20250715 = rec
        elif t_day == "2025-07-16":
            row_20250716 = rec

    p_0715 = json.loads(row_20250715["partial_matured_boundary_dates_json"])
    assert {"prior_decision_date": "2025-06-16", "matured_count": 146, "total_scoped_count": 147} in p_0715
    assert row_20250716["partial_matured_boundary_dates_json"] == "[]"
    assert row_20250716["max_fully_matured_prior_decision_date"] >= "2025-06-16"

    expert_manifest = {
        "schema_version": "baldr.arena.w2_expert_feature_availability.v3",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "oof_predictions_present": False,
        "requires_colab_round1_or_w2_execution": True,
        "upstream_dependencies": {
            "e0_e3_v7_matrix": "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v7/arena_cross_market_e0_e3_input_bundle_v7.zip",
            "w1_regime_v2_plus_2024_patch": [
                "output/ml_arena_w1_w5_market_regime_sidecar_20261111_v2/arena_w1_w5_market_regime_sidecar_v2.zip",
                "output/ml_arena_w1_w5_regime_2024_patch_20261111_v1/arena_w1_w5_regime_2024_patch_v1.zip",
            ],
            "w3_risk_labels_v1_plus_inc_v2": [
                "output/ml_arena_w3_risk_labels_20261111_v1/arena_w3_risk_labels_v1.zip",
                "output/ml_arena_w3_risk_labels_2024_increment_20261111_v2/arena_w3_risk_labels_2024_increment_v2.zip",
            ],
            "w4_core_factors_v1_plus_inc_v2": [
                "output/ml_arena_w4_universe_core_factors_20261111_v1/arena_w4_universe_core_factors_v1.zip",
                "output/ml_arena_w4_universe_core_factors_2024_increment_20261111_v2/arena_w4_universe_core_factors_2024_increment_v2.zip",
            ],
            "w5_stock_attributes_v1_plus_inc_v2": [
                "output/ml_arena_w5_stock_attributes_20261111_v1/arena_w5_stock_attributes_v1.zip",
                "output/ml_arena_w5_stock_attributes_2024_increment_20261111_v2/arena_w5_stock_attributes_2024_increment_v2.zip",
            ],
        },
        "expert_pools": [
            {
                "expert_family_id": "expert_momentum_price_volume",
                "status": "features_ready_in_e0_e3_v7_and_w4_inc_v2",
                "feature_sources": ["E0-E3 v7 local price/volume features (3,073d)", "W4 v1 + Inc v2 causal price/volume factors"],
                "oof_status": "pending_colab_training",
            },
            {
                "expert_family_id": "expert_short_horizon_reversal_liquidity",
                "status": "features_ready_in_e0_e3_v7_w4_w5_inc_v2",
                "feature_sources": ["W4 v1 + Inc v2 5d/10d reversal, turnover & amplitude", "W5 v1 + Inc v2 liquidity/vol attributes"],
                "oof_status": "pending_colab_training",
            },
            {
                "expert_family_id": "expert_cross_market_us_indices",
                "status": "features_ready_exploratory_pit_ineligible",
                "feature_sources": ["E0-E3 v7 20 US index columns (^GSPC, ^IXIC, ^SOX, ^DJI, ^RUT)"],
                "pit_caveat": "Yahoo index snapshot pit_eligibility=ineligible; exploratory ablation only.",
                "oof_status": "pending_colab_training",
            },
            {
                "expert_family_id": "expert_institutional_flow_t86_bfi82u",
                "status": "features_partially_available_regime_split_intraday_unknown",
                "feature_sources": ["v8/t86_liquid150_optional_features.csv.gz", "W1/W5 sidecar v2 BFI82U"],
                "pit_caveat": "bfi_cutoff_eligibility=unknown_intraday_publication_time; T86 sparse/unmatched in older sessions; legacy vs ex-dealer must never be spliced.",
                "oof_status": "pending_colab_training",
            },
            {
                "expert_family_id": "expert_monthly_revenue_yoy",
                "status": "features_optional_incomplete_pit",
                "feature_sources": ["v8/v12 monthly_revenue_yoy_bp_strict / announcement_date_proxy"],
                "pit_caveat": "Strict PIT revenue coverage incomplete.",
                "oof_status": "pending_colab_training",
            },
            {
                "expert_family_id": "expert_quarterly_fundamentals_pit",
                "status": "unavailable_blocked",
                "feature_sources": ["twstock.db fundamental_statement_items (2014-Q2..2024-Q1 all degraded, blank announced_date)"],
                "pit_caveat": "No formal historical PIT quarterly fundamentals available; do not enable until MOPS numeric PIT backfill succeeds.",
                "oof_status": "blocked_no_features",
            },
        ],
    }

    with ZipFile(W2_W6_V1_ZIP) as zv1:
        oof_bytes = zv1.read("schemas/oof_expert_predictions_schema.v1.json")
        w6_bytes = zv1.read("schemas/w6_hedge_weights_schema.v1.json")
        w5_bytes = zv1.read("schemas/w5_group_calibration_schema.v1.json")

    validator_code = '''"""Colab / Local W2 & W6 OOF 因果與結構驗證工具 (依 baldr.arena.w2_w6_oof_wiring_schema.v3，支援 E0-E3 v5/v6/v7)."""
from __future__ import annotations
import csv
from datetime import datetime
from pathlib import Path

REQUIRED_OOF_COLS = {
    "sample_id", "symbol", "decision_date", "decision_at",
    "label_available_at", "expert_id", "fold_id",
    "train_max_label_available_at", "y_pred_raw", "is_real_model_oof",
}

def validate_oof_csv(oof_csv_path: str | Path, matrix_sample_keys: set[str] | None = None) -> dict[str, object]:
    p = Path(oof_csv_path)
    seen: set[tuple[str, str]] = set()
    rows = 0
    experts: set[str] = set()
    with p.open("r", encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        if not r.fieldnames or not REQUIRED_OOF_COLS.issubset(r.fieldnames):
            raise ValueError(f"missing_required_oof_columns:{REQUIRED_OOF_COLS - set(r.fieldnames or [])}")
        for row in r:
            rows += 1
            if str(row["is_real_model_oof"]).strip().lower() != "true":
                raise ValueError(f"non_real_oof_row_detected:{row['sample_id']}")
            key = (row["sample_id"], row["expert_id"])
            if key in seen:
                raise ValueError(f"duplicate_oof_key:{key}")
            seen.add(key)
            experts.add(row["expert_id"])
            if matrix_sample_keys is not None and row["sample_id"] not in matrix_sample_keys:
                raise ValueError(f"unknown_sample_id:{row['sample_id']}")
            dec_at = datetime.fromisoformat(row["decision_at"])
            tr_max = datetime.fromisoformat(row["train_max_label_available_at"])
            if tr_max > dec_at:
                raise ValueError(f"causal_leakage_in_oof_fold:{row['sample_id']}:train_max={tr_max}>dec={dec_at}")
    if rows == 0:
        raise ValueError("empty_oof_file")
    return {"status": "passed", "rows": rows, "experts": sorted(experts)}
'''

    index_bytes = _csv_gzip_bytes(INDEX_FIELDS, index_rows)
    expert_bytes = (json.dumps(expert_manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    val_bytes = validator_code.encode("utf-8")

    partial_cnt = sum(1 for r in index_rows if r["partial_matured_boundary_dates_json"] != "[]")
    manifest = {
        "schema_version": "baldr.arena.w2_w6_oof_wiring_schema.v3",
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "schema_and_causal_maturity_index_only_no_fake_oof_aligned_to_e0_e3_v7",
        "oof_predictions_included": False,
        "parent_w2_w6_v1_sha256": EXPECTED_V1_SHA,
        "parent_w2_w6_v2_sha256": EXPECTED_V2_SHA,
        "e0_e3_v7_sha256": e7_sha,
        "verified_boundary_correction": {
            "sample_id": obs_4763_meta["sample_id"],
            "raw_label_available_at": obs_4763_meta["label_available_at"],
            "decision_date_2025_07_15_1500_partial": row_20250715["partial_matured_boundary_dates_json"],
            "decision_date_2025_07_16_1500_partial": row_20250716["partial_matured_boundary_dates_json"],
            "correction_note": "Maintained verified wording: at 2025-07-15 15:00+08:00, prior date 2025-06-16 is 146/147 matured (observed-4763-2025-06-16 matures at 2025-07-15T23:59:59+08:00); by 2025-07-16 15:00+08:00 all 147/147 are matured.",
        },
        "counts": {
            "decision_dates": len(index_rows),
            "e0_e3_v7_total_rows": sum(total_on_date.values()),
            "e0_e3_v7_scoped_candidate_rows": sum(len(v) for v in scoped_avail_by_date.values()),
            "w6_min20_matured_dates_ready_count": ready_count,
            "partial_boundary_decision_dates_count": partial_cnt,
            "partial_boundary_examples": partial_boundary_examples[:10],
        },
        "artifacts": {
            "w6_causal_maturity_date_index.csv.gz": {"sha256": sha256_bytes(index_bytes), "rows": len(index_rows), "columns": list(INDEX_FIELDS)},
            "w2_expert_feature_availability_manifest.json": {"sha256": sha256_bytes(expert_bytes)},
            "schemas/oof_expert_predictions_schema.v1.json": {"sha256": sha256_bytes(oof_bytes)},
            "schemas/w6_hedge_weights_schema.v1.json": {"sha256": sha256_bytes(w6_bytes)},
            "schemas/w5_group_calibration_schema.v1.json": {"sha256": sha256_bytes(w5_bytes)},
            "validate_oof_and_wiring.py": {"sha256": sha256_bytes(val_bytes)},
        },
    }
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    quality_md = "\n".join([
        "# W2／W6 OOF 接線契約與因果成熟索引 v3 品質報告（對齊 E0–E3 v7）",
        "",
        f"- 基於 `E0–E3 v7`（**`3,073`** 個決策日、**`460,950`** 總列、**`454,426`** scoped 標籤候選 — 含 2023-12 端點解鎖 +905 與 2024-01-02..01-23 重建名單淨 +135）逐日重算 `label_available_at <= decision_at(T)`。",
        f"- W6 Hedge 達至少 20 個已成熟前序決策日：**`{ready_count:,}/{len(index_rows):,}`** 日。",
        f"- 延續已更正邊界表述：`observed-4763-2025-06-16` 的 `label_available_at` 為 `2025-07-15T23:59:59+08:00`（`2025-07-15 15:00` 為 `146/147`、`2025-07-16 15:00` 為 `147/147`）；共 **`{partial_cnt}`** 個部分邊界決策日。",
        "- **絕無任何合成或假造的 OOF 預測／IC 數值**；`W2/W6 v1` 與 `v2` 完整保留不動。",
    ]) + "\n"
    readme_md = "\n".join([
        "# Arena W2/W6 OOF & Causal IC Wiring Schema v3",
        "",
        "對齊 `E0–E3 v7`（460,950 列 / 454,426 scoped）與 `W1-W5` 最新 v2 增量包；保留 `v1`/`v2` 為歷史版本。",
    ]) + "\n"

    OUTPUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{OUTPUT_DIR.name}.", dir=OUTPUT_DIR.parent))
    try:
        zip_path = staging / OUTPUT_ZIP.name
        members = {
            "w6_causal_maturity_date_index.csv.gz": index_bytes,
            "w2_expert_feature_availability_manifest.json": expert_bytes,
            "schemas/oof_expert_predictions_schema.v1.json": oof_bytes,
            "schemas/w6_hedge_weights_schema.v1.json": w6_bytes,
            "schemas/w5_group_calibration_schema.v1.json": w5_bytes,
            "validate_oof_and_wiring.py": val_bytes,
            "manifest.json": manifest_bytes,
            "quality_report.md": quality_md.encode("utf-8"),
            "README.md": readme_md.encode("utf-8"),
        }
        with ZipFile(zip_path, "x", compression=ZIP_DEFLATED, compresslevel=9) as zf:
            for name, payload in members.items():
                info = ZipInfo(name, date_time=(2026, 11, 11, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                zf.writestr(info, payload, compress_type=ZIP_DEFLATED, compresslevel=9)
        with ZipFile(zip_path) as chk:
            assert chk.testzip() is None
        zip_sha = sha256_file(zip_path)
        (staging / f"{OUTPUT_ZIP.name}.sha256").write_text(f"{zip_sha}  {OUTPUT_ZIP.name}\n", encoding="ascii", newline="\n")
        (staging / "manifest.json").write_bytes(manifest_bytes)
        (staging / "quality_report.md").write_text(quality_md, encoding="utf-8", newline="\n")
        (staging / "README.md").write_text(readme_md, encoding="utf-8", newline="\n")
        if OUTPUT_DIR.exists():
            raise FileExistsError(OUTPUT_DIR)
        os.replace(staging, OUTPUT_DIR)
        print(f"Step C4 COMPLETE: {OUTPUT_ZIP} ({OUTPUT_ZIP.stat().st_size:,} bytes, sha256={zip_sha}, dates={len(index_rows)}, scoped=454426, ready={ready_count})")
        return 0
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
