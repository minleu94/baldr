"""Forward 前瞻市場事件六來源正式 Parser 與漲跌停鎖死（limit_lock）判定器。

本模組為 Stage 1 影子擷取六個官方端點提供嚴格 schema 驗證、民國日期／區間解析、
時間資格（temporal eligibility）檢查，以及台股 TWSE／TPEx 漲跌停鎖死判定。

硬性規則：
1. 所有金融價格與漲跌停計算一律使用 `Decimal`，嚴禁裸 `float`。
2. 每筆解析結果必帶 `raw_sha256`、`observed_at`（timezone-aware）、`available_date`
   （不得用交易日回推可得日）與 `revision_vintage`。
3. 無法解析的日期、區間、欄位或格式一律 fail-closed 拋出 `ValueError`，絕不靜默略過。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR
import json
import re
from typing import Any, Mapping, Sequence
from zoneinfo import ZoneInfo

from data_module.prospective_market_event_shadow_capture import TPEX_REDUCTION_SOURCE_ID


TAIWAN_TZ = ZoneInfo("Asia/Taipei")
PARSER_VERSION = "prospective-market-event-parsers.v1"
LIMIT_LOCK_RULE_VERSION = "tw_price_limit_10pct_v1"

_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_ROC_7_RE = re.compile(r"^(\d{2,3})(\d{2})(\d{2})$")
_ROC_SLASH_RE = re.compile(r"^(\d{2,3})/(\d{1,2})/(\d{1,2})$")
_AD_8_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})$")
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_RANGE_SEP_RE = re.compile(r"\s*[~～\-－至]\s*")
_INTERVAL_MIN_RE = re.compile(r"每\s*(\d+)\s*分鐘")

SUPPORTED_STAGE1_SOURCE_IDS = frozenset(
    {
        "tpex.ex_right_dividend.openapi",
        TPEX_REDUCTION_SOURCE_ID,
        "twse.disposition.openapi",
        "twse.attention.openapi",
        "tpex.disposition.openapi",
        "tpex.attention.openapi",
    }
)


@dataclass(frozen=True)
class ParsedMarketEventRecord:
    """已通過 schema 與時間資格驗證的前瞻市場事件標準紀錄。"""

    source_id: str
    market: str  # "twse" | "tpex"
    family: str  # "corporate_action" | "trading_restriction"
    symbol: str
    event_type: str
    effective_from: str  # ISO YYYY-MM-DD
    effective_to: str | None  # ISO YYYY-MM-DD 或 None
    announcement_date: str | None  # ISO YYYY-MM-DD 或 None
    raw_sha256: str
    observed_at: str  # timezone-aware ISO-8601
    available_date: str  # ISO YYYY-MM-DD（不可由交易日回推）
    revision_vintage: str
    restriction_direction: str | None = None
    matching_session: str | None = None
    tradability_evidence: Mapping[str, Any] = field(default_factory=dict)
    raw_row: Mapping[str, Any] = field(default_factory=dict)
    parser_version: str = PARSER_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "market": self.market,
            "family": self.family,
            "symbol": self.symbol,
            "event_type": self.event_type,
            "effective_from": self.effective_from,
            "effective_to": self.effective_to,
            "announcement_date": self.announcement_date,
            "raw_sha256": self.raw_sha256,
            "observed_at": self.observed_at,
            "available_date": self.available_date,
            "revision_vintage": self.revision_vintage,
            "restriction_direction": self.restriction_direction,
            "matching_session": self.matching_session,
            "tradability_evidence": dict(self.tradability_evidence),
            "raw_row": dict(self.raw_row),
            "parser_version": self.parser_version,
        }


def _validate_sha256(raw_sha256: str) -> str:
    text = str(raw_sha256 or "").strip()
    if not _SHA256_RE.match(text):
        raise ValueError(f"invalid_raw_sha256:{text}")
    return text


def _validate_observed_at(observed_at: str) -> datetime:
    text = str(observed_at or "").strip()
    if not text:
        raise ValueError("missing_observed_at")
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"invalid_observed_at:{text}") from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"naive_observed_at_forbidden:{text}")
    return dt


def _validate_iso_date(value: str, *, field_name: str) -> str:
    text = str(value or "").strip()
    if not _ISO_DATE_RE.match(text):
        raise ValueError(f"invalid_iso_date:{field_name}:{text}")
    try:
        parsed = date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"invalid_calendar_date:{field_name}:{text}") from exc
    return parsed.isoformat()


def _resolve_temporal_metadata(
    *,
    raw_sha256: str,
    observed_at: str,
    available_date: str | None,
    revision_vintage: str | None,
) -> tuple[str, str, str, str]:
    """嚴格驗證 raw_sha256 / observed_at / available_date / revision_vintage。

    `available_date` 若未顯式提供，僅允許由 `observed_at` 轉換至台北時區日期取得，
    絕不允許以事件交易日回推可得日。
    """

    valid_sha = _validate_sha256(raw_sha256)
    obs_dt = _validate_observed_at(observed_at)
    obs_iso = obs_dt.isoformat()
    taipei_obs_date = obs_dt.astimezone(TAIWAN_TZ).date().isoformat()

    if available_date is None:
        resolved_available = taipei_obs_date
    else:
        resolved_available = _validate_iso_date(available_date, field_name="available_date")
        if resolved_available < taipei_obs_date:
            raise ValueError(
                f"available_date_before_observed_date:{resolved_available}<{taipei_obs_date}"
            )

    if revision_vintage is None:
        resolved_vintage = f"{resolved_available}@{valid_sha[7:19]}"
    else:
        resolved_vintage = str(revision_vintage).strip()
        if not resolved_vintage:
            raise ValueError("empty_revision_vintage")

    return valid_sha, obs_iso, resolved_available, resolved_vintage


def parse_roc_or_ad_date(value: object, *, field_name: str = "date") -> str:
    """嚴格解析民國年（7 碼／斜線）或西元（8 碼／ISO）日期為 YYYY-MM-DD。"""

    if value is None or isinstance(value, bool):
        raise ValueError(f"missing_date:{field_name}")
    text = str(value).strip()
    if not text:
        raise ValueError(f"empty_date:{field_name}")

    m_iso = _ISO_DATE_RE.match(text)
    if m_iso:
        return _validate_iso_date(text, field_name=field_name)

    m_ad8 = _AD_8_RE.match(text)
    if m_ad8:
        year, month, day = (int(m_ad8.group(1)), int(m_ad8.group(2)), int(m_ad8.group(3)))
        if year < 1912:
            raise ValueError(f"invalid_ad_year:{field_name}:{text}")
        try:
            return date(year, month, day).isoformat()
        except ValueError as exc:
            raise ValueError(f"invalid_calendar_date:{field_name}:{text}") from exc

    m_slash = _ROC_SLASH_RE.match(text)
    if m_slash:
        roc_year, month, day = (int(m_slash.group(1)), int(m_slash.group(2)), int(m_slash.group(3)))
        if roc_year <= 0:
            raise ValueError(f"invalid_roc_year:{field_name}:{text}")
        try:
            return date(roc_year + 1911, month, day).isoformat()
        except ValueError as exc:
            raise ValueError(f"invalid_calendar_date:{field_name}:{text}") from exc

    m_roc7 = _ROC_7_RE.match(text)
    if m_roc7:
        roc_year, month, day = (int(m_roc7.group(1)), int(m_roc7.group(2)), int(m_roc7.group(3)))
        if roc_year <= 0:
            raise ValueError(f"invalid_roc_year:{field_name}:{text}")
        try:
            return date(roc_year + 1911, month, day).isoformat()
        except ValueError as exc:
            raise ValueError(f"invalid_calendar_date:{field_name}:{text}") from exc

    raise ValueError(f"unparseable_date:{field_name}:{text}")


def parse_roc_date_range(value: object, *, field_name: str = "DispositionPeriod") -> tuple[str, str]:
    """嚴格解析民國日期區間（如 `115/12/21～115/12/28` 或 `1151222~1151229`）。"""

    if value is None or isinstance(value, bool):
        raise ValueError(f"missing_date_range:{field_name}")
    text = str(value).strip()
    if not text:
        raise ValueError(f"empty_date_range:{field_name}")

    parts = _RANGE_SEP_RE.split(text)
    if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
        raise ValueError(f"invalid_date_range_format:{field_name}:{text}")

    start_iso = parse_roc_or_ad_date(parts[0], field_name=f"{field_name}.start")
    end_iso = parse_roc_or_ad_date(parts[1], field_name=f"{field_name}.end")
    if end_iso < start_iso:
        raise ValueError(f"reversed_date_range:{field_name}:{start_iso}>{end_iso}")
    return start_iso, end_iso


def _to_decimal(value: object, *, field_name: str, allow_none: bool = False) -> Decimal | None:
    """將數值嚴格轉為 Decimal，禁止傳入裸 float。"""

    if value is None:
        if allow_none:
            return None
        raise ValueError(f"missing_decimal:{field_name}")
    if isinstance(value, bool):
        raise TypeError(f"bool_forbidden_in_financial_calc:{field_name}")
    if isinstance(value, float):
        raise TypeError(f"float_forbidden_in_financial_calc:{field_name}")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"non_finite_decimal:{field_name}")
        return value
    if isinstance(value, int):
        return Decimal(value)
    text = str(value).strip().replace(",", "")
    if not text or text in {"-", "--", "N/A", "尚未公告", "不適用", "無"}:
        if allow_none:
            return None
        raise ValueError(f"empty_decimal:{field_name}")
    try:
        dec = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"invalid_decimal:{field_name}:{value}") from exc
    if not dec.is_finite():
        raise ValueError(f"non_finite_decimal:{field_name}:{value}")
    return dec


def _require_non_empty_str(row: Mapping[str, Any], keys: Sequence[str], *, field_name: str) -> str:
    for key in keys:
        if key in row and row[key] is not None:
            text = str(row[key]).strip()
            if text:
                return text
    raise ValueError(f"missing_required_field:{field_name}")


def _decode_json_bytes(body: bytes) -> Any:
    try:
        return json.loads(body.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid_json_payload:{exc}") from exc


def _extract_disposition_session_and_direction(measure_text: str) -> tuple[str, str, int | None]:
    """從處置措施文字萃取撮合分盤時間與交易限制方向。"""

    text = measure_text.strip()
    interval_match = _INTERVAL_MIN_RE.search(text)
    interval_minutes = int(interval_match.group(1)) if interval_match else None

    if interval_minutes is not None:
        matching_session = f"periodic_call_auction_{interval_minutes}m"
    elif "分盤" in text or "人工管制" in text:
        matching_session = "periodic_call_auction_unspecified"
    else:
        matching_session = "disposition_measure"

    if "預收" in text or "全額" in text or "款券" in text:
        direction = "both_sides_prepaid_restricted"
    else:
        direction = "both_sides_restricted"
    return matching_session, direction, interval_minutes


def parse_tpex_ex_right_dividend(
    body: bytes,
    *,
    raw_sha256: str,
    observed_at: str,
    available_date: str | None = None,
    revision_vintage: str | None = None,
) -> tuple[ParsedMarketEventRecord, ...]:
    """解析 `tpex.ex_right_dividend.openapi`（含官方拼寫 `ExRrightsExDividendDate`）。"""

    valid_sha, obs_iso, avail_date, vintage = _resolve_temporal_metadata(
        raw_sha256=raw_sha256,
        observed_at=observed_at,
        available_date=available_date,
        revision_vintage=revision_vintage,
    )
    payload = _decode_json_bytes(body)
    if not isinstance(payload, list) or not all(isinstance(r, dict) for r in payload):
        raise ValueError("tpex_ex_right_dividend_invalid_payload_type")

    records: list[ParsedMarketEventRecord] = []
    for idx, row in enumerate(payload):
        symbol = _require_non_empty_str(
            row,
            ("SecuritiesCompanyCode", "Code", "股票代號"),
            field_name=f"row[{idx}].symbol",
        )
        raw_ex_date = (
            row.get("ExRrightsExDividendDate")
            if row.get("ExRrightsExDividendDate") not in (None, "")
            else row.get("ExRightsExDividendDate")
        )
        if raw_ex_date in (None, ""):
            raw_ex_date = row.get("Date")
        event_date = parse_roc_or_ad_date(
            raw_ex_date,
            field_name=f"row[{idx}].ExRrightsExDividendDate",
        )

        raw_ann_date = row.get("AnnouncementDate") or row.get("Date")
        announcement_date = (
            parse_roc_or_ad_date(raw_ann_date, field_name=f"row[{idx}].announcement_date")
            if raw_ann_date not in (None, "")
            else None
        )

        ex_label = str(
            row.get("ExRightOrExDividend")
            or row.get("ExRightDividendType")
            or row.get("Type")
            or ""
        ).strip()
        cash_div = _to_decimal(
            row.get("CashDividend") or row.get("CashDividendPerShare"),
            field_name=f"row[{idx}].CashDividend",
            allow_none=True,
        )
        stock_div = _to_decimal(
            row.get("StockDividend") or row.get("StockDividendPerShare"),
            field_name=f"row[{idx}].StockDividend",
            allow_none=True,
        )

        has_right = ("權" in ex_label) or (stock_div is not None and stock_div > Decimal("0"))
        has_div = ("息" in ex_label) or (cash_div is not None and cash_div > Decimal("0"))
        if has_div:
            event_type = "ex_dividend"
        elif has_right:
            event_type = "ex_right"
        else:
            event_type = "ex_dividend"

        evidence: dict[str, Any] = {
            "raw_ex_date": str(raw_ex_date),
            "ex_label": ex_label,
            "includes_ex_right": has_right,
            "includes_ex_dividend": has_div,
            "cash_dividend": str(cash_div) if cash_div is not None else None,
            "stock_dividend": str(stock_div) if stock_div is not None else None,
            "raw_sha256": valid_sha,
        }
        records.append(
            ParsedMarketEventRecord(
                source_id="tpex.ex_right_dividend.openapi",
                market="tpex",
                family="corporate_action",
                symbol=symbol,
                event_type=event_type,
                effective_from=event_date,
                effective_to=event_date,
                announcement_date=announcement_date,
                raw_sha256=valid_sha,
                observed_at=obs_iso,
                available_date=avail_date,
                revision_vintage=vintage,
                tradability_evidence=evidence,
                raw_row=dict(row),
            )
        )
    return tuple(records)


def parse_tpex_capital_reduction_revivt(
    body: bytes,
    *,
    raw_sha256: str,
    observed_at: str,
    available_date: str | None = None,
    revision_vintage: str | None = None,
    capture_date: str | None = None,
) -> tuple[ParsedMarketEventRecord, ...]:
    """解析 `tpex.capital_reduction.revivt`（驗證 `stat=ok`、`totalCount==len(rows)`、合法 0 筆）。"""

    valid_sha, obs_iso, avail_date, vintage = _resolve_temporal_metadata(
        raw_sha256=raw_sha256,
        observed_at=observed_at,
        available_date=available_date,
        revision_vintage=revision_vintage,
    )
    payload = _decode_json_bytes(body)
    if not isinstance(payload, dict) or payload.get("stat") != "ok":
        raise ValueError("tpex_capital_reduction_invalid_stat")

    if capture_date is not None:
        cap_day = date.fromisoformat(_validate_iso_date(capture_date, field_name="capture_date"))
        expected_range = f"{cap_day:%Y%m%d}~{cap_day:%Y%m%d}"
        if payload.get("date") != expected_range:
            raise ValueError(
                f"tpex_capital_reduction_date_mismatch:{payload.get('date')}!={expected_range}"
            )

    tables = payload.get("tables")
    if not isinstance(tables, list) or len(tables) != 1 or not isinstance(tables[0], dict):
        raise ValueError("tpex_capital_reduction_invalid_tables")

    table = tables[0]
    fields = table.get("fields")
    rows = table.get("data")
    required_fields = {"恢復買賣日期", "股票代號", "減資恢復買賣開始日參考價格"}
    if (
        not isinstance(fields, list)
        or not all(isinstance(f, str) for f in fields)
        or len(set(fields)) != len(fields)
        or not required_fields.issubset(fields)
        or not isinstance(rows, list)
        or type(table.get("totalCount")) is not int
        or table["totalCount"] != len(rows)
    ):
        raise ValueError("tpex_capital_reduction_invalid_table_schema")

    if not rows:
        return ()

    date_idx = fields.index("恢復買賣日期")
    sym_idx = fields.index("股票代號")
    ref_price_idx = fields.index("減資恢復買賣開始日參考價格")

    records: list[ParsedMarketEventRecord] = []
    for idx, row in enumerate(rows):
        if not isinstance(row, list) or len(row) != len(fields):
            raise ValueError(f"tpex_capital_reduction_invalid_row_length:{idx}")
        symbol = str(row[sym_idx] or "").strip()
        if not symbol:
            raise ValueError(f"tpex_capital_reduction_empty_symbol:{idx}")
        resume_date = parse_roc_or_ad_date(
            row[date_idx],
            field_name=f"row[{idx}].恢復買賣日期",
        )
        ref_price = _to_decimal(
            row[ref_price_idx],
            field_name=f"row[{idx}].減資恢復買賣開始日參考價格",
            allow_none=True,
        )
        row_map = dict(zip(fields, row))
        records.append(
            ParsedMarketEventRecord(
                source_id=TPEX_REDUCTION_SOURCE_ID,
                market="tpex",
                family="corporate_action",
                symbol=symbol,
                event_type="capital_reduction",
                effective_from=resume_date,
                effective_to=resume_date,
                announcement_date=None,
                raw_sha256=valid_sha,
                observed_at=obs_iso,
                available_date=avail_date,
                revision_vintage=vintage,
                tradability_evidence={
                    "resume_date": resume_date,
                    "reference_price": str(ref_price) if ref_price is not None else None,
                    "raw_sha256": valid_sha,
                },
                raw_row=row_map,
            )
        )
    return tuple(records)


def parse_twse_disposition(
    body: bytes,
    *,
    raw_sha256: str,
    observed_at: str,
    available_date: str | None = None,
    revision_vintage: str | None = None,
) -> tuple[ParsedMarketEventRecord, ...]:
    """解析 `twse.disposition.openapi`（含民國斜線區間與分盤撮合條件）。"""

    valid_sha, obs_iso, avail_date, vintage = _resolve_temporal_metadata(
        raw_sha256=raw_sha256,
        observed_at=observed_at,
        available_date=available_date,
        revision_vintage=revision_vintage,
    )
    payload = _decode_json_bytes(body)
    if not isinstance(payload, list) or not all(isinstance(r, dict) for r in payload):
        raise ValueError("twse_disposition_invalid_payload_type")

    records: list[ParsedMarketEventRecord] = []
    for idx, row in enumerate(payload):
        symbol = _require_non_empty_str(row, ("Code", "股票代號"), field_name=f"row[{idx}].Code")
        eff_from, eff_to = parse_roc_date_range(
            row.get("DispositionPeriod"),
            field_name=f"row[{idx}].DispositionPeriod",
        )
        raw_ann = row.get("Date")
        announcement_date = (
            parse_roc_or_ad_date(raw_ann, field_name=f"row[{idx}].Date")
            if raw_ann not in (None, "")
            else None
        )
        measures = str(
            row.get("DispositionMeasures") or row.get("Detail") or ""
        ).strip()
        matching_session, direction, interval_minutes = _extract_disposition_session_and_direction(
            measures
        )
        records.append(
            ParsedMarketEventRecord(
                source_id="twse.disposition.openapi",
                market="twse",
                family="trading_restriction",
                symbol=symbol,
                event_type="disposition_stock",
                effective_from=eff_from,
                effective_to=eff_to,
                announcement_date=announcement_date,
                raw_sha256=valid_sha,
                observed_at=obs_iso,
                available_date=avail_date,
                revision_vintage=vintage,
                restriction_direction=direction,
                matching_session=matching_session,
                tradability_evidence={
                    "disposition_period": str(row.get("DispositionPeriod") or ""),
                    "disposition_measures": measures,
                    "matching_interval_minutes": interval_minutes,
                    "raw_sha256": valid_sha,
                },
                raw_row=dict(row),
            )
        )
    return tuple(records)


def parse_twse_attention(
    body: bytes,
    *,
    raw_sha256: str,
    observed_at: str,
    available_date: str | None = None,
    revision_vintage: str | None = None,
) -> tuple[ParsedMarketEventRecord, ...]:
    """解析 `twse.attention.openapi`（含合法空值哨兵 `Number='0', Code='', Date=''`）。"""

    valid_sha, obs_iso, avail_date, vintage = _resolve_temporal_metadata(
        raw_sha256=raw_sha256,
        observed_at=observed_at,
        available_date=available_date,
        revision_vintage=revision_vintage,
    )
    payload = _decode_json_bytes(body)
    if not isinstance(payload, list) or not all(isinstance(r, dict) for r in payload):
        raise ValueError("twse_attention_invalid_payload_type")

    if len(payload) == 1:
        sentinel = payload[0]
        if (
            sentinel.get("Number") == "0"
            and sentinel.get("Code") == ""
            and sentinel.get("Date") == ""
        ):
            return ()

    records: list[ParsedMarketEventRecord] = []
    for idx, row in enumerate(payload):
        symbol = _require_non_empty_str(row, ("Code", "股票代號"), field_name=f"row[{idx}].Code")
        attention_date = parse_roc_or_ad_date(
            row.get("Date"),
            field_name=f"row[{idx}].Date",
        )
        records.append(
            ParsedMarketEventRecord(
                source_id="twse.attention.openapi",
                market="twse",
                family="trading_restriction",
                symbol=symbol,
                event_type="attention_stock",
                effective_from=attention_date,
                effective_to=attention_date,
                announcement_date=attention_date,
                raw_sha256=valid_sha,
                observed_at=obs_iso,
                available_date=avail_date,
                revision_vintage=vintage,
                restriction_direction="attention_only",
                matching_session="continuous_trading",
                tradability_evidence={
                    "trading_info": str(row.get("TradingInfoForAttention") or ""),
                    "raw_sha256": valid_sha,
                },
                raw_row=dict(row),
            )
        )
    return tuple(records)


def parse_tpex_disposition(
    body: bytes,
    *,
    raw_sha256: str,
    observed_at: str,
    available_date: str | None = None,
    revision_vintage: str | None = None,
) -> tuple[ParsedMarketEventRecord, ...]:
    """解析 `tpex.disposition.openapi`（含民國無斜線區間 `1151222~1151229` 與分盤條件）。"""

    valid_sha, obs_iso, avail_date, vintage = _resolve_temporal_metadata(
        raw_sha256=raw_sha256,
        observed_at=observed_at,
        available_date=available_date,
        revision_vintage=revision_vintage,
    )
    payload = _decode_json_bytes(body)
    if not isinstance(payload, list) or not all(isinstance(r, dict) for r in payload):
        raise ValueError("tpex_disposition_invalid_payload_type")

    records: list[ParsedMarketEventRecord] = []
    for idx, row in enumerate(payload):
        symbol = _require_non_empty_str(
            row,
            ("SecuritiesCompanyCode", "Code", "股票代號"),
            field_name=f"row[{idx}].SecuritiesCompanyCode",
        )
        eff_from, eff_to = parse_roc_date_range(
            row.get("DispositionPeriod"),
            field_name=f"row[{idx}].DispositionPeriod",
        )
        raw_ann = row.get("Date")
        announcement_date = (
            parse_roc_or_ad_date(raw_ann, field_name=f"row[{idx}].Date")
            if raw_ann not in (None, "")
            else None
        )
        condition = str(
            row.get("DispositionCondition")
            or row.get("DispositionMeasures")
            or row.get("Detail")
            or ""
        ).strip()
        matching_session, direction, interval_minutes = _extract_disposition_session_and_direction(
            condition
        )
        records.append(
            ParsedMarketEventRecord(
                source_id="tpex.disposition.openapi",
                market="tpex",
                family="trading_restriction",
                symbol=symbol,
                event_type="disposition_stock",
                effective_from=eff_from,
                effective_to=eff_to,
                announcement_date=announcement_date,
                raw_sha256=valid_sha,
                observed_at=obs_iso,
                available_date=avail_date,
                revision_vintage=vintage,
                restriction_direction=direction,
                matching_session=matching_session,
                tradability_evidence={
                    "disposition_period": str(row.get("DispositionPeriod") or ""),
                    "disposition_condition": condition,
                    "matching_interval_minutes": interval_minutes,
                    "raw_sha256": valid_sha,
                },
                raw_row=dict(row),
            )
        )
    return tuple(records)


def parse_tpex_attention(
    body: bytes,
    *,
    raw_sha256: str,
    observed_at: str,
    available_date: str | None = None,
    revision_vintage: str | None = None,
) -> tuple[ParsedMarketEventRecord, ...]:
    """解析 `tpex.attention.openapi`。"""

    valid_sha, obs_iso, avail_date, vintage = _resolve_temporal_metadata(
        raw_sha256=raw_sha256,
        observed_at=observed_at,
        available_date=available_date,
        revision_vintage=revision_vintage,
    )
    payload = _decode_json_bytes(body)
    if not isinstance(payload, list) or not all(isinstance(r, dict) for r in payload):
        raise ValueError("tpex_attention_invalid_payload_type")

    records: list[ParsedMarketEventRecord] = []
    for idx, row in enumerate(payload):
        symbol = _require_non_empty_str(
            row,
            ("SecuritiesCompanyCode", "Code", "股票代號"),
            field_name=f"row[{idx}].SecuritiesCompanyCode",
        )
        attention_date = parse_roc_or_ad_date(
            row.get("Date"),
            field_name=f"row[{idx}].Date",
        )
        records.append(
            ParsedMarketEventRecord(
                source_id="tpex.attention.openapi",
                market="tpex",
                family="trading_restriction",
                symbol=symbol,
                event_type="attention_stock",
                effective_from=attention_date,
                effective_to=attention_date,
                announcement_date=attention_date,
                raw_sha256=valid_sha,
                observed_at=obs_iso,
                available_date=avail_date,
                revision_vintage=vintage,
                restriction_direction="attention_only",
                matching_session="continuous_trading",
                tradability_evidence={
                    "trading_info": str(
                        row.get("TradingInformationForAttention")
                        or row.get("Reasons")
                        or ""
                    ),
                    "raw_sha256": valid_sha,
                },
                raw_row=dict(row),
            )
        )
    return tuple(records)


def parse_stage1_source_payload(
    *,
    source_id: str,
    body: bytes,
    raw_sha256: str,
    observed_at: str,
    available_date: str | None = None,
    revision_vintage: str | None = None,
    capture_date: str | None = None,
) -> tuple[ParsedMarketEventRecord, ...]:
    """統一派發六個 Stage 1 官方來源之嚴格解析器。"""

    if source_id == "tpex.ex_right_dividend.openapi":
        return parse_tpex_ex_right_dividend(
            body,
            raw_sha256=raw_sha256,
            observed_at=observed_at,
            available_date=available_date,
            revision_vintage=revision_vintage,
        )
    if source_id == TPEX_REDUCTION_SOURCE_ID:
        return parse_tpex_capital_reduction_revivt(
            body,
            raw_sha256=raw_sha256,
            observed_at=observed_at,
            available_date=available_date,
            revision_vintage=revision_vintage,
            capture_date=capture_date,
        )
    if source_id == "twse.disposition.openapi":
        return parse_twse_disposition(
            body,
            raw_sha256=raw_sha256,
            observed_at=observed_at,
            available_date=available_date,
            revision_vintage=revision_vintage,
        )
    if source_id == "twse.attention.openapi":
        return parse_twse_attention(
            body,
            raw_sha256=raw_sha256,
            observed_at=observed_at,
            available_date=available_date,
            revision_vintage=revision_vintage,
        )
    if source_id == "tpex.disposition.openapi":
        return parse_tpex_disposition(
            body,
            raw_sha256=raw_sha256,
            observed_at=observed_at,
            available_date=available_date,
            revision_vintage=revision_vintage,
        )
    if source_id == "tpex.attention.openapi":
        return parse_tpex_attention(
            body,
            raw_sha256=raw_sha256,
            observed_at=observed_at,
            available_date=available_date,
            revision_vintage=revision_vintage,
        )
    raise ValueError(f"unsupported_stage1_source_id:{source_id}")


# ---------------------------------------------------------------------------
# 台股 TWSE／TPEx 漲跌停鎖死（limit_lock）判定器（純 Decimal 精度）
# ---------------------------------------------------------------------------


def tw_tick_size(price: Decimal) -> Decimal:
    """回傳台股普通股升降單位（tick size，純 Decimal）。"""

    if isinstance(price, float) or not isinstance(price, Decimal):
        raise TypeError("price_must_be_decimal")
    if price <= Decimal("0"):
        raise ValueError(f"non_positive_price:{price}")
    if price < Decimal("10"):
        return Decimal("0.01")
    if price < Decimal("50"):
        return Decimal("0.05")
    if price < Decimal("100"):
        return Decimal("0.1")
    if price < Decimal("500"):
        return Decimal("0.5")
    if price < Decimal("1000"):
        return Decimal("1")
    return Decimal("5")


def compute_tw_price_limits(
    prev_close: Decimal | str | int,
    *,
    limit_pct: Decimal = Decimal("0.10"),
) -> tuple[Decimal, Decimal]:
    """依台股 ±10% 漲跌停與升降單位計算 `(limit_up, limit_down)`。

    - 漲停價：`prev_close * (1 + limit_pct)` 向**下**取整至有效升降單位。
    - 跌停價：`prev_close * (1 - limit_pct)` 向**上**取整至有效升降單位。
    """

    ref = _to_decimal(prev_close, field_name="prev_close")
    assert ref is not None
    if ref <= Decimal("0"):
        raise ValueError(f"non_positive_prev_close:{ref}")
    if isinstance(limit_pct, float) or not isinstance(limit_pct, Decimal):
        raise TypeError("limit_pct_must_be_decimal")

    raw_up = ref * (Decimal("1") + limit_pct)
    up_tick = tw_tick_size(raw_up)
    limit_up = ((raw_up / up_tick).to_integral_value(rounding=ROUND_FLOOR)) * up_tick

    raw_down = ref * (Decimal("1") - limit_pct)
    down_tick = tw_tick_size(raw_down)
    limit_down = ((raw_down / down_tick).to_integral_value(rounding=ROUND_CEILING)) * down_tick

    return limit_up, limit_down


def detect_limit_lock_events(
    daily_price_rows: Sequence[Mapping[str, Any]],
    *,
    observed_at: str,
    available_date: str | None = None,
    revision_vintage: str | None = None,
) -> tuple[ParsedMarketEventRecord, ...]:
    """偵測 TWSE／TPEx 漲跌停一字鎖死（`limit_up_locked` / `limit_down_locked`）事件。

    每筆輸入列必備欄位：
    - `symbol`: 標的代號
    - `market`: `"twse"` 或 `"tpex"`
    - `trade_date`: ISO 日期 `YYYY-MM-DD`
    - `open`, `high`, `low`, `close`: Decimal / str / int（嚴禁 float）
    - `volume`: 非負整數（成交股數或張數）
    - `price_source_sha256`: 綁定官方日價來源之 `sha256:<64 hex>`
    - `prev_close` 或同時提供官方公告之 `limit_up_price` 與 `limit_down_price`
    """

    obs_dt = _validate_observed_at(observed_at)
    obs_iso = obs_dt.isoformat()
    taipei_obs_date = obs_dt.astimezone(TAIWAN_TZ).date().isoformat()
    resolved_available = (
        taipei_obs_date
        if available_date is None
        else _validate_iso_date(available_date, field_name="available_date")
    )
    if resolved_available < taipei_obs_date:
        raise ValueError(
            f"available_date_before_observed_date:{resolved_available}<{taipei_obs_date}"
        )

    events: list[ParsedMarketEventRecord] = []
    for idx, row in enumerate(daily_price_rows):
        symbol = _require_non_empty_str(row, ("symbol", "stock_code"), field_name=f"row[{idx}].symbol")
        market = str(row.get("market") or "").strip().lower()
        if market not in {"twse", "tpex"}:
            raise ValueError(f"invalid_market:{idx}:{market}")
        trade_date = _validate_iso_date(str(row.get("trade_date") or ""), field_name=f"row[{idx}].trade_date")
        price_sha = _validate_sha256(str(row.get("price_source_sha256") or ""))

        open_p = _to_decimal(row.get("open"), field_name=f"row[{idx}].open")
        high_p = _to_decimal(row.get("high"), field_name=f"row[{idx}].high")
        low_p = _to_decimal(row.get("low"), field_name=f"row[{idx}].low")
        close_p = _to_decimal(row.get("close"), field_name=f"row[{idx}].close")
        assert open_p is not None and high_p is not None and low_p is not None and close_p is not None

        raw_vol = row.get("volume")
        if isinstance(raw_vol, bool) or not isinstance(raw_vol, int) or raw_vol < 0:
            raise ValueError(f"invalid_volume:{idx}:{raw_vol}")

        announced_up = _to_decimal(
            row.get("limit_up_price"),
            field_name=f"row[{idx}].limit_up_price",
            allow_none=True,
        )
        announced_down = _to_decimal(
            row.get("limit_down_price"),
            field_name=f"row[{idx}].limit_down_price",
            allow_none=True,
        )
        prev_close = _to_decimal(
            row.get("prev_close"),
            field_name=f"row[{idx}].prev_close",
            allow_none=True,
        )

        if announced_up is not None and announced_down is not None:
            limit_up, limit_down = announced_up, announced_down
            limit_price_source = "official_announced"
        elif prev_close is not None:
            limit_up, limit_down = compute_tw_price_limits(prev_close)
            limit_price_source = "tw_10pct_tick_formula"
        else:
            raise ValueError(f"missing_prev_close_or_official_limits:{idx}")

        # 嚴格一字鎖死判定：open == high == low == close
        is_one_tick_flat = (open_p == high_p == low_p == close_p)
        if not is_one_tick_flat:
            continue

        if close_p == limit_up:
            event_type = "limit_up_locked"
            restriction_direction = "buy_blocked"
            buy_tradable = False
            sell_tradable = True
        elif close_p == limit_down:
            event_type = "limit_down_locked"
            restriction_direction = "sell_blocked"
            buy_tradable = True
            sell_tradable = False
        else:
            continue

        matching_session = (
            "full_day_one_tick_lock_zero_volume"
            if raw_vol == 0
            else "full_day_one_tick_lock_with_volume"
        )
        vintage = (
            str(revision_vintage).strip()
            if revision_vintage is not None
            else f"{resolved_available}@{price_sha[7:19]}"
        )
        if not vintage:
            raise ValueError("empty_revision_vintage")

        evidence: dict[str, Any] = {
            "price_source_sha256": price_sha,
            "trade_date": trade_date,
            "prev_close": str(prev_close) if prev_close is not None else None,
            "open": str(open_p),
            "high": str(high_p),
            "low": str(low_p),
            "close": str(close_p),
            "volume": raw_vol,
            "limit_up_price": str(limit_up),
            "limit_down_price": str(limit_down),
            "limit_price_source": limit_price_source,
            "rule_version": LIMIT_LOCK_RULE_VERSION,
            "buy_tradable": buy_tradable,
            "sell_tradable": sell_tradable,
        }
        events.append(
            ParsedMarketEventRecord(
                source_id=f"{market}.limit_lock.daily_price",
                market=market,
                family="trading_restriction",
                symbol=symbol,
                event_type=event_type,
                effective_from=trade_date,
                effective_to=trade_date,
                announcement_date=trade_date,
                raw_sha256=price_sha,
                observed_at=obs_iso,
                available_date=resolved_available,
                revision_vintage=vintage,
                restriction_direction=restriction_direction,
                matching_session=matching_session,
                tradability_evidence=evidence,
                raw_row={
                    "symbol": symbol,
                    "market": market,
                    "trade_date": trade_date,
                    "open": str(open_p),
                    "high": str(high_p),
                    "low": str(low_p),
                    "close": str(close_p),
                    "volume": raw_vol,
                    "price_source_sha256": price_sha,
                },
            )
        )
    return tuple(events)
