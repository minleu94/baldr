"""推薦篩選結果與執行進度的顯示投影。"""

from typing import Any, Mapping

from app_module.recommendation.contracts import ExecutionStatus, RecommendationExecution
from app_module.recommendation.negative_evidence_projection import (
    LEGACY_NEGATIVE_EVIDENCE_EVENT_TYPE, NegativeEvidenceProjectionError,
    project_canonical_negative_evidence,
)


_SCREENING_STAGE_DISPLAY_LABELS = {
    "current_market_status_gate": "官方市場狀態",
    "strategy_evaluation": "策略條件檢查",
}


_SCREENING_REASON_DISPLAY_LABELS = {
    "official_delisted": "已核驗下市／終止",
    "liquidity_volume_ratio_below_min": "量能未達本次策略的放量門檻",
    "fundamental_revenue_yoy_missing": "月營收缺值或缺公告時間",
    "fundamental_revenue_yoy_below_min": "月營收年增率未達門檻",
    "valuation_pe_missing": "本益比數據缺失",
    "valuation_pe_above_max": "本益比高於上限門檻",
}


_SCORE_INPUT_DISPLAY_LABELS = {
    "RSI": "RSI",
    "MACD": "MACD",
    "MACD_Signal": "MACD 訊號線",
    "slowk": "KD 快線",
    "slowd": "KD 慢線",
    "ADX": "ADX",
    "upperband": "布林上軌",
    "lowerband": "布林下軌",
    "收盤價": "收盤價",
}


def _screening_warning_display(value: str) -> str:
    """只在畫面翻譯已知缺值警告，未知內容保留原文。"""
    prefix = "score_input_missing:"
    if not value.startswith(prefix):
        return value
    raw_fields = value[len(prefix):].split(",")
    if not raw_fields or any(not field for field in raw_fields):
        return value
    labels = [
        _SCORE_INPUT_DISPLAY_LABELS.get(field, field)
        if not (field.startswith("MA") and field[2:].isdigit())
        else field
        for field in raw_fields
    ]
    return "啟用計分指標缺值：" + "、".join(labels)


def _screening_code_display(value: str, labels: Mapping[str, str]) -> str:
    label = labels.get(value)
    return f"{label}（{value}）" if label else value


def _screening_only_result_rows(
    execution: RecommendationExecution | None,
) -> list[dict[str, Any]]:
    """只顯示同次 completed execution 封存且可由 typed evidence 重建的篩選列。"""

    if (
        type(execution) is not RecommendationExecution
        or execution.status is not ExecutionStatus.COMPLETED
        or execution.decision is None
        or execution.items
    ):
        return []
    events = [
        event
        for event in execution.events
        if event.event_type == LEGACY_NEGATIVE_EVIDENCE_EVENT_TYPE
    ]
    if len(events) != 1:
        return []
    try:
        projection = project_canonical_negative_evidence(execution.decision)
    except (NegativeEvidenceProjectionError, TypeError, ValueError):
        return []
    if not projection.screening_matrix:
        return []
    event_rows = events[0].details.get("screening_matrix")
    if not isinstance(event_rows, (tuple, list)):
        return []
    try:
        sealed_rows = tuple(dict(row) for row in event_rows if isinstance(row, Mapping))
        typed_rows = tuple(dict(row) for row in projection.screening_matrix)
    except (TypeError, ValueError):
        return []
    if len(sealed_rows) != len(event_rows) or sealed_rows != typed_rows:
        return []

    rows: list[dict[str, Any]] = []
    for row in typed_rows:
        reason_codes = row.get("reason_codes")
        warnings = row.get("warnings")
        stage = str(row["stage"])
        reason_codes_display = (
            "、".join(
                _screening_code_display(str(code), _SCREENING_REASON_DISPLAY_LABELS)
                for code in reason_codes
            )
            if reason_codes
            else row["status"]
        )
        rows.append(
            {
                "證券代號": row["stock_code"],
                "證券名稱": row["stock_name"],
                "紀錄類型": "篩選紀錄／未入選",
                "原篩選狀態": row["status"],
                "階段": _screening_code_display(stage, _SCREENING_STAGE_DISPLAY_LABELS),
                "原因代碼": reason_codes_display,
                "觀測值": row["observed_value"],
                "要求值": row["required_value"],
                "證據品質": row["quality"],
                "備註": "、".join(_screening_warning_display(str(item)) for item in warnings) if warnings else "",
                "決策日": row["as_of_date"],
            }
        )
    return rows


def format_execution_elapsed(seconds: float | int | None) -> str:
    """將背景工作耗時格式化為穩定、可讀的時分秒文字。"""

    try:
        total_seconds = max(0, int(seconds or 0))
    except (TypeError, ValueError):
        total_seconds = 0
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds_value = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds_value:02d}"


def recommendation_execution_stage(
    message: str,
    percentage: int | float,
) -> tuple[str, int, int]:
    """把既有兩參數進度回呼映射為可量化的四階段顯示。

    服務目前只保證回報百分比與訊息，因此這裡只做 UI 階段投影；不把
    推薦分數或候選股票數量當成未經服務確認的進度證據。
    """

    try:
        progress = max(0, min(100, int(percentage)))
    except (TypeError, ValueError):
        progress = 0
    normalized_message = str(message or "")
    if progress >= 100 or normalized_message == "分析完成":
        return "完成", 4, 4
    if progress >= 90 or "整理" in normalized_message:
        return "整理推薦結果", 4, 4
    if progress >= 35 or "規則" in normalized_message:
        return "執行推薦規則", 3, 4
    if progress > 10 or "範圍" in normalized_message:
        return "建立分析範圍", 2, 4
    return "讀取股票資料", 1, 4
