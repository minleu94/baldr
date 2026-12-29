from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from ui_qt.views.backtest import portfolio_registry_read as module


def test_readback_checks_same_metadata_before_and_after(monkeypatch):
    metadata = SimpleNamespace(run_id="run-1", revision="a")
    repository = MagicMock()
    repository.get_metadata.side_effect = [metadata, metadata]
    service = SimpleNamespace(repository=repository)
    reader = MagicMock()
    reader.read.return_value = "verified"
    monkeypatch.setattr(module, "metadata_sha256", lambda value: value.revision)
    monkeypatch.setattr(module, "build_recommendation_composition",
                        lambda config: SimpleNamespace(persistence="persistence"))
    monkeypatch.setattr(module, "RecommendationPortfolioResultReader", lambda *args: reader)
    cancel = lambda: False
    assert module.read_exact_portfolio_result(object(), service, metadata, cancel_callback=cancel) == "verified"
    reader.read.assert_called_once_with("run-1", check_cancel=cancel)
    assert repository.get_metadata.call_count == 2


def test_readback_rejects_metadata_changed_during_read(monkeypatch):
    metadata = SimpleNamespace(run_id="run-1", revision="a")
    repository = MagicMock()
    repository.get_metadata.side_effect = [metadata, SimpleNamespace(revision="b")]
    reader = MagicMock()
    monkeypatch.setattr(module, "metadata_sha256", lambda value: value.revision)
    monkeypatch.setattr(module, "build_recommendation_composition",
                        lambda config: SimpleNamespace(persistence=None))
    monkeypatch.setattr(module, "RecommendationPortfolioResultReader", lambda *args: reader)
    with pytest.raises(ValueError, match="讀取期間來源已修訂"):
        module.read_exact_portfolio_result(object(), SimpleNamespace(repository=repository), metadata)
