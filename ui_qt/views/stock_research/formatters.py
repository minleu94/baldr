"""個股研究報告純呈現與格式化輔助函式（不含 Qt 元件或報告讀取 IO）。"""

from __future__ import annotations

import calendar
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
import re
from typing import Any

from app_module.research_result_presentation import (
    build_stock_research_event_table,
    is_research_data_limitation,
    research_limitation_text,
    research_risk_text,
)
from app_module.research_session import (
    ResearchStockContextDTO,
    format_research_workflow_path,
)
from app_module.stock_research_chart_payload import StockChartPayloadDTO
from app_module.stock_research_report_dtos import (
    ReportSectionStatus,
    StockAdviceSnapshotDTO,
    StockEvidenceEventDTO,
    StockFundamentalObservationDTO,
    StockMetricDTO,
    StockPricePointDTO,
    StockReportSourceDTO,
    StockResearchReportDTO,
)
from ui_qt.status_vocabulary import status_detail, status_label
from ui_qt.stock_research_visuals import ResearchVisualGroup
from ui_qt.widgets.stock_price_chart import (
    _chart_moving_average_text,
    _ohlc_point_completeness_text,
    _price_chart_range_text,
)


def _monthly_revenue_rows_have_visible_chart(
    rows: Sequence[StockFundamentalObservationDTO],
    rendered_groups: Sequence[ResearchVisualGroup],
) -> bool:
    """只在唯一可見月營收柱圖逐列對應原表時收合原表。"""

    column_groups = tuple(group for group in rendered_groups if group.chart_kind == "column")
    if not rows or len(column_groups) != 1:
        return False

    def value_identity(value: Decimal | None) -> Decimal | None:
        return value if isinstance(value, Decimal) and value.is_finite() else None

    table_rows = Counter((row.period, value_identity(row.value)) for row in rows)
    chart_points = Counter(
        (point.label, value_identity(point.value)) for point in column_groups[0].points
    )
    return bool(table_rows) and table_rows == chart_points


def _quality_label(value: str, *, dimension: str = "data") -> str:
    labels = {
        "available": "可用",
        "observed": "已觀測",
        "partial": "部分可用",
        "stale": "過期",
        "fresh": "新鮮",
        "not_applicable": "不適用（該市場無此股估值列）",
        "error": "讀取失敗",
        "estimated": "估計",
        "info": "讀取中",
        "warning": "注意",
    }
    raw = getattr(value, "value", value)
    token = str(raw if raw is not None else "unknown").strip() or "unknown"
    shared_label = status_label(value, dimension=dimension)
    if shared_label != token:
        return shared_label
    local_label = labels.get(token.lower())
    return local_label if local_label is not None else shared_label


def _daily_status_text(value: object) -> str:
    """日常卡片只顯示現有詞彙；未知原碼留在可展開提示。"""
    label = status_label(value)
    raw = getattr(value, "value", value)
    token = str(raw if raw is not None else "unknown").strip() or "unknown"
    return label if label != token else "狀態待確認"


def _source_frequency_text(
    sources: Sequence[StockReportSourceDTO], source_ids: Sequence[str],
) -> str:
    """只在來源身份與頻率唯一時顯示頻率；缺資料不推測更新週期。"""
    requested_ids = {str(source_id).strip() for source_id in source_ids if str(source_id).strip()}
    matched = tuple(source for source in sources if source.source_id in requested_ids)
    frequencies = {source.frequency.strip() for source in matched if source.frequency.strip()}
    if len(requested_ids) > 1 or len(frequencies) > 1:
        return "待核對"
    if not frequencies:
        return "未知"
    raw = next(iter(frequencies))
    normalized = raw.casefold().replace("_", "-").replace(" ", "-")
    labels = {
        "daily": "每日",
        "day": "每日",
        "weekly": "每週",
        "week": "每週",
        "monthly": "每月",
        "month": "每月",
        "quarterly": "每季",
        "quarter": "每季",
        "yearly": "每年",
        "annual": "每年",
        "year": "每年",
    }
    return labels.get(normalized, raw)


def _summary_metric_payload(
    metrics: Sequence[StockMetricDTO], missing_text: str, *, include_all: bool = False,
) -> tuple[str, str, str, str]:
    """同一面向只並列同來源同資料日原值；身份有歧義時不挑一列代表。"""
    if not metrics:
        return missing_text, "資料日未知", "缺件", ""
    identities = {(item.source_id, item.data_as_of, item.unit) for item in metrics}
    details = "\n".join(
        f"{item.label}｜來源 {item.source_id or '未知'}｜資料日 {item.data_as_of or '未知'}｜"
        f"單位 {item.unit or '未知'}｜可得時間 {item.available_at or '未知'}｜"
        f"{status_detail(item.quality)}"
        for item in metrics
    )
    if len(identities) != 1 or any(not source or not day or not unit for source, day, unit in identities):
        return "來源、日期或單位不一致；摘要保留未知", "來源／資料日／單位待核對", "待核對", details
    _source, day, _unit = next(iter(identities))
    observed = tuple(item for item in metrics if item.value is not None)
    if not observed:
        return "沒有可用原值", f"資料日 {day}", _daily_status_text(metrics[0].quality), details
    shown = tuple(f"{item.label}：{_metric_text(item)}" for item in (observed if include_all else observed[:2]))
    if len(observed) > 2 and not include_all:
        shown += (f"另有 {len(observed) - 2} 項原值，請看章節",)
    states = {_daily_status_text(item.quality) for item in observed}
    state = next(iter(states)) if len(states) == 1 else "狀態不同"
    return "\n".join(shown), f"資料日 {day}", state, details


def _flow_facet_summary_metrics(
    title: str, metrics: Sequence[StockMetricDTO],
) -> tuple[StockMetricDTO, ...]:
    """選取總覽與籌碼面向摘要共用的原始欄位。"""
    preferred_keys = {
        "法人": ("foreign_investor_net", "investment_trust_net", "dealer_net"),
        "信用": ("margin_balance", "short_balance"),
        "集保": (
            "large_holder_ratio_bp", "retail_holder_ratio_bp", "dispersion_index_bp",
        ),
    }.get(title)
    if preferred_keys is None:
        return tuple(metrics)
    selected = tuple(item for item in metrics if item.key in preferred_keys)
    if selected:
        return selected
    if title == "集保":
        return tuple(item for item in metrics if item.key == "shareholding_tiers")
    return ()


def _latest_monthly_revenue_observation(
    fundamentals: Sequence[StockFundamentalObservationDTO],
) -> tuple[StockFundamentalObservationDTO | None, bool]:
    """只取單一、已核期間基礎組別中 YYYY-MM 最大的原觀測。"""
    monthly_rows = tuple(
        item for item in fundamentals
        if item.kind == "monthly_revenue" and item.metric_name != "revenue_yoy_comparator"
    )
    if not monthly_rows:
        return None, False
    candidates = tuple(
        item for item in monthly_rows
        if item.metric_name.strip()
        and item.source_id.strip()
        and item.source_version.strip()
        and item.market.strip()
        and item.unit.strip()
        and item.basis_verified is True
        and item.period_basis.strip()
        and len(item.period) == 7
        and item.period[4] == "-"
        and item.period[:4].isdigit()
        and item.period[5:].isdigit()
        and 1 <= int(item.period[5:]) <= 12
    )
    if not candidates:
        return None, True
    groups: dict[tuple[str, str, str, str, str], list[StockFundamentalObservationDTO]] = {}
    for item in candidates:
        identity = (
            item.metric_name, item.source_id,
            item.market, item.unit, item.period_basis,
        )
        groups.setdefault(identity, []).append(item)
    if not groups:
        return None, False
    if len(groups) != 1:
        return None, True
    rows = next(iter(groups.values()))
    latest_period = max(item.period for item in rows)
    latest_rows = tuple(item for item in rows if item.period == latest_period)
    latest_values = {
        (item.value, item.value_text, item.as_of_date, item.announced_date, item.available_at,
         item.source_snapshot_hash, item.quality)
        for item in latest_rows
    }
    if len(latest_values) != 1:
        return None, True
    return latest_rows[0], False


def _summary_question_prefix(key: str) -> str:
    return {
        "evidence": "主要證據／資料日：",
        "change": "較前變化：",
        "risk": "主要風險／反證：",
        "sufficiency": "資料是否足夠：",
    }.get(key, "")


def _summary_question_missing_text(key: str) -> str:
    return {
        "evidence": "目前沒有可核對的證據列。",
        "change": "目前沒有足夠原值比較前後變化。",
        "risk": "目前沒有可呈現的風險列；不代表風險不存在。",
        "sufficiency": "完整度與限制請查看資料稽核。",
    }.get(key, "尚未提供可核對內容。")


def _short_summary_question(value: str) -> str:
    text = str(value).strip()
    if not text:
        return "尚未提供可核對內容。"
    limit = 56
    if len(text) <= limit:
        return text
    min_cut = int(limit * 0.55)
    search_window = text[: limit + 1]
    # 優先於語句邊界標點／空白處截斷，避免從詞彙中段生硬切開
    cut_index = max((search_window.rfind(sep) for sep in ("。", "；", ";", "、", "，", ",", " ")), default=-1)
    if cut_index >= min_cut:
        trimmed = text[:cut_index].rstrip("。；;、，, ")
        if trimmed:
            return trimmed + "…（展開可讀全文）"
    return text[:limit].rstrip("。；;、，, ") + "…（展開可讀全文）"


def _quality_detail(value: object, *, dimension: str = "data") -> str:
    label = _quality_label(value, dimension=dimension)
    shared_label = status_label(value, dimension=dimension)
    if label == shared_label:
        return status_detail(value, dimension=dimension)
    raw = getattr(value, "value", value)
    raw_text = str(raw if raw is not None else "unknown").strip() or "unknown"
    return f"{label}（原始狀態：{raw_text}）"


def _market_status_label(value: object, local_labels: dict[str, str]) -> str:
    raw = getattr(value, "value", value)
    token = str(raw if raw is not None else "unknown").strip() or "unknown"
    local_label = local_labels.get(token.lower())
    if local_label is not None:
        return local_label
    dimension = (
        "event"
        if token.lower()
        in {"waiting_for_time", "not_due", "market_closed", "skipped_market_closed", "skipped_non_trading_day"}
        else "data"
    )
    shared_label = status_label(value, dimension=dimension)
    return shared_label if shared_label != token else f"未知狀態（{token}）"


def _quality_tone(value: str) -> str:
    token = str(value).lower()
    if token in {"available", "observed", "fresh"}:
        return "observed"
    if token in {"partial", "stale", "degraded", "estimated", "warning"}:
        return "warning"
    if token in {"missing", "error", "failed", "unavailable"}:
        return "missing"
    return "info"


def _summary_facet_quality_tone(
    metrics: Sequence[StockMetricDTO], required_keys: Sequence[str],
) -> str:
    """Highlight partial/degraded summary evidence without changing its values."""
    if not metrics:
        return "missing"
    available = tuple(item for item in metrics if item.value is not None)
    if not available:
        return "missing"
    missing_required = any(
        not any(item.key == key and item.value is not None for item in metrics)
        for key in required_keys
    )
    tones = {_quality_tone(item.quality) for item in available}
    if missing_required or len(available) < len(metrics) or tones & {"warning", "missing"}:
        return "warning"
    return "info" if "info" in tones else "observed"


def _decimal_text(value: Decimal | None) -> str:
    if value is None:
        return "—"
    return f"{value:,.2f}"


def _position_read_status(value: str, *, raw_value: str = "") -> str:
    token = str(value or "").strip()
    if not token:
        return "未提供"
    if any("\u4e00" <= character <= "\u9fff" for character in token):
        raw = str(raw_value or "").strip()
        return f"{token}（{raw}）" if raw and raw.lower() not in token.lower() else token
    labels = {
        "healthy": "健康",
        "available": "可用",
        "watch": "待檢視",
        "reduce_candidate": "減碼候選（研究狀態）",
        "exit_candidate": "退出候選（研究狀態）",
        "closed": "已結束",
        "unknown": "未知",
        "unavailable": "不可用",
        "missing": "缺少資料",
        "partial": "部分資料",
        "error": "讀取錯誤",
    }
    label = labels.get(token.lower())
    if label is None:
        return f"未知狀態（{token}）"
    return f"{label}（{token}）"


def _integer_text(value: int | None) -> str:
    return "—" if value is None else f"{value:,}"


def _chart_decimal_text(value: Decimal | None) -> str:
    return _decimal_text(value) if value is not None else "未知"


def _chart_price_display_text(value: Decimal | None) -> str:
    """價格表用兩位小數快速掃讀；資料列提示仍保留完整 Decimal 原值。"""

    return _chart_moving_average_text(value)


def _technical_metric_text(metric: StockMetricDTO) -> str:
    if metric.key.upper() not in {"MA20", "MA60"} or metric.value is None:
        return _metric_text(metric)
    number = _chart_moving_average_text(metric.value)
    value = number + (f" {metric.unit}" if metric.unit else "")
    note = str(metric.value_text or "").strip()
    return f"{value}（{note}）" if note else value


def _price_point_source_tooltip(point: StockPricePointDTO) -> str:
    return "\n".join(
        (
            f"來源：{point.source_id or '未知'}",
            f"可得時間：{point.available_at or '未知（來源未提供）'}",
            f"資料列 SHA-256：{point.source_snapshot_hash or '未知'}",
            f"OHLC 完整度：{_ohlc_point_completeness_text(point)}",
            f"資料列品質：{point.quality or '未知'}（與 OHLC 欄位完整度分開判讀）",
        )
    )


def _slice_points_for_window(
    points: Sequence[StockPricePointDTO],
    window_key: str,
) -> tuple[StockPricePointDTO, ...]:
    """依 3M / 6M / 1Y / 3Y / ALL 視窗切割同源價格序列。"""
    normalized = tuple(points)
    if not normalized or window_key == "ALL":
        return normalized
    months_map = {"3M": 3, "6M": 6, "1Y": 12, "3Y": 36}
    months = months_map.get(window_key)
    if months is None:
        return normalized
    try:
        end = max(date.fromisoformat(point.data_date) for point in normalized)
    except (TypeError, ValueError):
        return normalized
    month_ordinal = end.year * 12 + end.month - 1 - months
    year, month_index = divmod(month_ordinal, 12)
    month = month_index + 1
    day = min(end.day, calendar.monthrange(year, month)[1])
    threshold = date(year, month, day).isoformat()
    visible = tuple(point for point in normalized if point.data_date >= threshold)
    return visible or normalized[-1:]


def _aggregate_weekly_price_points(
    points: Sequence[StockPricePointDTO],
    *,
    threshold_bars: int = 350,
) -> tuple[tuple[StockPricePointDTO, ...], bool]:
    """當可見 K 棒超過 threshold_bars 時，依 ISO 週彙總為週 K 線以維持可讀性。"""
    normalized = tuple(points)
    if len(normalized) <= threshold_bars:
        return normalized, False
    buckets: dict[tuple[int, int], list[StockPricePointDTO]] = {}
    for pt in normalized:
        try:
            iso = date.fromisoformat(pt.data_date).isocalendar()
            key = (iso.year, iso.week)
        except (TypeError, ValueError):
            return normalized, False
        buckets.setdefault(key, []).append(pt)
    weekly: list[StockPricePointDTO] = []
    for _key in sorted(buckets):
        grp = buckets[_key]
        first, last = grp[0], grp[-1]
        opens = [p.open_price for p in grp if p.open_price is not None]
        highs = [p.high_price for p in grp if p.high_price is not None]
        lows = [p.low_price for p in grp if p.low_price is not None]
        vols = [p.volume for p in grp if p.volume is not None]
        turns = [p.turnover for p in grp if p.turnover is not None]
        weekly.append(
            StockPricePointDTO(
                data_date=last.data_date,
                open_price=opens[0] if opens else None,
                high_price=max(highs) if highs else None,
                low_price=min(lows) if lows else None,
                close_price=last.close_price,
                volume=sum(vols) if vols else None,
                turnover=sum(turns, Decimal("0")) if turns else None,
                change=last.change,
                source_id=last.source_id,
                source_snapshot_hash=last.source_snapshot_hash,
                quality=last.quality,
            )
        )
    return tuple(weekly), True


def _stock_chart_preview_points(
    points: Sequence[StockPricePointDTO],
) -> tuple[StockPricePointDTO, ...]:
    """摘要圖只畫最新資料日往前六個月；完整資料仍由價格頁呈現。"""

    normalized = tuple(points)
    if not normalized:
        return ()
    try:
        end = max(date.fromisoformat(point.data_date) for point in normalized)
    except (TypeError, ValueError):
        # DTO 投影已驗證日期；若遇到 legacy malformed row，保持來源原貌，
        # 不丟資料或自行猜測其日期。
        return normalized
    month_ordinal = end.year * 12 + end.month - 1 - 6
    year, month_index = divmod(month_ordinal, 12)
    month = month_index + 1
    day = min(end.day, calendar.monthrange(year, month)[1])
    threshold = date(year, month, day).isoformat()
    visible = tuple(point for point in normalized if point.data_date >= threshold)
    return visible or normalized[-1:]


def _stock_chart_metadata_text(
    report: StockResearchReportDTO,
    points: Sequence[StockPricePointDTO],
    *,
    cutoff_date: str | None,
) -> str:
    range_text = _price_chart_range_text(points)
    source_labels = {
        str(source.source_id).strip(): str(source.source_label).strip()
        for source in report.sources
        if str(source.source_id).strip()
    }
    source_ids = tuple(
        dict.fromkeys(
            point.source_id.strip()
            for point in points
            if point.source_id.strip()
        )
    )
    source_text = (
        "、".join(source_labels.get(source_id) or source_id for source_id in source_ids)
        if source_ids
        else "未知"
    )
    availability = tuple(dict.fromkeys(point.available_at.strip() for point in points))
    if not availability or all(not value for value in availability):
        availability_text = "未知（來源未提供）"
    elif len(availability) == 1:
        availability_text = availability[0] or "未知（來源未提供）"
    else:
        availability_text = "各資料列不同，詳見資料提示"
    return (
        f"{range_text}；截止日：{cutoff_date or '未知'}；"
        f"報告 as_of：{report.as_of or '未知'}；本機來源：{source_text}；"
        f"可得時間：{availability_text}；"
        "歷史可得性（PIT）尚未核證，不代表決策當下可得。"
    )


def _bounded_display_label(value: str, *, limit: int = 40) -> str:
    """摘要標籤限制長度；完整來源文字仍由來源明細保留。"""

    text = str(value or "未知").strip() or "未知"
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + "…"


def _stock_chart_price_source_summary(
    report: StockResearchReportDTO,
    payload: StockChartPayloadDTO,
    *,
    points: Sequence[StockPricePointDTO] | None = None,
) -> str:
    """摘要只呈現報告價格列的來源欄位與投影核對狀態。"""

    displayed_points = tuple(payload.price_points if points is None else points)

    source_labels = {
        str(source.source_id).strip(): str(source.source_label).strip()
        for source in report.sources
        if str(source.source_id).strip()
    }
    source_ids = tuple(
        dict.fromkeys(
            str(point.source_id or "").strip()
            for point in displayed_points
            if str(point.source_id or "").strip()
        )
    )
    if source_ids:
        visible_sources = tuple(
            _bounded_display_label(source_labels.get(source_id) or source_id)
            for source_id in source_ids[:2]
        )
        source_text = "、".join(visible_sources)
        if len(source_ids) > 2:
            source_text += f"、另有 {len(source_ids) - 2} 個來源"
        if any(not str(point.source_id or "").strip() for point in displayed_points):
            source_text += "；另有資料列未提供來源 ID"
    else:
        source_text = "未知（價格列未提供來源 ID）"

    dates = tuple(
        str(point.data_date or "未知")
        for point in displayed_points
        if point.data_date
    )
    date_text = (
        f"{dates[0]} 至 {dates[-1]}"
        if dates
        else "未知"
    )
    source_status = (
        "報告來源欄位可對應"
        if payload.price_source_status == "verified"
        else "來源欄位尚未完整核對"
    )
    availability_note = (
        "來源可得時間未知，不能推定歷史 PIT"
        if payload.price_availability_status != "verified"
        else "來源可得時間有資料，但不代表歷史 PIT"
    )
    return (
        f"價格來源／資料日期：{source_text}（{date_text}）；{source_status}；"
        f"{availability_note}"
    )


def _stock_chart_metadata_tooltip(
    report: StockResearchReportDTO,
    source_context: Sequence[tuple[str, str]],
    *,
    projection_reason: str,
    source_context_status: str,
    price_source_status: str,
    price_hash_status: str,
    price_availability_status: str,
    technical_status: str,
    marker_status: str,
    historical_pit_eligible: bool,
) -> str:
    context_text = "\n".join(f"{key}：{value}" for key, value in source_context)
    statuses = "\n".join(
        (
            f"投影結果：{projection_reason or '未知'}",
            f"來源情境核對：{source_context_status or 'unknown'}",
            f"價格來源核對：{price_source_status or 'unknown'}",
            f"價格列指紋核對：{price_hash_status or 'unknown'}",
            f"可得時間核對：{price_availability_status or 'unknown'}",
            f"技術快照狀態：{technical_status or 'unknown'}",
            f"事件標記狀態：{marker_status or 'unknown'}",
            f"歷史 PIT 核證：{'eligible' if historical_pit_eligible else 'not eligible'}",
        )
    )
    return "\n".join(
        part
        for part in (
            f"股票代碼：{report.stock_code}",
            f"報告 as_of：{report.as_of or '未知'}",
            statuses,
            context_text,
        )
        if part
    )


def _percent_text(value: Decimal | None) -> str:
    return "—" if value is None else f"{value * Decimal('100'):+.2f}%"


def _bp_text(value: int | None) -> str:
    return "—" if value is None else f"{value:,} bp"


def _comparison_value_text(value: Decimal | None, unit: str) -> str:
    if value is None:
        return "未提供"
    return _decimal_text(value) + {"TWD": " TWD", "percent": "%", "percentage_point": " 百分點"}[unit]


def _metric_text(metric: StockMetricDTO | StockFundamentalObservationDTO) -> str:
    note = str(metric.value_text or "").strip()
    if metric.value is not None:
        if (
            isinstance(metric, StockMetricDTO)
            and metric.key in {"large_holder_ratio_bp", "retail_holder_ratio_bp"}
            and metric.unit in {"bp", "基點"}
        ):
            pct = f"{metric.value / Decimal('100'):.2f}%"
            return f"{pct}（{note}）" if note else pct
        number = _decimal_text(metric.value)
        unit_label = "張" if metric.unit == "交易單位" else metric.unit
        if unit_label in {"股", "張"}:
            number = f"{metric.value:,.0f}"
        elif isinstance(metric, StockFundamentalObservationDTO) and metric.source_id.startswith("official.issuer.quanta.monthly_sales."):
            if metric.unit == "百萬元（TWD）":
                number = f"{metric.value:,.0f}"
            elif metric.unit == "%":
                number = f"{metric.value:,.1f}"
        value = number + (f" {unit_label}" if unit_label else "")
        return f"{value}（{note}）" if note else value
    return note or ("缺值" if isinstance(metric, StockFundamentalObservationDTO) and metric.kind == "monthly_revenue" else "—")


def _fundamental_missing_source_notices(
    sources: Sequence[StockReportSourceDTO],
) -> tuple[str, ...]:
    """將基本面來源的零列與特定期別缺件判斷分開呈現。"""
    notices: list[str] = []
    source_labels = {
        "sqlite.fundamental_monthly_revenues": "SQLite 月營收",
        "sqlite.fundamental_statement_items": "SQLite 財報項目",
    }
    for source in sources:
        label = source_labels.get(source.source_id)
        if label is None or source.row_count != 0:
            continue
        expected = source.expected_period.strip()
        if expected:
            notices.append(
                f"{label}：目前查詢沒有可用列；來源回執預期資料期為 {expected}。"
                "零列不代表該期未申報，請依來源公告／覆蓋證據核對。"
            )
        else:
            notices.append(
                f"{label}：目前查詢沒有可用列，且來源未提供可核的預期資料期；"
                "無法判定特定月份／季度是否缺件。"
            )
    return tuple(notices)


def _fundamental_basis_tooltip(metric: StockFundamentalObservationDTO) -> str:
    basis = metric.period_basis or "unknown"
    basis_verified = "已核實" if metric.basis_verified else "未核實"
    if metric.aggregate_feature_eligible is True:
        aggregate = "可供符合範圍的聚合特徵使用"
    elif metric.aggregate_feature_eligible is False:
        aggregate = "未具聚合特徵資格；不供累計或比率運算"
    else:
        aggregate = "聚合特徵資格未提供"
    basis_note = (
        "期間基礎尚未核實；不得推算累計或比率。"
        if basis == "unknown" or not metric.basis_verified
        else f"期間基礎為 {basis}。"
    )
    pit = "符合正式 PIT" if metric.formal_pit_eligible else "不具正式 PIT 資格"
    announced_part = (
        f"公告時間：{metric.announced_date if metric.announced_date else '缺公告時間'}\n"
        if metric.kind == "monthly_revenue"
        else ""
    )
    value_part = "數值狀態：缺值\n" if metric.value is None and metric.kind == "monthly_revenue" else ""
    return (
        f"報告顯示值：{_metric_text(metric)}\n"
        f"{value_part}"
        f"期間基礎：{basis}（{basis_verified}）\n"
        f"{announced_part}"
        f"特徵聚合資格：{aggregate}\n"
        f"歷史資格：{pit}\n{basis_note}"
    )


def _coverage_status_label(status: str) -> str:
    labels = {
        "ready": "市場來源已完成",
        "not_applicable": "已完成擷取；此市場沒有該股估值列",
        "partial": "市場來源部分完成",
        "missing": "缺少市場來源",
        "unavailable": "市場來源不可用",
        "failed": "市場來源失敗",
        "invalid": "市場來源驗證失敗",
        "stale": "市場來源資料過期",
        "out_of_sync": "市場日期不同步",
        "freshness_unverified": "市場新鮮度未核實",
        "blocked_ambiguous_market": "跨市場代碼歧義",
    }
    local_label = labels.get(status)
    if local_label is not None:
        return local_label
    dimension = (
        "event"
        if status
        in {
            "waiting_for_time",
            "not_due",
            "market_closed",
            "skipped_market_closed",
            "skipped_non_trading_day",
        }
        else "data"
    )
    shared_label = status_label(status, dimension=dimension)
    return shared_label if shared_label != status else f"市場狀態未核實（{status}）"


def _ownership_metric_text(metric: StockMetricDTO) -> str:
    """將法人／信用／集保摘要轉成帶語意的值，不改變 DTO 數值。"""

    if metric.value is not None and metric.key.endswith("_bp"):
        return f"{(metric.value / Decimal('100')).quantize(Decimal('0.01'))}%"
    return _metric_text(metric)


def _metric_tooltip_row(metric: StockMetricDTO) -> tuple[str, ...]:
    detail = (
        f"原始項目：{metric.label}\n"
        f"原始 key：{metric.key}\n"
        f"資料可得時間：{metric.available_at or '未提供'}\n"
        f"來源：{metric.source_id or '未提供'}\n"
        f"原始品質：{metric.quality or '未提供'}"
    )
    return (detail, detail, detail, detail)


def _latest_price_text(points: Sequence[StockPricePointDTO]) -> str:
    if not points:
        return "資料不足：沒有不晚於查詢日的價格。"
    point = points[-1]
    return (
        f"{_decimal_text(point.close_price)} TWD｜資料日 {point.data_date}｜"
        f"成交股數 {_integer_text(point.volume)}｜成交金額 {_decimal_text(point.turnover)}"
    )


def _report_data_date(report: StockResearchReportDTO) -> str:
    """取得可對使用者說明的最後資料日，不建立新的資料判斷。"""

    if report.price_points:
        return str(report.price_points[-1].data_date or report.as_of or "未知")
    if report.technical is not None and report.technical.data_date:
        return str(report.technical.data_date)
    for section in report.sections:
        if section.data_as_of:
            return str(section.data_as_of)
    return str(report.as_of or "未知")


def _current_stock_research_rule_reasons(
    report: StockResearchReportDTO,
) -> tuple[str, ...]:
    """Return current Rule clues after removing saved and historical reasons."""

    saved_rule_reasons = set(report.advice.rule_reasons)
    historical_rule_reasons = {
        reason
        for event in report.events
        for reason in (*event.reasons, *event.why_not_reasons, *event.risk_reasons)
    }
    return tuple(
        dict.fromkeys(
            reason
            for reason in report.rule_reasons
            if reason not in saved_rule_reasons
            and reason not in historical_rule_reasons
        )
    )


def _display_current_technical_reason(reason: str) -> str:
    """只格式化已知技術指標原句；其他線索保持原文。"""
    match = re.fullmatch(
        r"技術觀察：(RSI|MACD|ADX)=(.+?)（資料日 (.+?)；來源 (.+?)）", reason
    )
    if match is None:
        return reason
    try:
        value = Decimal(match.group(2))
    except InvalidOperation:
        return reason
    if not value.is_finite():
        return reason
    source = match.group(4)
    if source == "sqlite.technical_indicators":
        source = "本機技術指標"
    return f"{match.group(1)} {_chart_moving_average_text(value)}（資料日 {match.group(3)}；來源 {source}）"


def _context_trace_text(
    context: ResearchStockContextDTO,
    *,
    source: str,
    return_text: str,
) -> str:
    """保留跨頁 context 的完整可查 identity，避免日常標籤塞滿 metadata。"""

    return "\n".join(
        (
            f"研究路徑：{format_research_workflow_path()}",
            f"股票：{context.stock_code} {context.stock_name or '未提供名稱'}",
            f"來源：{source}｜來源 ID：{context.source_id or '未知'}｜"
            f"工作區：{context.source_workspace or '未知'}｜"
            f"來源型態：{context.source_kind or '未知'}｜狀態：{return_text}",
            f"決策日：{context.decision_date or '未知'}｜資料日：{context.data_date or '未知'}",
            f"source_snapshot_id：{context.source_snapshot_id or '未知'}｜"
            f"source_snapshot_hash：{context.source_snapshot_hash or '未知'}",
            f"daily_snapshot_root：{getattr(context, 'daily_snapshot_root', '') or '未知'}｜"
            f"daily_snapshot_cohort_id：{getattr(context, 'daily_snapshot_cohort_id', '') or '未知'}",
            f"daily_snapshot_condition_keys：{getattr(context, 'daily_snapshot_condition_keys', '') or '未知'}｜"
            f"daily_snapshot_combine_mode：{getattr(context, 'daily_snapshot_combine_mode', '') or '未知'}",
            f"source_version：{context.source_version or '未知'}｜"
            f"mapping_source_id：{context.mapping_source_id or '未知'}｜"
            f"mapping_version：{context.mapping_version or '未知'}｜"
            f"mapping_observed_date：{context.mapping_observed_date or '未知'}",
            f"profile_id：{context.profile_id or '未知'}｜"
            f"profile_version：{context.profile_version or '未知'}",
        )
    )


def _price_change_text(points: Sequence[StockPricePointDTO]) -> str:
    """只使用 DTO 已提供的漲跌欄位，沒有欄位就明示無法比較。"""

    if not points:
        return "沒有價格資料，無法比較。"
    point = points[-1]
    if point.change is None:
        return "漲跌資料或方向不足，無法確認。"
    value_text = _chart_moving_average_text(point.change)
    if point.change.is_finite() and point.change >= 0:
        value_text = "+" + value_text
    return f"最新一日漲跌：{value_text} TWD（資料日 {point.data_date}）。"


def _shared_ma_observation(report: StockResearchReportDTO, key: str) -> tuple[str, Decimal | None, str]:
    """新快照的三態為唯一比較依據；不完整快照不退回自行比較。"""
    snapshot = report.shared_daily_features
    conditions = snapshot.get("conditions", {})
    condition = conditions.get("close_above_" + key.lower(), {}) if isinstance(conditions, Mapping) else {}
    if not isinstance(condition, Mapping):
        condition = {}
    state = condition.get("state")
    relation = condition.get("relation")
    date_text = report.price_points[-1].data_date if report.price_points else ""
    expected_state = "match" if relation == "above" else "no_match"
    if (
        isinstance(relation, str)
        and relation in {"above", "below", "equal"}
        and state == expected_state
        and date_text
        and condition.get("data_date") == date_text
        and snapshot.get("market_date") == date_text
    ):
        try:
            value = Decimal(str(condition.get("reference_value")))
        except (InvalidOperation, ValueError):
            value = None
        if value is not None and value.is_finite() and value > 0:
            return {"above": "高於", "below": "低於", "equal": "等於"}[str(relation)], value, ""
    features = snapshot.get("features", {})
    feature = features.get(key, {}) if isinstance(features, Mapping) else {}
    if isinstance(feature, Mapping) and feature.get("warmup_state") == "unknown":
        count, required = feature.get("warmup_observed_count"), feature.get("warmup_required_count")
        if isinstance(count, int) and isinstance(required, int):
            return "", None, f"連續有效 OHLC {count}/{required} 筆，必要暖機尚未確認"
    return "", None, "來源日期、品質或必要暖機尚未確認"


def _report_evidence_text(report: StockResearchReportDTO) -> str:
    """At most three existing facts; comparisons require the same market date."""
    if not report.price_points:
        return "沒有可引用的行情證據。"
    point = report.price_points[-1]
    if point.close_price is None:
        return "收盤價格未提供。"
    change = f"（漲跌 {point.change:+,.2f}）" if point.change is not None else "（漲跌方向未提供）"
    facts = [f"{point.data_date} 收盤 {_decimal_text(point.close_price)} TWD{change}"]
    if report.shared_daily_features:
        for key in ("MA20", "MA60"):
            relation, value, reason = _shared_ma_observation(report, key)
            facts.append(
                f"收盤{relation} {key} {_chart_moving_average_text(value)}"
                if relation
                else f"{key} 尚無法判讀（{reason}）"
            )
        return "；".join(facts)
    if report.technical is not None:
        metrics = {metric.key: metric.value for metric in report.technical.indicators}
        for key in ("MA20", "MA60"):
            value = metrics.get(key)
            if value is not None:
                if report.technical.data_date == point.data_date:
                    relation = "高於" if point.close_price > value else "低於" if point.close_price < value else "等於"
                    facts.append(f"收盤{relation} {key} {_chart_moving_average_text(value)}")
                else:
                    facts.append(f"{key} {_chart_moving_average_text(value)}（{report.technical.data_date}；日期不同，不直接比較）")
    return "；".join(facts[:3])


def _report_risk_text(report: StockResearchReportDTO) -> str:
    risks = [research_risk_text(reason) for reason in report.key_risks if not is_research_data_limitation(reason)]
    return "；".join(risks[:3]) if risks else "目前未讀到可確認的股票／持倉風險依據；不代表沒有風險。"


def _report_limitations_text(report: StockResearchReportDTO) -> str:
    section_limits = [_report_sufficiency_text(report)]
    errors = [f"{section.label}讀取失敗；詳見資料稽核。" for section in report.sections if section.status == "error"]
    health = report.position.health_reasons if report.position is not None else ()
    diagnostics = [research_limitation_text(reason) for reason in health if is_research_data_limitation(reason)]
    ml = report.ml
    if ml.status not in {"available", "verified"}:
        diagnostics.append(f"ML 狀態：{_quality_label(ml.status)}；" + ("；".join(research_limitation_text(x) for x in ml.limitations[:1]) or "資格／降級原因未提供，不能當正式建議。"))
    diagnostics.extend(research_limitation_text(x) for x in report.limitations)
    unique = list(dict.fromkeys((*errors, *section_limits, *diagnostics)))
    text = "；".join(unique[:3]) if unique else _report_sufficiency_text(report)
    return text + ("；其餘限制保留於資料稽核。" if len(unique) > 3 else "")


def _ml_estimate_summary(ml: object, *, personal_h20_context: bool = False) -> str:
    predictions = getattr(ml, "predicted_benchmark_excess_return_bp", {}) or {}
    estimates = [
        f"{horizon}：{value:+d} bp"
        for horizon, value in predictions.items()
        if type(value) is int
    ]
    estimate = "  ·  ".join(estimates[:3]) if estimates else "未提供合格估計值"
    omitted_count = max(0, len(estimates) - 3)
    omitted_note = (
        f"；另有 {omitted_count} 項，請至「資料稽核」查看完整估計"
        if omitted_count
        else ""
    )
    formal = getattr(ml, "formal_qualified", False)
    research = getattr(ml, "research_only", True)
    qualification = (
        "來源標記正式資格；本頁仍只讀研究"
        if formal and not research
        else status_label("research_only", dimension="qualification")
    )
    target = str(getattr(ml, "target_metric", "") or "")
    after_cost_targets = {
        "cost-adjusted benchmark excess bp", "cost_adjusted_benchmark_excess_bp",
        "benchmark_excess_after_cost_bp", "cost_adjusted_benchmark_excess_return_bp",
        "benchmark_excess_after_standard_80bp_cost", "成本後基準超額報酬",
    }
    cost_label = "成本後基準超額報酬" if target.casefold() in after_cost_targets else "基準超額報酬（成本定義未提供）"
    from app_module.stock_research_report_provider_adapters import _validated_target_costs
    total, buy, sell = _validated_target_costs(target, {
        "total_round_trip_cost_bp": getattr(ml, "target_round_trip_cost_bp", None),
        "buy_side_cost_bp": getattr(ml, "target_buy_side_cost_bp", None),
        "sell_side_cost_bp": getattr(ml, "target_sell_side_cost_bp", None),
    })
    cost_context = "估計所扣成本情境與數值未提供。"
    if total is not None and buy is not None and sell is not None:
        percentages = tuple(format(Decimal(value) / Decimal(100), "f") for value in (total, buy, sell))
        cost_context = (
            f"本次模型假設總成本{percentages[0]}%（買進{percentages[1]}%、賣出{percentages[2]}%）；"
            "這是模型成本情境，不是你的實際交易成本。"
        )
    estimate_heading = (
        "另一份個股 ML 報告（與上方 H20 毛報酬分開）的估計"
        if personal_h20_context else "研究估計"
    )
    return (
        f"{estimate_heading}（{cost_label}）：{estimate}{omitted_note}。原始目標定義保留於稽核。"
        "基準名稱、期間的交易日／日曆日定義未提供。"
        f"{cost_context}"
        f"{qualification}；不是股價漲跌預測、獲利機率或已驗證收益。"
    )


def _report_pending_text(report: StockResearchReportDTO) -> str:
    ml = report.ml
    if ml.h5_status == "mature":
        return f"H5 已有觀測結果（結束日 {ml.h5_horizon_end_date or '未提供'}）；仍需核對基準、成本與資格。"
    if ml.h5_status in {"blocked", "failed", "error"}:
        return "H5 結果驗證受阻，先核對來源／成熟條件；不能當作單純等待。"
    raw_status = str(getattr(ml, "h5_status", None) or "unknown").strip()
    if raw_status in {
        "waiting_for_time",
        "not_due",
        "market_closed",
        "skipped_market_closed",
        "skipped_non_trading_day",
    }:
        maturity_label = status_label(raw_status, dimension="event")
    elif raw_status in {"pending", "unknown", "unavailable", "not_mature", "not_mature_as_of_cutoff"}:
        maturity_label = {
            "pending": status_label(raw_status, dimension="research"),
            "unknown": "成熟條件未知",
            "unavailable": "結果未提供",
            "not_mature": "原保存結果尚未成熟／尚待合格結果讀回；研究估計仍可查看",
            "not_mature_as_of_cutoff": "截至本次查詢日結果尚未成熟；研究估計仍可查看",
        }[raw_status]
    else:
        shared_label = status_label(raw_status, dimension="research")
        maturity_label = (
            shared_label
            if shared_label != raw_status
            else f"來源成熟狀態未識別（{raw_status}）"
        )
    return f"H5 尚未確認成熟（{maturity_label}）；結束日 {ml.h5_horizon_end_date or '未提供'}，等待合格結果讀回。"


def _report_sufficiency_text(report: StockResearchReportDTO) -> str:
    """依既有 section status 說明覆蓋，不把缺資料補成正常。"""

    if not report.sections:
        return "未知：報告沒有可用的區塊狀態。"
    missing = tuple(
        section.label
        for section in report.sections
        if section.status in {
            ReportSectionStatus.MISSING.value,
            ReportSectionStatus.ERROR.value,
        }
    )
    partial = tuple(
        section.label
        for section in report.sections
        if section.status in {
            ReportSectionStatus.PARTIAL.value,
            ReportSectionStatus.STALE.value,
        }
    )
    if missing:
        return "不足：" + "、".join(missing[:3]) + " 缺資料或讀取失敗。"
    if partial:
        return "部分可用：" + "、".join(partial[:3]) + " 需要核對日期與品質。"
    return "目前主要區塊都有可讀狀態；仍需逐區核對資料日。"


def _report_conclusion(report: StockResearchReportDTO) -> str:
    """挑出既有 evidence 的一句話作結，不生成新投資結論。"""

    if report.shared_daily_features:
        observations = [(key, *_shared_ma_observation(report, key)) for key in ("MA20", "MA60")]
        known = [relation + key for key, relation, _value, _reason in observations if relation]
        unknown = [key for key, relation, _value, _reason in observations if not relation]
        parts = (["收盤" + "、".join(known)] if known else []) + (["、".join(unknown) + " 尚無法判讀"] if unknown else [])
        return "；".join(parts) + "；僅為研究技術觀察，不是買賣建議。"
    if report.price_points and report.price_points[-1].close_price is not None and report.technical is not None:
        point = report.price_points[-1]
        if report.technical.data_date == point.data_date:
            metrics = {metric.key: metric.value for metric in report.technical.indicators}
            relations = []
            for key in ("MA20", "MA60"):
                value = metrics.get(key)
                if value is not None:
                    relation = "高於" if point.close_price > value else "低於" if point.close_price < value else "等於"
                    relations.append(relation + key)
            if relations:
                return "收盤" + "、".join(relations) + "；僅為同日技術觀察，不是買賣建議。"

    if report.attention_reasons:
        reason = report.attention_reasons[0]
        if not report.price_points or report.price_points[-1].close_price is None:
            return f"資料不足，需核對：{reason}"
        return f"需核對資料：{reason}"
    historical_reasons = {reason for event in report.events for reason in (*event.reasons, *event.why_not_reasons, *event.risk_reasons)}
    current_rules = [reason for reason in report.rule_reasons if reason not in historical_reasons and not is_research_data_limitation(reason)]
    if current_rules:
        return f"值得深入核對：{research_risk_text(current_rules[0])}"
    return "目前沒有足夠資料支持「值得看」結論。"


def _historical_portfolio_alert_summary(
    events: Sequence[StockEvidenceEventDTO],
    *,
    event_table_builder: Callable[..., Any] = build_stock_research_event_table,
) -> str:
    alert = next(
        (
            event
            for event in events
            if event.event_type.casefold().startswith("portfolio_alert")
            or event.source_type.casefold()
            in {
                "daily_decision_desk_portfolio_alert",
                "daily_decision_desk.portfolio_alert",
                "portfolio_alert",
                "portfolio-alert",
            }
        ),
        None,
    )
    if alert is None:
        return ""
    presentation = event_table_builder((alert,))
    if not presentation.rows:
        return ""
    date_text, event_label, _quality, reason = presentation.rows[0]
    detail = presentation.details[0] if presentation.details else ""
    source_text = next(
        (line for line in detail.splitlines() if line.startswith("來源：")),
        "來源：未提供",
    )
    reason_text = reason or "原因未提供"
    return (
        f"歷史持倉警示：{date_text}｜{event_label}｜{source_text}｜{reason_text}；"
        "這是事件當時的保存記錄，不代表目前持倉狀態。"
    )


def _report_next_step(report: StockResearchReportDTO) -> str:
    """依缺件與既有入口給出可執行的研究下一步。"""

    price_section = next(
        (section for section in report.sections if section.section_id == "price"),
        None,
    )
    if not report.price_points or (
        price_section is not None
        and price_section.status in {
            ReportSectionStatus.MISSING.value,
            ReportSectionStatus.ERROR.value,
        }
    ):
        return "先從「數據更新」補齊價格資料，再回來查看價格／技術分頁。"
    if report.advice.recommendation is None and report.advice.limitations:
        return "若要核對推薦理由，回到推薦分析明確選定原始來源；不要用同股或最新結果代替。"
    if report.position is not None and report.position.is_holding:
        return "若是持倉，先到持倉／健康狀態／退出分析分頁核對成本、資料日與失效條件。"
    return "先核對價格、基本面與籌碼的資料日，再按需開啟進階來源與歷史內容。"


def _join_or_missing(values: Sequence[str], fallback: str) -> str:
    cleaned = tuple(str(value).strip() for value in values if str(value).strip())
    return "；".join(cleaned) if cleaned else fallback


def _freshness_text(report: StockResearchReportDTO) -> str:
    parts = [f"查詢日期：{report.as_of or '—'}"]
    for section in report.sections:
        parts.append(f"{section.label}：{_quality_label(section.freshness)}（{section.data_as_of or '—'}）")
    return "；".join(parts)


def _advice_summary(advice: StockAdviceSnapshotDTO) -> str:
    if advice.recommendation is None:
        return _join_or_missing(advice.limitations, "目前沒有適用 Advice；資料不足不等於看空。")
    rec = advice.recommendation
    return (
        f"{_advice_action_label(rec.advice_action.value)}｜"
        f"資料品質 {rec.data_quality or '—'}｜"
        f"依據 {_join_or_missing(rec.why_reasons, '未提供')}"
    )


def _advice_action_label(value: str) -> str:
    return {
        "RESEARCH": "觀察／資料不足",
        "ADD_CANDIDATE": "買進候選",
        "HOLD": "續抱",
        "REDUCE_CANDIDATE": "減碼候選",
        "EXIT_CANDIDATE": "賣出候選",
        "AVOID": "避免／觀察",
        "NO_NEW_POSITION": "暫不新增",
    }.get(value, value or "資料不足")
