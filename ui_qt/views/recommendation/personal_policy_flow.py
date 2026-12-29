"""RecommendationView 個人使用政策、來源時間綁定檢查與歷史清單流程。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import ui_qt.views.recommendation_view as _rec_mod

from ui_qt.workers.task_worker import ProgressTaskWorker, TaskWorker
from ui_qt.views.recommendation_view import (
    _PERSONAL_SOURCE_TIME_BASIS,
    _candidate_entry_has_source_time_binding,
    _candidate_pins,
    _dto_mapping,
    _load_personal_policy_history,
    _personal_policy_schema,
    _personal_source_file_binding,
    _personal_source_time_trust,
)

def personal_runtime_database_binding(
    self,
    service_override: object | None = None,
) -> tuple[str, tuple[int, int]]:
    """驗證畫面、推薦服務與其預設歷史來源共用同一個 SQLite。"""

    service = (
        service_override
        if service_override is not None
        else getattr(self, "recommendation_service", None)
    )
    view_config = getattr(self, "config", None)
    service_config = getattr(service, "config", None)
    if view_config is None or service_config is None:
        raise ValueError("個人校準無法確認畫面與推薦服務的資料庫設定")

    references: list[tuple[str, object]] = [
        ("畫面設定", getattr(view_config, "db_file", None)),
        ("推薦服務設定", getattr(service_config, "db_file", None)),
    ]
    from app_module.recommendation_market_data_provider import (
        DefaultRecommendationMarketDataProvider,
    )
    from data_module.recommendation_input_providers import (
        HistoricalRecommendationMarketFrameProvider,
    )

    preparer = getattr(service, "recommendation_input_preparer", None)
    historical_provider = getattr(preparer, "historical_market_provider", None)
    if type(historical_provider) is not HistoricalRecommendationMarketFrameProvider:
        raise ValueError("推薦服務沒有可核對的歷史特徵來源")
    historical_config = getattr(historical_provider, "config", None)
    if historical_config is None:
        raise ValueError("歷史特徵來源沒有可核對的資料庫設定")
    references.append(
        ("歷史特徵來源", getattr(historical_config, "db_file", None))
    )

    market_provider = getattr(service, "market_data_provider", None)
    if type(market_provider) is not DefaultRecommendationMarketDataProvider:
        raise ValueError("自訂推薦行情來源沒有可驗證的個人模型來源契約")
    market_config = getattr(market_provider, "config", None)
    if market_config is not None:
        references.append(("推薦行情來源", getattr(market_config, "db_file", None)))
    else:
        raise ValueError("預設推薦行情來源沒有可核對的資料庫設定")

    # 若未來 composition 增加獨立模型特徵 provider，沒有明確 DB 身分時拒絕
    # 個人模型模式；一般規則模式不會呼叫此檢查。
    for owner_name, owner in (
        ("推薦服務", service),
        ("推薦輸入準備器", preparer),
    ):
        if owner is None:
            continue
        for attribute in ("model_feature_provider", "calibration_feature_provider"):
            feature_provider = getattr(owner, attribute, None)
            if feature_provider is None:
                continue
            if type(feature_provider) is not HistoricalRecommendationMarketFrameProvider:
                raise ValueError(
                    f"{owner_name}使用無法核對資料來源的自訂模型特徵 provider"
                )
            feature_config = getattr(feature_provider, "config", None)
            feature_db = getattr(feature_config, "db_file", None)
            if feature_db is None:
                raise ValueError(
                    f"{owner_name}的自訂模型特徵來源沒有可驗證的資料庫路徑"
                )
            references.append((f"{owner_name}模型特徵來源", feature_db))

    bindings = [
        (label, *_personal_source_file_binding(path_value))
        for label, path_value in references
    ]
    if not bindings:
        raise ValueError("推薦服務沒有可驗證的資料庫來源")
    canonical_path, identity = bindings[0][1], bindings[0][2]
    for label, path, path_identity in bindings[1:]:
        if path != canonical_path or path_identity != identity:
            raise ValueError(
                f"{label}與個人來源資料庫不一致；請使用本次推薦實際設定的 SQLite"
            )
    return canonical_path, identity


def sync_personal_policy_controls(self) -> None:
    combo = getattr(self, "personal_policy_mode_combo", None)
    status = getattr(self, "personal_policy_status_label", None)
    confirm = getattr(self, "personal_policy_confirm_button", None)
    trust_confirmation = getattr(self, "personal_source_time_trust_checkbox", None)
    if combo is None or status is None:
        return
    policy = self._personal_use_policy
    mode = getattr(policy, "mode", "rule_only")
    proposal = self._personal_source_time_proposal
    proposal_matches = self._personal_source_proposal_matches_selection(proposal)
    source_verified = self._personal_policy_source_is_verified(policy)
    if self._personal_policy_load_error:
        text = (
            "個人設定檔無法驗證；推薦目前會暫停。"
            + self._personal_policy_load_error
            + "。可明確選擇只對下一次分析使用未持久化規則模式；原設定檔會保留不動。"
        )
    elif getattr(policy, "revision", 0) == 0:
        text = (
            "尚未保存個人設定；本次使用未持久化的規則模式。"
            "只有按下「確認並保存設定」才會寫入本機設定。"
        )
    else:
        text = (
            f"已確認個人模式：{mode}｜版本 {policy.revision}｜"
            f"範圍 {policy.scope_id}。每次分析會保存同次設定快照。"
        )
        candidate = getattr(policy, "candidate", None)
        if candidate is not None:
            text += f"｜候選 {candidate.candidate_id}"
        if mode == "personal_calibrated_probability":
            text += "候選身分仍會由每次執行的 consumer 再驗證。"
        trust = _personal_source_time_trust(policy)
        if trust is not None:
            saved_source_path = trust.get("source_database_path")
            text += (
                "此候選使用個人明示信任的來源時間綁定；這是研究限定，"
                "不代表官方歷史 PIT 驗證。"
            )
            if type(saved_source_path) is str:
                text += f"來源 DB：{saved_source_path}。"
    if proposal_matches:
        text += (
            "已檢查指定 SQLite 的來源時間綁定；此預覽尚未保存信任，"
            "且不代表官方歷史 PIT。"
        )
    if self.personal_policy_path is None:
        text += "目前未注入本機設定路徑，不能保存模式設定。"
    status.setText(text)
    summary = getattr(self, "personal_policy_summary_label", None)
    if summary is not None:
        if self._personal_policy_one_shot_rule_confirmed:
            summary_text = "規則排序｜僅本次已確認，未保存"
        elif self._personal_policy_load_error:
            summary_text = "設定無法驗證，推薦暫停；展開處理"
        elif getattr(policy, "revision", 0) == 0:
            summary_text = "規則排序｜尚未保存個人設定"
        else:
            mode_label = (
                "個人校準機率"
                if mode == "personal_calibrated_probability"
                else "規則排序"
            )
            summary_text = f"{mode_label}｜版本 {policy.revision}"
        summary.setText(summary_text)
        summary.setToolTip(text)
        summary.setAccessibleName(f"目前個人推薦模式：{summary_text}")
    one_shot = getattr(self, "personal_policy_one_shot_button", None)
    if one_shot is not None:
        one_shot.setVisible(bool(self._personal_policy_load_error))
        one_shot.setEnabled(
            bool(self._personal_policy_load_error)
            and not self._personal_policy_one_shot_rule_confirmed
        )
    source_check = getattr(self, "personal_source_time_check_button", None)
    if source_check is not None:
        source_check.setEnabled(
            bool(getattr(self, "personal_candidate_combo", None))
            and bool(self.personal_candidate_combo.currentData())
            and not (
                self._personal_candidate_worker is not None
                and self._personal_candidate_worker.isRunning()
            )
        )
    if confirm is not None:
        selected_mode = combo.currentData()
        if selected_mode == "rule_only":
            confirm.setText(
                "停用校準並保存規則模式"
                if mode != "rule_only"
                else "確認並保存規則模式"
            )
        elif selected_mode == "personal_calibrated_probability":
            confirm.setText("信任此來源並保存個人研究模式")
        model_item = combo.model().item(combo.findData("personal_calibrated_probability"))
        if model_item is not None:
            model_item.setEnabled(source_verified or proposal_matches)
        trust_confirmation_enabled = bool(proposal_matches)
        if trust_confirmation is not None:
            trust_confirmation.setEnabled(trust_confirmation_enabled)
        confirm.setEnabled(
            self.personal_policy_path is not None
            and not self._personal_policy_load_error
            and (
                combo.currentData() == "rule_only"
                or (
                    combo.currentData() == "personal_calibrated_probability"
                    and proposal_matches
                    and trust_confirmation is not None
                    and trust_confirmation.isChecked()
                )
            )
        )


def confirm_personal_use_policy(self) -> None:
    from app_module.recommendation.personal_use_policy import (
        RecommendationPersonalUseSelectionV2,
        RecommendationPersonalUseSelectionV1,
        load_personal_use_policy_snapshot,
        save_personal_use_policy_v2,
        save_personal_use_policy,
    )

    path = self.personal_policy_path
    if path is None:
        _rec_mod.QMessageBox.information(
            self,
            "尚未設定本機偏好路徑",
            "目前只能使用未持久化的規則模式。請由主視窗注入本機設定路徑後再保存。",
        )
        return
    mode = self.personal_policy_mode_combo.currentData()
    current = self._personal_use_policy
    expected_revision = int(getattr(current, "revision", 0))
    is_v2 = _personal_policy_schema(current) == "recommendation-personal-use-policy.v2"
    if mode == "personal_calibrated_probability":
        proposal = self._personal_source_time_proposal
        if (
            proposal is None
            or not self._personal_source_proposal_matches_selection(proposal)
            or not self.personal_source_time_trust_checkbox.isChecked()
        ):
            _rec_mod.QMessageBox.information(
                self,
                "尚未確認指定來源",
                "請選取候選、明確輸入來源 SQLite 路徑，檢查來源時間綁定，"
                "再勾選信任聲明後保存。這不代表官方歷史 PIT 驗證。",
            )
            return
        selection = RecommendationPersonalUseSelectionV2(
            scope_id=str(getattr(current, "scope_id", "technical_analysis_local")),
            mode=str(mode),
            source_time_binding=proposal,
        )
        try:
            saved = save_personal_use_policy_v2(
                path,
                selection,
                expected_revision=expected_revision,
            )
            readback = load_personal_use_policy_snapshot(path)
            if (
                getattr(readback, "revision", None) != saved.revision
                or getattr(readback, "policy_sha256", None) != saved.policy_sha256
            ):
                raise ValueError("V2 政策保存後讀回的 revision/hash 不一致")
            readback_trust = _personal_source_time_trust(readback)
            if (
                readback_trust is None
                or not self._personal_source_matches_runtime(
                    readback_trust.get("source_database_path"),
                    readback_trust.get("file_identity"),
                )
                or not self._personal_source_matches_runtime(
                    getattr(proposal, "source_database_path", None),
                    _dto_mapping(proposal).get("file_identity"),
                )
            ):
                raise ValueError(
                    "保存後來源 DB 路徑或檔案身分已改變；未啟用個人校準"
                )
            self._personal_use_policy = readback
            self._personal_source_database_saved_path = str(
                getattr(proposal, "source_database_path")
            )
            self._personal_source_time_proposal = None
            self.personal_source_time_trust_checkbox.setChecked(False)
            self._personal_candidate = None
            self._personal_source_time_verified_entry = None
            self._personal_source_time_verified_policy_identity = None
            self._personal_policy_load_error = ""
            self.personal_policy_status_label.setText(
                "V2 個人研究設定已以 CAS 保存。現在重新讀取政策 bytes，"
                "並以相同明示 SQLite 路徑重驗來源；完成前不會啟用個人校準機率。"
                "此設定不代表官方歷史 PIT 驗證。"
            )
            self._sync_personal_policy_controls()
            self._start_saved_personal_source_time_revalidation(
                source_database_path=self._personal_source_database_saved_path,
                candidate_root=str(getattr(proposal.candidate, "candidate_root")),
            )
        except Exception as exc:
            _rec_mod.QMessageBox.warning(
                self,
                "個人研究設定讀回未完成",
                "沒有啟用個人校準模式。若 CAS 寫入已完成，請重新載入設定並重新檢查來源；"
                f"\n{type(exc).__name__}: {exc}",
            )
        return
    elif mode != "rule_only":
        return
    try:
        if is_v2:
            self._personal_use_policy = save_personal_use_policy_v2(
                path,
                RecommendationPersonalUseSelectionV2(
                    scope_id=str(getattr(current, "scope_id", "technical_analysis_local")),
                    mode="rule_only",
                ),
                expected_revision=expected_revision,
            )
            self._personal_source_database_saved_path = ""
            self._personal_source_time_proposal = None
            self._personal_source_time_verified_entry = None
            self._personal_candidate = None
            self._personal_source_time_verified_policy_identity = None
            self.personal_source_database_input.clear()
        else:
            self._personal_use_policy = save_personal_use_policy(
                path,
                RecommendationPersonalUseSelectionV1(
                    scope_id=str(getattr(current, "scope_id", "technical_analysis_local")),
                    mode="rule_only",
                ),
                expected_revision=expected_revision,
            )
        self._personal_policy_load_error = ""
        self._sync_personal_policy_controls()
        self.personal_policy_status_label.setText(
            "校準模式已停用；下一次推薦使用已保存的規則模式（rule_only）個人紀錄。"
            "若原設定是 V2，該 CAS revision 也清除了個人來源信任與候選綁定；"
            "不會改變全域模型設定。"
        )
    except Exception as exc:
        _rec_mod.QMessageBox.warning(
            self,
            "個人設定未保存",
            f"本機設定沒有被覆寫；請重新載入並確認目前版本。\n{exc}",
        )


def inspect_personal_source_time_binding(self) -> None:
    from app_module.recommendation.personal_use_policy import (
        load_personal_use_policy_snapshot,
    )

    candidate_root = self.personal_candidate_combo.currentData()
    if not candidate_root:
        self.personal_source_time_status_label.setText(
            "請先從候選清冊選取一個候選；目前沒有模型候選被信任。"
        )
        return
    worker = self._personal_candidate_worker
    if worker is not None and worker.isRunning():
        worker.cancel(cooperative=True, wait=False)
        self.personal_source_time_status_label.setText(
            "正在取消前一項候選檢查；未完成結果不會作為來源信任。"
        )
        return
    try:
        source_database_path = self._selected_personal_source_database_path()
        if not self._personal_source_matches_runtime(source_database_path):
            raise ValueError(
                "指定 SQLite 與本次推薦畫面／服務的 runtime DB 不一致"
            )
        if self.personal_policy_path is None or not self.personal_policy_path.exists():
            saved_policy = None
        else:
            saved_policy = load_personal_use_policy_snapshot(
                self.personal_policy_path
            )
        saved_candidate = getattr(saved_policy, "candidate", None)
        trust = (
            _personal_source_time_trust(saved_policy)
            if saved_policy is not None
            else None
        )
        verify_saved_binding = (
            saved_policy is not None
            and _personal_policy_schema(saved_policy)
            == "recommendation-personal-use-policy.v2"
            and getattr(saved_policy, "mode", None)
            == "personal_calibrated_probability"
            and saved_candidate is not None
            and Path(saved_candidate.candidate_root).resolve(strict=True)
            == Path(str(candidate_root)).resolve(strict=True)
            and trust is not None
            and type(trust.get("source_database_path")) is str
            and Path(str(trust.get("source_database_path"))).resolve(strict=True)
            == Path(source_database_path).resolve(strict=True)
            and self._personal_source_matches_runtime(
                trust.get("source_database_path"), trust.get("file_identity")
            )
        )
        roots = self._personal_candidate_inventory_roots()
    except Exception as exc:
        self.personal_source_time_status_label.setText(
            f"無法檢查指定來源：{type(exc).__name__}: {exc}"
        )
        return

    self._personal_source_time_proposal = None
    self._personal_source_time_verified_entry = None
    self._personal_source_time_verified_policy_identity = None
    self._personal_candidate = None
    self.personal_source_time_trust_checkbox.setChecked(False)
    self._sync_personal_policy_controls()
    self.personal_source_time_check_button.setEnabled(False)
    self.personal_source_time_status_label.setText(
        "正在唯讀驗證明示 SQLite 來源與候選 lineage…"
    )
    self._personal_candidate_worker_generation += 1
    generation = self._personal_candidate_worker_generation

    def task(progress_callback=None, cancellation_callback=None):
        from app_module.recommendation.personal_candidate_inventory import (
            inspect_personal_calibration_candidate,
            inspect_personal_source_time_binding,
        )

        def report(progress):
            total = progress.total
            percentage = (
                0
                if total is None or total <= 0
                else min(99, int(progress.completed * 100 / total))
            )
            progress_callback(
                "重驗已保存來源綁定" if verify_saved_binding else "檢查指定來源時間",
                percentage,
            )

        if verify_saved_binding:
            assert saved_policy is not None
            result = inspect_personal_calibration_candidate(
                candidate_root=str(candidate_root),
                source_database_path=source_database_path,
                personal_use_policy=saved_policy,
                **roots,
                progress_callback=report,
                cancellation_requested=cancellation_callback,
            )
            return {
                "kind": "verified",
                "candidate_root": str(candidate_root),
                "source_database_path": source_database_path,
                "policy_revision": saved_policy.revision,
                "policy_sha256": saved_policy.policy_sha256,
                "result": result,
            }
        proposal = inspect_personal_source_time_binding(
            candidate_root=str(candidate_root),
            source_database_path=source_database_path,
            **roots,
            progress_callback=report,
            cancellation_requested=cancellation_callback,
        )
        return {
            "kind": "proposal",
            "candidate_root": str(candidate_root),
            "source_database_path": source_database_path,
            "result": proposal,
        }

    worker = ProgressTaskWorker(task)
    self._personal_candidate_worker = worker
    worker.progress.connect(self._on_personal_candidate_inventory_progress)
    worker.finished.connect(
        lambda result, token=generation: self._on_personal_source_time_binding_checked(
            token, result
        )
    )
    worker.error.connect(
        lambda message, token=generation: self._on_personal_source_time_binding_error(
            token, message
        )
    )
    worker.cancelled.connect(
        lambda token=generation: self._on_personal_source_time_binding_cancelled(
            token
        )
    )
    worker.start()


def start_saved_personal_source_time_revalidation(
    self,
    *,
    source_database_path: str,
    candidate_root: str,
) -> None:
    from app_module.recommendation.personal_use_policy import (
        load_personal_use_policy_snapshot,
    )
    from app_module.recommendation.personal_candidate_inventory import (
        inspect_personal_calibration_candidate,
    )

    if self.personal_policy_path is None:
        return
    try:
        policy = load_personal_use_policy_snapshot(self.personal_policy_path)
        if (
            _personal_policy_schema(policy)
            != "recommendation-personal-use-policy.v2"
            or getattr(policy, "mode", None)
            != "personal_calibrated_probability"
        ):
            raise ValueError("讀回政策不是已保存的 V2 個人校準模式")
        trust = _personal_source_time_trust(policy)
        if (
            trust is None
            or not self._personal_source_matches_runtime(
                source_database_path, trust.get("file_identity")
            )
            or not self._personal_source_matches_runtime(
                trust.get("source_database_path"), trust.get("file_identity")
            )
            or Path(str(trust.get("source_database_path"))).resolve(strict=True)
            != Path(source_database_path).resolve(strict=True)
        ):
            raise ValueError(
                "保存的來源 DB 與目前推薦服務的 runtime DB 不一致；請重新檢查來源"
            )
        roots = self._personal_candidate_inventory_roots()
    except Exception as exc:
        self.personal_source_time_status_label.setText(
            f"設定讀回後無法重驗來源：{type(exc).__name__}: {exc}"
        )
        return

    self._personal_candidate = None
    self._personal_source_time_verified_entry = None
    self.personal_source_time_check_button.setEnabled(False)
    self.personal_source_time_status_label.setText(
        "V2 已保存；正在從已保存的政策 bytes 重新驗證來源 DB 與候選。"
    )
    self._personal_candidate_worker_generation += 1
    generation = self._personal_candidate_worker_generation

    def task(progress_callback=None, cancellation_callback=None):
        def report(progress):
            total = progress.total
            percentage = (
                0
                if total is None or total <= 0
                else min(99, int(progress.completed * 100 / total))
            )
            progress_callback("保存後重新驗證", percentage)

        entry = inspect_personal_calibration_candidate(
            candidate_root=candidate_root,
            source_database_path=source_database_path,
            personal_use_policy=policy,
            **roots,
            progress_callback=report,
            cancellation_requested=cancellation_callback,
        )
        return {
            "kind": "verified",
            "candidate_root": candidate_root,
            "source_database_path": source_database_path,
            "policy_revision": policy.revision,
            "policy_sha256": policy.policy_sha256,
            "result": entry,
        }

    worker = ProgressTaskWorker(task)
    self._personal_candidate_worker = worker
    worker.progress.connect(self._on_personal_candidate_inventory_progress)
    worker.finished.connect(
        lambda result, token=generation: self._on_personal_source_time_binding_checked(
            token, result
        )
    )
    worker.error.connect(
        lambda message, token=generation: self._on_personal_source_time_binding_error(
            token, message
        )
    )
    worker.cancelled.connect(
        lambda token=generation: self._on_personal_source_time_binding_cancelled(
            token
        )
    )
    worker.start()


def on_personal_source_time_binding_checked(
    self,
    generation: int,
    result: dict[str, Any],
) -> None:
    if generation != self._personal_candidate_worker_generation:
        return
    self._personal_candidate_worker = None
    self.personal_source_time_check_button.setEnabled(True)
    try:
        same_candidate = (
            Path(str(result.get("candidate_root"))).resolve(strict=True)
            == Path(str(self.personal_candidate_combo.currentData())).resolve(
                strict=True
            )
        )
        same_database = (
            Path(str(result.get("source_database_path"))).resolve(strict=True)
            == Path(self._safe_current_personal_source_database_path()).resolve(
                strict=True
            )
            and self._personal_source_matches_runtime(
                result.get("source_database_path")
            )
        )
    except (OSError, RuntimeError, ValueError):
        same_candidate = False
        same_database = False
    if not same_candidate or not same_database:
        self._clear_personal_source_time_preview()
        self.personal_source_time_status_label.setText(
            "檢查期間候選或來源路徑已變更；結果已丟棄，請重新檢查。"
        )
        return
    kind = result.get("kind")
    entry = result.get("result")
    if kind == "proposal":
        proposal_payload = _dto_mapping(entry)
        if not self._personal_source_matches_runtime(
            proposal_payload.get("source_database_path"),
            proposal_payload.get("file_identity"),
        ):
            self._clear_personal_source_time_preview()
            self.personal_source_time_status_label.setText(
                "檢查完成時 runtime DB 或檔案身分已變更；結果已丟棄，請重新檢查。"
            )
            return
        self._personal_source_time_proposal = entry
        self._personal_source_time_verified_entry = None
        self._personal_candidate = None
        self.personal_source_time_trust_checkbox.setChecked(False)
        proposal = _dto_mapping(entry)
        candidate = _candidate_pins(proposal.get("candidate"))
        scope = _dto_mapping(proposal.get("replay_scope"))
        symbols = scope.get("symbols", ())
        dates = scope.get("decision_dates", ())
        dataset_ids = scope.get("dataset_ids", ())
        identity = _dto_mapping(proposal.get("file_identity"))

        def display_values(value: object) -> str:
            if not isinstance(value, (tuple, list)):
                return "格式無效"
            return ",".join(str(item) for item in value)

        candidate_summary = "；".join(
            f"{key}={candidate.get(key, '未知')}"
            for key in (
                "candidate_id",
                "candidate_root",
                "candidate_json_sha256",
                "candidate_manifest_hash",
                "candidate_artifact_hash",
                "candidate_freeze_hash",
                "dataset_hash",
            )
        )
        scope_summary = (
            f"datasets={display_values(dataset_ids)}；"
            f"decision_dates={display_values(dates)}；"
            f"symbols={display_values(symbols)}；"
            f"samples={scope.get('sample_count', '未知')}"
        )
        self.personal_source_time_status_label.setText(
            "來源時間預覽（尚未授予信任）\n"
            f"source_database_path={proposal.get('source_database_path', '未知')}\n"
            f"file_identity={identity.get('device', '?')}/{identity.get('inode', '?')}；"
            f"size_bytes={proposal.get('source_database_size_bytes', '未知')}（僅診斷）\n"
            f"source_slice_sha256={proposal.get('source_slice_sha256', '未知')}\n"
            f"{scope_summary}\n候選 pins：{candidate_summary}\n"
            f"basis={proposal.get('basis', '未知')}；"
            f"research_only={proposal.get('research_only')}；"
            f"official_historical_pit_verified="
            f"{proposal.get('official_historical_pit_verified')}。\n"
            "請核對指定 DB、資料範圍與候選 pins；勾選明確信任聲明後才會保存。"
        )
    elif kind == "verified":
        from app_module.recommendation.personal_use_policy import (
            load_personal_use_policy_snapshot,
        )

        current = None
        try:
            if self.personal_policy_path is None:
                raise ValueError("未設定個人政策保存路徑")
            current = load_personal_use_policy_snapshot(self.personal_policy_path)
            same_policy = (
                current.revision == result.get("policy_revision")
                and current.policy_sha256 == result.get("policy_sha256")
            )
        except Exception:
            same_policy = False
        candidate = getattr(entry, "candidate", None)
        trust = (
            _personal_source_time_trust(current)
            if current is not None
            else None
        )
        candidate_root_matches = False
        trust_path_matches = False
        if candidate is not None:
            try:
                candidate_root_matches = (
                    Path(candidate.candidate_root).resolve(strict=True)
                    == Path(str(result.get("candidate_root"))).resolve(strict=True)
                )
                trust_path_matches = (
                    trust is not None
                    and type(trust.get("source_database_path")) is str
                    and Path(str(trust.get("source_database_path"))).resolve(
                        strict=True
                    )
                    == Path(str(result.get("source_database_path"))).resolve(
                        strict=True
                    )
                    and self._personal_source_matches_runtime(
                        trust.get("source_database_path"),
                        trust.get("file_identity"),
                    )
                )
            except (AttributeError, OSError, RuntimeError, ValueError):
                candidate_root_matches = False
                trust_path_matches = False
        valid_entry = (
            same_policy
            and current is not None
            and _personal_policy_schema(current)
            == "recommendation-personal-use-policy.v2"
            and getattr(current, "mode", None)
            == "personal_calibrated_probability"
            and getattr(entry, "status", None)
            == "metadata_pinned_pending_runtime_validation"
            and candidate is not None
            and _candidate_pins(candidate)
            == _candidate_pins(getattr(current, "candidate", None))
            and trust is not None
            and _candidate_pins(trust.get("candidate"))
            == _candidate_pins(candidate)
            and trust.get("basis") == _PERSONAL_SOURCE_TIME_BASIS
            and trust.get("research_only") is True
            and trust.get("official_historical_pit_verified") is False
            and trust_path_matches
            and _candidate_entry_has_source_time_binding(entry)
            and candidate_root_matches
        )
        if valid_entry:
            self._personal_source_time_proposal = None
            self._personal_source_time_verified_entry = entry
            self._personal_source_time_verified_policy_identity = (
                int(result.get("policy_revision")),
                str(result.get("policy_sha256")),
            )
            self._personal_candidate_entry = entry
            self._personal_candidate = candidate
            self.personal_source_time_trust_checkbox.setChecked(False)
            self.personal_source_time_status_label.setText(
                f"已從政策 revision {result.get('policy_revision')} 與指定 SQLite 重新驗證候選。"
                "此為個人研究來源，不是官方歷史 PIT；執行時 consumer 仍會再次驗證。"
            )
        else:
            self._personal_source_time_proposal = None
            self._personal_source_time_verified_entry = entry
            self._personal_source_time_verified_policy_identity = None
            self._personal_candidate_entry = entry
            self._personal_candidate = None
            self.personal_source_time_status_label.setText(
                "已保存的來源綁定或政策 revision 無法重新驗證；個人校準未啟用。"
                f"狀態：{getattr(entry, 'status', 'unknown')}／"
                f"{getattr(entry, 'reason_code', 'source_time_binding_mismatch')}。"
            )
    else:
        self.personal_source_time_status_label.setText(
            "來源檢查回傳未知結果；沒有啟用個人校準。"
        )
    self._sync_personal_policy_controls()


def refresh_personal_policy_history(self) -> None:
    """在背景讀取已知封存 revisions；UI 不解析政策 JSON。"""

    combo = getattr(self, "personal_policy_history_combo", None)
    status = getattr(self, "personal_policy_history_status_label", None)
    refresh = getattr(self, "personal_policy_history_refresh_button", None)
    rollback = getattr(self, "personal_policy_rollback_button", None)
    if combo is None or status is None or refresh is None or rollback is None:
        return
    path = self.personal_policy_path
    if path is None:
        combo.clear()
        combo.setEnabled(False)
        refresh.setEnabled(False)
        rollback.setEnabled(False)
        status.setText("尚未注入本機政策路徑，無法讀取歷史版本。")
        return

    current_worker = self._personal_policy_history_worker
    if current_worker is not None and current_worker.isRunning():
        current_worker.cancel(cooperative=True, wait=False)
        status.setText("正在取消歷史版本讀取；請稍後重新整理。")
        return

    from app_module.recommendation.personal_use_policy import (
        load_personal_use_policy_snapshot,
    )

    try:
        current = load_personal_use_policy_snapshot(path) if path.exists() else None
    except Exception as exc:
        combo.clear()
        combo.setEnabled(False)
        rollback.setEnabled(False)
        status.setText(
            "目前政策無法驗證，因此不會提供回退操作。"
            f" ({type(exc).__name__}: {exc})"
        )
        refresh.setEnabled(True)
        return
    current_revision = current.revision if current is not None else 0
    if current is not None:
        self._personal_use_policy = current
    elif not path.exists():
        from app_module.recommendation.personal_use_policy import (
            RecommendationPersonalUsePolicyV1,
        )

        self._personal_use_policy = RecommendationPersonalUsePolicyV1.default_rule_only(
            "technical_analysis_local"
        )
    self._personal_policy_history_generation += 1
    generation = self._personal_policy_history_generation
    combo.clear()
    combo.setEnabled(False)
    rollback.setEnabled(False)
    refresh.setEnabled(True)
    refresh.setText("取消歷史讀取")
    status.setText("正在安全檢查已封存政策版本…")

    def scan_task(cancellation_callback=None):
        return _load_personal_policy_history(
            path,
            current_revision=current_revision,
            cancel_callback=cancellation_callback,
        )

    worker = TaskWorker(scan_task)
    self._personal_policy_history_worker = worker
    worker.finished.connect(
        lambda result, token=generation: self._on_personal_policy_history_loaded(
            token, result
        )
    )
    worker.error.connect(
        lambda message, token=generation: self._on_personal_policy_history_error(
            token, message
        )
    )
    worker.cancelled.connect(
        lambda token=generation: self._on_personal_policy_history_cancelled(token)
    )
    worker.start()
