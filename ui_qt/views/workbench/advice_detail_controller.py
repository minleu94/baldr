"""決策工作台 Advice 詳情判讀、來源回查與研究決定保存協調器。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import (
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QInputDialog,
    QLabel,
    QVBoxLayout,
)

from ui_qt.models.workbench_table_models import (
    advice_evidence_tier_label,
    public_advice_reason,
)
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.advice_contract_backtest_context import AdviceContractBacktestNavigation
from ui_qt.views.workbench.advice_formatters import (
    _advice_contract_completeness,
    _compact_advice_text,
    _explicit_unknown_advice_source_fields,
    _has_explicit_unavailable_confidence,
    _missing_advice_contract_fields,
)
from ui_qt.workers.task_worker import TaskWorker

def show_advice_row_presentation(self, model, row: int) -> None:
    """在 Workbench 直接展示共用 DTO；無法適配時 fail closed。"""

    item = model.row_at(row)
    if item is None:
        self._clear_advice_presentation_selection()
        self.advice_presentation_detail.setPlainText(
            "共用證據詳情：尚未選取有效 Advice DTO。"
        )
        return
    try:
        presentation = self.presentation_service.from_advice(item)
    except (TypeError, ValueError) as exc:
        self._clear_advice_presentation_selection()
        self.advice_presentation_detail.setPlainText(
            f"共用證據詳情：Advice DTO 無法安全適配（{exc}）；請回到來源頁檢查。"
        )
        return
    self._selected_advice_presentation = presentation
    self._selected_advice_row = item
    is_candidate = getattr(getattr(item, "classification", None), "value", "") == "PROFESSIONAL_CANDIDATE"
    is_card_row = model is self.advice_candidate_model
    if is_card_row:
        self._set_advice_candidate_card_expanded_state(row)
    is_portfolio_row = model is self.advice_portfolio_model
    action_raw = getattr(getattr(item, "advice_action", None), "value", "") or ""
    action_label = {
        "NO_NEW_POSITION": "暫不新增部位",
        "ADD_CANDIDATE": "新增候選",
        "RESEARCH": "研究",
        "HOLD": "持有",
        "REDUCE_CANDIDATE": "減碼候選",
        "EXIT_CANDIDATE": "退出候選",
        "AVOID": "避開",
    }.get(action_raw, action_raw or "未提供")
    original_reasons = tuple(
        dict.fromkeys(
            (*presentation.reasons,
             *(getattr(item, "why_not_reasons", ()) or ()),
             *(getattr(item, "refusal_reasons", ()) or ()),
             *(getattr(item, "reasons", ()) or ()))
        )
    )
    self._selected_advice_original_reasons = original_reasons
    full_reasons_text = "；".join(original_reasons) if original_reasons else "未提供"
    reason_preview = "；".join(
        _compact_advice_text(public_advice_reason(reason), max_length=72)
        for reason in original_reasons[:2]
    ) or "未提供"
    if len(original_reasons) > 2:
        reason_preview += f"；另有 {len(original_reasons) - 2} 項"
    contract_completeness = _advice_contract_completeness(item)
    evidence_tier_raw = str(getattr(item, "evidence_tier", "") or "").strip()
    evidence_tier_label = advice_evidence_tier_label(evidence_tier_raw)
    source_evidence = tuple(getattr(item, "source_evidence", ()) or ())
    source_evidence_text = "；".join(source_evidence) if source_evidence else "未提供"
    liquidity_raw = str(getattr(item, "liquidity_state", "") or "").strip().upper()
    liquidity_label = {"GATE_FAIL": "未通過", "UNKNOWN": "未知"}.get(
        liquidity_raw, liquidity_raw or "未知"
    )
    execution_raw = str(
        getattr(item, "execution_feasibility", "") or ""
    ).strip().upper()
    execution_feasibility = {
        "FEASIBLE": "已確認",
        "NOT_FEASIBLE": "不可行",
        "UNKNOWN": "未知",
    }.get(execution_raw, execution_raw or "未知")
    warning_state = (
        evidence_tier_raw.casefold() in {"insufficient", "unavailable", "unknown"}
        or liquidity_raw in {"UNKNOWN", "GATE_FAIL"}
        or execution_raw in {"UNKNOWN", "NOT_FEASIBLE"}
    )
    tone_color = MIDNIGHT_ANALYST.warning if warning_state else MIDNIGHT_ANALYST.accent
    self.advice_selection_card.setProperty(
        "statusTone", "warning" if warning_state else "neutral"
    )
    self.advice_selection_card.setStyleSheet(
        f"QLabel#adviceSelectionCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"color: {MIDNIGHT_ANALYST.text_primary}; border: 1px solid "
        f"{MIDNIGHT_ANALYST.border}; "
        f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 8px; }}"
    )
    confidence_label = (
        "不可用（不可解讀為勝率）"
        if _has_explicit_unavailable_confidence(item)
        else {
            "high": "高",
            "medium": "中",
            "low": "低",
        }.get(
            str(getattr(item, "confidence_tier", "") or "").strip().casefold(),
            str(getattr(item, "confidence_tier", "") or "未提供"),
        )
    )
    explicit_unknown = _explicit_unknown_advice_source_fields(item)
    unknown_summary = "、".join(explicit_unknown) if explicit_unknown else "未提供額外明示未知欄位"
    card_text = (
        f"{'配置研究列' if is_portfolio_row else '策略 Advice'}｜{action_label}\n"
        f"理由：{reason_preview}\n"
        f"證據成熟度：{evidence_tier_label}　｜　決策信心：{confidence_label}\n"
        f"執行限制：流動性 {liquidity_label}　｜　可成交性{execution_feasibility}\n"
        f"來源未知／未提供：{unknown_summary}\n"
        "作者補充、風險、失效條件與原始來源列在「完整判讀」中。"
    )
    full_risks_text = (
        "；".join(presentation.risks)
        if presentation.risks
        else "未提供額外逐股風險資料；不能據此推定沒有風險"
    )
    display_risks_text = (
        "；".join(public_advice_reason(value) for value in presentation.risks)
        if presentation.risks
        else "未提供額外逐股風險資料；不能據此推定沒有風險"
    )
    full_invalidation_text = (
        "；".join(presentation.invalidation_conditions)
        if presentation.invalidation_conditions
        else "未提供"
    )
    display_invalidation_text = (
        "；".join(
            public_advice_reason(value)
            for value in presentation.invalidation_conditions
        )
        if presentation.invalidation_conditions
        else "未提供"
    )
    compact_risks_text = _compact_advice_text(display_risks_text)
    compact_invalidation_text = _compact_advice_text(display_invalidation_text)
    card_text = card_text.replace(
        f"風險：{display_risks_text}", f"風險：{compact_risks_text}"
    )
    card_text = card_text.replace(
        f"失效條件：{display_invalidation_text}",
        f"失效條件：{compact_invalidation_text}",
    )
    self.advice_selection_card.setText(card_text)
    self.advice_selection_card.setToolTip(
        f"Advice 原始理由（含資格限制）：{full_reasons_text}\n"
        f"完整風險：{full_risks_text}\n"
        f"完整失效條件：{full_invalidation_text}\n"
        f"策略檢視頻率：{getattr(item, 'review_cadence', '') or '未提供'}\n"
        f"證據成熟度：{evidence_tier_label}（原始值：{evidence_tier_raw or '未提供'}；"
        "來源層級未對齊時不推定成熟度）\n"
        f"流動性 Gate：{liquidity_label}（原始值：{liquidity_raw or '未提供'}）\n"
        f"保存來源逐股證據：{source_evidence_text}"
    )
    self.advice_selection_card.setAccessibleDescription(
        f"{card_text}\nAdvice 原始理由（含資格限制）：{full_reasons_text}\n"
        f"策略版本說明：{contract_completeness}\n"
        f"完整風險：{full_risks_text}\n完整失效條件：{full_invalidation_text}\n"
        f"證據成熟度：{evidence_tier_label}（原始值：{evidence_tier_raw or '未提供'}）\n"
        f"流動性 Gate：{liquidity_label}（原始值：{liquidity_raw or '未提供'}）\n"
        f"保存來源逐股證據：{source_evidence_text}"
    )
    # 展開卡本身已保留同一筆摘要，避免在完整判讀入口上方重複貼一次。
    # 表格模式沒有卡面摘要，仍使用此選取摘要提供上下文。
    self.advice_selection_card.setVisible(not is_card_row)
    self.advice_presentation_toggle.blockSignals(True)
    self.advice_presentation_toggle.setChecked(False)
    self.advice_presentation_toggle.blockSignals(False)
    self._toggle_advice_presentation_detail(False)
    self.advice_lineage_button.blockSignals(True)
    self.advice_lineage_button.setChecked(False)
    self.advice_lineage_button.blockSignals(False)
    self._update_advice_source_result_action(item, model)
    self._update_advice_daily_source_action(item, model)
    self._sync_advice_source_section_visibility()
    self._update_advice_research_history_link(item)
    self._update_advice_contract_backtest_action(item, model)
    self._update_advice_research_decision_action(item, model)
    self.advice_lineage_button.setEnabled(True)
    self._render_advice_presentation_detail()
    if is_card_row:
        self._place_advice_selection_detail_panel(row)
    else:
        self._place_advice_selection_detail_panel(None)
        self._set_advice_candidate_card_expanded_state(None)
    self.advice_presentation_detail.setVisible(
        self.advice_presentation_toggle.isChecked()
    )
    self.advice_selection_detail_panel.setVisible(True)


def build_advice_contract_backtest_context(
    self, item: object
) -> AdviceContractBacktestNavigation | None:
    dashboard = self._dashboard
    daily = dashboard.daily_evidence if dashboard is not None else None
    if dashboard is None or self._dashboard_stale or daily is None:
        return None
    result_id = getattr(item, "source_result_id", None)
    stock_code = getattr(item, "stock_code", None)
    decision_date = getattr(item, "decision_date", None)
    data_as_of_date = getattr(item, "data_as_of_date", None)
    source_snapshot_id = daily.candidate_source_snapshot_id
    if (
        daily.candidate_status not in {"candidate", "candidate_degraded"}
        or getattr(item, "data_quality", None) != "OBSERVED"
        or not isinstance(result_id, str)
        or not result_id
        or result_id != daily.candidate_result_id
        or not isinstance(stock_code, str)
        or stock_code not in daily.candidate_symbols
        or decision_date != daily.decision_date
        or not isinstance(data_as_of_date, str)
        or not data_as_of_date
        or data_as_of_date != daily.candidate_data_date
        or not isinstance(source_snapshot_id, str)
        or not source_snapshot_id
    ):
        return None
    _, author_only_missing = _missing_advice_contract_fields(item)
    if not author_only_missing:
        return None
    strategy_version = getattr(item, "strategy_version", None)
    strategy_label = (
        strategy_version.strip()
        if isinstance(strategy_version, str) and strategy_version.strip()
        else "未提供"
    )
    return AdviceContractBacktestNavigation(
        candidate_result_id=result_id,
        source_snapshot_id=source_snapshot_id,
        stock_code=stock_code,
        decision_date=decision_date,
        data_as_of_date=data_as_of_date,
        strategy_version=strategy_label,
        missing_author_fields=author_only_missing,
    )


def update_advice_source_result_action(self, item: object, model: object) -> None:
    self._selected_advice_source_result_id = None
    self._selected_advice_source_stock_code = None
    self.advice_source_result_button.hide()
    if (
        model not in (self.advice_recommendation_model, self.advice_candidate_model)
        or self._dashboard is None
        or self._dashboard_stale
        or not callable(self.navigate_to_saved_recommendation_callback)
    ):
        return
    daily = self._dashboard.daily_evidence
    result_id = getattr(item, "source_result_id", None)
    stock_code = getattr(item, "stock_code", None)
    data_date = getattr(item, "data_as_of_date", "")
    row_decision_date = getattr(item, "decision_date", "")
    if (
        daily is None
        or daily.candidate_status not in {"candidate", "candidate_degraded"}
        or not isinstance(result_id, str)
        or not result_id
        or result_id != daily.candidate_result_id
        or not isinstance(stock_code, str)
        or stock_code not in daily.candidate_symbols
        or row_decision_date != daily.decision_date
        or not daily.candidate_data_date
        or data_date != daily.candidate_data_date
    ):
        return
    self._selected_advice_source_result_id = result_id
    self._selected_advice_source_stock_code = stock_code
    source_hash = getattr(item, "source_payload_sha256", None)
    hash_detail = f"；payload SHA-256={source_hash}" if source_hash else ""
    self.advice_source_result_button.setToolTip(
        "回查目前選取列綁定的 exact 保存推薦結果："
        f"result_id={result_id}；股票={stock_code}{hash_detail}。"
        "讀回失敗時不會改選其他結果。"
    )
    self.advice_source_result_button.show()


def update_advice_daily_source_action(self, item: object, model: object) -> None:
    """只為與每日候選精確同筆的 Advice 提供來源詳情直達入口。"""

    self._selected_advice_daily_source_result_id = None
    self.advice_daily_source_button.hide()
    if (
        model not in (self.advice_recommendation_model, self.advice_candidate_model)
        or self._dashboard is None
        or self._dashboard_stale
    ):
        return
    daily = self._dashboard.daily_evidence
    result_id = getattr(item, "source_result_id", None)
    stock_code = getattr(item, "stock_code", None)
    decision_date = getattr(item, "decision_date", None)
    data_date = getattr(item, "data_as_of_date", None)
    if (
        daily is None
        or str(daily.candidate_status).strip().lower()
        not in {"candidate", "candidate_degraded"}
        or not isinstance(result_id, str)
        or result_id != daily.candidate_result_id
        or not isinstance(stock_code, str)
        or stock_code not in daily.candidate_symbols
        or decision_date != daily.decision_date
        or not daily.candidate_data_date
        or data_date != daily.candidate_data_date
    ):
        return
    self._selected_advice_daily_source_result_id = result_id
    self.advice_daily_source_button.setToolTip(
        "開啟同一每日推薦的來源／篩選摘要："
        f"result_id={result_id}；股票={stock_code}；決策日={decision_date}；"
        f"資料日={data_date}。來源 snapshot 若未提供，詳情會明示未知。"
    )
    self.advice_daily_source_button.show()


def update_advice_research_decision_action(self, item: object, model: object) -> None:
    """只為同一每日來源已核對的 Advice 列提供人工 continuity 動作。"""

    self._selected_advice_decision_identity = None
    self._selected_advice_decision_data_date = None
    self._set_advice_research_decision_enabled(False)
    callback = self.save_advice_research_decision_callback
    dashboard = self._dashboard
    daily = dashboard.daily_evidence if dashboard is not None else None
    if (
        not callable(callback)
        or dashboard is None
        or self._dashboard_stale
        or daily is None
        or daily.candidate_status not in {"candidate", "candidate_degraded"}
        or model not in (self.advice_recommendation_model, self.advice_candidate_model)
    ):
        self._advice_research_readback_identity = None
        self.advice_research_decision_status.setText(
            "研究決定未啟用：保存服務、每日來源或此列的 exact 身分尚未核對。"
            "請確認 result ID、股票、決策日、資料日與來源 snapshot，並重新整理來源。"
        )
        self.advice_research_decision_status.show()
        return
    result_id = getattr(item, "source_result_id", None)
    stock_code = getattr(item, "stock_code", None)
    decision_date = getattr(item, "decision_date", "")
    if (
        not isinstance(result_id, str)
        or not result_id
        or result_id != daily.candidate_result_id
        or not isinstance(stock_code, str)
        or not stock_code
        or stock_code not in daily.candidate_symbols
        or decision_date != daily.decision_date
        or not daily.candidate_data_date
        or getattr(item, "data_as_of_date", "") != daily.candidate_data_date
        or not daily.candidate_source_snapshot_id
    ):
        self._advice_research_readback_identity = None
        self.advice_research_decision_status.setText(
            "研究決定未啟用：保存服務、每日來源或此列的 exact 身分尚未核對。"
            "請確認 result ID、股票、決策日、資料日與來源 snapshot，並重新整理來源。"
        )
        self.advice_research_decision_status.show()
        return
    identity = {
        "result_id": result_id,
        "stock_code": stock_code,
        "decision_date": decision_date,
        "source_snapshot_id": daily.candidate_source_snapshot_id,
        "source_snapshot_hash": "",
        "identity_status": "linked",
    }
    self._selected_advice_decision_identity = identity
    self._selected_advice_decision_data_date = daily.candidate_data_date
    self._set_advice_research_decision_enabled(True)
    # 選取候選時只讀同一筆 exact identity 的既有研究狀態；明確的
    # accepted／skipped／note 按鈕仍是唯一會寫入研究日誌的入口。
    readback_identity = (
        result_id,
        stock_code,
        decision_date,
        daily.candidate_source_snapshot_id,
    )
    if self._advice_research_readback_identity != readback_identity:
        self._advice_research_readback_identity = readback_identity
        self.advice_research_decision_status.setText(
            "來源 snapshot：已提供 ID；hash 未提供。背景讀取同一筆人工研究狀態中；"
            "不會建立研究決定、交易或 fill。"
        )
        self.advice_research_decision_status.show()
        self._start_advice_research_readback(identity)


def schedule_selected_advice_review(self) -> bool:
    identity = self._selected_advice_decision_identity
    if not isinstance(identity, dict) or not self._advice_decision_identity_is_current(identity):
        self._set_advice_research_decision_enabled(False)
        self.advice_research_decision_status.setText(
            "每日候選已更新或身分不符；未設定下次檢視，請重新選取並核對 Advice。"
        )
        self.advice_research_decision_status.show()
        return False

    dialog = QDialog(self)
    dialog.setWindowTitle("設定下次檢視")
    dialog.setModal(True)
    layout = QVBoxLayout(dialog)
    explanation = QLabel(
        "請確認或調整下次人工檢視時間（台北時間）。\n"
        "不會依策略檢視頻率自動推算，也不會建立交易或 fill。"
    )
    explanation.setWordWrap(True)
    layout.addWidget(explanation)
    initial = datetime.now(timezone.utc).astimezone(
        ZoneInfo("Asia/Taipei")
    ) + timedelta(days=1)
    editor = QDateTimeEdit(
        QDateTime.fromString(
            initial.strftime("%Y-%m-%d 09:00:00"),
            "yyyy-MM-dd HH:mm:ss",
        ),
        dialog,
    )
    editor.setObjectName("adviceNextReviewDateTime")
    editor.setAccessibleName("下次檢視日期時間（台北時間）")
    editor.setDisplayFormat("yyyy-MM-dd HH:mm")
    editor.setCalendarPopup(True)
    editor.setToolTip("時間以台北時區保存；請按你的研究計畫調整。")
    layout.addWidget(editor)
    buttons = QDialogButtonBox(
        QDialogButtonBox.Ok | QDialogButtonBox.Cancel,
        parent=dialog,
    )
    from ui_qt.utils.date_format import localize_button_box
    localize_button_box(buttons, ok_text="保存並讀回核對")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    if dialog.exec() != QDialog.Accepted:
        return False
    if not self._advice_decision_identity_is_current(identity):
        self._set_advice_research_decision_enabled(False)
        self.advice_research_decision_status.setText(
            "候選在設定期間已更新；下次檢視未保存，請重新選取並核對 Advice。"
        )
        self.advice_research_decision_status.show()
        return False
    next_review_at = (
        editor.dateTime().toString("yyyy-MM-dd'T'HH:mm:ss") + "+08:00"
    )
    return self._save_selected_advice_research_decision(
        "review_scheduled", next_review_at=next_review_at
    )


def start_advice_research_readback(
    self, identity: dict[str, str]
) -> bool:
    """在背景執行唯讀 journal 查詢，避免展開 Advice 時阻塞 Qt。"""

    callback = self.save_advice_research_decision_callback
    if (
        not callable(callback)
        or not self._advice_decision_identity_is_current(identity)
    ):
        return False
    current_worker = self._advice_research_readback_worker
    if current_worker is not None and current_worker.isRunning():
        current_identity = self._advice_research_readback_identities.get(
            current_worker
        )
        if current_identity == identity:
            return True
        current_worker.cancel(wait=False)

    self._set_advice_research_decision_enabled(False)
    self.advice_research_decision_status.setText(
        "正在背景讀取同一筆人工研究狀態；畫面仍可繼續操作。"
    )
    self.advice_research_decision_status.show()
    worker = TaskWorker(callback, "readback", dict(identity), "")
    self._advice_research_readback_worker = worker
    self._advice_research_readback_identities[worker] = identity
    worker.finished.connect(
        self._on_advice_research_readback_finished, Qt.QueuedConnection
    )
    worker.error.connect(
        self._on_advice_research_readback_error, Qt.QueuedConnection
    )
    worker.native_thread_finished.connect(
        self._on_advice_research_readback_thread_finished,
        Qt.QueuedConnection,
    )
    worker.native_thread_finished.connect(worker.deleteLater)
    worker.start()
    return True


def save_advice_research_readback_result(
    self, identity: dict[str, str], result: object
) -> bool:
    """沿用既有 exact identity 比對，只在 UI thread 呈現讀回結果。"""

    error = str(getattr(result, "read_error", "") or "")
    read_identity = getattr(result, "identity", None)
    identity_fields = (
        "result_id",
        "stock_code",
        "decision_date",
        "source_snapshot_id",
        "source_snapshot_hash",
    )
    mismatched_fields = tuple(
        field
        for field in identity_fields
        if str(getattr(read_identity, field, "") or "")
        != str(identity.get(field, "") or "")
    )
    identity_status = str(getattr(read_identity, "identity_status", "") or "")
    conflict_reason = str(
        getattr(result, "identity_conflict_reason", "") or ""
    )
    identity_matches = identity_status == "linked" and not mismatched_fields
    success = not error and identity_matches
    if error:
        message = f"讀回失敗：{error}"
    elif not identity_matches:
        mismatch_detail = (
            "；欄位不符=" + ", ".join(mismatched_fields)
            if mismatched_fields else ""
        )
        message = (
            f"讀回身分衝突：狀態={identity_status or '未提供'}"
            f"{mismatch_detail}"
            + (f"；原因={conflict_reason}" if conflict_reason else "")
        )
    else:
        decision_status = str(
            getattr(result, "decision_status", "") or ""
        ).strip()
        decision_status_text = {
            "unrecorded": "尚無人工決定",
            "accepted": "已納入研究",
            "skipped": "已略過",
        }.get(decision_status, f"未知（{decision_status or '未提供'}）")
        note_count = getattr(result, "active_note_count", None)
        note_count_text = (
            str(note_count)
            if type(note_count) is int and note_count >= 0
            else "未知"
        )
        next_review_at = str(
            getattr(result, "next_review_at", "") or ""
        ).strip() or "未設定"
        message = (
            f"目前人工決定={decision_status_text}；"
            f"研究註記={note_count_text} 筆（不含研究決定）；"
            f"下次檢視={next_review_at}"
        )
    self.advice_research_decision_status.setText(
        f"{'同筆狀態已讀回' if success else '未讀回'}：{message}\n"
        f"result_id={identity['result_id']}；股票={identity['stock_code']}；"
        f"決策日={identity['decision_date']}\n"
        "回查位置：研究紀錄與覆盤｜查找這筆（依 result ID，不依賴今日候選）\n"
        "來源 snapshot：已提供 ID；hash 未提供。此操作只讀取研究狀態，不建立交易或 fill。"
    )
    self.advice_research_decision_status.show()
    return success


def save_selected_advice_research_decision(
    self, action: str, *, next_review_at: str = ""
) -> bool:
    identity = self._selected_advice_decision_identity
    callback = self.save_advice_research_decision_callback
    if not isinstance(identity, dict) or not callable(callback):
        return False
    note = ""
    if action == "note":
        note, accepted = QInputDialog.getMultiLineText(
            self, "新增研究註記", "研究註記（手動保存；不建立交易）："
        )
        if not accepted or not note.strip():
            return False
    pending_message = (
        "正在重新讀取同筆人工研究狀態；完成後會更新此處。"
        if action == "readback"
        else "正在保存研究動作並核對同一筆；目前尚未確認結果。"
    )
    self.advice_research_decision_status.setText(pending_message)
    self.advice_research_decision_status.show()
    # Writer/readback callback is synchronous; repaint the status before it
    # starts so a short wait is not mistaken for an ignored button click.
    self.advice_research_decision_status.repaint()
    try:
        if action == "review_scheduled":
            result = callback(
                action,
                dict(identity),
                note,
                next_review_at=next_review_at,
            )
        else:
            result = callback(action, dict(identity), note)
    except Exception as exc:  # noqa: BLE001 - UI 顯示失敗，不偽裝成功
        self.advice_research_decision_status.setText(
            f"人工研究決定未確認保存：{type(exc).__name__}: {exc}"
        )
        self.advice_research_decision_status.show()
        self._sync_daily_candidate_advice_control()
        return False
    is_readback = action == "readback"
    if is_readback:
        error = str(getattr(result, "read_error", "") or "")
        read_identity = getattr(result, "identity", None)
        identity_fields = (
            "result_id",
            "stock_code",
            "decision_date",
            "source_snapshot_id",
            "source_snapshot_hash",
        )
        mismatched_fields = tuple(
            field
            for field in identity_fields
            if str(getattr(read_identity, field, "") or "")
            != str(identity.get(field, "") or "")
        )
        identity_status = str(getattr(read_identity, "identity_status", "") or "")
        conflict_reason = str(
            getattr(result, "identity_conflict_reason", "") or ""
        )
        identity_matches = identity_status == "linked" and not mismatched_fields
        success = not error and identity_matches
        verified = success
        if error:
            failure_detail = f"讀回失敗：{error}"
        elif not identity_matches:
            mismatch_detail = (
                "；欄位不符=" + ", ".join(mismatched_fields)
                if mismatched_fields else ""
            )
            failure_detail = (
                f"讀回身分衝突：狀態={identity_status or '未提供'}"
                f"{mismatch_detail}"
                + (f"；原因={conflict_reason}" if conflict_reason else "")
            )
        else:
            failure_detail = ""
        if success:
            decision_status = str(
                getattr(result, "decision_status", "") or ""
            ).strip()
            decision_status_text = {
                "unrecorded": "尚無人工決定",
                "accepted": "已納入研究",
                "skipped": "已略過",
            }.get(decision_status, f"未知（{decision_status or '未提供'}）")
            note_count = getattr(result, "active_note_count", None)
            note_count_text = (
                str(note_count)
                if type(note_count) is int and note_count >= 0
                else "未知"
            )
            next_review_at = str(
                getattr(result, "next_review_at", "") or ""
            ).strip() or "未設定"
            message = (
                f"目前人工決定={decision_status_text}；"
                f"研究註記={note_count_text} 筆（不含研究決定）；"
                f"下次檢視={next_review_at}"
            )
        else:
            message = failure_detail
    else:
        message = str(getattr(result, "message", result or "研究決定已送出；讀回狀態未知。"))
        verified = bool(getattr(result, "readback_verified", False))
        success = bool(getattr(result, "success", result is not False))
        if action == "review_scheduled":
            state = getattr(result, "state", None)
            read_identity = getattr(state, "identity", None)
            identity_fields = (
                "result_id",
                "stock_code",
                "decision_date",
                "source_snapshot_id",
                "source_snapshot_hash",
            )
            mismatched_fields = tuple(
                field
                for field in identity_fields
                if str(getattr(read_identity, field, "") or "")
                != str(identity.get(field, "") or "")
            )
            expected_time = datetime.fromisoformat(next_review_at).astimezone(
                ZoneInfo("Asia/Taipei")
            ).isoformat(timespec="seconds")
            identity_matches = (
                str(getattr(read_identity, "identity_status", "") or "")
                == "linked"
                and not mismatched_fields
            )
            schedule_matches = (
                not str(getattr(state, "read_error", "") or "")
                and identity_matches
                and str(getattr(state, "next_review_at", "") or "")
                == expected_time
            )
            verified = verified and schedule_matches
            if success and not schedule_matches:
                message = (
                    f"{message}；同一候選的下次檢視時間未能讀回核對"
                    + (
                        "（欄位不符：" + ", ".join(mismatched_fields) + "）"
                        if mismatched_fields
                        else ""
                    )
                )
    status_lines = [
        f"{'同筆狀態已讀回' if is_readback and success else '已保存並讀回核對' if success and verified else '已送出但尚未核對讀回' if success else '未保存／未讀回'}：{message}",
        f"result_id={identity['result_id']}；股票={identity['stock_code']}；決策日={identity['decision_date']}",
    ]
    if success and verified:
        status_lines.append(
            "回查位置：研究紀錄與覆盤｜查找這筆（依 result ID，不依賴今日候選）"
        )
    status_lines.append(
        "來源 snapshot：已提供 ID；hash 未提供。此操作只記錄研究狀態，不建立交易或 fill。"
    )
    self.advice_research_decision_status.setText("\n".join(status_lines))
    self.advice_research_decision_status.show()
    return success and verified
