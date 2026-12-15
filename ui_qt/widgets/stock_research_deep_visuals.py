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
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFrame,
    QBoxLayout, QGridLayout,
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
    verified: bool = True
    source_unit_key: str = ""
    ytd_yoy_pct: Decimal | None = None


@dataclass(frozen=True)
class ValuationBandPoint:
    as_of_date: str
    metric_name: str
    value: Decimal
    source_id: str = ""
    verified: bool = True
    source_unit_key: str = ""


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
            item.quality == "degraded" and clocks and item.source_version
            and (
                (item.value_text and item.source_id in {"official.current_valuation.twse", "official.current_valuation.tpex"})
                or (item.source_id == "sqlite.fundamental_current_observations" and getattr(item, "kind", "") == "valuation_metric")
            )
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
    verified: bool = True
    source_unit_key: str = ""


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
    include_unverified: bool = False,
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
    selected_periods = [key for key in sorted(by_period) if key not in ambiguous]
    if not include_unverified:
        selected_periods = selected_periods[-36:]
    for period in selected_periods:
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
            verified=True,
            source_unit_key=f"{point.source_id}|{point.unit}",
        ))
    if include_unverified and sql_monthly_rows:
        # 雙層口徑拼接：已核實期別維持 verified=True，更早未被覆蓋的期別以未核實原值（verified=False）拼接
        verified_periods = {p.period: p for p in points}
        grouped: dict[tuple[str, str], dict[str, tuple[Decimal, str, str, str]]] = defaultdict(dict)
        for row in sql_monthly_rows:
            period = str(row.get("period") or "").strip()
            if _prev_month_key(period) is None:
                continue
            avail = str(row.get("available_date") or "").strip()
            if cutoff is not None and avail:
                try:
                    if date.fromisoformat(avail[:10]) > cutoff:
                        continue
                except ValueError:
                    pass
            val = _to_decimal(row.get("revenue"))
            if val is None or val < 0:
                continue
            src = str(row.get("source") or "sqlite.fundamental_monthly_revenues").strip()
            unit_raw = str(row.get("unit") or "千元").strip()
            scale = Decimal("1000") if unit_raw in {"千元", "新台幣千元"} else Decimal("1")
            grouped[(src, unit_raw)][period] = (
                val * scale,
                str(row.get("announced_date") or ""),
                str(row.get("source_version") or ""),
                str(row.get("quality") or "unverified"),
            )
        if grouped:
            dom_key = max(grouped, key=lambda k: len(grouped[k]))
            dom_map = grouped[dom_key]
            src_id, unit_raw = dom_key
            su_key = f"{src_id}|{unit_raw}"
            merged: list[MonthlyRevenuePoint] = list(points)
            for period in sorted(dom_map):
                if period in verified_periods:
                    continue
                val, ann, ver, qual = dom_map[period]
                prev_p = _prev_month_key(period)
                yoy_p = _prior_year_month_key(period)
                mom = ((val - dom_map[prev_p][0]) / abs(dom_map[prev_p][0]) * Decimal("100")) if (prev_p in dom_map and dom_map[prev_p][0] > 0) else None
                yoy = ((val - dom_map[yoy_p][0]) / abs(dom_map[yoy_p][0]) * Decimal("100")) if (yoy_p in dom_map and dom_map[yoy_p][0] > 0) else None
                yr, mo = period[:4], int(period[5:])
                cur_ytd = [dom_map[f"{yr}-{m:02d}"][0] for m in range(1, mo + 1) if f"{yr}-{m:02d}" in dom_map]
                prev_yr = str(int(yr) - 1).zfill(4)
                prv_ytd = [dom_map[f"{prev_yr}-{m:02d}"][0] for m in range(1, mo + 1) if f"{prev_yr}-{m:02d}" in dom_map]
                ytd_yoy = None
                if len(cur_ytd) == mo and len(prv_ytd) == mo:
                    prv_sum = sum(prv_ytd, Decimal("0"))
                    if prv_sum > 0:
                        ytd_yoy = (sum(cur_ytd, Decimal("0")) - prv_sum) / prv_sum * Decimal("100")
                merged.append(MonthlyRevenuePoint(
                    period, val, "TWD", ann, src_id, mom, yoy,
                    ver, qual, "monthly_flow", False,
                    verified=False, source_unit_key=su_key, ytd_yoy_pct=ytd_yoy,
                ))
            merged.sort(key=lambda pt: pt.period)
            sources = {p.source_id for p in merged if p.source_id}
            return tuple(merged), next(iter(sources)) if len(sources) == 1 else ""
    sources = {p.source_id for p in points if p.source_id}
    return tuple(points), next(iter(sources)) if len(sources) == 1 else ""

def extract_profitability_series(
    fundamentals: Sequence[Any],
    sql_statement_rows: Sequence[Mapping[str, object]] = (),
    *, as_of: str = "",
    include_unverified: bool = False,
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

    out: list[ProfitabilityPoint] = []
    verified_ytd_raw_by_period: dict[str, dict[str, Decimal]] = {}
    verified_ytd_source_by_period: dict[str, tuple[str, str]] = {}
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
        if identity[2] == "year_to_date_cumulative":
            verified_ytd_raw_by_period[p] = dict(vals)
            verified_ytd_source_by_period[p] = (identity[0], identity[1])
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

    if include_unverified:
        verified_keys = {(pt.period, pt.period_basis) for pt in out}
        verified_ytd_by_period = {pt.period: pt for pt in out if pt.period_basis == "year_to_date_cumulative"}
        derived_from_verified: list[ProfitabilityPoint] = []
        seen_unv: set[tuple[str, str]] = set()
        # 僅在同來源且同可比版本家族有多期連續年初累計（YTD）季報（例如 MOPS HTML v3 的 2024-Q1..2026-Q3）時，
        # 才於趨勢模式補算推算單季，避免跨不相容版本相減或用單一 Q1 遮蔽最新 YTD 季度。
        comparable_ytd_periods: set[str] = set()
        for p, (src_id, src_ver) in verified_ytd_source_by_period.items():
            if p[4:6] != "-Q":
                continue
            q_num = int(p[6])
            if q_num > 1:
                prev_q = f"{p[:4]}-Q{q_num - 1}"
                prev_src = verified_ytd_source_by_period.get(prev_q)
                if prev_src is not None and (
                    src_id == prev_src[0]
                    and _comparable_statement_version(src_ver) == _comparable_statement_version(prev_src[1])
                ):
                    comparable_ytd_periods.add(p)
                    comparable_ytd_periods.add(prev_q)
        for p in sorted(
            comparable_ytd_periods,
            key=lambda k: (int(k[:4]), int(k[6]) * (3 if k[5] == "Q" else 6)),
        ):
            if p[4:6] != "-Q" or (p, "quarterly") in verified_keys:
                continue
            q_num = int(p[6])
            cur_vals = verified_ytd_raw_by_period[p]
            src_id, src_ver = verified_ytd_source_by_period[p]
            if q_num == 1:
                eff_vals = dict(cur_vals)
            else:
                prev_q = f"{p[:4]}-Q{q_num - 1}"
                prev_vals = verified_ytd_raw_by_period.get(prev_q)
                prev_src = verified_ytd_source_by_period.get(prev_q)
                if (
                    prev_vals is None
                    or prev_src is None
                    or src_id != prev_src[0]
                    or _comparable_statement_version(src_ver) != _comparable_statement_version(prev_src[1])
                ):
                    continue
                eff_vals = {
                    k: cur_vals[k] - prev_vals[k]
                    for k in cur_vals
                    if k in prev_vals
                }
            rev = eff_vals.get("rev")
            if rev is not None and rev > 0:
                gm = (eff_vals["gp"] / rev * Decimal("100")) if "gp" in eff_vals else None
                om = (eff_vals["op"] / rev * Decimal("100")) if "op" in eff_vals else None
                nm = (eff_vals["net"] / rev * Decimal("100")) if "net" in eff_vals else None
            else:
                gm = om = nm = None
            eps = eff_vals.get("eps")
            if any(x is not None for x in (gm, om, nm, eps)):
                seen_unv.add((p, "quarterly"))
                derived_from_verified.append(
                    ProfitabilityPoint(
                        period=p,
                        basis_label="推算單季",
                        gross_margin=gm, operating_margin=om, net_margin=nm, eps=eps,
                        source_id=src_id, source_version=src_ver, period_basis="quarterly",
                        verified=False, source_unit_key=f"{src_id}|derived_q",
                    )
                )
        out.extend(derived_from_verified)

    if include_unverified and sql_statement_rows:
        verified_keys = {(pt.period, pt.period_basis) for pt in out}
        verified_ytd_by_period = {pt.period: pt for pt in out if pt.period_basis == "year_to_date_cumulative"}
        unv_by_group: dict[tuple[str, str, str], dict[str, Decimal]] = defaultdict(dict)
        for row in sql_statement_rows:
            p = str(row.get("period") or "").strip()
            name = str(row.get("item_name") or "").strip()
            is_ytd, key = _classify(name)
            if key is None or len(p) != 7 or not p[:4].isdigit() or p[4] != "-" or p[5:] not in {"Q1", "Q2", "Q3", "Q4", "H1", "H2"}:
                continue
            avail = str(row.get("available_date") or "").strip()
            if avail:
                try:
                    if date.fromisoformat(avail[:10]) > cutoff:
                        continue
                except ValueError:
                    pass
            val = _to_decimal(row.get("value"))
            if val is None:
                continue
            src = str(row.get("source") or "sqlite.fundamental_statement_items").strip()
            unit = str(row.get("unit") or ("元/股" if key == "eps" else "千元")).strip()
            if key == "eps":
                if unit in {"千元", "新台幣千元", "百萬元", "百萬"}:
                    continue
                item_code = str(row.get("item_code") or "").strip()
                item_name_clean = str(row.get("item_name") or "").strip()
                if (
                    src == "financial_data.income_statement_csv"
                    and (item_code in {"9750", "9850"} or item_name_clean == "基本每股盈餘")
                    and abs(val) > Decimal("200")
                    and val == val.to_integral_value()
                ):
                    val = val / Decimal("100")
                elif abs(val) > Decimal("200"):
                    continue
            basis = "year_to_date_cumulative" if is_ytd else "quarterly"
            norm = val * Decimal("1000") if (key != "eps" and unit in {"千元", "新台幣千元"}) else val
            unv_by_group[(p, basis, src)][key] = norm

        if unv_by_group:
            src_counts: dict[str, int] = defaultdict(int)
            for _p, _b, s in unv_by_group:
                src_counts[s] += 1
            all_unv_sources = sorted(src_counts, key=lambda k: src_counts[k], reverse=True)
            unv_out: list[ProfitabilityPoint] = []
            for s in all_unv_sources:
                for (p, basis, src_k) in sorted(
                    (k for k in unv_by_group if k[2] == s),
                    key=lambda k: (int(k[0][:4]), int(k[0][6]) * (3 if k[0][5] == "Q" else 6), k[1]),
                ):
                    vals = unv_by_group[(p, basis, src_k)]
                    eff_basis = basis
                    eff_label = "年初累計" if basis == "year_to_date_cumulative" else "歷季財報"
                    eff_vals = dict(vals)
                    if basis == "year_to_date_cumulative" and p[4:6] == "-Q":
                        q_num = int(p[6])
                        if q_num == 1:
                            eff_basis = "quarterly"
                            eff_label = "推算單季"
                        else:
                            prev_q = f"{p[:4]}-Q{q_num - 1}"
                            prev_vals = unv_by_group.get((prev_q, "year_to_date_cumulative", src_k))
                            if prev_vals is not None:
                                eff_basis = "quarterly"
                                eff_label = "推算單季"
                                eff_vals = {
                                    k: (v - prev_vals[k] if k in prev_vals else v)
                                    for k, v in vals.items()
                                    if k in prev_vals
                                }
                            elif prev_q in verified_ytd_raw_by_period:
                                prev_raw = verified_ytd_raw_by_period[prev_q]
                                eff_basis = "quarterly"
                                eff_label = "推算單季"
                                eff_vals = {
                                    k: vals[k] - prev_raw[k]
                                    for k in vals
                                    if k in prev_raw
                                }
                            elif prev_q in verified_ytd_by_period and verified_ytd_by_period[prev_q].eps is not None and "eps" in vals:
                                prev_eps = verified_ytd_by_period[prev_q].eps
                                assert prev_eps is not None
                                eff_basis = "quarterly"
                                eff_label = "推算單季"
                                eff_vals = {"eps": vals["eps"] - prev_eps}
                    if (p, eff_basis) in verified_keys or (p, eff_basis) in seen_unv:
                        continue
                    rev = eff_vals.get("rev")
                    if rev is not None and rev > 0:
                        gm = (eff_vals["gp"] / rev * Decimal("100")) if "gp" in eff_vals else None
                        om = (eff_vals["op"] / rev * Decimal("100")) if "op" in eff_vals else None
                        nm = (eff_vals["net"] / rev * Decimal("100")) if "net" in eff_vals else None
                    else:
                        gm = om = nm = None
                    eps = eff_vals.get("eps")
                    if any(x is not None for x in (gm, om, nm, eps)):
                        seen_unv.add((p, eff_basis))
                        unv_out.append(
                            ProfitabilityPoint(
                                period=p,
                                basis_label=eff_label,
                                gross_margin=gm, operating_margin=om, net_margin=nm, eps=eps,
                                source_id=src_k, period_basis=eff_basis,
                                verified=False, source_unit_key=f"{src_k}|normalized",
                            )
                        )
            out.extend(unv_out)
    if include_unverified:
        out.sort(key=lambda pt: (int(pt.period[:4]), int(pt.period[6]) * (3 if pt.period[5] == "Q" else 6), pt.period_basis))
    return tuple(out)


class _StaticPixmapCacheMixin:
    """快取靜態圖層 QPixmap；mouseMoveEvent 僅重繪游標與即時讀數。"""

    def _init_static_cache(self) -> None:
        self._static_pixmap: QPixmap | None = None
        self._static_cache_key: tuple[object, ...] | None = None
        self._cache_generation: int = 0

    def _cache_version_key(self) -> tuple[object, ...]:
        return (self._cache_generation,)

    def _invalidate_static_cache(self) -> None:
        self._cache_generation += 1
        self._static_pixmap = None
        self._static_cache_key = None

    def clear_render_cache(self) -> None:
        self._invalidate_static_cache()

    def closeEvent(self, event: Any) -> None:  # noqa: N802
        self.clear_render_cache()
        super().closeEvent(event)  # type: ignore[misc]

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        self._invalidate_static_cache()
        super().resizeEvent(event)  # type: ignore[misc]

    def _paint_cached(
        self,
        paint_static: Callable[[QPainter], None],
        paint_overlay: Callable[[QPainter], None] | None = None,
    ) -> None:
        w = max(1, self.width())  # type: ignore[attr-defined]
        h = max(1, self.height())  # type: ignore[attr-defined]
        dpr = max(1.0, float(self.devicePixelRatioF() or 1.0))  # type: ignore[attr-defined]
        key = (self._cache_version_key(), w, h, dpr)
        if self._static_pixmap is None or self._static_cache_key != key:
            pm = QPixmap(max(1, round(w * dpr)), max(1, round(h * dpr)))
            pm.setDevicePixelRatio(dpr)
            pm.fill(Qt.GlobalColor.transparent)
            sp = QPainter(pm)
            try:
                sp.setRenderHint(QPainter.RenderHint.Antialiasing)
                paint_static(sp)
            finally:
                if sp.isActive():
                    sp.end()
            self._static_pixmap = pm
            self._static_cache_key = key

        painter = QPainter(self)  # type: ignore[arg-type]
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.drawPixmap(0, 0, self._static_pixmap)
            if paint_overlay is not None:
                paint_overlay(painter)
        finally:
            if painter.isActive():
                painter.end()


class MonthlyRevenueDualChartWidget(_StaticPixmapCacheMixin, QWidget):
    """月營收柱狀圖＋同源年增率折線（滑鼠 hover 顯示精確數值，不彈懸浮視窗）。"""

    def __init__(self, points: Sequence[MonthlyRevenuePoint], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._init_static_cache()
        self._points = tuple(points)
        self._hover_idx: int | None = None
        if self._points:
            self.setMinimumHeight(210)
            self.setMaximumHeight(16777215)
        else:
            self.setMinimumHeight(48)
            self.setMaximumHeight(56)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)

    def _cache_version_key(self) -> tuple[object, ...]:
        return (
            self._cache_generation,
            len(self._points),
            self._points[0].period if self._points else "",
            self._points[-1].period if self._points else "",
        )

    def set_points(self, points: Sequence[MonthlyRevenuePoint]) -> None:
        self._points = tuple(points)
        self._hover_idx = None
        if self._points:
            self.setMinimumHeight(210)
            self.setMaximumHeight(16777215)
        else:
            self.setMinimumHeight(48)
            self.setMaximumHeight(56)
        self._invalidate_static_cache()
        self.update()

    def _chart_rect(self) -> QRectF:
        return QRectF(76.0, 26.0, max(60.0, self.width() - 134.0), max(80.0, self.height() - 52.0))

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
        if not self._points:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "尚無可繪圖的月營收序列")
            return
        chart_values = _revenue_chart_values(self._points)
        if chart_values is None:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "數值超出圖表可顯示範圍，請查閱原表")
            return
        self._paint_cached(self._paint_static, self._paint_overlay)

    def _paint_overlay(self, painter: QPainter) -> None:
        rect = self._chart_rect()
        n = len(self._points)
        active_idx = self._hover_idx if self._hover_idx is not None else n - 1
        ap = self._points[active_idx]
        readout = (
            f"{ap.period}｜營收 {_fmt_twd_compact(ap.value, ap.unit)}"
            f"｜月增 {_fmt_pct(ap.mom_pct)}｜年增 {_fmt_pct(ap.yoy_pct)}"
            + (f"｜公告 {ap.announced_date}" if ap.announced_date else "")
        )
        painter.setFont(QFont("", 9))
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
        painter.drawText(
            QRectF(rect.left(), 2.0, rect.width() + 45.0, 20.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            readout,
        )
        if self._hover_idx is not None:
            slot_w = rect.width() / max(1, n)
            cx = rect.left() + slot_w * (self._hover_idx + 0.5)
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(cx, rect.top()), QPointF(cx, rect.bottom()))

    def _paint_static(self, painter: QPainter) -> None:
        chart_values = _revenue_chart_values(self._points)
        if chart_values is None:
            return
        amounts, yoy_values, yoy_bounds = chart_values
        rect = self._chart_rect()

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

        # 柱狀圖（已核實：實心；未核實：半透明空心邊框）
        n = len(self._points)
        slot_w = rect.width() / max(1, n)
        bar_w = max(3.0, min(36.0, slot_w * 0.58))
        centers: list[float] = []
        has_unverified = any(not p.verified for p in self._points)
        for idx, pt in enumerate(self._points):
            cx = rect.left() + slot_w * (idx + 0.5)
            centers.append(cx)
            bh = (amounts[idx] / max_val) * rect.height()
            bar_rect = QRectF(cx - bar_w / 2.0, rect.bottom() - bh, bar_w, bh)
            base_color = QColor(MIDNIGHT_ANALYST.accent)
            if pt.verified:
                painter.fillRect(bar_rect, base_color)
            else:
                fill = QColor(base_color)
                fill.setAlpha(48)
                painter.fillRect(bar_rect, fill)
                painter.setPen(QPen(base_color, 1.2, Qt.PenStyle.DashLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(bar_rect)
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
            # 0% 零軸基準線
            if yoy_min <= 0.0 <= yoy_max:
                y_zero = rect.bottom() - ((0.0 - yoy_min) / span) * rect.height()
                painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1.0, Qt.PenStyle.DashLine))
                painter.drawLine(QPointF(rect.left(), y_zero), QPointF(rect.right(), y_zero))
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
                connectable = (
                    prev_pt is not None
                    and prev_record is not None
                    and (_revenue_points_connectable(prev_record, pt) or (not pt.verified and not prev_record.verified and _prev_month_key(pt.period) == prev_record.period))
                )
                if connectable and prev_pt is not None:
                    pen_style = Qt.PenStyle.SolidLine if pt.verified else Qt.PenStyle.DashLine
                    painter.setPen(QPen(line_color, 2.0, pen_style))
                    painter.drawLine(prev_pt, cur_pt)
                painter.setBrush(line_color)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(cur_pt, 3.0 if n > 24 else 3.5, 3.0 if n > 24 else 3.5)
                prev_pt = cur_pt
                prev_record = pt

            # 累計 YoY% 虛線（若有）
            prev_ytd: QPointF | None = None
            for idx, pt in enumerate(self._points):
                if pt.ytd_yoy_pct is None:
                    prev_ytd = None
                    continue
                yv = float(pt.ytd_yoy_pct)
                yy = rect.bottom() - ((yv - yoy_min) / span) * rect.height()
                cur_ytd = QPointF(centers[idx], yy)
                if prev_ytd is not None:
                    painter.setPen(QPen(QColor("#fbbf24"), 1.4, Qt.PenStyle.DotLine))
                    painter.drawLine(prev_ytd, cur_ytd)
                prev_ytd = cur_ytd


def _compact_profitability_source_label(source_id: str, source_version: str) -> str:
    """將原始來源與長雜湊版本字串精簡為圖表浮動提示易讀標籤。"""
    ver = source_version.strip()
    if _STATEMENT_HTML_V3_RE.fullmatch(ver):
        return "MOPS 現況財報"
    base_names = {
        "financial_data.income_statement_csv": "歷史損益表 CSV",
        "sqlite.fundamental_current_observations": "SQLite 現況觀測",
        "sqlite.fundamental_statement_items": "SQLite 財報",
    }
    label = base_names.get(source_id, source_id or "未知來源")
    if ver and len(ver) <= 24 and "sha256" not in ver.lower():
        return f"{label} ({ver})"
    return label


class ProfitabilityChartWidget(_StaticPixmapCacheMixin, QWidget):
    """季度／年初累計獲利結構折線圖（毛利率、營益率、淨利率）。"""

    def __init__(self, points: Sequence[ProfitabilityPoint], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._init_static_cache()
        self._points = tuple(points)
        self._hover_idx: int | None = None
        self._sync_source_tooltip()
        if self._points:
            self.setMinimumHeight(165)
            self.setMaximumHeight(16777215)
        else:
            self.setMinimumHeight(48)
            self.setMaximumHeight(56)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)

    def _cache_version_key(self) -> tuple[object, ...]:
        return (
            self._cache_generation,
            len(self._points),
            self._points[-1].period if self._points else "",
        )

    def set_points(self, points: Sequence[ProfitabilityPoint]) -> None:
        self._points = tuple(points)
        self._hover_idx = None
        self._sync_source_tooltip()
        if self._points:
            self.setMinimumHeight(165)
            self.setMaximumHeight(16777215)
        else:
            self.setMinimumHeight(48)
            self.setMaximumHeight(56)
        self._invalidate_static_cache()
        self.update()

    def _chart_rect(self) -> QRectF:
        return QRectF(48.0, 38.0, max(60.0, self.width() - 66.0), max(60.0, self.height() - 64.0))

    def _x_positions(self, rect: QRectF) -> list[float]:
        n = len(self._points)
        pad = min(20.0, rect.width() * 0.08) if n > 1 else 0.0
        plot_w = max(1.0, rect.width() - 2.0 * pad)
        return [
            rect.left() + pad + (plot_w * i / max(1, n - 1)) if n > 1 else rect.center().x()
            for i in range(n)
        ]

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._points:
            return
        rect = self._chart_rect()
        x = event.position().x()
        if rect.left() <= x <= rect.right():
            xs = self._x_positions(rect)
            idx = min(range(len(xs)), key=lambda i: abs(xs[i] - x))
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

    def _sync_source_tooltip(self) -> None:
        if not self._points:
            self.setToolTip("")
            return
        groups: list[tuple[str, str, str, str]] = []
        for point in self._points:
            src_label = _compact_profitability_source_label(point.source_id, point.source_version)
            basis = point.basis_label or "未知口徑"
            if groups and groups[-1][2] == src_label and groups[-1][3] == basis:
                start_p, _end_p, _, _ = groups[-1]
                groups[-1] = (start_p, point.period, src_label, basis)
            else:
                groups.append((point.period, point.period, src_label, basis))
        details = ["折線僅連接同來源口徑相鄰期別"]
        for start_p, end_p, src_label, basis in groups[:4]:
            span = start_p if start_p == end_p else f"{start_p}～{end_p}"
            details.append(f"• {span}｜{src_label}（{basis}）")
        if len(groups) > 4:
            details.append(f"…另有 {len(groups) - 4} 段來源（詳見下方原表）")
        self.setToolTip("\n".join(details))

    def paintEvent(self, _event) -> None:  # noqa: N802
        if not self._points:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "尚無已核期間基礎之獲利比率")
            return
        self._paint_cached(self._paint_static, self._paint_overlay)

    def _axis_bounds(self) -> tuple[float, float] | None:
        all_vals = [
            plotted
            for p in self._points
            for v in (p.gross_margin, p.operating_margin, p.net_margin)
            if (plotted := _profitability_plot_value(v)) is not None
        ]
        raw_vals = [v for p in self._points for v in (p.gross_margin, p.operating_margin, p.net_margin) if v is not None]
        if len(raw_vals) != len(all_vals) or not all_vals:
            return None
        return _profitability_axis_range(all_vals)

    def _paint_overlay(self, painter: QPainter) -> None:
        if not self._points:
            return
        rect = self._chart_rect()
        n = len(self._points)
        active_idx = self._hover_idx if self._hover_idx is not None else n - 1
        ap = self._points[active_idx]
        gm_t = f"{ap.gross_margin:.1f}%" if ap.gross_margin is not None else "未知"
        om_t = f"{ap.operating_margin:.1f}%" if ap.operating_margin is not None else "未知"
        nm_t = f"{ap.net_margin:.1f}%" if ap.net_margin is not None else "未知"
        readout = f"{ap.period}｜毛利率 {gm_t}｜營益率 {om_t}｜淨利率 {nm_t}"
        painter.setFont(QFont("", 9))
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
        painter.drawText(
            QRectF(rect.left(), 1.0, rect.width() + 12.0, 18.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            readout,
        )
        if self._hover_idx is not None:
            xs = self._x_positions(rect)
            cx = xs[active_idx]
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(cx, rect.top()), QPointF(cx, rect.bottom()))
            bounds = self._axis_bounds()
            if bounds is not None:
                vmin, vmax = bounds
                span = max(1.0, vmax - vmin)
                for attr, color_hex in (
                    ("gross_margin", MIDNIGHT_ANALYST.accent),
                    ("operating_margin", "#fbbf24"),
                    ("net_margin", "#4ade80"),
                ):
                    val = _profitability_plot_value(getattr(ap, attr))
                    if val is None:
                        continue
                    yy = rect.bottom() - ((val - vmin) / span) * rect.height()
                    painter.setBrush(QColor(color_hex))
                    painter.setPen(QPen(QColor("#f8fafc"), 1.5))
                    painter.drawEllipse(QPointF(cx, yy), 4.5, 4.5)

    def _paint_static(self, painter: QPainter) -> None:
        rect = self._chart_rect()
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
        grid_pen = QPen(QColor("#1e293b"), 1)
        painter.setPen(grid_pen)
        painter.drawLine(QPointF(rect.left(), rect.top()), QPointF(rect.left(), rect.bottom()))
        for frac in (0.0, 0.5, 1.0):
            y = rect.bottom() - rect.height() * frac
            painter.setPen(grid_pen)
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(
                QRectF(0.0, y - 8.0, rect.left() - 6.0, 16.0),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{vmin + span * frac:.0f}%",
            )

        n = len(self._points)
        xs = self._x_positions(rect)
        stride = max(1, n // 4)
        for idx, pt in enumerate(self._points):
            if idx % stride == 0 or idx == n - 1:
                painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
                short_p = pt.period[2:].replace("-Q", "Q") if len(pt.period) >= 6 else pt.period
                painter.drawText(QRectF(xs[idx] - 24.0, rect.bottom() + 6.0, 48.0, 16.0), Qt.AlignmentFlag.AlignCenter, short_p)

        series_specs = (
            ("gross_margin", "毛利率", MIDNIGHT_ANALYST.accent),
            ("operating_margin", "營益率", "#fbbf24"),
            ("net_margin", "淨利率", "#4ade80"),
        )
        has_unverified = any(not p.verified for p in self._points)
        lx = rect.left() + 4.0
        for attr, label, color_hex in series_specs:
            color = QColor(color_hex)
            last_v = getattr(self._points[-1], attr)
            leg_txt = f"{label} {last_v:.1f}%" if last_v is not None else label
            painter.setPen(QPen(color, 2.0, Qt.PenStyle.SolidLine if not has_unverified else Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(lx, 26.0), QPointF(lx + 12.0, 26.0))
            painter.setPen(color)
            painter.drawText(QPointF(lx + 16.0, 30.0), leg_txt)
            lx += painter.fontMetrics().horizontalAdvance(leg_txt) + 28.0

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
                connectable = (
                    prev is not None
                    and prev_record is not None
                    and (_profitability_points_connectable(prev_record, pt) or (not pt.verified and not prev_record.verified and prev_record.period_basis == pt.period_basis))
                )
                if connectable and prev is not None:
                    painter.setPen(QPen(color, 2.2, Qt.PenStyle.SolidLine if pt.verified else Qt.PenStyle.DashLine))
                    painter.drawLine(prev, cur)
                painter.setBrush(color)
                painter.setPen(QPen(QColor("#0f172a"), 1.0))
                painter.drawEllipse(cur, 3.2, 3.2)
                prev = cur
                prev_record = pt


def extract_valuation_history_series(
    valuations: Sequence[StockFundamentalObservationDTO],
    sql_valuation_rows: Sequence[Mapping[str, object]] = (),
    *,
    as_of: str = "",
    include_unverified: bool = False,
) -> tuple[tuple[ValuationBandPoint, ...], str]:
    """提取估值歷史走勢（優先 PE，無則退回 PB），支援已核實／未核實雙層口徑。"""
    try:
        cutoff = date.fromisoformat(as_of) if as_of else None
    except ValueError:
        cutoff = None

    def _pick_metric(rows_by_metric: dict[str, list[ValuationBandPoint]]) -> tuple[tuple[ValuationBandPoint, ...], str]:
        for metric_key, label in (("pe", "本益比 PE"), ("pb", "股價淨值比 PB"), ("dividend_yield", "殖利率 %")):
            pts = rows_by_metric.get(metric_key, [])
            if pts:
                dedup: dict[str, ValuationBandPoint] = {}
                for pt in sorted(pts, key=lambda p: p.as_of_date):
                    dedup[pt.as_of_date] = pt
                return tuple(dedup.values()), label
        return (), ""

    verified_map: dict[str, list[ValuationBandPoint]] = defaultdict(list)
    unv_dto_map: dict[str, list[ValuationBandPoint]] = defaultdict(list)
    for item in valuations:
        if getattr(item, "kind", "") not in {"valuation", "valuation_metric"}:
            continue
        metric = str(getattr(item, "metric_name", "") or "").strip()
        if metric not in _VALUATION_LABELS:
            continue
        day = str(getattr(item, "as_of_date", "") or getattr(item, "period", "") or "").strip()[:10]
        if not day:
            continue
        if cutoff is not None:
            try:
                if date.fromisoformat(day) > cutoff:
                    continue
            except ValueError:
                continue
        val = _to_decimal(getattr(item, "value", None))
        if val is None or val <= 0:
            continue
        src_id = str(getattr(item, "source_id", "") or "")
        if getattr(item, "quality", "") == "observed" and getattr(item, "basis_verified", False) is True:
            verified_map[metric].append(
                ValuationBandPoint(day, metric, val, src_id, True, "")
            )
        else:
            unit_str = str(getattr(item, "unit", "") or "ratio")
            unv_dto_map[metric].append(
                ValuationBandPoint(day, metric, val, src_id, False, f"{src_id}|{unit_str}")
            )
    v_pts, v_lbl = _pick_metric(verified_map)
    if len(v_pts) >= 4 or not include_unverified:
        return v_pts, v_lbl

    unv_map: dict[str, list[ValuationBandPoint]] = defaultdict(list)
    for metric, pts in unv_dto_map.items():
        unv_map[metric].extend(pts)
    for row in sql_valuation_rows:
        metric = str(row.get("metric_name") or "").strip()
        if metric not in _VALUATION_LABELS:
            continue
        day = str(row.get("as_of_date") or "").strip()[:10]
        if not day:
            continue
        if cutoff is not None:
            try:
                if date.fromisoformat(day) > cutoff:
                    continue
            except ValueError:
                continue
        val = _to_decimal(row.get("value"))
        if val is None or val <= 0:
            continue
        src = str(row.get("source") or "sqlite.fundamental_valuation_metrics").strip()
        unv_map[metric].append(ValuationBandPoint(day, metric, val, src, False, f"{src}|ratio"))
    u_pts, u_lbl = _pick_metric(unv_map)
    if u_pts:
        return u_pts, u_lbl
    return v_pts, v_lbl


class QuarterlyEpsChartWidget(_StaticPixmapCacheMixin, QWidget):
    """圖 3：季度 EPS 柱狀圖 ＋ 近四季滾動（TTM）折線。"""

    def __init__(self, points: Sequence[ProfitabilityPoint], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._init_static_cache()
        self._points = tuple(p for p in points if p.eps is not None)
        self._hover_idx: int | None = None
        if self._points:
            self.setMinimumHeight(180)
            self.setMaximumHeight(16777215)
        else:
            self.setMinimumHeight(48)
            self.setMaximumHeight(56)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)

    def _cache_version_key(self) -> tuple[object, ...]:
        return (
            self._cache_generation,
            len(self._points),
            self._points[-1].period if self._points else "",
        )

    def set_points(self, points: Sequence[ProfitabilityPoint]) -> None:
        self._points = tuple(p for p in points if p.eps is not None)
        self._hover_idx = None
        if self._points:
            self.setMinimumHeight(180)
            self.setMaximumHeight(16777215)
        else:
            self.setMinimumHeight(48)
            self.setMaximumHeight(56)
        self._invalidate_static_cache()
        self.update()

    def _chart_rect(self) -> QRectF:
        return QRectF(52.0, 38.0, max(60.0, self.width() - 68.0), max(60.0, self.height() - 64.0))

    def _compute_ttm(self) -> list[float | None]:
        values: list[float | None] = []
        for i in range(len(self._points)):
            window = self._points[max(0, i - 3) : i + 1]
            comparable = (
                len(window) == 4
                and all(
                    p.verified and p.eps is not None
                    and p.period_basis in {"quarterly", "single_quarter"}
                    and len(p.period) == 7 and p.period[4:6] == "-Q"
                    and p.period[:4].isdigit() and p.period[6] in "1234"
                    for p in window
                )
                and all(_profitability_points_connectable(a, b) for a, b in zip(window, window[1:]))
            )
            total = sum((p.eps for p in window if p.eps is not None), Decimal(0)) if comparable else None
            values.append(_profitability_plot_value(total))
        return values

    def _eps_label(self, point: ProfitabilityPoint | None = None) -> str:
        points = (point,) if point is not None else self._points
        bases = {p.period_basis for p in points}
        if bases == {"year_to_date_cumulative"}:
            label = "年初累計 EPS"
        elif bases and bases <= {"quarterly", "single_quarter"}:
            label = "推算單季 EPS" if point is not None and point.basis_label == "推算單季" else "單季 EPS"
        else:
            label = "EPS（依各期口徑）"
        if point is not None and not point.verified:
            label += "（未核實）"
        return label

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
        if not self._points:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "尚無可繪製的 EPS 序列")
            return
        self._paint_cached(self._paint_static, self._paint_overlay)

    def _paint_overlay(self, painter: QPainter) -> None:
        if not self._points:
            return
        rect = self._chart_rect()
        n = len(self._points)
        active_idx = self._hover_idx if self._hover_idx is not None else n - 1
        ap = self._points[active_idx]
        ttm_vals = self._compute_ttm()
        active_ttm = ttm_vals[active_idx] if active_idx < len(ttm_vals) else None
        eps_txt = f"{ap.eps:.2f} 元" if ap.eps is not None else "未知"
        hdr_txt = f"{ap.period}｜{self._eps_label(ap)} {eps_txt}" + (f"｜近四季 TTM {active_ttm:.2f} 元" if active_ttm is not None else "")
        painter.setFont(QFont("", 9))
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
        painter.drawText(
            QRectF(rect.left(), 1.0, rect.width() + 12.0, 18.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            hdr_txt,
        )
        if self._hover_idx is not None:
            slot_w = rect.width() / max(1, n)
            cx = rect.left() + slot_w * (active_idx + 0.5)
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(cx, rect.top()), QPointF(cx, rect.bottom()))
            if active_ttm is not None:
                eps_vals = [float(p.eps) for p in self._points if p.eps is not None]
                all_vals = eps_vals + [v for v in ttm_vals if v is not None]
                vmin = min(0.0, min(all_vals))
                vmax = max(0.0, max(all_vals))
                span = max(0.1, vmax - vmin)
                yy = rect.bottom() - ((active_ttm - vmin) / span) * rect.height()
                painter.setBrush(QColor("#38bdf8"))
                painter.setPen(QPen(QColor("#f8fafc"), 1.5))
                painter.drawEllipse(QPointF(cx, yy), 4.5, 4.5)

    def _paint_static(self, painter: QPainter) -> None:
        rect = self._chart_rect()
        eps_vals = [float(p.eps) for p in self._points if p.eps is not None]
        ttm_vals = self._compute_ttm()
        all_vals = eps_vals + [v for v in ttm_vals if v is not None]
        vmin = min(0.0, min(all_vals))
        vmax = max(0.0, max(all_vals))
        span = max(0.1, vmax - vmin)
        y_zero = rect.bottom() - ((0.0 - vmin) / span) * rect.height()

        painter.setFont(QFont("", 8))
        grid_pen = QPen(QColor("#1e293b"), 1)
        painter.setPen(grid_pen)
        painter.drawLine(QPointF(rect.left(), rect.top()), QPointF(rect.left(), rect.bottom()))
        for frac in (0.0, 0.5, 1.0):
            yy = rect.bottom() - rect.height() * frac
            painter.setPen(grid_pen)
            painter.drawLine(QPointF(rect.left(), yy), QPointF(rect.right(), yy))
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(QRectF(0.0, yy - 8.0, rect.left() - 6.0, 16.0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{vmin + span * frac:.1f}")
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(rect.left(), y_zero), QPointF(rect.right(), y_zero))

        n = len(self._points)
        slot_w = rect.width() / max(1, n)
        bar_w = max(5.0, min(28.0, slot_w * 0.56))
        centers: list[float] = []
        has_unverified = any(not p.verified for p in self._points)
        for idx, pt in enumerate(self._points):
            cx = rect.left() + slot_w * (idx + 0.5)
            centers.append(cx)
            ev = float(pt.eps or 0)
            y_val = rect.bottom() - ((ev - vmin) / span) * rect.height()
            top_y = min(y_val, y_zero)
            bh = max(1.5, abs(y_zero - y_val))
            bar_rect = QRectF(cx - bar_w / 2.0, top_y, bar_w, bh)
            col = QColor(MIDNIGHT_ANALYST.market_up if ev >= 0 else MIDNIGHT_ANALYST.market_down)
            if pt.verified:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(col)
                painter.drawRoundedRect(bar_rect, 2.5, 2.5)
            else:
                fill = QColor(col)
                fill.setAlpha(155)
                border_c = QColor(col)
                border_c.setAlpha(220)
                painter.setPen(QPen(border_c, 1.0))
                painter.setBrush(fill)
                painter.drawRoundedRect(bar_rect, 2.5, 2.5)
            stride = max(1, n // 6)
            if idx % stride == 0 or idx == n - 1:
                painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
                short_p = pt.period[2:].replace("-Q", "Q") if len(pt.period) >= 6 else pt.period
                painter.drawText(QRectF(cx - 24.0, rect.bottom() + 4.0, 48.0, 16.0), Qt.AlignmentFlag.AlignCenter, short_p)

        # TTM 滾動折線
        prev_ttm: QPointF | None = None
        for idx, tv in enumerate(ttm_vals):
            if tv is None:
                prev_ttm = None
                continue
            yy = rect.bottom() - ((tv - vmin) / span) * rect.height()
            cur = QPointF(centers[idx], yy)
            if prev_ttm is not None:
                painter.setPen(QPen(QColor("#38bdf8"), 2.2, Qt.PenStyle.SolidLine if not has_unverified else Qt.PenStyle.DashLine))
                painter.drawLine(prev_ttm, cur)
            painter.setBrush(QColor("#38bdf8"))
            painter.setPen(QPen(QColor("#0f172a"), 1.0))
            painter.drawEllipse(cur, 3.2, 3.2)
            prev_ttm = cur

        # 圖例置於第二行左側，與上方動態讀數完全分開
        painter.setFont(QFont("", 8))
        lx = rect.left() + 4.0
        ly = 26.0
        legend = [(self._eps_label(), MIDNIGHT_ANALYST.market_up, False)]
        if any(value is not None for value in ttm_vals):
            legend.append(("近四季 TTM", "#38bdf8", True))
        for lbl_txt, hex_c, is_line in legend:
            if is_line:
                painter.setPen(QPen(QColor(hex_c), 2.0))
                painter.drawLine(QPointF(lx, ly), QPointF(lx + 11.0, ly))
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(hex_c))
                painter.drawRoundedRect(QRectF(lx, ly - 4.0, 8.0, 8.0), 1.5, 1.5)
            lx += 15.0
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
            tw = painter.fontMetrics().horizontalAdvance(lbl_txt)
            painter.drawText(QRectF(lx, 18.0, tw + 4.0, 16.0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, lbl_txt)
            lx += tw + 18.0


class ValuationHistoryChartWidget(_StaticPixmapCacheMixin, QWidget):
    """圖 4：估值歷史區間／分位帶圖（25% / 50% / 75%）；不足 4 期自動收斂為單行摘要卡。"""

    def __init__(
        self,
        points: Sequence[ValuationBandPoint],
        metric_label: str,
        summary_rows: Sequence[tuple[str, str, str]],
        excluded: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._init_static_cache()
        self._points = tuple(points)
        self._metric_label = metric_label or "估值"
        self._summary_rows = tuple(summary_rows)
        self._excluded = excluded
        self._sync_height()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def _cache_version_key(self) -> tuple[object, ...]:
        return (
            self._cache_generation,
            len(self._points),
            self._metric_label,
            len(self._summary_rows),
            self._excluded,
        )

    def set_data(
        self,
        points: Sequence[ValuationBandPoint],
        metric_label: str,
        summary_rows: Sequence[tuple[str, str, str]],
        excluded: int = 0,
    ) -> None:
        self._points = tuple(points)
        self._metric_label = metric_label or "估值"
        self._summary_rows = tuple(summary_rows)
        self._excluded = excluded
        self._sync_height()
        self._invalidate_static_cache()
        self.update()

    def _sync_height(self) -> None:
        if len(self._points) >= 4:
            self.setMinimumHeight(180)
            self.setMaximumHeight(16777215)
        else:
            self.setMinimumHeight(54)
            self.setMaximumHeight(90)

    def paintEvent(self, _event) -> None:  # noqa: N802
        if len(self._points) < 4:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setFont(QFont("", 9))
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
            summary_txt = "｜".join(f"{lbl} {obs}" for lbl, obs, _n in self._summary_rows)
            painter.drawText(
                QRectF(8.0, 6.0, max(40.0, self.width() - 16.0), max(24.0, self.height() - 12.0)),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap,
                summary_txt or "估值歷史點數不足 4 期，僅保留最新摘要。",
            )
            return
        self._paint_cached(self._paint_static)

    def _paint_static(self, painter: QPainter) -> None:
        if len(self._points) < 4:
            return
        rect = QRectF(48.0, 24.0, max(60.0, self.width() - 68.0), max(60.0, self.height() - 48.0))
        vals = sorted(float(p.value) for p in self._points)
        n = len(vals)
        q25 = vals[max(0, int((n - 1) * 0.25))]
        q50 = vals[max(0, int((n - 1) * 0.50))]
        q75 = vals[max(0, int((n - 1) * 0.75))]
        vmin = min(vals) * 0.95
        vmax = max(vals) * 1.05
        span = max(0.1, vmax - vmin)

        # 25% ~ 75% 分位帶
        y25 = rect.bottom() - ((q25 - vmin) / span) * rect.height()
        y50 = rect.bottom() - ((q50 - vmin) / span) * rect.height()
        y75 = rect.bottom() - ((q75 - vmin) / span) * rect.height()
        painter.fillRect(QRectF(rect.left(), y75, rect.width(), max(1.0, y25 - y75)), QColor(56, 189, 248, 32))
        painter.setFont(QFont("", 8))
        for q_lbl, qy, col_hex in (("P75", y75, "#f59e0b"), ("P50", y50, "#94a3b8"), ("P25", y25, "#22c55e")):
            painter.setPen(QPen(QColor(col_hex), 1.0, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(rect.left(), qy), QPointF(rect.right(), qy))
            painter.setPen(QColor(col_hex))
            painter.drawText(QRectF(0.0, qy - 8.0, rect.left() - 4.0, 16.0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, q_lbl)

        xs = [rect.left() + rect.width() * i / max(1, len(self._points) - 1) for i in range(len(self._points))]
        has_unverified = any(not p.verified for p in self._points)
        path = QPainterPath()
        for i, pt in enumerate(self._points):
            yy = rect.bottom() - ((float(pt.value) - vmin) / span) * rect.height()
            if i == 0:
                path.moveTo(xs[i], yy)
            else:
                path.lineTo(xs[i], yy)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#38bdf8"), 2.0, Qt.PenStyle.SolidLine if not has_unverified else Qt.PenStyle.DashLine))
        painter.drawPath(path)

        stride = max(1, len(self._points) // 5)
        for i, pt in enumerate(self._points):
            if i % stride == 0 or i == len(self._points) - 1:
                painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
                painter.drawText(QRectF(xs[i] - 28.0, rect.bottom() + 4.0, 56.0, 16.0), Qt.AlignmentFlag.AlignCenter, pt.as_of_date[2:7])

        latest = self._points[-1]
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
        painter.drawText(
            QRectF(rect.left(), 2.0, rect.width(), 18.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            f"{self._metric_label}：{latest.value:.2f}（{latest.as_of_date}｜P25={q25:.1f} P50={q50:.1f} P75={q75:.1f}）",
        )


class FundamentalDeepDashboardWidget(QWidget):
    """③ 基本面與營收新版儀表板：4 張 KPI 卡 + 月營收雙軸主圖 + 獲利結構與估值狀態。"""

    def __init__(
        self,
        *,
        fundamentals: Sequence[Any],
        valuations: Sequence[StockFundamentalObservationDTO],
        sql_monthly_rows: Sequence[Mapping[str, object]] = (),
        sql_statement_rows: Sequence[Mapping[str, object]] = (),
        sql_valuation_rows: Sequence[Mapping[str, object]] = (),
        as_of: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        self._fundamentals = tuple(fundamentals)
        self._valuations = tuple(valuations)
        self._sql_monthly_rows = tuple(sql_monthly_rows)
        self._sql_statement_rows = tuple(sql_statement_rows)
        self._sql_valuation_rows = tuple(sql_valuation_rows)
        self._as_of = as_of

        # 頂部雙層口徑開關 + 時間窗切換列 (1Y | 3Y | 5Y | ALL)
        ctrl_row = QHBoxLayout()
        ctrl_row.setContentsMargins(0, 0, 0, 0)
        ctrl_row.setSpacing(8)
        self.unverified_toggle = QCheckBox("顯示未核實原值趨勢", self)
        self.unverified_toggle.setObjectName("fundamentalUnverifiedToggle")
        self.unverified_toggle.setChecked(True)
        self.unverified_toggle.setToolTip("取消勾選可立即退回嚴格已核實視圖（僅顯示 basis_verified=True 資料）。")
        ctrl_row.addWidget(self.unverified_toggle)
        ctrl_row.addStretch(1)
        win_group = QButtonGroup(self)
        win_group.setExclusive(True)
        self._window_buttons: dict[str, QPushButton] = {}
        for win_key in ("1Y", "3Y", "5Y", "ALL"):
            wb = QPushButton(win_key, self)
            wb.setObjectName(f"fundamentalWindow_{win_key}")
            wb.setCheckable(True)
            wb.setFixedHeight(22)
            wb.setChecked(win_key == "3Y")
            wb.setStyleSheet(
                f"QPushButton {{ padding: 1px 9px; font-size: 8.5pt; border-radius: 10px; "
                f"color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_2}; }}"
                f"QPushButton:checked {{ color: {MIDNIGHT_ANALYST.text_primary}; "
                f"background: {MIDNIGHT_ANALYST.accent}; font-weight: 700; }}"
            )
            win_group.addButton(wb)
            self._window_buttons[win_key] = wb
            ctrl_row.addWidget(wb)
        root.addLayout(ctrl_row)

        rev_points, _rev_src = extract_monthly_revenue_series(
            fundamentals, sql_monthly_rows, as_of=as_of, include_unverified=True,
        )
        all_prof = extract_profitability_series(
            fundamentals, sql_statement_rows, as_of=as_of, include_unverified=True,
        )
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
        c2_title_lbl = _muted("累計月營收", c2)
        v2 = QLabel("未提供", c2)
        c2_range_lbl = _muted("", c2, 10)
        l2.addWidget(c2_title_lbl)
        l2.addWidget(v2)
        l2.addWidget(c2_range_lbl)
        l2.addStretch(1)

        # KPI 3: 最新毛利率 / 營益率 / 淨利率
        c3 = _card_frame("fundamentalKpiMargin", self)
        l3 = QVBoxLayout(c3)
        l3.setContentsMargins(10, 8, 10, 8)
        l3.setSpacing(3)
        c3_title_lbl = _muted("季度毛利率", c3)
        v3 = QLabel("未提供", c3)
        c3_sub_lbl = _muted("需已核期間基礎損益表項目", c3, 10)
        l3.addWidget(c3_title_lbl)
        l3.addWidget(v3)
        l3.addWidget(c3_sub_lbl)
        l3.addStretch(1)

        # KPI 4: 每股盈餘 EPS
        c4 = _card_frame("fundamentalKpiEps", self)
        l4 = QVBoxLayout(c4)
        l4.setContentsMargins(10, 8, 10, 8)
        l4.setSpacing(3)
        l4.addWidget(_muted("每股盈餘 EPS", c4))
        v4 = QLabel("", c4)
        c4_sub_lbl = _muted("", c4, 10)
        l4.addWidget(v4)
        l4.addWidget(c4_sub_lbl)
        l4.addStretch(1)
        self._kpi_cards = (c1, c2, c3, c4)
        root.addLayout(kpi_row)

        # 2×2 網格：圖1 月營收 / 圖2 獲利三率 / 圖3 季度EPS+TTM / 圖4 估值分位帶
        mid_row = self._chart_grid = QGridLayout()
        mid_row.setSpacing(8)

        rev_card = _card_frame("fundamentalRevenueChartCard", self)
        rev_layout = QVBoxLayout(rev_card)
        rev_layout.setContentsMargins(10, 8, 10, 8)
        rev_layout.setSpacing(4)
        rev_title = QLabel("月營收趨勢與同源年增率", rev_card)
        rev_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 700; border: none;")
        rev_layout.addWidget(rev_title)
        revenue_chart = MonthlyRevenueDualChartWidget(rev_points, rev_card)
        rev_layout.addWidget(revenue_chart)

        prof_card = _card_frame("fundamentalProfitabilityCard", self)
        prof_layout = QVBoxLayout(prof_card)
        prof_layout.setContentsMargins(10, 8, 10, 8)
        prof_layout.setSpacing(4)
        prof_hdr = QHBoxLayout()
        prof_title = QLabel("獲利能力三率趨勢", prof_card)
        prof_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 700; border: none;")
        prof_hdr.addWidget(prof_title)
        prof_hdr.addStretch(1)
        prof_toggle_btn = QPushButton("切換年初累計", prof_card)
        prof_toggle_btn.setObjectName("fundamentalProfitabilityBasisToggle")
        prof_toggle_btn.setFixedHeight(22)
        prof_toggle_btn.setCheckable(True)
        prof_hdr.addWidget(prof_toggle_btn)
        prof_layout.addLayout(prof_hdr)
        prof_chart = ProfitabilityChartWidget(prof_points, prof_card)
        prof_layout.addWidget(prof_chart)
        ocf_label = QLabel(prof_card)
        ocf_label.setObjectName("fundamentalOcfQualityLabel")
        ocf_label.setWordWrap(True)
        prof_layout.addWidget(ocf_label)

        eps_card = _card_frame("fundamentalEpsChartCard", self)
        eps_layout = QVBoxLayout(eps_card)
        eps_layout.setContentsMargins(10, 8, 10, 8)
        eps_layout.setSpacing(4)
        eps_title = QLabel("季度 EPS 與近四季滾動（TTM）", eps_card)
        eps_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 700; border: none;")
        eps_layout.addWidget(eps_title)
        eps_chart = QuarterlyEpsChartWidget(prof_points, eps_card)
        eps_layout.addWidget(eps_chart)

        val_card = _card_frame("fundamentalValuationCard", self)
        val_layout = QVBoxLayout(val_card)
        val_layout.setContentsMargins(10, 8, 10, 8)
        val_layout.setSpacing(4)
        val_title = QLabel("估值歷史區間與分位帶", val_card)
        val_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 700; border: none;")
        val_layout.addWidget(val_title)
        valuation_rows, excluded = _valuation_summary(valuations, as_of)
        val_points, val_metric_label = extract_valuation_history_series(
            valuations, sql_valuation_rows, as_of=as_of, include_unverified=True,
        )
        val_chart = ValuationHistoryChartWidget(val_points, val_metric_label, valuation_rows, excluded, val_card)
        val_layout.addWidget(val_chart)
        val_summary_container = QWidget(val_card)
        val_summary_container.setObjectName("fundamentalValuationSummaryBox")
        val_summary_container.setMaximumHeight(90)
        val_summary_layout = QVBoxLayout(val_summary_container)
        val_summary_layout.setContentsMargins(0, 0, 0, 0)
        val_summary_layout.setSpacing(2)
        for label, observation, note in valuation_rows:
            line = _muted(f"{label}　{observation}", val_summary_container)
            line.setTextFormat(Qt.TextFormat.PlainText)
            if note:
                line.setToolTip(note)
            val_summary_layout.addWidget(line)
        if excluded:
            val_summary_layout.addWidget(_muted(f"另有 {excluded} 筆未採用，請至估值原表核對品質與口徑。", val_summary_container, 10))
        val_layout.addWidget(val_summary_container)

        def _refresh_dashboard() -> None:
            inc_unv = self.unverified_toggle.isChecked()
            win_key = next((k for k, b in self._window_buttons.items() if b.isChecked()), "3Y")
            m_cap = {"1Y": 12, "3Y": 36, "5Y": 60}.get(win_key)
            q_cap = {"1Y": 4, "3Y": 12, "5Y": 20}.get(win_key)
            d_cap = {"1Y": 252, "3Y": 756, "5Y": 1260}.get(win_key)

            r_pts, _ = extract_monthly_revenue_series(
                self._fundamentals, self._sql_monthly_rows, as_of=self._as_of, include_unverified=inc_unv,
            )
            r_vis = r_pts[-m_cap:] if m_cap else r_pts
            rev_title.setText(f"月營收趨勢與同源年增率（{len(r_vis)} 期）")
            revenue_chart.set_points(r_vis)

            # 同步更新 KPI 2：嚴格模式維持同源可比檢查；趨勢模式允許跨源已轉 TWD 的近 12 月拼接累計並明示口徑
            recent_rev = r_pts[-12:]
            strict_cum_ok = bool(recent_rev) and all(_revenue_comparable(recent_rev[-1], p) for p in recent_rev)
            stitched_cum_ok = inc_unv and bool(recent_rev) and all(p.unit == "TWD" for p in recent_rev)
            if strict_cum_ok or stitched_cum_ok:
                cum_total = sum((p.value for p in recent_rev), Decimal("0"))
                contiguous = all(_prev_month_key(recent_rev[i].period) == recent_rev[i - 1].period for i in range(1, len(recent_rev)))
                base_title_c2 = "近 12 月累計營收" if len(recent_rev) == 12 and contiguous else f"已觀測 {len(recent_rev)} 月合計營收"
                suffix_c2 = "" if strict_cum_ok else "（跨源拼接）"
                c2_title_lbl.setText(f"{base_title_c2}{suffix_c2}")
                v2.setText(_fmt_twd_compact(cum_total, recent_rev[0].unit))
                v2.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 14pt; font-weight: 700; border: none;")
                c2_range_lbl.setText(f"區間：{recent_rev[0].period} ～ {recent_rev[-1].period}（不補缺月）")
                c2_range_lbl.show()
            else:
                c2_title_lbl.setText("累計月營收（來源、版本或品質未核齊）")
                v2.setText("未提供")
                v2.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 13pt; font-weight: 700; border: none;")
                c2_range_lbl.setText("")
                c2_range_lbl.hide()

            p_all = extract_profitability_series(
                self._fundamentals, self._sql_statement_rows, as_of=self._as_of, include_unverified=inc_unv,
            )
            q_pts = tuple(p for p in p_all if p.period_basis in {"quarterly", "single_quarter"})
            y_pts = tuple(p for p in p_all if p.period_basis == "year_to_date_cumulative")
            prof_toggle_btn.setVisible(bool(q_pts and y_pts))
            use_ytd = prof_toggle_btn.isChecked() and bool(y_pts)
            base_p = y_pts if use_ytd else (q_pts or y_pts)
            p_vis = base_p[-q_cap:] if q_cap else base_p
            active_basis = p_vis[-1].basis_label if p_vis else "口徑未知"
            prof_title.setText(f"獲利能力三率（{active_basis}・{len(p_vis)} 期）")
            prof_toggle_btn.setText("切換歷季財報" if use_ytd else "切換年初累計")
            prof_chart.set_points(p_vis)

            # 同步更新 KPI 3（毛利率／營益率／淨利率）與 KPI 4（EPS）
            cur_latest_prof = next((p for p in reversed(base_p) if p.gross_margin is not None), base_p[-1] if base_p else None)
            if cur_latest_prof is not None and cur_latest_prof.gross_margin is not None:
                c3_title_lbl.setText(f"毛利率（{cur_latest_prof.period} {cur_latest_prof.basis_label}）")
                v3.setText(f"{cur_latest_prof.gross_margin:.1f}%")
                v3.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 14pt; font-weight: 700; border: none;")
                om_s = f"{cur_latest_prof.operating_margin:.1f}%" if cur_latest_prof.operating_margin is not None else "未知"
                nm_s = f"{cur_latest_prof.net_margin:.1f}%" if cur_latest_prof.net_margin is not None else "未知"
                c3_sub_lbl.setText(f"營益率 {om_s}｜淨利率 {nm_s}")
            else:
                c3_title_lbl.setText("季度毛利率")
                v3.setText("未提供")
                v3.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 13pt; font-weight: 700; border: none;")
                c3_sub_lbl.setText("需已核期間基礎損益表項目")

            cur_latest_eps = next((p for p in reversed(base_p) if p.eps is not None), None)
            if cur_latest_eps is None:
                cur_latest_eps = next((p for p in reversed(p_all) if p.eps is not None), None)
            if cur_latest_eps is not None and cur_latest_eps.eps is not None:
                v4.setWordWrap(False)
                v4.setText(f"{cur_latest_eps.eps:.2f} 元")
                v4.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 14pt; font-weight: 700; border: none;")
                c4_sub_lbl.setText(f"{cur_latest_eps.period}｜{cur_latest_eps.basis_label}口徑")
                c4_sub_lbl.show()
            else:
                v4.setWordWrap(True)
                v4.setText("缺件：無已核對口徑之 EPS")
                v4.setStyleSheet(
                    f"color: {MIDNIGHT_ANALYST.warning}; background-color: {MIDNIGHT_ANALYST.surface_1};"
                    f" border: 1px solid {MIDNIGHT_ANALYST.warning}; border-radius: 6px; padding: 3px 6px; font-size: 10px;"
                )
                c4_sub_lbl.setText("")
                c4_sub_lbl.hide()
            eps_vis = tuple(p for p in p_vis if p.eps is not None)
            eps_chart.set_points(eps_vis)
            eps_basis = "年初累計 EPS" if eps_vis and all(p.period_basis == "year_to_date_cumulative" for p in eps_vis) else "季度 EPS"
            ttm_title = "與近四季滾動" if any(value is not None for value in eps_chart._compute_ttm()) else ""
            eps_title.setText(f"{eps_basis}{ttm_title}（{len(eps_vis)} 期）")

            ocf_pt = next((p for p in reversed(p_vis) if p.ocf_to_net_pct is not None), None)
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
            else:
                ocf_label.setText("營業現金流／淨利：同口徑現金流缺件")
                ocf_label.setTextFormat(Qt.TextFormat.PlainText)

            v_pts, v_lbl = extract_valuation_history_series(
                self._valuations, self._sql_valuation_rows, as_of=self._as_of, include_unverified=inc_unv,
            )
            v_vis = v_pts[-d_cap:] if d_cap else v_pts
            val_title.setText(f"估值歷史區間與分位帶（{v_lbl or '摘要'}・{len(v_vis)} 筆）")
            if len(v_vis) >= 4:
                val_chart.set_data(v_vis, v_lbl, valuation_rows, excluded)
                val_chart.show()
                val_summary_container.hide()
            else:
                val_chart.hide()
                val_summary_container.show()

        self.unverified_toggle.toggled.connect(lambda _c=False: _refresh_dashboard())
        for wb in self._window_buttons.values():
            wb.clicked.connect(lambda _c=False: _refresh_dashboard())
        prof_toggle_btn.toggled.connect(lambda _c=False: _refresh_dashboard())
        _refresh_dashboard()

        self._chart_cards = (rev_card, prof_card, eps_card, val_card)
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
        cols = 1 if compact else 2
        for index, card in enumerate(self._chart_cards):
            self._chart_grid.removeWidget(card)
            self._chart_grid.addWidget(card, index // cols, index % cols)
        for index, card in enumerate(self._kpi_cards):
            self._kpi_grid.removeWidget(card)
            kcols = 2 if compact else 4
            self._kpi_grid.addWidget(card, index // kcols, index % kcols)
            self._kpi_grid.setColumnStretch(index, int(index < kcols))
        self._chart_grid.setColumnStretch(0, 1)
        self._chart_grid.setColumnStretch(1, 0 if compact else 1)


class SynchronizedFlowsChartWidget(_StaticPixmapCacheMixin, QWidget):
    """精簡共用 X 軸籌碼主圖：上層收盤價（~30%）＋下層主題切換（三大法人買賣超 / 融資與融券，~70%）。"""

    def __init__(
        self,
        *,
        price_points: Sequence[Any],
        inst_rows: Sequence[Mapping[str, object]],
        credit_rows: Sequence[Mapping[str, object]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._init_static_cache()
        self._hover_idx: int | None = None
        self.setMinimumHeight(350)
        self.setMaximumHeight(380)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)

        self._price_by_day: dict[str, Decimal] = {}
        for pt in price_points:
            d = str(getattr(pt, "data_date", "") or "")
            c = _to_decimal(getattr(pt, "close_price", None))
            if c is None:
                c = _to_decimal(getattr(pt, "close", None))
            if d and c is not None:
                self._price_by_day[d] = c
        self._inst_by_day = {str(r.get("decision_date") or ""): r for r in inst_rows if r.get("decision_date")}
        self._credit_by_day = {str(r.get("decision_date") or ""): r for r in credit_rows if r.get("decision_date")}
        self._all_available_days = sorted(set(self._inst_by_day.keys()) | set(self._credit_by_day.keys()))
        self._window_key = "6M"
        self._topic = "inst"  # "inst" | "credit"
        self._inst_mode = "daily"  # 預設單日紅綠柱狀圖；累積曲線為次要切換
        self._inst_subject = "total"  # "total" | "foreign" | "trust" | "dealer"
        self._visible_inst: dict[str, bool] = {"foreign": True, "trust": True, "dealer": True}
        self._inst_quality = str(inst_rows[-1].get("quality") or "") if inst_rows else ""
        self._credit_quality = str(credit_rows[-1].get("quality") or "") if credit_rows else ""
        self._rebuild_series()

    def _cache_version_key(self) -> tuple[object, ...]:
        return (
            self._cache_generation,
            self._window_key,
            self._topic,
            self._inst_mode,
            self._inst_subject,
            tuple(sorted(self._visible_inst.items())),
            len(self._days),
            self._days[-1] if self._days else "",
        )

    def set_window(self, window_key: str) -> None:
        if window_key in {"1M", "3M", "6M", "1Y"} and window_key != self._window_key:
            self._window_key = window_key
            self._hover_idx = None
            self._rebuild_series()
            self._invalidate_static_cache()
            self.update()

    def set_topic(self, topic: str) -> None:
        if topic in {"inst", "credit"} and topic != self._topic:
            self._topic = topic
            self._invalidate_static_cache()
            self.update()

    def set_inst_mode(self, mode: str) -> None:
        if mode in {"cumulative", "daily"} and mode != self._inst_mode:
            self._inst_mode = mode
            self._invalidate_static_cache()
            self.update()

    def set_inst_subject(self, subject: str) -> None:
        if subject in {"total", "foreign", "trust", "dealer"} and subject != self._inst_subject:
            self._inst_subject = subject
            self._invalidate_static_cache()
            self.update()

    def set_inst_visible(self, key: str, visible: bool) -> None:
        if key in self._visible_inst and self._visible_inst[key] != bool(visible):
            self._visible_inst[key] = bool(visible)
            self._invalidate_static_cache()
            self.update()

    def _rebuild_series(self) -> None:
        cap = {"1M": 22, "3M": 65, "6M": 128, "1Y": 260}.get(self._window_key, 128)
        all_days = self._all_available_days[-cap:]
        self._days = tuple(all_days)
        self._prices = tuple(self._price_by_day.get(d) for d in all_days)
        self._foreign = tuple(_to_decimal(self._inst_by_day[d].get("foreign_investor_net")) if d in self._inst_by_day else None for d in all_days)
        self._trust = tuple(_to_decimal(self._inst_by_day[d].get("investment_trust_net")) if d in self._inst_by_day else None for d in all_days)
        self._dealer = tuple(_to_decimal(self._inst_by_day[d].get("dealer_net")) if d in self._inst_by_day else None for d in all_days)
        self._margin = tuple(_to_decimal(self._credit_by_day[d].get("margin_balance")) if d in self._credit_by_day else None for d in all_days)
        self._short = tuple(_to_decimal(self._credit_by_day[d].get("short_balance")) if d in self._credit_by_day else None for d in all_days)

        self._foreign_cum = self._complete_cumulative(self._foreign)
        self._trust_cum = self._complete_cumulative(self._trust)
        self._dealer_cum = self._complete_cumulative(self._dealer)

    @staticmethod
    def _complete_cumulative(seq: Sequence[Decimal | None]) -> tuple[Decimal | None, ...]:
        """開始累積後遇到缺值，後續總和未知，不以持平代替。"""
        values: list[Decimal | None] = []
        running = Decimal("0")
        started = False
        incomplete = False
        for value in seq:
            if value is None:
                if started:
                    incomplete = True
                values.append(None)
            elif incomplete:
                values.append(None)
            else:
                started = True
                running += value
                values.append(running)
        return tuple(values)

    def _total_inst_values(self) -> list[Decimal | None]:
        """三者均有資料才顯示合計，避免部分加總被當作全部。"""
        return [
            None if foreign is None or trust is None or dealer is None else foreign + trust + dealer
            for foreign, trust, dealer in zip(self._foreign, self._trust, self._dealer)
        ]

    def _x_bounds(self) -> tuple[float, float]:
        right_pad = 72.0 if self._topic == "credit" else 14.0
        return 72.0, max(140.0, float(self.width()) - right_pad)

    def _panel_rects(self) -> tuple[QRectF, QRectF, QRectF, QRectF]:
        """回傳 2 個子面板外框與內部繪圖區（上層收盤 30%、下層主圖 70%）。"""
        left, right = self._x_bounds()
        w = right - left
        card_left = 4.0
        card_w = max(140.0, float(self.width()) - 8.0)
        top_y = 24.0
        usable_h = max(200.0, float(self.height()) - 46.0)
        gap = 8.0
        h1 = (usable_h - gap) * 0.30
        h2 = (usable_h - gap) * 0.70
        c_price = QRectF(card_left, top_y, card_w, h1)
        c_main = QRectF(card_left, c_price.bottom() + gap, card_w, h2)
        r_price = QRectF(left, c_price.top() + 20.0, w, max(24.0, c_price.height() - 25.0))
        r_main = QRectF(left, c_main.top() + 20.0, w, max(44.0, c_main.height() - 26.0))
        return c_price, c_main, r_price, r_main

    def _inst_daily_panels(self) -> list[tuple[QRectF, QRectF]]:
        """回傳單日柱狀圖 5 軌（收盤價 + 合計 + 外資 + 投信 + 自營）外框與繪圖區。"""
        left, right = self._x_bounds()
        w = right - left
        card_left = 4.0
        card_w = max(140.0, float(self.width()) - 8.0)
        top_y = 24.0
        usable_h = max(240.0, float(self.height()) - 46.0)
        gap = 5.0
        avail = usable_h - gap * 4.0
        h_price = avail * 0.24
        h_sub = avail * 0.19
        panels: list[tuple[QRectF, QRectF]] = []
        cur_y = top_y
        for h in (h_price, h_sub, h_sub, h_sub, h_sub):
            card = QRectF(card_left, cur_y, card_w, h)
            plot = QRectF(left, card.top() + 17.0, w, max(18.0, card.height() - 21.0))
            panels.append((card, plot))
            cur_y = card.bottom() + gap
        return panels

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
        if not self._days:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "尚無歷史法人／信用時間序列可對齊繪圖")
            return
        self._paint_cached(self._paint_static, self._paint_overlay)

    def _active_inst_values(self) -> tuple[str, list[Decimal | None]]:
        labels = {"total": "合計", "foreign": "外資", "trust": "投信", "dealer": "自營"}
        lbl = labels.get(self._inst_subject, "合計")
        if self._inst_subject == "foreign":
            seq: list[Decimal | None] = list(self._foreign)
        elif self._inst_subject == "trust":
            seq = list(self._trust)
        elif self._inst_subject == "dealer":
            seq = list(self._dealer)
        else:
            seq = self._total_inst_values()
        if self._inst_mode == "cumulative":
            return lbl, list(self._complete_cumulative(seq))
        return lbl, seq

    def _paint_overlay(self, painter: QPainter) -> None:
        n = len(self._days)
        active = self._hover_idx if self._hover_idx is not None else n - 1
        left, right = self._x_bounds()
        w = right - left
        slot_w = w / max(1, n)
        xs = [left + slot_w * (i + 0.5) for i in range(n)]

        p_txt = f"{self._prices[active]:,.2f}" if self._prices[active] is not None else "未知"
        if self._topic == "credit":
            m_txt = f"{self._margin[active]:,.0f} 張" if self._margin[active] is not None else "未知"
            s_txt = f"{self._short[active]:,.0f} 張" if self._short[active] is not None else "未知"
            info_txt = f"{self._days[active]}｜收盤 {p_txt}｜融資 {m_txt}｜融券 {s_txt}"
        else:
            subj_lbl, active_seq = self._active_inst_values()
            mode_lbl = "累積" if self._inst_mode == "cumulative" else "單日"
            val_txt = _fmt_shares_to_lots(active_seq[active])
            f_txt = _fmt_shares_to_lots(self._foreign[active])
            t_txt = _fmt_shares_to_lots(self._trust[active])
            d_txt = _fmt_shares_to_lots(self._dealer[active])
            info_txt = f"{self._days[active]}｜收盤 {p_txt}｜{subj_lbl}{mode_lbl} {val_txt}｜外資 {f_txt}｜投信 {t_txt}｜自營 {d_txt}"
        painter.setFont(QFont("", 9))
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
        painter.drawText(
            QRectF(6.0, 2.0, float(self.width()) - 12.0, 18.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            info_txt,
        )
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.PenStyle.DashLine))
        if self._topic != "credit" and self._inst_mode == "daily":
            for card, _plot in self._inst_daily_panels():
                painter.drawLine(QPointF(xs[active], card.top() + 16.0), QPointF(xs[active], card.bottom() - 3.0))
        else:
            c_price, c_main, _rp, _rm = self._panel_rects()
            for card in (c_price, c_main):
                painter.drawLine(QPointF(xs[active], card.top() + 18.0), QPointF(xs[active], card.bottom() - 4.0))

    def _draw_panel_chrome(
        self,
        painter: QPainter,
        card_rect: QRectF,
        plot_rect: QRectF,
        title_txt: str,
    ) -> None:
        """繪製專業子圖外框、分隔左軸線與無重疊標題（標題置於繪圖區左上，與左軸數值分欄）。"""
        painter.setBrush(QColor(MIDNIGHT_ANALYST.surface_2))
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border_subtle), 1.0))
        painter.drawRoundedRect(card_rect, 6.0, 6.0)
        painter.setPen(QPen(QColor("#1e293b"), 1.0))
        painter.drawLine(QPointF(plot_rect.left(), card_rect.top() + 4.0), QPointF(plot_rect.left(), card_rect.bottom() - 4.0))
        painter.setFont(QFont("", 8, QFont.Weight.Bold))
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
        painter.drawText(
            QRectF(plot_rect.left() + 8.0, card_rect.top() + 2.0, plot_rect.width() - 16.0, 14.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            title_txt,
        )

    def _draw_price_track(
        self,
        painter: QPainter,
        r_price: QRectF,
        xs: list[float],
    ) -> None:
        painter.setFont(QFont("", 8))
        valid_p = [float(p) for p in self._prices if p is not None]
        if not valid_p:
            return
        pmin, pmax = min(valid_p), max(valid_p)
        pspan = max(1e-6, pmax - pmin)
        p_lo = pmin - pspan * 0.08
        p_hi = pmax + pspan * 0.08
        pspan = max(1e-6, p_hi - p_lo)
        painter.setPen(QPen(QColor("#172033"), 1))
        painter.drawLine(QPointF(r_price.left(), r_price.top()), QPointF(r_price.right(), r_price.top()))
        painter.drawLine(QPointF(r_price.left(), r_price.bottom()), QPointF(r_price.right(), r_price.bottom()))
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
        axis_w = r_price.left() - 12.0
        painter.drawText(QRectF(6.0, r_price.top() - 3.0, axis_w, 13.0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop, f"{pmax:,.0f}")
        painter.drawText(QRectF(6.0, r_price.bottom() - 10.0, axis_w, 13.0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, f"{pmin:,.0f}")

        ppath = QPainterPath()
        area = QPainterPath()
        started = False
        first_x = xs[0]
        last_x = xs[-1]
        for i, pv in enumerate(self._prices):
            if pv is None:
                continue
            yy = r_price.bottom() - ((float(pv) - p_lo) / pspan) * r_price.height()
            if not started:
                ppath.moveTo(xs[i], yy)
                area.moveTo(xs[i], r_price.bottom())
                area.lineTo(xs[i], yy)
                first_x = xs[i]
                started = True
            else:
                ppath.lineTo(xs[i], yy)
                area.lineTo(xs[i], yy)
            last_x = xs[i]
        if started:
            area.lineTo(last_x, r_price.bottom())
            area.lineTo(first_x, r_price.bottom())
            area.closeSubpath()
            fill_c = QColor("#e2e8f0")
            fill_c.setAlpha(28)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill_c)
            painter.drawPath(area)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#f8fafc"), 1.8))
            painter.drawPath(ppath)

    def _paint_static(self, painter: QPainter) -> None:
        left, right = self._x_bounds()
        w = right - left
        n = len(self._days)
        slot_w = w / max(1, n)
        xs = [left + slot_w * (i + 0.5) for i in range(n)]
        axis_w = left - 12.0

        # ── 模式 A：三大法人單日柱狀圖（收盤價 + 合計 + 外資 + 投信 + 自營，五軌共用時間軸）──
        if self._topic != "credit" and self._inst_mode == "daily":
            panels = self._inst_daily_panels()
            (c_price, r_price) = panels[0]
            self._draw_panel_chrome(painter, c_price, r_price, "收盤價（元）")
            self._draw_price_track(painter, r_price, xs)

            total_seq = self._total_inst_values()
            q_tag = "（降級）" if self._inst_quality == "degraded" else ""
            tracks: list[tuple[str, tuple[Decimal | None, ...] | list[Decimal | None]]] = [
                (f"合計（張）{q_tag}", total_seq),
                ("外資（張）", self._foreign),
                ("投信（張）", self._trust),
                ("自營（張）", self._dealer),
            ]
            bar_w = max(2.0, min(10.0, slot_w * 0.68))
            for idx, (lbl, seq) in enumerate(tracks):
                card_r, plot_r = panels[idx + 1]
                self._draw_panel_chrome(painter, card_r, plot_r, lbl)
                lots = [float(v) / 1000.0 if v is not None else None for v in seq]
                valid_i = [v for v in lots if v is not None]
                if not valid_i:
                    continue
                imin = min(min(valid_i), 0.0)
                imax = max(max(valid_i), 0.0)
                ispan = max(1.0, imax - imin)
                i_lo = imin - ispan * 0.08
                i_hi = imax + ispan * 0.08
                ispan = max(1.0, i_hi - i_lo)
                y_zero = plot_r.bottom() - ((0.0 - i_lo) / ispan) * plot_r.height()

                painter.setPen(QPen(QColor("#172033"), 1))
                painter.drawLine(QPointF(plot_r.left(), plot_r.top()), QPointF(plot_r.right(), plot_r.top()))
                painter.drawLine(QPointF(plot_r.left(), plot_r.bottom()), QPointF(plot_r.right(), plot_r.bottom()))
                painter.setPen(QPen(QColor("#475569"), 1, Qt.PenStyle.DashLine))
                painter.drawLine(QPointF(plot_r.left(), y_zero), QPointF(plot_r.right(), y_zero))

                painter.setFont(QFont("", 8))
                painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
                painter.drawText(QRectF(6.0, plot_r.top() - 3.0, axis_w, 13.0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop, f"{imax:,.0f}")
                painter.drawText(QRectF(6.0, plot_r.bottom() - 10.0, axis_w, 13.0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, f"{imin:,.0f}")

                painter.setPen(Qt.PenStyle.NoPen)
                for i, iv in enumerate(lots):
                    if iv is None:
                        continue
                    yy = plot_r.bottom() - ((iv - i_lo) / ispan) * plot_r.height()
                    top_y = min(y_zero, yy)
                    bar_h = max(1.2, abs(yy - y_zero))
                    painter.setBrush(QColor("#ef4444" if iv >= 0.0 else "#22c55e"))
                    painter.drawRect(QRectF(xs[i] - bar_w * 0.5, top_y, bar_w, bar_h))

            bottom_card = panels[-1][0]
            stride = max(1, n // 6)
            painter.setFont(QFont("", 8))
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            for i in range(0, n, stride):
                painter.drawText(QRectF(xs[i] - 24.0, bottom_card.bottom() + 4.0, 48.0, 16.0), Qt.AlignmentFlag.AlignCenter, self._days[i][5:])
            if (n - 1) % stride != 0:
                painter.drawText(QRectF(xs[-1] - 24.0, bottom_card.bottom() + 4.0, 48.0, 16.0), Qt.AlignmentFlag.AlignCenter, self._days[-1][5:])
            return

        # ── 模式 B：雙面板（收盤價 + 法人累積四線 / 融資融券）──
        c_price, c_main, r_price, r_main = self._panel_rects()
        if self._topic == "credit":
            main_title = "融資與融券餘額（左軸融資／右軸融券，單位：張）"
            if self._credit_quality == "degraded":
                main_title += "（降級）"
        else:
            main_title = "三大法人區間累積買賣超（張）"
            if self._inst_quality == "degraded":
                main_title += "（降級）"

        self._draw_panel_chrome(painter, c_price, r_price, "收盤價（元）")
        self._draw_panel_chrome(painter, c_main, r_main, main_title)
        self._draw_price_track(painter, r_price, xs)

        if self._topic != "credit":
            legend_items = [("合計", "#f43f5e"), ("外資", "#38bdf8"), ("投信", "#a78bfa"), ("自營", "#fbbf24")]
            painter.setFont(QFont("", 8))
            lx = c_main.right() - 12.0
            ly = c_main.top() + 9.5
            for lbl_txt, hex_c in reversed(legend_items):
                tw = painter.fontMetrics().horizontalAdvance(lbl_txt)
                lx -= tw
                painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
                painter.drawText(QRectF(lx, c_main.top() + 2.0, tw + 2.0, 14.0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, lbl_txt)
                lx -= 13.0
                painter.setPen(QPen(QColor(hex_c), 2.0))
                painter.drawLine(QPointF(lx, ly), QPointF(lx + 9.0, ly))
                lx -= 10.0

        painter.setFont(QFont("", 8))
        if self._topic != "credit":
            _, total_seq = self._active_inst_values()
            tot_cum_lots = [float(v) / 1000.0 if v is not None else None for v in total_seq]
            f_cum_lots = [float(v) / 1000.0 if v is not None else None for v in self._foreign_cum]
            t_cum_lots = [float(v) / 1000.0 if v is not None else None for v in self._trust_cum]
            d_cum_lots = [float(v) / 1000.0 if v is not None else None for v in self._dealer_cum]
            all_vals = [
                v for seq in (tot_cum_lots, f_cum_lots, t_cum_lots, d_cum_lots)
                for v in seq if v is not None
            ]
            if all_vals:
                imin = min(min(all_vals), 0.0)
                imax = max(max(all_vals), 0.0)
                ispan = max(1.0, imax - imin)
                i_lo = imin - ispan * 0.08
                i_hi = imax + ispan * 0.08
                ispan = max(1.0, i_hi - i_lo)
                y_zero = r_main.bottom() - ((0.0 - i_lo) / ispan) * r_main.height()

                painter.setPen(QPen(QColor("#172033"), 1))
                painter.drawLine(QPointF(r_main.left(), r_main.top()), QPointF(r_main.right(), r_main.top()))
                painter.drawLine(QPointF(r_main.left(), r_main.bottom()), QPointF(r_main.right(), r_main.bottom()))
                painter.setPen(QPen(QColor("#475569"), 1, Qt.PenStyle.DashLine))
                painter.drawLine(QPointF(r_main.left(), y_zero), QPointF(r_main.right(), y_zero))
                painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
                painter.drawText(QRectF(6.0, r_main.top() - 3.0, axis_w, 13.0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop, f"{imax:,.0f}")
                painter.drawText(QRectF(6.0, r_main.bottom() - 10.0, axis_w, 13.0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, f"{imin:,.0f}")

                for seq, hex_c, width_px in (
                    (f_cum_lots, "#38bdf8", 1.8),
                    (t_cum_lots, "#a78bfa", 1.8),
                    (d_cum_lots, "#fbbf24", 1.8),
                    (tot_cum_lots, "#f43f5e", 2.2),
                ):
                    cpath = QPainterPath()
                    started = False
                    for i, iv in enumerate(seq):
                        if iv is None:
                            continue
                        yy = r_main.bottom() - ((iv - i_lo) / ispan) * r_main.height()
                        if not started:
                            cpath.moveTo(xs[i], yy)
                            started = True
                        else:
                            cpath.lineTo(xs[i], yy)
                    if started:
                        painter.setBrush(Qt.BrushStyle.NoBrush)
                        painter.setPen(QPen(QColor(hex_c), width_px))
                        painter.drawPath(cpath)
        else:
            valid_m = [float(v) for v in self._margin if v is not None]
            if valid_m:
                mmin, mmax = min(valid_m), max(valid_m)
                mspan = max(1.0, mmax - mmin)
                painter.setPen(QColor("#2dd4bf"))
                painter.drawText(QRectF(6.0, r_main.top() - 4.0, 62.0, 14.0), Qt.AlignmentFlag.AlignRight, f"{mmax:,.0f}")
                painter.drawText(QRectF(6.0, r_main.bottom() - 10.0, 62.0, 14.0), Qt.AlignmentFlag.AlignRight, f"{mmin:,.0f}")
                mpath = QPainterPath()
                marea = QPainterPath()
                started = False
                fx = xs[0]
                lx = xs[-1]
                for i, mv in enumerate(self._margin):
                    if mv is None:
                        continue
                    yy = r_main.bottom() - ((float(mv) - mmin) / mspan) * r_main.height()
                    if not started:
                        mpath.moveTo(xs[i], yy)
                        marea.moveTo(xs[i], r_main.bottom())
                        marea.lineTo(xs[i], yy)
                        fx = xs[i]
                        started = True
                    else:
                        mpath.lineTo(xs[i], yy)
                        marea.lineTo(xs[i], yy)
                    lx = xs[i]
                if started:
                    marea.lineTo(lx, r_main.bottom())
                    marea.lineTo(fx, r_main.bottom())
                    marea.closeSubpath()
                    mfill = QColor("#2dd4bf")
                    mfill.setAlpha(42)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(mfill)
                    painter.drawPath(marea)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.setPen(QPen(QColor("#2dd4bf"), 1.8))
                    painter.drawPath(mpath)

            valid_s = [float(v) for v in self._short if v is not None]
            if valid_s:
                smin, smax = min(valid_s), max(valid_s)
                sspan = max(1.0, smax - smin)
                painter.setPen(QColor("#c084fc"))
                painter.drawText(QRectF(r_main.right() + 6.0, r_main.top() - 4.0, 64.0, 14.0), Qt.AlignmentFlag.AlignLeft, f"{smax:,.0f}")
                painter.drawText(QRectF(r_main.right() + 6.0, r_main.bottom() - 10.0, 64.0, 14.0), Qt.AlignmentFlag.AlignLeft, f"{smin:,.0f}")
                spath = QPainterPath()
                started = False
                for i, sv in enumerate(self._short):
                    if sv is None:
                        continue
                    yy = r_main.bottom() - ((float(sv) - smin) / sspan) * r_main.height()
                    if not started:
                        spath.moveTo(xs[i], yy)
                        started = True
                    else:
                        spath.lineTo(xs[i], yy)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor("#c084fc"), 1.6, Qt.PenStyle.DashLine))
                painter.drawPath(spath)

        # 統一底部 X 軸日期刻度
        stride = max(1, n // 6)
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
        for i in range(0, n, stride):
            painter.drawText(QRectF(xs[i] - 24.0, c_main.bottom() + 4.0, 48.0, 16.0), Qt.AlignmentFlag.AlignCenter, self._days[i][5:])
        if (n - 1) % stride != 0:
            painter.drawText(QRectF(xs[-1] - 24.0, c_main.bottom() + 4.0, 48.0, 16.0), Qt.AlignmentFlag.AlignCenter, self._days[-1][5:])


class TdccShareholdingChartWidget(_StaticPixmapCacheMixin, QWidget):
    """集保大戶 vs 散戶比例（近 N 週）局部聚焦雙軸＋單週增減柱＋滑鼠 hover 即時數值。"""

    def __init__(self, rows: Sequence[Mapping[str, object]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._init_static_cache()
        self._rows = tuple(rows)
        self._hover_idx: int | None = None
        self.setMinimumHeight(176)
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

    def _cache_version_key(self) -> tuple[object, ...]:
        return (
            self._cache_generation,
            len(self._rows),
            str(self._rows[-1].get("decision_date") or "") if self._rows else "",
        )

    def paintEvent(self, _event) -> None:  # noqa: N802
        if not self._rows:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "尚無集保週序列")
            return
        self._paint_cached(self._paint_static, self._paint_overlay)

    def _paint_static(self, painter: QPainter) -> None:
        if not self._rows:
            return
        left, right = self._x_bounds()
        w = right - left
        n = len(self._rows)
        slot_w = w / max(1, n)
        xs = [left + slot_w * (i + 0.5) for i in range(n)]

        large = [float((_to_decimal(r.get("large_holder_ratio_bp")) or Decimal("0")) / Decimal("100")) for r in self._rows]
        retail = [float((_to_decimal(r.get("retail_holder_ratio_bp")) or Decimal("0")) / Decimal("100")) for r in self._rows]

        usable_h = max(92.0, float(self.height()) - 46.0)
        r_large = QRectF(left, 22.0, w, usable_h * 0.45)
        r_retail = QRectF(left, r_large.bottom() + 22.0, w, usable_h * 0.37)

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
                painter.setBrush(QColor(line_hex))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(QPointF(xs[i], yy), 2.2, 2.2)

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

    def _paint_overlay(self, painter: QPainter) -> None:
        if not self._rows:
            return
        left, right = self._x_bounds()
        w = right - left
        n = len(self._rows)
        active = self._hover_idx if self._hover_idx is not None else n - 1
        slot_w = w / max(1, n)
        xs = [left + slot_w * (i + 0.5) for i in range(n)]
        large = [float((_to_decimal(r.get("large_holder_ratio_bp")) or Decimal("0")) / Decimal("100")) for r in self._rows]
        retail = [float((_to_decimal(r.get("retail_holder_ratio_bp")) or Decimal("0")) / Decimal("100")) for r in self._rows]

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

        usable_h = max(92.0, float(self.height()) - 46.0)
        r_large = QRectF(left, 22.0, w, usable_h * 0.45)
        r_retail = QRectF(left, r_large.bottom() + 22.0, w, usable_h * 0.37)
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(xs[active], r_large.top()), QPointF(xs[active], r_retail.bottom()))
        for band, vals, line_hex in ((r_large, large, MIDNIGHT_ANALYST.accent), (r_retail, retail, "#f59e0b")):
            vmin, vmax = min(vals), max(vals)
            pad = max(0.05, (vmax - vmin) * 0.25)
            lo, hi = vmin - pad, vmax + pad
            span = max(0.1, hi - lo)
            yy = band.bottom() - ((vals[active] - lo) / span) * band.height()
            painter.setBrush(QColor(line_hex))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(xs[active], yy), 3.6, 3.6)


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


class TdccTierComparisonWidget(_StaticPixmapCacheMixin, QWidget):
    """集保 15 級距結構對照條：千張大戶 vs 百張中實戶 vs 10 張以下散戶（含近 4 週變化）。"""

    def __init__(self, rows: Sequence[Mapping[str, object]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._init_static_cache()
        self._rows = tuple(rows)
        self.setMinimumHeight(158)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def _cache_version_key(self) -> tuple[object, ...]:
        return (
            self._cache_generation,
            len(self._rows),
            str(self._rows[-1].get("decision_date") or "") if self._rows else "",
        )

    def paintEvent(self, _event) -> None:  # noqa: N802
        if not self._rows:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "尚無集保級距資料")
            return
        self._paint_cached(self._paint_static)

    def _paint_static(self, painter: QPainter) -> None:
        if not self._rows:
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
        kpi_row = self._flow_kpis = QGridLayout()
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
        self._flow_cards = (c1, c2, c3, c4)
        root.addLayout(kpi_row)

        # 中段：左 65% 三列共用時間軸圖 + 右 35% 集保雙線圖 & 主力分點前 5
        mid = self._flow_charts = QHBoxLayout()
        mid.setSpacing(8)

        sync_card = _card_frame("flowsSyncChartCard", self)
        sync_layout = QVBoxLayout(sync_card)
        sync_layout.setContentsMargins(10, 8, 10, 8)
        sync_layout.setSpacing(4)
        sync_hdr = QHBoxLayout()
        sync_title = QLabel("籌碼共用時間軸", sync_card)
        sync_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 700; border: none;")
        sync_hdr.addWidget(sync_title)
        sync_hdr.addStretch(1)
        sync_chart = SynchronizedFlowsChartWidget(
            price_points=price_points,
            inst_rows=inst_history,
            credit_rows=credit_history,
            parent=sync_card,
        )
        topic_group = QButtonGroup(sync_card)
        topic_group.setExclusive(True)
        for topic_key, topic_lbl in (("inst", "三大法人買賣超"), ("credit", "融資與融券")):
            tp_btn = QPushButton(topic_lbl, sync_card)
            tp_btn.setObjectName(f"flowsTopicTab_{topic_key}")
            tp_btn.setCheckable(True)
            tp_btn.setChecked(topic_key == "inst")
            tp_btn.setFixedHeight(22)
            tp_btn.setStyleSheet(
                f"QPushButton {{ padding: 1px 10px; font-size: 8.5pt; border-radius: 10px; "
                f"color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_2}; }}"
                f"QPushButton:checked {{ color: {MIDNIGHT_ANALYST.text_primary}; "
                f"background: {MIDNIGHT_ANALYST.accent}; font-weight: 700; }}"
            )
            topic_group.addButton(tp_btn)
            sync_hdr.addWidget(tp_btn)
        sync_layout.addLayout(sync_hdr)

        ctrl_row = QHBoxLayout()
        ctrl_row.setContentsMargins(0, 0, 0, 0)
        ctrl_row.setSpacing(4)
        win_group = QButtonGroup(sync_card)
        win_group.setExclusive(True)
        for win_key in ("1M", "3M", "6M", "1Y"):
            wb = QPushButton(win_key, sync_card)
            wb.setObjectName(f"flowsWindow_{win_key}")
            wb.setCheckable(True)
            wb.setFixedHeight(22)
            wb.setChecked(win_key == "6M")
            wb.setStyleSheet(
                f"QPushButton {{ padding: 1px 8px; font-size: 8.5pt; border-radius: 10px; "
                f"color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_2}; }}"
                f"QPushButton:checked {{ color: {MIDNIGHT_ANALYST.text_primary}; "
                f"background: {MIDNIGHT_ANALYST.accent}; font-weight: 700; }}"
            )
            def _on_win(_c=False, k=win_key) -> None:
                sync_chart.set_window(k)
                sync_title.setText(f"籌碼共用時間軸（近 {len(sync_chart._days)} 個交易日）")
            wb.clicked.connect(_on_win)
            win_group.addButton(wb)
            ctrl_row.addWidget(wb)

        ctrl_row.addStretch(1)
        inst_mode_btn = QPushButton("切換累積曲線", sync_card)
        inst_mode_btn.setObjectName("flowsInstModeToggle")
        inst_mode_btn.setCheckable(True)
        inst_mode_btn.setChecked(False)
        inst_mode_btn.setFixedHeight(22)
        def _on_mode(checked: bool) -> None:
            sync_chart.set_inst_mode("cumulative" if checked else "daily")
            inst_mode_btn.setText("切換單日柱狀" if checked else "切換累積曲線")
        inst_mode_btn.toggled.connect(_on_mode)
        ctrl_row.addWidget(inst_mode_btn)

        def _on_topic(btn: QPushButton) -> None:
            is_inst = btn.objectName() == "flowsTopicTab_inst"
            sync_chart.set_topic("inst" if is_inst else "credit")
            inst_mode_btn.setVisible(is_inst)
        topic_group.buttonClicked.connect(_on_topic)

        sync_title.setText(f"籌碼共用時間軸（近 {len(sync_chart._days)} 個交易日）")
        sync_layout.addLayout(ctrl_row)
        sync_layout.addWidget(sync_chart)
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
        top5_buy_pct = (top5_buy_sum / total_buy_vol * 100.0) if (total_buy_vol > 0 and buys) else None
        diff_color = MIDNIGHT_ANALYST.market_up if broker_diff < 0 else (
            MIDNIGHT_ANALYST.market_down if broker_diff > 0 else MIDNIGHT_ANALYST.text_muted
        )
        diff_hint = "偏集中" if broker_diff < 0 else ("偏分散" if broker_diff > 0 else "持平")

        conc_box = QFrame(broker_card)
        conc_box.setObjectName("flowsBrokerSummaryBanner")
        conc_box.setStyleSheet(
            f"QFrame#flowsBrokerSummaryBanner {{ background-color: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 6px; }}"
        )
        conc_box_layout = QVBoxLayout(conc_box)
        conc_box_layout.setContentsMargins(10, 6, 10, 6)
        conc_box_layout.setSpacing(2)

        conc_lbl = QLabel(
            f"<span style='color:{MIDNIGHT_ANALYST.market_up}; font-size:15px; font-weight:700;'>買 {buy_brokers} 家</span>"
            f"&nbsp;&nbsp;<span style='color:{MIDNIGHT_ANALYST.text_muted}; font-size:12px;'>vs</span>&nbsp;&nbsp;"
            f"<span style='color:{MIDNIGHT_ANALYST.market_down}; font-size:15px; font-weight:700;'>賣 {sell_brokers} 家</span>",
            conc_box,
        )
        conc_lbl.setTextFormat(Qt.TextFormat.RichText)
        conc_lbl.setStyleSheet("border: none; background: transparent;")
        conc_box_layout.addWidget(conc_lbl)

        sub_parts = [
            f"家數差 <span style='color:{diff_color}; font-weight:700;'>{broker_diff:+d}（{diff_hint}）</span>"
        ]
        if top5_buy_pct is not None:
            sub_parts.append(
                f"前 5 買超佔總買 <span style='color:{MIDNIGHT_ANALYST.text_primary}; font-weight:700;'>{top5_buy_pct:.1f}%</span>"
            )
        conc_sub = QLabel("｜".join(sub_parts), conc_box)
        conc_sub.setTextFormat(Qt.TextFormat.RichText)
        conc_sub.setWordWrap(True)
        conc_sub.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; border: none; background: transparent;")
        conc_box_layout.addWidget(conc_sub)

        broker_layout.addWidget(conc_box)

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
            tl_row = QGridLayout()
            tl_row.setSpacing(10)
            for index, ev in enumerate(events[:6]):
                raw_type = str(getattr(ev, "event_type", "") or "").strip()
                cn_label = _EVENT_TYPE_LABELS.get(raw_type, raw_type or "事件")
                ev_date = str(getattr(ev, "event_date", "") or getattr(ev, "decision_date", "") or "日期未標")
                chip = QLabel(f"● {cn_label}\n{ev_date}", ev_card)
                chip.setToolTip(f"事件代碼：{raw_type}\n日期：{ev_date}")
                chip.setStyleSheet(
                    f"background-color: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_primary};"
                    f" border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 6px; padding: 4px 8px; font-size: 10px;"
                )
                chip.setWordWrap(True)
                tl_row.addWidget(chip, index // 3, index % 3)
            ev_layout.addLayout(tl_row)
        else:
            ev_layout.addWidget(_muted("目前沒有此股的事件證據紀錄。", ev_card, 11))
        root.addWidget(ev_card)
        self._flow_compact: bool | None = None
        self._arrange_flows(self.width())

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._arrange_flows(event.size().width())

    def _arrange_flows(self, width: int) -> None:
        # 依報告可用寬度重排，保留圖表期間、選取及已載入資料。
        compact = width < 850
        if compact == self._flow_compact:
            return
        self._flow_compact = compact
        columns = 2 if compact else 4
        for index, card in enumerate(self._flow_cards):
            self._flow_kpis.removeWidget(card)
            self._flow_kpis.addWidget(card, index // columns, index % columns)
            self._flow_kpis.setColumnStretch(index, int(index < columns))
        self._flow_charts.setDirection(
            QBoxLayout.Direction.TopToBottom if compact else QBoxLayout.Direction.LeftToRight
        )
        self._flow_charts.setStretch(0, 0 if compact else 13)
        self._flow_charts.setStretch(1, 0 if compact else 7)
