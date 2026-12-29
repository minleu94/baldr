"""決策工作台 Advice 狀態列與候選卡片面板渲染。"""

from __future__ import annotations

import re
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app_module.advice_dtos import AdviceAction, AdviceClassification
from app_module.workbench_dtos import WorkbenchDashboardDTO
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.workbench.advice_formatters import (
    _advice_mode_label,
    _advice_warning_text,
    _compact_advice_text,
)

def set_advice_state(
    self,
    state: str,
    extra_msg: str = "",
    *,
    warnings: tuple[str, ...] = (),
    diagnostic_details: tuple[str, ...] = (),
):
    self._clear_advice_presentation_selection()
    self.advice_recommendation_model.set_rows(())
    self.advice_candidate_model.set_rows(())
    self.advice_portfolio_model.set_rows(())
    self._clear_advice_candidate_cards()
    self._expanded_advice_candidate_row = None
    self.advice_selection_card.setText("所選建議判讀：尚未選取；欄位未提供。")
    self.advice_selection_card.setVisible(False)
    self.advice_warning_status.setText("")
    self.advice_warning_status.setToolTip("")
    self.advice_warning_toggle.blockSignals(True)
    self.advice_warning_toggle.setChecked(False)
    self.advice_warning_toggle.blockSignals(False)
    self._advice_warning_collapsed_text = (
        f"查看資料與資格限制（{len(warnings)}）"
        if warnings else "查看資料與資格限制"
    )
    self.advice_warning_toggle.setText(self._advice_warning_collapsed_text)
    self.advice_warning_toggle.setVisible(
        state not in {"WAITING_FOR_ADVICE_DTO", "ADVICE_DTO_ERROR"}
        and (bool(warnings) or state in {"NO_ELIGIBLE_ADVICE", "NO_NEW_POSITION"})
    )
    self.advice_summary.setVisible(True)
    self.advice_warning_status.setVisible(False)
    self.nav_to_update_btn.setVisible(True)
    self.nav_to_recommend_btn.setVisible(True)
    self.advice_recommendation_table.setVisible(False)
    self.advice_summary_metrics.setVisible(False)
    self.advice_candidate_label.setVisible(False)
    self.advice_candidate_hint.setVisible(False)
    self.advice_candidate_cards.setVisible(False)
    self.advice_candidate_table.setVisible(False)
    self.advice_summary_hint.setVisible(False)
    self.advice_portfolio_table.setVisible(False)
    self.advice_portfolio_label.setVisible(False)
    self.advice_technical_diagnostics_button.blockSignals(True)
    self.advice_technical_diagnostics_button.setChecked(False)
    self.advice_technical_diagnostics_button.blockSignals(False)
    self.advice_technical_diagnostics_button.setText("查看技術診斷")
    self.advice_technical_diagnostics_button.setAccessibleName("查看 Advice 技術診斷")
    self.advice_technical_diagnostics_button.setAccessibleDescription(
        "展開本次 Advice 載入狀態的原始代碼與診斷文字。"
    )
    show_technical_diagnostics = state in {
        "WAITING_FOR_ADVICE_DTO",
        "NO_ELIGIBLE_ADVICE",
        "NO_NEW_POSITION",
        "ADVICE_DTO_ERROR",
    }
    self.advice_technical_diagnostics_button.setVisible(show_technical_diagnostics)
    self.advice_technical_diagnostics_text.setPlainText(
        f"狀態代碼：{state}\n"
        f"原始診斷：{extra_msg if extra_msg else '來源未提供。'}\n"
        + ("完整原因：\n" + "\n".join(f"• {detail}" for detail in diagnostic_details) + "\n"
           if diagnostic_details else "")
        + ("原始警告：\n" + "\n".join(f"• {warning}" for warning in warnings)
           if warnings else "原始警告：未回報。")
    )
    self.advice_technical_diagnostics_text.setVisible(False)
    if state == "WAITING_FOR_ADVICE_DTO":
        self.advice_empty_label.setText(
            "<b>【尚未載入今日策略建議】</b>　先按頁面上方「重新整理狀態」；若尚未保存推薦，前往「綜合選股」完成篩選並保存後再回來讀取。"
        )
        self.advice_empty_label.setAccessibleName("尚未載入今日策略建議")
        self.advice_empty_label.setAccessibleDescription(
            "重新整理工作台可讀取目前可用的建議；尚未保存推薦結果時，請先到綜合選股工作區執行並保存。"
        )
        self.advice_empty_widget.setVisible(True)
        self.advice_summary.setVisible(False)
        self.advice_warning_status.setVisible(False)
        self.nav_to_update_btn.setVisible(False)
        self.nav_to_recommend_btn.setVisible(False)
        self.advice_recommendation_table.setVisible(False)
        self.advice_candidate_label.setVisible(False)
        self.advice_candidate_table.setVisible(False)
        self.advice_portfolio_table.setVisible(False)
        self.advice_portfolio_label.setVisible(False)
        self.advice_portfolio_label.setVisible(False)
        self.advice_summary.setText("尚未載入策略建議；可重新整理以讀取目前來源。")
        self.advice_warning_status.setText("警告狀態：尚未載入。")
        self.advice_presentation_detail.setPlainText(
            "目前尚無已載入的建議；這不表示沒有建議、風險或警示。"
        )

    elif state == "NO_ELIGIBLE_ADVICE":
        if warnings:
            empty_state_text = (
                f"本次資料來源回報 {len(warnings)} 則限制，請先核對下方每一項。<br/>"
                "這些警告不會自動補齊缺失資料；請依來源與資料品質限制判斷 Advice。"
            )
        else:
            empty_state_text = (
                "本次來源沒有提供符合條件的建議、研究候選或配置列，也沒有說明原因。<br/>"
                "不能僅由空結果推斷資料完整或風險已解除。"
            )
        self.advice_empty_label.setText(
            "<b>【本次沒有可顯示的建議】</b>"
        )
        self.advice_empty_label.setToolTip(empty_state_text.replace("<br/>", "\n"))
        self.advice_empty_label.setAccessibleName("本次沒有可顯示的建議")
        self.advice_empty_label.setAccessibleDescription(
            "空結果不能證明資料完整或風險已解除。展開資料與資格限制查看來源回報。"
        )
        self.advice_empty_widget.setVisible(True)
        self.advice_recommendation_table.setVisible(False)
        self.advice_candidate_label.setVisible(False)
        self.advice_candidate_table.setVisible(False)
        self.advice_portfolio_table.setVisible(False)
        self.advice_summary.setText("本次沒有可顯示的建議；原因與限制可展開核對。")
        self.advice_warning_status.setText(
            "本次狀態：\n"
            + empty_state_text.replace("<br/>", "\n")
            + ("\n資料與資格限制：\n"
               + "\n".join(f"• {_advice_warning_text(warning)}" for warning in warnings)
            if warnings
            else "\n原警告：無原警告回報；這不代表沒有風險。")
        )
        self.advice_warning_status.setToolTip(
            "原始警告：\n" + "\n".join(f"• {warning}" for warning in warnings)
            if warnings else "未回報原始警告。"
        )
        self.advice_presentation_detail.setPlainText(
            "本次沒有符合條件的建議；畫面不會自行填入排名、機率或成本後結果。"
        )

    elif state == "NO_NEW_POSITION":
        self.advice_empty_label.setText(
            "<b>【暫不新增部位】</b>"
        )
        self.advice_empty_label.setToolTip(
            "這不是賣出或清倉指令；現有持倉需依其獨立證據判讀。"
            "展開資料與資格限制查看原因。"
        )
        self.advice_empty_label.setAccessibleName("本次結論：暫不新增部位")
        self.advice_empty_label.setAccessibleDescription(
            "目前證據不足以支持新增候選。這不是賣出或清倉指令。"
        )
        self.advice_empty_widget.setVisible(True)
        self.advice_summary.setText("暫不新增部位｜目前證據不足；現有持倉需另行判讀。")
        self.advice_warning_status.setText(
            "拒絕原因：\n"
            + (extra_msg or "來源未提供可讀的拒絕原因。")
            + ("\n資料與資格限制：\n"
               + "\n".join(f"• {_advice_warning_text(warning)}" for warning in warnings)
            if warnings
            else "\n原警告：無；拒絕原因仍列於此處。")
        )
        self.advice_warning_status.setToolTip(
            "原始拒絕原因：\n"
            + "\n".join(f"• {reason}" for reason in diagnostic_details)
            + ("\n原始警告：\n" + "\n".join(f"• {warning}" for warning in warnings)
               if warnings else "\n未回報原始警告。")
        )
        self.advice_presentation_detail.setPlainText(
            "共用證據詳情：Advice Policy 已 fail-closed；不補資料、排名、機率或配置。"
        )

    elif state == "ADVICE_DTO_ERROR":
        self.advice_empty_label.setText(
            "<b>【無法載入策略建議】</b><br/>"
            "工作台未能讀取目前的建議，先前內容已清除。若右上角「重新整理狀態」按鈕可用，可按它重試；若仍失敗，展開技術診斷並將內容交給維護者。"
        )
        self.advice_empty_label.setAccessibleName("無法載入策略建議")
        self.advice_empty_label.setAccessibleDescription(
            "先前建議已清除。請重新整理；若持續失敗，展開技術診斷並提供給維護者。"
        )
        self.advice_empty_widget.setVisible(True)
        self.advice_recommendation_table.setVisible(False)
        self.advice_candidate_label.setVisible(False)
        self.advice_candidate_table.setVisible(False)
        self.advice_portfolio_table.setVisible(False)
        self.advice_summary.setText("讀取失敗；舊建議已清除，請重試。")
        self.advice_warning_status.setText("警告狀態：載入失敗，舊警告已清除。")
        self.advice_presentation_detail.setPlainText(
            "目前建議狀態未知；畫面不保留先前結論。"
        )

    elif state == "READY":
        self.advice_empty_widget.setVisible(False)
        self.advice_summary_hint.setVisible(True)


def render_advice(self, dashboard: WorkbenchDashboardDTO) -> None:
    advice = dashboard.advice_dashboard
    if advice is None:
        self._set_advice_state("WAITING_FOR_ADVICE_DTO")
        return

    formal_rows = tuple(
        row for row in advice.recommendations
        if row.classification is AdviceClassification.FORMAL_ADVICE
    )
    candidate_rows = tuple(
        row for row in advice.recommendations
        if row.classification is AdviceClassification.PROFESSIONAL_CANDIDATE
    )
    portfolio_rows = advice.portfolio_rows if hasattr(advice, "portfolio_rows") else ()

    refusal_rows = tuple(
        row
        for row in formal_rows
        if row.advice_action is AdviceAction.NO_NEW_POSITION
        and not row.stock_code.strip()
    )

    if (
        refusal_rows
        and len(refusal_rows) == len(formal_rows)
        and not candidate_rows
        and not portfolio_rows
    ):
        refusal_reasons = tuple(
            dict.fromkeys(
                reason
                for row in refusal_rows
                for reason in (row.refusal_reasons or row.why_not_reasons)
            )
        )
        self._set_advice_state(
            "NO_NEW_POSITION",
            "；".join(_advice_warning_text(reason) for reason in refusal_reasons),
            warnings=tuple(advice.warnings),
            diagnostic_details=refusal_reasons,
        )
        return

    advice_rows = tuple(
        row
        for row in advice.recommendations
        if row.classification
        in {
            AdviceClassification.FORMAL_ADVICE,
            AdviceClassification.PROFESSIONAL_CANDIDATE,
        }
    )
    total_rows = len(advice_rows) + len(portfolio_rows)
    if total_rows == 0:
        self._set_advice_state(
            "NO_ELIGIBLE_ADVICE",
            "無合格 Advice 或配置列。",
            warnings=tuple(advice.warnings),
        )
        return

    self._set_advice_state("READY")
    self.advice_metric_cards["formal"].value_label.setText(
        str(len(formal_rows) + len(candidate_rows))
    )
    self.advice_metric_cards["research"].value_label.setText(str(len(candidate_rows)))
    self.advice_metric_cards["allocation"].value_label.setText(str(len(portfolio_rows)))
    self.advice_summary_metrics.setVisible(True)
    self.advice_summary.setText(
        f"唯讀摘要｜模式：{_advice_mode_label(advice.mode.value)}｜"
        f"決策日：{advice.decision_date or '未知'}｜資料日：{advice.data_as_of_date or '未知'}"
    )
    self.advice_summary_hint.setVisible(True)
    self.advice_recommendation_model.set_rows(formal_rows)
    self.advice_candidate_model.set_rows(advice_rows)
    advice_notices = [f"來源警告：{_advice_warning_text(warning)}" for warning in advice.warnings]
    advice_notices.extend(
        f"共用策略／資格限制：{_advice_warning_text(reason)}"
        for reason in self.advice_candidate_model.common_restrictions
    )
    self.advice_warning_status.setText(
        "\n".join(f"• {notice}" for notice in advice_notices)
        if advice_notices
        else "來源警告：未回報警告；不能因此推定沒有風險。"
    )
    self.advice_warning_status.setToolTip(
        "原始來源警告：\n" + "\n".join(f"• {warning}" for warning in advice.warnings)
        if advice.warnings else "未回報原始來源警告；不能因此推定沒有風險。"
    )
    self.advice_portfolio_model.set_rows(portfolio_rows)
    self.advice_recommendation_table.setVisible(False)
    self.advice_candidate_label.setVisible(bool(advice_rows))
    self.advice_candidate_hint.setVisible(bool(advice_rows))
    self._render_advice_candidate_cards(advice_rows)
    self.advice_candidate_cards.setVisible(bool(advice_rows))
    self.advice_candidate_table.setVisible(False)
    self.advice_portfolio_table.setVisible(bool(portfolio_rows))
    self.advice_portfolio_label.setVisible(bool(portfolio_rows))
    for table in (
        self.advice_recommendation_table,
        self.advice_candidate_table,
        self.advice_portfolio_table,
    ):
        self._fit_advice_table_height(table)
    self.advice_presentation_detail.setPlainText(
        "共用證據詳情：選取 Advice 列後顯示；"
        "缺少校準／成本後機率時維持不可用，不從排名分數推導。"
    )
    self.advice_selection_card.setText("所選 Advice 判讀：選取建議列後顯示。")


def render_advice_candidate_cards(self, rows: tuple[object, ...]) -> None:
    """將策略 Advice 列投影為可在原地展開的唯讀卡片。"""

    self._clear_advice_candidate_cards()
    self._expanded_advice_candidate_row = None
    for row_index, _row in enumerate(rows):
        card = QFrame(self.advice_candidate_cards)
        card.setObjectName("adviceCandidateCard")
        card.setProperty("advice_candidate_row", row_index)
        card.setAccessibleDescription(
            "展開後依序核對每日來源、閱讀完整判讀，再記錄此筆研究決定。"
        )
        card.setToolTip("點擊卡片查看此 Advice 詳情。")
        card.setCursor(Qt.PointingHandCursor)
        card.installEventFilter(self)
        card.setProperty("expanded", False)
        card.setStyleSheet(
            f"#adviceCandidateCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
            f"#adviceCandidateCard[expanded=\"true\"] {{ "
            f"border: 1px solid {MIDNIGHT_ANALYST.accent}; }}"
        )
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(10, 8, 10, 8)
        card_layout.setSpacing(6)

        header = QWidget(card)
        header.setObjectName("adviceCandidateHeader")
        header.setProperty("advice_candidate_row", row_index)
        header.setAccessibleName("策略 Advice；點擊展開詳情")
        header.setToolTip("點擊 Advice 卡可展開或收合完整判讀。")
        header.setCursor(Qt.PointingHandCursor)
        header.installEventFilter(self)
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(4)
        title_row = QWidget(header)
        title_row.setProperty("advice_candidate_row", row_index)
        title_row.setCursor(Qt.PointingHandCursor)
        title_row.installEventFilter(self)
        title_layout = QHBoxLayout(title_row)
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(8)
        title = str(
            self.advice_candidate_model.data(
                self.advice_candidate_model.index(
                    row_index,
                    self.advice_candidate_model.column_index("stock_code"),
                ),
                Qt.DisplayRole,
            )
            or "未提供標的"
        )
        header.setAccessibleName(f"策略 Advice {title}；點擊展開詳情")
        action = str(
            self.advice_candidate_model.data(
                self.advice_candidate_model.index(
                    row_index,
                    self.advice_candidate_model.column_index("advice_action"),
                ),
                Qt.DisplayRole,
            )
            or "未提供"
        )
        confidence = str(
            self.advice_candidate_model.data(
                self.advice_candidate_model.index(
                    row_index,
                    self.advice_candidate_model.column_index("confidence_tier"),
                ),
                Qt.DisplayRole,
            )
            or "未提供"
        )
        title_label = QLabel(title, title_row)
        title_label.setProperty("advice_candidate_row", row_index)
        title_label.setCursor(Qt.PointingHandCursor)
        title_label.installEventFilter(self)
        title_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11pt; font-weight: 700;"
        )
        title_label.setToolTip(
            str(
                self.advice_candidate_model.data(
                    self.advice_candidate_model.index(
                        row_index,
                        self.advice_candidate_model.column_index("stock_code"),
                    ),
                    Qt.ToolTipRole,
                )
                or ""
            )
        )
        title_layout.addWidget(title_label, 1)
        expand_button = QToolButton(title_row)
        expand_button.setArrowType(Qt.DownArrow)
        expand_button.setProperty("variant", "secondary")
        expand_button.setCheckable(True)
        expand_button.setFixedSize(28, 28)
        expand_button.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 8px; "
            "font-size: 12pt; font-weight: 700; padding: 0;"
        )
        expand_button.setAccessibleName(f"展開 {title} 詳情")
        expand_button.setAccessibleDescription(
            "顯示或收合完整判讀；展開內容沿用同筆 Advice 的來源理由、風險與證據。"
        )
        expand_button.toggled.connect(
            lambda expanded, index=row_index: self._toggle_advice_candidate_card(
                index, expanded
            )
        )
        title_layout.addWidget(expand_button)

        meta_row = QWidget(header)
        meta_row.setProperty("advice_candidate_row", row_index)
        meta_row.setCursor(Qt.PointingHandCursor)
        meta_row.installEventFilter(self)
        meta_layout = QHBoxLayout(meta_row)
        meta_layout.setContentsMargins(0, 0, 0, 0)
        meta_layout.setSpacing(6)
        badge = QLabel(action, meta_row)
        badge.setObjectName("adviceCandidateActionBadge")
        badge.setProperty("advice_candidate_row", row_index)
        badge.setCursor(Qt.PointingHandCursor)
        badge.installEventFilter(self)
        badge.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.status_info}; background: #0b1c27; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 9px; "
            "padding: 2px 8px; font-size: 8.5pt; font-weight: 700;"
        )
        meta_layout.addWidget(badge)
        confidence_label = QLabel(f"信心 {confidence}", meta_row)
        confidence_label.setObjectName("adviceCandidateConfidenceBadge")
        confidence_label.setProperty("advice_candidate_row", row_index)
        confidence_label.setCursor(Qt.PointingHandCursor)
        confidence_label.installEventFilter(self)
        confidence_unavailable = confidence.casefold() in {
            "不可用", "unavailable", "未知", "未提供"
        }
        confidence_color = (
            MIDNIGHT_ANALYST.status_warning
            if confidence_unavailable else MIDNIGHT_ANALYST.text_secondary
        )
        confidence_border = (
            MIDNIGHT_ANALYST.status_warning
            if confidence_unavailable else MIDNIGHT_ANALYST.border
        )
        confidence_label.setToolTip(
            "沒有可用的信心分級；規則分數不是信心或勝率。"
            if confidence_unavailable else "依保存 Advice 顯示的決策信心分級。"
        )
        confidence_label.setAccessibleDescription(confidence_label.toolTip())
        confidence_label.setStyleSheet(
            f"color: {confidence_color}; "
            f"background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {confidence_border}; border-radius: 9px; "
            "padding: 2px 8px; font-size: 8.5pt; font-weight: 700;"
        )
        meta_layout.addWidget(confidence_label, 0)
        meta_layout.addStretch(1)
        header_layout.addWidget(title_row)
        header_layout.addWidget(meta_row)
        card_layout.addWidget(header)

        comparison_text = self.advice_candidate_model.candidate_card_comparison(
            row_index
        )
        comparison_fields: dict[str, str] = {}
        for field in comparison_text.split("｜"):
            field_name, separator, field_value = field.partition("：")
            if separator:
                comparison_fields[field_name.strip()] = field_value.strip()
        percentile_full = comparison_fields.get("規則分數百分位", "未提供")
        percentile_value, context_separator, percentile_context = percentile_full.partition("（")
        percentile_value = percentile_value.strip()
        if context_separator:
            percentile_context = percentile_context.removesuffix("）")
            percentile_context = (
                percentile_context
                .replace("eligible universe", "排名母體 eligible universe")
                .replace("；", " · ")
                .replace("日期=", "資料日 ")
            )
        else:
            percentile_context = "排名母體：未提供"

        comparison = QFrame(card)
        comparison.setObjectName("adviceCandidateMetrics")
        comparison.setProperty("advice_candidate_row", row_index)
        comparison.setAccessibleName("規則分數與同筆行情比較")
        comparison.setAccessibleDescription(comparison_text)
        comparison.setToolTip(
            "完整比較原文：" + comparison_text
            + "\n規則分數只供排序，不代表信心或勝率。"
        )
        comparison.setStyleSheet(
            f"QFrame#adviceCandidateMetrics {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 8px; }}"
        )
        comparison_layout = QVBoxLayout(comparison)
        comparison_layout.setContentsMargins(8, 7, 8, 6)
        comparison_layout.setSpacing(6)
        metric_row = QHBoxLayout()
        metric_row.setContentsMargins(0, 0, 0, 0)
        metric_row.setSpacing(10)
        score_cell = QWidget(comparison)
        score_layout = QVBoxLayout(score_cell)
        score_layout.setContentsMargins(0, 0, 0, 0)
        score_layout.setSpacing(1)
        score_name = QLabel("規則分數", score_cell)
        score_name.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt;"
        )
        score_value = QLabel(
            comparison_fields.get("規則分數", "未提供"), score_cell
        )
        score_value.setObjectName("adviceCandidateScoreValue")
        score_value.setAccessibleName("規則排序分數；不是信心或勝率")
        score_value.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.accent}; font-size: 16pt; font-weight: 700;"
        )
        score_note = QLabel("排序參考・非勝率", score_cell)
        score_note.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8pt;"
        )
        score_layout.addWidget(score_name)
        score_layout.addWidget(score_value)
        score_layout.addWidget(score_note)
        metric_row.addWidget(score_cell, 1)

        divider = QFrame(comparison)
        divider.setFrameShape(QFrame.Shape.VLine)
        divider.setFrameShadow(QFrame.Shadow.Plain)
        divider.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.border}; background: {MIDNIGHT_ANALYST.border};"
        )
        metric_row.addWidget(divider)

        percentile_cell = QWidget(comparison)
        percentile_layout = QVBoxLayout(percentile_cell)
        percentile_layout.setContentsMargins(0, 0, 0, 0)
        percentile_layout.setSpacing(1)
        percentile_name = QLabel("規則分數百分位", percentile_cell)
        percentile_name.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt;"
        )
        percentile_value_label = QLabel(percentile_value, percentile_cell)
        percentile_value_label.setObjectName("adviceCandidatePercentileValue")
        percentile_value_label.setAccessibleName("規則分數百分位")
        percentile_value_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 13pt; font-weight: 700;"
        )
        percentile_context_label = QLabel(percentile_context, percentile_cell)
        percentile_context_label.setObjectName("adviceCandidatePercentileContext")
        percentile_context_label.setWordWrap(True)
        percentile_context_label.setAccessibleName("百分位母體、資料日及樣本數")
        percentile_context_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8pt;"
        )
        percentile_layout.addWidget(percentile_name)
        percentile_layout.addWidget(percentile_value_label)
        candidate = self.advice_candidate_model.row_at(row_index)
        percentile_bp = getattr(candidate, "score_percentile_bp", None)
        if isinstance(percentile_bp, int) and not isinstance(percentile_bp, bool) and 0 <= percentile_bp <= 10000:
            bar = QProgressBar(percentile_cell)
            bar.setObjectName("adviceCandidatePercentileBar")
            bar.setRange(0, 10000)
            bar.setValue(percentile_bp)
            bar.setTextVisible(False)
            bar.setAccessibleName("規則分數百分位")
            bar.setToolTip(f"規則分數百分位 {percentile_value}｜{percentile_context}")
            bar.setFixedHeight(4)
            bar.setStyleSheet(
                f"QProgressBar {{ background: {MIDNIGHT_ANALYST.surface_3}; border: none; }}"
                f"QProgressBar::chunk {{ background: {MIDNIGHT_ANALYST.accent}; }}"
            )
            percentile_layout.addWidget(bar)
        percentile_layout.addWidget(percentile_context_label)
        metric_row.addWidget(percentile_cell, 2)
        comparison_layout.addLayout(metric_row)

        facts_row = QHBoxLayout()
        facts_row.setContentsMargins(0, 5, 0, 0)
        facts_row.setSpacing(10)
        facts = (
            ("產業", comparison_fields.get("產業", "未提供")),
            ("收盤價", comparison_fields.get("收盤價", "未提供")),
            ("漲跌幅", comparison_fields.get("漲跌幅", "未提供")),
        )
        for fact_name, fact_value in facts:
            display_fact = fact_value
            fact_color = MIDNIGHT_ANALYST.text_primary
            if fact_name == "漲跌幅":
                pct_match = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)%", fact_value.strip())
                if pct_match:
                    raw_num_str = pct_match.group(1)
                    try:
                        num_val = float(raw_num_str)
                        if "." in raw_num_str and len(raw_num_str.split(".", 1)[1]) > 2:
                            display_fact = f"{num_val:+.2f}%" if num_val != 0 else "0.00%"
                        if num_val > 0:
                            fact_color = MIDNIGHT_ANALYST.market_up
                        elif num_val < 0:
                            fact_color = MIDNIGHT_ANALYST.market_down
                    except ValueError:
                        pass
            fact_cell = QWidget(comparison)
            fact_layout = QVBoxLayout(fact_cell)
            fact_layout.setContentsMargins(0, 0, 0, 0)
            fact_layout.setSpacing(1)
            fact_name_label = QLabel(fact_name, fact_cell)
            fact_name_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8pt;"
            )
            fact_value_label = QLabel(display_fact, fact_cell)
            fact_value_label.setObjectName("adviceCandidateFactValue")
            fact_value_label.setAccessibleName(f"{fact_name}：{display_fact}")
            fact_value_label.setWordWrap(True)
            fact_value_label.setStyleSheet(
                f"color: {fact_color}; font-size: 9.5pt; font-weight: 700;"
            )
            fact_layout.addWidget(fact_name_label)
            fact_layout.addWidget(fact_value_label)
            facts_row.addWidget(fact_cell, 1)
        comparison_layout.addLayout(facts_row)
        card_layout.addWidget(comparison)

        reason_hint = QLabel("核心理由摘要・展開卡片查看完整判讀", card)
        reason_hint.setObjectName("adviceCandidateReasonHint")
        reason_hint.setAccessibleDescription(
            "下方理由膠囊是精簡摘要；展開卡片可查看此筆Advice的完整理由與限制。"
        )
        reason_hint.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; font-weight: 600;"
        )
        card_layout.addWidget(reason_hint)

        reasons, extra_reasons, restrictions, extra_restrictions = (
            self.advice_candidate_model.candidate_card_reasons(row_index)
        )
        for reason_number, reason in enumerate(reasons, start=1):
            self._add_advice_candidate_card_note(
                card_layout,
                card,
                row_index,
                f"{reason_number:02d}",
                reason,
                tone="reason",
            )
        if not reasons:
            self._add_advice_candidate_card_note(
                card_layout,
                card,
                row_index,
                "—",
                "理由未提供",
                tone="muted",
            )
        if extra_reasons:
            self._add_advice_candidate_card_note(
                card_layout,
                card,
                row_index,
                f"+{extra_reasons}",
                "更多理由，點卡片查看",
                tone="muted",
            )

        source_evidence = self.advice_candidate_model.candidate_card_source_evidence(
            row_index
        )
        if source_evidence:
            raw_ev = source_evidence[0]
            human_ev = (
                raw_ev
                .replace("篩選：", "")
                .replace("階段=final_selection", "最終入選")
                .replace("結果=通過", "篩選通過")
                .replace("資料品質=已觀測", "資料已觀測")
                .replace("來源理由碼=recommendation_selected", "推薦入選")
                .replace("；", " · ")
            )
            self._add_advice_candidate_card_note(
                card_layout,
                card,
                row_index,
                "逐股證據",
                _compact_advice_text(human_ev, max_length=100)
                + (f"（另 {len(source_evidence) - 1} 項，展開查看）" if len(source_evidence) > 1 else ""),
                tone="muted",
                tooltip="\n".join(source_evidence),
            )
        if restrictions:
            self._add_advice_candidate_card_note(
                card_layout,
                card,
                row_index,
                "限制",
                restrictions[0],
                tone="warning",
            )
        if extra_restrictions:
            self._add_advice_candidate_card_note(
                card_layout,
                card,
                row_index,
                f"+{extra_restrictions}",
                "更多限制，點卡片查看",
                tone="warning",
            )

        risk = str(
            self.advice_candidate_model.data(
                self.advice_candidate_model.index(
                    row_index,
                    self.advice_candidate_model.column_index("primary_risk"),
                ),
                Qt.DisplayRole,
            )
                or "未提供額外逐股風險資料"
        )
        quality = str(
            self.advice_candidate_model.data(
                self.advice_candidate_model.index(
                    row_index,
                    self.advice_candidate_model.column_index("data_quality"),
                ),
                Qt.DisplayRole,
            )
            or "未知品質"
        )
        feasibility = str(
            self.advice_candidate_model.data(
                self.advice_candidate_model.index(
                    row_index,
                    self.advice_candidate_model.column_index("execution_feasibility"),
                ),
                Qt.DisplayRole,
            )
            or "未知可成交性"
        )
        data_date = str(getattr(self.advice_candidate_model.row_at(row_index), "data_as_of_date", "") or "未知")
        status_label = QLabel(
            f"風險 {risk}  ·  資料日 {data_date}  ·  品質 {quality}  ·  成交 {feasibility}", card
        )
        status_label.setProperty("advice_candidate_row", row_index)
        status_label.setObjectName("adviceCandidateStatus")
        status_label.setCursor(Qt.PointingHandCursor)
        status_label.installEventFilter(self)
        status_label.setWordWrap(True)
        status_label.setAccessibleDescription(status_label.text())
        status_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;"
        )
        card_layout.addWidget(status_label)

        detail_host = QWidget(card)
        detail_host.setObjectName("adviceCandidateInlineDetail")
        detail_host_layout = QVBoxLayout(detail_host)
        detail_host_layout.setContentsMargins(8, 8, 8, 4)
        detail_host_layout.setSpacing(6)
        detail_host.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border-top: 1px solid {MIDNIGHT_ANALYST.border};"
        )
        detail_host.setVisible(False)
        card_layout.addWidget(detail_host)

        self._advice_candidate_card_frames.append(card)
        self._advice_candidate_card_buttons.append(expand_button)
        self._advice_candidate_detail_hosts.append(detail_host)
    self._layout_advice_candidate_cards(
        self._advice_candidate_columns_for_width(self.width())
    )


def add_advice_candidate_card_note(
    self,
    card_layout: QVBoxLayout,
    card: QFrame,
    row: int,
    marker: str,
    text: str,
    *,
    tone: str,
    tooltip: str = "",
) -> None:
    note = QFrame(card)
    note.setObjectName("adviceCandidateReasonPill")
    note.setProperty("advice_candidate_row", row)
    note.setCursor(Qt.PointingHandCursor)
    note.installEventFilter(self)
    note.setAccessibleDescription(
        "精簡理由或限制摘要；展開同筆 Advice 卡片可查看完整判讀。"
    )
    note.setToolTip(tooltip or "這是精簡摘要；點擊卡片可展開同筆 Advice 的完整判讀。")
    layout = QHBoxLayout(note)
    layout.setContentsMargins(6, 4, 8, 4)
    layout.setSpacing(6)
    marker_label = QLabel(marker, note)
    marker_label.setMinimumWidth(30)
    marker_label.setAlignment(Qt.AlignCenter)
    marker_label.setProperty("advice_candidate_row", row)
    marker_label.setCursor(Qt.PointingHandCursor)
    marker_label.installEventFilter(self)
    if tone == "reason":
        foreground, background = MIDNIGHT_ANALYST.status_info, MIDNIGHT_ANALYST.surface_1
        border_color = MIDNIGHT_ANALYST.border_subtle
    elif tone == "warning":
        foreground, background = MIDNIGHT_ANALYST.status_warning, "#221a10"
        border_color = MIDNIGHT_ANALYST.status_warning
    else:
        foreground, background = MIDNIGHT_ANALYST.text_muted, MIDNIGHT_ANALYST.surface_1
        border_color = MIDNIGHT_ANALYST.border
    note.setStyleSheet(
        f"QFrame#adviceCandidateReasonPill {{ background: {background}; "
        f"border: 1px solid {border_color}; border-radius: 8px; }}"
    )
    marker_label.setStyleSheet(
        f"color: {foreground}; background: {MIDNIGHT_ANALYST.surface_3}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 5px; "
        "font-size: 8.5pt; font-weight: 700; padding: 2px;"
    )
    reason_label = QLabel(text, note)
    reason_label.setObjectName("adviceCandidateReasonText")
    reason_label.setProperty("advice_candidate_row", row)
    reason_label.setCursor(Qt.PointingHandCursor)
    reason_label.installEventFilter(self)
    reason_label.setWordWrap(True)
    reason_label.setAccessibleDescription(
        "此為精簡理由或限制摘要；展開同筆 Advice 卡片可查看完整判讀。"
    )
    reason_label.setToolTip(note.toolTip())
    reason_label.setStyleSheet(
        f"color: {foreground if tone == 'warning' else MIDNIGHT_ANALYST.text_primary}; "
        "font-size: 9.25pt;"
    )
    layout.addWidget(marker_label, 0, Qt.AlignTop)
    layout.addWidget(reason_label, 1)
    card_layout.addWidget(note)


def layout_advice_candidate_cards(
    self, columns: int, *, force_reflow: bool = False
) -> None:
    if not hasattr(self, "advice_candidate_cards_layout"):
        return
    columns = min(3, max(1, int(columns)))
    if columns == self._advice_candidate_card_columns and not force_reflow:
        return
    for card in self._advice_candidate_card_frames:
        self.advice_candidate_cards_layout.removeWidget(card)
    while self.advice_candidate_cards_layout.count():
        item = self.advice_candidate_cards_layout.takeAt(0)
        del item
    self._advice_candidate_card_columns = columns
    grid_row = 0
    grid_column = 0
    for index, card in enumerate(self._advice_candidate_card_frames):
        if index == self._expanded_advice_candidate_row:
            if grid_column:
                grid_row += 1
                grid_column = 0
            self.advice_candidate_cards_layout.addWidget(
                card, grid_row, 0, 1, columns
            )
            grid_row += 1
            continue
        self.advice_candidate_cards_layout.addWidget(
            card, grid_row, grid_column
        )
        grid_column += 1
        if grid_column == columns:
            grid_row += 1
            grid_column = 0
    for column_index in range(3):
        self.advice_candidate_cards_layout.setColumnStretch(
            column_index, 1 if column_index < columns else 0
        )
