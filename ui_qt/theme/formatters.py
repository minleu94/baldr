"""全站共用金融數值、日期與代號顯示格式化工具（純展示層，保留 Decimal 精度且不改寫底層排序鍵）。"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math
from zoneinfo import ZoneInfo

from .tokens import MIDNIGHT_ANALYST, ThemeTokens

TAIPEI_TZ = ZoneInfo("Asia/Taipei")

_MISSING_TOKENS = frozenset(
    {
        "",
        "—",
        "-",
        "未知",
        "無資料",
        "未提供",
        "n/a",
        "na",
        "none",
        "null",
        "nan",
        "<na>",
        "unknown",
        "not_provided",
    }
)

_YI_THRESHOLD = Decimal("100000000")
_WAN_THRESHOLD = Decimal("10000")
_LOT_DIVISOR = Decimal("1000")


def is_missing_display_value(value: object) -> bool:
    """判斷輸入是否為缺漏／無效值；明確數值 0 不屬於缺漏。"""
    if value is None or isinstance(value, bool):
        return True
    if type(value).__name__ == "bool_":
        return True
    if isinstance(value, Decimal):
        return not value.is_finite()
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return True
        return False
    if isinstance(value, str):
        return value.strip().casefold() in _MISSING_TOKENS
    try:
        # 支援 pandas NA / NaT 或 numpy 純量而不強制依賴 pandas
        if value != value:  # noqa: PLR0124 - NaN 檢查
            return True
    except (TypeError, ValueError):
        pass
    return str(value).strip().casefold() in _MISSING_TOKENS


def to_finite_decimal(value: object, *, strip_percent: bool = False) -> Decimal | None:
    """安全轉為有限 Decimal；拒絕 bool、NaN、Infinity 與缺漏字串。"""
    if value is None or isinstance(value, bool):
        return None
    if type(value).__name__ == "bool_":
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        return Decimal(str(value))
    # 處理 numpy.integer / numpy.floating 而無須直接匯入 numpy
    if hasattr(value, "item") and callable(value.item):
        try:
            scalar = value.item()
        except (TypeError, ValueError):
            return None
        return to_finite_decimal(scalar, strip_percent=strip_percent)

    text = str(value).strip().replace(",", "")
    if text.casefold() in _MISSING_TOKENS:
        return None
    if strip_percent and text.endswith("%"):
        text = text[:-1].strip()
    if not text:
        return None
    try:
        parsed = Decimal(text)
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def _quantize_decimal(value: Decimal, decimals: int) -> Decimal:
    if decimals < 0:
        raise ValueError("decimals 必須為非負整數")
    quantum = Decimal(1) if decimals == 0 else Decimal(10) ** -decimals
    return value.quantize(quantum, rounding=ROUND_HALF_UP)


def _format_decimal_number(
    value: Decimal,
    *,
    decimals: int | None = None,
    signed: bool = False,
) -> str:
    if decimals is not None:
        target = _quantize_decimal(value, decimals)
        sign_prefix = "+" if signed and target > 0 else ""
        if target == 0:
            # 避免 -0.00 視覺混淆
            target = _quantize_decimal(Decimal(0), decimals)
            sign_prefix = ""
        return f"{sign_prefix}{target:,.{decimals}f}"

    sign_prefix = "+" if signed and value > 0 else ""
    if value == 0:
        return "0"
    if value == value.to_integral_value():
        return f"{sign_prefix}{int(value):,}"
    normalized = value.normalize()
    if normalized == normalized.to_integral_value():
        return f"{sign_prefix}{int(normalized):,}"
    # 拆出整數與小數部分以保留任意小數位數並加上千分位
    sign_str = "-" if value < 0 else sign_prefix
    abs_text = format(value.copy_abs().normalize(), "f")
    int_part, _, frac_part = abs_text.partition(".")
    int_formatted = f"{int(int_part):,}"
    return f"{sign_str}{int_formatted}.{frac_part}" if frac_part else f"{sign_str}{int_formatted}"


def format_stock_code(value: object, *, missing: str = "未知") -> str:
    """格式化台股代號，嚴格保留前導零（例如 0050、00878）。"""
    if value is None or isinstance(value, bool):
        return missing
    if isinstance(value, str):
        text = value.strip()
        if not text or text.casefold() in _MISSING_TOKENS:
            return missing
        return text
    if isinstance(value, int):
        return str(value)
    text = str(value).strip()
    if not text or text.casefold() in _MISSING_TOKENS:
        return missing
    return text


def format_price(value: object, *, decimals: int = 2, missing: str = "—") -> str:
    """格式化股價／淨值（千分位與固定小數位）。"""
    parsed = to_finite_decimal(value)
    if parsed is None:
        return missing
    return _format_decimal_number(parsed, decimals=decimals, signed=False)


def format_signed_change(value: object, *, decimals: int = 2, missing: str = "—") -> str:
    """格式化帶符號漲跌點數／價差（正數明確加上 '+'，0 不加符號）。"""
    parsed = to_finite_decimal(value)
    if parsed is None:
        return missing
    return _format_decimal_number(parsed, decimals=decimals, signed=True)


def format_signed_percent(
    value: object,
    *,
    decimals: int = 2,
    is_ratio: bool = False,
    signed: bool = True,
    missing: str = "—",
) -> str:
    """格式化漲跌幅或百分比（正數預設加 '+'，不依賴顏色單獨傳達方向）。"""
    parsed = to_finite_decimal(value, strip_percent=True)
    if parsed is None:
        return missing
    pct = parsed * Decimal(100) if is_ratio else parsed
    return f"{_format_decimal_number(pct, decimals=decimals, signed=signed)}%"


def format_bp(
    value: object,
    *,
    signed: bool = False,
    suffix: str = " bp",
    missing: str = "—",
) -> str:
    """格式化基點（bp）整數或小數。"""
    parsed = to_finite_decimal(value)
    if parsed is None:
        return missing
    return f"{_format_decimal_number(parsed, decimals=0, signed=signed)}{suffix}"


def format_bp_percent(
    value: object,
    *,
    decimals: int = 2,
    signed: bool = False,
    missing: str = "N/A",
) -> str:
    """將基點（bp）精確轉換為百分比顯示（100 bp = 1.00%）。"""
    parsed = to_finite_decimal(value)
    if parsed is None:
        return missing
    pct = parsed / Decimal(100)
    return f"{_format_decimal_number(pct, decimals=decimals, signed=signed)}%"


def format_volume(
    value: object,
    *,
    unit: str = "shares",
    from_shares: bool = False,
    decimals: int | None = None,
    show_unit: bool = True,
    missing: str = "—",
) -> str:
    """格式化成交量（明確區分股 shares 與張 lots）。"""
    parsed = to_finite_decimal(value)
    if parsed is None:
        return missing
    unit_key = unit.strip().lower()
    if unit_key in {"lot", "lots", "張"}:
        display_val = parsed / _LOT_DIVISOR if from_shares else parsed
        unit_label = " 張" if show_unit else ""
        resolved_decimals = decimals if decimals is not None else (0 if display_val == display_val.to_integral_value() else 2)
        return f"{_format_decimal_number(display_val, decimals=resolved_decimals)}{unit_label}"
    unit_label = " 股" if show_unit else ""
    resolved_decimals = decimals if decimals is not None else 0
    return f"{_format_decimal_number(parsed, decimals=resolved_decimals)}{unit_label}"


def format_amount(
    value: object,
    *,
    decimals: int = 2,
    compact: bool = True,
    currency_unit: str = "元",
    missing: str = "—",
) -> str:
    """格式化成交金額／資金（自動支援元／萬／億或完整千分位）。"""
    parsed = to_finite_decimal(value)
    if parsed is None:
        return missing
    if not compact:
        resolved = decimals if parsed != parsed.to_integral_value() else 0
        return f"{_format_decimal_number(parsed, decimals=resolved)} {currency_unit}".rstrip()
    abs_val = parsed.copy_abs()
    if abs_val >= _YI_THRESHOLD:
        scaled = parsed / _YI_THRESHOLD
        return f"{_format_decimal_number(scaled, decimals=decimals)} 億{currency_unit}".rstrip()
    if abs_val >= _WAN_THRESHOLD:
        scaled = parsed / _WAN_THRESHOLD
        return f"{_format_decimal_number(scaled, decimals=decimals)} 萬{currency_unit}".rstrip()
    resolved = 0 if parsed == parsed.to_integral_value() else decimals
    return f"{_format_decimal_number(parsed, decimals=resolved)} {currency_unit}".rstrip()


def format_thousands(
    value: object,
    *,
    decimals: int | None = None,
    signed: bool = False,
    suffix: str = "",
    missing: str = "—",
) -> str:
    """格式化一般金融數值並補齊千分位分隔符。"""
    parsed = to_finite_decimal(value)
    if parsed is None:
        return missing
    return f"{_format_decimal_number(parsed, decimals=decimals, signed=signed)}{suffix}"


def format_ratio(
    value: object,
    *,
    decimals: int = 2,
    signed: bool = False,
    suffix: str = "",
    missing: str = "—",
) -> str:
    """格式化比率與倍數指標（例如本益比、夏普值、勝率比）。"""
    parsed = to_finite_decimal(value)
    if parsed is None:
        return missing
    return f"{_format_decimal_number(parsed, decimals=decimals, signed=signed)}{suffix}"


def format_annualized_return(
    value: object,
    *,
    decimals: int = 2,
    is_ratio: bool = True,
    signed: bool = True,
    missing: str = "—",
) -> str:
    """格式化年化報酬率（預設帶符號百分比）。"""
    return format_signed_percent(
        value,
        decimals=decimals,
        is_ratio=is_ratio,
        signed=signed,
        missing=missing,
    )


def format_date_iso(
    value: object,
    *,
    cutoff: object = None,
    missing: str = "未知",
) -> str:
    """格式化日期為 YYYY-MM-DD；支援 date、datetime、YYYYMMDD 與 cutoff 邊界檢查。"""
    parsed: date | None = None
    if isinstance(value, datetime):
        parsed = value.date()
    elif type(value) is date:
        parsed = value
    elif isinstance(value, str):
        text = value.strip()
        if len(text) == 8 and text.isdigit():
            try:
                parsed = date(int(text[:4]), int(text[4:6]), int(text[6:8]))
            except ValueError:
                return missing
        elif len(text) == 10 and text[4] == "-" and text[7] == "-":
            try:
                parsed = date.fromisoformat(text)
            except ValueError:
                return missing
        else:
            return missing
    elif isinstance(value, int) and not isinstance(value, bool) and 10000101 <= value <= 99991231:
        text = str(value)
        try:
            parsed = date(int(text[:4]), int(text[4:6]), int(text[6:8]))
        except ValueError:
            return missing
    else:
        return missing

    if cutoff is not None:
        cutoff_date = cutoff.date() if isinstance(cutoff, datetime) else cutoff
        if type(cutoff_date) is not date or parsed > cutoff_date:
            return missing
    return parsed.isoformat()


def format_datetime_taipei(
    value: object,
    *,
    include_tz_label: bool = True,
    missing: str = "未知",
) -> str:
    """以台北時區顯示時間（YYYY-MM-DD HH:MM）；未含時區時不自行猜測。"""
    if value is None:
        return missing
    if isinstance(value, datetime):
        stamp = value
    else:
        text = str(value).strip()
        if not text or text.casefold() in _MISSING_TOKENS:
            return missing
        try:
            stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return text
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        formatted = stamp.strftime("%Y-%m-%d %H:%M")
        return f"{formatted}（時區未提供）" if include_tz_label else formatted
    formatted = stamp.astimezone(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M")
    return f"{formatted}（台北）" if include_tz_label else formatted


def market_direction_color(
    value: object,
    *,
    tokens: ThemeTokens = MIDNIGHT_ANALYST,
) -> str:
    """依台股慣例回傳方向色；明確數值 0 用平盤色，缺漏值用 text_muted。"""
    parsed = to_finite_decimal(value, strip_percent=True)
    if parsed is None:
        return tokens.text_muted
    if parsed > 0:
        return tokens.market_up
    if parsed < 0:
        return tokens.market_down
    return tokens.market_flat


def display_value_or_missing(value: object, *, missing: str = "未知") -> str:
    """區分明確數值 0 與缺漏值；0 會明確顯示 '0'，缺漏顯示 missing。"""
    if is_missing_display_value(value):
        return missing
    if isinstance(value, Decimal):
        return _format_decimal_number(value)
    return str(value)
