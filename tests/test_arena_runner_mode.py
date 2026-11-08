"""Tests for explicit synthetic-only execution in the Colab arena runner."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest


COLAB_DISTRIBUTION = Path(__file__).resolve().parents[1] / "colab_distribution"


def _load_run_experiment():
    if str(COLAB_DISTRIBUTION) not in sys.path:
        sys.path.insert(0, str(COLAB_DISTRIBUTION))
    from run_arena_experiment import run_experiment as runner  # noqa: PLC0415

    return runner


run_experiment = _load_run_experiment()


def test_runner_requires_explicit_synthetic_demo_mode() -> None:
    with pytest.raises(ValueError, match="explicitly selected synthetic demo"):
        run_experiment()


def test_missing_input_cannot_fall_back_to_generated_synthetic_data(tmp_path: Path) -> None:
    missing_bundle = tmp_path / "missing-synthetic-bundle.json"

    with pytest.raises(FileNotFoundError, match="Synthetic demo bundle not found"):
        run_experiment(mode="synthetic-demo", data_path=str(missing_bundle))
