"""個股研究 Advice 區塊呈現。"""

from app_module.decision_presentation import decision_reason_label, format_decision_presentation
from ui_qt.views.stock_research.formatters import _advice_action_label, _bp_text, _join_or_missing


def render_advice_content(layout, advice, position, presentation_service, wrapped_label, missing_panel):
    presentation = (
        presentation_service.from_report_parts(advice, position)
        if advice.recommendation is not None else None
    )
    if presentation is not None and advice.recommendation is not None:
        layout.addWidget(
            wrapped_label(
                "共用呈現契約（唯讀）\n" + format_decision_presentation(presentation)
            )
        )
    if advice.recommendation is None:
        if advice.saved_analysis is not None:
            saved = advice.saved_analysis
            layout.addWidget(wrapped_label(
                f"保存分析狀態：{saved.status}\n{saved.message or '沒有可顯示的保存分析。'}"
            ))
        layout.addWidget(missing_panel(_join_or_missing(advice.limitations, "目前沒有適用 Advice。")))
        return
    rec = advice.recommendation
    action = _advice_action_label(rec.advice_action.value)
    text = (
        f"適用狀態：{action}\n"
        f"分類：{rec.classification.value}\n"
        f"資料品質：{rec.data_quality or '—'}\n"
        f"決策日：{rec.decision_date or '—'}｜資料日：{rec.data_as_of_date or '—'}\n"
        f"適用期間：{rec.holding_horizon or '未提供'}｜檢視頻率：{rec.review_cadence or '未提供'}"
    )
    layout.addWidget(wrapped_label(text))
    for title, values in (
        ("觸發條件／進場論點", (rec.entry_thesis,) if rec.entry_thesis else ()),
        ("支持理由", rec.why_reasons),
        (
            "反對證據／政策限制",
            tuple(decision_reason_label(value) for value in rec.why_not_reasons),
        ),
        ("失效條件", rec.invalidation_conditions),
        ("主要風險", tuple(decision_reason_label(value) for value in rec.risk_reasons)),
        (
            "警告／拒絕理由",
            tuple(
                decision_reason_label(value)
                for value in (*rec.warnings, *rec.refusal_reasons)
            ),
        ),
    ):
        if values:
            layout.addWidget(wrapped_label(f"{title}：" + "；".join(values)))
    if rec.source_trace:
        layout.addWidget(wrapped_label("來源追溯：" + "；".join(rec.source_trace)))
    if advice.rule_reasons:
        layout.addWidget(wrapped_label("Rule reasons：" + "；".join(advice.rule_reasons)))
    if advice.ml_reasons:
        layout.addWidget(wrapped_label("ML reasons（分開呈現）：" + "；".join(advice.ml_reasons)))
    layout.addWidget(wrapped_label(
        f"Rule／ML 關係：{advice.agreement}\n"
        "此 Advice 不代表機率、目標價、勝率或自動交易指令。"
    ))
    if advice.portfolio is not None:
        portfolio = advice.portfolio
        layout.addWidget(wrapped_label(
            "持倉風控限制：已有既有 Portfolio Advice snapshot；"
            f"目前權重 {_bp_text(portfolio.current_weight_bp)}、"
            f"可執行權重 {_bp_text(portfolio.executable_weight_bp)}，詳見持倉分頁。"
        ))
    elif position is None or not position.is_holding:
        layout.addWidget(wrapped_label(
            "持倉風控限制：目前沒有持有中的持倉 row，未套用持倉限制。"
        ))
    else:
        layout.addWidget(wrapped_label(
            "持倉風控限制：已有持倉，但本次沒有既有 Portfolio Advice snapshot；"
            "請依持倉健康狀態／退出分析既有唯讀契約判讀，不由報告 UI 推導。"
        ))
