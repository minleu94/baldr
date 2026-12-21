"""Forward Stage 1 六來源 Parser 與 limit_lock 判定器單元測試。"""

from __future__ import annotations

from decimal import Decimal
import hashlib
import json

import pytest

from data_module.prospective_market_event_parsers import (
    compute_tw_price_limits,
    detect_limit_lock_events,
    parse_roc_date_range,
    parse_roc_or_ad_date,
    parse_stage1_source_payload,
    tw_tick_size,
)
from data_module.prospective_market_event_shadow_capture import TPEX_REDUCTION_SOURCE_ID


OBSERVED_AT = "2026-12-21T14:30:00+08:00"


def _sha256(body: bytes) -> str:
    return "sha256:" + hashlib.sha256(body).hexdigest()


def test_parse_tpex_ex_right_dividend_handles_official_typo_and_no_backfill_available_date() -> None:
    body = json.dumps(
        [
            {
                "SecuritiesCompanyCode": "6488",
                "CompanyName": "環球晶",
                "ExRrightsExDividendDate": "1151221",
                "ExRightOrExDividend": "除息",
                "CashDividend": "12.50",
                "StockDividend": "0",
            }
        ],
        ensure_ascii=False,
    ).encode("utf-8")
    # 故意以隔日 observed_at 驗證 available_date 不可被交易日 2026-12-21 回推
    records = parse_stage1_source_payload(
        source_id="tpex.ex_right_dividend.openapi",
        body=body,
        raw_sha256=_sha256(body),
        observed_at="2026-12-22T09:00:00+08:00",
    )
    assert len(records) == 1
    rec = records[0]
    assert rec.market == "tpex"
    assert rec.family == "corporate_action"
    assert rec.symbol == "6488"
    assert rec.event_type == "ex_dividend"
    assert rec.effective_from == "2026-12-21"
    assert rec.available_date == "2026-12-22"
    assert rec.raw_sha256 == _sha256(body)
    assert rec.observed_at == "2026-12-22T09:00:00+08:00"
    assert rec.revision_vintage.startswith("2026-12-22@")
    assert rec.tradability_evidence["cash_dividend"] == "12.50"

    # 實測 TPEx OpenAPI 尚未公告金額之合法空值字串
    unannounced_body = json.dumps(
        [
            {
                "SecuritiesCompanyCode": "6488",
                "ExRrightsExDividendDate": "1151225",
                "ExRightOrExDividend": "除息",
                "CashDividend": "尚未公告",
                "StockDividend": "不適用",
            }
        ],
        ensure_ascii=False,
    ).encode("utf-8")
    unannounced_records = parse_stage1_source_payload(
        source_id="tpex.ex_right_dividend.openapi",
        body=unannounced_body,
        raw_sha256=_sha256(unannounced_body),
        observed_at=OBSERVED_AT,
        capture_date="2026-12-22",
    )
    assert len(unannounced_records) == 1
    assert unannounced_records[0].tradability_evidence["cash_dividend"] is None
    assert unannounced_records[0].tradability_evidence["stock_dividend"] is None


def test_parse_tpex_capital_reduction_revivt_valid_zero_and_fail_closed() -> None:
    empty_body = json.dumps(
        {
            "stat": "ok",
            "date": "20261221~20261221",
            "tables": [
                {
                    "fields": ["恢復買賣日期", "股票代號", "減資恢復買賣開始日參考價格"],
                    "totalCount": 0,
                    "data": [],
                }
            ],
        },
        ensure_ascii=False,
    ).encode("utf-8")
    assert (
        parse_stage1_source_payload(
            source_id=TPEX_REDUCTION_SOURCE_ID,
            body=empty_body,
            raw_sha256=_sha256(empty_body),
            observed_at=OBSERVED_AT,
            capture_date="2026-12-21",
        )
        == ()
    )

    valid_body = json.dumps(
        {
            "stat": "ok",
            "date": "20261221~20261221",
            "tables": [
                {
                    "fields": ["恢復買賣日期", "股票代號", "減資恢復買賣開始日參考價格"],
                    "totalCount": 1,
                    "data": [["1151221", "3105", "42.50"]],
                }
            ],
        },
        ensure_ascii=False,
    ).encode("utf-8")
    records = parse_stage1_source_payload(
        source_id=TPEX_REDUCTION_SOURCE_ID,
        body=valid_body,
        raw_sha256=_sha256(valid_body),
        observed_at=OBSERVED_AT,
        capture_date="2026-12-21",
    )
    assert len(records) == 1
    assert records[0].event_type == "capital_reduction"
    assert records[0].symbol == "3105"
    assert records[0].effective_from == "2026-12-21"
    assert records[0].tradability_evidence["reference_price"] == "42.50"

    bad_count_body = json.dumps(
        {
            "stat": "ok",
            "date": "20261221~20261221",
            "tables": [
                {
                    "fields": ["恢復買賣日期", "股票代號", "減資恢復買賣開始日參考價格"],
                    "totalCount": 2,
                    "data": [["1151221", "3105", "42.50"]],
                }
            ],
        },
        ensure_ascii=False,
    ).encode("utf-8")
    with pytest.raises(ValueError, match="tpex_capital_reduction_invalid_table_schema"):
        parse_stage1_source_payload(
            source_id=TPEX_REDUCTION_SOURCE_ID,
            body=bad_count_body,
            raw_sha256=_sha256(bad_count_body),
            observed_at=OBSERVED_AT,
            capture_date="2026-12-21",
        )


def test_parse_twse_disposition_and_attention_including_empty_sentinel() -> None:
    disp_body = json.dumps(
        [
            {
                "Date": "1151221",
                "Code": "2330",
                "Name": "台積電",
                "DispositionPeriod": "115/12/21～115/12/28",
                "DispositionMeasures": "每5分鐘撮合一次，預收款券",
            }
        ],
        ensure_ascii=False,
    ).encode("utf-8")
    disp_rows = parse_stage1_source_payload(
        source_id="twse.disposition.openapi",
        body=disp_body,
        raw_sha256=_sha256(disp_body),
        observed_at=OBSERVED_AT,
    )
    assert len(disp_rows) == 1
    d = disp_rows[0]
    assert d.effective_from == "2026-12-21"
    assert d.effective_to == "2026-12-28"
    assert d.matching_session == "periodic_call_auction_5m"
    assert d.restriction_direction == "both_sides_prepaid_restricted"

    sentinel_body = b'[{"Number":"0","Code":"","Date":""}]'
    assert (
        parse_stage1_source_payload(
            source_id="twse.attention.openapi",
            body=sentinel_body,
            raw_sha256=_sha256(sentinel_body),
            observed_at=OBSERVED_AT,
        )
        == ()
    )

    attn_body = json.dumps(
        [
            {
                "Number": "1",
                "Code": "2603",
                "Date": "1151221",
                "TradingInfoForAttention": "最近六個營業日累積收盤價漲幅達32%",
            }
        ],
        ensure_ascii=False,
    ).encode("utf-8")
    attn_rows = parse_stage1_source_payload(
        source_id="twse.attention.openapi",
        body=attn_body,
        raw_sha256=_sha256(attn_body),
        observed_at=OBSERVED_AT,
    )
    assert len(attn_rows) == 1
    assert attn_rows[0].event_type == "attention_stock"
    assert attn_rows[0].symbol == "2603"
    assert attn_rows[0].effective_from == "2026-12-21"


def test_parse_tpex_disposition_and_attention_no_slash_range() -> None:
    disp_body = json.dumps(
        [
            {
                "Date": "1151221",
                "SecuritiesCompanyCode": "8069",
                "CompanyName": "元太",
                "DispositionPeriod": "1151222~1151229",
                "DispositionCondition": "每20分鐘撮合一次",
            }
        ],
        ensure_ascii=False,
    ).encode("utf-8")
    disp_rows = parse_stage1_source_payload(
        source_id="tpex.disposition.openapi",
        body=disp_body,
        raw_sha256=_sha256(disp_body),
        observed_at=OBSERVED_AT,
    )
    assert len(disp_rows) == 1
    assert disp_rows[0].effective_from == "2026-12-22"
    assert disp_rows[0].effective_to == "2026-12-29"
    assert disp_rows[0].matching_session == "periodic_call_auction_20m"
    assert disp_rows[0].restriction_direction == "both_sides_restricted"

    attn_body = json.dumps(
        [
            {
                "Date": "1151221",
                "SecuritiesCompanyCode": "5274",
                "TradingInformationForAttention": "當日週轉率過高",
            }
        ],
        ensure_ascii=False,
    ).encode("utf-8")
    attn_rows = parse_stage1_source_payload(
        source_id="tpex.attention.openapi",
        body=attn_body,
        raw_sha256=_sha256(attn_body),
        observed_at=OBSERVED_AT,
    )
    assert len(attn_rows) == 1
    assert attn_rows[0].symbol == "5274"
    assert attn_rows[0].event_type == "attention_stock"
    assert attn_rows[0].effective_from == "2026-12-21"


def test_malformed_dates_ranges_and_temporal_metadata_fail_closed() -> None:
    with pytest.raises(ValueError):
        parse_roc_or_ad_date("1150230")
    with pytest.raises(ValueError, match="reversed_date_range"):
        parse_roc_date_range("115/12/28～115/12/21")
    with pytest.raises(ValueError, match="naive_observed_at_forbidden"):
        parse_stage1_source_payload(
            source_id="tpex.attention.openapi",
            body=b"[]",
            raw_sha256=_sha256(b"[]"),
            observed_at="2026-12-21T14:30:00",
        )
    with pytest.raises(ValueError, match="invalid_raw_sha256"):
        parse_stage1_source_payload(
            source_id="tpex.attention.openapi",
            body=b"[]",
            raw_sha256="md5:1234",
            observed_at=OBSERVED_AT,
        )
    with pytest.raises(ValueError, match="available_date_before_observed_date"):
        parse_stage1_source_payload(
            source_id="tpex.attention.openapi",
            body=b"[]",
            raw_sha256=_sha256(b"[]"),
            observed_at="2026-12-22T09:00:00+08:00",
            available_date="2026-12-21",
        )


def test_limit_lock_decimal_precision_directions_and_float_forbidden() -> None:
    assert tw_tick_size(Decimal("9.99")) == Decimal("0.01")
    assert tw_tick_size(Decimal("10.00")) == Decimal("0.05")
    assert tw_tick_size(Decimal("50.00")) == Decimal("0.1")
    assert tw_tick_size(Decimal("100.00")) == Decimal("0.5")
    assert tw_tick_size(Decimal("500.00")) == Decimal("1")
    assert tw_tick_size(Decimal("1000.00")) == Decimal("5")

    # prev_close = 100.0 -> limit_up = 110.0, limit_down = 90.0
    up, down = compute_tw_price_limits(Decimal("100.0"))
    assert up == Decimal("110.0")
    assert down == Decimal("90.0")

    # prev_close = 123.5 -> raw_up=135.85 (floor 0.5 -> 135.5), raw_down=111.15 (ceil 0.5 -> 111.5)
    up2, down2 = compute_tw_price_limits(Decimal("123.5"))
    assert up2 == Decimal("135.5")
    assert down2 == Decimal("111.5")

    price_sha = _sha256(b"official-daily-price-2026-12-21")
    rows = [
        {
            "symbol": "2330",
            "market": "twse",
            "trade_date": "2026-12-21",
            "prev_close": Decimal("1000"),
            "open": Decimal("1100"),
            "high": Decimal("1100"),
            "low": Decimal("1100"),
            "close": Decimal("1100"),
            "volume": 500,
            "price_source_sha256": price_sha,
        },
        {
            "symbol": "6488",
            "market": "tpex",
            "trade_date": "2026-12-21",
            "prev_close": Decimal("100.0"),
            "open": Decimal("90.0"),
            "high": Decimal("90.0"),
            "low": Decimal("90.0"),
            "close": Decimal("90.0"),
            "volume": 0,
            "price_source_sha256": price_sha,
        },
        {
            # 盤中有打開（非一字鎖死），不應被判為 limit_lock
            "symbol": "2317",
            "market": "twse",
            "trade_date": "2026-12-21",
            "prev_close": Decimal("100.0"),
            "open": Decimal("105.0"),
            "high": Decimal("110.0"),
            "low": Decimal("105.0"),
            "close": Decimal("110.0"),
            "volume": 12000,
            "price_source_sha256": price_sha,
        },
    ]
    events = detect_limit_lock_events(rows, observed_at=OBSERVED_AT)
    assert len(events) == 2

    up_ev = events[0]
    assert up_ev.symbol == "2330"
    assert up_ev.event_type == "limit_up_locked"
    assert up_ev.restriction_direction == "buy_blocked"
    assert up_ev.matching_session == "full_day_one_tick_lock_with_volume"
    assert up_ev.tradability_evidence["buy_tradable"] is False
    assert up_ev.tradability_evidence["sell_tradable"] is True
    assert up_ev.tradability_evidence["price_source_sha256"] == price_sha

    down_ev = events[1]
    assert down_ev.symbol == "6488"
    assert down_ev.event_type == "limit_down_locked"
    assert down_ev.restriction_direction == "sell_blocked"
    assert down_ev.matching_session == "full_day_one_tick_lock_zero_volume"
    assert down_ev.tradability_evidence["buy_tradable"] is True
    assert down_ev.tradability_evidence["sell_tradable"] is False

    # 嚴禁裸 float 傳入金融計算
    with pytest.raises(TypeError, match="float_forbidden_in_financial_calc"):
        detect_limit_lock_events(
            [
                {
                    "symbol": "2330",
                    "market": "twse",
                    "trade_date": "2026-12-21",
                    "prev_close": 100.0,
                    "open": Decimal("110.0"),
                    "high": Decimal("110.0"),
                    "low": Decimal("110.0"),
                    "close": Decimal("110.0"),
                    "volume": 10,
                    "price_source_sha256": price_sha,
                }
            ],
            observed_at=OBSERVED_AT,
        )
