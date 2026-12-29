"""個股研究讀取的資料正規化、日期邊界及來源新鮮度規則。"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from contextlib import suppress
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app_module.stock_research_report_dtos import ReportFreshness, ReportQuality
from app_module.stock_research_report_provider_adapters import stock_price_row_fingerprint_sha256

_TAIPEI = ZoneInfo("Asia/Taipei")


def _normalize_stock_code(value: object) -> str:
    code = str(value or "").strip()
    if not code:
        raise ValueError("stock_code is required")
    return code


def _coerce_date(value: date | str | None) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    with suppress(ValueError):
        return date.fromisoformat(text[:10])
    return None


def _date_key(value: date) -> str:
    return value.strftime("%Y%m%d")


def _iso_date(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    compact = text.replace("-", "").replace("/", "")
    if len(compact) >= 8 and compact[:8].isdigit():
        raw = compact[:8]
        with suppress(ValueError):
            return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"
    with suppress(ValueError):
        return date.fromisoformat(text[:10]).isoformat()
    return text


def _quote(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _pick(columns: Sequence[str], *candidates: str) -> str | None:
    for candidate in candidates:
        if candidate in columns:
            return candidate
    return None


def _select_raw(columns: Sequence[str], candidates: Sequence[str]) -> str:
    column = _pick(columns, *candidates)
    return _quote(column) if column else "0"


def _select_column(columns: Sequence[str], candidates: Sequence[str], alias: str) -> str:
    column = _pick(columns, *candidates)
    return f"{_quote(column)} AS {_quote(alias)}" if column else f"NULL AS {_quote(alias)}"


def _date_key_expr(column: str) -> str:
    return f"substr(replace(replace(CAST({_quote(column)} AS TEXT), '-', ''), '/', ''), 1, 8)"


def _non_empty_expr(column: str) -> str:
    return f"NULLIF(TRIM(CAST({_quote(column)} AS TEXT)), '') IS NOT NULL"


def _decimal(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        result = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return result if result.is_finite() else None


def _db_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value == 1
    text = str(value or "").strip().lower()
    return text in {"1", "true", "yes"}


def _price_row_fingerprint(
    *,
    code: str,
    data_date: str,
    open_price: Decimal | None,
    high_price: Decimal | None,
    low_price: Decimal | None,
    close_price: Decimal | None,
    volume: int | None,
    turnover: Decimal | None,
) -> str:
    try:
        return stock_price_row_fingerprint_sha256(
            stock_code=code,
            data_date=data_date,
            open_price=open_price,
            high_price=high_price,
            low_price=low_price,
            close_price=close_price,
            volume=volume,
            turnover=turnover,
        )
    except ValueError:
        return ""


def _is_sha256(value: object) -> bool:
    text = str(value or "").strip().lower()
    if text.startswith("sha256:"):
        text = text[7:]
    return len(text) == 64 and all(character in "0123456789abcdef" for character in text)


def _integer(value: object) -> int | None:
    decimal = _decimal(value)
    if decimal is None:
        return None
    with suppress(InvalidOperation, ValueError):
        return int(decimal.to_integral_value(rounding=ROUND_HALF_EVEN))
    return None


def _quality(value: object) -> str:
    text = str(value or "").strip().lower()
    if text in {"observed", "ready", "pass", "passed"}:
        return ReportQuality.OBSERVED.value
    if text in {"estimated", "estimate"}:
        return ReportQuality.ESTIMATED.value
    if text in {"stale", "expired"}:
        return ReportQuality.STALE.value
    if text in {"missing", "unavailable", "blocked"}:
        return ReportQuality.MISSING.value
    if text in {"", "unknown"}:
        return ReportQuality.DEGRADED.value
    return ReportQuality.DEGRADED.value


def _freshness_checked_date(value: object) -> date | None:
    """將 freshness receipt 的檢查時間轉為台北日曆日。"""

    parsed: datetime | None
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            with suppress(ValueError):
                return date.fromisoformat(text[:10])
            return None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        return parsed.date()
    return parsed.astimezone(_TAIPEI).date()


def _freshness_checked_at(value: object) -> datetime | None:
    """解析可比較的 freshness receipt aware clock；不把日期字串當時鐘。"""

    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _freshness_from_evidence(
    data_as_of: str,
    cutoff: date,
    evidence: Mapping[str, object] | None,
    *,
    period: str = "",
) -> tuple[str, str]:
    """以 receipt cadence 與個股實際期間判斷 freshness。

    沒有與本次報告日期、資料根及 SQLite 綁定的 receipt 時，只有 PIT
    日期邊界可驗證，不能把資料日較早直接稱為 stale；週末／月季公告期
    可能合法落後，故保留 unknown。
    """

    if evidence is None:
        return (
            ReportFreshness.UNKNOWN.value,
            "缺少與本報告 cutoff、data root 及 SQLite 綁定的 freshness receipt。",
        )
    data_date = _coerce_date(data_as_of)
    if data_date is not None and data_date > cutoff:
        return ReportFreshness.UNKNOWN.value, "來源資料日晚於查詢日，拒絕 future freshness。"
    status = str(evidence.get("freshness_status", "") or "").strip().lower()
    if status in {"current", "expected_wait"}:
        expected_period = _normalize_period(evidence.get("expected_period"))
        actual_period = _normalize_period(evidence.get("actual_period"))
        observed_period = _normalize_period(period or data_as_of)
        if not expected_period:
            return ReportFreshness.UNKNOWN.value, "receipt 缺少 expected_period，不能驗證個股期間。"
        if actual_period and actual_period != expected_period:
            return (
                ReportFreshness.UNKNOWN.value,
                "receipt 的 actual_period 與 expected_period 不一致。",
            )
        if not observed_period:
            return ReportFreshness.UNKNOWN.value, "個股來源沒有可驗證的資料期間。"
        if observed_period != expected_period:
            return (
                ReportFreshness.STALE.value,
                f"個股資料期 {observed_period} 未達 receipt expected_period {expected_period}。",
            )
        return ReportFreshness.FRESH.value, "個股資料期與 receipt expected_period 相符。"
    if status in {"stale", "partial"}:
        return ReportFreshness.STALE.value, "receipt 已判定來源過期或覆蓋不完整。"
    return ReportFreshness.UNKNOWN.value, "receipt 狀態無法證明來源 freshness。"


def _normalize_period(value: object) -> str:
    """正規化 daily date／monthly period／quarter period，不混用 available_at。"""

    text = str(value or "").strip().replace("/", "-")
    if not text:
        return ""
    if len(text) == 8 and text.isdigit():
        with suppress(ValueError):
            return date.fromisoformat(f"{text[:4]}-{text[4:6]}-{text[6:8]}").isoformat()
    if len(text) >= 10:
        parsed = _coerce_date(text)
        if parsed is not None:
            return parsed.isoformat()
    if len(text) == 7 and text[4] == "-" and text[:4].isdigit() and text[5:].isdigit():
        return text
    compact_quarter = text.upper().replace(" ", "")
    if len(compact_quarter) == 6 and compact_quarter[4] == "Q" and compact_quarter[5] in "1234":
        return f"{compact_quarter[:4]}-{compact_quarter[4:]}"
    if len(compact_quarter) == 7 and compact_quarter[4] == "-" and compact_quarter[5] == "Q":
        return compact_quarter
    return text


def _resolve_freshness_status_path(
    config: object,
    explicit_path: Path | str | None,
) -> Path | None:
    """解析 freshness receipt 的單一受控路徑，不對 output 目錄做 glob。"""

    candidate: object = explicit_path
    if candidate is None:
        candidate = os.environ.get("DATA_FRESHNESS_STATUS_ARTIFACT")
    if candidate is None:
        candidate = getattr(config, "data_freshness_status_path", None)
    if candidate is None:
        output_root = getattr(config, "output_root", None)
        if output_root is None:
            return None
        candidate = Path(output_root) / "scheduled" / "data_freshness" / "latest_status.json"
    text = str(candidate).strip()
    return Path(text).expanduser().resolve() if text else None


def _latest_text(values: Sequence[str] | Any) -> str:
    cleaned = [str(value).strip() for value in values if str(value or "").strip()]
    return max(cleaned) if cleaned else ""


def _worst_quality(values: Sequence[str] | Any) -> str:
    rank = {
        ReportQuality.OBSERVED.value: 0,
        ReportQuality.ESTIMATED.value: 1,
        ReportQuality.DEGRADED.value: 2,
        ReportQuality.STALE.value: 3,
        ReportQuality.MISSING.value: 4,
    }
    cleaned = [_quality(value) for value in values]
    return max(cleaned, key=lambda value: rank.get(value, 2)) if cleaned else ReportQuality.MISSING.value


def _json_strings(value: object) -> tuple[str, ...]:
    if not value:
        return ()
    try:
        raw = json.loads(str(value))
    except (TypeError, ValueError, json.JSONDecodeError):
        return (str(value),)
    if isinstance(raw, (list, tuple)):
        return tuple(str(item) for item in raw if str(item).strip())
    return (str(raw),) if str(raw).strip() else ()


def _dedupe(values: Sequence[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return tuple(result)
