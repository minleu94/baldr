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


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Baldr ML Arena offline experiment")
    parser.add_argument(
        "--mode",
        choices=["synthetic-demo"],
        required=True,
        help="Explicitly opt into synthetic demo training; real bundles are validate-only elsewhere.",
    )
    parser.add_argument("--data-path", "-d", type=str, default=None, help="Path to a synthetic bundle JSON")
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
        help="Workflows to run",
    )
    parser.add_argument("--checkpoint-dir", "-c", type=str, default=None, help="Directory to store fold checkpoints")
    parser.add_argument("--output-scorecard", "-o", type=str, default="arena_scorecard.json", help="Output JSON path")
    parser.add_argument("--min-train-dates", type=int, default=55, help="Minimum training dates per fold")
    parser.add_argument("--test-dates", type=int, default=5, help="Test dates per fold")
    parser.add_argument("--n-estimators", type=int, default=50, help="Number of estimators for tree model")
    parser.add_argument("--max-depth", type=int, default=4, help="Max depth for tree model")

    args = parser.parse_args()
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
