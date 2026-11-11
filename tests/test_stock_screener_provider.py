import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, call

import pandas as pd
from app_module.screening_service import ScreeningService
from app_module.decision_data_providers import (
    industry_screen_fallback_provider,
    stock_screen_fallback_provider,
)
from decision_module.stock_screener import StockScreener


STRONG_STOCK_COLUMNS = [
    "排名",
    "證券代號",
    "證券名稱",
    "行情日",
    "收盤價",
    "漲幅%",
    "成交量變化率%",
    "評分",
    "推薦理由",
]
STOCK_COLUMNS = STRONG_STOCK_COLUMNS
LEGACY_STOCK_COLUMNS = [
    column for column in STOCK_COLUMNS if column != "行情日"
]
INDUSTRY_COLUMNS = ["排名", "指數名稱", "收盤指數", "漲幅%"]
TODAY = date.today()


def _config(tmp_path: Path, *, use_sqlite: bool = False) -> SimpleNamespace:
    technical_dir = tmp_path / "technical_analysis"
    meta_data_dir = tmp_path / "meta_data"
    technical_dir.mkdir()
    meta_data_dir.mkdir()
    return SimpleNamespace(
        use_sqlite=use_sqlite,
        db_file=tmp_path / "twstock.db",
        technical_dir=technical_dir,
        industry_index_file=meta_data_dir / "industry_index.csv",
        meta_data_dir=meta_data_dir,
    )


def _stock_frame() -> pd.DataFrame:
    start = TODAY - timedelta(days=2)
    rows = []
    for code, name, closes in (
        ("2330", "台積電", (100, 105, 112)),
        ("2317", "鴻海", (100, 98, 94)),
        ("1101", "台泥", (100, 101, 102)),
    ):
        for offset, close in enumerate(closes):
            rows.append(
                {
                    "日期": (start + timedelta(days=offset)).strftime("%Y%m%d"),
                    "證券代號": code,
                    "證券名稱": name,
                    "收盤價": close,
                    "開盤價": close,
                    "最高價": close,
                    "最低價": close,
                    "成交股數": 1_000_000 + offset * 100_000,
                    "成交金額": close * (1_000_000 + offset * 100_000),
                }
            )
    return pd.DataFrame(rows)


def _industry_frame() -> pd.DataFrame:
    start = TODAY - timedelta(days=1)
    return pd.DataFrame(
        [
            {"日期": start.strftime("%Y%m%d"), "指數名稱": "半導體", "收盤指數": 100},
            {"日期": TODAY.strftime("%Y%m%d"), "指數名稱": "半導體", "收盤指數": 110},
            {"日期": start.strftime("%Y%m%d"), "指數名稱": "金融保險", "收盤指數": 100},
            {"日期": TODAY.strftime("%Y%m%d"), "指數名稱": "金融保險", "收盤指數": 90},
        ]
    )


def test_public_stock_methods_use_injected_provider_and_keep_schema_and_universe_count(tmp_path: Path) -> None:
    provider = MagicMock(return_value=_stock_frame())
    screener = StockScreener(_config(tmp_path), min_price=0, recent_stock_provider=provider)

    strong, strong_universe = screener.get_strong_stocks(period="day", top_n=2)
    weak, weak_universe = screener.get_weak_stocks(period="day", top_n=2)

    assert list(strong.columns) == STRONG_STOCK_COLUMNS
    assert list(weak.columns) == STOCK_COLUMNS
    assert strong_universe == weak_universe == 3
    assert strong.iloc[0]["證券代號"] == "2330"
    assert strong.iloc[0]["行情日"] == TODAY.isoformat()
    assert weak.iloc[0]["證券代號"] == "2317"
    assert weak.iloc[0]["行情日"] == TODAY.isoformat()
    assert strong.iloc[0]["評分"].startswith("Top")
    assert weak.iloc[0]["評分"].startswith("Bottom")
    assert provider.call_args_list == [
        call("day", screener.volume_lookback),
        call("day", screener.volume_lookback),
    ]


def test_stock_screen_keeps_each_symbols_latest_source_date_separate_from_frame_max(tmp_path: Path) -> None:
    frame = pd.DataFrame(
        [
            {
                "日期": "20261024",
                "證券代號": "2330",
                "證券名稱": "台積電",
                "收盤價": 100,
                "成交股數": 1_000_000,
                "成交金額": 100_000_000,
            },
            {
                "日期": "20261025",
                "證券代號": "2330",
                "證券名稱": "台積電",
                "收盤價": 110,
                "成交股數": 1_100_000,
                "成交金額": 121_000_000,
            },
            {
                "日期": "20261025",
                "證券代號": "2317",
                "證券名稱": "鴻海",
                "收盤價": 100,
                "成交股數": 1_000_000,
                "成交金額": 100_000_000,
            },
            {
                "日期": "20261026",
                "證券代號": "2317",
                "證券名稱": "鴻海",
                "收盤價": 110,
                "成交股數": 1_100_000,
                "成交金額": 121_000_000,
            },
        ]
    )
    screener = StockScreener(
        _config(tmp_path), min_price=0, recent_stock_provider=MagicMock(return_value=frame)
    )

    service = ScreeningService(
        SimpleNamespace(), industry_mapper=SimpleNamespace(), stock_screener=screener
    )
    result = service.get_strong_stocks_dto(period="day", top_n=2)

    dates_by_code = {
        row["證券代號"]: row["行情日"]
        for row in result.rows
    }
    assert result.effective_date == date(2026, 10, 26)
    assert dates_by_code == {"2330": "2026-10-25", "2317": "2026-10-26"}


def test_public_industry_methods_use_injected_provider_and_keep_schema(tmp_path: Path) -> None:
    provider = MagicMock(return_value=_industry_frame())
    screener = StockScreener(_config(tmp_path), recent_industry_provider=provider)

    strong = screener.get_strong_industries(period="day", top_n=2)
    weak = screener.get_weak_industries(period="day", top_n=2)

    assert list(strong.columns) == INDUSTRY_COLUMNS
    assert list(weak.columns) == INDUSTRY_COLUMNS
    assert strong.iloc[0]["指數名稱"] == "半導體"
    assert weak.iloc[0]["指數名稱"] == "金融保險"
    assert provider.call_args_list == [call("day"), call("day")]


def test_successful_injected_providers_never_construct_db_manager(tmp_path: Path, monkeypatch) -> None:
    import data_module.db_manager as db_manager_module

    db_manager = MagicMock(side_effect=AssertionError("DBManager must not be constructed"))
    monkeypatch.setattr(db_manager_module, "DBManager", db_manager)
    screener = StockScreener(
        _config(tmp_path, use_sqlite=True),
        min_price=0,
        recent_stock_provider=MagicMock(return_value=_stock_frame()),
        recent_industry_provider=MagicMock(return_value=_industry_frame()),
    )

    screener.get_strong_stocks(period="day", top_n=2)
    screener.get_weak_stocks(period="day", top_n=2)
    screener.get_strong_industries(period="day", top_n=2)
    screener.get_weak_industries(period="day", top_n=2)

    db_manager.assert_not_called()


def test_empty_injected_frames_mean_successful_read_with_empty_screen_and_no_fallback(
    tmp_path: Path, monkeypatch
) -> None:
    import data_module.db_manager as db_manager_module

    config = _config(tmp_path, use_sqlite=True)
    stock_frame = _stock_frame()
    for code, frame in stock_frame.groupby("證券代號"):
        frame.to_csv(config.technical_dir / f"{code}_indicators.csv", index=False, encoding="utf-8-sig")
    _industry_frame().to_csv(config.industry_index_file, index=False, encoding="utf-8-sig")
    db_manager = MagicMock(side_effect=AssertionError("empty provider must not fall back"))
    monkeypatch.setattr(db_manager_module, "DBManager", db_manager)
    stock_provider = MagicMock(return_value=pd.DataFrame())
    industry_provider = MagicMock(return_value=pd.DataFrame())
    stock_fallback = MagicMock(side_effect=AssertionError("empty provider must not fall back"))
    industry_fallback = MagicMock(side_effect=AssertionError("empty provider must not fall back"))
    screener = StockScreener(
        config,
        recent_stock_provider=stock_provider,
        recent_industry_provider=industry_provider,
        stock_fallback_provider=stock_fallback,
        industry_fallback_provider=industry_fallback,
    )

    strong_stocks, strong_universe = screener.get_strong_stocks()
    weak_stocks, weak_universe = screener.get_weak_stocks()
    strong_industries = screener.get_strong_industries()
    weak_industries = screener.get_weak_industries()

    assert strong_stocks.empty and strong_universe == 0
    assert weak_stocks.empty and weak_universe == 0
    assert strong_industries.empty
    assert weak_industries.empty
    assert stock_provider.call_count == 2
    assert industry_provider.call_count == 2
    stock_fallback.assert_not_called()
    industry_fallback.assert_not_called()
    db_manager.assert_not_called()


def test_none_provider_result_uses_explicit_csv_fallback_provider(tmp_path: Path) -> None:
    config = _config(tmp_path)
    stock_frame = _stock_frame()
    for code, frame in stock_frame.groupby("證券代號"):
        frame.to_csv(config.technical_dir / f"{code}_indicators.csv", index=False, encoding="utf-8-sig")
    _industry_frame().to_csv(config.industry_index_file, index=False, encoding="utf-8-sig")

    stock_provider = MagicMock(return_value=None)
    industry_provider = MagicMock(return_value=None)
    screener = StockScreener(
        config,
        min_price=0,
        recent_stock_provider=stock_provider,
        recent_industry_provider=industry_provider,
        stock_fallback_provider=stock_screen_fallback_provider(config),
        industry_fallback_provider=industry_screen_fallback_provider(config),
    )

    strong, strong_universe = screener.get_strong_stocks(period="day", top_n=2)
    weak, weak_universe = screener.get_weak_stocks(period="day", top_n=2)
    strong_industries = screener.get_strong_industries(period="day", top_n=2)
    weak_industries = screener.get_weak_industries(period="day", top_n=2)

    assert list(strong.columns) == LEGACY_STOCK_COLUMNS
    assert list(weak.columns) == LEGACY_STOCK_COLUMNS
    assert strong_universe == weak_universe == 3
    assert strong.iloc[0]["證券代號"] == "2330"
    assert weak.iloc[0]["證券代號"] == "2317"
    assert list(strong_industries.columns) == INDUSTRY_COLUMNS
    assert list(weak_industries.columns) == INDUSTRY_COLUMNS
    assert strong_industries.iloc[0]["指數名稱"] == "半導體"
    assert weak_industries.iloc[0]["指數名稱"] == "金融保險"


def test_stock_fallback_error_log_names_source_without_dumping_frame(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    source_frame = _stock_frame().query("證券代號 == '2330'").copy()
    source_frame["diagnostic_sentinel"] = "DATAFRAME_DUMP_SENTINEL"
    fallback = SimpleNamespace(
        frames=(("2330", source_frame),),
        start_date=datetime.combine(TODAY - timedelta(days=30), datetime.min.time()),
        days_back=30,
        source_count=1,
        source="csv",
        missing_source=False,
    )
    screener = StockScreener(
        _config(tmp_path),
        min_price=0,
        recent_stock_provider=lambda _period, _volume_lookback: None,
        stock_fallback_provider=lambda *_args: fallback,
    )
    monkeypatch.setattr(
        screener,
        "_generate_strong_stock_reasons",
        MagicMock(side_effect=RuntimeError("synthetic reason failure")),
    )
    caplog.set_level(logging.DEBUG, logger="decision_module.stock_screener")

    screener.get_strong_stocks(period="day")

    assert "csv:2330" in caplog.text
    assert "synthetic reason failure" in caplog.text
    assert "DATAFRAME_DUMP_SENTINEL" not in caplog.text
