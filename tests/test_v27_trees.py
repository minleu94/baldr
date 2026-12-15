"""V27 私有研究驗收。不使用真實資料與 Colab 連線。"""
from types import SimpleNamespace
from pathlib import Path

import numpy as np
import pytest

from colab_distribution.v27_tree_worker import columns, measure, split
from scripts.research.audit_v27_trees import NAMES, summarise


def test_nested_feature_groups():
    sf = SimpleNamespace(PRICE_NAMES=list(range(10)), CHIP_NAMES=list(range(10,18)),
                         FUNDAMENTAL_NAMES=list(range(18,22)), MARKET_NAMES=list(range(22,26)),
                         FEATURE_NAMES=list(range(26)))
    groups = columns(sf)
    assert [len(x) for x in groups.values()] == [14,20,18,24,26]
    assert set(groups["combined"]) == set(groups["flow"]) | set(groups["quarter"])
    assert set(groups["full"]) - set(groups["combined"]) == {16,17}


def test_warmup_readback_checks_real_receipts_when_available():
    from scripts.research.audit_v27_trees import audit
    folder = Path('output/tasks/colab-warmup-v27-20261215/evidence/warmup-live-20261215')
    if not (folder / 'hashes.json').exists():
        pytest.skip('暖機實驗收據不在此工作區')
    report = audit(folder, warmup=True)
    assert report['candidate_only'] is True
    assert report['formal_pit'] is False
    assert report['promotion_eligible'] is False
    assert set(report['folds']) == {'2022', '2023', '2024', '2025'}
    with pytest.raises(ValueError, match='input_pin'):
        audit(folder, adjusted=True)


def test_purge_and_unseen_labels():
    days = np.array(["2021-10-01", "2021-11-02", "2021-12-03", "2022-01-03", "2022-01-04"])
    exits = np.array(["2021-11-01", "2021-12-02", "2022-01-03", "2022-02-10", "2022-02-11"])
    train, test = split(days, exits, np.array([1, np.nan, 2, np.nan, 3]), "2022", "2022")
    assert train.tolist() == [True,False,False,False,False]
    assert test.tolist() == [False,False,False,True,True]


def test_development_cutoff():
    days = np.array(["2023-01-01", "2024-12-01", "2024-12-20", "2025-01-02"])
    exits = np.array(["2023-02-01","2024-12-30","2025-01-20","2025-02-01"])
    train, test = split(days, exits, np.ones(4), "2024", "2024")
    assert train.tolist() == [True,False,False,False]
    assert test.tolist() == [False,True,False,False]


def test_freeze_before_evaluation():
    symbols = np.array([str(i) for i in range(12)])
    scores = np.arange(12)
    labels = scores.astype(float)
    expected = measure(scores, labels, symbols)
    labels[-1] = np.nan
    missing = measure(scores, labels, symbols)
    assert missing["top"] == expected["top"] and missing["missing"] == 1
    assert missing["top_bp"] is None and missing["ic"] == pytest.approx(1)


def test_common_days_and_reject_misaligned():
    good = dict(ic=0.03, top_bp=20, pool_bp=15, missing=0, top=list(range(10)))
    fold = dict(latest_train_exit="2021-12-30", first="2022-01-03", days=2,
                fits={k:dict(daily={"a":good, "b":good}) for k in NAMES})
    fold["fits"][NAMES[0]]["daily"]["a"] = dict(good, top_bp=None, missing=1)
    result = summarise([fold])
    assert result["top_days"] == 1 and result["ic_days"] == 2
    assert result["metrics"][NAMES[0]]["vs_pool_bp"] == 5
    assert result["contrasts"]["lgbm_full-hgb_full"]["ic"] == [0,0,0]
    from scripts.research.v27_tree_report import TITLES, page
    html = page(dict(results={key:result for key in TITLES}, versions=["test"]))
    assert html.count("<section") == 5 and html.count("<table>") == 15
    assert "<script" not in html and "LightGBM" in html
    fold["fits"][NAMES[0]]["daily"].pop("a")
    with pytest.raises(ValueError, match="incomplete_daily"):
        summarise([fold])
