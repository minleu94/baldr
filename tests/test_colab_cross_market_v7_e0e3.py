"""測試 Baldr E0–E3 v7 跨市場真實資料載入器與方法論修正版 Walk-Forward 實驗執行器。

涵蓋 Codex 審查要求之所有 P0 / P1 防呆測試：
1. 【P0 反例測試】抓出「依未來標籤篩選後才排名」的事後選樣偏誤（確認先對完整候選母體排名選 Top-20，缺標籤不補 0、不拿第 21 名遞補）。
2. 【P0 樹模型內部切分測試】確認 HistGradientBoostingRegressor 明確設定 early_stopping=False，在 >10,000 列樣本下不啟用隨機內部驗證切分。
3. 【P0 初始訓練窗 >= 5 年測試】確認 2018、2019 測試折因初始訓練未滿 5 年被拒絕，正式折自 fold-2020（5.65 年）起算。
4. 【P0 905 筆 factor-1 假設標籤納入 vs 排除測試】確認排除 905 筆標籤時，決策日 150 檔事前候選母體不變，僅事後評估標籤轉為 missing。
5. 【P1 逐股預測輸出重算與 Checkpoint Identity 測試】確認可由 .csv.gz 100% 重算每日 Rank IC 與 Top-20 指標，且設定或 run_id 改變時拒絕復用舊 checkpoint。
"""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
import pytest
from sklearn.ensemble import HistGradientBoostingRegressor

REPO_ROOT = Path(__file__).resolve().parents[1]
COLAB_DIST = REPO_ROOT / "colab_distribution"
if str(COLAB_DIST) not in sys.path:
    sys.path.insert(0, str(COLAB_DIST))

from baldr_arena.cross_market_v7_loader import (  # noqa: E402
    EXPECTED_BUNDLE_V7_SHA256,
    FACTOR_ONE_905_ORIGIN,
    KNOWN_LATE_MATURITY_SAMPLE_ID,
    SENTINEL_MISSING_TARGET_BP,
    load_cross_market_v7_bundle,
)
from baldr_arena.e0_e3_v7_experiment_runner import (  # noqa: E402
    CheckpointIdentityMismatchError,
    V7CheckpointManager,
    V7GroupModelFoldCheckpoint,
    _compute_v7_daily_records_payload_sha256,
    _fit_and_predict_v7_fold,
    build_v7_purged_walk_forward_folds,
    compute_v7_runner_code_sha256,
    evaluate_daily_ex_ante_candidates,
    get_v7_corrected_cpu_models,
    recompute_daily_records_from_predictions_csv_gz,
    run_v7_real_data_smoke_test,
    summarize_v7_daily_records,
    write_fold_predictions_csv_gz,
)

V7_ZIP_PATH = (
    REPO_ROOT
    / "output"
    / "ml_arena_cross_market_e0_e3_input_bundle_20261111_v7"
    / "arena_cross_market_e0_e3_input_bundle_v7.zip"
)


def test_counterexample_catches_ex_post_label_filtering_before_ranking() -> None:
    """【P0 反例測試】驗證必須先對完整事前候選母體排名選出 Top-20，不得先篩出有標籤股票再選 Top-20。

    反例構造：
    - 某決策日共有 25 檔事前可選候選股票（SYM_01 .. SYM_25），預測分數由高到低為 2500, 2400, ..., 100。
    - 其中事前排名第 1 名（SYM_01）與第 5 名（SYM_05）在未來持有期間因未解公司行動而「缺少事後標籤」。
    - 事前排名第 21 名（SYM_21）與第 22 名（SYM_22）則有極高事後報酬（+9999 bp）。
    - 若錯誤採用「先篩出有標籤股票再選 Top-20（事後選樣）」，SYM_01 與 SYM_05 會被事先剔除，
      導致 SYM_21 與 SYM_22 被遞補進 Top-20，且宣稱 Top-20 20 檔全部有標籤、虚增 Top-20 報酬。
    - 正確的事前選樣實作 `evaluate_daily_ex_ante_candidates` 必須：
      1. 對全部 25 檔候選股賦予 ex_ante_rank 1..25；
      2. 固定選出 SYM_01..SYM_20 為 Ex-Ante Top-20（SYM_21、SYM_22 的 in_ex_ante_top_n 必須為 False）；
      3. 報告 top_n_missing_label_count == 2、top_n_labeled_count == 18、top_n_missing_symbols == ('SYM_01', 'SYM_05')；
      4. 不得將 SYM_01、SYM_05 的缺標籤補 0，也不得將 SYM_21、SYM_22 遞補進 Top-20 平均報酬。
    """
    n_cand = 25
    decision_date = "2023-12-15"
    sample_ids = [f"observed-SYM_{i:02d}-{decision_date}" for i in range(1, n_cand + 1)]
    symbols = [f"SYM_{i:02d}" for i in range(1, n_cand + 1)]
    pred_scores = np.array([(n_cand + 1 - i) * 100 for i in range(1, n_cand + 1)], dtype=np.int64)

    # 預設每檔有 +100 bp 報酬，但第 1 名與第 5 名缺事後標籤，第 21、22 名有 +9999 bp 極端報酬
    usable_flags = np.ones(n_cand, dtype=bool)
    usable_flags[0] = False  # SYM_01 (Ex-ante Rank 1) missing label
    usable_flags[4] = False  # SYM_05 (Ex-ante Rank 5) missing label

    actual_returns_bp = np.full(n_cand, 100, dtype=np.int64)
    actual_returns_bp[0] = SENTINEL_MISSING_TARGET_BP
    actual_returns_bp[4] = SENTINEL_MISSING_TARGET_BP
    actual_returns_bp[20] = 9999  # SYM_21 (Ex-ante Rank 21) should NEVER be backfilled into Top-20
    actual_returns_bp[21] = 9999  # SYM_22 (Ex-ante Rank 22) should NEVER be backfilled into Top-20

    bundle_statuses = [
        "scoped_label_candidate" if bool(usable_flags[i]) else "unresolved_sample"
        for i in range(n_cand)
    ]
    origins = [
        "existing_persisted_20d_label" if bool(usable_flags[i]) else "unresolved_rights_terms_or_endpoint_blocked"
        for i in range(n_cand)
    ]

    daily_metric, sample_rows = evaluate_daily_ex_ante_candidates(
        decision_date=decision_date,
        sample_ids=sample_ids,
        symbols=symbols,
        predicted_scores_micro_bp=pred_scores,
        usable_label_flags=usable_flags,
        actual_returns_bp_nullable=actual_returns_bp,
        bundle_label_statuses=bundle_statuses,
        scoped_label_origins=origins,
        top_n=20,
    )

    # 計算「錯誤的事後篩選再排名」會得出的虛假結果作為反例對照
    buggy_labeled_returns = [int(actual_returns_bp[i]) for i in range(n_cand) if bool(usable_flags[i])]
    buggy_ex_post_top20_mean = int(round(float(np.mean(buggy_labeled_returns[:20]))))
    # 若錯誤把缺標籤補 0 會得出的結果
    buggy_zero_fill_top20_mean = int(round((18 * 100 + 2 * 0) / 20.0))

    assert buggy_ex_post_top20_mean == 1090  # 因遞補了 SYM_21, SYM_22 (+9999 bp) 而嚴重膨脹
    assert buggy_zero_fill_top20_mean == 90  # 因補 0 而失真

    # 驗證正確的事前排名與缺標籤揭露
    assert daily_metric.candidate_count == 25
    assert daily_metric.labeled_count == 23
    assert daily_metric.missing_label_count == 2
    assert daily_metric.label_coverage_ratio == "0.9200"
    assert daily_metric.top_n_selected_count == 20
    assert daily_metric.top_n_labeled_count == 18
    assert daily_metric.top_n_missing_label_count == 2
    assert daily_metric.top_n_missing_symbols == ("SYM_01", "SYM_05")

    # 驗證 Top-20 平均報酬僅在 Top-20 內有標籤的 18 檔上計算（100 bp），既非遞補後的 1090 bp，也非補 0 的 90 bp
    assert daily_metric.top_n_observed_gross_return_bp == 100
    assert daily_metric.top_n_observed_gross_return_bp != buggy_ex_post_top20_mean
    assert daily_metric.top_n_observed_gross_return_bp != buggy_zero_fill_top20_mean

    # 驗證逐股輸出排名：SYM_01 為第 1 名且屬於 Top-20（但 eval_label_status='missing'），SYM_21 為第 21 名且不屬於 Top-20
    row_by_symbol = {r.symbol: r for r in sample_rows}
    assert row_by_symbol["SYM_01"].ex_ante_rank == 1
    assert row_by_symbol["SYM_01"].in_ex_ante_top_n is True
    assert row_by_symbol["SYM_01"].eval_label_status == "missing"
    assert row_by_symbol["SYM_01"].actual_return_bp is None

    assert row_by_symbol["SYM_21"].ex_ante_rank == 21
    assert row_by_symbol["SYM_21"].in_ex_ante_top_n is False
    assert row_by_symbol["SYM_21"].eval_label_status == "available"
    assert row_by_symbol["SYM_21"].actual_return_bp == 9999


def test_hist_gradient_boosting_disables_random_internal_early_stopping() -> None:
    """【P0 樹模型內部切分測試】確認 HistGradientBoostingRegressor 關閉 early_stopping，且驗證真實屬性非無效屬性名。"""
    models = {m.model_id: m for m in get_v7_corrected_cpu_models(seed=42)}
    hgb_spec = models["HistGradientBoosting"]
    assert hgb_spec.hyperparameters["early_stopping"] is False
    assert hgb_spec.hyperparameters["max_iter"] == 100

    # 在 >10,000 列樣本下（scikit-learn 預設 early_stopping='auto' 會觸發 10% 隨機切分），
    # 檢查真實屬性 do_early_stopping_ 與 validation_score_（單數）確認未啟用內部驗證。
    rng = np.random.default_rng(42)
    X = rng.normal(size=(10_500, 4))
    y = X[:, 0] * 10.0 + rng.normal(size=10_500)
    est = HistGradientBoostingRegressor(**hgb_spec.hyperparameters)
    est.fit(X, y)
    assert est.early_stopping is False
    assert est.do_early_stopping_ is False
    assert len(est.validation_score_) == 0
    assert len(est.train_score_) == 0
    assert est.n_iter_ == 100

    # 對照測試：若啟用 early_stopping=True，sklearn 會設定 do_early_stopping_=True 並填寫 validation_score_，
    # 證明上述檢查確實具備區分能力（非永遠通過之空檢查）。
    est_es = HistGradientBoostingRegressor(
        **{**hgb_spec.hyperparameters, "early_stopping": True, "max_iter": 20}
    )
    est_es.fit(X, y)
    assert est_es.do_early_stopping_ is True
    assert len(est_es.validation_score_) > 0
    assert len(est_es.train_score_) > 0

    # 測試 runner 內部擬合函式對 >10,000 樣本同樣通過且回報正確診斷欄位
    X_int = np.rint(X * 100.0).astype(np.int64)
    y_int = np.rint(y * 100.0).astype(np.int64)
    preds, fit_diag = _fit_and_predict_v7_fold(
        model_spec=hgb_spec,
        X_train_int64=X_int,
        y_train_bp=y_int,
        X_test_candidates_int64=X_int[:32],
    )
    assert preds.shape == (32,)
    assert fit_diag["early_stopping_enabled"] is False
    assert fit_diag["do_early_stopping_"] is False
    assert fit_diag["validation_score_len"] == 0
    assert fit_diag["n_iter_actual"] == 100


@pytest.mark.skipif(not V7_ZIP_PATH.exists(), reason="v7 bundle ZIP not present locally")
def test_v7_loader_and_five_year_initial_training_window_gate(tmp_path: Path) -> None:
    """【P0 初始訓練窗與 905 筆比較測試】確認 v7 loader、>=5 年訓練期門檻及 905 筆敏感度母體一致性。"""
    dataset = load_cross_market_v7_bundle(
        V7_ZIP_PATH,
        expected_bundle_sha256=EXPECTED_BUNDLE_V7_SHA256,
        verify_audit_sample_ids=True,
    )
    s = dataset.summary
    assert s.total_rows == 460_950
    assert s.scoped_label_candidate_present_rows == 454_426
    assert s.unresolved_sample_rows == 6_524
    assert s.formal_label_eligible_rows == 0
    assert s.factor_one_905_rows == 905
    assert s.scoped_label_origin_counts[FACTOR_ONE_905_ORIGIN] == 905
    assert len(s.late_maturity_exceptions) == 1
    assert s.late_maturity_exceptions[0].sample_id == KNOWN_LATE_MATURITY_SAMPLE_ID

    # 驗證若放入未滿 5 年的 2018 或 2019 測試折，必須拋出 ValueError
    with pytest.raises(ValueError, match="訓練窗口未達最低五年門檻"):
        build_v7_purged_walk_forward_folds(dataset, test_years=("2018", "2020"))
    with pytest.raises(ValueError, match="訓練窗口未達最低五年門檻"):
        build_v7_purged_walk_forward_folds(dataset, test_years=("2019", "2020"))

    # 驗證預設 7 個年度折（fold-2020 .. fold-2026-dev）皆 >= 5.0 年
    _, _, folds_inc, audit_inc = build_v7_purged_walk_forward_folds(
        dataset,
        exclude_905_factor_one_labels=False,
    )
    assert [f.fold_id for f in folds_inc] == [
        "fold-2020",
        "fold-2021",
        "fold-2022",
        "fold-2023",
        "fold-2024",
        "fold-2025-dev",
        "fold-2026-dev",
    ]
    assert float(folds_inc[0].train_span_years) >= 5.0
    assert folds_inc[0].train_unique_dates == 1390
    assert folds_inc[5].period_role == "development_only"
    assert folds_inc[5].holdout_status == "unavailable"

    # 驗證排除 905 筆 factor-1 假設標籤時，fold-2023 的事前候選母體仍為 35,850 筆（不變），但有標籤數減少 905 筆
    _, _, folds_exc, audit_exc = build_v7_purged_walk_forward_folds(
        dataset,
        exclude_905_factor_one_labels=True,
    )
    f2023_inc = next(f for f in folds_inc if f.fold_id == "fold-2023")
    f2023_exc = next(f for f in folds_exc if f.fold_id == "fold-2023")
    assert int(f2023_inc.test_candidate_indices.size) == 35_850
    assert int(f2023_exc.test_candidate_indices.size) == 35_850
    assert f2023_inc.test_labeled_row_count - f2023_exc.test_labeled_row_count == 905
    assert f2023_exc.test_missing_label_row_count - f2023_inc.test_missing_label_row_count == 905
    assert audit_exc["excluded_905_factor_one_label_rows"] == 905

    # 驗證 v7 smoke test（含逐股 .csv.gz 重算驗證與 checkpoint 阻擋驗證）
    smoke_report = run_v7_real_data_smoke_test(
        dataset,
        smoke_output_dir=tmp_path / "v7_smoke",
        run_id="pytest_v7_smoke",
        seed=42,
    )
    assert smoke_report["passed"] is True
    assert smoke_report["under_5_year_fold_rejection_verified"] is True
    assert smoke_report["identity_mismatch_rejection_verified"] is True


def test_per_sample_predictions_csv_gz_roundtrip_and_checkpoint_identity(tmp_path: Path) -> None:
    """【P1 逐股預測輸出重算與 Checkpoint Identity 測試】確認 .csv.gz 可完整重算每日指標且拒絕篡改設定。"""
    usable_flags = np.array([i not in (2, 10) for i in range(1, 31)], dtype=bool)
    actual_bp = np.array(
        [SENTINEL_MISSING_TARGET_BP if i in (2, 10) else (31 - i) * 10 for i in range(1, 31)],
        dtype=np.int64,
    )
    daily_rec, sample_rows = evaluate_daily_ex_ante_candidates(
        decision_date="2020-01-02",
        sample_ids=[f"observed-{i:04d}-2020-01-02" for i in range(1, 31)],
        symbols=[f"{i:04d}" for i in range(1, 31)],
        predicted_scores_micro_bp=np.array([(31 - i) * 100 for i in range(1, 31)], dtype=np.int64),
        usable_label_flags=usable_flags,
        actual_returns_bp_nullable=actual_bp,
        bundle_label_statuses=["unresolved_sample" if i in (2, 10) else "scoped_label_candidate" for i in range(1, 31)],
        scoped_label_origins=["" if i in (2, 10) else "existing_persisted_20d_label" for i in range(1, 31)],
        top_n=20,
    )
    ckpt_mgr = V7CheckpointManager(tmp_path / "ckpts")
    csv_gz_path = ckpt_mgr.predictions_path("E0", "Ridge", "fold-2020")
    csv_sha, row_count = write_fold_predictions_csv_gz(csv_gz_path, sample_rows)
    assert row_count == 30

    recomputed = recompute_daily_records_from_predictions_csv_gz(
        csv_gz_path,
        top_n=20,
    )
    assert len(recomputed) == 1
    assert recomputed[0] == daily_rec

    identity_a = {
        "run_id": "run_a",
        "bundle_sha256": "b_sha",
        "model_config_sha256": "m_sha",
        "seed": 42,
    }
    payload_sha = _compute_v7_daily_records_payload_sha256((daily_rec,))
    ckpt = V7GroupModelFoldCheckpoint(
        experiment_group="E0",
        model_id="Ridge",
        fold_id="fold-2020",
        identity=identity_a,
        daily_records=(daily_rec,),
        summary=summarize_v7_daily_records((daily_rec,)),
        predictions_relpath=f"predictions/{csv_gz_path.name}",
        predictions_sha256=csv_sha,
        predictions_row_count=row_count,
        fit_predict_elapsed_ms=10,
        completed_at_utc="2026-11-11T00:00:00+00:00",
        payload_sha256=payload_sha,
    )
    ckpt_mgr.save_checkpoint(ckpt)

    loaded = ckpt_mgr.load_verified(
        "E0",
        "Ridge",
        "fold-2020",
        expected_identity=identity_a,
    )
    assert loaded is not None
    assert loaded.daily_records == (daily_rec,)

    identity_b = dict(identity_a, run_id="run_b_different")
    with pytest.raises(CheckpointIdentityMismatchError, match="run_id"):
        ckpt_mgr.load_verified(
            "E0",
            "Ridge",
            "fold-2020",
            expected_identity=identity_b,
        )


def test_checkpoint_rejects_modified_shared_dependency_code(tmp_path: Path) -> None:
    """【P0 程式碼身分測試】修改受依賴共用模組 e0_e3_experiment_runner.py 後，舊 checkpoint 必須被拒絕而不能沿用。"""
    daily_rec, sample_rows = evaluate_daily_ex_ante_candidates(
        decision_date="2020-01-02",
        sample_ids=[f"observed-{i:04d}-2020-01-02" for i in range(1, 31)],
        symbols=[f"{i:04d}" for i in range(1, 31)],
        predicted_scores_micro_bp=np.array([(31 - i) * 100 for i in range(1, 31)], dtype=np.int64),
        usable_label_flags=np.ones(30, dtype=bool),
        actual_returns_bp_nullable=np.array([(31 - i) * 10 for i in range(1, 31)], dtype=np.int64),
        bundle_label_statuses=["scoped_label_candidate"] * 30,
        scoped_label_origins=["existing_persisted_20d_label"] * 30,
        top_n=20,
    )
    ckpt_dir = tmp_path / "ckpts"
    ckpt_mgr = V7CheckpointManager(ckpt_dir)
    csv_gz_path = ckpt_mgr.predictions_path("E0", "Ridge", "fold-2020")
    csv_sha, row_count = write_fold_predictions_csv_gz(csv_gz_path, sample_rows)
    orig_code_sha = compute_v7_runner_code_sha256()

    identity_orig = {
        "run_id": "baldr_e0e3_v7_corrected_20261112_r2",
        "code_sha256": orig_code_sha,
    }
    ckpt_mgr.save_checkpoint(
        V7GroupModelFoldCheckpoint(
            experiment_group="E0",
            model_id="Ridge",
            fold_id="fold-2020",
            identity=identity_orig,
            daily_records=(daily_rec,),
            summary=summarize_v7_daily_records((daily_rec,)),
            predictions_relpath=f"predictions/{csv_gz_path.name}",
            predictions_sha256=csv_sha,
            predictions_row_count=row_count,
            fit_predict_elapsed_ms=10,
            completed_at_utc="2026-11-12T00:00:00+00:00",
            payload_sha256=_compute_v7_daily_records_payload_sha256((daily_rec,)),
        )
    )

    # 在隔離暫存複製一份 baldr_arena，並修改被共用的 e0_e3_experiment_runner.py
    pkg_copy_root = tmp_path / "modified_pkg_root"
    shutil.copytree(COLAB_DIST / "baldr_arena", pkg_copy_root / "baldr_arena")
    shared_mod = pkg_copy_root / "baldr_arena" / "e0_e3_experiment_runner.py"
    shared_mod.write_text(
        shared_mod.read_text(encoding="utf-8") + "\n# simulated metric helper change\n_PROBE_MOD = 1\n",
        encoding="utf-8",
    )

    script = "\n".join(
        [
            "import sys",
            f"sys.path.insert(0, {str(pkg_copy_root)!r})",
            "from baldr_arena.e0_e3_v7_experiment_runner import (",
            "    CheckpointIdentityMismatchError,",
            "    V7CheckpointManager,",
            "    compute_v7_runner_code_sha256,",
            ")",
            "new_sha = compute_v7_runner_code_sha256()",
            f"assert new_sha != {orig_code_sha!r}, 'code_sha256 did not change after editing shared module'",
            f"mgr = V7CheckpointManager({str(ckpt_dir)!r})",
            "try:",
            "    mgr.load_verified(",
            "        'E0',",
            "        'Ridge',",
            "        'fold-2020',",
            "        expected_identity={'run_id': 'baldr_e0e3_v7_corrected_20261112_r2', 'code_sha256': new_sha},",
            "    )",
            "except CheckpointIdentityMismatchError as exc:",
            "    assert 'code_sha256' in str(exc), str(exc)",
            "    print('REJECTED_AS_EXPECTED')",
            "else:",
            "    raise AssertionError('Expected CheckpointIdentityMismatchError was not raised')",
        ]
    )
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    assert "REJECTED_AS_EXPECTED" in proc.stdout
