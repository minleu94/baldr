"""個股研究首頁的每日快照條件呈現。"""

from collections.abc import Mapping, Sequence


def render_daily_condition(label, context, report, source_problem, reason_text):
    """首屏只呈現 service 對 pinned row 已算好的整體三態。"""

    if context is None or context.source_kind != "daily_market_research_snapshot":
        label.clear()
        label.setToolTip("")
        label.setVisible(False)
        return
    label.setVisible(True)
    if source_problem:
        label.setText(
            "每日研究條件：未知（來源未核驗）｜返回每日研究條件更新快照重讀；"
            f"原因：{source_problem}。此狀態不是不符合，也不取代報告內既有 Advice。"
        )
        label.setToolTip(
            f"manifest identity：{context.source_snapshot_id}\n"
            f"manifest SHA-256：{context.source_snapshot_hash}\n"
            f"cohort：{getattr(context, 'daily_snapshot_cohort_id', '')}\n"
            f"source root：{getattr(context, 'daily_snapshot_root', '')}"
        )
        return

    shared = report.shared_daily_features
    readback = shared.get("readback") if isinstance(shared, Mapping) else None
    evaluation = readback.get("filter_evaluation") if isinstance(readback, Mapping) else None
    if not isinstance(evaluation, Mapping):
        label.setText(
            "每日研究條件：未知（整體條件讀回缺件）；返回每日研究條件更新快照重讀。"
        )
        return
    state = str(evaluation.get("combined_state") or "unknown")
    state_label = {
        "match": "符合",
        "no_match": "不符合",
        "unknown": "未知",
    }.get(state, "未知")
    keys = tuple(str(key) for key in evaluation.get("condition_keys", ()) or ())
    names = {
        "close_above_ma20": "收盤價高於 MA20",
        "close_above_ma60": "收盤價高於 MA60",
    }
    condition_names = "、".join(names.get(key, key) for key in keys) or "未知條件"
    mode = str(evaluation.get("combine_mode") or "未知")
    why = reason_text(evaluation.get("why", ()))
    why_not = reason_text(evaluation.get("why_not", ()))
    conditions = evaluation.get("conditions", ())
    condition_texts: list[str] = []
    if isinstance(conditions, Sequence) and not isinstance(conditions, (str, bytes)):
        for condition in conditions:
            if not isinstance(condition, Mapping):
                continue
            key = str(condition.get("key") or "")
            condition_state = str(condition.get("state") or "unknown")
            condition_label = {
                "match": "符合",
                "no_match": "不符合",
                "unknown": "未知",
            }.get(condition_state, "未知")
            relation = {
                "above": "高於",
                "below": "低於",
                "equal": "相等",
                "unknown": "關係未知",
            }.get(str(condition.get("relation") or "unknown"), "")
            detail = str(condition.get("reason") or "").strip()
            entry = f"{names.get(key, key)}：{condition_label}"
            if relation:
                entry += f"（{relation}）"
            if detail:
                entry += f"；{detail}"
            condition_texts.append(entry)
    reason_parts = [
        f"條件明細：{'；'.join(condition_texts)}" if condition_texts else "",
        f"支持：{why}" if why else "",
        f"不符合／未知原因：{why_not}" if why_not else "",
    ]
    detail = "｜".join(part for part in reason_parts if part)
    label.setText(
        f"每日研究條件（研究用途，非正式推薦）：{condition_names}（{mode}）→ {state_label}。"
        f"資料日：{readback.get('data_date') or '未知'}。"
        + (f" {detail}" if detail else "")
    )
    label.setToolTip(
        f"manifest identity：{context.source_snapshot_id}\n"
        f"manifest SHA-256：{context.source_snapshot_hash}\n"
        f"cohort：{getattr(context, 'daily_snapshot_cohort_id', '')}\n"
        f"condition keys：{getattr(context, 'daily_snapshot_condition_keys', '')}\n"
        f"combine mode：{getattr(context, 'daily_snapshot_combine_mode', '')}\n"
        f"source root：{getattr(context, 'daily_snapshot_root', '')}\n"
        "此整體條件來自個股報告 verified readback，不在 UI 重算。"
    )
