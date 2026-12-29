"""UpdateView 週 Evidence 收集明細、官方收據驗證與人工覆核對話框。

由 ``ui_qt.views.update_view`` 拆出；保留 SHA-256 授權根目錄驗證與
candidate-only 覆核寫檔邊界。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from app_module.evidence_weekly_approval_input import (
    build_weekly_approval_input,
    read_verified_official_receipt,
    write_weekly_approval_input_packet,
)
from app_module.evidence_weekly_review_decision import (
    write_weekly_review_decision_artifact,
)
from ui_qt.views.update.update_formatters import format_weekly_collection_details


def _show_weekly_collection_details(view, *, _qmessagebox_cls=QMessageBox, _qfiledialog_cls=QFileDialog, _build_weekly_approval_input_cls=build_weekly_approval_input, _read_verified_official_receipt_cls=read_verified_official_receipt, _write_weekly_approval_input_packet_cls=write_weekly_approval_input_packet, _write_weekly_review_decision_artifact_cls=write_weekly_review_decision_artifact) -> None:
    """Open bounded weekly sidecar details and optional candidate review actions."""

    dialog = QDialog(view)
    dialog.setWindowTitle("週 Evidence 收集明細與覆核")
    dialog.setMinimumSize(760, 520)
    layout = QVBoxLayout(dialog)
    detail = QTextEdit(dialog)
    detail.setReadOnly(True)
    packet_for_export: dict[str, Any] | None = None
    artifact_manifest_path: Path | None = None

    def _build_fresh_weekly_packet() -> dict[str, Any]:
        if view.weekly_collection_sidecar_path is None:
            raise ValueError("weekly collection sidecar is not configured")
        arguments: dict[str, Any] = {"include_failed": False}
        if artifact_manifest_path is not None:
            arguments.update(
                artifact_manifest_path=artifact_manifest_path,
                authorized_receipt_root=view.weekly_receipt_root,
                authorized_recommendation_source_root=view.weekly_receipt_root,
            )
        return _build_weekly_approval_input_cls(
            view.weekly_collection_sidecar_path,
            **arguments,
        )
    receipt_picker = QComboBox(dialog)
    receipt_picker.setEnabled(False)
    receipt_picker.addItem("沒有可核驗的官方收據")
    receipt_status = QTextEdit(dialog)
    receipt_status.setReadOnly(True)
    receipt_status.setMaximumHeight(180)
    if view.weekly_collection_sidecar_path is None:
        detail.setPlainText(
            "未設定 weekly collection sidecar 路徑。\n"
            "此明細不會自行搜尋其他位置。"
        )
    else:
        try:
            packet = _build_weekly_approval_input_cls(
                view.weekly_collection_sidecar_path,
                include_failed=False,
            )
            packet_for_export = packet
            detail.setPlainText(format_weekly_collection_details(packet))
            receipt_choices: list[tuple[str, str, str]] = []
            for record in packet.get("records", []):
                coverage = record.get("collection_payload", {}).get("source_coverage", {})
                for example in coverage.get("integrity_examples", [])[:5]:
                    receipt_path = example.get("official_receipt_path")
                    receipt_hash = example.get("official_receipt_sha256")
                    if isinstance(receipt_path, str) and isinstance(receipt_hash, str):
                        label = (
                            f"{example.get('date', '日期未知')} / "
                            f"{example.get('symbol', '代碼未知')} / "
                            f"{example.get('classification', '分類未知')}"
                        )
                        receipt_choices.append((label, receipt_path, receipt_hash))
            if receipt_choices:
                receipt_picker.clear()
                for label, path, digest in receipt_choices[:50]:
                    receipt_picker.addItem(label, (path, digest))
                receipt_picker.setEnabled(True)
        except Exception as exc:
            detail.setPlainText(
                "無法唯讀載入 weekly collection 明細。\n"
                f"原因：{type(exc).__name__}。\n"
                "請確認 sidecar 存在且可讀；本畫面不會建立或修改它。"
            )
    layout.addWidget(detail)
    layout.addWidget(QLabel("官方原始收據（先驗證授權根目錄與 SHA-256）", dialog))
    layout.addWidget(receipt_picker)

    def _preview_verified_receipt() -> None:
        selected = receipt_picker.currentData()
        if not isinstance(selected, tuple) or len(selected) != 2:
            receipt_status.setPlainText("此候選沒有可用的收據路徑與 hash。")
            return
        if view.weekly_receipt_root is None:
            receipt_status.setPlainText("未設定授權的 output_root，拒絕開啟收據。")
            return
        try:
            verified = _read_verified_official_receipt_cls(
                view.weekly_receipt_root,
                selected[0],
                selected[1],
            )
        except Exception as exc:
            receipt_status.setPlainText(
                f"收據未開啟：{type(exc).__name__}: {exc}"
            )
            return
        receipt_status.setPlainText(
            f"已核驗 SHA-256：{verified['sha256']}\n"
            f"大小：{verified['byte_count']} bytes\n"
            f"路徑：{verified['path']}\n\n{verified['text']}"
        )

    receipt_button = QPushButton("核驗並預覽收據", dialog)
    receipt_button.setProperty("variant", "secondary")
    receipt_button.setEnabled(receipt_picker.isEnabled())
    receipt_button.clicked.connect(_preview_verified_receipt)
    layout.addWidget(receipt_button)
    layout.addWidget(receipt_status)

    manifest_status = QLabel(
        "Runbook 附件 manifest 尚未載入；目前 checklist 只呈現 sidecar 內的候選狀態。",
        dialog,
    )
    manifest_status.setWordWrap(True)
    load_manifest_button = QPushButton("載入 Runbook 附件 manifest…", dialog)
    load_manifest_button.setProperty("variant", "secondary")
    load_manifest_button.setEnabled(view.weekly_collection_sidecar_path is not None)

    def _load_runbook_manifest() -> None:
        nonlocal artifact_manifest_path, packet_for_export
        if view.weekly_receipt_root is None:
            manifest_status.setText("未設定授權的 output_root，拒絕載入 manifest。")
            return
        selected_path, _ = _qfiledialog_cls.getOpenFileName(
            dialog,
            "選擇 Runbook 附件 manifest",
            str(view.weekly_receipt_root),
            "JSON manifest (*.json)",
        )
        if not selected_path:
            return
        artifact_manifest_path = Path(selected_path).expanduser().resolve(strict=False)
        try:
            packet = _build_weekly_approval_input_cls(
                view.weekly_collection_sidecar_path,
                include_failed=False,
                artifact_manifest_path=artifact_manifest_path,
                authorized_receipt_root=view.weekly_receipt_root,
                authorized_recommendation_source_root=view.weekly_receipt_root,
            )
        except Exception as exc:
            packet_for_export = None
            detail.setPlainText(
                "Runbook manifest 無法核驗，沒有套用附件狀態。\n"
                f"原因：{type(exc).__name__}: {exc}"
            )
            manifest_status.setText("Manifest 載入失敗；請修正或選擇有效附件封包。")
            review_button.setEnabled(False)
            export_button.setEnabled(False)
            return
        packet_for_export = packet
        detail.setPlainText(format_weekly_collection_details(packet))
        manifest_status.setText(
            "已載入 manifest；逐附件 hash、角色、期間與 collection identity 已重新核對。"
        )
        review_button.setEnabled(
            any(
                isinstance(record, dict)
                and record.get("collection_status") == "pending_human_review"
                and record.get("reviewability_status") == "reviewable_candidate"
                for record in packet.get("records", [])
            )
        )
        export_button.setEnabled(bool(packet.get("records")))

    load_manifest_button.clicked.connect(_load_runbook_manifest)
    layout.addWidget(load_manifest_button)
    layout.addWidget(manifest_status)

    review_button = QPushButton("記錄具名覆核決定…", dialog)
    review_button.setProperty("variant", "secondary")
    review_button.setEnabled(
        view.weekly_collection_sidecar_path is not None
        and bool(
            packet_for_export
            and any(
                record.get("collection_status") == "pending_human_review"
                and record.get("reviewability_status") == "reviewable_candidate"
                for record in packet_for_export.get("records", [])
                if isinstance(record, dict)
            )
        )
    )

    def _record_review_decision() -> None:
        if view.weekly_collection_sidecar_path is None:
            return
        try:
            fresh_packet = _build_fresh_weekly_packet()
        except Exception as exc:
            _qmessagebox_cls.warning(
                dialog,
                "覆核候選未載入",
                f"{type(exc).__name__}: {exc}",
            )
            return
        eligible_records = [
            record
            for record in fresh_packet.get("records", [])
            if isinstance(record, dict)
            and record.get("collection_status") == "pending_human_review"
            and record.get("reviewability_status") == "reviewable_candidate"
        ]
        if not eligible_records:
            _qmessagebox_cls.warning(
                dialog,
                "目前沒有可覆核候選",
                "重新讀取 sidecar 後，沒有仍待審且可覆核的候選；請重開明細。",
            )
            return

        review_dialog = QDialog(dialog)
        review_dialog.setWindowTitle("記錄週 Evidence 人工覆核")
        review_dialog.setMinimumWidth(620)
        review_layout = QVBoxLayout(review_dialog)
        form = QFormLayout()
        candidate_picker = QComboBox(review_dialog)
        for record in eligible_records:
            label = (
                f"{record.get('period_start', '期間未知')} 至 "
                f"{record.get('period_end', '期間未知')}／"
                f"{record.get('collection_id', 'ID 未知')}"
            )
            candidate_picker.addItem(label, str(record.get("collection_id", "")))
        form.addRow("覆核候選", candidate_picker)
        owner_name = QLineEdit(review_dialog)
        owner_name.setPlaceholderText("填寫實際 Owner 姓名或可追溯識別")
        owner_role = QLineEdit(review_dialog)
        owner_role.setPlaceholderText("例如：Portfolio Owner")
        reviewer_name = QLineEdit(review_dialog)
        reviewer_name.setPlaceholderText("填寫實際 Reviewer 姓名或可追溯識別")
        reviewer_role = QLineEdit(review_dialog)
        reviewer_role.setPlaceholderText("例如：獨立覆核者")
        decision_picker = QComboBox(review_dialog)
        decision_picker.addItem("需後續跟進", "follow_up")
        decision_picker.addItem("已檢視（不代表 Gate 核准）", "reviewed")
        decision_picker.addItem("不採納此候選", "dismissed")
        note = QTextEdit(review_dialog)
        note.setPlaceholderText("記錄檢查過的來源、品質／覆蓋缺口、判斷理由與後續處置")
        note.setMinimumHeight(100)
        form.addRow("Owner 姓名", owner_name)
        form.addRow("Owner 角色", owner_role)
        form.addRow("Reviewer 姓名", reviewer_name)
        form.addRow("Reviewer 角色", reviewer_role)
        form.addRow("覆核結果", decision_picker)
        form.addRow("覆核理由", note)
        review_layout.addLayout(form)

        candidate_detail = QTextEdit(review_dialog)
        candidate_detail.setReadOnly(True)
        candidate_detail.setMaximumHeight(150)

        def _show_selected_candidate(index: int) -> None:
            collection_id = str(candidate_picker.itemData(index) or "")
            selected_record = next(
                (
                    record
                    for record in eligible_records
                    if record.get("collection_id") == collection_id
                ),
                None,
            )
            if selected_record is None:
                candidate_detail.setPlainText("候選已不存在；請取消並重新載入。")
                return
            payload = selected_record.get("collection_payload", {})
            coverage = (
                payload.get("source_coverage", {})
                if isinstance(payload, dict)
                else {}
            )
            if not isinstance(coverage, dict):
                coverage = {}
            findings = coverage.get("quality_findings", [])
            findings_text = (
                "、".join(str(item) for item in findings)
                if isinstance(findings, list) and findings
                else "未提供"
            )
            examples = coverage.get("integrity_examples", [])
            example_lines: list[str] = []
            if isinstance(examples, list):
                for example in examples[:5]:
                    if not isinstance(example, dict):
                        continue
                    missing_fields = example.get("missing_fields", [])
                    missing_text = (
                        "、".join(str(item) for item in missing_fields)
                        if isinstance(missing_fields, list) and missing_fields
                        else "未提供"
                    )
                    receipt_hash = str(
                        example.get("official_receipt_sha256") or "未提供"
                    )
                    example_lines.append(
                        "- {date}／{symbol}：缺欄 {missing}；{classification}；收據 hash {receipt}".format(
                            date=example.get("date", "日期未知"),
                            symbol=example.get("symbol", "代號未知"),
                            missing=missing_text,
                            classification=example.get("classification", "分類未知"),
                            receipt=receipt_hash,
                        )
                    )
            if coverage.get("integrity_examples_truncated"):
                example_lines.append("完整性例子已截斷；請回明細檢視完整摘要。")
            runbook = selected_record.get("runbook_evidence", {})
            if not isinstance(runbook, dict):
                runbook = {}
            runbook_items = runbook.get("items", [])
            role_hashes = runbook.get("artifact_sha256_by_role", {})
            role_lines: list[str] = []
            if isinstance(runbook_items, list):
                for evidence_item in runbook_items:
                    if not isinstance(evidence_item, dict):
                        continue
                    role = str(evidence_item.get("evidence_id") or "")
                    status = str(evidence_item.get("status") or "unknown")
                    digest = (
                        role_hashes.get(role)
                        if isinstance(role_hashes, dict)
                        else None
                    )
                    suffix = f"；{digest}" if isinstance(digest, str) else ""
                    role_lines.append(f"- {role or '未知角色'}：{status}{suffix}")
            manifest_digest = runbook.get("manifest_sha256")
            candidate_detail.setPlainText(
                "\n".join(
                    [
                        f"期間：{selected_record.get('period_start')} 至 {selected_record.get('period_end')}",
                        f"候選 ID：{collection_id}",
                        f"來源 hash：{selected_record.get('source_hash', '未提供')}",
                        f"來源狀態：{selected_record.get('collection_status')}",
                        "品質摘要：{status}；交易日 {trading_days}；觀察列 {rows}；代號 {symbols}；重複 {duplicates}；不完整 {incomplete}".format(
                            status=coverage.get("status", "未知"),
                            trading_days=coverage.get("trading_day_count", "未知"),
                            rows=coverage.get("observed_row_count", "未知"),
                            symbols=coverage.get("observed_symbol_count", "未知"),
                            duplicates=coverage.get("duplicate_symbol_rows", "未知"),
                            incomplete=coverage.get("incomplete_row_count", "未知"),
                        ),
                        f"品質發現：{findings_text}",
                        "完整性例子／收據 hash（尚未核驗）：",
                        *(example_lines or ["- 未提供例子"]),
                        f"Runbook manifest SHA-256：{manifest_digest or '未載入'}",
                        "Runbook 附件角色狀態／hash：",
                        *(role_lines or ["- 無已載入附件角色"]),
                        "本項決定只記錄人工覆核，不寫 weekly history／核准投影，也不授 Gate credit。",
                        "如需核驗收據，請取消此對話框，回明細預覽收據後再重新開啟覆核。",
                    ]
                )
            )

        candidate_picker.currentIndexChanged.connect(_show_selected_candidate)
        _show_selected_candidate(candidate_picker.currentIndex())
        review_layout.addWidget(QLabel("候選摘要與安全界線", review_dialog))
        review_layout.addWidget(candidate_detail)
        confirmation = QCheckBox(
            "我已檢視所選期間、來源 hash、品質摘要、Runbook manifest digest／附件狀態及可用收據，確認這是我的實際覆核決定。",
            review_dialog,
        )
        review_layout.addWidget(confirmation)
        review_buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel,
            parent=review_dialog,
        )
        from ui_qt.utils.date_format import localize_button_box
        localize_button_box(review_buttons, ok_text="選擇新檔並記錄決定")
        review_buttons.button(QDialogButtonBox.Ok).setEnabled(False)
        confirmation.toggled.connect(review_buttons.button(QDialogButtonBox.Ok).setEnabled)
        review_buttons.accepted.connect(review_dialog.accept)
        review_buttons.rejected.connect(review_dialog.reject)
        review_layout.addWidget(review_buttons)
        if review_dialog.exec() != QDialog.Accepted:
            return

        selected_collection_id = str(candidate_picker.currentData() or "")
        selected_record = next(
            record
            for record in eligible_records
            if record.get("collection_id") == selected_collection_id
        )
        safe_id = "".join(
            char if char.isalnum() or char in "-_" else "_"
            for char in selected_collection_id
        )
        selected_path, _ = _qfiledialog_cls.getSaveFileName(
            review_dialog,
            "選擇新的週 Evidence 覆核決定檔",
            f"evidence-weekly-review-{safe_id}.json",
            "JSON decision (*.json)",
            options=_qfiledialog_cls.Option.DontConfirmOverwrite,
        )
        if not selected_path:
            return
        try:
            output_path = _write_weekly_review_decision_artifact_cls(
                fresh_packet,
                view.weekly_collection_sidecar_path,
                collection_id=selected_collection_id,
                owner_name=owner_name.text(),
                owner_role=owner_role.text(),
                reviewer_name=reviewer_name.text(),
                reviewer_role=reviewer_role.text(),
                decision=str(decision_picker.currentData() or ""),
                note=note.toPlainText(),
                output_path=selected_path,
                artifact_manifest_path=artifact_manifest_path,
                authorized_receipt_root=(
                    view.weekly_receipt_root
                    if artifact_manifest_path is not None
                    else None
                ),
                authorized_recommendation_source_root=(
                    view.weekly_receipt_root
                    if artifact_manifest_path is not None
                    else None
                ),
            )
        except Exception as exc:
            _qmessagebox_cls.warning(
                review_dialog,
                "覆核決定未保存",
                f"{type(exc).__name__}: {exc}",
            )
            return
        _qmessagebox_cls.information(
            review_dialog,
            "人工覆核決定已另存",
            "已建立新的 candidate-only 覆核決定檔：\n"
            f"{output_path}\n\n"
            f"候選期間：{selected_record.get('period_start')} 至 {selected_record.get('period_end')}\n"
            "此紀錄不寫 weekly history／核准投影，不授 Gate credit，也不啟用正式排程。",
        )

    review_button.clicked.connect(_record_review_decision)
    layout.addWidget(review_button)

    export_button = QPushButton("匯出覆核候選 JSON…", dialog)
    export_button.setProperty("variant", "secondary")
    export_button.setEnabled(
        view.weekly_collection_sidecar_path is not None
        and bool(packet_for_export and packet_for_export.get("records"))
    )

    def _export_review_packet() -> None:
        if view.weekly_collection_sidecar_path is None:
            return
        selected_path, _ = _qfiledialog_cls.getSaveFileName(
            dialog,
            "選擇新的週 Evidence 覆核候選檔案",
            "evidence-weekly-approval-input.json",
            "JSON packet (*.json)",
            options=_qfiledialog_cls.Option.DontConfirmOverwrite,
        )
        if not selected_path:
            return
        try:
            fresh_packet = _build_fresh_weekly_packet()
            if not fresh_packet.get("records"):
                _qmessagebox_cls.warning(
                    dialog,
                    "候選已更新",
                    "重新讀取 sidecar 後已沒有待審候選；請重新開啟明細。",
                )
                return
            output_path = _write_weekly_approval_input_packet_cls(
                fresh_packet,
                selected_path,
                sidecar_path=view.weekly_collection_sidecar_path,
            )
        except Exception as exc:
            _qmessagebox_cls.warning(
                dialog,
                "覆核候選未匯出",
                f"{type(exc).__name__}: {exc}",
            )
            return
        _qmessagebox_cls.information(
            dialog,
            "覆核候選已匯出",
            "已匯出唯讀候選封包：\n"
            f"{output_path}\n\n"
            "封包仍待具名人工覆核，不會寫入 weekly history、核准投影或授予 Gate credit。",
        )

    export_button.clicked.connect(_export_review_packet)
    layout.addWidget(export_button)
    close_button = QPushButton("關閉", dialog)
    close_button.clicked.connect(dialog.accept)
    layout.addWidget(close_button)
    dialog.exec()
