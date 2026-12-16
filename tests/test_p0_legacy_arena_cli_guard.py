"""驗證舊 CLI 在任何資料路徑或輸出建立前拒絕未登錄擬合。"""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'colab_distribution/run_arena_experiment.py'


@pytest.mark.parametrize('mode', ['synthetic-demo', 'e0-v2-synthetic-smoke', 'e0-v2-train',
                                  'real-v5-smoke', 'real-v5-e0e3', 'real-v7-smoke', 'real-v7-e0e3',
                                  'real-routing-v7-smoke', 'real-routing-v7',
                                  'real-cadence-v7-smoke', 'real-cadence-v7'])
def test_fit_modes_blocked_before_output(mode, tmp_path):
    target = tmp_path / 'scorecard.json'
    result = subprocess.run([sys.executable, str(SCRIPT), '--mode', mode, '--output-scorecard', str(target)],
                            cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=45)
    assert result.returncode != 0
    assert 'P0_LEGACY_FIT_BLOCKED' in result.stderr
    assert not target.exists()


def test_read_only_audit_reaches_argument_validation(tmp_path):
    result = subprocess.run([sys.executable, str(SCRIPT), '--mode', 'e0-candidate-audit'],
                            cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=45)
    assert result.returncode != 0
    assert 'P0_LEGACY_FIT_BLOCKED' not in result.stderr
    assert '--data-path and --evidence-dir are required' in result.stderr
