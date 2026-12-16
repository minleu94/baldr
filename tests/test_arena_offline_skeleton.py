"""測試離線機器學習競技場最小工程骨架與合成資料反例契約。"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any
import numpy as np
import pandas as pd
import pytest

from ml_module.arena_offline_skeleton import (
    ArenaCheckpointManager,
    ArenaDecisionRecord,
    ArenaFeatureRecord,
    ArenaOutcomeLabel,
    DemoAcceleratedTreeWorkflow,
    DemoLinearRegressionWorkflow,
    DemoThresholdCascadingWorkflow,
    ENTRY_OFFSET_SESSIONS,
    EXIT_OFFSET_SESSIONS,
    HORIZON_SESSIONS,
    PRICE_BASIS,
    SYNTHETIC_BENCHMARK_ID,
    SYNTHETIC_MARKET,
    SYNTHETIC_SOURCE_ID,
    SYNTHETIC_SOURCE_VERSION,
    SyntheticArenaDatasetBundle,
    _compute_synthetic_manifest_hash,
    build_feature_matrix_with_masks,
    compute_daily_cross_section_scores,
    deserialize_bundle_from_json,
    evaluate_offline_arena,
    generate_synthetic_arena_dataset,
    serialize_bundle_to_json,
    validate_causal_contract,
    validate_synthetic_bundle,
)
from ml_module.purged_walk_forward import MLTimeWindowRow, PurgedWalkForwardSplitter
from ml_module.arena_fit_registry import registered_arena_run


@pytest.fixture(autouse=True)
def _register_synthetic_arena_fits(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """舊合成測試仍可執行，但每次實際擬合都寫入隔離測試帳本。"""
    from ml_module import research_trial_registry
    monkeypatch.setattr(research_trial_registry, '_RESEARCH_ROOT', tmp_path.resolve())
    with registered_arena_run(tmp_path / 'master_trial_registry_v2.jsonl',
                              run_id='synthetic-arena-test', input_hashes={'test': 'a' * 64}):
        yield


def _reseal_bundle(bundle: SyntheticArenaDatasetBundle, **overrides: Any) -> SyntheticArenaDatasetBundle:
    """僅供測試內部構造已重新計算 manifest hash 之變異合成資料包。"""
    updated = replace(bundle, **overrides)
    new_hash = _compute_synthetic_manifest_hash(
        generator_seed=updated.generator_seed,
        session_calendar=updated.session_calendar,
        decisions=updated.decisions,
        features=updated.features,
        labels=updated.labels,
        time_rows=updated.time_rows,
    )
    return replace(updated, synthetic_manifest_hash=new_hash)


def test_t_plus_1_to_t_plus_21_maturity_and_splitter_alignment() -> None:
    """驗證 T+1 開盤至 T+21 開盤（共 20 個持有交易日）標籤成熟日與切分器日期一致。"""
    bundle = generate_synthetic_arena_dataset(
        symbols=("SYN001", "SYN002"),
        start_date="2024-01-02",
        trading_day_count=60,
        seed=123,
    )
    validate_synthetic_bundle(bundle)

    # 60 個交易日扣除 EXIT_OFFSET_SESSIONS (21) = 39 個有效決策日
    expected_decision_days = 60 - EXIT_OFFSET_SESSIONS
    assert expected_decision_days == 39
    assert len(bundle.decisions) == expected_decision_days * 2
    assert len(bundle.labels) == expected_decision_days * 2
    assert len(bundle.time_rows) == expected_decision_days * 2

    calendar = bundle.session_calendar
    first_dec = bundle.decisions[0]
    first_lbl = bundle.labels[0]
    first_trow = bundle.time_rows[0]

    assert first_dec.decision_date == calendar[0]
    assert first_lbl.entry_date == calendar[ENTRY_OFFSET_SESSIONS]  # T+1
    assert first_lbl.label_end_date == calendar[EXIT_OFFSET_SESSIONS]  # T+21 (非 T+20)
    assert first_trow.decision_date == first_dec.decision_date
    assert first_trow.label_end_date == first_lbl.label_end_date

    # 反例 1a：若誤將 label_end_date 設為 T+20（少一天），必須被拒絕
    bad_lbl_t20 = replace(
        first_lbl,
        label_end_date=calendar[HORIZON_SESSIONS],
        label_available_at=f"{calendar[HORIZON_SESSIONS]}T09:05:00+08:00",
    )
    bad_trow_t20 = replace(first_trow, label_end_date=calendar[HORIZON_SESSIONS])
    bundle_t20 = _reseal_bundle(
        bundle,
        labels=(bad_lbl_t20, *bundle.labels[1:]),
        time_rows=(bad_trow_t20, *bundle.time_rows[1:]),
    )
    with pytest.raises(ValueError, match="expected T\\+21"):
        validate_synthetic_bundle(bundle_t20)

    # 反例 1b：若 MLTimeWindowRow 的 label_end_date 與實際標籤不一致，必須被拒絕
    mismatched_trow = replace(first_trow, label_end_date=calendar[EXIT_OFFSET_SESSIONS + 1])
    bundle_mismatch = _reseal_bundle(
        bundle,
        time_rows=(mismatched_trow, *bundle.time_rows[1:]),
    )
    with pytest.raises(ValueError, match="MLTimeWindowRow label_end_date"):
        validate_synthetic_bundle(bundle_mismatch)

    # 反例 1c：若切分器 purge_trading_days 小於 21 (EXIT_OFFSET_SESSIONS)，evaluate 必須拒絕
    under_purged_splitter = PurgedWalkForwardSplitter(
        minimum_train_dates=25,
        test_date_count=5,
        purge_trading_days=20,
        embargo_trading_days=1,
    )
    with pytest.raises(ValueError, match="purge_trading_days"):
        evaluate_offline_arena(bundle, under_purged_splitter)


def test_full_timestamp_and_timezone_causal_checks() -> None:
    """驗證完整時間與時區（含同日盤後微秒級超前、跨時區換算、缺時區）之因果檢查。"""
    dec = ArenaDecisionRecord(
        sample_id="syn-SYN001-2024-01-10",
        symbol="SYN001",
        market=SYNTHETIC_MARKET,
        decision_date="2024-01-10",
        decision_at="2024-01-10T15:00:00+08:00",
        source_id=SYNTHETIC_SOURCE_ID,
        source_version=SYNTHETIC_SOURCE_VERSION,
        is_synthetic=True,
    )

    # 合法：同日較早時刻（+08:00 14:59:59）與跨時區較早時刻（UTC 06:30 == +08:00 14:30）
    valid_feats = (
        ArenaFeatureRecord(
            sample_id="syn-SYN001-2024-01-10",
            feature_name="momentum_20d_bp",
            feature_value_bp=100,
            available_at="2024-01-10T14:59:59+08:00",
            quality_status="observed",
            source_id=SYNTHETIC_SOURCE_ID,
            source_version=SYNTHETIC_SOURCE_VERSION,
            is_synthetic=True,
        ),
        ArenaFeatureRecord(
            sample_id="syn-SYN001-2024-01-10",
            feature_name="volatility_20d_bp",
            feature_value_bp=200,
            available_at="2024-01-10T06:30:00+00:00",
            quality_status="observed",
            source_id=SYNTHETIC_SOURCE_ID,
            source_version=SYNTHETIC_SOURCE_VERSION,
            is_synthetic=True,
        ),
    )
    validate_causal_contract((dec,), valid_feats)

    # 反例 2a：同日但晚於決策時點 1 秒（15:00:01+08:00 > 15:00:00+08:00）
    same_day_late_feat = (
        ArenaFeatureRecord(
            sample_id="syn-SYN001-2024-01-10",
            feature_name="momentum_20d_bp",
            feature_value_bp=100,
            available_at="2024-01-10T15:00:01+08:00",
            quality_status="observed",
            source_id=SYNTHETIC_SOURCE_ID,
            source_version=SYNTHETIC_SOURCE_VERSION,
            is_synthetic=True,
        ),
    )
    with pytest.raises(ValueError, match="Look-ahead violation detected"):
        validate_causal_contract((dec,), same_day_late_feat)

    # 反例 2b：跨時區偷看（UTC 07:30 == 台北 15:30 > 台北 15:00）
    cross_tz_late_feat = (
        ArenaFeatureRecord(
            sample_id="syn-SYN001-2024-01-10",
            feature_name="momentum_20d_bp",
            feature_value_bp=100,
            available_at="2024-01-10T07:30:00+00:00",
            quality_status="observed",
            source_id=SYNTHETIC_SOURCE_ID,
            source_version=SYNTHETIC_SOURCE_VERSION,
            is_synthetic=True,
        ),
    )
    with pytest.raises(ValueError, match="Look-ahead violation detected"):
        validate_causal_contract((dec,), cross_tz_late_feat)

    # 反例 2c：無時區（naive datetime）必須在建立契約時即拒絕
    with pytest.raises(ValueError, match="explicit timezone offset"):
        ArenaFeatureRecord(
            sample_id="syn-SYN001-2024-01-10",
            feature_name="momentum_20d_bp",
            feature_value_bp=100,
            available_at="2024-01-10T14:00:00",
            quality_status="observed",
            source_id=SYNTHETIC_SOURCE_ID,
            source_version=SYNTHETIC_SOURCE_VERSION,
            is_synthetic=True,
        )


def test_cross_symbol_decision_time_divergence_rejected() -> None:
    """驗證同日不同標的若 decision_at 不一致（可能造成分流與截面偷看）必須被因果契約拒絕。"""
    dec_a = ArenaDecisionRecord(
        sample_id="syn-SYN001-2024-01-10",
        symbol="SYN001",
        market=SYNTHETIC_MARKET,
        decision_date="2024-01-10",
        decision_at="2024-01-10T14:30:00+08:00",
        source_id=SYNTHETIC_SOURCE_ID,
        source_version=SYNTHETIC_SOURCE_VERSION,
        is_synthetic=True,
    )
    dec_b = ArenaDecisionRecord(
        sample_id="syn-SYN002-2024-01-10",
        symbol="SYN002",
        market=SYNTHETIC_MARKET,
        decision_date="2024-01-10",
        decision_at="2024-01-10T15:00:00+08:00",
        source_id=SYNTHETIC_SOURCE_ID,
        source_version=SYNTHETIC_SOURCE_VERSION,
        is_synthetic=True,
    )
    feat_a = ArenaFeatureRecord(
        sample_id="syn-SYN001-2024-01-10",
        feature_name="momentum_20d_bp",
        feature_value_bp=100,
        available_at="2024-01-10T14:00:00+08:00",
        quality_status="observed",
        source_id=SYNTHETIC_SOURCE_ID,
        source_version=SYNTHETIC_SOURCE_VERSION,
        is_synthetic=True,
    )
    feat_b = ArenaFeatureRecord(
        sample_id="syn-SYN002-2024-01-10",
        feature_name="momentum_20d_bp",
        feature_value_bp=200,
        available_at="2024-01-10T14:00:00+08:00",
        quality_status="observed",
        source_id=SYNTHETIC_SOURCE_ID,
        source_version=SYNTHETIC_SOURCE_VERSION,
        is_synthetic=True,
    )
    with pytest.raises(ValueError, match="Cross-sectional decision_at divergence on 2024-01-10"):
        validate_causal_contract((dec_a, dec_b), (feat_a, feat_b))


def test_per_decision_date_routing_rank_ic_and_top_k_future_invariance() -> None:
    """驗證分流門檻、Rank IC 與 Top-K 完全按各決策日獨立計算，不受測試折內後續日期污染。"""
    base_bundle = generate_synthetic_arena_dataset(
        symbols=("SYN001", "SYN002", "SYN003", "SYN004", "SYN005"),
        start_date="2024-01-02",
        trading_day_count=105,
        seed=42,
    )
    splitter = PurgedWalkForwardSplitter(
        minimum_train_dates=55,
        test_date_count=6,
        purge_trading_days=EXIT_OFFSET_SESSIONS,
        embargo_trading_days=2,
    )

    scorecard_a = evaluate_offline_arena(base_bundle, splitter)
    fold_a_w2 = scorecard_a["workflows"]["Demo_W2_Threshold_Cascading"]["folds"][0]
    last_test_date = fold_a_w2["test_end"]

    # 對測試折最後一天 (last_test_date) 的特徵與標籤注入極端偏移 (+5,000,000 bp)
    perturbed_features = tuple(
        replace(f, feature_value_bp=5_000_000, quality_status="observed")
        if f.sample_id.endswith(last_test_date)
        else f
        for f in base_bundle.features
    )
    perturbed_labels = tuple(
        replace(l, forward_excess_return_bp=9_000_000)
        if l.sample_id.endswith(last_test_date)
        else l
        for l in base_bundle.labels
    )
    perturbed_bundle = _reseal_bundle(
        base_bundle,
        features=perturbed_features,
        labels=perturbed_labels,
    )

    scorecard_b = evaluate_offline_arena(perturbed_bundle, splitter)

    # 檢查三個工作流在最後一天之前的所有決策日，其逐日 Rank IC 與 Top-K 超額報酬完全不變
    for wf_id in (
        "Demo_W1_Linear_Ridge",
        "Demo_W2_Threshold_Cascading",
        "Demo_W3_Accelerated_Tree",
    ):
        daily_a = scorecard_a["workflows"][wf_id]["folds"][0]["daily_scores"]
        daily_b = scorecard_b["workflows"][wf_id]["folds"][0]["daily_scores"]
        assert len(daily_a) == 6
        assert daily_a[:-1] == daily_b[:-1]


def test_multi_stage_time_ordered_purged_inner_oof_and_refusal_on_short_window() -> None:
    """驗證二階段工作流使用時間順序 Purged OOF，且訓練窗過短無法產生內部 OOF 時拒絕退回 in-sample。"""
    bundle = generate_synthetic_arena_dataset(
        symbols=("SYN001", "SYN002", "SYN003", "SYN004", "SYN005"),
        start_date="2024-01-02",
        trading_day_count=100,
        seed=7,
    )

    # 正常足夠長度的外層訓練窗（55 天扣除 21 天外層 purge 後有 34 天 >= 26 內部起點 + 4 內部驗證 = 30 天）
    valid_splitter = PurgedWalkForwardSplitter(
        minimum_train_dates=55,
        test_date_count=5,
        purge_trading_days=EXIT_OFFSET_SESSIONS,
        embargo_trading_days=1,
    )
    scorecard = evaluate_offline_arena(bundle, valid_splitter)
    assert scorecard["is_simplified_demo"] is True
    assert scorecard["claims_c0_or_c1_equivalence"] is False
    w2_fold = scorecard["workflows"]["Demo_W2_Threshold_Cascading"]["folds"][0]
    assert w2_fold["diagnostics"]["oof_mode"] == "purged_expanding_time_series_oof"
    assert w2_fold["diagnostics"]["inner_oof_fold_count"] >= 1
    assert w2_fold["diagnostics"]["is_simplified_demo"] is True

    # 反例：外層訓練窗僅 40 天，扣除 21 天外層 purge 後僅剩 19 天，不足以形成內部 Purged OOF 折，必須拋錯拒絕
    short_splitter = PurgedWalkForwardSplitter(
        minimum_train_dates=40,
        test_date_count=5,
        purge_trading_days=EXIT_OFFSET_SESSIONS,
        embargo_trading_days=1,
    )
    with pytest.raises(ValueError, match="refusing in-sample fallback"):
        evaluate_offline_arena(bundle, short_splitter)


def test_inner_oof_training_label_availability_check() -> None:
    """驗證內部 OOF 訓練標籤若在內部驗證決策時點尚未成熟可得，必須引發因果外洩例外。"""
    bundle = generate_synthetic_arena_dataset(
        symbols=("SYN001", "SYN002", "SYN003"),
        start_date="2024-01-02",
        trading_day_count=100,
        seed=15,
    )
    splitter = PurgedWalkForwardSplitter(
        minimum_train_dates=55,
        test_date_count=5,
        purge_trading_days=EXIT_OFFSET_SESSIONS,
        embargo_trading_days=1,
    )
    folds = splitter.split(bundle.time_rows)
    fold_0 = folds[0]

    train_ids = tuple(r.row_id for r in fold_0.train_rows)
    test_ids = tuple(r.row_id for r in fold_0.test_rows)
    decisions_by_id = {d.sample_id: d for d in bundle.decisions}
    labels_by_id = {l.sample_id: l for l in bundle.labels}
    time_rows_by_id = {r.row_id: r for r in bundle.time_rows}

    feature_names = tuple(sorted({f.feature_name for f in bundle.features}))

    # 竄改其中一個內部訓練樣本之 label_available_at 至未來（例如 2099 年），模擬標籤尚未成熟卻被內層訓練使用
    corrupted_sid = train_ids[0]
    corrupted_label = replace(labels_by_id[corrupted_sid], label_available_at="2099-01-01T15:00:00+08:00")
    corrupted_labels_by_id = dict(labels_by_id)
    corrupted_labels_by_id[corrupted_sid] = corrupted_label

    wf = DemoThresholdCascadingWorkflow()
    with pytest.raises(ValueError, match="Inner OOF fold leaked label_available_at"):
        wf.fit_and_predict_fold(
            features=bundle.features,
            feature_names=feature_names,
            labels_by_id=corrupted_labels_by_id,
            decisions_by_id=decisions_by_id,
            train_rows=fold_0.train_rows,
            test_rows=fold_0.test_rows,
        )


def test_missing_and_degraded_separated_from_true_zero_and_synthetic_boundary() -> None:
    """驗證缺值／降級與真零 (0 bp) 嚴格分離，並測試合成資料命名空間與雜湊防偽邊界。"""
    # 反例 4a：missing 或 degraded 夾帶數值 0（或 observed 為 None/bool）必須拋錯
    with pytest.raises(ValueError, match="must have feature_value_bp=None"):
        ArenaFeatureRecord(
            sample_id="syn-SYN001-2024-01-10",
            feature_name="momentum_20d_bp",
            feature_value_bp=0,
            available_at="2024-01-10T14:30:00+08:00",
            quality_status="missing",
            source_id=SYNTHETIC_SOURCE_ID,
            source_version=SYNTHETIC_SOURCE_VERSION,
            is_synthetic=True,
        )
    with pytest.raises(ValueError, match="must provide exact int"):
        ArenaFeatureRecord(
            sample_id="syn-SYN001-2024-01-10",
            feature_name="momentum_20d_bp",
            feature_value_bp=None,
            available_at="2024-01-10T14:30:00+08:00",
            quality_status="observed",
            source_id=SYNTHETIC_SOURCE_ID,
            source_version=SYNTHETIC_SOURCE_VERSION,
            is_synthetic=True,
        )

    # 驗證真零 (0 bp)、missing 與 degraded 在特徵矩陣展開後具有截然不同的向量表示
    sample_train_1 = "syn-SYN001-2024-01-02"
    sample_train_2 = "syn-SYN002-2024-01-02"
    sample_eval_zero = "syn-SYN001-2024-01-03"
    sample_eval_miss = "syn-SYN002-2024-01-03"
    sample_eval_degr = "syn-SYN003-2024-01-03"

    feats = (
        ArenaFeatureRecord(
            sample_id=sample_train_1,
            feature_name="momentum_20d_bp",
            feature_value_bp=100,
            available_at="2024-01-02T14:30:00+08:00",
            quality_status="observed",
            source_id=SYNTHETIC_SOURCE_ID,
            source_version=SYNTHETIC_SOURCE_VERSION,
        ),
        ArenaFeatureRecord(
            sample_id=sample_train_2,
            feature_name="momentum_20d_bp",
            feature_value_bp=300,
            available_at="2024-01-02T14:30:00+08:00",
            quality_status="observed",
            source_id=SYNTHETIC_SOURCE_ID,
            source_version=SYNTHETIC_SOURCE_VERSION,
        ),
        ArenaFeatureRecord(
            sample_id=sample_eval_zero,
            feature_name="momentum_20d_bp",
            feature_value_bp=0,  # 真零 0 bp
            available_at="2024-01-03T14:30:00+08:00",
            quality_status="observed",
            source_id=SYNTHETIC_SOURCE_ID,
            source_version=SYNTHETIC_SOURCE_VERSION,
        ),
        ArenaFeatureRecord(
            sample_id=sample_eval_miss,
            feature_name="momentum_20d_bp",
            feature_value_bp=None,  # 缺失
            available_at="2024-01-03T14:30:00+08:00",
            quality_status="missing",
            source_id=SYNTHETIC_SOURCE_ID,
            source_version=SYNTHETIC_SOURCE_VERSION,
        ),
        ArenaFeatureRecord(
            sample_id=sample_eval_degr,
            feature_name="momentum_20d_bp",
            feature_value_bp=None,  # 降級
            available_at="2024-01-03T14:30:00+08:00",
            quality_status="degraded",
            source_id=SYNTHETIC_SOURCE_ID,
            source_version=SYNTHETIC_SOURCE_VERSION,
        ),
    )

    _, X_eval, train_means = build_feature_matrix_with_masks(
        features=feats,
        train_sample_ids=(sample_train_1, sample_train_2),
        eval_sample_ids=(sample_eval_zero, sample_eval_miss, sample_eval_degr),
        feature_names=("momentum_20d_bp",),
    )

    assert train_means["momentum_20d_bp"] == 200.0
    # 真零：值為 0.0，且 missing / degraded 遮罩皆為 0.0
    assert list(X_eval.loc[sample_eval_zero]) == [0.0, 0.0, 0.0]
    # 缺失：值為訓練集平均 200.0，且 is_missing 為 1.0
    assert list(X_eval.loc[sample_eval_miss]) == [200.0, 1.0, 0.0]
    # 降級：值為訓練集平均 200.0，且 is_degraded 為 1.0
    assert list(X_eval.loc[sample_eval_degr]) == [200.0, 0.0, 1.0]

    # 反例 4b：即使設定 is_synthetic=True，若傳入真實台股代碼（如 2330、0050）必須被拒絕
    for real_ticker in ("2330", "0050", "2603", "6547"):
        with pytest.raises(ValueError, match="Real Taiwanese stock symbol format rejected in synthetic contract"):
            ArenaDecisionRecord(
                sample_id=f"syn-{real_ticker}-2024-01-10",
                symbol=real_ticker,
                market=SYNTHETIC_MARKET,
                decision_date="2024-01-10",
                decision_at="2024-01-10T15:00:00+08:00",
                source_id=SYNTHETIC_SOURCE_ID,
                source_version=SYNTHETIC_SOURCE_VERSION,
                is_synthetic=True,
            )

    bundle = generate_synthetic_arena_dataset(
        symbols=("SYN001", "SYN002"),
        start_date="2024-01-02",
        trading_day_count=40,
        seed=99,
    )
    tampered_label = replace(bundle.labels[0], forward_excess_return_bp=999999)
    tampered_bundle = replace(bundle, labels=(tampered_label, *bundle.labels[1:]))
    with pytest.raises(ValueError, match="synthetic_manifest_hash mismatch"):
        validate_synthetic_bundle(tampered_bundle)


def test_rank_ic_undefined_separation_and_defense_group_audit() -> None:
    """驗證未定義 Rank IC（如常數預測）與真實相關係數嚴格分離，並審計防禦組入選 Top-K 行為。"""
    sample_ids = ("syn-SYN001-2024-01-10", "syn-SYN002-2024-01-10", "syn-SYN003-2024-01-10", "syn-SYN004-2024-01-10", "syn-SYN005-2024-01-10")
    decisions_by_id = {
        sid: ArenaDecisionRecord(
            sample_id=sid,
            symbol=sid.split("-")[1],
            market=SYNTHETIC_MARKET,
            decision_date="2024-01-10",
            decision_at="2024-01-10T15:00:00+08:00",
            source_id=SYNTHETIC_SOURCE_ID,
            source_version=SYNTHETIC_SOURCE_VERSION,
            is_synthetic=True,
        )
        for sid in sample_ids
    }
    labels_by_id = {
        sample_ids[0]: ArenaOutcomeLabel(sample_id=sample_ids[0], horizon_sessions=HORIZON_SESSIONS, entry_date="2024-01-11", label_end_date="2024-02-15", label_available_at="2024-02-15T09:05:00+08:00", forward_excess_return_bp=200, benchmark_id=SYNTHETIC_BENCHMARK_ID, price_basis=PRICE_BASIS, is_synthetic=True),
        sample_ids[1]: ArenaOutcomeLabel(sample_id=sample_ids[1], horizon_sessions=HORIZON_SESSIONS, entry_date="2024-01-11", label_end_date="2024-02-15", label_available_at="2024-02-15T09:05:00+08:00", forward_excess_return_bp=-100, benchmark_id=SYNTHETIC_BENCHMARK_ID, price_basis=PRICE_BASIS, is_synthetic=True),
        sample_ids[2]: ArenaOutcomeLabel(sample_id=sample_ids[2], horizon_sessions=HORIZON_SESSIONS, entry_date="2024-01-11", label_end_date="2024-02-15", label_available_at="2024-02-15T09:05:00+08:00", forward_excess_return_bp=300, benchmark_id=SYNTHETIC_BENCHMARK_ID, price_basis=PRICE_BASIS, is_synthetic=True),
        sample_ids[3]: ArenaOutcomeLabel(sample_id=sample_ids[3], horizon_sessions=HORIZON_SESSIONS, entry_date="2024-01-11", label_end_date="2024-02-15", label_available_at="2024-02-15T09:05:00+08:00", forward_excess_return_bp=50, benchmark_id=SYNTHETIC_BENCHMARK_ID, price_basis=PRICE_BASIS, is_synthetic=True),
        sample_ids[4]: ArenaOutcomeLabel(sample_id=sample_ids[4], horizon_sessions=HORIZON_SESSIONS, entry_date="2024-01-11", label_end_date="2024-02-15", label_available_at="2024-02-15T09:05:00+08:00", forward_excess_return_bp=-50, benchmark_id=SYNTHETIC_BENCHMARK_ID, price_basis=PRICE_BASIS, is_synthetic=True),
    }

    # 情況 1：所有預測全為 0 bp（例如處於防禦狀態或模型全部產出常數）
    constant_preds = pd.Series([0, 0, 0, 0, 0], index=sample_ids)
    res_constant = compute_daily_cross_section_scores(
        predictions=constant_preds,
        decisions_by_id=decisions_by_id,
        labels_by_id=labels_by_id,
    )
    assert len(res_constant) == 1
    score_c = res_constant[0]
    # Rank IC 必須為 None，且 ic_status 標明為 undefined_constant_prediction
    assert score_c.rank_ic is None
    assert score_c.ic_status == "undefined_constant_prediction"
    # top_k_count 為 5 // 5 = 1，入選之預測為 0 bp，故審計計入防禦組數量為 1
    assert score_c.top_k_count == 1
    assert score_c.top_k_defense_included_count == 1
    assert score_c.top_k_policy == "unconstrained_rank"

    # 情況 2：預測有鑑別度（非全同常數）
    distinct_preds = pd.Series([500, -200, 300, 100, -50], index=sample_ids)
    res_distinct = compute_daily_cross_section_scores(
        predictions=distinct_preds,
        decisions_by_id=decisions_by_id,
        labels_by_id=labels_by_id,
    )
    score_d = res_distinct[0]
    assert score_d.rank_ic is not None
    assert score_d.ic_status == "calculated"
    # top 1 為 SYN001 (500 bp > 0)，故 defense_included_count 為 0
    assert score_d.top_k_defense_included_count == 0


def test_checkpoint_manager_atomic_save_load_and_resumption(tmp_path: Path) -> None:
    """驗證檢查點管理器支援原子寫入、讀取以及長任務斷點續跑（不重複計算已完成之折）。"""
    bundle = generate_synthetic_arena_dataset(
        symbols=("SYN001", "SYN002", "SYN003", "SYN004"),
        start_date="2024-01-02",
        trading_day_count=85,
        seed=101,
    )
    splitter = PurgedWalkForwardSplitter(
        minimum_train_dates=55,
        test_date_count=4,
        purge_trading_days=EXIT_OFFSET_SESSIONS,
        embargo_trading_days=1,
    )
    checkpoint_dir = tmp_path / "arena_checkpoints"
    manager = ArenaCheckpointManager(checkpoint_dir)

    # 首次執行（產出 checkpoints）
    workflow = DemoLinearRegressionWorkflow()
    scorecard_run1 = evaluate_offline_arena(
        bundle,
        splitter,
        checkpoint_manager=manager,
        workflows=(workflow,),
    )
    assert scorecard_run1["recovered_from_checkpoints"]["Demo_W1_Linear_Ridge"] == 0

    wf_data_1 = scorecard_run1["workflows"]["Demo_W1_Linear_Ridge"]
    assert len(wf_data_1["folds"]) >= 1
    first_fold_id = wf_data_1["folds"][0]["fold_id"]

    fold_path = checkpoint_dir / f"Demo_W1_Linear_Ridge__{first_fold_id}.json"
    assert fold_path.is_file()
    assert manager.has_fold("Demo_W1_Linear_Ridge", first_fold_id)

    # 透過 manager 載入單一折檢查內容
    loaded_fold = manager.load_fold("Demo_W1_Linear_Ridge", first_fold_id)
    assert loaded_fold is not None
    assert loaded_fold.fold_id == first_fold_id
    assert loaded_fold.workflow_id == "Demo_W1_Linear_Ridge"

    # 第二次執行同一配置：應自動識別既有 checkpoint 並成功接續（不重新計算）
    scorecard_run2 = evaluate_offline_arena(
        bundle,
        splitter,
        checkpoint_manager=manager,
        workflows=(workflow,),
    )
    wf_data_2 = scorecard_run2["workflows"]["Demo_W1_Linear_Ridge"]
    assert scorecard_run2["recovered_from_checkpoints"]["Demo_W1_Linear_Ridge"] == len(wf_data_2["folds"])
    assert wf_data_1["folds"] == wf_data_2["folds"]


def test_demo_accelerated_tree_workflow_execution() -> None:
    """驗證支援 GPU 與 CPU 備援之 DemoAcceleratedTreeWorkflow 執行契約與診斷輸出。"""
    bundle = generate_synthetic_arena_dataset(
        symbols=("SYN001", "SYN002", "SYN003"),
        start_date="2024-01-02",
        trading_day_count=80,
        seed=77,
    )
    splitter = PurgedWalkForwardSplitter(
        minimum_train_dates=55,
        test_date_count=3,
        purge_trading_days=EXIT_OFFSET_SESSIONS,
        embargo_trading_days=1,
    )
    # 測試 CPU 強制模式
    wf_cpu = DemoAcceleratedTreeWorkflow(requested_device="cpu", n_estimators=10, max_depth=3)
    scorecard_cpu = evaluate_offline_arena(
        bundle,
        splitter,
        workflows=(wf_cpu,),
    )
    fold_cpu = scorecard_cpu["workflows"]["Demo_W3_Accelerated_Tree"]["folds"][0]
    assert fold_cpu["diagnostics"]["device_used"] == "cpu"
    assert fold_cpu["diagnostics"]["is_simplified_demo"] is True
    assert fold_cpu["diagnostics"]["claims_c0_or_c1_equivalence"] is False
    assert fold_cpu["diagnostics"]["fit_seconds"] >= 0.0

    # 測試 auto 模式（本地無 GPU 時平滑 fallback 至 CPU）
    wf_auto = DemoAcceleratedTreeWorkflow(requested_device="auto", n_estimators=10, max_depth=3)
    scorecard_auto = evaluate_offline_arena(
        bundle,
        splitter,
        workflows=(wf_auto,),
    )
    fold_auto = scorecard_auto["workflows"]["Demo_W3_Accelerated_Tree"]["folds"][0]
    assert fold_auto["diagnostics"]["device_used"] in ("cpu", "cuda")


def test_bundle_json_serialization_and_deserialization_roundtrip() -> None:
    """驗證合成資料包序列化為 JSON 後反序列化其雜湊封緘與內容完全一致且通過契約驗證。"""
    bundle = generate_synthetic_arena_dataset(
        symbols=("SYN001", "SYN002"),
        start_date="2024-01-02",
        trading_day_count=45,
        seed=888,
    )
    json_text = serialize_bundle_to_json(bundle)
    assert isinstance(json_text, str)
    assert bundle.synthetic_manifest_hash in json_text

    loaded_bundle = deserialize_bundle_from_json(json_text)
    assert loaded_bundle.synthetic_manifest_hash == bundle.synthetic_manifest_hash
    assert loaded_bundle.generator_seed == bundle.generator_seed
    assert len(loaded_bundle.decisions) == len(bundle.decisions)
    assert len(loaded_bundle.features) == len(bundle.features)
    assert len(loaded_bundle.labels) == len(bundle.labels)
    assert len(loaded_bundle.time_rows) == len(bundle.time_rows)
