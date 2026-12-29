"""RecommendationView 個人政策回滾、候選清單檢視、預測擷取與個人選擇控制流程。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import ui_qt.views.recommendation_view as _rec_mod

from ui_qt.views.recommendation_view import (
    _candidate_pins,
    _personal_policy_schema,
    _personal_source_proposal_matches_trust,
    _personal_source_time_trust,
    _screening_only_result_rows,
)
from ui_qt.workers.task_worker import ProgressTaskWorker, TaskWorker

def rollback_to_selected_personal_policy(self) -> None:
    from app_module.recommendation.personal_use_policy import (
        PersonalUsePolicyConflict,
        load_personal_use_policy_snapshot,
        rollback_personal_use_policy,
        rollback_personal_use_policy_v2,
    )

    path = self.personal_policy_path
    target = self.personal_policy_history_combo.currentData()
    if path is None or target is None:
        return
    try:
        current = load_personal_use_policy_snapshot(path)
    except Exception as exc:
        self._load_personal_policy_for_display()
        self._sync_personal_policy_controls()
        self._refresh_personal_policy_history()
        _rec_mod.QMessageBox.warning(
            self,
            "目前設定無法驗證",
            f"未執行回退，原設定沒有被覆寫。請先修復或備份設定檔。\n{exc}",
        )
        return
    cached = self._personal_use_policy
    if (
        cached is not None
        and (
            current.revision != cached.revision
            or current.policy_sha256 != cached.policy_sha256
        )
    ):
        self._personal_use_policy = current
        self._personal_policy_load_error = ""
        self._sync_personal_policy_controls()
        self._refresh_personal_policy_history()
        _rec_mod.QMessageBox.information(
            self,
            "設定版本已更新",
            "本機設定已由其他操作更新；已重新讀取目前版本，請重新選擇並確認歷史版本。",
        )
        return
    if target.revision >= current.revision:
        self._refresh_personal_policy_history()
        _rec_mod.QMessageBox.information(
            self,
            "歷史版本已過期",
            "所選版本不再早於目前版本；清冊已重新整理，請重新選擇。",
        )
        return
    target_schema = _personal_policy_schema(target)
    source_time_proposal = self._personal_source_time_proposal
    if (
        target_schema == "recommendation-personal-use-policy.v2"
        and target.mode == "personal_calibrated_probability"
    ):
        target_trust = _personal_source_time_trust(target)
        if (
            target_trust is None
            or source_time_proposal is None
            or not _personal_source_proposal_matches_trust(
                source_time_proposal,
                target_trust,
            )
        ):
            self.personal_policy_history_status_label.setText(
                "V2 回退需要先選取該封存候選，輸入來源 SQLite，重新檢查並取得新鮮來源預覽；"
                "歷史 trust 本身不能直接啟用。"
            )
            return
    mode_label = "規則模式" if target.mode == "rule_only" else "個人校準機率"
    candidate = getattr(target, "candidate", None)
    candidate_pins = _candidate_pins(candidate)
    candidate_note = (
        f"候選：{candidate_pins.get('candidate_id', '未知')}"
        if candidate is not None
        else "不使用校準候選"
    )
    answer = _rec_mod.QMessageBox.question(
        self,
        "確認回退個人模式",
        f"將版本 {target.revision}（{target.confirmed_at}，{mode_label}，{candidate_note}）"
        "的選擇保存為新的政策版本。這不會回寫舊推薦，也不會改變全域模型指標。\n\n要繼續嗎？",
        _rec_mod.QMessageBox.StandardButton.Yes | _rec_mod.QMessageBox.StandardButton.No,
        _rec_mod.QMessageBox.StandardButton.No,
    )
    if answer != _rec_mod.QMessageBox.StandardButton.Yes:
        return
    try:
        if target_schema == "recommendation-personal-use-policy.v2":
            policy = rollback_personal_use_policy_v2(
                path,
                target_revision=target.revision,
                target_policy_sha256=target.policy_sha256,
                expected_revision=current.revision,
                source_time_binding=(
                    source_time_proposal
                    if target.mode == "personal_calibrated_probability"
                    else None
                ),
            )
        else:
            policy = rollback_personal_use_policy(
                path,
                target_revision=target.revision,
                target_policy_sha256=target.policy_sha256,
                expected_revision=current.revision,
            )
    except PersonalUsePolicyConflict as exc:
        try:
            self._personal_use_policy = load_personal_use_policy_snapshot(path)
            self._personal_policy_load_error = ""
            self._sync_personal_policy_controls()
        except Exception:
            self._load_personal_policy_for_display()
            self._sync_personal_policy_controls()
        self._refresh_personal_policy_history()
        _rec_mod.QMessageBox.information(
            self,
            "設定版本已變更",
            "回退期間設定版本已更新，沒有套用舊選擇。已重新讀取目前政策；"
            f"請重新整理並確認。\n{exc}",
        )
        return
    except Exception as exc:
        self.personal_policy_history_status_label.setText(
            f"回退未完成，請檢查封存版本並重新整理。 ({type(exc).__name__}: {exc})"
        )
        return
    self._personal_use_policy = policy
    self._personal_policy_load_error = ""
    self._personal_candidate = None
    self._personal_source_time_verified_entry = None
    self._personal_source_time_proposal = None
    self.personal_source_time_trust_checkbox.setChecked(False)
    trust = _personal_source_time_trust(policy)
    trusted_source_path = (
        trust.get("source_database_path") if trust is not None else None
    )
    self._personal_source_database_saved_path = (
        trusted_source_path
        if type(trusted_source_path) is str
        and Path(trusted_source_path).is_absolute()
        else ""
    )
    self.personal_source_database_input.setText(
        self._personal_source_database_saved_path
    )
    mode_index = self.personal_policy_mode_combo.findData(policy.mode)
    if mode_index >= 0:
        model_index = self.personal_policy_mode_combo.findData(
            "personal_calibrated_probability"
        )
        model_item = self.personal_policy_mode_combo.model().item(model_index)
        if model_item is not None and policy.mode == "personal_calibrated_probability":
            model_item.setEnabled(True)
        self.personal_policy_mode_combo.blockSignals(True)
        self.personal_policy_mode_combo.setCurrentIndex(mode_index)
        self.personal_policy_mode_combo.blockSignals(False)
    self._sync_personal_policy_controls()
    self.personal_policy_status_label.setText(
        f"已將舊版本選擇保存為新版本 {policy.revision}；"
        "舊版本保留不動，僅影響之後啟動的推薦分析。"
    )
    if (
        target_schema == "recommendation-personal-use-policy.v2"
        and getattr(policy, "mode", None) == "personal_calibrated_probability"
    ):
        source_database_path = str(
            getattr(source_time_proposal, "source_database_path")
        )
        candidate = getattr(policy, "candidate", None)
        if candidate is not None:
            self._personal_source_database_saved_path = source_database_path
            self.personal_source_database_input.setText(source_database_path)
            self._start_saved_personal_source_time_revalidation(
                source_database_path=source_database_path,
                candidate_root=candidate.candidate_root,
            )
    self._refresh_personal_policy_history()


def load_personal_candidate_inventory(self) -> None:
    worker = self._personal_candidate_worker
    if worker is not None and worker.isRunning():
        worker.cancel(cooperative=True, wait=False)
        self.personal_candidate_status_label.setText(
            "正在取消候選清冊讀取；未完成的摘要不會用於設定。"
        )
        return
    try:
        from app_module.recommendation.personal_candidate_inventory import (
            list_personal_calibration_candidates,
        )

        roots = self._personal_candidate_inventory_roots()
    except Exception as exc:
        self.personal_candidate_status_label.setText(
            f"候選清冊目前不可用：{type(exc).__name__}: {exc}"
        )
        return

    self._personal_candidate = None
    self._personal_candidate_entry = None
    self._sync_personal_policy_controls()
    self.personal_candidate_combo.clear()
    self.personal_candidate_combo.setEnabled(False)
    self.personal_candidate_refresh_button.setText("取消清冊讀取")
    self.personal_candidate_refresh_button.setEnabled(True)
    self.personal_candidate_status_label.setText("正在唯讀掃描候選摘要…")
    self._personal_candidate_worker_generation += 1
    generation = self._personal_candidate_worker_generation

    def inventory_task(progress_callback=None, cancellation_callback=None):
        def report(progress):
            total = progress.total
            percentage = (
                0
                if total is None or total <= 0
                else min(99, int(progress.completed * 100 / total))
            )
            stage_labels = {
                "list_run_root": "掃描候選訓練批次",
                "read_candidate_summary": "讀取候選摘要",
            }
            label = stage_labels.get(progress.stage, "讀取候選清冊")
            progress_callback(label, percentage)

        return list_personal_calibration_candidates(
            **roots,
            progress_callback=report,
            cancellation_requested=cancellation_callback,
        )

    worker = ProgressTaskWorker(inventory_task)
    self._personal_candidate_worker = worker
    worker.progress.connect(self._on_personal_candidate_inventory_progress)
    worker.finished.connect(
        lambda snapshot, token=generation: self._on_personal_candidate_inventory_loaded(
            token, snapshot
        )
    )
    worker.error.connect(
        lambda message, token=generation: self._on_personal_candidate_inventory_error(
            token, message
        )
    )
    worker.cancelled.connect(
        lambda token=generation: self._on_personal_candidate_inventory_cancelled(
            token
        )
    )
    worker.start()


def inspect_selected_personal_candidate(self) -> None:
    root = self.personal_candidate_combo.currentData()
    if (
        self._personal_source_time_proposal is not None
        or self._personal_source_time_verified_entry is not None
        or self._personal_source_time_verified_policy_identity is not None
    ):
        self._clear_personal_source_time_preview()
    if not root:
        self._personal_candidate = None
        self._personal_candidate_entry = None
        self._sync_personal_policy_controls()
        return
    worker = self._personal_candidate_worker
    if worker is not None and worker.isRunning():
        worker.cancel(cooperative=True, wait=False)
        return
    try:
        from app_module.recommendation.personal_candidate_inventory import (
            inspect_personal_calibration_candidate,
        )

        roots = self._personal_candidate_inventory_roots()
    except Exception as exc:
        self.personal_candidate_status_label.setText(
            f"無法檢查所選候選：{type(exc).__name__}: {exc}"
        )
        return

    self._personal_candidate = None
    self._personal_candidate_entry = None
    self._sync_personal_policy_controls()
    self.personal_candidate_refresh_button.setText("取消候選檢查")
    self.personal_candidate_combo.setEnabled(False)
    self.personal_candidate_status_label.setText(
        "正在完整讀取候選 metadata、artifact hash 與 training lineage；不載入模型。"
    )
    self._personal_candidate_worker_generation += 1
    generation = self._personal_candidate_worker_generation

    def inspect_task(progress_callback=None, cancellation_callback=None):
        def report(progress):
            total = progress.total
            percentage = (
                0
                if total is None or total <= 0
                else min(99, int(progress.completed * 100 / total))
            )
            stage_labels = {
                "hash_artifact": "計算候選 artifact hash",
                "validate_training_lineage": "驗證訓練 lineage",
            }
            progress_callback(
                stage_labels.get(progress.stage, "檢查候選 identity"),
                percentage,
            )

        return inspect_personal_calibration_candidate(
            candidate_root=str(root),
            **roots,
            progress_callback=report,
            cancellation_requested=cancellation_callback,
        )

    worker = ProgressTaskWorker(inspect_task)
    self._personal_candidate_worker = worker
    worker.progress.connect(self._on_personal_candidate_inventory_progress)
    worker.finished.connect(
        lambda entry, token=generation: self._on_personal_candidate_inspected(
            token, entry
        )
    )
    worker.error.connect(
        lambda message, token=generation: self._on_personal_candidate_inventory_error(
            token, message
        )
    )
    worker.cancelled.connect(
        lambda token=generation: self._on_personal_candidate_inventory_cancelled(
            token
        )
    )
    worker.start()


def refresh_personal_prediction_capture_controls(self) -> None:
    label = getattr(self, "personal_prediction_capture_status_label", None)
    button = getattr(self, "personal_prediction_capture_retry_button", None)
    if label is None or button is None:
        return
    execution = self.current_execution
    if (
        execution is not None
        and not execution.items
        and _screening_only_result_rows(execution)
    ):
        self._personal_prediction_capture_status_result_id = ""
        self._personal_prediction_capture_status_text = (
            "篩選紀錄／未入選僅供個股研究，不建立個人模型擷取。"
        )
        self._personal_prediction_capture_eligible = False
        label.setText(self._personal_prediction_capture_status_text)
        button.setEnabled(False)
        self._refresh_personal_model_assessment_controls()
        return
    result_id = self._verified_saved_result_id()
    if not result_id:
        self._personal_prediction_capture_status_result_id = ""
        self._personal_prediction_capture_status_text = (
            "個人模型擷取：請先保存並驗證一筆推薦結果。"
        )
        self._personal_prediction_capture_eligible = False
        label.setText(self._personal_prediction_capture_status_text)
        button.setEnabled(False)
        self._refresh_personal_model_assessment_controls()
        return

    if self._personal_prediction_capture_status_result_id != result_id:
        mode, message = self._personal_prediction_capture_mode(result_id)
        self._personal_prediction_capture_status_result_id = result_id
        self._personal_prediction_capture_status_text = (
            f"結果 {result_id}｜{message}"
        )
        self._personal_prediction_capture_eligible = (
            mode == "personal_calibrated_probability"
        )
        self._personal_prediction_capture_receipt = None

    worker = self._personal_prediction_capture_worker
    worker_busy = worker is not None
    if worker_busy:
        worker_result_id = getattr(worker, "personal_capture_result_id", "")
        if worker_result_id != result_id:
            label.setText(
                f"{self._personal_prediction_capture_status_text}"
                "另一筆結果的擷取仍在背景處理。"
            )
        else:
            label.setText(self._personal_prediction_capture_status_text)
    else:
        label.setText(self._personal_prediction_capture_status_text)
    button.setEnabled(
        self._personal_prediction_capture_eligible and not worker_busy
    )
    self._refresh_personal_model_assessment_controls()


def refresh_personal_model_assessment_controls(self) -> None:
    status = getattr(self, "personal_model_assessment_status_label", None)
    if status is None:
        return
    execution = self.current_execution
    if (
        execution is not None
        and not execution.items
        and _screening_only_result_rows(execution)
    ):
        for button in (
            self.personal_model_assessment_capture_button,
            self.personal_model_assessment_summary_button,
            self.personal_model_assessment_read_button,
        ):
            button.setEnabled(False)
        status.setText(
            "篩選紀錄／未入選僅供個股研究，不可作為個人模型評估結果。"
        )
        return
    result_id = self._verified_saved_result_id()
    current_id = getattr(self, "_personal_model_assessment_result_id", "")
    if result_id != current_id:
        if result_id:
            message = (
                f"已載入並核驗保存結果 {result_id}。尚未執行評估："
                "請明確選取此結果的 capture 與 Stage C 日摘要 JSON。"
            )
        else:
            message = "尚未執行評估：請先載入或保存一筆已核驗的推薦結果。"
        self._reset_personal_model_assessment(
            result_id, message, clear_paths=True
        )

    has_result = bool(result_id)
    worker = getattr(self, "_personal_model_assessment_worker", None)
    worker_busy = False
    if worker is not None:
        try:
            worker_busy = worker.isRunning()
        except RuntimeError:
            worker_busy = False
    for button in (
        self.personal_model_assessment_capture_button,
        self.personal_model_assessment_summary_button,
    ):
        button.setEnabled(has_result and not worker_busy)
    capture_path = self.personal_model_assessment_capture_path.text().strip()
    summary_path = self.personal_model_assessment_summary_path.text().strip()
    self.personal_model_assessment_read_button.setEnabled(
        has_result
        and bool(capture_path)
        and bool(summary_path)
        and not worker_busy
    )
    if worker_busy:
        return
    signature = (result_id, capture_path, summary_path)
    if self._personal_model_assessment_terminal_signature == signature:
        return
    if not has_result:
        status.setText("尚未執行評估：請先載入或保存一筆已核驗的推薦結果。")
    elif capture_path and summary_path:
        status.setText(
            f"結果 {result_id} 已選取兩個來源檔；按「讀取指定評估」後，系統會核驗身份與來源。"
        )
    elif capture_path or summary_path:
        selected = "capture" if capture_path else "Stage C 日摘要"
        missing = "Stage C 日摘要" if capture_path else "capture"
        status.setText(
            f"結果 {result_id}｜已選擇{selected}；尚未執行評估，請再選擇{missing}。"
        )
    else:
        status.setText(
            f"結果 {result_id} 尚未執行評估：請明確選取此結果的 capture 與 Stage C 日摘要 JSON。"
        )


def read_personal_model_assessment(self) -> None:
    result_id = self._verified_saved_result_id()
    capture_path = self.personal_model_assessment_capture_path.text().strip()
    summary_path = self.personal_model_assessment_summary_path.text().strip()
    personal_root = self._personal_model_assessment_capture_root()
    if not result_id or personal_root is None:
        self._reset_personal_model_assessment(
            "", "尚未執行評估：請先載入或保存一筆已核驗的推薦結果。",
            clear_paths=False,
        )
        self._refresh_personal_model_assessment_controls()
        return
    if not capture_path or not summary_path:
        self._refresh_personal_model_assessment_controls()
        return
    if self._personal_model_assessment_worker is not None:
        return
    try:
        service = self._personalization_read_service()
    except Exception as exc:
        self.personal_model_assessment_details.clear()
        self.personal_model_assessment_status_label.setText(
            "拒絕顯示：無法建立唯讀評估讀取器。"
            f"{type(exc).__name__}: {str(exc).splitlines()[0][:240]}"
        )
        return

    self._personal_model_assessment_generation += 1
    generation = self._personal_model_assessment_generation
    self._personal_model_assessment_result_id = result_id
    self._personal_model_assessment_terminal_signature = None
    self.personal_model_assessment_details.clear()
    self.personal_model_assessment_status_label.setText(
        f"正在唯讀核驗結果 {result_id}、capture 與明確選取的 Stage C 日摘要…"
    )

    def read_assessment(cancel_callback=None):
        if callable(cancel_callback) and cancel_callback():
            return None
        return service.read_personal_model_assessment(
            result_id,
            capture_path,
            personal_root,
            summary_path,
        )

    try:
        worker = TaskWorker(read_assessment)
        worker.personal_assessment_result_id = result_id
        worker.personal_assessment_generation = generation
        worker.personal_assessment_capture_path = capture_path
        worker.personal_assessment_summary_path = summary_path
        self._personal_model_assessment_worker = worker
        worker.finished.connect(
            lambda result, current_worker=worker, current_generation=generation:
            self._on_personal_model_assessment_finished(
                result, current_worker, current_generation
            )
        )
        worker.error.connect(
            lambda message, current_worker=worker, current_generation=generation:
            self._on_personal_model_assessment_error(
                message, current_worker, current_generation
            )
        )
        worker.cancelled.connect(
            lambda current_worker=worker, current_generation=generation:
            self._on_personal_model_assessment_cancelled(
                current_worker, current_generation
            )
        )
        worker.native_thread_finished.connect(
            lambda current_worker=worker:
            self._release_personal_model_assessment_worker(current_worker)
        )
        self._refresh_personal_model_assessment_controls()
        worker.start()
    except Exception as exc:
        self._personal_model_assessment_worker = None
        self.personal_model_assessment_status_label.setText(
            "拒絕顯示：無法啟動唯讀評估。"
            f"{type(exc).__name__}: {str(exc).splitlines()[0][:240]}"
        )


def start_personal_prediction_capture(
    self,
    *,
    expected_result_id: str | None = None,
) -> None:
    result_id = self._verified_saved_result_id()
    if not result_id or (
        expected_result_id is not None and result_id != expected_result_id
    ):
        self._refresh_personal_prediction_capture_controls()
        return
    self._refresh_personal_prediction_capture_controls()
    if not self._personal_prediction_capture_eligible:
        return
    if self.config is None:
        self._set_personal_prediction_capture_failure(
            result_id, "未設定個人擷取的本機輸出位置。"
        )
        return
    if self._personal_prediction_capture_worker is not None:
        return
    try:
        composition = self._get_recommendation_composition()
        personal_root = (
            Path(self.config.output_root).expanduser().resolve()
            / "personal_prediction"
        )
        if not personal_root.is_absolute():
            raise ValueError("個人擷取位置必須是明示的絕對路徑")
    except Exception as exc:
        self._set_personal_prediction_capture_failure(
            result_id, f"無法準備個人擷取：{type(exc).__name__}: {exc}"
        )
        return

    self._personal_prediction_capture_generation += 1
    generation = self._personal_prediction_capture_generation
    self._personal_prediction_capture_status_text = (
        f"結果 {result_id} 已保存並驗證；正在建立個人模型擷取並讀回核對。"
    )
    self.personal_prediction_capture_status_label.setText(
        self._personal_prediction_capture_status_text
    )
    self.personal_prediction_capture_retry_button.setEnabled(False)

    def capture_and_readback(cancel_callback=None):
        if callable(cancel_callback) and cancel_callback():
            return None
        from app_module.recommendation.personal_prediction_capture import (
            capture_personal_saved_result,
            read_personal_prediction_capture,
        )

        receipt = capture_personal_saved_result(
            result_id,
            composition.queries,
            personal_root,
        )
        readback = read_personal_prediction_capture(
            receipt.path,
            composition.queries,
            personal_root,
            expected_result_id=result_id,
        )
        return receipt, readback

    try:
        worker = TaskWorker(capture_and_readback)
        worker.personal_capture_result_id = result_id
        worker.personal_capture_generation = generation
        self._personal_prediction_capture_worker = worker
        worker.finished.connect(
            lambda result, current_worker=worker, current_generation=generation:
            self._on_personal_prediction_capture_finished(
                result, current_worker, current_generation
            )
        )
        worker.error.connect(
            lambda message, current_worker=worker, current_generation=generation:
            self._on_personal_prediction_capture_error(
                message, current_worker, current_generation
            )
        )
        worker.cancelled.connect(
            lambda current_worker=worker, current_generation=generation:
            self._on_personal_prediction_capture_cancelled(
                current_worker, current_generation
            )
        )
        worker.native_thread_finished.connect(
            lambda current_worker=worker:
            self._release_personal_prediction_capture_worker(current_worker)
        )
        worker.start()
    except Exception as exc:
        self._personal_prediction_capture_worker = None
        self._set_personal_prediction_capture_failure(
            result_id, f"無法啟動擷取工作：{type(exc).__name__}: {exc}"
        )


def refresh_personal_choice_controls(self) -> None:
    controls = getattr(self, "personal_choice_controls", None)
    if controls is None:
        return
    pending = self._personal_choice_retry
    if pending is not None:
        controls.show_retry(
            "上一筆選擇的寫入／讀回尚未確認。請重試同一個 request；"
            f"結果 {pending['result_id']}，股票 {pending['stock_code']}。"
        )
        return
    execution = self.current_execution
    if execution is not None and not execution.items:
        controls.set_context_available(
            False,
            "篩選紀錄僅供個股研究；未入選股票不會記錄為推薦採用或拒絕。",
        )
        return
    result_id = self._verified_saved_result_id()
    stock_code = self._selected_stock_code()
    if not result_id or not stock_code:
        controls.clear_retry()
        controls.set_context_available(
            False,
            "先保存並驗證推薦結果，再選取一檔股票記錄個人決定。",
        )
        return
    if self.journal_service is None:
        controls.set_context_available(
            False,
            "個人選擇需要 JournalService；目前此視圖未注入寫入 owner。",
        )
        return
    try:
        read_service = self._personalization_read_service()
        read_model = read_service.read_canonical_execution_exact(result_id)
        if read_model is None or read_model.execution is None:
            raise ValueError("canonical recommendation exact readback 不可用")
        from app_module.personalization_contract import (
            read_personal_use_policy_snapshot_event,
        )

        read_personal_use_policy_snapshot_event(
            read_model.execution,
            expected_result_id=result_id,
        )
        if not self.journal_service.store.journal_file.is_file():
            # 已保存推薦含本次政策事件，而顯式 Journal writer 指向此路徑；
            # 新檔代表尚無歷史選擇，不需要由唯讀 reader 建立空檔。
            status = (
                f"已驗證 {result_id}／{stock_code}；目前尚無 Journal 選擇紀錄。"
                "可保存個人採用、拒絕或推翻決定；這不代表交易或績效。"
            )
        else:
            report = read_service.read_personal_recommendation_choices(
                result_id, stock_code
            )
            if report.source_completeness_status != "verified":
                raise ValueError("Journal 歷史不完整，不能安全追加個人選擇")
            latest_entry = report.choices[-1] if report.choices else None
            if latest_entry is None:
                status = (
                    f"已驗證 {result_id}／{stock_code}；尚無此股票的個人選擇。"
                    "保存後可在個股研究的「決策 → 結果」查看後續證據；"
                    "成熟檢討仍須等待資料可得，個人選擇本身不是績效結果。"
                )
            else:
                latest = latest_entry.choice
                choice_text = {
                    "adopt": "個人採用",
                    "reject": "個人拒絕",
                    "override": "推翻原建議",
                }.get(latest.choice, latest.choice)
                outcome_link_status = getattr(
                    latest_entry, "outcome_link_status", "not_requested"
                )
                if outcome_link_status == "not_requested":
                    outcome_note = (
                        "尚未查詢後續檢討；可在個股研究的「決策 → 結果」查看同一股票的後續證據。"
                        "此個人決定不代表已核實績效。"
                    )
                elif outcome_link_status == "partial_same_decision":
                    outcome_note = (
                        "已有同一結果、股票與決策日期的部分連結，但來源身分未完整核實；"
                        "請在個股研究的「決策 → 結果」檢視，勿視為已核實績效。"
                    )
                elif outcome_link_status == "identity_conflict":
                    outcome_note = (
                        "後續結果與此推薦身分衝突；請回推薦分析核對原保存結果，勿視為本決定的績效。"
                    )
                else:
                    outcome_note = (
                        "後續檢討目前無法核驗；請在個股研究的「決策 → 結果」查看可用資料。"
                    )
                status = (
                    f"最近一次個人決定：{choice_text}｜結果 {result_id}／股票 {stock_code}｜"
                    f"{latest.action_at}。這是研究紀錄，不是交易；{outcome_note}"
                )
        controls.clear_retry()
        controls.set_context_available(True, status)
    except Exception as exc:
        controls.set_context_available(
            False,
            "個人決定暫不可用：保存身份、同次政策或 Journal 讀回無法核驗。"
            f"請先重新保存推薦或檢查資料來源。({type(exc).__name__}: {exc})",
        )
