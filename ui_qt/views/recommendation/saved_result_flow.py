"""RecommendationView 保存推薦結果讀取、舊版相容載入與寫入協調流程。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd
import ui_qt.views.recommendation_view as _rec_mod

from app_module.recommendation.contracts import (
    ExecutionStatus,
    IndexStatus,
    RecommendationExecution,
)
from app_module.recommendation.persistence import PartialExecutionPersistenceError
from app_module.recommendation.queries import RecommendationExecutionReadModel
from app_module.scheduled_recommendation_status import (
    validate_scheduled_recommendation_readback,
)
from ui_qt.models.pandas_table_model import PandasTableModel
from ui_qt.status_vocabulary import status_label
from ui_qt.views.recommendation.presenter import recommendation_item_to_view_row
from ui_qt.views.recommendation_view import (
    _personalization_ack_unavailable_notice,
    _recommendation_results_table_model,
    _screening_only_result_rows,
    recommendation_empty_state_message,
)
from ui_qt.workers.task_worker import TaskWorker

def load_saved_recommendation_result(
    self,
    *,
    selected_result_id: str | None = None,
) -> None:
    """以精確 result_id 唯讀取回 canonical 或舊格式保存結果。"""

    if selected_result_id is None:
        self._public_saved_result_scroll_request = None

    requested_result_id = (
        self.saved_result_id_input.text().strip()
        if selected_result_id is None
        else selected_result_id
    )
    if not requested_result_id:
        self.result_status_label.setText("請先讀取可用來源，再明確選擇一筆保存推薦。")
        return
    if self.config is None:
        self.result_status_label.setText("目前未設定推薦保存位置，無法讀取已保存結果。")
        return
    current_worker = getattr(self, "worker", None)
    try:
        run_is_active = current_worker is not None and current_worker.isRunning()
    except RuntimeError:
        run_is_active = False
    if run_is_active or getattr(self, "_execution_state", "") == "執行中":
        self.result_status_label.setText(
            "推薦分析正在執行；完成或取消後再讀取已保存結果。"
        )
        return
    if getattr(self, "_saved_result_load_worker", None) is not None:
        self.result_status_label.setText("另一筆已保存結果仍在讀取，請稍候。")
        return

    try:
        composition = self._get_recommendation_composition()
    except Exception as exc:
        self.result_status_label.setText(
            f"無法建立單筆保存結果 reader：{type(exc).__name__}: {exc}"
        )
        return

    self._saved_result_load_generation = getattr(
        self, "_saved_result_load_generation", 0
    ) + 1
    generation = self._saved_result_load_generation
    expected_identity = (
        None
        if selected_result_id is not None
        else getattr(self, "_saved_source_expected_identity", None)
    )
    if selected_result_id is not None:
        self._saved_source_expected_identity = None
    if expected_identity is not None and expected_identity[3] != requested_result_id:
        self.result_status_label.setText("選項與結果 ID 不一致；請重新選擇來源。")
        return
    scheduled_pointer = getattr(
        self, "_pending_scheduled_recommendation", None
    )
    if (
        scheduled_pointer is not None
        and scheduled_pointer.result_id != requested_result_id
    ):
        scheduled_pointer = None
    # A queued run completion from a prior native worker must not overwrite this readback.
    self._execution_generation = getattr(self, "_execution_generation", 0) + 1
    self.load_saved_result_button.setEnabled(False)
    self.cancel_saved_source_button.setEnabled(True)
    self.cancel_saved_source_button.setVisible(True)
    self.execute_btn.setEnabled(False)
    self._set_result_status(
        f"正在讀取單筆已保存結果 {requested_result_id}；目前畫面保留不變。"
    )

    def read_one_result(cancel_callback=None):
        if callable(cancel_callback) and cancel_callback():
            return None
        # Deliberately use get(result_id), never list() or a latest-result fallback.
        read_model = composition.queries.get(requested_result_id)
        if scheduled_pointer is not None:
            validate_scheduled_recommendation_readback(scheduled_pointer, read_model)
        return read_model

    worker = TaskWorker(read_one_result)
    worker.saved_result_generation = generation
    self._saved_result_load_worker = worker

    def apply_loaded_result(read_model) -> None:
        self._on_saved_result_load_finished(
            read_model, requested_result_id, generation, expected_identity
        )

    def show_load_error(message: str) -> None:
        self._on_saved_result_load_error(
            message, requested_result_id, generation
        )

    def show_load_cancelled() -> None:
        self._on_saved_result_load_cancelled(requested_result_id, generation)

    worker.finished.connect(apply_loaded_result)
    worker.error.connect(show_load_error)
    worker.cancelled.connect(show_load_cancelled)
    worker.native_thread_finished.connect(
        lambda current_worker=worker: self._release_saved_result_load_worker(
            current_worker
        )
    )
    worker.start()


def on_saved_result_load_finished(
    self,
    read_model: RecommendationExecutionReadModel | None,
    requested_result_id: str,
    generation: int,
    expected_identity: tuple[str, ...] | None = None,
) -> None:
    if generation != getattr(self, "_saved_result_load_generation", None):
        return
    try:
        identity = (
            self._legacy_loaded_result_identity(read_model, requested_result_id)
            if type(read_model) is RecommendationExecutionReadModel
            and read_model.execution is None
            else self._canonical_loaded_result_identity(read_model, requested_result_id)
        )
        if expected_identity is not None and identity != expected_identity:
            raise ValueError("保存來源已變動；未替換原結果，請重讀可用來源。")
    except Exception as exc:
        self._on_saved_result_load_error(
            f"{type(exc).__name__}: {exc}", requested_result_id, generation
        )
        return
    if read_model is not None and read_model.execution is None:
        self._apply_legacy_saved_result(read_model, requested_result_id, identity)
        self._schedule_public_saved_result_focus(requested_result_id, generation)
        return
    assert read_model is not None and read_model.execution is not None
    execution = read_model.execution
    self.current_execution = execution
    self.current_read_model = read_model
    # A readback is not a write receipt. Trade/source actions keep requiring
    # the original save-call receipt and remain unavailable on this screen.
    self.current_save_receipt = None
    self._loaded_saved_result_identity = identity
    self._pending_save_receipt = None
    self._pending_save_metadata = None
    self.current_result_id = read_model.result_id
    self.current_config = self._execution_config(execution)
    self.current_profile = (
        execution.request.profile_ref.reference_id
        if execution.request.profile_ref is not None
        else str(self.current_config.get("profile_id") or "") or None
    )
    self.current_regime = (
        execution.decision.regime
        if execution.decision is not None and execution.decision.regime is not None
        else self.current_config.get("regime")
    )
    self._update_company_source_snapshot_display(execution)
    self._update_research_context_banner()
    rows = self._current_table_rows()
    screening_only_rows = (
        self._current_screening_table_rows() if not rows else []
    )
    displayed_rows = rows or screening_only_rows
    self.result_title_label.setText(
        "篩選紀錄／未入選（僅研究，不代表推薦）"
        if screening_only_rows
        else "推薦結果與風險判讀"
    )
    self.save_result_btn.setText(
        "保存篩選紀錄" if screening_only_rows else "保存推薦結果"
    )
    self.recommendations_model = _recommendation_results_table_model(pd.DataFrame(rows))
    if screening_only_rows:
        self.recommendations_model = PandasTableModel(
            pd.DataFrame(screening_only_rows)
        )
    self._install_recommendation_results_model(self.recommendations_model)
    self._reserve_recommendation_table_rows(compact_saved_readback=True)
    self._connect_result_table_interactions()
    self.saved_result_id_input.setText(requested_result_id)
    self.progress_bar.setVisible(False)
    self.progress_label.setVisible(False)
    self.save_result_btn.setVisible(False)
    self.send_to_backtest_btn.setVisible(False)
    self.send_profile_to_portfolio_backtest_btn.setVisible(False)
    self.export_report_btn.setVisible(False)
    self.research_actions_toggle.setVisible(False)
    self.research_actions_toggle.setChecked(False)
    self.research_actions_widget.setVisible(False)
    self.stock_research_btn.setVisible(bool(displayed_rows))
    self.stock_research_btn.setText(
        "研究未入選股票" if screening_only_rows else "查看個股研究"
    )
    self.stock_research_btn.setEnabled(False)
    if screening_only_rows:
        self._set_result_status(
            f"已讀取並驗證單筆 canonical 篩選紀錄 {requested_result_id}；"
            f"以下 {len(screening_only_rows)} 筆為未入選紀錄，僅供個股研究，不代表推薦。",
            level="warning",
        )
    elif rows:
        self._set_result_status(
            f"{status_label('completed', dimension='load')}（歷史保存結果）。"
            f"已讀取並驗證單筆 canonical 保存結果 {requested_result_id}（{len(rows)} 檔）。"
            "這是保存當時的建議；資料與模式以當時紀錄為準。",
            level="success",
        )
    else:
        self._set_result_status(
            f"已讀取 canonical 保存結果 {requested_result_id}；原結果沒有推薦列。",
            level="warning",
        )
    pointer = getattr(self, "_pending_scheduled_recommendation", None)
    if pointer is not None and pointer.result_id == requested_result_id:
        self._set_result_status(
            f"每日排程研究候選｜決策日 {pointer.decision_date.isoformat()}｜"
            f"快照標示 {pointer.recommendations_count} 檔。僅供研究判讀，不代表投資建議或交易。\n"
            + self.result_status_label.text(),
            level="info",
        )
        self._pending_scheduled_recommendation = None
    self._update_watchlist_action_state()
    self._update_detail_text()
    self._refresh_personal_choice_controls()
    self._refresh_personal_prediction_capture_controls()
    self._apply_responsive_layout(force=True)
    self._sync_saved_research_handoff_button()
    self._schedule_public_saved_result_focus(requested_result_id, generation)


def apply_legacy_saved_result(
    self,
    read_model: RecommendationExecutionReadModel,
    requested_result_id: str,
    identity: tuple[str, ...],
) -> None:
    """呈現舊版原保存列；所有 canonical 寫入／採用入口維持關閉。"""

    result = read_model.legacy_result
    assert result is not None
    rows = [
        {
            "證券代號": item.stock_code,
            "證券名稱": item.stock_name,
            "原保存收盤價": str(item.close_price),
            "原保存總分": str(item.total_score),
            "推薦理由": item.recommendation_reasons,
        }
        for item in result.recommendations
    ]
    self.current_execution = None
    self.current_read_model = read_model
    self.current_save_receipt = None
    self._loaded_saved_result_identity = identity
    self._pending_save_receipt = None
    self._pending_save_metadata = None
    self.current_result_id = requested_result_id
    self.current_config = {}
    self.current_profile = None
    self.current_regime = None
    self._update_company_source_snapshot_display(None)
    self.company_source_snapshot_label.setPlainText(
        "分類來源：舊格式結果沒有可核對的封存分類事件；不會用目前名冊補填。"
    )
    self.result_title_label.setText("舊格式保存推薦（唯讀研究）")
    self.recommendations_model = PandasTableModel(pd.DataFrame(rows))
    self._install_recommendation_results_model(self.recommendations_model)
    self._reserve_recommendation_table_rows(compact_saved_readback=True)
    self._connect_result_table_interactions()
    self.saved_result_id_input.setText(requested_result_id)
    self.progress_bar.setVisible(False)
    self.progress_label.setVisible(False)
    self.save_result_btn.setVisible(False)
    self.send_to_backtest_btn.setVisible(False)
    self.send_profile_to_portfolio_backtest_btn.setVisible(False)
    self.export_report_btn.setVisible(False)
    self.research_actions_toggle.setVisible(False)
    self.research_actions_toggle.setChecked(False)
    self.research_actions_widget.setVisible(False)
    self.stock_research_btn.setVisible(bool(rows))
    self.stock_research_btn.setEnabled(False)
    basis = (
        "原件 SHA-256 有獨立可信值核對"
        if read_model.integrity_basis == "legacy_trusted_hash_verified"
        else "原件 SHA-256 僅在讀取當次計算，沒有獨立可信值"
    )
    self._set_result_status(
        f"已唯讀開啟舊格式保存結果 {requested_result_id}（{len(rows)} 檔）；{basis}。"
        "可選股查看個股與結果追蹤；不可據此保存新推薦、採用、交易或推定歷史 PIT。",
        level="warning",
    )
    pointer = getattr(self, "_pending_scheduled_recommendation", None)
    if pointer is not None and pointer.result_id == requested_result_id:
        self._set_result_status(
            f"每日排程保存欄位｜決策日 {pointer.decision_date.isoformat()}｜"
            f"候選 {pointer.recommendations_count} 檔；原件資格仍依下方說明。\n"
            + self.result_status_label.text(),
            level="warning",
        )
        self._pending_scheduled_recommendation = None
    self._update_watchlist_action_state()
    self._update_research_context_banner()
    self._update_detail_text()
    self._refresh_personal_choice_controls()
    self._refresh_personal_prediction_capture_controls()
    self._apply_responsive_layout(force=True)
    self._sync_saved_research_handoff_button()


def save_recommendation_result(self):
    """以同一 sealed execution 保存，並以 canonical query 驗證 readback。"""
    execution = self.current_execution
    screening_rows = self._current_screening_table_rows()
    screening_only = bool(
        execution is not None and not execution.items and screening_rows
    )
    if (
        execution is None
        or execution.status is not ExecutionStatus.COMPLETED
        or (not execution.items and not screening_only)
    ):
        _rec_mod.QMessageBox.warning(
            self,
            "錯誤",
            "只有 completed execution 且含有推薦列或同次封存篩選列時才能保存。",
        )
        return

    if self._verified_saved_result_id():
        _rec_mod.QMessageBox.information(
            self,
            "已保存",
            f"此 execution 已保存並完成 verified readback：{self.current_read_model.result_id}。"
            "不會重複寫入或再次建立自動選股清單。",
        )
        return

    pending_receipt = self._pending_save_receipt
    pending_metadata = self._pending_save_metadata
    if pending_receipt is not None and pending_receipt.index_status is IndexStatus.INDEXED:
        if self._pending_save_metadata is None:
            _rec_mod.QMessageBox.critical(self, "錯誤", "待驗證保存缺少固定 metadata；請勿重新保存。")
            return
        label, notes = self._pending_save_metadata
    elif pending_metadata is not None:
        # PartialExecutionPersistenceError 代表 artifact 已發布、index pending；
        # 保留原 metadata 並再次呼叫唯一 writer，以相同 ID/hash 修復 index。
        label, notes = pending_metadata
        pending_receipt = None
    else:
        save_title = "保存篩選紀錄" if screening_only else "保存推薦結果"
        default_name = (
            "篩選紀錄"
            if screening_only
            else "推薦結果"
        )
        result_name, ok = _rec_mod.QInputDialog.getText(
            self,
            save_title,
            "請輸入結果名稱:",
            text=f"{default_name}_{datetime.now().strftime('%Y%m%d_%H%M')}",
        )
        if not ok or not result_name.strip():
            return
        label = result_name.strip()
        notes = (
            (
                "紀錄類型：篩選紀錄／未入選；僅供研究，不代表推薦。"
                if screening_only
                else ""
            )
            + f"Profile: {self.current_profile or '進階模式'}, "
            + f"Regime: {self.current_regime or '未知'}"
        )
        self._pending_save_metadata = (label, notes)

    profile_label = "進階模式"
    if self.current_profile and self.current_profile in self.profiles:
        profile_label = self.profiles[self.current_profile].get("name") or self.current_profile

    try:
        composition = self._get_recommendation_composition()
        receipt = pending_receipt
        if receipt is None:
            try:
                receipt = composition.save_service.save_execution(
                    execution,
                    label=label,
                    notes=notes,
                )
            except PartialExecutionPersistenceError as exc:
                self._pending_save_receipt = None
                self._pending_save_metadata = (label, notes)
                raise
        if receipt.result_id != execution.result_id or receipt.index_status is not IndexStatus.INDEXED:
            raise RuntimeError("canonical save receipt 與 execution 身分／索引狀態不符")
        self._pending_save_receipt = receipt
        self._pending_save_metadata = (label, notes)
        read_model = composition.queries.get(receipt.result_id)
        if (
            read_model is None
            or read_model.execution != execution
            or read_model.result_id != execution.result_id
            or read_model.integrity_basis != "canonical_payload_and_index_verified"
            or read_model.payload_hash != receipt.payload_hash
            or read_model.artifact_location != receipt.artifact_location
            or read_model.persisted_at != receipt.persisted_at
            or read_model.label != label
            or read_model.notes != notes
        ):
            raise RuntimeError("canonical recommendation save readback 驗證不一致")

        # 只有 canonical save 與 verified readback 都成功後才套用保存身份。
        self.current_read_model = read_model
        self.current_save_receipt = receipt
        self._loaded_saved_result_identity = None
        self._saved_source_expected_identity = None
        self.current_result_id = read_model.result_id
        self._update_company_source_snapshot_display(read_model.execution)
        self._pending_save_receipt = None
        self._pending_save_metadata = None
        self._sync_saved_research_handoff_button()
        selected_code = self._selected_stock_code()
        rows = self._current_result_table_rows()
        self.recommendations_model = (
            PandasTableModel(pd.DataFrame(rows))
            if screening_only
            else _recommendation_results_table_model(pd.DataFrame(rows))
        )
        self._install_recommendation_results_model(self.recommendations_model)
        self._reserve_recommendation_table_rows()
        self._connect_result_table_interactions()
        if selected_code:
            for row_number, row in enumerate(rows):
                if str(row.get("證券代號", "")).strip() == selected_code:
                    self.results_table.selectRow(row_number)
                    break
        self._update_watchlist_action_state()
        self._update_detail_text()
        self._refresh_personal_choice_controls()
        self._refresh_personal_prediction_capture_controls()
        if not screening_only:
            self._start_personal_prediction_capture(
                expected_result_id=read_model.result_id
            )

        if screening_only:
            _rec_mod.QMessageBox.information(
                self,
                "篩選紀錄已保存",
                "篩選紀錄／未入選已保存並完成 canonical readback 驗證。\n"
                f"結果 ID：{read_model.result_id}\n"
                f"決策日：{execution.context.as_of_date or '未提供'}\n"
                f"未入選篩選列：{len(screening_rows)} 筆\n"
                f"保存 artifact：{read_model.artifact_location}\n\n"
                "未建立觀察清單、回測或推薦；選取一列可開啟同一決策日的個股研究。",
            )
            return

        watchlist_id = None
        watchlist_error = ""
        if self.universe_service is None:
            watchlist_error = "自動選股清單服務未初始化。"
        else:
            description = f"來自推薦結果: {execution.result_id}\n"
            if self.current_profile:
                description += f"Profile: {self.current_profile}\n"
            if self.current_regime:
                description += f"Regime: {self.current_regime}\n"
            description += f"股票數量: {len(execution.items)}"
            try:
                watchlist_id = self.universe_service.save_watchlist(
                    name=label,
                    codes=[item.stock_code for item in execution.items],
                    source="recommendation",
                    description=description,
                )
            except Exception as exc:  # existing watchlist side effect is soft-failure
                watchlist_error = str(exc)

        success_msg = (
            "推薦結果已保存並完成 canonical readback 驗證。\n"
            f"結果 ID: {read_model.result_id}\n"
            f"Profile: {profile_label}\n"
            f"Regime: {self.current_regime or '未知'}\n"
            f"股票數量: {len(execution.items)}\n"
            f"保存 artifact: {read_model.artifact_location}\n\n"
            "下一步：可從本頁送 Research Lab 批次回測目前名單，或送 Research Lab 推薦回放以"
            "重播整套 Profile/Config；推薦回放不是只回測今日名單。"
            "升降級判讀需保存 Research Run / Evidence 後人工審核，也可在結果表右鍵記錄到持倉管理。"
        )
        if watchlist_id:
            success_msg += f"\n\n已自動建立選股清單：{label}（ID: {watchlist_id}）。"
        elif watchlist_error:
            success_msg += f"\n\n推薦結果已保存；自動選股清單未建立：{watchlist_error}"
        success_msg += _personalization_ack_unavailable_notice(execution)

        _rec_mod.QMessageBox.information(self, "成功", success_msg)
    except PartialExecutionPersistenceError as exc:
        _rec_mod.QMessageBox.warning(
            self,
            "保存等待索引重試",
            "canonical artifact 已發布，但索引尚未完成。尚未建立自動選股清單；"
            "再次按保存會沿用首次名稱與備註，以同一 result ID 重試索引。\n"
            f"細節：{exc}",
        )
    except Exception as exc:
        _rec_mod.QMessageBox.critical(
            self,
            "錯誤",
            "推薦結果保存或 verified readback 失敗；未套用未驗證來源或建立自動選股清單。\n"
            f"{exc}",
        )
