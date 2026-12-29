"""PortfolioView 狀態詞彙、診斷碼、費稅與摘要格式化輔助函式。

由 ``ui_qt.views.portfolio_view`` 拆出；維持 Decimal 精度、缺值不補零、
保留原碼與 Position Health 研究安全旗標核對。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from app_module.decision_presentation import (
    PositionHealthPresentationDTO,
    PositionHealthReadModel,
)
from ui_qt.status_vocabulary import status_label


_PAPER_FILL_IMPORT_FIELD_LABELS = {
    "fill_id": "成交識別碼",
    "order_id": "訂單識別碼",
    "portfolio_id": "Paper 組合識別碼",
    "event_date": "成交日期",
    "stock_code": "股票代碼",
    "side": "買賣方向",
    "requested_quantity": "委託數量",
    "filled_quantity": "成交數量",
    "reference_price": "參考價格",
    "fill_price": "成交價格",
    "commission": "手續費",
    "tax": "交易稅",
    "slippage_cost": "滑價成本",
    "turnover_bp": "換手率 bp",
    "execution_gap_bp": "執行落差 bp",
    "status": "成交狀態",
    "source_event_id": "來源事件識別碼",
}


def _paper_fill_import_error_label(error: str) -> str:
    if error.endswith("_missing"):
        field_name = error[: -len("_missing")]
        return f"缺少{_PAPER_FILL_IMPORT_FIELD_LABELS.get(field_name, field_name)}"
    if error.endswith("_invalid"):
        field_name = error[: -len("_invalid")]
        if field_name == "event_date":
            return "成交日期格式無效"
        if field_name == "side":
            return "買賣方向不在支援值內"
        if field_name == "status":
            return "成交狀態不在支援值內"
        return f"{_PAPER_FILL_IMPORT_FIELD_LABELS.get(field_name, field_name)}格式無效"
    if error == "fill_id_duplicate_in_file":
        return "CSV 內成交識別碼重複"
    if error == "source_event_id_duplicate_in_file":
        return "CSV 內來源事件識別碼重複"
    if error == "extra_columns_in_file":
        return "該列欄位數多於標題列"
    if error.startswith("paper_fill_invalid:"):
        return f"Paper fill 規則不符（{error.split(':', 1)[1][:180]}）"
    return f"其他驗證錯誤（{error[:180]}）"


_POSITION_HEALTH_DISTRIBUTION_STATE_ORDER = (
    "HEALTHY",
    "WATCH",
    "REDUCE_CANDIDATE",
    "EXIT_CANDIDATE",
    "CLOSED",
)
_POSITION_HEALTH_DISTRIBUTION_COLORS = {
    "HEALTHY": "#4B879E",
    "WATCH": "#D39B35",
    "REDUCE_CANDIDATE": "#806EA5",
    "EXIT_CANDIDATE": "#657C91",
    "CLOSED": "#8994A1",
}
_POSITION_HEALTH_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def format_strategy_version_backtest_summary(
    summary: Mapping[str, object],
) -> str:
    """呈現策略版本保存的回測摘要；缺值與非有限值不補成零。"""

    def metric_text(
        key: str,
        *,
        percent: bool = False,
        signed: bool = False,
        places: int = 2,
    ) -> str:
        value = summary.get(key)
        if value is None or isinstance(value, bool):
            return "未提供"
        try:
            number = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            return "未提供"
        if not number.is_finite():
            return "未提供"
        if percent:
            number *= Decimal("100")
        try:
            formatted = f"{number:+.{places}f}" if signed else f"{number:.{places}f}"
        except (InvalidOperation, ValueError):
            return "未提供"
        return f"{formatted}%" if percent else formatted

    total_return = metric_text("total_return", percent=True, signed=True, places=1)
    sharpe_ratio = metric_text("sharpe_ratio", places=2)
    max_drawdown = metric_text("max_drawdown", percent=True, places=1)
    return (
        f"總報酬: {total_return}, Sharpe: {sharpe_ratio}, "
        f"MaxDD: {max_drawdown}"
    )


@dataclass(frozen=True, slots=True)
class _PendingPositionHealthFocus:
    source: PositionHealthReadModel
    row: PositionHealthPresentationDTO
    position_id: str
    refresh_generation: int


def _position_health_focus_candidate(
    source: object,
    position_id: object,
) -> tuple[PositionHealthPresentationDTO | None, str]:
    if type(source) is not PositionHealthReadModel:
        return None, "Paper 健康來源缺件或型別不符"
    if type(position_id) is not str or not position_id or position_id.strip() != position_id:
        return None, "position_id 無效"
    if not source.is_readable or source.portfolio_id != "paper-main":
        return None, "來源不是可讀的 Paper 主帳"
    if (
        source.research_only is not True
        or source.apply_transition is not False
        or source.auto_action_allowed is not False
        or source.broker_execution is not False
        or source.formal_credit is not False
    ):
        return None, "來源研究安全旗標不符"
    required_text = (
        source.schema_version,
        source.source_snapshot_id,
        source.cohort_key,
        source.receipt_path,
        source.result_path,
        source.decision_date,
    )
    if any(
        type(value) is not str or not value or value.strip() != value
        for value in required_text
    ):
        return None, "來源 receipt、result、snapshot 或日期欄位缺件"
    if any(
        type(value) is not str or _POSITION_HEALTH_SHA256_RE.fullmatch(value) is None
        for value in (
            source.receipt_sha256,
            source.result_sha256,
            source.source_snapshot_rows_sha256,
        )
    ):
        return None, "來源 receipt、result 或 rows SHA 不完整"
    try:
        parsed_date = date.fromisoformat(source.decision_date)
    except ValueError:
        return None, "來源決策日格式無效"
    if parsed_date.isoformat() != source.decision_date:
        return None, "來源決策日格式無效"
    if type(source.positions) is not tuple or not source.positions:
        return None, "來源沒有可定位的 Paper 持倉列"

    matches: list[PositionHealthPresentationDTO] = []
    for row in source.positions:
        if type(row) is not PositionHealthPresentationDTO:
            return None, "Paper 持倉列型別不符"
        if row.position_id == position_id:
            matches.append(row)
    if len(matches) != 1:
        return None, "position_id 缺件或不唯一"

    row = matches[0]
    if (
        type(row.stock_code) is not str
        or not row.stock_code
        or row.stock_code.strip() != row.stock_code
        or row.decision_date != source.decision_date
        or row.source_snapshot_id != source.source_snapshot_id
        or row.cohort_key != source.cohort_key
        or row.research_only is not True
        or row.auto_action_allowed is not False
    ):
        return None, "Paper 持倉列與來源版本、股票或日期不符"
    return row, ""


def _format_recorded_trade_costs(summary: Any) -> str:
    """呈現 JSONL 明確保存的費稅；缺值不補成零或淨損益。"""

    if summary is None:
        return "已記錄交易費稅：來源未提供彙總"
    trade_count = int(getattr(summary, "trade_count", 0) or 0)
    if trade_count == 0:
        return "已記錄交易費稅：目前沒有已記錄交易"

    def format_group(label: str, value_key: str, count_key: str, missing_key: str) -> str:
        amounts = getattr(summary, value_key, {}) or {}
        rendered: list[str] = []
        if isinstance(amounts, Mapping):
            for currency, amount in sorted(amounts.items(), key=lambda item: str(item[0])):
                if not isinstance(amount, Decimal) or not amount.is_finite():
                    continue
                rendered.append(f"{currency} {format(amount, ',f')}")
        amount_text = "、".join(rendered) if rendered else "未提供有效金額"
        recorded = int(getattr(summary, count_key, 0) or 0)
        missing = int(getattr(summary, missing_key, 0) or 0)
        coverage = f"已記錄 {recorded}/{trade_count} 筆"
        if missing:
            coverage += f"；{missing} 筆缺值或格式無效"
        return f"{label} {amount_text}（{coverage}）"

    return "已記錄費稅：" + "；".join(
        (
            format_group(
                "手續費",
                "fees_by_currency",
                "fees_recorded_count",
                "fees_missing_count",
            ),
            format_group(
                "交易稅",
                "taxes_by_currency",
                "taxes_recorded_count",
                "taxes_missing_count",
            ),
        )
    )


def _paper_status_text(value: Any, *, raw: bool = True) -> str:
    """Render Paper readiness tokens with a Chinese explanation and raw token."""

    raw_status = str(value or "unknown").strip().lower() or "unknown"
    shared_label = status_label(value, dimension="event")
    labels = {
        "ready": "可用",
        "partial": "部分完成",
        "degraded": "降級",
        "not_configured": "尚未配置",
        "not_computable": "尚不可計算",
        "not_computable_cost_ledger_missing": "尚不可計算（成本帳缺漏）",
        "not_computable_cost_ledger_incomplete": "尚不可計算（成本帳不完整）",
        "not_computable_future_dated": "尚不可計算（日期超前）",
        "not_computable_boundary_mismatch": "尚不可計算（期間邊界不符）",
        "invalid": "格式異常",
        "missing": "缺漏",
        "unknown": "未知",
    }
    label = shared_label if shared_label.lower() != raw_status else labels.get(raw_status, shared_label)
    return f"{label}（{raw_status}）" if raw else label


def _paper_freshness_status_text(value: Any, *, raw: bool = True) -> str:
    """Render Paper snapshot freshness without changing readiness status."""

    raw_status = str(value or "unverified").strip().lower() or "unverified"
    labels = {
        "current": "符合最近已到期官方交易日",
        "stale": "落後最近已到期官方交易日",
        "candidate_only": "只有隔離候選，未證明正式資料新鮮",
        "unverified": "無法核驗",
    }
    label = labels.get(raw_status, raw_status)
    return f"{label}（{raw_status}）" if raw else label


def _paper_mark_data_freshness_text(value: Any, *, raw: bool = True) -> str:
    """Render per-position mark-data freshness independently from snapshot freshness."""

    raw_status = str(value or "unverified").strip().lower() or "unverified"
    labels = {
        "current": "持倉行情符合預期交易日",
        "stale": "持倉行情落後預期交易日",
        "candidate_only": "只有隔離候選，未證明正式行情新鮮",
        "unverified": "無法核驗持倉行情新鮮度",
    }
    label = labels.get(raw_status, raw_status)
    return f"{label}（{raw_status}）" if raw else label


def _paper_mark_price_reconciliation_text(value: Any, *, raw: bool = True) -> str:
    """Render the read-only Paper mark-price comparison result."""

    raw_status = str(value or "unverified").strip().lower() or "unverified"
    labels = {
        "matched": "與本機行情收盤價相符",
        "mismatch": "與本機行情收盤價不符",
        "unverified": "無法核對標記價",
    }
    label = labels.get(raw_status, raw_status)
    return f"{label}（{raw_status}）" if raw else label


def _paper_diagnostic_text(value: Any, *, raw: bool = True) -> str:
    """將常見 Paper blocker／warning 顯示為可操作說明並保留原碼。"""

    raw_code = str(value or "unknown").strip() or "unknown"
    labels = {
        "paper_mark_data_session_not_persisted": "Paper snapshot 未保存逐筆標記行情資料日，不能獨立判定行情新鮮度",
        "paper_freshness_official_calendar_unavailable": "沒有設定官方交易日曆，無法核對預期 Paper snapshot 日期",
        "paper_freshness_official_calendar_invalid": "官方交易日曆介面無效，無法核對預期 Paper snapshot 日期",
        "paper_freshness_snapshot_missing": "目前沒有 Paper snapshot 可供新鮮度核對",
        "paper_freshness_snapshot_date_invalid": "最新 Paper snapshot 日期格式無效",
        "paper_freshness_candidate_only_not_formal": "目前 Paper status 來自隔離候選，不能授予正式 freshness",
        "paper_weekly_report_boundary_mismatch": "Paper snapshot 與 Equal Weight benchmark 的週報起訖日不一致",
        "paper_weekly_report_not_computable": "週報輸入不完整，尚無法計算",
        "paper_daily_status_state_db_path_rebound_by_snapshot_identity": (
            "狀態收據記錄舊資料庫路徑；snapshot ID、日期、現金與總值已和目前帳本核對一致"
        ),
        "paper_daily_status_state_db_path_mismatch": (
            "狀態收據的資料庫路徑與目前帳本不同，且 snapshot 身分或金額未能完全核對"
        ),
        "paper_trade_cost_ledger_not_configured": "尚未設定 Paper 成交成本帳，無法計算成本後週報",
        "paper_trade_ledger_path_missing": "Paper 成交成本帳檔案不存在",
        "paper_trade_ledger_db_missing": "缺少成交成本帳檔案",
        "equal_weight_benchmark_db_missing": "缺少等權基準帳檔案",
    }
    label = labels.get(raw_code)
    if label is None:
        return raw_code
    return f"{label}（{raw_code}）" if raw else label


def _paper_date_range(first_date: Any, latest_date: Any) -> str:
    """以明確日期區間呈現 Paper 證據覆蓋範圍；缺值不猜測。"""

    first = str(first_date or "").strip()
    latest = str(latest_date or "").strip()
    if first and latest:
        return f"{first} → {latest}"
    if first:
        return f"始於 {first}；結束日未知"
    if latest:
        return f"起始日未知；截至 {latest}"
    return "無日期資料"


def _quote_freshness_status_text(value: Any) -> str:
    """只說明原行情日期判定；保留原碼，不升格價格或來源資格。"""

    raw = str(value or "unverified").strip() or "unverified"
    labels = {
        "current": "資料日符合預期交易日",
        "stale": "資料日早於預期交易日",
        "future_rejected": "資料日超前（拒用）",
        "unverified": "資料日未核實",
    }
    label = labels.get(raw.lower())
    return f"{label}（{raw}）" if label is not None else raw


def _stress_quote_metadata_text(value: Any) -> str:
    """缺失或空白的同次報價 metadata 一律以未知呈現。"""

    if value is None:
        return "未知"
    text = str(value).strip()
    return text or "未知"


def _stress_diagnostic_text(value: Any) -> str:
    """翻譯已知 Stress 診斷碼並保留原碼；未知診斷不猜測。"""

    raw = str(value if value is not None else "").strip()
    known_labels = {
        "active_positions_missing": "目前沒有已標記持倉可供計算",
        "price_source_unavailable": "價格來源不可用；未補值或估算",
        "current_price_missing": "目前價格缺失，無法計算",
        "partial_positions_only_no_extrapolation": (
            "僅計算有價格的持倉，未對缺價列外推"
        ),
        "liquidation_capacity_is_not_pnl": "流動性可得性替代指標不代表損益",
    }
    label = known_labels.get(raw)
    if label is not None:
        return f"{label}（原碼：{raw}）"

    if raw.startswith("current_price_missing:"):
        codes = raw.partition(":")[2]
        if codes:
            return f"缺少目前價格的代號：{codes}（原碼：{raw}）"

    if raw.startswith("scenario_requires:"):
        required_inputs = raw.partition(":")[2].split(",")
        input_labels = {
            "sector_or_concept_exposures": "產業／概念曝險標籤",
            "price_source_availability": "價格來源可用狀態",
        }
        if required_inputs and all(required_inputs):
            readable_inputs = [
                input_labels.get(item, item) for item in required_inputs
            ]
            return (
                "情境需要必要輸入："
                f"{', '.join(readable_inputs)}（原碼：{raw}）"
            )

    return raw or "未知診斷"


def _system_status_label(raw: Any, *, dimension: str, fallback: dict[str, str]) -> str:
    """使用共用詞彙，僅對共用表未涵蓋的既有碼沿用專用文字。"""

    raw_value = getattr(raw, "value", raw)
    code = str(raw_value if raw_value is not None else "unknown").strip() or "unknown"
    label = status_label(raw, dimension=dimension)
    if label.lower() == code.lower():
        return fallback.get(code.lower(), label)
    return label


_POSITION_HEALTH_STATUS_LABELS = {
    "source": {
        "verified": "來源已核實",
        "degraded": "來源品質降級",
        "blocked": "來源受阻",
        "missing": "來源缺件",
        "unknown": "來源未知",
        "unverified": "來源未核實",
        "stale": "來源資料較舊",
    },
    "condition": {
        "valid": "有效",
        "warning": "有警示",
        "invalid": "無效",
        "unknown": "未知",
    },
    "evidence": {
        "verified": "已核實",
        "observed": "已觀測",
        "estimated": "估計值",
        "degraded": "品質降級",
        "blocked": "受阻",
        "missing": "資料缺件",
        "unknown": "未知",
        "unavailable": "無法判讀",
        "research": "研究用途",
    },
    "lineage": {
        "same_snapshot_verified": "同一快照已核實",
        "ledger_continuous_no_trade": "帳本連續且期間無交易",
        "natural_entry_verified": "自然進場已核實",
        "carried_verified": "延續部位已核實",
        "unverified": "尚未核實",
        "unproven": "進場來源尚無法證明",
    },
}


def _position_health_status_text(value: object, *, dimension: str) -> str:
    """只翻譯 Position Health 已知狀態；未知原碼原樣保留。"""

    raw = str(value if value is not None else "unknown").strip() or "unknown"
    return _POSITION_HEALTH_STATUS_LABELS.get(dimension, {}).get(raw.lower(), raw)
