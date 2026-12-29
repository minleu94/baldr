from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd

from app_module.daily_market_research_bookmark import DAILY_MARKET_RESEARCH_BOOKMARK_SOURCE
from app_module.watchlist_review_state import WatchlistReviewSourceIdentity
from ui_qt.models.pandas_table_model import PandasTableModel
from ui_qt.views.watchlist.candidate_index import build_candidate_row_index


def test_candidate_index_preserves_verified_identity_and_unknown_declared_source(monkeypatch):
    identity = WatchlistReviewSourceIdentity(stock_code="2330", item_sha256="a" * 64)
    frame = pd.DataFrame([
        {"證券代號": " 2330 ", "證券名稱": " 台積電 ", "source": "manual", "來源": "自選",
         "review_source_identity": identity, "source_id": "origin", "research_bookmark": {"ok": True}},
        {"證券代號": float("nan"), "證券名稱": None, "source": DAILY_MARKET_RESEARCH_BOOKMARK_SOURCE,
         "來源": "", "review_source_identity": "invalid", "source_id": None, "research_bookmark": None},
    ])
    model = PandasTableModel(frame)
    verifier = MagicMock(return_value=True)
    monkeypatch.setattr(pd.DataFrame, "copy", lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("unexpected copy")))
    rows = build_candidate_row_index(model, verifier, lambda payload: bool(payload))
    assert rows[0] == ("2330", "2330", "台積電", "manual", "自選", identity, True, True)
    assert rows[1] == ("", "", "", DAILY_MARKET_RESEARCH_BOOKMARK_SOURCE, "", None, False, True)
    verifier.assert_called_once_with("2330", "manual", "origin", {"ok": True})


def test_fallback_model_without_optional_columns_does_not_invent_identity():
    frame = pd.DataFrame([{"證券代號": "0050"}])
    model = SimpleNamespace(rowCount=lambda: 1, getDataFrame=lambda: frame)
    rows = build_candidate_row_index(model, lambda *_args: True, lambda _value: True)
    assert rows == [("0050", "0050", "", "", "", None, False, False)]
