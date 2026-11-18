"""本機同測試樣本比較：「價量 E0 (10 特徵)」vs「價量 E0 + MOPS 公告特徵 (14 特徵)」。

嚴格遵守時間可得性原則：
1. 僅取 MOPS v1/v2 均完整覆蓋 2024 全年之固定 20 檔中 11 檔標的
   (2308, 2313, 2327, 2330, 2344, 2367, 2408, 3017, 3037, 3189, 3715)
   於 2024-01-02..2024-12-31 之樣本；缺公告覆蓋之區間維持未知不納入。
2. 每筆 MOPS 公告依官方 `published_at_taipei <= decision_at` (當日 15:00:00+08:00)
   計算滾動公告特徵 (`mops_count_5d`, `mops_count_20d`, `mops_action_count_20d`,
   `mops_correction_count_20d`)；回溯擷取時間 `fetched_at_utc` 另存於收據。
3. 時間切分：訓練 `2024-01-02..2024-08-30`，嚴格 purge (`exit_date < 2024-10-01`
   且 `label_available_at < 2024-10-01T15:00:00+08:00`)，測試 `2024-10-01..2024-12-31`。
4. 使用同一批測試樣本比較 `EqualWeight_AllUniverse`、`FirstNBySymbol_Baseline`、
   `Momentum20_Simple_Rule`、`Ridge` 與 `HistGradientBoosting` (`top_n=3`)。
"""

from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import gzip
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

import numpy as np

COLAB_DIR = Path(__file__).resolve().parents[2] / "colab_distribution"
if str(COLAB_DIR) not in sys.path:
    sys.path.insert(0, str(COLAB_DIR))

from baldr_arena.e0_v2_experiment_runner import (  # noqa: E402
    _evaluate_fold_predictions,
    _fit_and_predict_model,
    load_e0_v2_dataset,
)
from baldr_arena.e0_e3_v7_experiment_runner import get_v7_corrected_cpu_models  # noqa: E402

MOPS_COVERED_11_SYMBOLS = {
    "2308", "2313", "2327", "2330", "2344", "2367", "2408", "3017", "3037", "3189", "3715"
}
ACTION_CODES = {"M06", "M11", "M14", "M35", "M36", "M42"}
TAIPEI_TZ = timezone(timedelta(hours=8))


def load_mops_events_for_2024() -> tuple[dict[str, list[tuple[datetime, str, bool]]], int]:
    paths = [
        Path("output/tasks/ml-arena-first-price-20261117/mops_events_v1/mops_events_normalized_v1.csv"),
        Path("output/tasks/ml-arena-first-price-20261117/mops_events_v2/mops_events_normalized_v2.csv"),
    ]
    seen_uids: set[str] = set()
    by_sym: dict[str, list[tuple[datetime, str, bool]]] = {}
    total = 0
    for p in paths:
        with p.open("r", encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                uid = r["event_uid"]
                if uid in seen_uids:
                    continue
                seen_uids.add(uid)
                total += 1
                cid = r["company_id"]
                if cid not in MOPS_COVERED_11_SYMBOLS:
                    continue
                pub_dt = datetime.fromisoformat(r["published_at_taipei"])
                is_corr = r.get("is_correction_subject", "").casefold() == "true"
                by_sym.setdefault(cid, []).append((pub_dt, r["an_code"], is_corr))
    for cid in by_sym:
        by_sym[cid].sort(key=lambda x: x[0])
    return by_sym, total


def compute_mops_features(
    by_sym: dict[str, list[tuple[datetime, str, bool]]],
    symbol: str,
    decision_date: str,
) -> list[int]:
    dec_dt = datetime.fromisoformat(f"{decision_date}T15:00:00+08:00")
    win_5d = dec_dt - timedelta(days=5)
    win_20d = dec_dt - timedelta(days=20)
    c5 = 0
    c20 = 0
    act20 = 0
    corr20 = 0
    for pub_dt, an_code, is_corr in by_sym.get(symbol, []):
        if pub_dt > dec_dt:
            break
        if pub_dt > win_5d:
            c5 += 1
        if pub_dt > win_20d:
            c20 += 1
            if an_code in ACTION_CODES:
                act20 += 1
            if is_corr:
                corr20 += 1
    return [c5, c20, act20, corr20]


def main() -> None:
    base_dir = Path("output/tasks/ml-arena-first-price-20261117/e0_fixed20_dev_bundle_v1")
    dataset = load_e0_v2_dataset(
        data_path=base_dir / "e0_fixed20_dev_bundle_v1.zip",
        evidence_dir=base_dir / "evidence",
        expected_sha256="afd9a2da3384be435b4c8a8aafc36567b20a6635a00f569e8d150fbb5a5f58ff",
    )
    by_sym, mops_total = load_mops_events_for_2024()

    # 篩選 2024 年且在 11 檔 MOPS 覆蓋名單內之樣本
    all_dates = np.asarray(dataset.decision_dates)
    all_syms = np.asarray(dataset.symbols)
    all_exits = np.asarray(dataset.exit_dates)
    in_scope = np.isin(all_syms, sorted(MOPS_COVERED_11_SYMBOLS)) & np.char.startswith(all_dates, "2024-")

    test_start = "2024-10-01"
    test_start_ts = int(datetime.fromisoformat(f"{test_start}T15:00:00+08:00").timestamp())

    train_mask = (
        in_scope
        & (all_dates < test_start)
        & dataset.usable_label_mask
        & (all_exits < test_start)
        & (dataset.label_available_at_ts < test_start_ts)
    )
    purged_mask = in_scope & (all_dates < test_start) & dataset.usable_label_mask & (~train_mask)
    test_mask = in_scope & (all_dates >= test_start) & dataset.ex_ante_candidate_mask

    train_idx = np.flatnonzero(train_mask)
    test_idx = np.flatnonzero(test_mask)
    purged_count = int(np.sum(purged_mask))

    # 計算嚴格 PIT MOPS 特徵矩陣
    mops_feats_all = np.zeros((dataset.total_rows, 4), dtype=np.int64)
    for idx in np.concatenate([train_idx, test_idx]).tolist():
        mops_feats_all[idx] = compute_mops_features(by_sym, dataset.symbols[idx], dataset.decision_dates[idx])

    x_e0_train = dataset.features[train_idx]
    x_e0_test = dataset.features[test_idx]
    x_mops_train = np.hstack([x_e0_train, mops_feats_all[train_idx]])
    x_mops_test = np.hstack([x_e0_test, mops_feats_all[test_idx]])
    y_train = dataset.target_bp[train_idx]

    top_n = 3
    models = get_v7_corrected_cpu_models(seed=42)

    # 基準（共用測試集）
    eq_scores = np.zeros(test_idx.size, dtype=np.float64)
    first_n_eval = _evaluate_fold_predictions(dataset=dataset, test_idx=test_idx, scores=eq_scores, top_n=top_n)
    all_cnt = int(test_idx.size)
    all_miss = int(np.sum(~dataset.usable_label_mask[test_idx]))
    eq_all_eval = {
        **first_n_eval,
        "top_n": all_cnt,
        "mean_top_n_gross_excess_bp": first_n_eval["mean_equal_weight_gross_excess_bp"],
        "mean_top_n_net58_5bp_ref_excess_bp": str(
            (Decimal(first_n_eval["mean_equal_weight_gross_excess_bp"]) - Decimal("58.50")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        ),
        "top_n_selected_slots": all_cnt,
        "top_n_missing_label_count": all_miss,
        "top_n_missing_label_rate": float((Decimal(all_miss) / Decimal(all_cnt)).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)),
    }
    mom_eval = _evaluate_fold_predictions(
        dataset=dataset, test_idx=test_idx, scores=x_e0_test[:, 0].astype(np.float64), top_n=top_n
    )

    results_e0: dict[str, Any] = {}
    results_e0_mops: dict[str, Any] = {}
    for spec in models:
        pred_e0 = _fit_and_predict_model(spec, x_e0_train, y_train, x_e0_test)
        results_e0[spec.model_id] = _evaluate_fold_predictions(
            dataset=dataset, test_idx=test_idx, scores=pred_e0, top_n=top_n
        )
        pred_mops = _fit_and_predict_model(spec, x_mops_train, y_train, x_mops_test)
        results_e0_mops[spec.model_id] = _evaluate_fold_predictions(
            dataset=dataset, test_idx=test_idx, scores=pred_mops, top_n=top_n
        )

    report = {
        "schema_version": "baldr.e0_vs_e0_mops_2024_comparison.v1",
        "mops_unique_events_reused": mops_total,
        "cohort_symbols": sorted(MOPS_COVERED_11_SYMBOLS),
        "scope": {
            "train_dates": len(set(all_dates[train_idx].tolist())),
            "train_rows": int(train_idx.size),
            "purged_rows": purged_count,
            "test_dates": len(set(all_dates[test_idx].tolist())),
            "test_candidate_rows": int(test_idx.size),
            "test_missing_label_rows": all_miss,
            "top_n": top_n,
        },
        "baselines": {
            "EqualWeight_AllUniverse": eq_all_eval,
            "FirstNBySymbol_Baseline": first_n_eval,
            "Momentum20_Simple_Rule": mom_eval,
        },
        "E0_price_only_10_features": results_e0,
        "E0_plus_MOPS_14_features": results_e0_mops,
        "formal_eligible_rows": 0,
        "2025_policy": "development_only",
    }
    out_path = base_dir / "e0_vs_e0_mops_2024_11sym_scorecard.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
