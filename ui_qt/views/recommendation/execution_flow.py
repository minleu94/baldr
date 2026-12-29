"""RecommendationView 背景推薦執行、進度回呼與結果寫入流程。"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from typing import Any

import pandas as pd
import ui_qt.views.recommendation_view as _rec_mod

from app_module.recommendation.contracts import (
    ExecutionStatus,
    RecommendationExecution,
    StrategyAdviceContractSnapshot,
)
from app_module.recommendation_profile_service import PROFILE_TYPE_STRATEGY_VERSION
from ui_qt.models.pandas_table_model import PandasTableModel
from ui_qt.status_vocabulary import status_detail, status_label
from ui_qt.views.recommendation.execution_coordinator import (
    RecommendationExecutionRequest,
)
from ui_qt.views.recommendation.presenter import recommendation_item_to_view_row
from ui_qt.views.recommendation_view import (
    _personalization_ack_unavailable_notice,
    _recommendation_results_table_model,
    _screening_only_result_rows,
    recommendation_empty_state_message,
)
from ui_qt.workers.task_worker import ProgressTaskWorker

def execute_recommendation_flow(self):
    """執行推薦分析"""
    if getattr(self, "_regime_worker", None) is not None:
        self.result_status_label.setText(self._REGIME_WAIT_STATUS)
        return
    saved_result_worker = getattr(self, "_saved_result_load_worker", None)
    if saved_result_worker is not None:
        try:
            saved_result_loading = saved_result_worker.isRunning()
        except RuntimeError:
            saved_result_loading = False
        if saved_result_loading or saved_result_worker is not None:
            self.result_status_label.setText(
                "已保存結果仍在讀取；完成或取消後再開始新的推薦分析。"
            )
            return

    # 收集配置
    config = self._collect_config()
    config = deepcopy(config)
    active_profile = self.profile_combo.currentData() if self.is_beginner_mode else None
    advice_contract_snapshot = None
    if active_profile:
        profile_meta = self.profiles.get(active_profile, {})
        config["profile_id"] = active_profile
        config["profile_version"] = profile_meta.get("version", "1.0.0")
        profile_option = self._get_profile_option(active_profile)
        if (
            profile_option is not None
            and profile_option.profile_type == PROFILE_TYPE_STRATEGY_VERSION
            and profile_option.source_version_id is not None
            and type(profile_option.advice_contract_snapshot)
            is StrategyAdviceContractSnapshot
            and type(self.selected_advice_contract_snapshot)
            is StrategyAdviceContractSnapshot
            and self.selected_advice_contract_snapshot.strategy_version_id
            == profile_option.source_version_id
            and self.selected_advice_contract_snapshot.contract_sha256
            == profile_option.advice_contract_snapshot.contract_sha256
            and self.current_profile == active_profile
        ):
            advice_contract_snapshot = self.selected_advice_contract_snapshot
    scope_input = getattr(self, "research_scope_input", None)
    scope_text = scope_input.text().strip() if scope_input is not None else ""
    universe = tuple(dict.fromkeys(re.split(r"[\s,，]+", scope_text))) if scope_text else None
    try:
        request = RecommendationExecutionRequest(
            config,
            universe=universe,
            advice_contract_snapshot=advice_contract_snapshot,
        )
    except ValueError as exc:
        _rec_mod.QMessageBox.warning(self, "研究範圍錯誤", str(exc))
        return

    # 檢查配置有效性
    validation_error = request.validation_error()
    if validation_error:
        _rec_mod.QMessageBox.warning(self, "配置錯誤", validation_error)
        return

    # 失效任何仍在 Qt event queue 中、但已完成 native thread 的舊讀取訊號。
    self._saved_result_load_generation = getattr(
        self, "_saved_result_load_generation", 0
    ) + 1

    try:
        policy_snapshot = self._personal_policy_for_invocation()
        invocation_service = self.recommendation_service.with_personal_use_policy(
            policy_snapshot
        )
        if (
            getattr(policy_snapshot, "mode", None)
            == "personal_calibrated_probability"
            and not self._personal_policy_source_is_verified(
                policy_snapshot,
                service_override=invocation_service,
            )
        ):
            raise ValueError(
                "個人來源資料庫與實際推薦服務不一致，或檔案身分已變更"
            )
    except Exception as exc:
        _rec_mod.QMessageBox.warning(
            self,
            "個人模式尚未就緒",
            "本次推薦未啟動，個人設定或候選身分無法重新驗證。"
            "請檢查本機設定與候選狀態後重試。\n"
            f"{exc}",
        )
        return

    # 禁用執行按鈕
    self.execute_btn.setEnabled(False)
    self.execute_btn.setText("分析中...")

    previous_read_model = getattr(self, "current_read_model", None)
    previous_execution = getattr(self, "current_execution", None)
    previous_result = previous_read_model or previous_execution
    previous_result_id = (
        previous_read_model.result_id
        if previous_read_model is not None
        else previous_execution.result_id
        if previous_execution is not None
        else ""
    )
    self.result_status_label.setText(
        "正在分析：完成後會先顯示結果數量、資料品質與風險限制。"
        + (f"目前保留上一筆結果 {previous_result_id}。" if previous_result else "")
    )
    self._invalidate_personal_model_assessment_for_new_run()

    self._begin_execution_status()

    # 顯示進度條
    self.progress_bar.setVisible(True)
    self.progress_bar.setValue(0)
    self.progress_label.setVisible(True)
    self.progress_label.setText("準備開始分析...")

    # 既有 last-good execution、read model、表格與選取列持續可用；
    # 新請求只有收到同 generation 的 completed execution 後才會套用。
    self._execution_generation = getattr(self, "_execution_generation", 0) + 1
    generation = self._execution_generation

    def recommendation_task(progress_callback=None, cancel_callback=None):
        """推薦分析任務（支持詳細進度與合作式取消）。"""
        return request.execute(
            invocation_service,
            progress_callback,
            cancellation_callback=cancel_callback,
            detailed_progress=True,
        )

    # 創建 Worker
    self.worker = ProgressTaskWorker(recommendation_task)
    self.worker.execution_generation = generation
    self.worker.progress.connect(self._on_progress)
    self.worker.finished.connect(self._on_recommendation_finished)
    self.worker.error.connect(self._on_recommendation_error)
    self.worker.cancelled.connect(self._on_recommendation_cancelled)
    if (
        getattr(policy_snapshot, "mode", None)
        == "personal_calibrated_probability"
        and not self._personal_policy_source_is_verified(
            policy_snapshot,
            service_override=invocation_service,
        )
    ):
        self.worker = None
        self.execute_btn.setEnabled(True)
        self.execute_btn.setText("執行推薦分析")
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        self._finish_execution_status("來源變更，未啟動")
        self.result_status_label.setText(
            "個人模型來源在啟動前已變更；推薦未啟動。請重新檢查指定來源。"
        )
        _rec_mod.QMessageBox.warning(
            self,
            "個人來源已變更",
            "個人模型來源與本次推薦 runtime DB 不再一致；本次推薦未啟動。",
        )
        return
    self.worker.start()


def on_recommendation_finished(
    self,
    execution: RecommendationExecution,
    generation: int | None = None,
):
    """只套用同一 worker 的 completed sealed execution。"""

    if not self._signal_generation_is_current(generation):
        return
    self._complete_personal_policy_one_shot()
    if type(execution) is not RecommendationExecution:
        self._on_recommendation_error(
            "推薦 worker 未回傳 RecommendationExecution。", generation=generation
        )
        return
    if execution.status is ExecutionStatus.CANCELLED:
        self._on_recommendation_cancelled(generation=generation)
        return
    if execution.status is ExecutionStatus.FAILED:
        self._on_recommendation_error(
            execution.failure_reason or "推薦 execution 失敗。",
            generation=generation,
        )
        return
    # 取消請求與 finished signal 可能在 Qt queued delivery 期間競速；
    # 一旦使用者已要求取消，結果不得在畫面上套用。
    if getattr(self, "_execution_cancel_requested", False):
        self._on_recommendation_cancelled(generation=generation)
        return
    finish_status = getattr(self, "_finish_execution_status", None)
    if callable(finish_status):
        finish_status("已完成", message="分析完成", percentage=100)
    # 恢復按鈕
    self.execute_btn.setEnabled(True)
    self.execute_btn.setText("執行推薦分析")
    cancel_button = getattr(self, "cancel_execution_btn", None)
    if cancel_button is not None:
        cancel_button.setVisible(False)

    # 隱藏進度條
    self.progress_bar.setVisible(False)
    self.progress_label.setVisible(False)

    previous_stock_code = self._selected_stock_code()
    self.current_execution = execution
    if hasattr(self, "conditions_dirty_indicator"):
        self.conditions_dirty_indicator.hide()
    self._update_company_source_snapshot_display(execution)
    self.current_read_model = None
    self.current_save_receipt = None
    self._loaded_saved_result_identity = None
    self._sync_saved_research_handoff_button()
    self._pending_save_receipt = None
    self._pending_save_metadata = None
    # 只有 verified canonical readback 才能進入持久化來源欄位。
    self.current_result_id = ""
    self._refresh_personal_prediction_capture_controls()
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
    recommendations = execution.items
    self._update_research_context_banner()

    # 顯示結果
    if not recommendations:
        empty_message = recommendation_empty_state_message(execution)
        screening_rows = _screening_only_result_rows(execution)
        self.result_title_label.setText(
            "篩選紀錄／未入選（僅研究，不代表推薦）"
            if screening_rows
            else "推薦結果與風險判讀"
        )
        self.save_result_btn.setText(
            "保存篩選紀錄" if screening_rows else "保存推薦結果"
        )
        self.recommendations_model = PandasTableModel(
            pd.DataFrame(screening_rows)
        )
        self._install_recommendation_results_model(self.recommendations_model)
        self._reserve_recommendation_table_rows()
        self._connect_result_table_interactions()
        if previous_stock_code:
            for row_number, code in enumerate(
                self.recommendations_model.getDataFrame().get("證券代號", ())
            ):
                if str(code).strip() == previous_stock_code:
                    self.results_table.selectRow(row_number)
                    break
        self._configure_recommendation_result_columns()
        self._reserve_recommendation_table_rows()
        self.stock_research_btn.setVisible(bool(screening_rows))
        self.stock_research_btn.setText(
            "研究未入選股票" if screening_rows else "查看個股研究"
        )
        self.stock_research_btn.setEnabled(False)
        if screening_rows:
            self.progress_label.setText(
                f"篩選紀錄 {len(screening_rows)} 筆；未入選，僅供個股研究。"
            )
            self.progress_label.setVisible(True)
            self.result_status_label.setText(
                f"本次執行沒有推薦列；以下 {len(screening_rows)} 筆為同次封存的"
                "篩選紀錄／未入選，僅供研究，不代表推薦。"
            )
        else:
            self.result_status_label.setText(
                f"結果未就緒：{empty_message}沒有結果不等於策略有效或失效。"
            )
        self.research_actions_toggle.setVisible(False)
        self.research_actions_toggle.setChecked(False)
        self.research_actions_widget.setVisible(False)
        self.save_result_btn.setVisible(bool(screening_rows and self.config))
        self._update_watchlist_action_state()
        self.send_to_backtest_btn.setVisible(False)
        self.send_profile_to_portfolio_backtest_btn.setVisible(False)
        self.export_report_btn.setVisible(False)
        self._apply_responsive_layout(force=True)
        _rec_mod.QMessageBox.information(
            self,
            "篩選紀錄／未入選" if screening_rows else "分析完成",
            (
                f"以下 {len(screening_rows)} 筆是同次執行保存的篩選紀錄，"
                "目前沒有推薦列。列出未入選股票只供個股研究，不代表推薦。"
                if screening_rows
                else empty_message
            ),
        )
        return

    # 轉換為 DataFrame
    self.result_title_label.setText("推薦結果與風險判讀")
    self.save_result_btn.setText("保存推薦結果")
    ml_status = execution.ml_availability.status.value
    data = [
        recommendation_item_to_view_row(
            item,
            ml_status=ml_status,
        )
        for item in recommendations
    ]
    df = pd.DataFrame(data)

    # 設置模型
    self.recommendations_model = _recommendation_results_table_model(df)
    self._install_recommendation_results_model(self.recommendations_model)
    self._reserve_recommendation_table_rows()

    if previous_stock_code:
        for row_number, code in enumerate(df.get("證券代號", ())):
            if str(code).strip() == previous_stock_code:
                self.results_table.selectRow(row_number)
                break

    self._connect_result_table_interactions()

    # 調整列寬
    self._configure_recommendation_result_columns()
    self._reserve_recommendation_table_rows()

    # 顯示統計信息
    self.progress_label.setText(f"找到 {len(recommendations)} 支推薦股票")
    self.progress_label.setVisible(True)
    self.result_status_label.setText(
        f"{status_label(execution.status, dimension='research')}；找到 {len(recommendations)} 支推薦股票；"
        f"ML來源：{status_label(ml_status)}。"
        "選取一列查看完整理由、風險與該股來源證據，再決定是否保存或加入觀察清單。"
    )
    self.result_status_label.setToolTip(
        f"{status_detail(execution.status, dimension='research')}；ML來源：{status_detail(ml_status)}"
    )

    # 顯示按鈕
    self._update_watchlist_action_state()
    if self.config:
        self.save_result_btn.setVisible(True)
    # 一鍵送回測按鈕（只要有推薦結果就顯示）
    self.send_to_backtest_btn.setVisible(True)
    self.send_profile_to_portfolio_backtest_btn.setVisible(True)
    self.export_report_btn.setVisible(True)
    self.stock_research_btn.setVisible(True)
    self.stock_research_btn.setEnabled(False)
    self.research_actions_toggle.setVisible(True)
    self.research_actions_toggle.setChecked(False)
    self.research_actions_widget.setVisible(False)
    self._refresh_personal_choice_controls()
    self._apply_responsive_layout(force=True)


def on_recommendation_error(
    self,
    error_msg: str,
    generation: int | None = None,
):
    """推薦分析出錯"""
    if not self._signal_generation_is_current(generation):
        return
    self._complete_personal_policy_one_shot()
    finish_status = getattr(self, "_finish_execution_status", None)
    if callable(finish_status):
        finish_status("失敗")
    # 恢復按鈕
    self.execute_btn.setEnabled(True)
    self.execute_btn.setText("執行推薦分析")
    cancel_button = getattr(self, "cancel_execution_btn", None)
    if cancel_button is not None:
        cancel_button.setVisible(False)

    # 隱藏進度條
    self.progress_bar.setVisible(False)
    self.progress_label.setVisible(False)

    calendar_blocked = any(code in error_msg for code in (
        "natural_market_official_calendar_unverified",
        "natural_market_official_calendar_unavailable",
    ))
    self.result_status_label.setText(
        "分析未完成：官方交易日曆無法核驗；沒有套用部分結果。"
        if calendar_blocked else
        "分析未完成：沒有套用部分結果。請檢查資料日期、標的與篩選條件後再試；"
        "完整錯誤可在詳細資訊中查看。"
    )
    if not self._current_items():
        self.research_actions_toggle.setVisible(False)
        self.research_actions_toggle.setChecked(False)
        self.research_actions_widget.setVisible(False)

    # 判斷是否為 UniverseTooSmall 錯誤
    if "eligible universe too small" in error_msg:
        try:
            import re
            match = re.search(r"actual=(\d+),\s*minimum=(\d+)", error_msg)
            if match:
                actual = match.group(1)
                minimum = match.group(2)
                _rec_mod.QMessageBox.warning(
                    self,
                    "個股合格母體不足",
                    f"在當前策略篩選條件下，合格的個股母體數量為 {actual} 檔，低於設定的最低限制 {minimum} 檔。\n\n"
                    f"為確保百分位排名計算的統計嚴謹性，系統已拒絕執行且沒有自動降級。\n\n"
                    f"建議：\n"
                    f"1. 放寬篩選條件（例如：降低最小漲幅、調降成交量比率）\n"
                    f"2. 在「排名門檻」中降低「最小母體數」"
                )
                return
        except Exception as e:
            print(f"[RecommendationView] 解析 UniverseTooSmall 錯誤訊息失敗: {e}")

    # 將白話原因放在主訊息，保留原始例外於 _rec_mod.QMessageBox detailedText。
    display_msg = error_msg[:500] + "..." if len(error_msg) > 500 else error_msg
    error_box = _rec_mod.QMessageBox(self)
    error_box.setIcon(_rec_mod.QMessageBox.Critical)
    error_box.setWindowTitle("推薦分析未完成")
    error_box.setText(
        "官方交易日曆無法核驗，尚不能確認本次推薦所需的交易日。\n"
        "推薦分析已停止，沒有套用部分結果。"
        if calendar_blocked else
        "推薦分析沒有完成，因此沒有套用部分結果。\n"
        f"目前可見原因：{display_msg}"
    )
    error_box.setInformativeText(
        "三個預設策略共用交易日曆；切換策略或放寬選股條件不會解除此問題。\n"
        "請核對已保存的官方日曆來源、覆蓋日期與有效期限；"
        "缺件或過期時需更新原來源。完整原因請展開「詳細資訊」。"
        if calendar_blocked else
        "請檢查資料日期、標的與必要欄位後再試；完整技術細節請展開「詳細資訊」。"
    )
    error_box.setDetailedText(str(error_msg))
    error_box.exec()
