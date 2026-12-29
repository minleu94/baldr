"""TWSE MIS raw quote 解析、Paper 契約欄位與官方交易日曆對帳。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import json
from urllib.parse import urlencode

from data_module.formal_daily_input.constants_and_types import (
    FormalDailyInputProducerError,
    RULE_SESSION_CLOSE,
    RULE_SESSION_OPEN,
    TAIPEI,
    TWSE_MIS_STOCK_INFO_ENDPOINT,
)
from data_module.formal_daily_input.io_and_hash_helpers import _safe_error
from data_module.formal_daily_input.record_validators import (
    _canonical_date_text,
    _decimal_object,
    _record_date,
    _record_decimal,
    _record_int,
    _record_sequence,
    _record_text,
    _required_date_object,
)
from data_module.official_trading_calendar import OfficialTradingCalendar


def _twse_mis_request_url(request_channels: str) -> str:
    return TWSE_MIS_STOCK_INFO_ENDPOINT + "?" + urlencode(
        {"ex_ch": request_channels, "json": "1", "delay": "0"}
    )


def _parse_twse_mis_raw_rows(
    raw_response: bytes,
    *,
    request_channels: str,
    execution_date: date,
    captured_at: datetime,
) -> tuple[list[dict[str, object]], str | None]:
    """Rebuild quote rows from the fixed TWSE MIS wire response contract."""

    try:
        payload_value = json.loads(raw_response.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        return [], "market_source_capture_raw_response_json_invalid"
    if not isinstance(payload_value, Mapping):
        return [], "market_source_capture_raw_response_not_object"
    rtcode = payload_value.get("rtcode")
    if type(rtcode) is not str or rtcode not in {"000", "0", "0000"}:
        return [], "market_source_capture_raw_response_status_invalid"
    rtmessage = payload_value.get("rtmessage")
    if type(rtmessage) is not str or rtmessage != "OK":
        return [], "market_source_capture_raw_response_message_invalid"
    messages = payload_value.get("msgArray")
    if not isinstance(messages, list) or not messages:
        return [], "market_source_capture_raw_response_rows_missing"
    requested_codes: list[str] = []
    requested_exchanges: dict[str, str] = {}
    for channel in request_channels.split("|"):
        if channel[:4] not in {"tse_", "otc_"} or not channel.endswith(".tw"):
            return [], "market_source_capture_request_channel_invalid"
        code = channel[4:-3]
        if len(code) != 4 or not code.isdigit() or code in requested_codes:
            return [], "market_source_capture_request_channel_invalid"
        requested_codes.append(code)
        requested_exchanges[code] = channel[:3]
    requested = set(requested_codes)
    rows: list[dict[str, object]] = []
    seen_codes: set[str] = set()
    for message in messages:
        if not isinstance(message, Mapping):
            return [], "market_source_capture_raw_response_row_invalid"
        stock_code = message.get("c")
        if not isinstance(stock_code, str) or stock_code not in requested:
            return [], "market_source_capture_raw_response_symbol_mismatch"
        if message.get("ex") != requested_exchanges[stock_code] or stock_code in seen_codes:
            return [], "market_source_capture_raw_response_symbol_invalid"
        trade_date = message.get("d")
        if not isinstance(trade_date, str) or trade_date != execution_date.strftime("%Y%m%d"):
            return [], "market_source_capture_raw_response_date_mismatch"
        tlong = message.get("tlong")
        if not isinstance(tlong, str) or not tlong.isdigit():
            return [], "market_source_capture_raw_response_timestamp_invalid"
        timestamp_millis = int(tlong)
        seconds, milliseconds = divmod(timestamp_millis, 1000)
        try:
            row_event_at = (
                datetime.fromtimestamp(seconds, tz=timezone.utc)
                + timedelta(milliseconds=milliseconds)
            )
        except (OverflowError, OSError, ValueError):
            return [], "market_source_capture_raw_response_timestamp_invalid"
        row_event_local = row_event_at.astimezone(TAIPEI)
        if row_event_local.date() != execution_date:
            return [], "market_source_capture_raw_response_event_date_mismatch"
        if not RULE_SESSION_OPEN <= row_event_local.time().replace(tzinfo=None) < RULE_SESSION_CLOSE:
            # 開盤瞬間 MIS 可回傳同日尚未成交的盤前列；拒絕該列，僅允許
            # 排程有限重取。價格、日期、時鐘不補造，盤後／錯日仍永久拒絕。
            capture_local = captured_at.astimezone(TAIPEI)
            opening = datetime.combine(execution_date, RULE_SESSION_OPEN, tzinfo=TAIPEI)
            if (
                opening <= capture_local < opening + timedelta(minutes=2)
                and opening - timedelta(minutes=1) <= row_event_local < opening
                and message.get("t") == row_event_local.strftime("%H:%M:%S")
                and message.get("o") == "-"
                and message.get("z") == "-"
                and message.get("v") == "0"
            ):
                return [], "market_source_capture_raw_response_session_open_not_ready"
            return [], "market_source_capture_raw_response_event_outside_session"
        if row_event_at > captured_at:
            return [], "market_source_capture_raw_response_event_after_capture"
        trade_time = message.get("t")
        if not isinstance(trade_time, str) or trade_time != row_event_local.strftime("%H:%M:%S"):
            return [], "market_source_capture_raw_response_time_field_mismatch"
        try:
            open_price = _capture_decimal(message.get("o"), allow_none=False)
        except (TypeError, ValueError, FormalDailyInputProducerError):
            return [], "market_source_capture_raw_response_open_price_invalid"
        if open_price is None or open_price <= 0:
            return [], "market_source_capture_raw_response_open_price_invalid"
        seen_codes.add(stock_code)
        rows.append(
            {
                "raw_row_id": f"{requested_exchanges[stock_code]}:{stock_code}:{tlong}",
                "stock_code": stock_code,
                "execution_date": execution_date.isoformat(),
                "observed_at": row_event_at.isoformat(),
                "price": format(open_price, "f"),
                "exchange": requested_exchanges[stock_code],
                "tlong": tlong,
            }
        )
    if seen_codes != requested:
        return [], "market_source_capture_raw_response_requested_symbol_missing"
    return rows, None


_PAPER_CAPTURE_MISSING = object()


def _paper_fill_contract_value(
    raw_fill: object,
    item: Mapping[str, object],
    field: str,
) -> object:
    """Read a persisted fill field without treating ``None`` as absent."""

    if isinstance(raw_fill, Mapping) and field in raw_fill:
        return raw_fill[field]
    if raw_fill is not None and hasattr(raw_fill, field):
        return getattr(raw_fill, field)
    if field in item:
        return item[field]
    return _PAPER_CAPTURE_MISSING


def _capture_decimal(value: object, *, allow_none: bool) -> Decimal | None:
    if value is None and allow_none:
        return None
    # Captured wire rows are canonical strings, while the read-only Paper
    # ledger reader deliberately exposes validated ``Decimal`` values from
    # ``PaperTradeFill``.  Accept both representations without ever coercing
    # a binary float (which could hide a price mismatch).
    if isinstance(value, Decimal):
        parsed = value
    elif isinstance(value, str) and value.strip():
        try:
            parsed = Decimal(value)
        except InvalidOperation as error:
            raise ValueError("capture Decimal is invalid") from error
    else:
        raise ValueError("capture Decimal must be a canonical string or Decimal")
    if not parsed.is_finite():
        raise ValueError("capture Decimal must be finite")
    return parsed


def _validate_snapshot_calendar_adjacency(
    snapshots: Sequence[Mapping[str, object]],
    calendar: OfficialTradingCalendar,
) -> None:
    """證明每個 output boundary 的 input 是前一個官方交易日。"""

    get_range = getattr(calendar, "get_trading_days_in_range", None)
    if not callable(get_range):
        raise FormalDailyInputProducerError(
            "official trading calendar range evidence is unavailable"
        )
    for start, end in zip(snapshots, snapshots[1:]):
        start_day = _required_date_object(start.get("decision_date"), "snapshot start date")
        end_day = _required_date_object(end.get("decision_date"), "snapshot end date")
        if end_day <= start_day:
            raise FormalDailyInputProducerError(
                "paper snapshot decision dates are not increasing"
            )
        try:
            rows = get_range(start_day, end_day, allow_online_probe=True)
        except Exception as error:  # noqa: BLE001
            raise FormalDailyInputProducerError(
                f"official calendar range evidence failed:{_safe_error(error)}"
            ) from error
        open_dates: list[str] = []
        for row in rows:
            if not isinstance(row, Mapping):
                raise FormalDailyInputProducerError(
                    "official calendar range row is invalid"
                )
            if row.get("is_trading_day") is None:
                raise FormalDailyInputProducerError(
                    "official calendar range contains unknown trading day"
                )
            if row.get("is_trading_day") is True:
                open_dates.append(
                    _canonical_date_text(row.get("date_str"), "calendar date")
                )
        if tuple(open_dates[-2:]) != (start_day.isoformat(), end_day.isoformat()):
            raise FormalDailyInputProducerError(
                "paper snapshots skip an official trading-day boundary"
            )


def _validate_paper_fill_calendar_days(
    fills: Sequence[Mapping[str, object]],
    calendar: OfficialTradingCalendar,
) -> None:
    """確認每筆成交日都有獨立的官方開市證據。"""

    for item in fills:
        event_day = _record_date(item, "event_date", "paper fill")
        try:
            is_trading_day, reason = calendar.is_official_trading_day(
                event_day,
                allow_online_probe=True,
            )
        except Exception as error:  # noqa: BLE001 - unknown source is unsafe
            raise FormalDailyInputProducerError(
                f"paper fill official calendar evidence failed:{_safe_error(error)}"
            ) from error
        if is_trading_day is not True:
            raise FormalDailyInputProducerError(
                "paper fill event date is not an officially proven trading day:"
                f"{event_day.isoformat()}:{reason}"
            )


def _validate_paper_boundary_reconciliation(
    *,
    start: Mapping[str, object],
    end: Mapping[str, object],
    fills: Sequence[Mapping[str, object]],
) -> None:
    start_quantities = {
        _record_text(item, "stock_code", "start position"): _record_int(
            item, "quantity", "start position"
        )
        for item in _record_sequence(start, "positions", "start snapshot")
    }
    end_quantities = {
        _record_text(item, "stock_code", "end position"): _record_int(
            item, "quantity", "end position"
        )
        for item in _record_sequence(end, "positions", "end snapshot")
    }
    deltas: dict[str, int] = {}
    for item in fills:
        symbol = _record_text(item, "stock_code", "paper fill")
        value = _record_int(item, "filled_quantity", "paper fill")
        signed = (
            value
            if _record_text(item, "side", "paper fill") == "buy"
            else -value
        )
        deltas[symbol] = deltas.get(symbol, 0) + signed
    symbols = sorted(set(start_quantities) | set(end_quantities) | set(deltas))
    for symbol in symbols:
        expected = end_quantities.get(symbol, 0) - start_quantities.get(symbol, 0)
        observed = deltas.get(symbol, 0)
        if expected != observed:
            raise FormalDailyInputProducerError(
                f"paper fill quantity reconciliation mismatch:{symbol}"
            )
    start_cash = _decimal_object(start.get("cash_decimal"), "start cash")
    end_cash = _decimal_object(end.get("cash_decimal"), "end cash")
    cash_delta = Decimal("0.00")
    for item in fills:
        gross = _record_decimal(item, "gross_amount", "paper fill")
        # fill_price 已含 slippage；正式現金守恆只結算 commission + tax。
        # total_cost 仍保留完整執行成本歸因，不在此重扣。
        commission = _record_decimal(item, "commission", "paper fill")
        tax = _record_decimal(item, "tax", "paper fill")
        settlement_cost = (commission + tax).quantize(Decimal("0.01"))
        cash_delta += (
            gross - settlement_cost
            if _record_text(item, "side", "paper fill") == "sell"
            else -gross - settlement_cost
        )
    expected_cash = (start_cash + cash_delta).quantize(Decimal("0.01"))
    if end_cash.quantize(Decimal("0.01")) != expected_cash:
        raise FormalDailyInputProducerError(
            "paper fill cash reconciliation mismatch"
        )
