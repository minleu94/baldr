"""建置 W2／W6 OOF 接線契約、因果標籤成熟索引與驗證器封包 v1。

嚴格遵守不以假資料冒充真實模型 OOF 預測之原則：
本包不產生任何模型預測值或假 IC，僅提供：
1. 由真實 E0–E3 v5（453,450 列 / 445,867 scoped 標籤候選）依
   `label_available_at <= decision_at(T)` 計算之逐日因果成熟對照索引
   （自動偵測並警示如 `observed-4763-2025-06-16` 於 23:59:59+08:00 才成熟之部分成熟邊界）；
2. W2 多專家家族特徵可用性與缺失狀態清冊；
3. W2 OOF 預測、W5 分組校準與 W6 延遲回饋 Hedge 權重輸出 JSON Schema 與驗證規約。
"""

from __future__ import annotations

import csv
from collections import defaultdict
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
E0_E3_V5_ARCHIVE = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip"
EXPECTED_E5_SHA256 = "69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74"

OUTPUT_DIR = ROOT / "output/ml_arena_w2_w6_oof_wiring_schema_20261111_v1"
OUTPUT_ZIP = OUTPUT_DIR / "arena_w2_w6_oof_wiring_schema_v1.zip"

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


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _csv_gzip_bytes(fieldnames: tuple[str, ...], rows: list[dict[str, str]]) -> bytes:
    raw = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
        with io.TextIOWrapper(gz, encoding="utf-8", newline="", write_through=True) as text:
            w = csv.DictWriter(text, fieldnames=fieldnames, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
    return raw.getvalue()


def build() -> dict[str, Any]:
    if OUTPUT_DIR.exists():
        raise FileExistsError(f"refusing_to_overwrite:{OUTPUT_DIR}")
    if not E0_E3_V5_ARCHIVE.is_file():
        raise FileNotFoundError(E0_E3_V5_ARCHIVE)
    if _sha256_file(E0_E3_V5_ARCHIVE) != EXPECTED_E5_SHA256:
        raise ValueError("e0_e3_v5_hash_mismatch")

    # 讀取真實 E0-E3 v5 sample_id 與 label_available_at
    total_on_date: dict[str, int] = defaultdict(int)
    decision_at_by_date: dict[str, str] = {}
    scoped_avail_by_date: dict[str, list[tuple[str, datetime]]] = defaultdict(list)

    with ZipFile(E0_E3_V5_ARCHIVE) as e5:
        with e5.open("arena_cross_market_e0_e3_model_matrix.csv.gz") as raw:
            with gzip.GzipFile(fileobj=raw, mode="rb") as gz:
                for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                    day = row["decision_date"].strip()
                    dat_str = row["decision_at"].strip()
                    total_on_date[day] += 1
                    decision_at_by_date[day] = dat_str
                    avail_str = (row.get("label_available_at") or "").strip()
                    target_str = (row.get("forward_excess_return_total_return_bp") or "").strip()
                    if target_str != "" and avail_str != "":
                        scoped_avail_by_date[day].append((row["sample_id"], datetime.fromisoformat(avail_str)))

    decision_dates = sorted(decision_at_by_date)
    if len(decision_dates) != 3023:
        raise ValueError(f"unexpected_decision_date_count:{len(decision_dates)}")

    # 預先整理每個歷史決策日 t 的最小與最大 label_available_at（加快 O(D log D) 掃描同時逐日檢驗部分成熟邊界）
    date_stats: list[tuple[str, int, datetime, datetime, list[tuple[str, datetime]]]] = []
    for d in decision_dates:
        items = scoped_avail_by_date.get(d, [])
        if items:
            ts_list = [ts for _sid, ts in items]
            date_stats.append((d, len(items), min(ts_list), max(ts_list), items))

    index_rows: list[dict[str, str]] = []
    partial_boundary_examples: list[dict[str, Any]] = []
    ready_count = 0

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
        index_rows.append({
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
        })

    expert_manifest = {
        "schema_version": "baldr.arena.w2_expert_feature_availability.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "oof_predictions_present": False,
        "requires_colab_round1_or_w2_execution": True,
        "upstream_dependencies": {
            "w1_regime_features": "output/ml_arena_w1_w5_market_regime_sidecar_20261111_v2/arena_w1_w5_market_regime_sidecar_v2.zip",
            "w3_risk_labels": "output/ml_arena_w3_risk_labels_20261111_v1/arena_w3_risk_labels_v1.zip",
            "w4_universe_core_factors": "output/ml_arena_w4_universe_core_factors_20261111_v1/arena_w4_universe_core_factors_v1.zip",
            "w5_stock_attributes": "output/ml_arena_w5_stock_attributes_20261111_v1/arena_w5_stock_attributes_v1.zip",
            "e0_e3_v5_matrix": "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip",
        },
        "expert_pools": [
            {
                "expert_family_id": "expert_momentum_price_volume",
                "status": "features_ready_in_e0_e3_v5_and_w4",
                "feature_sources": ["E0-E3 v5 local price/volume features", "W4 multi-horizon causal price/volume factors"],
                "oof_status": "pending_colab_training",
            },
            {
                "expert_family_id": "expert_short_horizon_reversal_liquidity",
                "status": "features_ready_in_e0_e3_v5_w4_and_w5",
                "feature_sources": ["W4 5d/10d reversal, turnover & amplitude", "W5 liquidity/vol attributes"],
                "oof_status": "pending_colab_training",
            },
            {
                "expert_family_id": "expert_cross_market_us_indices",
                "status": "features_ready_exploratory_pit_ineligible",
                "feature_sources": ["E0-E3 v5 20 US index columns (^GSPC, ^IXIC, ^SOX, ^DJI, ^RUT)"],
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

    oof_schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Baldr Arena W2/W6 Expert OOF Predictions Contract v1",
        "type": "object",
        "required": [
            "sample_id",
            "symbol",
            "decision_date",
            "decision_at",
            "label_available_at",
            "expert_id",
            "fold_id",
            "train_max_label_available_at",
            "y_pred_raw",
            "y_pred_cs_rank_pct",
            "is_real_model_oof",
        ],
        "properties": {
            "sample_id": {"type": "string"},
            "symbol": {"type": "string"},
            "decision_date": {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
            "decision_at": {"type": "string"},
            "label_available_at": {"type": "string"},
            "expert_id": {"type": "string"},
            "fold_id": {"type": "string"},
            "train_max_label_available_at": {"type": "string"},
            "y_pred_raw": {"type": "number"},
            "y_pred_cs_rank_pct": {"type": "number", "minimum": 0.0, "maximum": 1.0},
            "is_real_model_oof": {"type": "boolean", "const": True},
        },
        "causal_invariants": [
            "train_max_label_available_at <= decision_at for every row in validation fold",
            "OOF rows join 1-to-1 on (sample_id, expert_id) against E0-E3 v5",
            "Never include rows with missing/unresolved target inside supervised training fit",
        ],
    }

    w6_hedge_schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Baldr Arena W6 Delayed-Feedback Hedge Weights Contract v1",
        "type": "object",
        "required": [
            "decision_date",
            "decision_at",
            "max_matured_prior_decision_date_used",
            "matured_prior_dates_used_count",
            "expert_id",
            "weight_decimal_or_float",
            "cumulative_matured_rank_ic_mean",
            "fallback_mode",
        ],
        "causal_invariants": [
            "Only prior decision_date samples where label_available_at <= decision_at(T) may contribute reward/IC at date T",
            "When matured_prior_dates_used_count < min_warmup_dates (20), fallback_mode MUST be 'equal_weight_warmup'",
            "Weights across active experts sum to 1.0 within 1e-9",
        ],
    }

    w5_calib_schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Baldr Arena W5 Conditional Calibration Output Contract v1",
        "type": "object",
        "required": [
            "fold_id",
            "decision_date",
            "regime_bucket",
            "stock_attribute_family",
            "stock_attribute_tercile",
            "sample_count_in_bucket",
            "raw_pred_mean",
            "calibrated_pred_mean",
            "calibration_status",
        ],
        "notes": "stock_attribute_family must explicitly distinguish 'historical_market_cap' vs 'liquidity_turnover20' vs 'volatility20' and never relabel liquidity/vol as market cap.",
    }

    validator_code = '''"""Colab / Local W2 & W6 OOF 因果與結構驗證工具 (依 baldr.arena.w2_w6_oof_wiring_schema.v1)."""
from __future__ import annotations
import csv
from datetime import datetime
import json
from pathlib import Path

REQUIRED_OOF_COLS = {
    "sample_id", "symbol", "decision_date", "decision_at",
    "label_available_at", "expert_id", "fold_id",
    "train_max_label_available_at", "y_pred_raw", "is_real_model_oof",
}

def validate_oof_csv(oof_csv_path: str | Path, e5_sample_keys: set[str] | None = None) -> dict[str, object]:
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
            if e5_sample_keys is not None and row["sample_id"] not in e5_sample_keys:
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
    index_sha = _sha256_bytes(index_bytes)
    expert_bytes = (json.dumps(expert_manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    oof_bytes = (json.dumps(oof_schema, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    w6_bytes = (json.dumps(w6_hedge_schema, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    w5_bytes = (json.dumps(w5_calib_schema, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    val_bytes = validator_code.encode("utf-8")

    manifest = {
        "schema_version": "baldr.arena.w2_w6_oof_wiring_schema.v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "schema_and_causal_maturity_index_only_no_fake_oof",
        "oof_predictions_included": False,
        "e0_e3_v5_sha256": EXPECTED_E5_SHA256,
        "counts": {
            "decision_dates": len(index_rows),
            "w6_min20_matured_dates_ready_count": ready_count,
            "partial_boundary_decision_dates_count": sum(1 for r in index_rows if r["partial_matured_boundary_dates_json"] != "[]"),
            "partial_boundary_examples": partial_boundary_examples[:10],
        },
        "artifacts": {
            "w6_causal_maturity_date_index.csv.gz": {"sha256": index_sha, "rows": len(index_rows), "columns": list(INDEX_FIELDS)},
            "w2_expert_feature_availability_manifest.json": {"sha256": _sha256_bytes(expert_bytes)},
            "schemas/oof_expert_predictions_schema.v1.json": {"sha256": _sha256_bytes(oof_bytes)},
            "schemas/w6_hedge_weights_schema.v1.json": {"sha256": _sha256_bytes(w6_bytes)},
            "schemas/w5_group_calibration_schema.v1.json": {"sha256": _sha256_bytes(w5_bytes)},
            "validate_oof_and_wiring.py": {"sha256": _sha256_bytes(val_bytes)},
        },
    }
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    quality_md = "\n".join([
        "# W2／W6 OOF 接線契約與因果成熟索引 v1 品質報告",
        "",
        f"- 基於 `E0–E3 v5`（`3,023` 決策日、`445,867` scoped 標籤候選）逐日計算 `label_available_at <= decision_at(T)`。",
        f"- W6 Hedge 達至少 20 個已成熟前序決策日：`{ready_count:,}/{len(index_rows):,}` 日；前導暖機期間明確規範回退等權重。",
        f"- 偵測並保留部分成熟邊界（例如 `2025-07-16` 15:00 時 `2025-06-16` 有 1 筆 `4763` 延至 `23:59:59+08:00` 才成熟，絕不提前漏用），共 `{manifest['counts']['partial_boundary_decision_dates_count']}` 個決策日具部分邊界紀錄。",
        "- **絕無任何合成或假造的 OOF 預測／IC 數值**；所有預測與權重軌跡必須在 Colab 執行真實模型訓練後產出並通過 `validate_oof_and_wiring.py`。",
    ]) + "\n"
    readme_md = "\n".join([
        "# Arena W2/W6 OOF & Causal IC Wiring Schema v1",
        "",
        "本包專供 Colab / 本機協調 W2（多專家動態門控）與 W6（延遲回饋 Online Hedge）。",
        "請依 `w6_causal_maturity_date_index.csv.gz` 查核每個決策日 `T` 真正已成熟的歷史樣本範圍，",
        "並用 `validate_oof_and_wiring.py` 檢驗 Colab 產出的真實 OOF CSV。",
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
        with ZipFile(zip_path) as check_zf:
            bad = check_zf.testzip()
            if bad is not None:
                raise RuntimeError(f"zip_crc_error:{bad}")
        zip_sha = _sha256_file(zip_path)
        (staging / f"{OUTPUT_ZIP.name}.sha256").write_text(f"{zip_sha}  {OUTPUT_ZIP.name}\n", encoding="ascii", newline="\n")
        (staging / "manifest.json").write_bytes(manifest_bytes)
        (staging / "quality_report.md").write_text(quality_md, encoding="utf-8", newline="\n")
        (staging / "README.md").write_text(readme_md, encoding="utf-8", newline="\n")
        receipt = {
            "status": "built_w2_w6_oof_wiring_schema_v1",
            "output_zip": str(OUTPUT_ZIP.relative_to(ROOT)).replace("\\", "/"),
            "output_zip_sha256": zip_sha,
            "output_zip_bytes": zip_path.stat().st_size,
            "decision_dates": len(index_rows),
            "partial_boundary_decision_dates": manifest["counts"]["partial_boundary_decision_dates_count"],
        }
        (staging / "build_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if OUTPUT_DIR.exists():
            raise FileExistsError(OUTPUT_DIR)
        os.replace(staging, OUTPUT_DIR)
        print(json.dumps(receipt, ensure_ascii=False), flush=True)
        return receipt
    except BaseException:
        if staging.exists():
            shutil.rmtree(staging)
        raise


if __name__ == "__main__":
    build()
