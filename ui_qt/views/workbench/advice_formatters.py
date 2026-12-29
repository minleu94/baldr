"""決策工作台 Advice 契約完整性與唯讀 HTML 呈現格式化工具。"""

from __future__ import annotations

from html import escape
import re

from ui_qt.theme import MIDNIGHT_ANALYST


def _advice_warning_text(value: object) -> str:
    """把已知 Advice 診斷碼轉成白話，未知值原樣保留以供追溯。"""

    raw = str(value or "").strip()
    known = {
        "evidence_quality_missing": "缺少合格證據，不能產生 Advice。",
        "guided_mode_strategy_not_promoted": "策略尚未通過升格核驗；Advice 仍供你判斷。",
        "guided_mode_strategy_advice_contract_missing_or_unverified": (
            "此策略版本的作者說明缺少或未核驗；仍提供 Advice，請將此限制納入判斷。"
        ),
        "strategy_lifecycle_not_qualified": "策略生命週期尚未通過核驗；Advice 仍供你判斷。",
        "strategy_parameters_not_locked": "策略參數尚未鎖定；請將此限制納入判斷。",
        "strategy_disclosure_incomplete": "策略揭露尚未完整；請將此限制納入判斷。",
        "strategy_advice_contract_missing_or_unverified": "策略版本說明未提供或未核驗；不阻擋 Advice。",
        "risk_budget_unavailable": "缺少已核驗的風險預算，不能提供配置。",
        "execution_feasibility_not_confirmed": "可成交性尚未核實。",
        "promoted_strategy_acceptance_evidence_missing": (
            "策略標示為 promoted，但缺少正式採用、參數鎖定與揭露證據。"
        ),
        "candidate_data_date_missing": "候選資料日期缺失，不能用決策日代替。",
        "verified_recommendation_read_missing": "當日候選缺少通過身分核對的保存結果。",
        "推薦 snapshot 日期晚於決策日，已阻擋使用": "保存推薦的日期晚於決策日，已阻擋使用。",
        "推薦 snapshot 不是目前決策日，候選只保留為 stale 參考": "保存推薦不是目前決策日的資料，只能作為過期參考。",
        "候選 result_id 與每日 recommendation event identity 未對上": "候選結果與每日證據的身分未對上，不能視為同一筆。",
        "隔離 learning receipt 尚無 natural matured sample；不與正式 evidence outcome 混算": "隔離學習資料尚無自然成熟樣本，不與正式證據結果混算。",
        "learning projection 尚無 typed verified natural evidence；80% 可靠度未知": "尚無通過核驗的自然成熟證據；80% 的可靠度未知。",
        "learning evidence provenance 未通過；Workbench 不顯示 reliability": "學習證據來源未通過核驗，不能顯示可靠度。",
    }
    blocked = re.fullmatch(
        r"當日候選狀態為「(future_blocked|stale)」；未注入 Advice。請檢查每日來源日期、品質與保存結果身份。",
        raw,
    )
    if blocked:
        date_issue = "日期晚於決策日" if blocked.group(1) == "future_blocked" else "資料已過期"
        return f"候選{date_issue}，未提供建議；請核對來源日期、品質與保存結果身分。"
    cohort = re.fullmatch(
        r"完整 cohort identity 的 recommendation_included 事件 (\d+) 筆；另有 (\d+) 筆不完整 identity 被跳過",
        raw,
    )
    if cohort:
        return f"身分完整的推薦證據 {cohort.group(1)} 筆；另有 {cohort.group(2)} 筆身分不完整，已跳過。"
    return known.get(raw, raw or "未提供警告內容。")


def _advice_presentation_sections_html(sections: list[str]) -> str:
    """將 Advice 唯讀文字分成可掃讀區塊；來源值一律當純文字處理。"""

    return _readonly_sections_html(
        sections,
        warning_titles=("限制", "作者說明"),
    )


def _daily_trace_sections_html(text: str) -> str:
    """把每日來源純文字依標題分區；保留外層捲動並突出排除限制。"""

    headings = {
        "本次結果",
        "候選來源與範圍",
        "篩選與排除",
        "證據成熟度觀察",
    }
    lines = str(text or "").splitlines()
    if not lines:
        return _readonly_sections_html([], warning_titles=("篩選與排除",))
    sections = [lines[0]]
    current: list[str] = []
    for line in lines[1:]:
        if line in headings:
            if current:
                sections.append("\n".join(current))
            current = [line]
        elif current:
            current.append(line)
        else:
            current = [line]
    if current:
        sections.append("\n".join(current))
    return _readonly_sections_html(
        sections,
        warning_titles=("篩選與排除",),
    )


def _readonly_sections_html(
    sections: list[str],
    *,
    warning_titles: tuple[str, ...],
) -> str:
    """用共用卡片層級呈現唯讀來源段落，並安全 escape 所有來源值。"""

    rendered: list[str] = []
    for index, section in enumerate(sections):
        lines = section.splitlines()
        if not lines:
            continue
        title = escape(lines[0])
        body = "<br>".join(escape(line) for line in lines[1:] if line)
        accent = (
            MIDNIGHT_ANALYST.warning
            if any(title_key in lines[0] for title_key in warning_titles)
            else MIDNIGHT_ANALYST.accent
        )
        margin = "0" if index == 0 else "8px 0 0 0"
        rendered.append(
            "<div style=\""
            f"margin:{margin}; padding:7px 9px; "
            f"background-color:{MIDNIGHT_ANALYST.surface_1}; "
            f"border-left:3px solid {accent}; border-radius:4px;\">"
            f"<div style=\"color:{accent}; font-weight:700; margin-bottom:4px;\">"
            f"{title}</div>"
            f"<div style=\"color:{MIDNIGHT_ANALYST.text_primary}; line-height:1.35;\">"
            f"{body}</div></div>"
        )
    return "<html><body style=\"margin:2px;\">" + "".join(rendered) + "</body></html>"


def _advice_contract_completeness(item: object) -> str:
    """區分 Advice 證據缺件與不阻擋輸出的選填策略作者說明。"""

    source_missing, author_only_missing = _missing_advice_contract_fields(item)
    lines: list[str] = []
    if source_missing:
        lines.append("Advice 證據欄位待核對：" + "、".join(source_missing) + "。")
        lines.append(
            "同筆保存結果／來源欄位待核對："
            + "、".join(source_missing)
            + "；若本列顯示「回查這筆保存推薦結果」入口，請核對同一原件；"
            "沒有精確回查入口或原件未提供時仍保留未知，不另選其他結果。"
        )
    else:
        lines.append("Advice 核心欄位與來源追溯可判讀；仍須依資料品質與列示限制判斷。")
    if author_only_missing:
        lines.append(
            "策略版本選填說明未提供："
            + "、".join(author_only_missing)
            + "。這些欄位不阻擋 Advice；系統不會偽稱它們是作者聲明。若要保存，請以新版本補充。"
        )
    if _has_explicit_unavailable_confidence(item):
        lines.append("決策信心不可用：目前沒有可用校準分級；不可解讀為勝率。")
    explicit_unknown = _explicit_unknown_advice_source_fields(item)
    if explicit_unknown:
        lines.append(
            "明確未知／未提供欄位仍是限制："
            + "、".join(explicit_unknown)
            + "；欄位狀態有明示，不代表來源或證據已核驗。"
        )
    if source_missing:
        lines.append("未知或缺少來源的證據不會由排名分數、其他股票或空白欄位代填。")
    return "\n".join(lines)


def _missing_advice_contract_fields(
    item: object,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """分開需回查的 Advice 證據與選填的策略作者說明。"""

    source_fields = (
        ("why_reasons", "成立理由"),
        ("confidence_tier", "信心層級"),
        ("evidence_tier", "證據層級"),
        ("market_regime", "市場狀態"),
        ("strategy_version", "策略版本"),
        ("liquidity_state", "流動性狀態"),
        ("execution_feasibility", "可成交性"),
        ("data_quality", "資料品質"),
        ("decision_date", "決策日"),
        ("data_as_of_date", "資料日"),
        ("source_trace", "來源追溯"),
    )
    author_fields = (
        ("entry_thesis", "進場論點"),
        ("invalidation_conditions", "失效條件"),
        ("holding_horizon", "策略持有期間"),
        ("review_cadence", "策略檢視頻率"),
    )

    def has_value(name: str) -> bool:
        if name == "source_trace":
            return _has_advice_source_trace(item)
        if name == "why_reasons":
            return _has_advice_rationale(item)
        if name == "confidence_tier":
            return _has_advice_confidence_value(item)
        if _has_explicit_unknown_source_value(item, name):
            return True
        return _has_advice_contract_value(getattr(item, name, None))

    def missing_labels(fields: tuple[tuple[str, str], ...]) -> tuple[str, ...]:
        return tuple(label for name, label in fields if not has_value(name))

    return missing_labels(source_fields), missing_labels(author_fields)


def _has_advice_rationale(item: object) -> bool:
    return any(
        _has_advice_contract_value(getattr(item, name, None))
        for name in ("why_reasons", "why_not_reasons", "refusal_reasons")
    )


def _has_explicit_unavailable_confidence(item: object) -> bool:
    """明確的 unavailable 是完整狀態值，不代表有可用的信心分級。"""

    value = str(getattr(item, "confidence_tier", "") or "").strip().casefold()
    return value == "unavailable"


def _has_advice_confidence_value(item: object) -> bool:
    value = getattr(item, "confidence_tier", None)
    return _has_advice_contract_value(value) or _has_explicit_unavailable_confidence(item)


def _has_explicit_unknown_source_value(item: object, field_name: str) -> bool:
    if field_name not in {
        "evidence_tier",
        "market_regime",
        "strategy_version",
        "liquidity_state",
        "execution_feasibility",
        "data_quality",
    }:
        return False
    value = str(getattr(item, field_name, "") or "").strip().casefold()
    return value in {"unknown", "unavailable", "not provided", "not_provided", "未知", "未提供"}


def _explicit_unknown_advice_source_fields(item: object) -> tuple[str, ...]:
    labels = {
        "evidence_tier": "證據成熟度",
        "market_regime": "市場狀態",
        "strategy_version": "策略版本",
        "liquidity_state": "流動性狀態",
        "execution_feasibility": "可成交性",
        "data_quality": "資料品質",
    }
    return tuple(
        label
        for field_name, label in labels.items()
        if _has_explicit_unknown_source_value(item, field_name)
    )


def _has_advice_contract_value(value: object) -> bool:
    if isinstance(value, str):
        normalized = value.strip().casefold()
        return normalized not in {
            "",
            "unknown",
            "unavailable",
            "not provided",
            "not_provided",
            "n/a",
            "na",
            "未知",
            "未提供",
        }
    if isinstance(value, (tuple, list)):
        return bool(value) and all(_has_advice_contract_value(item) for item in value)
    return value is not None


def _has_advice_source_trace(item: object) -> bool:
    """來源型別名稱本身不算追溯；需有結果 ID 或具體來源／拒絕依據。"""

    if _has_advice_contract_value(getattr(item, "source_result_id", None)):
        return True
    trace = getattr(item, "source_trace", None)
    values = trace if isinstance(trace, (tuple, list)) else (trace,)
    generic_kinds = {"recommendationresultdto", "recommendationexecution"}
    return any(
        _has_advice_contract_value(value)
        and str(value).strip().casefold() not in generic_kinds
        for value in values
    )


def _advice_mode_label(value: str) -> str:
    return {"GUIDED": "引導模式", "PROFESSIONAL": "Professional 模式"}.get(value, value or "未知")


def _compact_advice_text(value: str, max_length: int = 90) -> str:
    if len(value) <= max_length:
        return value
    return value[: max_length - 3] + "…（完整內容見下方詳情）"
