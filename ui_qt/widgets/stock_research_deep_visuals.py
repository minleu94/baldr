"""個股研究深層視覺化元件：③ 基本面與營收、④ 籌碼與事件。

所有數值皆由實際觀測資料推導，缺值維持未知不補零；
月增／年增僅在同一來源且兩期皆有實際觀測時計算，並明示計算口徑。
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import json
import math
import re
from typing import Any, Callable, Mapping, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST
from app_module.stock_research_report_dtos import StockFundamentalObservationDTO
from utils.monthly_revenue_identity import (
    MONTHLY_NORMALIZER_VERSION,
    MONTHLY_SNAPSHOT_SOURCE,
    OPENAPI_MONTHLY_NORMALIZER_VERSION,
    monthly_derived_source_version_parts,
    monthly_source_version_identity,
    monthly_yoy_comparator_source_version_parts,
)


_EVENT_TYPE_LABELS: dict[str, str] = {
    "portfolio_alert_condition_warning": "持倉條件警示",
    "risk_prompt_data_quality": "資料品質提醒",
    "ex_dividend": "除息",
    "ex_rights": "除權",
    "earnings_release": "財報發布",
    "monthly_revenue": "月營收公告",
    "decision_outcome": "決策結果追蹤",
    "watchlist_added": "加入觀察名單",
    "regime_shift": "市場狀態切換",
    "official_attention": "官方注意／處置",
}

_REVENUE_ALIASES = frozenset({
    "income_statement:年初累計:營業收入",
    "營業收入合計",
    "營業收入",
})
_GROSS_PROFIT_ALIASES = frozenset({
    "income_statement:年初累計:營業毛利（毛損）淨額",
    "income_statement:年初累計:營業毛利（毛損）",
    "營業毛利（毛損）淨額",
    "營業毛利（毛損）",
})
_OPERATING_INCOME_ALIASES = frozenset({
    "income_statement:年初累計:營業利益（損失）",
    "營業利益（損失）",
})
_NET_INCOME_ALIASES = frozenset({
    "income_statement:年初累計:本期淨利（淨損）",
    "income_statement:年初累計:繼續營業單位本期淨利（淨損）",
    "本期淨利（淨損）",
    "本期淨利(淨損)",
})
_EPS_ALIASES = frozenset({
    "income_statement:年初累計:基本每股盈餘（元）",
    "基本每股盈餘（元）",
    "基本每股盈餘",
})
_OCF_ALIASES = frozenset({
    "營業活動之淨現金流入（流出）",
    "營業活動之淨現金流入(流出)",
    "cash_flows_statement:年初累計:營業活動之淨現金流入（流出）",
    "cash_flows_statement:本期（期間基礎未明示）:營業活動之淨現金流入（流出）",
})


def _to_decimal(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    try:
        dec = Decimal(str(value).strip().replace(",", ""))
        return dec if dec.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def _fmt_twd_compact(value: Decimal | None, unit: str = "TWD") -> str:
    if value is None:
        return "未知"
    scale = Decimal("1000") if unit in {"千元", "新台幣千元"} else Decimal("1")
    twd = value * scale
    abs_v = abs(twd)
    if abs_v >= Decimal("1e12"):
        return f"{twd / Decimal('1e12'):,.2f} 兆"
    if abs_v >= Decimal("1e8"):
        return f"{twd / Decimal('1e8'):,.1f} 億"
    if abs_v >= Decimal("1e4"):
        return f"{twd / Decimal('1e4'):,.1f} 萬"
    return f"{twd:,.0f}"


def _fmt_shares_to_lots(shares: Decimal | None) -> str:
    if shares is None:
        return "未知"
    lots = shares / Decimal("1000")
    abs_l = abs(lots)
    sign = "+" if lots > 0 else ""
    if abs_l >= Decimal("10000"):
        return f"{sign}{lots / Decimal('10000'):,.1f} 萬張"
    return f"{sign}{lots:,.0f} 張"


def _fmt_pct(value: Decimal | None) -> str:
    if value is None:
        return "未知"
    sign = "+" if value > 0 else ""
    return f"{sign}{value:.1f}%"


def _dir_color(value: Decimal | None) -> str:
    if value is None:
        return MIDNIGHT_ANALYST.text_muted
    if value > 0:
        return MIDNIGHT_ANALYST.market_up
    if value < 0:
        return MIDNIGHT_ANALYST.market_down
    return MIDNIGHT_ANALYST.market_flat


def _card_frame(object_name: str, parent: QWidget | None = None) -> QFrame:
    frame = QFrame(parent)
    frame.setObjectName(object_name)
    frame.setStyleSheet(
        f"QFrame#{object_name} {{"
        f" background-color: {MIDNIGHT_ANALYST.surface_2};"
        f" border: 1px solid {MIDNIGHT_ANALYST.border};"
        f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
        "}"
    )
    return frame


def _muted(text: str, parent: QWidget | None = None, size_px: int = 11) -> QLabel:
    lbl = QLabel(text, parent)
    lbl.setWordWrap(True)
    lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: {size_px}px; border: none;")
    return lbl


def _prev_month_key(period: str) -> str | None:
    if len(period) != 7 or period[4] != "-":
        return None
    try:
        year = int(period[:4])
        month = int(period[5:])
    except ValueError:
        return None
    if not 1 <= month <= 12 or year < 2:
        return None
    if month == 1:
        return f"{year - 1:04d}-12"
    return f"{year:04d}-{month - 1:02d}"


def _prior_year_month_key(period: str) -> str | None:
    if len(period) != 7 or period[4] != "-":
        return None
    try:
        year = int(period[:4])
        month = int(period[5:])
    except ValueError:
        return None
    if not 1 <= month <= 12 or year < 2:
        return None
    return f"{year - 1:04d}-{month:02d}"


@dataclass(frozen=True)
class MonthlyRevenuePoint:
    period: str
    value: Decimal
    unit: str
    announced_date: str
    source_id: str
    mom_pct: Decimal | None
    yoy_pct: Decimal | None
    source_version: str = ""
    quality: str = ""
    period_basis: str = ""
    basis_verified: bool = False


_STATEMENT_HTML_V3_RE = re.compile(
    r"^mops-current-statement-html\.v3:(?P<market>twse|tpex):"
    r"(?P<statement>income|balance|cashflow):sha256:[0-9a-f]{64}:captured_at:.+$"
)
_VALUATION_LABELS: dict[str, str] = {
    "pe": "本益比 PE",
    "pb": "股價淨值比 PB",
    "dividend_yield": "殖利率",
}


def _observation_date(value: str) -> date | None:
    try:
        if len(value) == 10:
            return date.fromisoformat(value)
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if instant.utcoffset() is not None:
            return instant.astimezone(timezone(timedelta(hours=8))).date()
    except ValueError:
        pass
    return None


def _valuation_summary(
    rows: Sequence[StockFundamentalObservationDTO], as_of: str
) -> tuple[tuple[tuple[str, str, str], ...], int]:
    """以報告的觀測日期、可得時間和來源挑出能夠解讀的估值列。"""
    cutoff = _observation_date(as_of)
    candidates: dict[str, list[tuple[date, StockFundamentalObservationDTO, Decimal]]] = defaultdict(list)
    excluded = 0
    for item in rows:
        metric = item.metric_name or item.label
        data_day = _observation_date(item.as_of_date)
        clocks = tuple(_observation_date(raw) for raw in (item.available_at, item.observed_at) if raw)
        value = _to_decimal(item.value)
        annotatable = (
            item.quality == "degraded" and item.value_text and clocks and item.source_version
            and item.source_id in {"official.current_valuation.twse", "official.current_valuation.tpex"}
        )
        expected_unit = "percent" if metric == "dividend_yield" else "ratio"
        if (metric not in _VALUATION_LABELS or value is None or item.unit != expected_unit
                or cutoff is None or data_day is None or data_day > cutoff
                or any(day is None or day > cutoff for day in clocks) or not item.source_id
                or (item.quality != "observed" and not annotatable)):
            excluded += 1
            continue
        candidates[metric].append((data_day, item, value))

    summary = []
    for metric, label in _VALUATION_LABELS.items():
        observations = candidates[metric]
        if not observations:
            summary.append((label, "無可顯示的觀測值", ""))
            continue
        newest = max(day for day, _item, _value in observations)
        same_day = [(item, value) for day, item, value in observations if day == newest]
        best = [(item, value) for item, value in same_day if item.quality == "observed"] or same_day
        if len({(item.source_id, item.source_version, value) for item, value in best}) > 1:
            summary.append((label, f"同日資料有衝突｜{newest}", "請在完整原表核對來源與版本。"))
            continue
        item, value = best[0]
        unit = "%" if metric == "dividend_yield" else " 倍"
        if item.quality == "degraded":
            state = "（新鮮度未核或過期）"
        elif not (item.available_at or item.observed_at):
            state = "（可得時間未核）"
        elif not item.source_version:
            state = "（來源版本未標）"
        else:
            state = ""
        summary.append((label, f"{value:.2f}{unit}｜資料日 {newest}{state}", item.value_text))
    return tuple(summary), excluded


def _revenue_source_family(point: MonthlyRevenuePoint) -> tuple[str, str, str, str] | None:
    """比對逐月來源時保留解析器、市場與原件格式。"""
    parts = monthly_derived_source_version_parts(point.source_version)
    if parts is None:
        return None
    normalizer, market, period, raw_version, _digest = parts
    try:
        raw = monthly_source_version_identity(raw_version)
        if raw is None or raw[1:3] != (market, point.period) or period != point.period:
            return None
    except ValueError:
        return None
    source_id = raw[0]
    expected = MONTHLY_NORMALIZER_VERSION if source_id == MONTHLY_SNAPSHOT_SOURCE else OPENAPI_MONTHLY_NORMALIZER_VERSION
    if normalizer != expected:
        return None
    raw_format = raw_version.split(":", 1)[0] if ":" in raw_version else "mops-static-legacy"
    return normalizer, market, source_id, raw_format


def _comparable_statement_version(source_version: str) -> str:
    """將同市場同報表之 MOPS HTML v3 逐季擷取版本收斂為可連線口徑。"""
    match = _STATEMENT_HTML_V3_RE.fullmatch(source_version)
    if match is None:
        return source_version
    return f"mops-current-statement-html.v3:{match.group('market')}:{match.group('statement')}"


def _same_report_yoy_comparator_match(
    point: MonthlyRevenuePoint,
    comparator: MonthlyRevenuePoint,
) -> bool:
    """確認同報告去年同期對照列與當期營收來自完全相同的原始快照。"""
    if not (
        point.source_id and comparator.source_id and point.source_id == comparator.source_id
        and point.quality == comparator.quality == "observed"
        and point.basis_verified and comparator.basis_verified
        and point.period_basis == comparator.period_basis == "monthly_flow"
        and point.unit == comparator.unit == "TWD"
    ):
        return False
    if _prior_year_month_key(point.period) != comparator.period or _revenue_source_family(point) is None:
        return False
    current = monthly_derived_source_version_parts(point.source_version)
    prior = monthly_yoy_comparator_source_version_parts(comparator.source_version)
    return current is not None and prior is not None and prior[:4] == (
        current[1], comparator.period, point.period, current[3],
    )


def _revenue_comparable(a: MonthlyRevenuePoint, b: MonthlyRevenuePoint) -> bool:
    if not (
        a.source_id and a.source_version and b.source_version and a.source_id == b.source_id
        and a.quality == b.quality == "observed"
        and a.basis_verified and b.basis_verified
        and a.period_basis == b.period_basis == "monthly_flow"
        and a.unit == b.unit == "TWD"
    ):
        return False
    if not any(monthly_derived_source_version_parts(point.source_version) for point in (a, b)):
        return a.source_version == b.source_version
    family = _revenue_source_family(a)
    return family is not None and family == _revenue_source_family(b)


def _revenue_points_connectable(left: MonthlyRevenuePoint, right: MonthlyRevenuePoint) -> bool:
    return _revenue_comparable(left, right) and _prev_month_key(right.period) == left.period


def _revenue_chart_values(
    points: Sequence[MonthlyRevenuePoint],
) -> tuple[list[float], list[float | None], tuple[float, float] | None] | None:
    """只在繪圖邊界轉浮點；無法安全形成座標時由原表承接。"""
    amounts: list[float] = []
    growth: list[float | None] = []
    for point in points:
        amount = _profitability_plot_value(point.value)
        yoy = _profitability_plot_value(point.yoy_pct)
        if amount is None or amount < 0 or (point.yoy_pct is not None and yoy is None):
            return None
        amounts.append(amount)
        growth.append(yoy)
    known_growth = [value for value in growth if value is not None]
    bounds = _profitability_axis_range(known_growth) if known_growth else None
    if known_growth and bounds is None:
        return None
    return amounts, growth, bounds


@dataclass(frozen=True)
class ProfitabilityPoint:
    period: str
    basis_label: str
    gross_margin: Decimal | None
    operating_margin: Decimal | None
    net_margin: Decimal | None
    eps: Decimal | None
    ocf_to_net_pct: Decimal | None = None
    source_id: str = ""
    source_version: str = ""
    period_basis: str = ""


def _profitability_points_connectable(left: ProfitabilityPoint, right: ProfitabilityPoint) -> bool:
    if not (
        left.source_id and left.source_version and right.source_version and left.period_basis
        and (left.source_id, _comparable_statement_version(left.source_version), left.period_basis)
        == (right.source_id, _comparable_statement_version(right.source_version), right.period_basis)
    ):
        return False
    if len(left.period) != 7 or len(right.period) != 7 or left.period[5] != right.period[5]:
        return False
    try:
        periods_per_year = {"Q": 4, "H": 2}[left.period[5]]
        first = int(left.period[:4]) * periods_per_year + int(left.period[6])
        second = int(right.period[:4]) * periods_per_year + int(right.period[6])
        return second == first + 1
    except (KeyError, ValueError):
        return False


def _profitability_plot_value(value: Decimal | None) -> float | None:
    if value is None:
        return None
    try:
        result = float(value)
    except (OverflowError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _profitability_axis_range(values: Sequence[float]) -> tuple[float, float] | None:
    """顯示邊界涵蓋正負數，僅在繪圖邊界使用浮點數。"""
    lower, upper = min(0.0, min(values) - 5.0), max(0.0, max(values) + 5.0)
    if not all(math.isfinite(value) for value in (lower, upper, upper - lower)):
        return None
    return lower, upper


def _revenue_after_cutoff(item: Any, as_of: str) -> bool:
    """明確在截止日之後的資料，不可影響當時的選擇或衝突判定。"""
    try:
        cutoff = date.fromisoformat(as_of)
    except (ValueError, TypeError):
        return False
    for key in ("available_at", "observed_at"):
        raw = str(getattr(item, key, "") or "").strip()
        if not raw:
            continue
        try:
            if len(raw) == 10:
                actual = date.fromisoformat(raw)
            else:
                instant = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                if instant.utcoffset() is None:
                    continue
                actual = instant.astimezone(timezone(timedelta(hours=8))).date()
            if actual > cutoff:
                return True
        except ValueError:
            continue
    return False


def extract_monthly_revenue_series(
    fundamentals: Sequence[Any],
    sql_monthly_rows: Sequence[Mapping[str, object]] = (),
    *, as_of: str = "",
) -> tuple[tuple[MonthlyRevenuePoint, ...], str]:
    """保留逐期來源與品質；僅可驗證相容的原值計算增率。"""
    by_period: dict[str, MonthlyRevenuePoint] = {}
    comparators: dict[str, list[MonthlyRevenuePoint]] = defaultdict(list)
    ambiguous: set[str] = set()
    raw_identities: dict[str, tuple[object, ...]] = {}
    try:
        cutoff = date.fromisoformat(as_of)
    except (ValueError, TypeError):
        cutoff = None

    def available(item: Any) -> bool:
        values = [str(getattr(item, key, "") or "").strip() for key in ("available_at", "observed_at")]
        if cutoff is None or not any(values):
            return False
        for raw in filter(None, values):
            try:
                if len(raw) == 10:
                    actual = date.fromisoformat(raw)
                else:
                    instant = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                    if instant.utcoffset() is None:
                        return False
                    actual = instant.astimezone(timezone(timedelta(hours=8))).date()
                if actual > cutoff:
                    return False
            except ValueError:
                return False
        return True

    # SQL 歷史候補未提供逐列已核單位與口徑，僅供原表查閱。
    for item in fundamentals:
        metric = getattr(item, "metric_name", "")
        if (getattr(item, "kind", "") != "monthly_revenue"
                or metric not in {"revenue", "revenue_yoy_comparator", "previous_month_revenue", "previous_year_revenue"}):
            continue
        period = str(getattr(item, "period", "") or "")
        value = _to_decimal(getattr(item, "value", None))
        unit = str(getattr(item, "unit", "") or "")
        source = str(getattr(item, "source_id", "") or "").strip()
        version = str(getattr(item, "source_version", "") or "").strip()
        scales = {"TWD": Decimal("1"), "千元": Decimal("1000"), "新台幣千元": Decimal("1000")}
        if source == "official.issuer.quanta.monthly_sales.2382.2026":
            scales["百萬元（TWD）"] = Decimal("1000000")
        if _prev_month_key(period) is None or value is None or value < 0 or unit not in scales:
            continue
        if not available(item):
            continue
        if metric == "revenue":
            identity = (source, version, value * scales[unit])
            if period in raw_identities and raw_identities[period] != identity:
                ambiguous.add(period)
            raw_identities[period] = identity
        if (not source or not version or getattr(item, "quality", "") != "observed"
                or getattr(item, "basis_verified", False) is not True
                or getattr(item, "period_basis", "") != "monthly_flow"):
            continue
        point = MonthlyRevenuePoint(
            period, value * scales[unit], "TWD",
            str(getattr(item, "announced_date", "") or ""),
            source, None, None,
            version,
            str(getattr(item, "quality", "") or ""),
            str(getattr(item, "period_basis", "") or ""),
            getattr(item, "basis_verified", False) is True,
        )
        if metric == "revenue":
            previous = by_period.get(period)
            if previous is not None and previous != point:
                ambiguous.add(period)
            by_period[period] = point
        else:
            comparators[period].append(point)

    points: list[MonthlyRevenuePoint] = []
    # 衝突月份不可在卡片或圖中冒充單一原值，也不能當比較基準。
    for period in [key for key in sorted(by_period) if key not in ambiguous][-36:]:
        point = by_period[period]
        def change(other_period: str | None) -> Decimal | None:
            if other_period in ambiguous:
                return None
            candidates = [
                p for p in comparators.get(other_period or "", ())
                if _revenue_comparable(point, p) or _same_report_yoy_comparator_match(point, p)
            ]
            direct = by_period.get(other_period or "")
            if direct is not None and _revenue_comparable(point, direct):
                candidates.append(direct)
            if not candidates or any(p.value != candidates[0].value for p in candidates):
                return None
            other = candidates[0]
            if other.value == 0:
                return None
            return (point.value - other.value) / abs(other.value) * Decimal("100")
        points.append(MonthlyRevenuePoint(
            point.period, point.value, point.unit, point.announced_date, point.source_id,
            change(_prev_month_key(period)), change(_prior_year_month_key(period)),
            point.source_version, point.quality,
            point.period_basis, point.basis_verified,
        ))
    sources = {p.source_id for p in points if p.source_id}
    return tuple(points), next(iter(sources)) if len(sources) == 1 else ""

def extract_profitability_series(
    fundamentals: Sequence[Any],
    sql_statement_rows: Sequence[Mapping[str, object]] = (),
    *, as_of: str = "",
) -> tuple[ProfitabilityPoint, ...]:
    """只從同版本、同口徑且於報告日期可得的 DTO 計算。"""
    try:
        cutoff = date.fromisoformat(as_of)
    except (TypeError, ValueError):
        return ()
    by_period: dict[tuple[str, str], dict[str, tuple[Decimal, tuple[str, str, str]]]] = defaultdict(dict)
    ambiguous: set[tuple[str, str, str]] = set()

    def available(value: object) -> date | None:
        text = str(value or "").strip()
        try:
            if len(text) == 10:
                return date.fromisoformat(text)
            timestamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if timestamp.tzinfo is None or timestamp.utcoffset() is None:
                return None
            return timestamp.astimezone(timezone(timedelta(hours=8))).date()
        except ValueError:
            return None

    def _classify(raw_name: str) -> tuple[bool, str | None]:
        is_ytd = raw_name.startswith("income_statement:年初累計:")
        clean = raw_name.split(":")[-1].strip()
        if clean in {"營業收入", "營業收入合計", "營業收入淨額", "net_revenue"}:
            return is_ytd, "rev"
        if clean in {"營業毛利（毛損）淨額", "營業毛利（毛損）", "營業毛利"}:
            return is_ytd, "gp"
        if clean in {"營業利益（損失）", "營業利益"}:
            return is_ytd, "op"
        if clean in {"本期淨利（淨損）", "稅後淨利", "歸屬於母公司業主之淨利（損）", "繼續營業單位本期淨利（淨損）", "net_income"}:
            return is_ytd, "net"
        if clean in {"基本每股盈餘（元）", "基本每股盈餘"}:
            return is_ytd, "eps"
        if clean in {"營業活動之淨現金流入（流出）"}:
            return is_ytd, "ocf"
        return is_ytd, None

    # 原始 SQL 列未保存可核對的單位和期間基礎，不能用於衍生指標。
    for item in fundamentals:
        if getattr(item, "kind", "") not in {"financial_statement", "statement_item"}:
            continue
        p = str(getattr(item, "period", "") or "").strip()
        name = str(getattr(item, "metric_name", "") or "").strip()
        is_ytd, key = _classify(name)
        if (key is None or len(p) != 7 or not p[:4].isdigit() or p[4] != "-"
                or p[5:] not in {"Q1", "Q2", "Q3", "Q4", "H1", "H2"}):
            continue
        year = int(p[:4])
        month = int(p[6]) * (3 if p[5] == "Q" else 6)
        try:
            following = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
            period_end = following - timedelta(days=1)
        except ValueError:
            continue
        basis = str(getattr(item, "period_basis", "") or "")
        group = (p, basis)
        source = str(getattr(item, "source_id", "") or "").strip()
        version = str(getattr(item, "source_version", "") or "").strip()
        unit = str(getattr(item, "unit", "") or "").strip()
        val = _to_decimal(getattr(item, "value", None))
        available_at = available(getattr(item, "available_at", ""))
        observed_text = getattr(item, "observed_at", "")
        observed_at = available(observed_text) if observed_text else None
        unit_ok = unit in ({"TWD/share", "元/股", "元／股"} if key == "eps" else {"TWD", "千元", "新台幣千元"})
        valid_basis = basis in {"year_to_date_cumulative", "quarterly", "single_quarter"} and (
            not is_ytd or basis == "year_to_date_cumulative"
        )
        valid = (val is not None and source and version and unit_ok and valid_basis
                 and getattr(item, "quality", "") == "observed"
                 and getattr(item, "basis_verified", False) is True
                 and available_at is not None and period_end <= available_at <= cutoff
                 and (not observed_text or observed_at is not None and observed_at <= cutoff))
        if not valid:
            ambiguous.add((p, basis, key))
            continue
        assert val is not None
        normalized = val * Decimal(1000) if unit in {"千元", "新台幣千元"} else val
        candidate = (normalized, (source, version, basis))
        if key in by_period[group] and by_period[group][key] != candidate:
            ambiguous.add((p, basis, key))
        by_period[group][key] = candidate

    if not by_period:
        return ()

    out: list[ProfitabilityPoint] = []
    def period_order(group: tuple[str, str]) -> tuple[int, int, str]:
        period, basis = group
        return (int(period[:4]), int(period[6]) * (3 if period[5] == "Q" else 6), basis)

    for p, basis in sorted(by_period.keys(), key=period_order)[-24:]:
        entries = {key: value for key, value in by_period[(p, basis)].items() if (p, basis, key) not in ambiguous}
        identities = {value[1] for value in entries.values()}
        if len(identities) != 1:
            continue
        identity = next(iter(identities))
        vals = {key: value[0] for key, value in entries.items()}
        basis_label = "年初累計" if identity[2] == "year_to_date_cumulative" else "歷季財報"
        rev = vals.get("rev")
        if rev is not None and rev > 0:
            gm = (vals["gp"] / rev * Decimal("100")) if "gp" in vals else None
            om = (vals["op"] / rev * Decimal("100")) if "op" in vals else None
            nm = (vals["net"] / rev * Decimal("100")) if "net" in vals else None
        else:
            gm = om = nm = None
        eps = vals.get("eps")
        net = vals.get("net")
        ocf = vals.get("ocf")
        ocf_pct = (ocf / net * Decimal("100")) if (ocf is not None and net is not None and net > 0) else None
        if any(x is not None for x in (gm, om, nm, eps)):
            out.append(
                ProfitabilityPoint(
                    period=p,
                    basis_label=basis_label,
                    gross_margin=gm,
                    operating_margin=om,
                    net_margin=nm,
                    eps=eps,
                    ocf_to_net_pct=ocf_pct,
                    source_id=identity[0], source_version=identity[1], period_basis=identity[2],
                )
            )
    return tuple(out)


class MonthlyRevenueDualChartWidget(QWidget):
    """月營收柱狀圖＋同源年增率折線（滑鼠 hover 顯示精確數值，不彈懸浮視窗）。"""

    def __init__(self, points: Sequence[MonthlyRevenuePoint], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._points = tuple(points)
        self._hover_idx: int | None = None
        self.setMinimumHeight(210)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)

    def _chart_rect(self) -> QRectF:
        return QRectF(62.0, 26.0, max(60.0, self.width() - 118.0), max(80.0, self.height() - 52.0))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._points:
            return

        rect = self._chart_rect()
        x = event.position().x()
        if rect.left() <= x <= rect.right():
            step = rect.width() / max(1, len(self._points))
            idx = max(0, min(len(self._points) - 1, int((x - rect.left()) / step)))
            if idx != self._hover_idx:
                self._hover_idx = idx
                self.update()
        elif self._hover_idx is not None:
            self._hover_idx = None
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover_idx is not None:
            self._hover_idx = None
            self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self._points:
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "尚無可繪圖的月營收序列")
            return

        chart_values = _revenue_chart_values(self._points)
        if chart_values is None:
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "數值超出圖表可顯示範圍，請查閱原表")
            return
        amounts, yoy_values, yoy_bounds = chart_values
        rect = self._chart_rect()
        # 頂部即時讀取列（hover 或最新一期）
        active_idx = self._hover_idx if self._hover_idx is not None else len(self._points) - 1
        ap = self._points[active_idx]
        readout = (
            f"{ap.period}｜營收 {_fmt_twd_compact(ap.value, ap.unit)}"
            f"｜月增 {_fmt_pct(ap.mom_pct)}｜年增 {_fmt_pct(ap.yoy_pct)}"
            + (f"｜公告 {ap.announced_date}" if ap.announced_date else "")
        )
        painter.setFont(QFont("", 9))
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
        painter.drawText(QRectF(rect.left(), 2.0, rect.width() + 45.0, 20.0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, readout)

        max_val = max(amounts)
        if max_val <= 0:
            max_val = 1.0
        # 水平網格線
        grid_pen = QPen(QColor(MIDNIGHT_ANALYST.border_subtle), 1)
        painter.setPen(grid_pen)
        for step_i in range(4):
            y = rect.bottom() - rect.height() * (step_i / 3.0)
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            label_val = Decimal(str(max_val * (step_i / 3.0)))
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(
                QRectF(0.0, y - 9.0, rect.left() - 6.0, 18.0),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                _fmt_twd_compact(label_val, self._points[0].unit),
            )
            painter.setPen(grid_pen)

        # 柱狀圖
        n = len(self._points)
        slot_w = rect.width() / max(1, n)
        bar_w = max(8.0, min(36.0, slot_w * 0.58))
        centers: list[float] = []
        for idx, pt in enumerate(self._points):
            cx = rect.left() + slot_w * (idx + 0.5)
            centers.append(cx)
            bh = (amounts[idx] / max_val) * rect.height()
            bar_rect = QRectF(cx - bar_w / 2.0, rect.bottom() - bh, bar_w, bh)
            color = QColor(MIDNIGHT_ANALYST.accent if idx != active_idx else "#7dd3fc")
            painter.fillRect(bar_rect, color)
            # X 軸期別（過密時抽樣顯示）
            stride = max(1, n // 8)
            if idx % stride == 0 or idx == n - 1:
                painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
                painter.drawText(
                    QRectF(cx - 28.0, rect.bottom() + 4.0, 56.0, 18.0),
                    Qt.AlignmentFlag.AlignCenter,
                    pt.period[2:],
                )

        # 右軸年增率折線（只畫有真實 YoY 的點）
        if yoy_bounds is not None:
            yoy_min, yoy_max = yoy_bounds
            span = max(1.0, yoy_max - yoy_min)
            # 右軸刻度
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            for frac, val_tick in ((0.0, yoy_min), (0.5, (yoy_min + yoy_max) / 2.0), (1.0, yoy_max)):
                yy = rect.bottom() - rect.height() * frac
                painter.drawText(
                    QRectF(rect.right() + 6.0, yy - 9.0, 48.0, 18.0),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    f"{val_tick:+.0f}%",
                )
            prev_pt: QPointF | None = None
            prev_record: MonthlyRevenuePoint | None = None
            for idx, pt in enumerate(self._points):
                yoy = yoy_values[idx]
                if yoy is None:
                    prev_pt = None
                    prev_record = None
                    continue
                yy = rect.bottom() - ((yoy - yoy_min) / span) * rect.height()
                cur_pt = QPointF(centers[idx], yy)
                line_color = QColor(
                    MIDNIGHT_ANALYST.market_up if yoy >= 0 else MIDNIGHT_ANALYST.market_down
                )
                if prev_pt is not None and prev_record is not None and _revenue_points_connectable(prev_record, pt):
                    painter.setPen(QPen(line_color, 2.0))
                    painter.drawLine(prev_pt, cur_pt)
                painter.setBrush(line_color)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(cur_pt, 3.5, 3.5)
                prev_pt = cur_pt
                prev_record = pt


class ProfitabilityChartWidget(QWidget):
    """季度／年初累計獲利結構折線圖（毛利率、營益率、淨利率）。"""

    def __init__(self, points: Sequence[ProfitabilityPoint], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._points = tuple(points)
        self._sync_source_tooltip()
        self.setMinimumHeight(130)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_points(self, points: Sequence[ProfitabilityPoint]) -> None:
        self._points = tuple(points)
        self._sync_source_tooltip()
        self.update()

    def _sync_source_tooltip(self) -> None:
        details = ["折線僅連接同來源口徑的相鄰期別。"]
        details.extend(
            f"{point.period}：來源 {point.source_id or '未知'}／版本 {point.source_version or '未知'}／口徑 {point.basis_label}"
            for point in self._points
        )
        self.setToolTip("\n".join(details))

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self._points:
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "尚無已核期間基礎之獲利比率")
            return
        rect = QRectF(42.0, 14.0, max(40.0, self.width() - 74.0), max(50.0, self.height() - 38.0))
        all_vals = [
            plotted
            for p in self._points
            for v in (p.gross_margin, p.operating_margin, p.net_margin)
            if (plotted := _profitability_plot_value(v)) is not None
        ]
        raw_vals = [v for p in self._points for v in (p.gross_margin, p.operating_margin, p.net_margin) if v is not None]
        if len(raw_vals) != len(all_vals):
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "數值超出圖表可顯示範圍，請查閱原表")
            return
        if not all_vals:
            return
        bounds = _profitability_axis_range(all_vals)
        if bounds is None:
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "數值超出圖表可顯示範圍，請查閱原表")
            return
        vmin, vmax = bounds
        span = max(1.0, vmax - vmin)

        painter.setFont(QFont("", 8))
        grid_pen = QPen(QColor(MIDNIGHT_ANALYST.border_subtle), 1)
        for frac in (0.0, 0.5, 1.0):
            y = rect.bottom() - rect.height() * frac
            painter.setPen(grid_pen)
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(
                QRectF(0.0, y - 8.0, rect.left() - 4.0, 16.0),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{vmin + span * frac:.0f}%",
            )

        n = len(self._points)
        pad = min(20.0, rect.width() * 0.1) if n > 1 else 0.0
        plot_w = max(1.0, rect.width() - 2.0 * pad)
        xs = [
            rect.left() + pad + (plot_w * i / max(1, n - 1)) if n > 1 else rect.center().x()
            for i in range(n)
        ]
        stride = max(1, n // 4)
        for idx, pt in enumerate(self._points):
            if idx % stride == 0 or idx == n - 1:
                painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
                short_p = pt.period[2:].replace("-Q", "Q") if len(pt.period) >= 6 else pt.period
                painter.drawText(QRectF(xs[idx] - 24.0, rect.bottom() + 8.0, 48.0, 16.0), Qt.AlignmentFlag.AlignCenter, short_p)

        series_specs = (
            ("gross_margin", MIDNIGHT_ANALYST.accent),
            ("operating_margin", MIDNIGHT_ANALYST.market_up),
            ("net_margin", MIDNIGHT_ANALYST.market_down),
        )
        for attr, color_hex in series_specs:
            color = QColor(color_hex)
            prev: QPointF | None = None
            prev_record: ProfitabilityPoint | None = None
            for idx, pt in enumerate(self._points):
                val = _profitability_plot_value(getattr(pt, attr))
                if val is None:
                    prev = None
                    prev_record = None
                    continue
                y = rect.bottom() - ((val - vmin) / span) * rect.height()
                cur = QPointF(xs[idx], y)
                if prev is not None and prev_record is not None and _profitability_points_connectable(prev_record, pt):
                    painter.setPen(QPen(color, 2.0))
                    painter.drawLine(prev, cur)
                painter.setBrush(color)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(cur, 3.0, 3.0)
                prev = cur
                prev_record = pt


class FundamentalDeepDashboardWidget(QWidget):
    """③ 基本面與營收新版儀表板：4 張 KPI 卡 + 月營收雙軸主圖 + 獲利結構與估值狀態。"""

    def __init__(
        self,
        *,
        fundamentals: Sequence[Any],
        valuations: Sequence[StockFundamentalObservationDTO],
        sql_monthly_rows: Sequence[Mapping[str, object]] = (),
        sql_statement_rows: Sequence[Mapping[str, object]] = (),
        as_of: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        rev_points, _rev_src = extract_monthly_revenue_series(fundamentals, sql_monthly_rows, as_of=as_of)
        all_prof = extract_profitability_series(fundamentals, sql_statement_rows, as_of=as_of)
        quarterly_prof = tuple(p for p in all_prof if p.period_basis in {"quarterly", "single_quarter"})
        ytd_prof = tuple(p for p in all_prof if p.period_basis == "year_to_date_cumulative")
        prof_points = quarterly_prof or ytd_prof
        latest_rev = rev_points[-1] if rev_points else None
        latest_prof = prof_points[-1] if prof_points else None
        latest_eps_pt = next((p for p in reversed(all_prof) if p.eps is not None), latest_prof)

        # 頂部 4 張 KPI 卡
        kpi_row = self._kpi_grid = QGridLayout()
        kpi_row.setSpacing(8)

        # KPI 1: 最新月營收 + MoM / YoY
        c1 = _card_frame("fundamentalKpiLatestRev", self)
        l1 = QVBoxLayout(c1)
        l1.setContentsMargins(10, 8, 10, 8)
        l1.setSpacing(3)
        l1.addWidget(_muted(f"最近已核月營收 {latest_rev.period}" if latest_rev else "最近已核月營收（未知期別）", c1))
        val_lbl1 = QLabel(_fmt_twd_compact(latest_rev.value, latest_rev.unit) if latest_rev else "目前缺件", c1)
        val_lbl1.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 14pt; font-weight: 700; border: none;")
        l1.addWidget(val_lbl1)
        if latest_rev is not None:
            mom_txt = _fmt_pct(latest_rev.mom_pct)
            yoy_txt = _fmt_pct(latest_rev.yoy_pct)
            chg_lbl = QLabel(
                f"<span style='color:{_dir_color(latest_rev.mom_pct)};'>月增 {mom_txt}</span>"
                f"&nbsp;&nbsp;"
                f"<span style='color:{_dir_color(latest_rev.yoy_pct)};'>年增 {yoy_txt}</span>",
                c1,
            )
            chg_lbl.setTextFormat(Qt.TextFormat.RichText)
            chg_lbl.setStyleSheet("font-size: 11px; font-weight: 700; border: none;")
            l1.addWidget(chg_lbl)
            l1.addWidget(_muted("依相同來源口徑比較；年增亦可用同一快照的去年同期。", c1, 10))
        else:
            l1.addWidget(_muted("來源、單位、品質、可得時間或期別未核齊，或同月資料衝突；請核對原表", c1, 10))
        revenue_rows = tuple(item for item in fundamentals if getattr(item, "kind", "") == "monthly_revenue"
                             and getattr(item, "metric_name", "") == "revenue" and not _revenue_after_cutoff(item, as_of))
        comparison_rows = any(getattr(item, "kind", "") == "monthly_revenue" and
                              getattr(item, "metric_name", "") in {"revenue_yoy_comparator", "previous_month_revenue", "previous_year_revenue"}
                              and not _revenue_after_cutoff(item, as_of)
                              for item in fundamentals)
        comparison_unknown = comparison_rows and (latest_rev is None or latest_rev.mom_pct is None or latest_rev.yoy_pct is None)
        if sql_monthly_rows or len(revenue_rows) > len(rev_points) or comparison_unknown:
            l1.addWidget(_muted("另有未納入資料；請至原表核對期別、來源、品質與可得時間。", c1, 10))

        # KPI 2: 累計已觀測月營收
        c2 = _card_frame("fundamentalKpiCumRev", self)
        l2 = QVBoxLayout(c2)
        l2.setContentsMargins(10, 8, 10, 8)
        l2.setSpacing(3)
        if rev_points and all(_revenue_comparable(rev_points[-1], p) for p in rev_points[-12:]):
            recent = rev_points[-12:]
            cum_total = sum((p.value for p in recent), Decimal("0"))
            contiguous = all(_prev_month_key(recent[i].period) == recent[i - 1].period for i in range(1, len(recent)))
            title_c2 = "近 12 月累計營收" if len(recent) == 12 and contiguous else f"已觀測 {len(recent)} 月合計營收"
            l2.addWidget(_muted(title_c2, c2))
            v2 = QLabel(_fmt_twd_compact(cum_total, recent[0].unit), c2)
            v2.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 14pt; font-weight: 700; border: none;")
            l2.addWidget(v2)
            l2.addWidget(_muted(f"區間：{recent[0].period} ～ {recent[-1].period}（不補缺月）", c2, 10))
        else:
            l2.addWidget(_muted("累計月營收（來源、版本或品質未核齊）", c2))
            v2 = QLabel("未提供", c2)
            v2.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 13pt; font-weight: 700; border: none;")
            l2.addWidget(v2)
        l2.addStretch(1)

        # KPI 3: 最新毛利率 / 營益率 / 淨利率
        c3 = _card_frame("fundamentalKpiMargin", self)
        l3 = QVBoxLayout(c3)
        l3.setContentsMargins(10, 8, 10, 8)
        l3.setSpacing(3)
        if latest_prof is not None and latest_prof.gross_margin is not None:
            l3.addWidget(_muted(f"毛利率（{latest_prof.period} {latest_prof.basis_label}）", c3))
            v3 = QLabel(f"{latest_prof.gross_margin:.1f}%", c3)
            v3.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 14pt; font-weight: 700; border: none;")
            l3.addWidget(v3)
            om_s = f"{latest_prof.operating_margin:.1f}%" if latest_prof.operating_margin is not None else "未知"
            nm_s = f"{latest_prof.net_margin:.1f}%" if latest_prof.net_margin is not None else "未知"
            l3.addWidget(_muted(f"營益率 {om_s}｜淨利率 {nm_s}", c3, 10))
        else:
            l3.addWidget(_muted("季度毛利率", c3))
            v3 = QLabel("未提供", c3)
            v3.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 13pt; font-weight: 700; border: none;")
            l3.addWidget(v3)
            l3.addWidget(_muted("需已核期間基礎損益表項目", c3, 10))
        l3.addStretch(1)

        # KPI 4: 每股盈餘 EPS
        c4 = _card_frame("fundamentalKpiEps", self)
        l4 = QVBoxLayout(c4)
        l4.setContentsMargins(10, 8, 10, 8)
        l4.setSpacing(3)
        l4.addWidget(_muted("每股盈餘 EPS", c4))
        if latest_eps_pt is not None and latest_eps_pt.eps is not None:
            v4 = QLabel(f"{latest_eps_pt.eps:.2f} 元", c4)
            v4.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 14pt; font-weight: 700; border: none;")
            l4.addWidget(v4)
            l4.addWidget(_muted(f"{latest_eps_pt.period}｜{latest_eps_pt.basis_label}口徑", c4, 10))
        else:
            badge = QLabel("缺件：無已核對口徑之 EPS", c4)
            badge.setWordWrap(True)
            badge.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.warning}; background-color: {MIDNIGHT_ANALYST.surface_1};"
                f" border: 1px solid {MIDNIGHT_ANALYST.warning}; border-radius: 6px; padding: 3px 6px; font-size: 10px;"
            )
            l4.addWidget(badge)
        l4.addStretch(1)
        self._kpi_cards = (c1, c2, c3, c4)
        root.addLayout(kpi_row)

        # 中段：左 65% 月營收主圖 + 右 35% 獲利結構與估值
        mid_row = self._chart_grid = QGridLayout()
        mid_row.setSpacing(8)

        rev_card = _card_frame("fundamentalRevenueChartCard", self)
        rev_layout = QVBoxLayout(rev_card)
        rev_layout.setContentsMargins(10, 8, 10, 8)
        rev_layout.setSpacing(4)
        rev_title = QLabel(
            f"月營收趨勢與同源年增率（共 {len(rev_points)} 期）",
            rev_card,
        )
        rev_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11pt; font-weight: 700; border: none;")
        rev_layout.addWidget(rev_title)
        revenue_chart = MonthlyRevenueDualChartWidget(rev_points, rev_card)
        revenue_chart.setToolTip("\n".join([
            "年增線只連接相同來源口徑的連續月份。",
            *(f"{p.period}：來源 {p.source_id or '未知'}／版本 {p.source_version or '未知'}／"
              f"品質 {p.quality or '未知'}／期間 {p.period_basis or '未知'}" for p in rev_points),
        ]))
        rev_layout.addWidget(revenue_chart)
        right_cards = QWidget()
        right_col = QVBoxLayout(right_cards)
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(8)

        prof_card = _card_frame("fundamentalProfitabilityCard", self)
        prof_layout = QVBoxLayout(prof_card)
        prof_layout.setContentsMargins(10, 8, 10, 8)
        prof_layout.setSpacing(4)
        prof_hdr = QHBoxLayout()
        prof_basis = prof_points[-1].basis_label if prof_points else "口徑未知"
        prof_title = QLabel(f"獲利結構（{prof_basis}・{len(prof_points)} 期）", prof_card)
        prof_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 700; border: none;")
        prof_hdr.addWidget(prof_title)
        prof_hdr.addStretch(1)
        can_toggle_basis = bool(quarterly_prof and ytd_prof)
        prof_toggle_btn = QPushButton("切換年初累計", prof_card)
        prof_toggle_btn.setObjectName("fundamentalProfitabilityBasisToggle")
        prof_toggle_btn.setFixedHeight(22)
        prof_toggle_btn.setCheckable(True)
        prof_toggle_btn.setVisible(can_toggle_basis)
        prof_hdr.addWidget(prof_toggle_btn)
        prof_layout.addLayout(prof_hdr)

        prof_chart = ProfitabilityChartWidget(prof_points, prof_card)
        prof_layout.addWidget(prof_chart)
        legend = QLabel(
            f"<span style='color:{MIDNIGHT_ANALYST.accent};'>■ 毛利率</span>&nbsp;&nbsp;"
            f"<span style='color:{MIDNIGHT_ANALYST.market_up};'>■ 營益率</span>&nbsp;&nbsp;"
            f"<span style='color:{MIDNIGHT_ANALYST.market_down};'>■ 淨利率</span>",
            prof_card,
        )
        legend.setTextFormat(Qt.TextFormat.RichText)
        legend.setStyleSheet("font-size: 10px; border: none;")
        prof_layout.addWidget(legend)

        ocf_label = QLabel(prof_card)
        ocf_label.setObjectName("fundamentalOcfQualityLabel")
        ocf_label.setWordWrap(True)

        def _sync_prof_mode(use_ytd: bool) -> None:
            active_pts = ytd_prof if (use_ytd and ytd_prof) else prof_points
            active_basis = active_pts[-1].basis_label if active_pts else "口徑未知"
            prof_title.setText(f"獲利結構（{active_basis}・{len(active_pts)} 期）")
            prof_toggle_btn.setText("切換歷季財報" if use_ytd else "切換年初累計")
            prof_chart.set_points(active_pts)
            ocf_pt = next((p for p in reversed(active_pts) if p.ocf_to_net_pct is not None), None)
            if ocf_pt is not None and ocf_pt.ocf_to_net_pct is not None:
                ocf_val = ocf_pt.ocf_to_net_pct
                ocf_color = MIDNIGHT_ANALYST.market_up if ocf_val >= Decimal("100") else (
                    MIDNIGHT_ANALYST.accent if ocf_val >= Decimal("80") else MIDNIGHT_ANALYST.warning
                )
                ocf_label.setText(
                    f"營業現金流／淨利：<span style='color:{ocf_color}; font-weight:700;'>{ocf_val:.1f}%</span>"
                    f"（{ocf_pt.period} {ocf_pt.basis_label}）"
                )
                ocf_label.setTextFormat(Qt.TextFormat.RichText)
                ocf_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 10px; border: none;")
            else:
                ocf_label.setText("營業現金流／淨利：同口徑現金流缺件")
                ocf_label.setTextFormat(Qt.TextFormat.PlainText)
                ocf_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 10px; border: none;")

        _sync_prof_mode(False)
        prof_toggle_btn.toggled.connect(_sync_prof_mode)
        prof_layout.addWidget(ocf_label)
        right_col.addWidget(prof_card)

        val_card = _card_frame("fundamentalValuationCard", self)
        val_layout = QVBoxLayout(val_card)
        val_layout.setContentsMargins(10, 8, 10, 8)
        val_layout.setSpacing(3)
        val_title = QLabel("估值與資料口徑", val_card)
        val_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 700; border: none;")
        val_layout.addWidget(val_title)
        valuation_rows, excluded = _valuation_summary(valuations, as_of)
        for label, observation, note in valuation_rows:
            line = _muted(f"{label}　{observation}", val_card)
            line.setTextFormat(Qt.TextFormat.PlainText)
            if note:
                line.setToolTip(note)
            val_layout.addWidget(line)
        if excluded:
            val_layout.addWidget(_muted(f"另有 {excluded} 筆未採用，請至估值原表核對品質與口徑。", val_card, 10))
        right_col.addWidget(val_card)
        self._chart_cards = (rev_card, right_cards)
        root.addLayout(mid_row)
        self._compact_layout: bool | None = None
        self._reflow_cards(self.width())

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._reflow_cards(event.size().width())

    def _reflow_cards(self, width: int) -> None:
        compact = width < 800
        if compact == self._compact_layout:
            return
        self._compact_layout = compact
        columns = 2 if compact else 4
        for index, card in enumerate(self._kpi_cards):
            self._kpi_grid.removeWidget(card)
            self._kpi_grid.addWidget(card, index // columns, index % columns)
            self._kpi_grid.setColumnStretch(index, int(index < columns))
        for index, card in enumerate(self._chart_cards):
            self._chart_grid.removeWidget(card)
            self._chart_grid.addWidget(card, index if compact else 0, 0 if compact else index)
        self._chart_grid.setColumnStretch(0, 13)
        self._chart_grid.setColumnStretch(1, 0 if compact else 7)


class SynchronizedFlowsChartWidget(QWidget):
    """近 N 交易日共用 X 軸籌碼圖：收盤價＋三大法人淨買賣柱／外資累計線＋融資餘額。"""

    def __init__(
        self,
        *,
        price_points: Sequence[Any],
        inst_rows: Sequence[Mapping[str, object]],
        credit_rows: Sequence[Mapping[str, object]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._hover_idx: int | None = None
        self.setMinimumHeight(290)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)

        # 建立共用日期軸（以法人與信用實際觀測日期聯集為主，最多 60 日）
        price_by_day: dict[str, Decimal] = {}
        for pt in price_points:
            d = str(getattr(pt, "data_date", "") or "")
            c = _to_decimal(getattr(pt, "close_price", None))
            if c is None:
                c = _to_decimal(getattr(pt, "close", None))
            if d and c is not None:
                price_by_day[d] = c
        inst_by_day = {str(r.get("decision_date") or ""): r for r in inst_rows if r.get("decision_date")}
        credit_by_day = {str(r.get("decision_date") or ""): r for r in credit_rows if r.get("decision_date")}

        all_days = sorted(set(inst_by_day.keys()) | set(credit_by_day.keys()))[-60:]
        self._days = tuple(all_days)
        self._prices = tuple(price_by_day.get(d) for d in all_days)
        self._foreign = tuple(_to_decimal(inst_by_day[d].get("foreign_investor_net")) if d in inst_by_day else None for d in all_days)
        self._trust = tuple(_to_decimal(inst_by_day[d].get("investment_trust_net")) if d in inst_by_day else None for d in all_days)
        self._dealer = tuple(_to_decimal(inst_by_day[d].get("dealer_net")) if d in inst_by_day else None for d in all_days)
        self._margin = tuple(_to_decimal(credit_by_day[d].get("margin_balance")) if d in credit_by_day else None for d in all_days)

        # 外資累計淨買賣（僅累計已有觀測日）
        cum: list[Decimal | None] = []
        running = Decimal("0")
        has_any = False
        for fv in self._foreign:
            if fv is not None:
                running += fv
                has_any = True
                cum.append(running)
            else:
                cum.append(running if has_any else None)
        self._foreign_cum = tuple(cum)

        self._inst_quality = str(inst_rows[-1].get("quality") or "") if inst_rows else ""
        self._credit_quality = str(credit_rows[-1].get("quality") or "") if credit_rows else ""

    def _x_bounds(self) -> tuple[float, float]:
        return 68.0, max(100.0, float(self.width()) - 64.0)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._days:
            return
        left, right = self._x_bounds()
        x = event.position().x()
        if left <= x <= right:
            idx = max(0, min(len(self._days) - 1, int((x - left) / max(1.0, right - left) * len(self._days))))
            if idx != self._hover_idx:
                self._hover_idx = idx
                self.update()
        elif self._hover_idx is not None:
            self._hover_idx = None
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover_idx is not None:
            self._hover_idx = None
            self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self._days:
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "尚無歷史法人／信用時間序列可對齊繪圖")
            return

        left, right = self._x_bounds()
        w = right - left
        h = float(self.height())
        n = len(self._days)
        active = self._hover_idx if self._hover_idx is not None else n - 1

        # 頂部 hover 讀取列
        p_txt = f"{self._prices[active]:,.2f}" if self._prices[active] is not None else "未知"
        f_txt = _fmt_shares_to_lots(self._foreign[active])
        t_txt = _fmt_shares_to_lots(self._trust[active])
        d_txt = _fmt_shares_to_lots(self._dealer[active])
        m_txt = f"{self._margin[active]:,.0f} 張" if self._margin[active] is not None else "未知"
        painter.setFont(QFont("", 9))
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
        painter.drawText(
            QRectF(left, 2.0, w, 18.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            f"{self._days[active]}｜收盤 {p_txt}｜外資 {f_txt}｜投信 {t_txt}｜自營 {d_txt}｜融資 {m_txt}",
        )

        # 三個子列區域
        top_y = 26.0
        usable_h = max(120.0, h - 50.0)
        r_price = QRectF(left, top_y, w, usable_h * 0.24)
        r_inst = QRectF(left, r_price.bottom() + 14.0, w, usable_h * 0.44)
        r_margin = QRectF(left, r_inst.bottom() + 14.0, w, usable_h * 0.22)

        slot_w = w / max(1, n)
        xs = [left + slot_w * (i + 0.5) for i in range(n)]

        # 垂直 crosshair
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(xs[active], r_price.top()), QPointF(xs[active], r_margin.bottom()))

        # 1. 收盤價細線 + 區間均價水平基準虛線 + 右軸高低刻度
        painter.setFont(QFont("", 8))
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
        painter.drawText(QRectF(4.0, r_price.top(), left - 8.0, 16.0), Qt.AlignmentFlag.AlignRight, "收盤")
        valid_p = [float(v) for v in self._prices if v is not None]
        if valid_p:
            pmin, pmax = min(valid_p), max(valid_p)
            pavg = sum(valid_p) / len(valid_p)
            pspan = max(1.0, pmax - pmin)
            avg_y = r_price.bottom() - ((pavg - pmin) / pspan) * r_price.height()
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(r_price.left(), avg_y), QPointF(r_price.right(), avg_y))
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(QRectF(r_price.right() + 4.0, r_price.top() - 4.0, 58.0, 14.0), Qt.AlignmentFlag.AlignLeft, f"{pmax:,.0f}")
            painter.drawText(QRectF(r_price.right() + 4.0, avg_y - 7.0, 58.0, 14.0), Qt.AlignmentFlag.AlignLeft, f"均 {pavg:,.0f}")
            painter.drawText(QRectF(r_price.right() + 4.0, r_price.bottom() - 10.0, 58.0, 14.0), Qt.AlignmentFlag.AlignLeft, f"{pmin:,.0f}")
            path = QPainterPath()
            started = False
            active_pt_p: QPointF | None = None
            for i, pv in enumerate(self._prices):
                if pv is None:
                    started = False
                    continue
                yy = r_price.bottom() - ((float(pv) - pmin) / pspan) * r_price.height()
                if i == active:
                    active_pt_p = QPointF(xs[i], yy)
                if not started:
                    path.moveTo(xs[i], yy)
                    started = True
                else:
                    path.lineTo(xs[i], yy)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#93c5fd"), 1.7))
            painter.drawPath(path)
            if active_pt_p is not None:
                painter.setBrush(QColor("#93c5fd"))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(active_pt_p, 3.5, 3.5)

        # 2. 三大法人堆疊柱 + 0 張基準線 + 外資累計線與右軸刻度
        inst_tag = "三大法人\n(降級)" if self._inst_quality == "degraded" else "三大法人"
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
        painter.drawText(QRectF(2.0, r_inst.top(), left - 8.0, 32.0), Qt.AlignmentFlag.AlignRight, inst_tag)
        zero_y = r_inst.center().y()
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_muted), 1, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(r_inst.left(), zero_y), QPointF(r_inst.right(), zero_y))
        painter.drawText(QRectF(2.0, zero_y - 7.0, left - 8.0, 14.0), Qt.AlignmentFlag.AlignRight, "0 張")

        totals_abs = []
        for i in range(n):
            pos_sum = sum(float(v) for v in (self._foreign[i], self._trust[i], self._dealer[i]) if v is not None and v > 0)
            neg_sum = sum(abs(float(v)) for v in (self._foreign[i], self._trust[i], self._dealer[i]) if v is not None and v < 0)
            totals_abs.append(max(pos_sum, neg_sum))
        max_bar = max(totals_abs) if totals_abs and max(totals_abs) > 0 else 1.0
        half_h = r_inst.height() * 0.46
        bw = max(2.0, min(9.0, slot_w * 0.65))

        for i in range(n):
            pos_y = zero_y
            neg_y = zero_y
            for val, up_hex, down_hex in (
                (self._foreign[i], "#ef4444", "#22c55e"),
                (self._trust[i], "#f97316", "#14b8a6"),
                (self._dealer[i], "#fb7185", "#86efac"),
            ):
                if val is None or val == 0:
                    continue
                bh = (abs(float(val)) / max_bar) * half_h
                if val > 0:
                    painter.fillRect(QRectF(xs[i] - bw / 2.0, pos_y - bh, bw, bh), QColor(up_hex))
                    pos_y -= bh
                else:
                    painter.fillRect(QRectF(xs[i] - bw / 2.0, neg_y, bw, bh), QColor(down_hex))
                    neg_y += bh

        # 外資累計折線 + 右軸累計萬張刻度
        valid_cum = [float(v) for v in self._foreign_cum if v is not None]
        if len(valid_cum) >= 2:
            cmin, cmax = min(valid_cum), max(valid_cum)
            cspan = max(1.0, cmax - cmin)
            cpath = QPainterPath()
            started = False
            active_pt_c: QPointF | None = None
            for i, cv in enumerate(self._foreign_cum):
                if cv is None:
                    continue
                yy = r_inst.bottom() - ((float(cv) - cmin) / cspan) * r_inst.height()
                if i == active:
                    active_pt_c = QPointF(xs[i], yy)
                if not started:
                    cpath.moveTo(xs[i], yy)
                    started = True
                else:
                    cpath.lineTo(xs[i], yy)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.accent), 1.8))
            painter.drawPath(cpath)
            if active_pt_c is not None:
                painter.setBrush(QColor(MIDNIGHT_ANALYST.accent))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(active_pt_c, 3.5, 3.5)
            painter.setPen(QColor(MIDNIGHT_ANALYST.accent))
            painter.drawText(QRectF(r_inst.right() + 4.0, r_inst.top() - 2.0, 58.0, 14.0), Qt.AlignmentFlag.AlignLeft, f"{cmax / 1e7:+.1f}萬")
            painter.drawText(QRectF(r_inst.right() + 4.0, r_inst.bottom() - 12.0, 58.0, 14.0), Qt.AlignmentFlag.AlignLeft, f"{cmin / 1e7:+.1f}萬")

        # 3. 融資餘額折線 + 區間均量水平基準虛線 + 右軸高低刻度
        cred_tag = "融資餘額\n(降級)" if self._credit_quality == "degraded" else "融資餘額"
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
        painter.drawText(QRectF(2.0, r_margin.top(), left - 8.0, 32.0), Qt.AlignmentFlag.AlignRight, cred_tag)
        valid_m = [float(v) for v in self._margin if v is not None]
        if valid_m:
            mmin, mmax = min(valid_m), max(valid_m)
            mavg = sum(valid_m) / len(valid_m)
            mspan = max(1.0, mmax - mmin)
            m_avg_y = r_margin.bottom() - ((mavg - mmin) / mspan) * r_margin.height()
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(r_margin.left(), m_avg_y), QPointF(r_margin.right(), m_avg_y))
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(QRectF(r_margin.right() + 4.0, r_margin.top() - 4.0, 58.0, 14.0), Qt.AlignmentFlag.AlignLeft, f"{mmax:,.0f}")
            painter.drawText(QRectF(r_margin.right() + 4.0, m_avg_y - 7.0, 58.0, 14.0), Qt.AlignmentFlag.AlignLeft, f"均 {mavg:,.0f}")
            painter.drawText(QRectF(r_margin.right() + 4.0, r_margin.bottom() - 10.0, 58.0, 14.0), Qt.AlignmentFlag.AlignLeft, f"{mmin:,.0f}")
            mpath = QPainterPath()
            started = False
            active_pt_m: QPointF | None = None
            for i, mv in enumerate(self._margin):
                if mv is None:
                    continue
                yy = r_margin.bottom() - ((float(mv) - mmin) / mspan) * r_margin.height()
                if i == active:
                    active_pt_m = QPointF(xs[i], yy)
                if not started:
                    mpath.moveTo(xs[i], yy)
                    started = True
                else:
                    mpath.lineTo(xs[i], yy)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#38bdf8"), 1.7))
            painter.drawPath(mpath)
            if active_pt_m is not None:
                painter.setBrush(QColor("#38bdf8"))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(active_pt_m, 3.5, 3.5)

        # 共用 X 軸日期刻度
        stride = max(1, n // 6)
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
        for i in range(0, n, stride):
            painter.drawText(QRectF(xs[i] - 24.0, r_margin.bottom() + 4.0, 48.0, 16.0), Qt.AlignmentFlag.AlignCenter, self._days[i][5:])
        if (n - 1) % stride != 0:
            painter.drawText(QRectF(xs[-1] - 24.0, r_margin.bottom() + 4.0, 48.0, 16.0), Qt.AlignmentFlag.AlignCenter, self._days[-1][5:])


class TdccShareholdingChartWidget(QWidget):
    """集保大戶 vs 散戶比例（近 N 週）局部聚焦雙軸＋單週增減柱＋滑鼠 hover 即時數值。"""

    def __init__(self, rows: Sequence[Mapping[str, object]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rows = tuple(rows)
        self._hover_idx: int | None = None
        self.setMinimumHeight(158)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)

    def _x_bounds(self) -> tuple[float, float]:
        return 48.0, max(90.0, float(self.width()) - 48.0)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._rows:
            return
        left, right = self._x_bounds()
        x = event.position().x()
        if left <= x <= right:
            idx = max(0, min(len(self._rows) - 1, int((x - left) / max(1.0, right - left) * len(self._rows))))
            if idx != self._hover_idx:
                self._hover_idx = idx
                self.update()
        elif self._hover_idx is not None:
            self._hover_idx = None
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover_idx is not None:
            self._hover_idx = None
            self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self._rows:
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "尚無集保週序列")
            return
        left, right = self._x_bounds()
        w = right - left
        n = len(self._rows)
        active = self._hover_idx if self._hover_idx is not None else n - 1
        slot_w = w / max(1, n)
        xs = [left + slot_w * (i + 0.5) for i in range(n)]

        large = [float((_to_decimal(r.get("large_holder_ratio_bp")) or Decimal("0")) / Decimal("100")) for r in self._rows]
        retail = [float((_to_decimal(r.get("retail_holder_ratio_bp")) or Decimal("0")) / Decimal("100")) for r in self._rows]

        # 頂部即時讀取列（hover 或最新一週）
        act_d = str(self._rows[active].get("decision_date") or "")
        dl_str = f"({large[active] - large[active - 1]:+.2f}pt)" if active > 0 else ""
        dr_str = f"({retail[active] - retail[active - 1]:+.2f}pt)" if active > 0 else ""
        painter.setFont(QFont("", 8))
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
        painter.drawText(
            QRectF(4.0, 1.0, float(self.width()) - 8.0, 16.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            f"{act_d}｜大戶 {large[active]:.2f}% {dl_str}｜散戶 {retail[active]:.2f}% {dr_str}",
        )

        usable_h = max(80.0, float(self.height()) - 40.0)
        r_large = QRectF(left, 20.0, w, usable_h * 0.52)
        r_retail = QRectF(left, r_large.bottom() + 10.0, w, usable_h * 0.40)

        # 垂直 crosshair
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(xs[active], r_large.top()), QPointF(xs[active], r_retail.bottom()))

        def _draw_focused_band(band: QRectF, vals: list[float], label_left: str, line_hex: str, with_delta_bars: bool) -> None:
            vmin = min(vals)
            vmax = max(vals)
            vavg = sum(vals) / len(vals)
            pad = max(0.05, (vmax - vmin) * 0.25)
            lo, hi = vmin - pad, vmax + pad
            span = max(0.1, hi - lo)
            avg_y = band.bottom() - ((vavg - lo) / span) * band.height()
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border_subtle), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(band.left(), avg_y), QPointF(band.right(), avg_y))

            painter.setPen(QColor(line_hex))
            painter.drawText(QRectF(2.0, band.top(), left - 6.0, 14.0), Qt.AlignmentFlag.AlignRight, label_left)
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(QRectF(band.right() + 4.0, band.top() - 3.0, 44.0, 13.0), Qt.AlignmentFlag.AlignLeft, f"{vmax:.2f}%")
            painter.drawText(QRectF(band.right() + 4.0, band.bottom() - 10.0, 44.0, 13.0), Qt.AlignmentFlag.AlignLeft, f"{vmin:.2f}%")

            if with_delta_bars and len(vals) >= 2:
                deltas = [0.0] + [vals[i] - vals[i - 1] for i in range(1, len(vals))]
                max_d = max(max(abs(d) for d in deltas), 0.02)
                bw = max(4.0, min(14.0, slot_w * 0.45))
                for i, d in enumerate(deltas):
                    if i == 0 or abs(d) < 1e-6:
                        continue
                    bh = (abs(d) / max_d) * (band.height() * 0.36)
                    bcol = QColor(MIDNIGHT_ANALYST.market_up if d > 0 else MIDNIGHT_ANALYST.market_down)
                    bcol.setAlpha(110)
                    if d > 0:
                        painter.fillRect(QRectF(xs[i] - bw / 2.0, avg_y - bh, bw, bh), bcol)
                    else:
                        painter.fillRect(QRectF(xs[i] - bw / 2.0, avg_y, bw, bh), bcol)

            path = QPainterPath()
            for i, v in enumerate(vals):
                yy = band.bottom() - ((v - lo) / span) * band.height()
                if i == 0:
                    path.moveTo(xs[i], yy)
                else:
                    path.lineTo(xs[i], yy)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(line_hex), 1.9))
            painter.drawPath(path)
            for i, v in enumerate(vals):
                yy = band.bottom() - ((v - lo) / span) * band.height()
                rad = 3.6 if i == active else 2.2
                painter.setBrush(QColor(line_hex))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(QPointF(xs[i], yy), rad, rad)

        _draw_focused_band(r_large, large, "大戶", MIDNIGHT_ANALYST.accent, True)
        _draw_focused_band(r_retail, retail, "散戶", "#f59e0b", False)

        painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
        first_d = str(self._rows[0].get("decision_date") or "")[5:]
        mid_d = str(self._rows[n // 2].get("decision_date") or "")[5:]
        last_d = str(self._rows[-1].get("decision_date") or "")[5:]
        painter.drawText(QRectF(left, r_retail.bottom() + 3.0, 44.0, 14.0), Qt.AlignmentFlag.AlignLeft, first_d)
        if n >= 5:
            painter.drawText(QRectF(xs[n // 2] - 22.0, r_retail.bottom() + 3.0, 44.0, 14.0), Qt.AlignmentFlag.AlignCenter, mid_d)
        painter.drawText(QRectF(right - 44.0, r_retail.bottom() + 3.0, 44.0, 14.0), Qt.AlignmentFlag.AlignRight, last_d)


def _tdcc_bucket_ratios(row: Mapping[str, object]) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    """從 shareholding_tiers JSON 抽取（千張大戶, 百張中實戶 11~14, 10 張以下散戶 1~5）百分比。"""
    raw_tiers = row.get("shareholding_tiers")
    if isinstance(raw_tiers, str) and raw_tiers.strip():
        try:
            tiers = json.loads(raw_tiers)
        except (ValueError, TypeError):
            tiers = None
    elif isinstance(raw_tiers, Sequence) and not isinstance(raw_tiers, (str, bytes)):
        tiers = raw_tiers
    else:
        tiers = None
    if isinstance(tiers, Sequence):
        by_tier: dict[int, Decimal] = {}
        for item in tiers:
            if not isinstance(item, Mapping):
                continue
            t = item.get("tier")
            bp = _to_decimal(item.get("holding_ratio_bp"))
            if isinstance(t, int) and bp is not None:
                by_tier[t] = bp
        if by_tier:
            large = by_tier.get(15)
            mid = sum((by_tier[k] for k in (11, 12, 13, 14) if k in by_tier), Decimal("0"))
            retail = sum((by_tier[k] for k in (1, 2, 3, 4, 5) if k in by_tier), Decimal("0"))
            return (
                large / Decimal("100") if large is not None else None,
                mid / Decimal("100") if any(k in by_tier for k in (11, 12, 13, 14)) else None,
                retail / Decimal("100") if any(k in by_tier for k in (1, 2, 3, 4, 5)) else None,
            )
    large_bp = _to_decimal(row.get("large_holder_ratio_bp"))
    retail_bp = _to_decimal(row.get("retail_holder_ratio_bp"))
    return (
        large_bp / Decimal("100") if large_bp is not None else None,
        None,
        retail_bp / Decimal("100") if retail_bp is not None else None,
    )


class TdccTierComparisonWidget(QWidget):
    """集保 15 級距結構對照條：千張大戶 vs 百張中實戶 vs 10 張以下散戶（含近 4 週變化）。"""

    def __init__(self, rows: Sequence[Mapping[str, object]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rows = tuple(rows)
        self.setMinimumHeight(158)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self._rows:
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "尚無集保級距資料")
            return
        cur = _tdcc_bucket_ratios(self._rows[-1])
        base_idx = max(0, len(self._rows) - 5)
        prev = _tdcc_bucket_ratios(self._rows[base_idx]) if len(self._rows) >= 2 else (None, None, None)
        cur_date = str(self._rows[-1].get("decision_date") or "")
        base_date = str(self._rows[base_idx].get("decision_date") or "")

        painter.setFont(QFont("", 8))
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
        hdr = f"最新 {cur_date}（對照 {base_date}）" if len(self._rows) >= 2 else f"最新 {cur_date}"
        painter.drawText(QRectF(4.0, 2.0, float(self.width()) - 8.0, 16.0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, hdr)

        specs = (
            ("千張大戶 (級距 15)", cur[0], prev[0], MIDNIGHT_ANALYST.accent),
            ("百張中實戶 (11~14)", cur[1], prev[1], "#a855f7"),
            ("10張以下散戶 (1~5)", cur[2], prev[2], "#f59e0b"),
        )
        bar_left = 118.0
        bar_w = max(44.0, float(self.width()) - bar_left - 114.0)
        y = 26.0
        row_h = 40.0
        for label, cval, pval, color_hex in specs:
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
            painter.drawText(QRectF(4.0, y, bar_left - 8.0, 22.0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)
            track = QRectF(bar_left, y + 5.0, bar_w, 12.0)
            painter.fillRect(track, QColor(MIDNIGHT_ANALYST.surface_1))
            if cval is not None:
                fill_w = max(2.0, min(100.0, float(cval)) / 100.0 * bar_w)
                painter.fillRect(QRectF(bar_left, y + 5.0, fill_w, 12.0), QColor(color_hex))
                delta_s = ""
                if pval is not None:
                    diff = cval - pval
                    delta_s = f" ({diff:+.2f}pt)"
                val_txt = f"{cval:.2f}%{delta_s}"
            else:
                val_txt = "未知"
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
            painter.drawText(QRectF(bar_left + bar_w + 6.0, y, 108.0, 22.0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, val_txt)
            y += row_h


class FlowsDeepDashboardWidget(QWidget):
    """④ 籌碼與事件新版儀表板：4 張 KPI 卡 + 共用時間軸三列圖 + 集保／分點 + 中文事件時間軸。"""

    def __init__(
        self,
        *,
        price_points: Sequence[Any],
        inst_history: Sequence[Mapping[str, object]],
        credit_history: Sequence[Mapping[str, object]],
        shareholding_history: Sequence[Mapping[str, object]],
        broker_summary: Sequence[Mapping[str, object]] = (),
        flows: Sequence[Any],
        events: Sequence[Any],
        opener: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        # 頂部 4 張 KPI 卡
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(8)

        # KPI 1: 外資近 5 / 近 20 日
        c1 = _card_frame("flowsKpiForeign", self)
        l1 = QVBoxLayout(c1)
        l1.setContentsMargins(10, 8, 10, 8)
        l1.setSpacing(3)
        f_vals = [_to_decimal(r.get("foreign_investor_net")) for r in inst_history]
        f_valid = [v for v in f_vals if v is not None]
        f5 = sum(f_valid[-5:], Decimal("0")) if f_valid else None
        f20 = sum(f_valid[-20:], Decimal("0")) if f_valid else None
        l1.addWidget(_muted(f"外資 近 {min(5, len(f_valid))} 日／近 {min(20, len(f_valid))} 日", c1))
        v1 = QLabel(
            f"<span style='color:{_dir_color(f5)};'>{_fmt_shares_to_lots(f5)}</span>"
            f" / <span style='color:{_dir_color(f20)};'>{_fmt_shares_to_lots(f20)}</span>",
            c1,
        )
        v1.setTextFormat(Qt.TextFormat.RichText)
        v1.setStyleSheet("font-size: 12pt; font-weight: 700; border: none;")
        l1.addWidget(v1)
        kpi_row.addWidget(c1, 1)

        # KPI 2: 投信連買／連賣天數
        c2 = _card_frame("flowsKpiTrust", self)
        l2 = QVBoxLayout(c2)
        l2.setContentsMargins(10, 8, 10, 8)
        l2.setSpacing(3)
        l2.addWidget(_muted("投信近期動向", c2))
        t_valid = [v for v in (_to_decimal(r.get("investment_trust_net")) for r in inst_history) if v is not None]
        if t_valid:
            streak_dir = 1 if t_valid[-1] > 0 else (-1 if t_valid[-1] < 0 else 0)
            streak_days = 0
            streak_sum = Decimal("0")
            if streak_dir != 0:
                for tv in reversed(t_valid):
                    if (tv > 0 and streak_dir > 0) or (tv < 0 and streak_dir < 0):
                        streak_days += 1
                        streak_sum += tv
                    else:
                        break
            label_t = (
                f"連{'買' if streak_dir > 0 else '賣'} {streak_days} 日 {_fmt_shares_to_lots(streak_sum)}"
                if streak_days > 0
                else "最新一日持平（0 張）"
            )
            v2 = QLabel(label_t, c2)
            v2.setStyleSheet(f"color: {_dir_color(streak_sum)}; font-size: 12pt; font-weight: 700; border: none;")
        else:
            v2 = QLabel("未提供", c2)
            v2.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 12pt; font-weight: 700; border: none;")
        l2.addWidget(v2)
        kpi_row.addWidget(c2, 1)

        # KPI 3: 融資／融券與券資比
        c3 = _card_frame("flowsKpiMargin", self)
        l3 = QVBoxLayout(c3)
        l3.setContentsMargins(10, 8, 10, 8)
        l3.setSpacing(3)
        m_valid = [v for v in (_to_decimal(r.get("margin_balance")) for r in credit_history) if v is not None]
        s_valid = [v for v in (_to_decimal(r.get("short_balance")) for r in credit_history) if v is not None]
        l3.addWidget(_muted("融資 5 日變化／券資比", c3))
        if len(m_valid) >= 2:
            base_idx = max(0, len(m_valid) - 6)
            delta_m = m_valid[-1] - m_valid[base_idx]
            sign = "+" if delta_m > 0 else ""
            v3 = QLabel(f"{sign}{delta_m:,.0f} 張", c3)
            v3.setStyleSheet(f"color: {_dir_color(delta_m)}; font-size: 12pt; font-weight: 700; border: none;")
            l3.addWidget(v3)
            short_txt = f"{s_valid[-1]:,.0f} 張" if s_valid else "未知"
            ratio_txt = (
                f"{(s_valid[-1] / m_valid[-1] * Decimal('100')):.2f}%"
                if (s_valid and m_valid[-1] > 0)
                else "未知"
            )
            l3.addWidget(_muted(f"融資 {m_valid[-1]:,.0f}｜融券 {short_txt}（券資比 {ratio_txt}）", c3, 10))
        else:
            v3 = QLabel("未提供", c3)
            v3.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 12pt; font-weight: 700; border: none;")
            l3.addWidget(v3)
        kpi_row.addWidget(c3, 1)

        # KPI 4: 大戶持股比（週）
        c4 = _card_frame("flowsKpiTdcc", self)
        l4 = QVBoxLayout(c4)
        l4.setContentsMargins(10, 8, 10, 8)
        l4.setSpacing(3)
        l4.addWidget(_muted("大戶持股比（週）", c4))
        if shareholding_history:
            latest_bp = _to_decimal(shareholding_history[-1].get("large_holder_ratio_bp"))
            prev_bp = _to_decimal(shareholding_history[-2].get("large_holder_ratio_bp")) if len(shareholding_history) >= 2 else None
            if latest_bp is not None:
                pct_val = latest_bp / Decimal("100")
                delta_str = ""
                if prev_bp is not None:
                    diff = (latest_bp - prev_bp) / Decimal("100")
                    arrow = "▲" if diff > 0 else ("▼" if diff < 0 else "—")
                    delta_str = f" <span style='color:{_dir_color(diff)}; font-size:10pt;'>{arrow}{diff:+.2f}pt</span>"
                v4 = QLabel(f"{pct_val:.2f}%{delta_str}", c4)
                v4.setTextFormat(Qt.TextFormat.RichText)
                v4.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 12pt; font-weight: 700; border: none;")
                l4.addWidget(v4)
                l4.addWidget(_muted(f"資料日：{shareholding_history[-1].get('decision_date', '未知')}", c4, 10))
            else:
                l4.addWidget(_muted("未知", c4))
        else:
            l4.addWidget(_muted("未提供", c4))
        kpi_row.addWidget(c4, 1)
        root.addLayout(kpi_row)

        # 中段：左 65% 三列共用時間軸圖 + 右 35% 集保雙線圖 & 主力分點前 5
        mid = QHBoxLayout()
        mid.setSpacing(8)

        sync_card = _card_frame("flowsSyncChartCard", self)
        sync_layout = QVBoxLayout(sync_card)
        sync_layout.setContentsMargins(10, 8, 10, 8)
        sync_layout.setSpacing(4)
        sync_hdr = QHBoxLayout()
        sync_title = QLabel(f"籌碼共用時間軸（近 {len(inst_history)} 個交易日）", sync_card)
        sync_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 700; border: none;")
        sync_hdr.addWidget(sync_title)
        sync_hdr.addStretch(1)
        legend = QLabel(
            "<span style='color:#ef4444;'>■ 外資買</span> "
            "<span style='color:#f97316;'>■ 投信買</span> "
            "<span style='color:#22c55e;'>■ 賣超</span> "
            f"<span style='color:{MIDNIGHT_ANALYST.accent};'>━ 外資累計</span>",
            sync_card,
        )
        legend.setTextFormat(Qt.TextFormat.RichText)
        legend.setStyleSheet("font-size: 10px; border: none;")
        sync_hdr.addWidget(legend)
        sync_layout.addLayout(sync_hdr)
        sync_layout.addWidget(
            SynchronizedFlowsChartWidget(
                price_points=price_points,
                inst_rows=inst_history,
                credit_rows=credit_history,
                parent=sync_card,
            )
        )
        mid.addWidget(sync_card, 13)

        right_col = QVBoxLayout()
        right_col.setSpacing(8)

        tdcc_card = _card_frame("flowsTdccCard", self)
        tdcc_layout = QVBoxLayout(tdcc_card)
        tdcc_layout.setContentsMargins(10, 8, 10, 8)
        tdcc_layout.setSpacing(4)
        tdcc_hdr_row = QHBoxLayout()
        tdcc_hdr = QLabel(
            f"集保大戶 vs 散戶（近 {len(shareholding_history)} 週）",
            tdcc_card,
        )
        tdcc_hdr.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10pt; font-weight: 700; border: none;")
        tdcc_hdr_row.addWidget(tdcc_hdr)
        tdcc_hdr_row.addStretch(1)
        tdcc_mode_btn = QPushButton("級距對照", tdcc_card)
        tdcc_mode_btn.setObjectName("flowsTdccModeToggle")
        tdcc_mode_btn.setFixedHeight(22)
        tdcc_mode_btn.setCheckable(True)
        tdcc_hdr_row.addWidget(tdcc_mode_btn)
        tdcc_layout.addLayout(tdcc_hdr_row)

        tdcc_trend_widget = TdccShareholdingChartWidget(shareholding_history, tdcc_card)
        tdcc_tier_widget = TdccTierComparisonWidget(shareholding_history, tdcc_card)
        tdcc_tier_widget.hide()
        tdcc_layout.addWidget(tdcc_trend_widget)
        tdcc_layout.addWidget(tdcc_tier_widget)

        def _toggle_tdcc_mode(show_tiers: bool) -> None:
            tdcc_trend_widget.setVisible(not show_tiers)
            tdcc_tier_widget.setVisible(show_tiers)
            tdcc_mode_btn.setText("趨勢線" if show_tiers else "級距對照")
            tdcc_hdr.setText(
                "集保 15 級距結構對照"
                if show_tiers
                else f"集保大戶 vs 散戶（近 {len(shareholding_history)} 週）"
            )

        tdcc_mode_btn.toggled.connect(_toggle_tdcc_mode)
        right_col.addWidget(tdcc_card)

        broker_card = _card_frame("flowsBrokerTopCard", self)
        broker_layout = QVBoxLayout(broker_card)
        broker_layout.setContentsMargins(10, 8, 10, 8)
        broker_layout.setSpacing(4)
        b_hdr = QHBoxLayout()
        scope_label = "近 20 日累計" if broker_summary else f"已載入 {len(flows)} 筆"
        b_title = QLabel(f"主力分點（{scope_label}）", broker_card)
        b_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10pt; font-weight: 700; border: none;")
        b_hdr.addWidget(b_title)
        b_hdr.addStretch(1)
        detail_btn = QPushButton("看原表", broker_card)
        detail_btn.setFixedHeight(22)
        detail_btn.clicked.connect(opener)
        b_hdr.addWidget(detail_btn)
        broker_layout.addLayout(b_hdr)

        by_branch: dict[str, int] = defaultdict(int)
        total_buy_vol = 0
        if broker_summary:
            for row in broker_summary:
                name = str(row.get("branch_name") or "").strip()
                net_v = row.get("net_shares")
                buy_v = row.get("buy_shares")
                if name and isinstance(net_v, (int, Decimal)):
                    by_branch[name] += int(net_v)
                if isinstance(buy_v, (int, Decimal)):
                    total_buy_vol += max(0, int(buy_v))
        else:
            for fl in flows:
                name = str(getattr(fl, "branch_name", "") or "").strip()
                net = getattr(fl, "net_shares", None)
                buy_s = getattr(fl, "buy_shares", None)
                if name and isinstance(net, int):
                    by_branch[name] += net
                if isinstance(buy_s, int):
                    total_buy_vol += max(0, buy_s)

        buy_brokers = sum(1 for v in by_branch.values() if v > 0)
        sell_brokers = sum(1 for v in by_branch.values() if v < 0)
        broker_diff = buy_brokers - sell_brokers
        buys = sorted(((k, v) for k, v in by_branch.items() if v > 0), key=lambda kv: kv[1], reverse=True)[:5]
        sells = sorted(((k, v) for k, v in by_branch.items() if v < 0), key=lambda kv: kv[1])[:5]
        top5_buy_sum = sum(v for _k, v in buys)
        top5_sell_abs = sum(abs(v) for _k, v in sells)
        conc_txt = (
            f"｜前 5 買超佔總買 {top5_buy_sum / total_buy_vol * 100:.1f}%"
            if total_buy_vol > 0 and buys
            else ""
        )
        diff_color = MIDNIGHT_ANALYST.market_up if broker_diff < 0 else (
            MIDNIGHT_ANALYST.market_down if broker_diff > 0 else MIDNIGHT_ANALYST.text_muted
        )
        diff_hint = "偏集中" if broker_diff < 0 else ("偏分散" if broker_diff > 0 else "持平")
        conc_lbl = QLabel(
            f"買 {buy_brokers} 家 vs 賣 {sell_brokers} 家｜家數差 "
            f"<span style='color:{diff_color}; font-weight:700;'>{broker_diff:+d}（{diff_hint}）</span>{conc_txt}",
            broker_card,
        )
        conc_lbl.setTextFormat(Qt.TextFormat.RichText)
        conc_lbl.setWordWrap(True)
        conc_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 10px; border: none;")
        broker_layout.addWidget(conc_lbl)

        b_grid = QGridLayout()
        b_grid.setContentsMargins(0, 2, 0, 0)
        b_grid.setHorizontalSpacing(10)
        b_grid.setVerticalSpacing(2)
        b_grid.addWidget(_muted("買超前 5（張）", broker_card, 10), 0, 0, 1, 2)
        b_grid.addWidget(_muted("賣超前 5（張）", broker_card, 10), 0, 2, 1, 2)
        for row_i in range(5):
            if row_i < len(buys):
                bn, bsh = buys[row_i]
                b_grid.addWidget(QLabel(bn[:8], broker_card), row_i + 1, 0)
                val_b = QLabel(f"+{bsh // 1000:,}", broker_card)
                val_b.setAlignment(Qt.AlignmentFlag.AlignRight)
                val_b.setStyleSheet(f"color: {MIDNIGHT_ANALYST.market_up}; font-weight: 700; border: none;")
                b_grid.addWidget(val_b, row_i + 1, 1)
            if row_i < len(sells):
                sn, ssh = sells[row_i]
                b_grid.addWidget(QLabel(sn[:8], broker_card), row_i + 1, 2)
                val_s = QLabel(f"{ssh // 1000:,}", broker_card)
                val_s.setAlignment(Qt.AlignmentFlag.AlignRight)
                val_s.setStyleSheet(f"color: {MIDNIGHT_ANALYST.market_down}; font-weight: 700; border: none;")
                b_grid.addWidget(val_s, row_i + 1, 3)
        broker_layout.addLayout(b_grid)
        right_col.addWidget(broker_card)
        mid.addLayout(right_col, 7)
        root.addLayout(mid)

        # 底部：中文事件時間軸
        ev_card = _card_frame("flowsEventTimelineCard", self)
        ev_layout = QVBoxLayout(ev_card)
        ev_layout.setContentsMargins(10, 8, 10, 8)
        ev_layout.setSpacing(6)
        ev_title = QLabel(f"事件時間軸（最近 {min(6, len(events))} 筆，原始代碼見提示）", ev_card)
        ev_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10pt; font-weight: 700; border: none;")
        ev_layout.addWidget(ev_title)
        if events:
            tl_row = QHBoxLayout()
            tl_row.setSpacing(10)
            for ev in events[:6]:
                raw_type = str(getattr(ev, "event_type", "") or "").strip()
                cn_label = _EVENT_TYPE_LABELS.get(raw_type, raw_type or "事件")
                ev_date = str(getattr(ev, "event_date", "") or getattr(ev, "decision_date", "") or "日期未標")
                chip = QLabel(f"● {cn_label}\n{ev_date}", ev_card)
                chip.setToolTip(f"事件代碼：{raw_type}\n日期：{ev_date}")
                chip.setStyleSheet(
                    f"background-color: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_primary};"
                    f" border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 6px; padding: 4px 8px; font-size: 10px;"
                )
                tl_row.addWidget(chip)
            tl_row.addStretch(1)
            ev_layout.addLayout(tl_row)
        else:
            ev_layout.addWidget(_muted("目前沒有此股的事件證據紀錄。", ev_card, 11))
        root.addWidget(ev_card)
