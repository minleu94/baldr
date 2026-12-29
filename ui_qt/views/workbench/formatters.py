"""決策工作台一般文字格式化、本地化與狀態摘要工具。"""

from __future__ import annotations

import re
from datetime import date

from app_module.machine_status_classification import (
    MACHINE_STATUS_HUMAN_REVIEW,
    MACHINE_STATUS_INVALID_EVIDENCE,
    MACHINE_STATUS_MACHINE_CANDIDATE,
    MACHINE_STATUS_MACHINE_DEGRADED,
    MACHINE_STATUS_SOURCE_MISSING,
    MACHINE_STATUS_STALE,
    MACHINE_STATUS_UNKNOWN,
    MACHINE_STATUS_WAITING_FOR_TIME,
)
from app_module.workbench_dtos import (
    ResearchFallbackPacket,
    WorkbenchDailyEvidence,
    WorkbenchDashboardDTO,
    WorkbenchEvidenceSummary,
)
from ui_qt.models.workbench_table_models import display_workbench_value
from ui_qt.theme import MIDNIGHT_ANALYST

_WORKBENCH_ERROR_FG = MIDNIGHT_ANALYST.status_error
_WORKBENCH_ERROR_BG = MIDNIGHT_ANALYST.status_error_bg
_WORKBENCH_ERROR_BORDER = MIDNIGHT_ANALYST.status_error

WORKBENCH_TONES: dict[str, dict[str, str]] = {
    "ready": {"fg": MIDNIGHT_ANALYST.status_success, "bg": "#0b2624", "border": "#17665e"},
    "observed": {"fg": MIDNIGHT_ANALYST.status_info, "bg": "#0b1c27", "border": "#075985"},
    "passed": {"fg": MIDNIGHT_ANALYST.status_success, "bg": "#0b2624", "border": "#17665e"},
    "done": {"fg": MIDNIGHT_ANALYST.status_success, "bg": "#0b2624", "border": "#17665e"},
    "info": {"fg": MIDNIGHT_ANALYST.status_info, "bg": "#0b1c27", "border": "#075985"},
    "manual_observed": {"fg": MIDNIGHT_ANALYST.status_info, "bg": "#0b1c27", "border": "#075985"},
    "warning": {"fg": MIDNIGHT_ANALYST.status_warning, "bg": "#221a10", "border": "#92400e"},
    "degraded": {"fg": MIDNIGHT_ANALYST.status_warning, "bg": "#221a10", "border": "#92400e"},
    "waiting_for_time": {"fg": MIDNIGHT_ANALYST.status_warning, "bg": "#221a10", "border": "#92400e"},
    "manual_required": {"fg": MIDNIGHT_ANALYST.status_warning, "bg": "#221a10", "border": "#92400e"},
    "action_required": {"fg": MIDNIGHT_ANALYST.status_warning, "bg": "#221a10", "border": "#92400e"},
    "critical": {"fg": _WORKBENCH_ERROR_FG, "bg": _WORKBENCH_ERROR_BG, "border": _WORKBENCH_ERROR_BORDER},
    "blocked": {"fg": _WORKBENCH_ERROR_FG, "bg": _WORKBENCH_ERROR_BG, "border": _WORKBENCH_ERROR_BORDER},
    "missing": {"fg": _WORKBENCH_ERROR_FG, "bg": _WORKBENCH_ERROR_BG, "border": _WORKBENCH_ERROR_BORDER},
    "source_missing": {"fg": _WORKBENCH_ERROR_FG, "bg": _WORKBENCH_ERROR_BG, "border": _WORKBENCH_ERROR_BORDER},
    "invalid_evidence": {"fg": _WORKBENCH_ERROR_FG, "bg": _WORKBENCH_ERROR_BG, "border": _WORKBENCH_ERROR_BORDER},
    "machine_candidate": {"fg": MIDNIGHT_ANALYST.status_info, "bg": "#0b1c27", "border": "#075985"},
    "machine_degraded": {"fg": MIDNIGHT_ANALYST.status_warning, "bg": "#221a10", "border": "#92400e"},
    "candidate": {"fg": MIDNIGHT_ANALYST.status_info, "bg": "#0b1c27", "border": "#075985"},
    "candidate_degraded": {"fg": MIDNIGHT_ANALYST.status_warning, "bg": "#221a10", "border": "#92400e"},
    "challenger_candidate": {"fg": MIDNIGHT_ANALYST.status_info, "bg": "#0b1c27", "border": "#075985"},
    "active_model": {"fg": MIDNIGHT_ANALYST.status_info, "bg": "#0b1c27", "border": "#075985"},
    "future_blocked": {"fg": _WORKBENCH_ERROR_FG, "bg": _WORKBENCH_ERROR_BG, "border": _WORKBENCH_ERROR_BORDER},
    "stale": {"fg": MIDNIGHT_ANALYST.status_warning, "bg": "#221a10", "border": "#92400e"},
    "unknown": {"fg": f"{MIDNIGHT_ANALYST.text_secondary}", "bg": f"{MIDNIGHT_ANALYST.surface_1}", "border": f"{MIDNIGHT_ANALYST.border}"},
    "off": {"fg": f"{MIDNIGHT_ANALYST.text_secondary}", "bg": f"{MIDNIGHT_ANALYST.surface_1}", "border": f"{MIDNIGHT_ANALYST.border}"},
    "neutral": {"fg": f"{MIDNIGHT_ANALYST.text_secondary}", "bg": f"{MIDNIGHT_ANALYST.surface_1}", "border": f"{MIDNIGHT_ANALYST.border}"},
}


def _detail_title(item: object) -> str:
    return str(
        getattr(
            item,
            "label",
            getattr(item, "title", getattr(item, "item_id", getattr(item, "step_id", "Workbench item"))),
        )
    )


def _detail_display_title(title: str) -> str:
    if title == "Replay summary diagnostics":
        return "Replay 摘要診斷"
    return _localize_workbench_text(title)


def _workbench_tone(status: str) -> dict[str, str]:
    return WORKBENCH_TONES.get(str(status), WORKBENCH_TONES["neutral"])


def _guided_status_tone(status: str) -> str:
    token = str(status or "unknown").strip().lower()
    if token in {"critical", "missing", "source_missing", "read_failure", "invalid_evidence"}:
        return "critical" if token in {"critical", "read_failure", "invalid_evidence"} else "missing"
    if token in {"warning", "degraded", "stale", "waiting_for_time", "action_required"}:
        return "waiting_for_time" if token == "waiting_for_time" else "warning"
    if token in {"observed", "ready", "done", "passed"}:
        return "info"
    return "info" if token == "info" else "unknown"


def _guided_status_text(status: str) -> str:
    return {
        "critical": "需要立即確認",
        "missing": "資料缺件",
        "source_missing": "來源缺件",
        "read_failure": "讀取失敗",
        "invalid_evidence": "證據無效",
        "warning": "需要注意",
        "degraded": "資料降級",
        "stale": "資料過期",
        "waiting_for_time": "等待真實時間",
        "observed": "已觀測",
        "ready": "可檢視",
        "info": "請查看",
        "unknown": "尚未確認",
    }.get(str(status or "unknown").strip().lower(), "尚未確認")


def _guided_item_text(item: object) -> str:
    return " ".join(
        str(getattr(item, name, "") or "")
        for name in ("source_type", "source", "source_label", "drilldown_target", "code", "title")
    ).lower()


def _guided_is_portfolio_item(item: object) -> bool:
    text = _guided_item_text(item)
    return any(token in text for token in ("portfolio", "position", "持倉", "持有", "退出"))


def _guided_is_candidate_item(item: object) -> bool:
    text = _guided_item_text(item)
    return any(
        token in text
        for token in ("candidate", "watchlist", "continuity", "stock_research", "觀察清單", "候選")
    )


def _guided_is_market_item(item: object) -> bool:
    text = _guided_item_text(item)
    return any(
        token in text
        for token in ("market", "daily_decision", "breadth", "sector", "市場", "產業")
    )


def _guided_is_generic_item(item: object) -> bool:
    return not (
        _guided_is_portfolio_item(item)
        or _guided_is_candidate_item(item)
        or _guided_is_market_item(item)
    )


def _guided_warning_text(value: object) -> str:
    """首頁只顯示白話警示；完整代碼仍留在進階 WarningList。"""

    raw = str(value or "").strip()
    if not raw:
        return "來源警示：請查看詳情。"
    lowered = raw.lower()
    if lowered.startswith("source_missing:"):
        source = raw.split(":", 1)[1].strip().lower()
        source_labels = {
            "market_breadth": "市場漲跌廣度",
            "sector_rotation": "產業輪動",
            "watchlist": "觀察清單",
            "portfolio": "持倉資料",
        }
        return f"{source_labels.get(source, '來源資料')}缺件；請查看詳情。"
    if lowered.startswith("waiting_for_time:") or lowered.startswith("pending_future_data:"):
        return "自然等待：資料需要更多真實時間；請查看詳情。"
    if lowered.startswith("warning:"):
        return "來源有警示；請查看詳情。"
    if any(token in lowered for token in ("missing", "failed", "failure", "blocked", "invalid")):
        return "來源資料需要確認；請查看詳情。"
    if any(char in raw for char in ("_", ":")):
        return "來源有警示；請查看詳情。"
    return _guided_compact(_localize_workbench_text(raw), "來源有警示；請查看詳情。")


def _guided_compact(value: object, fallback: str, limit: int = 104) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        return fallback
    return text if len(text) <= limit else text[: max(1, limit - 1)] + "…"


def _home_public_text(value: object) -> str:
    """首層翻譯技術詞；原文仍在完整來源與提示，限制不刪除。"""

    text = str(value or "")
    for source, label in (
        ("Portfolio alert manual review", "持倉警示待覆盤"),
        (
            "Human review required; no action is applied.",
            "需人工確認；不會套用任何動作。",
        ),
        (
            "Human review required; no buy/sell recommendation is generated.",
            "需人工判讀；未產生買賣建議。",
        ),
    ):
        text = text.replace(source, label)
    text = _localize_workbench_text(text)
    for token, label in (
        ("DecisionDeskSnapshot", "市場分析來源"),
        ("EvidenceEvent table", "研究證據紀錄"),
        ("Evidence table", "研究證據紀錄"),
        ("scope receipt", "研究範圍收據"),
        ("source_status", "來源狀態"),
        ("current-observed", "目前觀測來源"),
        ("PIT=false", "歷史時點資格未具備"),
    ):
        text = text.replace(token, label)
    return re.sub(r"sha256:[0-9a-fA-F]{64}", "來源指紋（詳見完整來源）", text)


def _home_next_action(value: object) -> str:
    """首頁把工程欄位轉成可直接執行的下一步；詳細 trace 仍保留原 DTO。"""

    text = " ".join(str(value or "").split())
    for source, target in (
        (
            "先檢視 Evidence scope、identity 與各 horizon 缺口，再決定是否等待或修復來源。",
            "查看證據來源與缺漏，再決定等待資料或處理缺件。",
        ),
        (
            "先確認 forward outcome producer 的 scope receipt 與 recommendation event identity。",
            "先核對推薦結果與後續證據是否來自相同來源。",
        ),
        (
            "確認資料日期、scope receipt 與正式 EvidenceEvent table",
            "確認資料日期與推薦來源紀錄",
        ),
        (
            "確認資料日期、scope receipt 與正式 Evidence table",
            "確認資料日期與推薦來源紀錄",
        ),
    ):
        text = text.replace(source, target)
    return text


def _home_market_reason(value: object) -> str:
    """首頁以白話說明市場資料缺口，不把 machine token 當成結論。"""

    text = " ".join(str(value or "").split())
    for source, target in (
        (
            "市場：缺少 DecisionDeskSnapshot；不能判定今日市場狀態。",
            "市場：尚未取得市場分析資料，暫無法判斷市場狀態。",
        ),
        (
            "產業：缺少 DecisionDeskSnapshot；不能判定領先／落後。",
            "產業：尚未取得市場分析資料，暫無法判斷產業輪動。",
        ),
        (
            "缺少 DecisionDeskSnapshot；不能判讀市場或產業。",
            "尚未取得市場分析資料，暫無法判斷市場與產業。",
        ),
    ):
        text = text.replace(source, target)
    # 若來源帶有額外句子，仍只翻譯 machine token，保留其餘理由。
    text = text.replace("缺少 DecisionDeskSnapshot", "尚未取得市場分析資料")
    return text


def _guided_join_reasons(*values: object, fallback: str) -> str:
    reasons: list[str] = []
    for value in values:
        if isinstance(value, (tuple, list)):
            reasons.extend(str(item) for item in value)
        else:
            reasons.append(str(value or ""))
    cleaned: list[str] = []
    seen: set[str] = set()
    for value in reasons:
        # 這句由首頁完整翻譯；先保留原文，避免通用 token 拆句且讓提示可追溯。
        source_text = (
            value
            if value == "Human review required; no buy/sell recommendation is generated."
            else _localize_workbench_text(value)
        )
        text = _guided_compact(source_text, "").strip()
        if not text or text in seen:
            continue
        cleaned.append(text)
        seen.add(text)
        if len(cleaned) >= 2:
            break
    return "；".join(cleaned) if cleaned else fallback


def _compact_daily_text(value: str, limit: int = 70) -> str:
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)] + "…"


def _daily_summary_surface_text(value: str) -> str:
    """將首屏品質標記轉為白話；原始摘要仍由卡片提示與來源詳情保留。"""

    text = " ".join(str(value or "").split())
    for raw, label in (
        ("observed", "來源已觀測"),
        ("estimated", "估算資料"),
        ("degraded", "資料降級"),
        ("missing", "資料缺件"),
        ("stale", "資料過期"),
        ("unknown", "狀態未知"),
    ):
        text = text.replace(raw, label)
    return _compact_daily_text(text)


def _daily_quality_text(value: object) -> str:
    raw = str(value or "unknown").strip().lower()
    return {
        "observed": "可讀",
        "ready": "可供查看",
        "complete": "完整",
        "degraded": "降級",
        "missing": "缺漏",
        "stale": "過期",
        "future_blocked": "日期不可用",
        "waiting_for_time": "等待後續資料",
        "candidate": "待人工研究",
        "candidate_degraded": "資料需複核",
        "read_failure": "讀取失敗",
        "unknown": "未知",
    }.get(raw, raw)


def _daily_candidate_surface_status(daily: WorkbenchDailyEvidence) -> str:
    status = str(daily.candidate_status or "unknown").strip().lower()
    if status in {"candidate", "candidate_degraded"} and not daily.candidate_data_date:
        return "資料日期未提供"
    if status == "candidate":
        return "待研究"
    if status == "candidate_degraded":
        return "資料需複核"
    if status in {"stale", "future_blocked"}:
        return "日期不可用"
    if status in {"missing", "read_failure"}:
        return "來源待檢查"
    return _daily_quality_text(status)


def _candidate_reason_for_symbol(
    daily: WorkbenchDailyEvidence, symbol: str
) -> str | None:
    """只接受原理由文字明確帶有完整股票代號前綴的對應。"""

    prefixes = (f"{symbol}：", f"{symbol}:")
    matches = tuple(
        reason
        for reason in daily.candidate_reasons
        if any(reason.startswith(prefix) for prefix in prefixes)
    )
    return "\n".join(matches) if matches else None


def _diagnostic_status_group(status: str) -> str:
    status = status.strip().lower()
    if status in {"done", "passed", "ready", "completed", "accepted"}:
        return "passed"
    if status in {"blocked", "action_required", "error", "failed", "invalid_evidence"}:
        return "blocked"
    if status in {"manual_required", "waiting_for_time", "pending", "warning", "degraded", "partial", "stale"}:
        return "waiting"
    if status in {"observed", "verified"}:
        return "observed"
    if status in {"running", "in_progress"}:
        return "active"
    return "unknown"


def _daily_evidence_state_parts(daily: WorkbenchDailyEvidence) -> list[str]:
    parts: list[str] = []
    if daily.outcome_ready > 0:
        parts.append(f"已成熟 {daily.outcome_ready}")
    if daily.outcome_pending > 0:
        parts.append(f"尚待成熟 {daily.outcome_pending}")
    if daily.outcome_missing > 0:
        parts.append(f"缺件 {daily.outcome_missing}")
    return parts or ["尚未形成"]


def _daily_evidence_surface_line(daily: WorkbenchDailyEvidence) -> str:
    if daily.evidence_event_count == 0:
        return "後續證據：尚無可核對結果；不代表零風險。"
    states = []
    if daily.outcome_ready > 0:
        states.append("已有成熟結果")
    if daily.outcome_pending > 0:
        states.append("仍待自然成熟")
    if daily.outcome_missing > 0:
        states.append("有缺件")
    state_text = "、".join(states) if states else "成熟度未知"
    return f"後續證據：{state_text}；數量與來源限制見展開詳情。"


def _daily_research_fallback_line(packet: ResearchFallbackPacket | None) -> str:
    if packet is None or packet.status == "not_needed":
        return ""
    user_reason = _fallback_user_reason(packet)
    revisit = packet.revisit_date or "尚無法判定"
    if packet.status == "pending_natural_evidence" and packet.revisit_date:
        revisit = f"{packet.revisit_date}（官方交易日估算）"
    revisit_text = (
        f"預計再檢視：{revisit}。"
        if packet.revisit_date
        else "再檢視日期：尚未提供。"
    )
    return (
        f"研究限制：{user_reason} {revisit_text}"
        "目前不能下有效機率、權重或買賣結論。"
    )


def _fallback_user_reason(packet: ResearchFallbackPacket) -> str:
    if packet.status == "missing_data":
        return "缺少這次推薦的後續證據。"
    if packet.status == "missing_source":
        return "缺少每日證據來源。"
    if packet.status == "pending_capture":
        return "缺少這次推薦的後續價格紀錄。"
    if packet.status == "pending_natural_evidence":
        return "這次推薦的後續價格觀測尚未成熟。"
    if packet.status == "blocked_identity_or_cost":
        return "推薦、來源或成本版本不一致。"
    if packet.status == "blocked_provenance":
        return "證據來源尚未完成核對。"
    if packet.status == "blocked_scope":
        return "決策日與資料日不一致。"
    if packet.status == "read_failure":
        return "每日證據來源目前讀取失敗。"
    return "目前無法確認缺口。"


def _daily_learning_surface_line(learning: object, projection: object = None) -> str:
    if projection is not None:
        if getattr(projection, "verified_lane", None) is not None:
            return "學習狀態：已有核驗的自然成熟資料；適用範圍請展開來源詳情。"
        if getattr(projection, "data_recorded_status", None) == "recorded":
            return "學習狀態：已記錄預測資料，仍待自然成熟；可靠度未知。"
        if getattr(projection, "status", None) == "blocked_provenance":
            return "學習狀態：來源尚未核對；不以歷史回放代替自然證據。"
        return "學習狀態：仍有來源缺口；請展開詳情查核。"
    if learning is None:
        return "學習狀態：來源缺失，不能判定模型狀態。"
    active_pointer = str(getattr(learning, "active_pointer_status", "unknown") or "unknown").strip().lower()
    active_sample = getattr(learning, "active_natural_matured_sample_count", None)
    if active_pointer == "active" and active_sample is not None and active_sample > 0:
        return "學習狀態：已有自然成熟樣本；模型狀態仍需複核。"
    if active_pointer == "rule_only":
        return "學習狀態：尚待自然成熟樣本；候選僅供研究。"
    if active_sample == 0:
        return "學習狀態：目前沒有自然成熟樣本；候選僅供研究。"
    return "學習狀態：模型資料尚待複核；候選僅供研究。"


def _detail_status(item: object) -> str:
    return str(getattr(item, "status", getattr(item, "severity", "")) or "")


def _human_action_count(dashboard: WorkbenchDashboardDTO) -> int:
    return sum(
        1
        for item in dashboard.action_items
        if str(getattr(item, "status_classification", "human_review"))
        == MACHINE_STATUS_HUMAN_REVIEW
    )


def _machine_action_count(dashboard: WorkbenchDashboardDTO) -> int:
    return len(dashboard.action_items) - _human_action_count(dashboard)


def _machine_background_count(dashboard: WorkbenchDashboardDTO) -> int:
    attention = {
        MACHINE_STATUS_INVALID_EVIDENCE,
        MACHINE_STATUS_MACHINE_CANDIDATE,
        MACHINE_STATUS_MACHINE_DEGRADED,
        MACHINE_STATUS_SOURCE_MISSING,
        MACHINE_STATUS_STALE,
        MACHINE_STATUS_UNKNOWN,
        MACHINE_STATUS_WAITING_FOR_TIME,
    }
    return sum(
        1
        for item in dashboard.background_evidence_feed
        if str(getattr(item, "status_classification", "")).strip() in attention
    )


def _format_card_lines(lines: list[str]) -> str:
    return "\n".join(f"• {_localize_workbench_text(line)}" for line in lines if str(line).strip())


def _localize_chip_label(text: str) -> str:
    token_map = {
        "readiness_weekly_history": "每週歷史",
        "readiness_multi_day_dry_run": "多日 dry-run",
        "readiness_source_gaps": "來源缺口",
        "replay_summary_manual_review": "replay 覆盤",
        "weekly_history": "每週歷史",
        "multi_day_dry_run": "多日 dry-run",
        "manual_review_note": "人工註記",
        "scheduler_off": "排程關閉",
        "watchlist_trigger": "觀察清單觸發",
        "portfolio_review": "持倉覆盤",
        "evidence_review": "證據覆盤",
    }
    return token_map.get(text, display_workbench_value(text))


def _localize_workbench_text(text: str) -> str:
    replacements = {
        "manual_required": "需要人工覆盤",
        "waiting_for_time": "等待真實時間累積",
        "action_required": "需要處理",
        "blocked": "封鎖",
        "manual_observed": "人工已觀測",
        "passed": "通過",
        "missing": "缺漏",
        "source_missing": "來源缺件",
        "invalid_evidence": "證據無效",
        "machine_candidate": "機器候選",
        "machine_verified": "機器已驗證",
        "machine_degraded": "機器觀測降級",
        "stale": "資料過期（stale）",
        "unknown": "未知",
        "degraded": "降級",
        "records observed": "筆已觀測",
        "record observed": "筆已觀測",
        "Weekly review history": "每週覆盤歷史",
        "Multi-day dry-run": "多日 dry-run",
        "Multi-day dry-run record": "多日 dry-run 紀錄",
        "Scheduler write-mode": "排程器寫入模式",
        "Production scheduler remains off": "正式排程器維持關閉",
        "must accumulate in real time": "必須靠真實時間累積",
        "replay cannot replace this gate": "replay 不可取代這個 gate",
        "review item": "待判讀項目",
        "Scheduler gate": "排程 Gate",
        "Replay summary gap": "Replay 摘要缺口",
        "Replay summary diagnostics": "Replay 摘要診斷",
        "Replay summary": "Replay 摘要",
        "diagnostics": "診斷訊號",
        "Decision snapshot freshness": "決策快照新鮮度",
        "Evidence gate status": "證據門檻狀態",
        "Manual review note": "人工覆盤註記",
        "source trace": "來源追蹤",
        "degraded reason": "降級原因",
        "read-only": "唯讀",
        "Read-only": "唯讀",
        "scheduler": "排程器",
        "production scheduler": "正式排程器",
        "simulated scheduler": "模擬排程器",
        "scoring": "評分",
        "portfolio": "持倉",
        "backtest": "回測",
        "lifecycle": "生命週期",
        "Historical replay JSON summary": "歷史 replay 摘要",
        "research evidence only": "僅供研究證據使用",
        "does not replace real weekly or multi-day scheduler gates": "不可取代真實每週或多日排程 gate",
        "Recommendations source uses only persisted results": "推薦來源只使用已保存結果",
        "canonical_payload_sha256:": "已核驗保存結果 payload SHA-256：",
        "Forward outcomes are capped by replay_data_as_of_date": "forward outcome 受 replay_data_as_of_date 限制",
        "Production scheduler remains separate and is not enabled by this replay": "正式排程器與 replay 分離，且不會被 replay 啟用",
        "Phase 0 weekly history": "Phase 0 每週歷史",
        "weekly history": "每週歷史",
        "multi-day dry-run": "多日 dry-run",
        "source gaps": "來源缺口",
        "source gap": "來源缺口",
        "readiness_weekly_history": "每週歷史",
        "readiness_multi_day_dry_run": "多日 dry-run",
        "readiness_source_gaps": "來源缺口",
        "replay_summary_manual_review": "replay 覆盤",
        "manual_review_note": "人工註記",
        "watchlist_trigger": "觀察清單觸發",
        "portfolio_review": "持倉覆盤",
        "evidence_review": "證據覆盤",
        "after_manual_review": "人工覆盤後",
        "daily_until_3": "每日直到 3 筆",
        "weekly_until_3": "每週直到 3 筆",
        "pending_future_data": "等待未來資料",
        "source_missing_screening_matrix": "缺 screening matrix 來源",
        "recommendation": "推薦",
        "evidence": "證據",
    }
    localized = str(text)
    for source, target in sorted(replacements.items(), key=lambda item: len(item[0]), reverse=True):
        localized = localized.replace(source, target)
    return localized


def _format_detail_body(item: object) -> str:
    lines = [
        "唯讀邊界：此處只展示 WorkbenchDashboardDTO 既有欄位；不寫資料庫、不標記完成、不啟用排程器。",
        "",
    ]
    for label, field_name in (
        ("項目代號", "item_id"),
        ("步驟代號", "step_id"),
        ("摘要", "summary"),
        ("代碼", "code"),
        ("來源", "source"),
        ("來源類型", "source_type"),
        ("來源名稱", "source_label"),
        ("機器處理分類", "status_classification"),
        ("來源追蹤", "source_trace"),
        ("推薦結果 ID", "result_id"),
        ("股票代號", "stock_code"),
        ("Candidate key", "candidate_key"),
        ("身份狀態", "identity_status"),
        ("研究意向", "decision_status"),
        ("提醒狀態", "reminder_status"),
        ("到期狀態", "due_status"),
        ("下次檢視時間", "next_review_at"),
        ("Journal 原始檢視時間", "recorded_next_review_at"),
        ("Revision ID", "revision_id"),
        ("提醒 Revision ID", "reminder_revision_id"),
        ("Revision of", "revision_of"),
        ("Continuity event ID", "continuity_event_id"),
        ("來源 snapshot ID", "source_snapshot_id"),
        ("來源 snapshot hash", "source_snapshot_hash"),
        ("決策日期", "decision_date"),
        ("歷史筆數", "history_count"),
        ("研究筆記", "note"),
        ("降級原因", "degraded_reason"),
        ("節奏", "cadence"),
        ("關聯項目", "linked_item_ids"),
        ("人工提示", "guidance"),
        ("下鑽目標", "drilldown_target"),
        ("寫入意圖", "write_intent"),
        ("診斷訊號", "diagnostics"),
    ):
        if not hasattr(item, field_name):
            continue
        value = getattr(item, field_name)
        if value is None or value == "" or value == ():
            continue
        lines.append(f"- {label}: {_format_detail_value(value)}")
    lines.extend(
        (
            "",
            "欄位可用性",
            "- snapshot hash：未知（目前 DTO 未提供；UI 不自行重建）",
            "- schema 版本：未知（目前 DTO 未提供）",
            "- Gate 細項：未知（請以下鑽頁面的既有 evidence／readiness 結果為準）",
        )
    )
    return "\n".join(lines)


def _format_detail_value(value: object) -> str:
    if isinstance(value, (tuple, list)):
        return "；".join(_format_detail_token(item) for item in value) or "無"
    if isinstance(value, bool):
        return "是" if value else "否"
    return _format_detail_token(value)


def _format_detail_token(value: object) -> str:
    raw = str(value)
    display = display_workbench_value(raw)
    if raw == display:
        return _localize_workbench_text(raw)
    return _localize_workbench_text(display.replace(f"（{raw}）", ""))


def _find_replay_summary(items: tuple[WorkbenchEvidenceSummary, ...]) -> WorkbenchEvidenceSummary | None:
    for item in items:
        if item.item_id == "historical_replay":
            return item
    return None


def _humanize_replay_diagnostic(token: str) -> str:
    text = str(token)
    if text == "simulated_scheduler":
        return "模擬排程器：replay 來自模擬排程器，不是正式排程器。"
    if text.startswith("source_gap:"):
        return f"來源缺口：{display_workbench_value(text.split(':', 1)[1])}"
    if text.startswith("source_gap_coverage:"):
        return display_workbench_value(text)
    if text.startswith("payload_gap:"):
        return f"payload 缺口：{display_workbench_value(text.split(':', 1)[1])}"
    if text.startswith("outcome_maturity:"):
        return display_workbench_value(text)
    if text.startswith("benchmark_coverage:"):
        return display_workbench_value(text)
    if text.startswith("industry_benchmark_coverage:"):
        return display_workbench_value(text)
    if text.startswith("missing_industry_benchmark:"):
        return display_workbench_value(text)
    if text.startswith("pending_future_data:"):
        return display_workbench_value(text)
    if text.startswith("phase0_gate_not_satisfied:"):
        return display_workbench_value(text)
    if text.startswith("replay_direction_assessment:"):
        return display_workbench_value(text)
    return display_workbench_value(text)


def _format_phase0_gate_text(dashboard: WorkbenchDashboardDTO) -> str:
    weekly = _ratio_for_item(dashboard, "weekly_history") or "尚未就緒"
    dry_run = _ratio_for_item(dashboard, "multi_day_dry_run") or "尚未就緒"
    evidence_gate = next(
        (item for item in dashboard.status_strip if item.item_id == "evidence_gate"),
        None,
    )
    credit_text = (
        "formal evidence credit 已授權"
        if evidence_gate is not None and "formal_credit_authorized=true" in (evidence_gate.summary or "")
        else "formal evidence credit 尚未授權"
    )
    return (
        f"Phase 0 每週歷史 {weekly} 與多日 dry-run {dry_run} 仍是真實時間 gate；"
        f"replay 不可取代；{credit_text}。"
    )


def _format_phase0_ratio_text(dashboard: WorkbenchDashboardDTO) -> str:
    weekly = _ratio_for_item(dashboard, "weekly_history") or "尚未就緒"
    dry_run = _ratio_for_item(dashboard, "multi_day_dry_run") or "尚未就緒"
    return f"weekly history {weekly}｜multi-day dry-run {dry_run}"


def _phase0_waiting_tooltip(dashboard: WorkbenchDashboardDTO) -> str:
    waiting_count = sum(
        1 for item in dashboard.daily_checklist if str(item.status) == "waiting_for_time"
    )
    ratio_text = _format_phase0_ratio_text(dashboard)
    if waiting_count:
        return (
            "【等待真實時間】\n"
            f"目前有 {waiting_count} 項仍在等待真實市場時間與資料累積。\n"
            f"{ratio_text}\n"
            "不可用 fixture、手動改表或 replay 補齊；請依實際交易日讓排程／人工覆盤自然累積。"
        )
    return (
        "【時間 gate 已有觀測】\n"
        f"{ratio_text}\n"
        "這只表示目前的 readiness／具名核准觀測已達門檻；仍須查看 evidence gate 摘要，"
        "formal credit 與 production scheduler 不會因 3/3 自動開啟。"
    )


def _ratio_for_item(dashboard: WorkbenchDashboardDTO, item_id: str) -> str | None:
    for item in dashboard.daily_checklist:
        if item.item_id != item_id:
            continue
        match = re.search(r"\b\d+/\d+\b", f"{item.label} {item.summary}")
        return match.group(0) if match else None
    for item in dashboard.evidence_summary:
        if item.item_id != item_id:
            continue
        match = re.search(r"\b\d+/\d+\b", f"{item.label} {item.summary}")
        return match.group(0) if match else None
    return None


def _optional_date_text(value: date | None) -> str:
    return value.isoformat() if type(value) is date else "未知"


def _latest_capture_status_text(dashboard: WorkbenchDashboardDTO) -> str:
    capture = dashboard.latest_capture_status
    labels = {
        "unknown": "未知",
        "saved": "已有快照",
        "failed": "擷取失敗",
        "timeout": "擷取逾時",
    }
    parts = [labels.get(capture.status, "未知")]
    if capture.decision_date is not None:
        parts.append(f"決策日 {capture.decision_date.isoformat()}")
    if capture.run_id:
        parts.append(f"run {capture.run_id}")
    if capture.failure_reason:
        reason = capture.failure_reason
        detail = {
            "snapshot_cli_timeout": "快照產生逾時",
            "snapshot_capture_failed": "快照未保存",
        }.get(reason, reason)
        parts.append(f"原因 {detail}（{reason}）")
    if capture.status == "timeout" and capture.snapshot_saved is None:
        parts.append("保存結果未知")
    return "；".join(parts)


def _latest_capture_overview_text(dashboard: WorkbenchDashboardDTO) -> str:
    capture = dashboard.latest_capture_status
    labels = {
        "unknown": "未知",
        "saved": "已保存",
        "failed": "失敗",
        "timeout": "逾時",
    }
    text = f"最近保存：{labels.get(capture.status, '未知')}"
    if capture.decision_date is not None:
        text += f"（{capture.decision_date.isoformat()}）"
    if capture.status == "timeout" and capture.snapshot_saved is None:
        text += "；保存結果未知"
    return text


def _yes_no(value: bool) -> str:
    return "是" if value else "否"


def _humanize_warning(token: object) -> str:
    text = str(token)
    if text.startswith("workbench_source_degraded:"):
        return "工作台來源降級：" + text.split(":", 1)[1]
    if text.startswith("degraded_source:"):
        return "降級來源：" + display_workbench_value(text.split(":", 1)[1])
    if "historical_replay" in text or text in {
        "simulated_scheduler",
        "not_production_readiness",
        "missing_industry_benchmark",
        "pending_insufficient_future_data",
    }:
        return _localize_workbench_text(display_workbench_value(text))
    return _localize_workbench_text(display_workbench_value(text))
