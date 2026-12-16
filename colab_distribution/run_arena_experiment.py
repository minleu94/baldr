"""Baldr ML 競技場 Colab 執行入口。

支援：
- 本地 NVMe / 記憶體中高速評估
- CPU 與 CUDA GPU 執行路徑
- 長任務逐折（Fold-by-Fold）檢查點儲存與續跑
- 統一記分板 JSON 輸出與終端摘要
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import sys
import time
from typing import Any, Dict, List, Optional

from baldr_arena.arena_offline_skeleton import (
    ArenaCheckpointManager,
    DemoAcceleratedTreeWorkflow,
    DemoLinearRegressionWorkflow,
    DemoThresholdCascadingWorkflow,
    EXIT_OFFSET_SESSIONS,
    SyntheticArenaDatasetBundle,
    deserialize_bundle_from_json,
    evaluate_offline_arena,
    generate_synthetic_arena_dataset,
    validate_synthetic_bundle,
)
from baldr_arena.purged_walk_forward import PurgedWalkForwardSplitter
from baldr_arena.cross_market_v5_loader import (
    EXPECTED_BUNDLE_V5_SHA256,
    load_cross_market_v5_bundle,
)
from baldr_arena.cross_market_v7_loader import (
    EXPECTED_BUNDLE_V7_SHA256,
    load_cross_market_v7_bundle,
)
from baldr_arena.e0_e3_experiment_runner import (
    get_optional_gpu_extra_model,
    get_preregistered_cpu_models,
    run_e0_e3_walk_forward_experiment,
    run_real_data_smoke_test,
)
from baldr_arena.e0_e3_v7_experiment_runner import (
    DEFAULT_V7_RUN_ID,
    compare_include_vs_exclude_905_reports,
    get_v7_corrected_cpu_models,
    get_v7_optional_gpu_extra_model,
    run_v7_e0_e3_walk_forward_experiment,
    run_v7_real_data_smoke_test,
)
from baldr_arena.w_routing_v7_loader import (
    EXPECTED_COMPANION_BUNDLE_SHA256,
    load_routing_v7_bundles,
)
from baldr_arena.w_routing_v7_runner import (
    DEFAULT_ROUTING_V7_RUN_ID,
    run_routing_cadence_experiment,
    run_routing_v7_full_experiment,
    run_routing_v7_smoke_test,
)
from baldr_arena.e0_candidate_v2_readonly_adapter import audit_candidate_bundle
from baldr_arena.e0_v2_experiment_runner import (
    DEFAULT_E0_V2_RUN_ID,
    DEFAULT_E0_V2_TEST_YEARS,
    generate_synthetic_e0_v2_bundle,
    run_e0_v2_experiment,
)


def get_runtime_environment_info() -> Dict[str, Any]:
    """收集目前執行階段之硬體、OS 及套件環境。"""
    info: Dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "platform": platform.platform(),
        "python_version": sys.version.split()[0],
        "cpu_count": os.cpu_count(),
        "cuda_available": False,
        "cuda_device_name": None,
        "cuda_device_count": 0,
        "packages": {},
    }

    # 檢查 PyTorch CUDA
    try:
        import torch  # type: ignore[import-not-found]
        info["cuda_available"] = bool(torch.cuda.is_available())
        if info["cuda_available"]:
            info["cuda_device_count"] = torch.cuda.device_count()
            info["cuda_device_name"] = torch.cuda.get_device_name(0)
    except Exception:
        pass

    # 檢查 XGBoost
    try:
        import xgboost as xgb  # type: ignore[import-not-found]
        info["packages"]["xgboost"] = xgb.__version__
    except Exception:
        info["packages"]["xgboost"] = "not_installed"

    # 檢查 Scikit-Learn
    try:
        import sklearn  # type: ignore[import-not-found]
        info["packages"]["scikit-learn"] = sklearn.__version__
    except Exception:
        info["packages"]["scikit-learn"] = "not_installed"

    return info


def run_experiment(
    *,
    mode: str = "",
    data_path: Optional[str] = None,
    device: str = "auto",
    workflows_to_run: Optional[List[str]] = None,
    checkpoint_dir: Optional[str] = None,
    output_scorecard: Optional[str] = None,
    min_train_dates: int = 55,
    test_dates: int = 5,
    n_estimators: int = 50,
    max_depth: int = 4,
    limit_folds: Optional[int] = None,
) -> Dict[str, Any]:
    if mode != "synthetic-demo":
        raise ValueError(
            "This runner only trains the explicitly selected synthetic demo. "
            "Use validate_real_bundle.py for read-only real-bundle validation."
        )
    data_file: Optional[Path] = None
    if data_path is not None:
        data_file = Path(data_path)
        if not data_file.is_file():
            raise FileNotFoundError(f"Synthetic demo bundle not found: {data_file}")

    print("=" * 70)
    print("Baldr ML Arena - Colab Execution Runner")
    print("=" * 70)

    env_info = get_runtime_environment_info()
    print(f"Platform: {env_info['platform']}")
    print(f"Python: {env_info['python_version']}, CPU Cores: {env_info['cpu_count']}")
    print(f"CUDA Available: {env_info['cuda_available']} (Device: {env_info['cuda_device_name']})")
    print(f"XGBoost: {env_info['packages'].get('xgboost')}, Scikit-Learn: {env_info['packages'].get('scikit-learn')}")
    print("-" * 70)

    # 載入或生成資料包
    bundle: SyntheticArenaDatasetBundle
    if data_file is not None:
        print(f"Loading dataset from file: {data_path}")
        raw_json = data_file.read_text(encoding="utf-8")
        bundle = deserialize_bundle_from_json(raw_json)
        print(f"Loaded dataset: {bundle.synthetic_manifest_hash} (verified)")
    else:
        print("Generating on-the-fly synthetic dataset (8 symbols, 120 sessions, seed=42)...")
        bundle = generate_synthetic_arena_dataset(
            symbols=("SYN001", "SYN002", "SYN003", "SYN004", "SYN005", "SYN006", "SYN007", "SYN008"),
            start_date="2024-01-02",
            trading_day_count=120,
            seed=42,
        )
        validate_synthetic_bundle(bundle)
        print(f"Generated synthetic manifest hash: {bundle.synthetic_manifest_hash}")

    splitter = PurgedWalkForwardSplitter(
        minimum_train_dates=min_train_dates,
        test_date_count=test_dates,
        purge_trading_days=EXIT_OFFSET_SESSIONS,
        embargo_trading_days=1,
    )

    # 設定檢查點管理器
    manager: Optional[ArenaCheckpointManager] = None
    if checkpoint_dir:
        chk_path = Path(checkpoint_dir)
        chk_path.mkdir(parents=True, exist_ok=True)
        manager = ArenaCheckpointManager(chk_path)
        print(f"Checkpoint directory active: {chk_path.resolve()}")

    # 挑選工作流
    if workflows_to_run is None or "all" in workflows_to_run:
        workflows = [
            DemoLinearRegressionWorkflow(),
            DemoThresholdCascadingWorkflow(),
            DemoAcceleratedTreeWorkflow(requested_device=device, n_estimators=n_estimators, max_depth=max_depth),
        ]
    else:
        workflows = []
        if "linear" in workflows_to_run:
            workflows.append(DemoLinearRegressionWorkflow())
        if "cascading" in workflows_to_run:
            workflows.append(DemoThresholdCascadingWorkflow())
        if "tree" in workflows_to_run:
            workflows.append(
                DemoAcceleratedTreeWorkflow(requested_device=device, n_estimators=n_estimators, max_depth=max_depth)
            )

    print(f"Workflows to evaluate: {[w.workflow_id for w in workflows]}")
    print(f"Splitter config: min_train={min_train_dates}, test={test_dates}, purge={EXIT_OFFSET_SESSIONS}")
    print("-" * 70)

    t_start = time.perf_counter()
    scorecard = evaluate_offline_arena(
        bundle,
        splitter,
        checkpoint_manager=manager,
        workflows=workflows,
    )
    total_duration = time.perf_counter() - t_start

    scorecard["runtime_environment"] = env_info
    scorecard["execution_duration_seconds"] = round(total_duration, 4)

    # 列印記分板摘要
    print("\n" + "=" * 70)
    print("Baldr ML Arena Evaluation Summary Scorecard")
    print("=" * 70)
    print(f"Folds Evaluated: {scorecard['fold_count']}")
    print(f"Recovered from Checkpoints: {scorecard['recovered_from_checkpoints']}")
    print(f"Total Execution Time: {total_duration:.2f}s\n")

    for wf_id, wf_summary in scorecard["workflows"].items():
        avg_ic = wf_summary["average_rank_ic"]
        ic_str = f"{avg_ic:+.4f}" if avg_ic is not None else "undefined"
        print(f"Workflow: {wf_id}")
        print(f"  - Average Rank IC:           {ic_str}")
        print(f"  - Average Top-K Excess (bp): {wf_summary['average_top_k_excess_bp']:+d} bp")
        print(f"  - Top-K Defense Inclusions:  {wf_summary['total_top_k_defense_included_count']}")
        if wf_summary["folds"]:
            sample_diag = wf_summary["folds"][0].get("diagnostics", {})
            if "device_used" in sample_diag:
                print(f"  - Device Actually Used:      {sample_diag['device_used']} (Backend: {sample_diag.get('backend')})")
                print(f"  - Model Fit Seconds / Fold:  {sample_diag.get('fit_seconds')}s")

    print("=" * 70)

    # 輸出記分板 JSON
    if output_scorecard:
        out_path = Path(output_scorecard)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(scorecard, indent=2, sort_keys=True), encoding="utf-8")
        print(f"\nSaved full scorecard JSON to: {out_path.resolve()}")
        if manager is not None:
            manager.save_scorecard(scorecard)

    return scorecard


def run_real_v5_mode(
    *,
    mode: str,
    bundle_zip_path: str,
    expected_sha256: str = EXPECTED_BUNDLE_V5_SHA256,
    checkpoint_dir: str = "e0_e3_checkpoints",
    output_scorecard: str = "e0_e3_experiment_report.json",
    seed: int = 42,
    include_gpu_extra: bool = False,
    run_sensitivity: bool = False,
) -> Dict[str, Any]:
    """執行真實資料包 v5 之 smoke test 或首輪 E0–E3 預註冊 Walk-Forward 同場比較。"""
    print("=" * 72)
    print(f"Baldr ML Arena - Real-Data E0-E3 Runner (mode={mode})")
    print("=" * 72)

    t0 = time.perf_counter()
    dataset = load_cross_market_v5_bundle(
        bundle_zip_path,
        expected_bundle_sha256=expected_sha256,
        verify_audit_sample_ids=True,
    )
    load_sec = round(time.perf_counter() - t0, 3)
    s = dataset.summary
    print(f"[Verified] Bundle SHA-256: {s.bundle_sha256}")
    print(f"[Verified] Schema: {s.schema_version} | Load Time: {load_sec}s")
    print(
        f"[Verified] Four-State Counts: feature_candidate={s.feature_candidate_present_rows}, "
        f"scoped_candidate={s.scoped_label_candidate_present_rows}, "
        f"unresolved={s.unresolved_sample_rows}, formal_eligible={s.formal_label_eligible_rows}"
    )
    print(
        f"[Verified] Late Maturity Exception Preserved: "
        f"{[f'{x.sample_id} ({x.label_available_at})' for x in s.late_maturity_exceptions]}"
    )

    if mode == "real-v5-smoke":
        smoke_dir = Path(checkpoint_dir)
        smoke_report = run_real_data_smoke_test(
            dataset,
            smoke_output_dir=smoke_dir,
            seed=seed,
        )
        out_path = Path(output_scorecard)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(smoke_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[Smoke Passed] Report saved to: {out_path.resolve()}")
        return smoke_report

    if mode != "real-v5-e0e3":
        raise ValueError(f"Unsupported real-v5 mode: {mode}")

    models = list(get_preregistered_cpu_models(seed=seed))
    env_info = get_runtime_environment_info()
    if include_gpu_extra and env_info.get("cuda_available"):
        print("[GPU Extra] CUDA detected; appending XGBoost_GPU_Extra as an explicit extra comparison.")
        models.append(get_optional_gpu_extra_model(seed=seed))

    primary_report = run_e0_e3_walk_forward_experiment(
        dataset,
        checkpoint_dir=checkpoint_dir,
        model_specs=models,
        exclude_symbol_0050=False,
        exclude_late_maturity_exception=False,
        universe_filter_tag="scoped_445867_full",
        seed=seed,
    )

    if run_sensitivity:
        base_ckpt = Path(checkpoint_dir)
        print("[Sensitivity 1/2] Running E0-E3 excluding 0050 (445,479 rows)...")
        no_0050_report = run_e0_e3_walk_forward_experiment(
            dataset,
            checkpoint_dir=base_ckpt.parent / f"{base_ckpt.name}_no_0050",
            model_specs=get_preregistered_cpu_models(seed=seed),
            exclude_symbol_0050=True,
            exclude_late_maturity_exception=False,
            universe_filter_tag="scoped_445479_no_0050",
            seed=seed,
        )
        print("[Sensitivity 2/2] Running E0-E3 excluding observed-4763-2025-06-16 (445,866 rows)...")
        no_late_4763_report = run_e0_e3_walk_forward_experiment(
            dataset,
            checkpoint_dir=base_ckpt.parent / f"{base_ckpt.name}_no_late_4763",
            model_specs=get_preregistered_cpu_models(seed=seed),
            exclude_symbol_0050=False,
            exclude_late_maturity_exception=True,
            universe_filter_tag="scoped_445866_no_late_4763",
            seed=seed,
        )
        primary_report["sensitivity_checks"] = {
            "exclude_symbol_0050": {
                "common_scoped_rows_used": no_0050_report["split_audit"]["common_scoped_rows_used"],
                "excluded_0050_scoped_rows": no_0050_report["split_audit"]["excluded_0050_scoped_rows"],
                "checkpoint_execution": no_0050_report["checkpoint_execution"],
                "evaluation_periods": no_0050_report["evaluation_periods"],
            },
            "exclude_late_maturity_4763": {
                "common_scoped_rows_used": no_late_4763_report["split_audit"]["common_scoped_rows_used"],
                "excluded_late_4763_rows": no_late_4763_report["split_audit"]["excluded_late_4763_rows"],
                "checkpoint_execution": no_late_4763_report["checkpoint_execution"],
                "evaluation_periods": no_late_4763_report["evaluation_periods"],
            },
        }

    out_path = Path(output_scorecard)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(primary_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[Completed] Saved full E0-E3 experiment report to: {out_path.resolve()}")
    return primary_report


def run_real_v7_mode(
    *,
    mode: str,
    bundle_zip_path: str,
    expected_sha256: str = EXPECTED_BUNDLE_V7_SHA256,
    run_id: str = DEFAULT_V7_RUN_ID,
    checkpoint_dir: str = "e0_e3_v7_checkpoints",
    output_scorecard: str = "e0_e3_v7_experiment_report.json",
    seed: int = 42,
    include_gpu_extra: bool = False,
    run_sensitivity: bool = False,
) -> Dict[str, Any]:
    """執行真實資料包 v7 之 smoke test 或修正版 E0–E3 Walk-Forward 同場比較。"""
    print("=" * 72)
    print(f"Baldr ML Arena - Real-Data E0-E3 v7 Runner (mode={mode}, run_id={run_id})")
    print("=" * 72)

    t0 = time.perf_counter()
    dataset = load_cross_market_v7_bundle(
        bundle_zip_path,
        expected_bundle_sha256=expected_sha256,
        verify_audit_sample_ids=True,
    )
    load_sec = round(time.perf_counter() - t0, 3)
    s = dataset.summary
    print(f"[Verified] Bundle SHA-256: {s.bundle_sha256}")
    print(f"[Verified] Schema: {s.schema_version} | Load Time: {load_sec}s")
    print(
        f"[Verified] Four-State Counts: feature_candidate={s.feature_candidate_present_rows}, "
        f"scoped_candidate={s.scoped_label_candidate_present_rows}, "
        f"unresolved={s.unresolved_sample_rows}, formal_eligible={s.formal_label_eligible_rows}, "
        f"factor_one_905_rows={s.factor_one_905_rows}"
    )
    print(
        f"[Verified] Late Maturity Exception Preserved: "
        f"{[f'{x.sample_id} ({x.label_available_at})' for x in s.late_maturity_exceptions]}"
    )

    if mode == "real-v7-smoke":
        smoke_dir = Path(checkpoint_dir)
        smoke_report = run_v7_real_data_smoke_test(
            dataset,
            smoke_output_dir=smoke_dir,
            run_id=f"{run_id}_smoke",
            seed=seed,
        )
        out_path = Path(output_scorecard)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(smoke_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[v7 Smoke Passed] Report saved to: {out_path.resolve()}")
        return smoke_report

    if mode != "real-v7-e0e3":
        raise ValueError(f"Unsupported real-v7 mode: {mode}")

    models = list(get_v7_corrected_cpu_models(seed=seed))
    env_info = get_runtime_environment_info()
    if include_gpu_extra and env_info.get("cuda_available"):
        print("[GPU Extra] CUDA detected; appending XGBoost_GPU_Extra as an explicit extra comparison.")
        models.append(get_v7_optional_gpu_extra_model(seed=seed))

    primary_report = run_v7_e0_e3_walk_forward_experiment(
        dataset,
        checkpoint_dir=checkpoint_dir,
        run_id=run_id,
        model_specs=models,
        exclude_905_factor_one_labels=False,
        exclude_symbol_0050=False,
        exclude_late_maturity_exception=False,
        candidate_universe_policy="full_top150_candidates_460950",
        label_availability_policy="include_all_scoped_454426",
        seed=seed,
    )

    if run_sensitivity:
        base_ckpt = Path(checkpoint_dir)
        print("[Sensitivity 1/3] Running E0-E3 v7 excluding 905 factor-1 assumed rows (recomputed_202312_hole_endpoint_v12_contract)...")
        no_905_report = run_v7_e0_e3_walk_forward_experiment(
            dataset,
            checkpoint_dir=base_ckpt.parent / f"{base_ckpt.name}_exclude_905",
            run_id=f"{run_id}_exclude_905",
            model_specs=models,
            exclude_905_factor_one_labels=True,
            exclude_symbol_0050=False,
            exclude_late_maturity_exception=False,
            candidate_universe_policy="full_top150_candidates_460950",
            label_availability_policy="exclude_905_factor_one_453521",
            seed=seed,
        )
        print("[Sensitivity 2/3] Running E0-E3 v7 excluding symbol 0050...")
        no_0050_report = run_v7_e0_e3_walk_forward_experiment(
            dataset,
            checkpoint_dir=base_ckpt.parent / f"{base_ckpt.name}_exclude_0050",
            run_id=f"{run_id}_exclude_0050",
            model_specs=get_v7_corrected_cpu_models(seed=seed),
            exclude_905_factor_one_labels=False,
            exclude_symbol_0050=True,
            exclude_late_maturity_exception=False,
            candidate_universe_policy="exclude_0050_candidates_460509",
            label_availability_policy="include_all_scoped_no_0050_454038",
            seed=seed,
        )
        print("[Sensitivity 3/3] Running E0-E3 v7 excluding observed-4763-2025-06-16...")
        no_late_4763_report = run_v7_e0_e3_walk_forward_experiment(
            dataset,
            checkpoint_dir=base_ckpt.parent / f"{base_ckpt.name}_exclude_late_4763",
            run_id=f"{run_id}_exclude_late_4763",
            model_specs=get_v7_corrected_cpu_models(seed=seed),
            exclude_905_factor_one_labels=False,
            exclude_symbol_0050=False,
            exclude_late_maturity_exception=True,
            candidate_universe_policy="full_top150_candidates_460950",
            label_availability_policy="exclude_late_4763_454425",
            seed=seed,
        )
        primary_report["factor_one_905_comparison"] = compare_include_vs_exclude_905_reports(
            primary_report,
            no_905_report,
        )
        primary_report["sensitivity_checks"] = {
            "exclude_factor_one_assumed_905": {
                "run_id": no_905_report["run_id"],
                "split_audit": no_905_report["split_audit"],
                "checkpoint_execution": no_905_report["checkpoint_execution"],
                "evaluation_periods": no_905_report["evaluation_periods"],
            },
            "exclude_symbol_0050": {
                "run_id": no_0050_report["run_id"],
                "split_audit": no_0050_report["split_audit"],
                "checkpoint_execution": no_0050_report["checkpoint_execution"],
                "evaluation_periods": no_0050_report["evaluation_periods"],
            },
            "exclude_late_maturity_4763": {
                "run_id": no_late_4763_report["run_id"],
                "split_audit": no_late_4763_report["split_audit"],
                "checkpoint_execution": no_late_4763_report["checkpoint_execution"],
                "evaluation_periods": no_late_4763_report["evaluation_periods"],
            },
        }

    out_path = Path(output_scorecard)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(primary_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[Completed] Saved full E0-E3 v7 experiment report to: {out_path.resolve()}")
    return primary_report


def run_routing_v7_mode(
    *,
    mode: str,
    bundle_root: str,
    run_id: str,
    checkpoint_dir: str,
    output_scorecard: str,
    cadence: str = "both",
    seed: int = 42,
    run_sensitivity: bool = False,
) -> Dict[str, Any]:
    """Execute P1 Workflow Topologies Routing Arena on verified v7 + W1..W5 companion packs."""
    print(f"[Load] Verifying & loading v7 + companion packs from: {bundle_root}")
    routing_data = load_routing_v7_bundles(bundle_root, expected_hashes=EXPECTED_COMPANION_BUNDLE_SHA256)
    print(
        f"[Loaded] rows={len(routing_data.v7.all_sample_ids):,}, "
        f"features={len(routing_data.routing_feature_names)}, "
        f"w3_usable={int(routing_data.all_w3_risk20_usable_mask.sum()):,}"
    )

    if mode in ("real-routing-v7-smoke", "real-cadence-v7-smoke"):
        smoke_rep = run_routing_v7_smoke_test(
            routing_data,
            smoke_output_dir=checkpoint_dir,
            run_id=run_id,
            seed=seed,
        )
        out_path = Path(output_scorecard)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(smoke_rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[Completed] Saved routing smoke report to: {out_path.resolve()}")
        return smoke_rep

    primary_report = run_routing_cadence_experiment(
        routing_data,
        checkpoint_dir=checkpoint_dir,
        run_id=run_id,
        cadence=cadence,
        seed=seed,
    )
    if run_sensitivity:
        base_ckpt = Path(checkpoint_dir)
        print("[Sensitivity 1/2] Running routing arena excluding 905 factor-1 assumed rows...")
        no_905 = run_routing_v7_full_experiment(
            routing_data,
            checkpoint_dir=base_ckpt / "sensitivity_exclude_905",
            run_id=f"{run_id}_exclude_905",
            cadence="annual",
            seed=seed,
            exclude_905_factor_one_labels=True,
        )
        print("[Sensitivity 2/2] Running routing arena excluding symbol 0050...")
        no_0050 = run_routing_v7_full_experiment(
            routing_data,
            checkpoint_dir=base_ckpt / "sensitivity_exclude_0050",
            run_id=f"{run_id}_exclude_0050",
            cadence="annual",
            seed=seed,
            exclude_symbol_0050=True,
        )
        primary_report["sensitivity_checks"] = {
            "exclude_factor_one_assumed_905": {
                "run_id": no_905["run_id"],
                "split_audit": no_905["split_audit"],
                "evaluation_periods": no_905["evaluation_periods"],
            },
            "exclude_symbol_0050": {
                "run_id": no_0050["run_id"],
                "split_audit": no_0050["split_audit"],
                "evaluation_periods": no_0050["evaluation_periods"],
            },
        }

    out_path = Path(output_scorecard)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(primary_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[Completed] Saved routing v7 cadence report to: {out_path.resolve()}")
    return primary_report
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(primary_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[Completed] Saved routing v7 report to: {out_path.resolve()}")
    return primary_report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Baldr ML Arena offline experiment")
    parser.add_argument(
        "--mode",
        choices=[
            "synthetic-demo",
            "real-v5-smoke",
            "real-v5-e0e3",
            "real-v7-smoke",
            "real-v7-e0e3",
            "real-routing-v7-smoke",
            "real-routing-v7",
            "real-cadence-v7-smoke",
            "real-cadence-v7",
            "e0-candidate-audit",
            "e0-v2-synthetic-smoke",
            "e0-v2-train",
        ],
        required=True,
        help="Execution mode.",
    )
    parser.add_argument("--limit-folds", type=int, default=None, help="Limit number of outer folds (e.g. 1 for dev fold)")
    parser.add_argument("--test-years", nargs="+", default=None, help="Explicit outer test years for E0 v2 runner")
    parser.add_argument("--min-train-years", type=float, default=5.0, help="Minimum training span in years for E0 v2 runner")
    parser.add_argument("--top-n", type=int, default=20, help="Top-N portfolio size for E0 v2 evaluation")
    parser.add_argument("--data-path", "-d", type=str, default=None, help="Path to synthetic JSON or real v5/v7 bundle ZIP")
    parser.add_argument("--evidence-dir", type=str, default=None, help="Versioned local E0 v2 candidate overlay directory (read-only)")
    parser.add_argument("--personal-research", action="store_true",
                        help="Use the owner-authorized historical PIT policy for private E0 v2 development")
    parser.add_argument("--audit-min-train-dates", type=int, default=1250, help="Training-date count for E0 split preview only")
    parser.add_argument("--audit-test-dates", type=int, default=63, help="Test-date count for E0 split preview only")
    parser.add_argument("--audit-purge-trading-days", type=int, default=20, help="Purge gap for E0 split preview only")
    parser.add_argument("--bundle-root", type=str, default="output", help="Directory holding v7 & W1..W5 companion ZIPs")
    parser.add_argument(
        "--expected-sha256",
        type=str,
        default=None,
        help="Expected SHA-256 for real v5 or v7 input bundle ZIP",
    )
    parser.add_argument(
        "--run-id",
        type=str,
        default=DEFAULT_V7_RUN_ID,
        help="Explicit run ID for v7 experiment checkpoint identity",
    )
    parser.add_argument(
        "--device",
        type=str,
        default="auto",
        choices=["auto", "cpu", "cuda"],
        help="Device to request for accelerated tree workflow",
    )
    parser.add_argument(
        "--workflows",
        nargs="+",
        default=["all"],
        choices=["all", "linear", "cascading", "tree"],
        help="Workflows to run (synthetic-demo mode)",
    )
    parser.add_argument("--checkpoint-dir", "-c", type=str, default=None, help="Directory to store fold checkpoints")
    parser.add_argument("--output-scorecard", "-o", type=str, default="arena_scorecard.json", help="Output JSON path")
    parser.add_argument("--min-train-dates", type=int, default=55, help="Minimum training dates per fold")
    parser.add_argument("--test-dates", type=int, default=5, help="Test dates per fold")
    parser.add_argument("--n-estimators", type=int, default=50, help="Number of estimators for tree model")
    parser.add_argument("--max-depth", type=int, default=4, help="Max depth for tree model")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for preregistered models and bootstrap")
    parser.add_argument(
        "--include-gpu-extra",
        action="store_true",
        help="Include XGBoost_GPU_Extra as an explicit additional comparison when CUDA is available",
    )
    parser.add_argument(
        "--cadence",
        type=str,
        default="both",
        choices=["annual", "quarterly", "both"],
        help="Model update cadence for routing experiment (annual, quarterly, or both)",
    )
    parser.add_argument(
        "--run-sensitivity",
        action="store_true",
        help="Run sensitivity checks excluding 0050 and excluding observed-4763-2025-06-16",
    )

    args = parser.parse_args()
    # 舊版訓練器沒有連接 P0 擬合登錄；先封鎖任何可能觸發 fit 的命令。
    # 唯讀的候選資料稽核不進行模型擬合，仍可用於檢查既有資料。
    if args.mode != 'e0-candidate-audit':
        raise RuntimeError('P0_LEGACY_FIT_BLOCKED: 此舊版 CLI 尚未接逐次擬合登錄；'
                           '請使用已登錄的研究執行器，或先完成登錄整合。')
    if args.mode == "e0-candidate-audit":
        if not args.data_path or not args.evidence_dir:
            raise ValueError("--data-path and --evidence-dir are required for e0-candidate-audit mode.")
        receipt = audit_candidate_bundle(
            data_path=args.data_path,
            evidence_dir=args.evidence_dir,
            minimum_train_dates=args.audit_min_train_dates,
            test_date_count=args.audit_test_dates,
            purge_trading_days=args.audit_purge_trading_days,
        )
        output_path = Path(args.output_scorecard)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(receipt, indent=2, sort_keys=True), encoding="utf-8")
        print(json.dumps(receipt, indent=2, sort_keys=True))
        print(f"Saved read-only E0 candidate audit receipt to: {output_path.resolve()}")
        return
    if args.mode == "e0-v2-synthetic-smoke":
        syn_dir = Path(args.checkpoint_dir or "e0_v2_synthetic_smoke") / "synthetic_bundle"
        syn_data, syn_ev = generate_synthetic_e0_v2_bundle(syn_dir, num_dates=220, num_symbols=25, seed=args.seed)
        report = run_e0_v2_experiment(
            data_path=syn_data,
            evidence_dir=syn_ev,
            checkpoint_dir=args.checkpoint_dir or "e0_v2_synthetic_smoke",
            output_scorecard=args.output_scorecard,
            run_id=f"{args.run_id}_syn" if args.run_id != DEFAULT_V7_RUN_ID else f"{DEFAULT_E0_V2_RUN_ID}_syn",
            test_years=("2023",),
            min_train_dates=60,
            min_train_years=0.1,
            top_n=10,
            seed=args.seed,
            limit_folds=args.limit_folds,
        )
        print(f"[Completed] Saved E0 v2 synthetic smoke scorecard to: {Path(args.output_scorecard).resolve()}")
        return
    if args.mode == "e0-v2-train":
        if not args.data_path or not args.evidence_dir:
            raise ValueError("--data-path and --evidence-dir are required for e0-v2-train mode.")
        run_e0_v2_experiment(
            data_path=args.data_path,
            evidence_dir=args.evidence_dir,
            checkpoint_dir=args.checkpoint_dir or "e0_v2_checkpoints",
            output_scorecard=args.output_scorecard,
            run_id=DEFAULT_E0_V2_RUN_ID if args.run_id == DEFAULT_V7_RUN_ID else args.run_id,
            expected_sha256=args.expected_sha256,
            test_years=tuple(args.test_years) if args.test_years else DEFAULT_E0_V2_TEST_YEARS,
            min_train_dates=args.min_train_dates if args.min_train_dates != 55 else 1200,
            min_train_years=args.min_train_years,
            top_n=args.top_n,
            seed=args.seed,
            limit_folds=args.limit_folds,
            personal_research=args.personal_research,
        )
        print(f"[Completed] Saved E0 v2 experiment scorecard to: {Path(args.output_scorecard).resolve()}")
        return
    if args.mode in ("real-v5-smoke", "real-v5-e0e3"):
        if not args.data_path:
            raise ValueError("--data-path is required for real-v5-smoke and real-v5-e0e3 modes.")
        run_real_v5_mode(
            mode=args.mode,
            bundle_zip_path=args.data_path,
            expected_sha256=args.expected_sha256 or EXPECTED_BUNDLE_V5_SHA256,
            checkpoint_dir=args.checkpoint_dir or ("e0_e3_smoke_out" if args.mode == "real-v5-smoke" else "e0_e3_checkpoints"),
            output_scorecard=args.output_scorecard,
            seed=args.seed,
            include_gpu_extra=args.include_gpu_extra,
            run_sensitivity=args.run_sensitivity,
        )
        return

    if args.mode in ("real-v7-smoke", "real-v7-e0e3"):
        if not args.data_path:
            raise ValueError("--data-path is required for real-v7-smoke and real-v7-e0e3 modes.")
        run_real_v7_mode(
            mode=args.mode,
            bundle_zip_path=args.data_path,
            expected_sha256=args.expected_sha256 or EXPECTED_BUNDLE_V7_SHA256,
            run_id=args.run_id,
            checkpoint_dir=args.checkpoint_dir or ("e0_e3_v7_smoke_out" if args.mode == "real-v7-smoke" else "e0_e3_v7_checkpoints"),
            output_scorecard=args.output_scorecard,
            seed=args.seed,
            include_gpu_extra=args.include_gpu_extra,
            run_sensitivity=args.run_sensitivity,
        )
        return

    if args.mode in ("real-routing-v7-smoke", "real-routing-v7", "real-cadence-v7-smoke", "real-cadence-v7"):
        routing_run_id = (
            DEFAULT_ROUTING_V7_RUN_ID
            if args.run_id == DEFAULT_V7_RUN_ID
            else args.run_id
        )
        run_routing_v7_mode(
            mode=args.mode,
            bundle_root=args.bundle_root,
            run_id=routing_run_id,
            checkpoint_dir=args.checkpoint_dir
            or ("routing_v7_smoke_out" if "smoke" in args.mode else "routing_v7_checkpoints"),
            output_scorecard=args.output_scorecard,
            cadence=args.cadence,
            seed=args.seed,
            run_sensitivity=args.run_sensitivity,
        )
        return

    run_experiment(
        mode=args.mode,
        data_path=args.data_path,
        device=args.device,
        workflows_to_run=args.workflows,
        checkpoint_dir=args.checkpoint_dir,
        output_scorecard=args.output_scorecard,
        min_train_dates=args.min_train_dates,
        test_dates=args.test_dates,
        n_estimators=args.n_estimators,
        max_depth=args.max_depth,
    )


if __name__ == "__main__":
    main()
