from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app_module.scheduled_evidence_status_service import (
    ScheduledEvidenceStatus,
    ScheduledEvidenceStatusService,
)
from app_module.machine_status_classification import (
    MACHINE_STATUS_STALE,
    MACHINE_STATUS_UNKNOWN,
)
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.update.update_formatters import (
    format_machine_status_classification,
    format_status_token,
)
from ui_qt.workers.task_worker import TaskWorker


class ScheduledEvidenceStatusView(QWidget):
    def __init__(
        self,
        status_service: ScheduledEvidenceStatusService,
        *,
        auto_refresh: bool = True,
        async_refresh: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.status_service = status_service
        self.async_refresh = async_refresh
        self._worker: TaskWorker | None = None
        self._last_good_status: ScheduledEvidenceStatus | None = None
        self._setup_ui()
        if auto_refresh:
            self.refresh_status()

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        title = QLabel("每日排程證據狀態")
        title.setFont(QFont("Arial", 13, QFont.Bold))
        title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary};")
        root.addWidget(title)

        self.boundary_label = QLabel(
            "此頁只讀取 Windows Task Scheduler 產出的 latest_status.json 與 report；"
            "不重跑 producer / pipeline、不寫 evidence DB、不自動追加 multi-day record。"
        )
        self.boundary_label.setWordWrap(True)
        self.boundary_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.warning}; background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; padding: 7px;"
        )
        root.addWidget(self.boundary_label)

        cards = QGridLayout()
        self.freshness_label = self._make_card("資料新鮮度", "尚未載入")
        self.recommendation_label = self._make_card("推薦快照", "尚未載入")
        self.recommendation_label.setMinimumHeight(112)
        self.evidence_label = self._make_card("證據流程試跑", "尚未載入")
        self.forward_outcome_label = self._make_card("前瞻結果追蹤", "尚未載入")
        self.maturity_distribution = _MaturityDistributionView()
        self.safety_label = self._make_card("安全邊界", "尚未載入")
        self.report_label = self._make_card("報告", "尚未載入")
        cards.addWidget(self.freshness_label, 0, 0)
        cards.addWidget(self.recommendation_label, 0, 1)
        cards.addWidget(self.evidence_label, 1, 0)
        forward_outcome_panel = QWidget()
        forward_outcome_panel.setMinimumWidth(0)
        forward_outcome_panel.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        forward_outcome_layout = QVBoxLayout(forward_outcome_panel)
        forward_outcome_layout.setContentsMargins(0, 0, 0, 0)
        forward_outcome_layout.setSpacing(4)
        forward_outcome_layout.addWidget(self.forward_outcome_label)
        forward_outcome_layout.addWidget(self.maturity_distribution)
        cards.addWidget(forward_outcome_panel, 1, 1)
        cards.addWidget(self.safety_label, 2, 0)
        cards.addWidget(self.report_label, 2, 1)
        self.action_label = self._make_card("主要缺口與下一步", "尚未載入")
        self.action_label.setObjectName("scheduledEvidenceNextActions")
        self.action_label.setMinimumHeight(116)
        cards.addWidget(self.action_label, 3, 0, 1, 2)
        cards.setColumnStretch(0, 1)
        cards.setColumnStretch(1, 1)
        root.addLayout(cards)

        self.refresh_button = QPushButton("重新整理排程狀態")
        self.refresh_button.setAccessibleName("重新整理排程證據狀態")
        self.refresh_button.setAccessibleDescription(
            "重新讀取既有排程輸出；失敗時保留最後可信資料並標示 stale。"
        )
        self.refresh_button.setProperty("variant", "primary")
        self.refresh_button.clicked.connect(self.refresh_status)
        root.addWidget(self.refresh_button, alignment=Qt.AlignLeft)

        self.detail_panel = QTextEdit()
        self.detail_panel.setReadOnly(True)
        self.detail_panel.setFont(QFont("Consolas", 9))
        root.addWidget(self.detail_panel, stretch=1)

    def refresh_status(self) -> None:
        self.refresh_button.setEnabled(False)
        self.maturity_distribution.set_loading()
        if self.async_refresh:
            worker = TaskWorker(self.status_service.load_latest)
            self._worker = worker
            worker.finished.connect(self._on_status_loaded)
            worker.error.connect(self._on_status_error)
            worker.finished.connect(self._release_worker_after_finished)
            worker.error.connect(self._release_worker_after_error)
            worker.native_thread_finished.connect(worker.deleteLater)
            worker.start()
            return
        try:
            self._on_status_loaded(self.status_service.load_latest())
        except Exception as exc:  # noqa: BLE001
            self._on_status_error(str(exc))

    def _on_status_loaded(self, status: ScheduledEvidenceStatus) -> None:
        # Only a service read with ``current`` metadata is a last-known-good
        # payload.  The compatibility branch below accepts old injected DTOs
        # for tests/legacy callers, but an initial service read with partial
        # source gaps must remain unknown and must not become stale custody.
        if not status.is_stale and (
            status.load_state == "current"
            or (
                status.load_state == MACHINE_STATUS_UNKNOWN
                and status.load_checked_at is None
                and status.machine_status_classification != MACHINE_STATUS_UNKNOWN
            )
        ):
            self._last_good_status = status
        self.refresh_button.setEnabled(True)
        latest_date = status.latest_data_date or "未知"
        decision_date = status.decision_date or "未知"
        freshness_class = dict(status.machine_status_classifications).get("data_freshness", "unknown")
        recommendation_class = dict(status.machine_status_classifications).get(
            "recommendation_snapshot", "unknown"
        )
        evidence_class = dict(status.machine_status_classifications).get("evidence_pipeline", "unknown")
        forward_class = dict(status.machine_status_classifications).get("forward_outcomes", "unknown")
        load_label = _load_state_label(status)
        stale_suffix = (
            "\n資料狀態：stale（沿用最後可信內容）"
            if status.is_stale or status.load_state == MACHINE_STATUS_STALE
            else ""
        )
        self.boundary_label.setText(
            "此頁只讀取 Windows Task Scheduler 產出的 latest_status.json 與 report；"
            "不重跑 producer / pipeline、不寫 evidence DB、不自動追加 multi-day record。\n"
            f"讀取狀態：{load_label}；"
            f"最後可信載入：{status.last_good_loaded_at or '未知'}。"
        )
        self.freshness_label.setText(
            "資料新鮮度\n"
            f"{status.freshness_status} / 最新資料 {latest_date}\n"
            f"分類：{format_machine_status_classification(freshness_class)}{stale_suffix}"
        )
        self.evidence_label.setText(
            "證據流程試跑\n"
            f"{status.evidence_status} / 決策日 {decision_date}\n"
            f"分類：{format_machine_status_classification(evidence_class)}{stale_suffix}"
        )
        self.forward_outcome_label.setText(
            "前瞻結果追蹤\n"
            f"{status.forward_outcome_status} / 掃描 {_count_text(status.forward_outcome_events_scanned)} / "
            f"寫入 {_count_text(status.forward_outcome_outcomes_written)}\n"
            f"待成熟 {_count_text(status.forward_outcome_pending)}；"
            f"健康：{status.forward_health_classification or '未知'}\n"
            f"進度：{_progress_card_text(status)}\n"
            f"分類：{format_machine_status_classification(forward_class)}{stale_suffix}"
        )
        recommendation_id = status.recommendation_result_id or "未知"
        recommendation_count = (
            str(status.recommendations_count) if status.recommendations_count is not None else "未知"
        )
        self.recommendation_label.setText(
            "推薦快照\n"
            f"{status.recommendation_status} / {status.recommendation_source} / "
            f"{recommendation_id} / {recommendation_count} 筆\n"
            f"{_recommendation_cohort_classification_text(status)}\n"
            f"分類：{format_machine_status_classification(recommendation_class)}{stale_suffix}"
        )
        self.safety_label.setText(
            "安全邊界\n"
            f"confirm={_bool_text(status.confirm)} / "
            f"recommendation_result_write={_bool_text(status.writes_recommendation_result)} / "
            f"writes_evidence_db={_bool_text(status.writes_evidence_db)} / "
            f"auto_trading={_bool_text(status.auto_trading)} / load={load_label}{stale_suffix}"
        )
        self.report_label.setText(
            "報告\n"
            + (str(status.report_path) if status.report_path is not None else "未提供 report path")
            + stale_suffix
        )
        self.action_label.setText("主要缺口與下一步\n" + _pipeline_action_summary(status) + stale_suffix)
        is_stale = status.is_stale or status.load_state == MACHINE_STATUS_STALE
        is_usable = is_stale or status.load_state == "current" or (
            status.load_state == MACHINE_STATUS_UNKNOWN
            and status.load_checked_at is None
            and status.machine_status_classification != MACHINE_STATUS_UNKNOWN
        )
        if is_usable:
            self.maturity_distribution.set_horizons(
                status.forward_health_horizons,
                stale=is_stale,
            )
        else:
            diagnostic = status.diagnostics[0] if status.diagnostics else "未提供可信狀態"
            self.maturity_distribution.set_unavailable(f"狀態未知；{diagnostic}")
        self.detail_panel.setPlainText(_format_details(status))

    def _on_status_error(self, message: str) -> None:
        error_line = _error_line(message)
        if self._last_good_status is not None:
            stale_status = replace(
                self._last_good_status,
                load_state=MACHINE_STATUS_STALE,
                is_stale=True,
                load_checked_at=_now_text(),
                diagnostics=tuple(
                    dict.fromkeys(
                        (
                            *self._last_good_status.diagnostics,
                            f"status_loader_error:{error_line}",
                            "last_known_good_preserved",
                        )
                    )
                ),
            )
            self._on_status_loaded(stale_status)
            self.detail_panel.append(f"\n本次重新整理失敗，已保留 last-known-good：{error_line}")
            self.refresh_button.setFocus(Qt.OtherFocusReason)
            return

        self.refresh_button.setEnabled(True)
        unknown_label = format_machine_status_classification(MACHINE_STATUS_UNKNOWN)
        self.boundary_label.setText(
            "此頁狀態未知：尚無可信排程 payload。請聚焦 Retry；不補值、不寫 evidence DB。"
        )
        self.freshness_label.setText(f"資料新鮮度\n分類：{unknown_label}")
        self.recommendation_label.setText(f"推薦快照\n分類：{unknown_label}")
        self.evidence_label.setText(f"證據流程試跑\n分類：{unknown_label}")
        self.forward_outcome_label.setText(f"前瞻結果追蹤\n分類：{unknown_label}")
        self.safety_label.setText("安全邊界\n狀態未知；不能推定可寫入或可交易")
        self.report_label.setText("報告\n狀態未知；尚無可信報告")
        self.action_label.setText("主要缺口與下一步\n狀態未知；尚無可信 blocker 清單")
        self.maturity_distribution.set_unavailable(f"狀態未知；{error_line}")
        self.detail_panel.setPlainText(
            f"排程狀態載入失敗；狀態未知：{error_line}\n"
            "請聚焦 Retry；尚無 last-known-good 可保留。"
        )
        self.refresh_button.setFocus(Qt.OtherFocusReason)

    @Slot(object)
    def _release_worker_after_finished(self, _result: object) -> None:
        self._release_worker()

    @Slot(str)
    def _release_worker_after_error(self, _message: str) -> None:
        self._release_worker()

    def _release_worker(self) -> None:
        self.refresh_button.setEnabled(True)
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None

    def _make_card(self, title: str, value: str) -> QLabel:
        card = QLabel(f"{title}\n{value}")
        card.setMinimumWidth(0)
        card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        card.setAlignment(Qt.AlignCenter)
        card.setWordWrap(True)
        card.setMinimumHeight(68)
        card.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_primary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; padding: 6px;"
        )
        return card


class _MaturityDistributionView(QWidget):
    """Render saved ready/pending/missing counts without deriving new evidence."""

    _COLORS = ("#4F9D69", "#D39B35", "#7C8794")
    _MAX_HORIZONS = 6

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("forwardMaturityDistribution")
        self.setAccessibleName("前瞻結果各期限成熟狀態")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(4, 2, 4, 2)
        self._layout.setSpacing(2)
        self._title = QLabel("期限成熟分布｜本次有界摘要（非完整歷史）")
        self._title.setWordWrap(True)
        self._title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
        self._layout.addWidget(self._title)
        self._legend = QLabel(
            '<span style="color:#4F9D69">■ 就緒</span> '
            '<span style="color:#D39B35">■ 待成熟</span> '
            '<span style="color:#7C8794">■ 缺失</span> '
            '<span style="color:#AAB5C2">僅成熟狀態，非績效／交易訊號</span>'
        )
        self._legend.setAccessibleName(
            "圖例：綠色就緒、黃色待成熟、灰色缺失；數字依序為就緒、待成熟、缺失；"
            "僅成熟狀態，不代表績效或交易訊號"
        )
        self._legend.setWordWrap(True)
        self._legend.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._legend.setStyleSheet("font-size: 9pt;")
        self._layout.addWidget(self._legend)
        self._rows_layout = QVBoxLayout()
        self._rows_layout.setContentsMargins(0, 0, 0, 0)
        self._rows_layout.setSpacing(2)
        self._layout.addLayout(self._rows_layout)
        self._rows: list[QWidget] = []
        self.set_horizons(None)

    def set_horizons(self, value: object, *, stale: bool = False) -> None:
        self._clear_rows()

        if stale:
            self._title.setText("期限成熟分布｜有界摘要（非完整歷史）｜STALE：保留可信資料")
            self._title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.warning}; font-weight: bold; font-size: 9pt;")
        else:
            self._title.setText("期限成熟分布｜本次有界摘要（非完整歷史）")
            self._title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")

        if not isinstance(value, dict) or not value:
            detail = "未提供" if value is None or (isinstance(value, dict) and not value) else f"原值：{_short_raw(value)}"
            self._add_message(f"期限狀態未知（{detail}）")
            return

        keys = sorted(value, key=_horizon_sort_key)
        for horizon in keys[: self._MAX_HORIZONS]:
            raw_counts = value[horizon]
            parsed = _valid_horizon_counts(raw_counts)
            if parsed is None:
                message = f"{horizon}: 未知（原值：{_short_raw(raw_counts)}）"
                if isinstance(raw_counts, dict):
                    missing = [name for name in ("ready", "pending", "missing") if name not in raw_counts]
                    if missing:
                        message = f"{horizon}: 未知（缺少 {', '.join(missing)}）"
                    else:
                        invalid = [
                            f"{name}={_short_raw(raw_counts.get(name))}"
                            for name in ("ready", "pending", "missing")
                            if type(raw_counts.get(name)) is not int or raw_counts[name] < 0
                        ]
                        if invalid:
                            message = f"{horizon}: 未知（{'; '.join(invalid)}）"
                self._add_message(message)
                continue

            ready, pending, missing = parsed
            total = ready + pending + missing
            row = QWidget(self)
            row.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(5)
            horizon_label = QLabel(str(horizon))
            horizon_label.setMinimumWidth(30)
            horizon_label.setMaximumWidth(52)
            horizon_label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
            horizon_label.setToolTip(str(horizon))
            horizon_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 9pt;")
            row_layout.addWidget(horizon_label)
            bar = _MaturityBar(parsed, total, self._COLORS, row)
            bar.setObjectName(f"maturityBar_{_object_name_token(horizon)}")
            bar.setAccessibleName(f"{horizon}期限成熟狀態比例")
            row_layout.addWidget(bar, stretch=1)
            counts_label = QLabel(f"{ready} / {pending} / {missing}")
            counts_label.setObjectName(f"maturityCounts_{_object_name_token(horizon)}")
            counts_label.setMinimumWidth(74)
            counts_label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
            counts_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            counts_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 9pt;")
            counts_label.setToolTip("就緒 / 待成熟 / 缺失；各期限獨立統計")
            row_layout.addWidget(counts_label)
            self._rows_layout.addWidget(row)
            self._rows.append(row)

        omitted = len(keys) - self._MAX_HORIZONS
        if omitted > 0:
            self._add_message(f"另有 {omitted} 個期限；詳見下方原始明細。")

    def set_loading(self) -> None:
        self._clear_rows()
        self._title.setText("期限成熟分布｜本次有界摘要（非完整歷史）")
        self._title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
        self._add_message("重新整理中；舊圖已清除。")

    def set_unavailable(self, message: str) -> None:
        self._clear_rows()
        self._title.setText("成熟狀態｜未知")
        self._title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.warning}; font-weight: bold; font-size: 9pt;")
        self._add_message(message)

    def _clear_rows(self) -> None:
        for row in self._rows:
            self._rows_layout.removeWidget(row)
            row.hide()
            row.setParent(None)
            row.deleteLater()
        self._rows.clear()

    def _add_message(self, message: str) -> None:
        # 卡片先呈現短摘要；完整錯誤路徑留在下方原始明細與提示中，避免診斷字串撐高卡片。
        display_message = "完整診斷見下方原始明細" if len(message) > 80 else message
        label = QLabel(display_message)
        label.setObjectName("maturityDistributionUnknown")
        label.setWordWrap(True)
        label.setToolTip(message)
        label.setAccessibleDescription(message)
        label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
        self._rows_layout.addWidget(label)
        self._rows.append(label)


class _MaturityBar(QWidget):
    def __init__(self, counts: tuple[int, int, int], total: int, colors: tuple[str, ...], parent=None) -> None:
        super().__init__(parent)
        self.counts = counts
        self.total = total
        self._colors = tuple(QColor(color) for color in colors)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(10)
        self.setToolTip(f"就緒 {counts[0]}；待成熟 {counts[1]}；缺失 {counts[2]}")

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, False)
        bounds = self.rect()
        if self.total <= 0:
            painter.fillRect(bounds, QColor(MIDNIGHT_ANALYST.border))
            return
        x = bounds.x()
        used = 0
        for index, count in enumerate(self.counts):
            width = bounds.width() - used if index == len(self.counts) - 1 else bounds.width() * count // self.total
            if width > 0:
                painter.fillRect(x, bounds.y(), width, bounds.height(), self._colors[index])
            x += width
            used += width


def _valid_horizon_counts(value: object) -> tuple[int, int, int] | None:
    if not isinstance(value, dict):
        return None
    names = ("ready", "pending", "missing")
    if any(name not in value for name in names):
        return None
    counts = tuple(value[name] for name in names)
    if any(type(count) is not int or count < 0 for count in counts):
        return None
    return counts  # type: ignore[return-value]


def _short_raw(value: object, limit: int = 90) -> str:
    try:
        raw = repr(value)
    except Exception:  # noqa: BLE001 - malformed diagnostic objects must not break the status view
        raw = "<無法格式化原值>"
    return raw if len(raw) <= limit else raw[: limit - 1] + "…"


def _object_name_token(value: object) -> str:
    token = "".join(character if character.isalnum() else "_" for character in str(value))
    return token[:32] or "unknown"


def _horizon_sort_key(value: object) -> tuple[int, int, str, str]:
    label = str(value)
    if label.isascii() and label.isdigit():
        return (0, int(label), label, label)
    return (1, 0, label.casefold(), label)


def _format_details(status: ScheduledEvidenceStatus) -> str:
    recommendation_id = status.recommendation_result_id or "未知"
    recommendation_count = status.recommendations_count if status.recommendations_count is not None else "未知"
    boundary_ok = not status.has_production_write_risk and status.writes_evidence_db is False
    recommendation_note = _recommendation_note(status)
    lines = [
        "判讀摘要",
        f"- machine load state: {_load_state_label(status)}",
        f"- last good loaded at: {status.last_good_loaded_at or '未知'}",
        (
            "- machine classifications: "
            + "; ".join(
                f"{name}={format_machine_status_classification(classification)}"
                for name, classification in status.machine_status_classifications
            )
        ),
        f"- data freshness: {status.freshness_status} / 最新資料 {status.latest_data_date or '未知'}",
        (
            "- recommendation snapshot: "
            f"{status.recommendation_status} / {status.recommendation_source} / "
            f"{recommendation_id} / {recommendation_count} 筆"
        ),
        f"- recommendation note: {recommendation_note}",
        (
            "- 推薦工程執行結果："
            f"{status.recommendation_status} / source={status.recommendation_source} / "
            f"result_id={recommendation_id} / decision_date={status.decision_date or '未知'}"
        ),
        (
            "- snapshot cohort："
            f"integrity_basis={status.recommendation_cohort_integrity_basis or '未確認'} / "
            f"payload_hash={status.recommendation_canonical_payload_hash or '未確認'} / "
            f"cohort_hash={status.recommendation_cohort_hash or '未確認'} / "
            f"requested={_count_text(status.recommendation_cohort_requested_count)}"
        ),
        (
            "- 保存的 cohort quality 原始統計（未改寫）："
            f"degraded={_count_text(status.recommendation_cohort_quality_degraded_count)} / "
            f"missing={_count_text(status.recommendation_cohort_quality_missing_count)}"
        ),
        f"- {_recommendation_cohort_classification_text(status)}",
        "- 分類用途：研究用途；本次 snapshot 覆蓋與策略篩選分類不代表勝率或策略績效，也不改原始 cohort quality 或 Advice。",
        f"- evidence dry-run: {status.evidence_status} / 決策日 {status.decision_date or '未知'}",
        (
            "- forward outcomes: "
            f"{status.forward_outcome_status} / 掃描 {_count_text(status.forward_outcome_events_scanned)} / "
            f"寫入 {_count_text(status.forward_outcome_outcomes_written)} / "
            f"待成熟 {_count_text(status.forward_outcome_pending)} / "
            f"warnings {_count_text(status.forward_outcome_warnings_count)}"
        ),
        f"- forward outcome run: {status.forward_outcome_run_id or '未知'}",
        f"- forward outcome blockers: {_join(status.forward_outcome_blockers)}",
        f"- forward outcome warnings: {_join(status.forward_outcome_warnings)}",
        f"- forward health classification: {status.forward_health_classification or '未知'}",
        f"- latest qualifying event date: {status.forward_health_latest_qualifying_event_date or '未知'}",
        f"- qualifying events / cohorts: {_count_text(status.forward_health_qualifying_event_count)} / {_count_text(status.forward_health_cohort_count)}",
        f"- horizon ready/pending/missing: {_horizon_summary(status.forward_health_horizons)}",
        f"- latest capture / outcome update / evaluation: {status.forward_health_latest_capture_at or '未知'} / {status.forward_health_latest_outcome_updated_at or '未知'} / {status.forward_health_last_evaluation_at or '未知'}",
        f"- next maturity date: {status.forward_health_next_maturity_date or '無法推算'}",
        f"- forward health blocking reason: {status.forward_health_blocking_reason or '無'}",
        f"- forward health next action: {status.forward_health_next_action or '無'}",
        f"- forward health recovery verification: {_recovery_summary(status.forward_health_recovery_verification)}",
        f"- forward health blockers: {_join(status.forward_health_blockers)}",
        f"- forward health warnings: {_join(status.forward_health_warnings)}",
        f"- evidence progress: {_progress_detail(status)}",
        f"- evidence progress blockers: {_join(status.evidence_progress_blockers)}",
        f"- evidence progress warnings: {_join(status.evidence_progress_warnings)}",
        f"- evidence progress next action: {status.evidence_progress_next_action or '無'}",
        f"- evidence progress receipt: {status.evidence_progress_status_path or '未提供'}",
        f"- blocking gaps: {_join(status.pipeline_blocking_gaps)}",
        f"- source qualification gaps: {_join(status.source_qualification_gaps)}",
        f"- Paper evidence source status: {status.paper_evidence_source_status or '未提供'}",
        f"- evidence/trading boundary: {'ok' if boundary_ok else 'needs review'}",
        (
            "- recommendation result write: "
            f"{_bool_text(status.writes_recommendation_result)} / research-only output"
        ),
        f"- production evidence/trading write risk: {_bool_text(status.has_production_write_risk)}",
        "",
        "人工判讀範圍（僅限明確 human_review）",
        f"- scheduled recommendation days: {status.recommendation_snapshot_observed_days}",
        f"- manual recommendation days: {status.manual_recommendation_observed_days}",
        f"- scheduler_readiness_after: {status.scheduler_readiness_after or '未知'}",
        f"- source warnings: {_join(status.source_coverage_warnings)}",
        f"- pipeline warnings: {_pipeline_warning_summary(status)}",
        f"- pipeline advisories: {_pipeline_advisory_summary(status)}",
        f"- top pipeline warnings: {_join_warning_top_counts(status.pipeline_warning_top_counts)}",
        f"- top pipeline advisories: {_join_warning_top_counts(status.pipeline_advisory_top_counts)}",
        f"- diagnostics: {_join(status.diagnostics)}",
        "",
        "關鍵欄位",
        f"- checked_at: freshness={status.checked_at or '未知'} / recommendation={status.recommendation_checked_at or '未知'} / evidence={status.evidence_checked_at or '未知'}",
        f"- screening_matrix_rows: {status.screening_matrix_rows if status.screening_matrix_rows is not None else '未知'}",
        f"- why_not_payload_rows: {status.why_not_payload_rows if status.why_not_payload_rows is not None else '未知'}",
        f"- liquidity_gate_payload_rows: {status.liquidity_gate_payload_rows if status.liquidity_gate_payload_rows is not None else '未知'}",
        f"- manual_result_path: {status.manual_recommendation_result_path or '無'}",
        f"- report_path: {status.report_path or '未提供'}",
        f"- report_exists: {_bool_text(status.report_exists)}",
        "",
        "安全邊界",
        f"- dry_run: {_bool_text(status.dry_run)}",
        f"- confirm: {_bool_text(status.confirm)}",
        f"- writes_recommendation_result: {_bool_text(status.writes_recommendation_result)}",
        f"- writes_evidence_db: {_bool_text(status.writes_evidence_db)}",
        f"- forward_outcome_writes_evidence_db: {_bool_text(status.forward_outcome_writes_evidence_db)}",
        f"- auto_trading: {_bool_text(status.auto_trading)}",
        f"- lifecycle_action: {_bool_text(status.lifecycle_action)}",
        f"- production evidence/trading write risk: {_bool_text(status.has_production_write_risk)}",
        "",
        "執行狀態",
        f"- data freshness: {status.freshness_status}",
        f"- recommendation snapshot: {status.recommendation_status}",
        f"- evidence dry-run: {status.evidence_status}",
        f"- forward outcomes: {status.forward_outcome_status}",
        f"- pipeline_overall_status: {status.pipeline_overall_status or '未知'}",
        f"- evidence_checked_at: {status.evidence_checked_at or '未知'}",
        f"- freshness warnings: {_join(status.freshness_warnings)}",
        f"- pipeline warnings: {_pipeline_warning_summary(status)}",
        f"- pipeline advisories: {_pipeline_advisory_summary(status)}",
        f"- pipeline_warning_top_counts: {_join_warning_top_counts(status.pipeline_warning_top_counts)}",
        f"- pipeline_advisory_top_counts: {_join_warning_top_counts(status.pipeline_advisory_top_counts)}",
        f"- errors: {_join(status.freshness_errors)}",
        f"- exit_code: {status.exit_code if status.exit_code is not None else '未知'}",
        f"- pipeline_diagnostic_codes: {_join(status.pipeline_diagnostic_codes)}",
        f"- log_path: {status.log_path or '未提供'}",
        f"- forward_outcome_status_path: {status.forward_outcome_status_path or '未提供'}",
    ]
    if status.report_preview:
        lines.extend(["", "Report preview（trimmed）", _trim_report_preview(status.report_preview)])
    return "\n".join(lines)


def _pipeline_action_summary(status: ScheduledEvidenceStatus) -> str:
    """把常見的 pipeline blockers 摘成先做什麼；原始診斷仍保留在明細。"""
    explanations = {
        "watchlist_trigger_not_ready": (
            "觀察清單觸發快照未就緒：檢查 Watchlist pool 與其行情新鮮度／品質；不要手動補候選。"
        ),
        "risk_prompt_not_ready": (
            "風險提示未就緒：先核對 breadth、relative strength/liquidity、sector rotation 的來源日期與品質。"
        ),
        "portfolio_alert_not_ready": (
            "Portfolio Alert 未就緒：確認已綁定的 Paper state、daily status 與持倉欄位。"
        ),
        "recommendation_persisted_missing": (
            "指定決策日沒有可讀的已保存推薦；先核對 canonical recommendation result 與 result ID。"
        ),
        "why_not_exclusion_payload_missing": (
            "Why Not 排除理由 payload 缺件；需補可追溯的推薦輸出，不以空列表代替。"
        ),
        "liquidity_gate_payload_missing": (
            "Liquidity Gate payload 缺件；需補可追溯的流動性判讀輸出。"
        ),
        "forward_dashboard_service_unavailable": (
            "Forward dashboard service 不可用；先恢復服務讀取，再判讀 maturity 或 scheduler readiness。"
        ),
    }
    source_names = {
        "fundamental.monthly_revenues": "月營收",
        "fundamental.quarterly_statements": "季財報",
        "fundamental.current_monthly_observations": "當前月份觀測",
        "fundamental.current_statement_observations": "當前財報觀測",
        "fundamental.statement_availability_map": "財報公告可得性映射",
    }
    gaps = tuple(dict.fromkeys(status.pipeline_blocking_gaps))
    source_gaps = tuple(dict.fromkeys(status.source_qualification_gaps))
    paper_source_status = status.paper_evidence_source_status
    if not gaps and not source_gaps and status.evidence_status in {"", "missing", "unknown"}:
        return "狀態未知；尚無可信的 pipeline blocker 清單。"
    if not gaps and not source_gaps and paper_source_status is None:
        text = "未提供 pipeline blocking gaps；這不等於 Evidence／Gate 已通過。"
        warning_count = status.pipeline_warnings_count
        if warning_count:
            text += f" 仍有 {warning_count} 個 warning occurrences，請看下方 warning 明細。"
        return text
    lines = [f"{len(gaps)} 項 pipeline 阻擋；需逐項補來源或品質證據，不能略過 Gate："] if gaps else []
    if paper_source_status == "not_configured_for_controlled_replay":
        lines.append("本次受控 replay 未設定 Paper source，因此沒有檢查 Paper state/status；這不代表正式帳戶資料缺件，也不代表 Gate 通過。")
    elif paper_source_status == "read_only_source_configured":
        lines.append("本次有指定唯讀 Paper source；此設定本身不代表 Paper 證據或來源資格已通過。")
    elif paper_source_status:
        lines.append(f"Paper evidence input 狀態：{paper_source_status}；請以原始 receipt 核對其意義。")
    lines.extend(f"• {explanations.get(gap, f'{gap}：原始診斷未登錄處理說明，保留原碼供查核。')}" for gap in gaps[:4])
    if len(gaps) > 4:
        lines.append(f"另有 {len(gaps) - 4} 項，見下方原始 blocker 明細。")
    if source_gaps:
        lines.append(f"另有 {len(source_gaps)} 項來源資格缺件：")
        lines.extend(
            f"• {source_names.get(source_id, source_id)}（{source_id}）仍需來源特定的可得時間、品質、授權、PIT 與 coverage 證據。"
            for source_id in source_gaps[:5]
        )
        if len(source_gaps) > 5:
            lines.append(f"另有 {len(source_gaps) - 5} 項來源資格缺件，見下方原始清單。")
        lines.append("機器候選或 Owner 的全面清障授權不會自動接受資料來源。")
    return "\n".join(lines)


def _recommendation_note(status: ScheduledEvidenceStatus) -> str:
    if status.recommendation_status == "manual_observed":
        return "scheduled latest_status missing；manual result observed"
    if status.recommendation_status == "passed":
        return "scheduled latest_status observed"
    if status.recommendation_status == "missing":
        return "recommendation snapshot missing"
    return "review recommendation status"


def _recommendation_cohort_classification_text(status: ScheduledEvidenceStatus) -> str:
    expected_labels = (
        "可用候選",
        "策略排除",
        "缺資料",
        "來源品質問題",
        "其他未判定",
    )
    if (
        status.recommendation_cohort_integrity_basis
        != "canonical_payload_and_index_verified"
        or not status.recommendation_canonical_payload_hash
        or not status.recommendation_cohort_hash
        or status.recommendation_cohort_requested_count is None
        or type(status.recommendation_cohort_quality_missing_count) is not int
        or type(status.recommendation_cohort_quality_degraded_count) is not int
        or status.recommendation_cohort_quality_missing_count < 0
        or status.recommendation_cohort_quality_degraded_count < 0
    ):
        return "snapshot cohort 派生分類：未確認（缺少匹配且已驗證的 canonical cohort）"
    classifications = status.recommendation_cohort_classifications
    if (
        tuple(label for label, _ in classifications) != expected_labels
        or any(type(count) is not int or count < 0 for _, count in classifications)
        or sum(count for _, count in classifications)
        != status.recommendation_cohort_requested_count
    ):
        return "snapshot cohort 派生分類：未確認（分類計數不完整）"
    counts_text = " / ".join(f"{label} {count}" for label, count in classifications)
    return f"snapshot cohort 派生分類（研究用途）：{counts_text}"


def _progress_card_text(status: ScheduledEvidenceStatus) -> str:
    alert = status.evidence_progress_no_new_data_alert or {}
    consecutive = alert.get("consecutive_no_new_data_days")
    alert_text = "告警" if alert.get("alert") else "正常"
    return (
        f"{status.evidence_progress_status} / 無新增 {consecutive if consecutive is not None else '未知'} 天 / "
        f"{alert_text}"
    )


def _progress_detail(status: ScheduledEvidenceStatus) -> str:
    daily = status.evidence_progress_daily or {}
    weekly = status.evidence_progress_weekly or {}
    captures = daily.get("captures") if isinstance(daily.get("captures"), dict) else {}
    maturity = daily.get("maturity") if isinstance(daily.get("maturity"), dict) else {}
    calendar = (
        daily.get("calendar_observation")
        if isinstance(daily.get("calendar_observation"), dict)
        else {}
    )
    alert = status.evidence_progress_no_new_data_alert or {}
    return (
        f"status={status.evidence_progress_status} / "
        f"calendar expected={daily.get('data_expected', '未知')}"
        f"({calendar.get('reason_code', daily.get('data_expected_reason', '未知'))}) / "
        f"daily captures={captures.get('decision_day_count', '未知')} decision days, "
        f"new events={captures.get('new_event_count', '未知')} / "
        f"maturity ready/pending/missing={maturity.get('ready', '未知')}/"
        f"{maturity.get('pending', '未知')}/{maturity.get('missing', '未知')} / "
        f"weekly decision days={weekly.get('capture_decision_day_count', '未知')} / "
        f"no-new={alert.get('consecutive_no_new_data_days', '未知')} days, "
        f"alert={'true' if alert.get('alert') else 'false'}"
    )


def _trim_report_preview(preview: str, *, max_lines: int = 24) -> str:
    selected: list[str] = []
    for line in preview.splitlines():
        if line.strip() == "## Source Coverage":
            selected.append("... report preview trimmed before Source Coverage JSON; open report_path for full diagnostics ...")
            break
        selected.append(line)
        if len(selected) >= max_lines:
            selected.append("... report preview trimmed; open report_path for full diagnostics ...")
            break
    return "\n".join(selected)


def _pipeline_warning_summary(status: ScheduledEvidenceStatus) -> str:
    warnings_count = status.pipeline_warnings_count
    unique_count = status.pipeline_warning_unique_count
    if warnings_count is None and unique_count is None:
        return "無"
    warnings_text = str(warnings_count) if warnings_count is not None else "未知"
    unique_text = str(unique_count) if unique_count is not None else "未知"
    return f"{warnings_text} warning occurrences / {unique_text} warning types"


def _pipeline_advisory_summary(status: ScheduledEvidenceStatus) -> str:
    advisories_count = status.pipeline_advisories_count
    unique_count = status.pipeline_advisory_unique_count
    if advisories_count is None and unique_count is None:
        return "無"
    advisories_text = str(advisories_count) if advisories_count is not None else "未知"
    unique_text = str(unique_count) if unique_count is not None else "未知"
    return f"{advisories_text} advisory occurrences / {unique_text} advisory types"


def _join_warning_top_counts(values: tuple[tuple[str, int], ...]) -> str:
    return ", ".join(f"{warning}={count}" for warning, count in values) if values else "無"


def _join(values: tuple[str, ...]) -> str:
    return ", ".join(values) if values else "無"


def _count_text(value: int | None) -> str:
    return str(value) if value is not None else "未知"


def _horizon_summary(value: object) -> str:
    if not isinstance(value, dict) or not value:
        return "未知"
    parts: list[str] = []
    for horizon in sorted(value, key=_horizon_sort_key):
        item = value.get(horizon)
        counts = _valid_horizon_counts(item)
        if counts is not None:
            parts.append(f"{horizon}:R{counts[0]}/P{counts[1]}/M{counts[2]}")
            continue
        if isinstance(item, dict):
            missing = [name for name in ("ready", "pending", "missing") if name not in item]
            invalid = [
                f"{name}={_short_raw(item.get(name))}"
                for name in ("ready", "pending", "missing")
                if name in item and (type(item[name]) is not int or item[name] < 0)
            ]
            reason = f"缺少 {', '.join(missing)}" if missing else "; ".join(invalid) or "計數無效"
            parts.append(f"{horizon}:未知（{reason}）")
        else:
            parts.append(f"{horizon}:未知（原值：{_short_raw(item)}）")
    return "; ".join(parts) if parts else "未知"


def _recovery_summary(value: object) -> str:
    if not isinstance(value, dict):
        return "未知"
    status = str(value.get("status") or "未知")
    checks = value.get("checks")
    if isinstance(checks, (list, tuple)) and checks:
        return f"{status} / " + ", ".join(str(item) for item in checks)
    return status


def _bool_text(value: bool | None) -> str:
    if value is None:
        return "unknown"
    return "true" if value else "false"


def _load_state_label(status: ScheduledEvidenceStatus) -> str:
    if status.is_stale or status.load_state == MACHINE_STATUS_STALE:
        return format_status_token("stale") + "（保留最後可信資料）"
    if status.load_state == MACHINE_STATUS_UNKNOWN:
        if status.load_checked_at is None and status.machine_status_classification != MACHINE_STATUS_UNKNOWN:
            return format_status_token("current") + "（注入 DTO，未提供 loader metadata）"
        return format_status_token("unknown")
    return format_status_token(status.load_state or "unknown")


def _now_text() -> str:
    return datetime.now(timezone.utc).isoformat()


def _error_line(message: str) -> str:
    for line in str(message or "").splitlines():
        if line.strip():
            return line.strip()
    return "未提供錯誤訊息"
