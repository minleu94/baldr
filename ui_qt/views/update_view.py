"""
數據更新視圖
提供數據更新功能界面
"""

from PySide6.QtWidgets import (
    QToolButton,
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QGroupBox, QProgressBar,
    QTextEdit, QRadioButton, QButtonGroup,
    QDateEdit, QMessageBox, QFormLayout, QSpinBox, QLineEdit,
    QListWidget, QStackedWidget, QFrame, QCalendarWidget, QGridLayout, QComboBox,
    QScrollArea, QSizePolicy, QBoxLayout, QAbstractItemView, QHeaderView, QFileDialog,
    QTableWidget, QTableWidgetItem, QDialog, QDialogButtonBox, QCheckBox,
    QStyledItemDelegate, QStyleOptionViewItem,
)
from PySide6.QtCore import Qt, Signal, QDate, QRect, QSize, QTimer
from PySide6.QtGui import QFont, QColor, QPainter
from typing import Dict, Any, Optional, List, Callable
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import json
from hashlib import sha256
import os
import sqlite3
import subprocess
import sys
import inspect

from ui_qt.workers.task_worker import TaskWorker, ProgressTaskWorker
from ui_qt.widgets.page_header import PageHeader
from ui_qt.widgets.layout_helpers import (
    bind_scroll_area_viewport_width,
    create_more_actions_button,
    ensure_visible_rows,
    set_scroll_content_constraints,
)
from app_module.update_service import UpdateService
from app_module.paper_portfolio_time import taiwan_market_today
from app_module.p0_source_control_center import (
    P0SourceControlCenterDTO,
    P0SourceControlCenterService,
)
from app_module.update_source_status_projection import compose_source_status_projection
from app_module.update_status_timeline import load_data_update_timeline
from app_module.program_readiness_projection import (
    PROGRAM_READINESS_LANE_LABELS,
    PROGRAM_READINESS_LANE_ORDER,
    load_program_readiness,
    project_program_readiness,
)
from app_module.evidence_weekly_approval_input import (
    build_weekly_approval_input,
    read_verified_official_receipt,
    write_weekly_approval_input_packet,
)
from app_module.evidence_weekly_review_decision import (
    write_weekly_review_decision_artifact,
)
from data_module.source_acceptance_decision_registry import parse_source_acceptance_decisions
from data_module.monthly_revenue_snapshot_selection import (
    expected_latest_monthly_revenue_period,
    select_latest_monthly_revenue_snapshot,
)
from ui_qt.widgets.info_button import InfoButton
from ui_qt.widgets.scheduler_status_table import SchedulerStatusTable
from ui_qt.widgets.text_sanitizer import strip_leading_symbol_icon
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.update.update_formatters import (
    format_data_freshness_preview,
    format_freshness_gap,
    format_manual_update_summary,
    format_monthly_revenue_candidate_lines,
    format_monthly_revenue_freshness_gap,
    format_p0_license_capture_status,
    format_p0_owner_decision_details,
    format_p0_route_probe_statuses,
    format_program_readiness_blockers,
    format_program_readiness_lane_progress,
    format_program_readiness_summary,
    format_weekly_collection_details,
    format_scheduler_operations_detail,
    format_source_detail_summary,
    format_status_token,
    get_update_type_name,
    tpex_warning_messages,
)
from data_module.phase3c_backfill_runner import configured_candidate_db_path
from ui_qt.views.update.worker_coordinator import WorkerCoordinator
from ui_qt.views.update.update_all_coordinator import run_update_all
from ui_qt.views.update.source_update_coordinator import (
    SourceUpdateRequest,
    run_broker_branch_merge_and_sync,
    run_daily_merge_and_sync,
)


class CurrentPageStackedWidget(QStackedWidget):
    """依目前顯示分頁計算尺寸提示，避免短子分頁底下殘留過長空白捲動區。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.currentChanged.connect(self._on_page_changed)

    def _on_page_changed(self, _index: int) -> None:
        self.updateGeometry()
        parent = self.parentWidget()
        if parent is not None:
            parent.updateGeometry()

    def _current_page_size(self, *, minimum: bool) -> Any:
        page = self.currentWidget()
        if page is None:
            return super().minimumSizeHint() if minimum else super().sizeHint()
        page_size = page.minimumSizeHint() if minimum else page.sizeHint()
        page_layout = page.layout()
        if page_layout is not None and page_layout.hasHeightForWidth() and page.width() > 0:
            page_size.setHeight(max(page_size.height(), page_layout.totalHeightForWidth(page.width())))
        return page_size

    def sizeHint(self):  # noqa: N802 - Qt override
        return self._current_page_size(minimum=False)

    def minimumSizeHint(self):  # noqa: N802 - Qt override
        return self._current_page_size(minimum=True)


_DAILY_OHLC_SCOPE_LIMITATION = (
    "僅檢查 SQLite daily_prices 已存在列的 OHLC 非 NULL 欄位存在度；"
    "不代表數值有效、市場覆蓋、來源資格或 PIT。"
)


def _safe_nonnegative_int(value: Any) -> int:
    """把服務層計數安全投影到 UI；malformed 值不可中止整個狀態畫面。"""

    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _refresh_qss_property(widget: QWidget, name: str, value: str) -> None:
    """設定語意化 QSS property，並立即刷新已顯示的元件。"""

    widget.setProperty(name, value)
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


def _set_update_group_tone(group: QGroupBox, tone: str = "default") -> None:
    """讓更新頁群組沿用全域主題，只以 tone 表達狀態差異。"""

    _refresh_qss_property(group, "sectionTone", tone)


def _set_update_status_tone(label: QLabel, tone: str = "info") -> None:
    """讓摘要／狀態標籤使用共用深色 status surface。"""

    _refresh_qss_property(label, "role", "status")
    _refresh_qss_property(label, "statusTone", tone)





class StatusCard(QFrame):
    """自訂美化數據狀態卡片，與 QTextEdit 介面相容 (Sci-Fi 暗色風格)"""
    def __init__(self, title: str, icon_str: str = "", parent=None):
        super().__init__(parent)
        self.title = title
        self.icon_str = strip_leading_symbol_icon(icon_str).strip()
        self._raw_text = ""

        self.setObjectName("CardFrame")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)

        # 頂部：圖示 + 標題 + 狀態燈
        header_layout = QHBoxLayout()
        header_layout.setSpacing(6)

        title_prefix = f"{self.icon_str} " if self.icon_str else ""
        self.title_label = QLabel(
            f"<span style='font-size:12px; font-weight:bold; "
            f"color:{MIDNIGHT_ANALYST.text_primary};'>{title_prefix}{title}</span>"
        )
        self.indicator_label = QLabel(
            f"<span style='font-size:11px; color:{MIDNIGHT_ANALYST.text_muted};'>未檢查</span>"
        )

        header_layout.addWidget(self.title_label)
        header_layout.addStretch()
        header_layout.addWidget(self.indicator_label)
        layout.addLayout(header_layout)

        # 中間最新日期
        self.date_label = QLabel(
            f"<span style='color:{MIDNIGHT_ANALYST.text_secondary};'>最新日期：</span>"
            f"<b style='color:{MIDNIGHT_ANALYST.text_primary};'>--</b>"
        )
        self.date_label.setStyleSheet("font-size: 11px;")
        layout.addWidget(self.date_label)

        # 總筆數
        self.records_label = QLabel(
            f"<span style='color:{MIDNIGHT_ANALYST.text_secondary};'>總記錄數：</span>"
            f"<b style='color:{MIDNIGHT_ANALYST.text_primary};'>--</b>"
        )
        self.records_label.setStyleSheet("font-size: 11px;")
        layout.addWidget(self.records_label)

        # 額外來源資訊需能在窄卡片換行，避免期別／覆蓋提示被壓成長橫列。
        self.extra_label = QLabel("")
        self.extra_label.setWordWrap(True)
        self.extra_label.setMinimumWidth(0)
        self.extra_label.setStyleSheet(
            f"color:{MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;"
        )
        self.extra_label.setVisible(False)
        layout.addWidget(self.extra_label)

    def setPlainText(self, text: str):
        """相容 QTextEdit.setPlainText，用於解析並更新卡片 UI"""
        self._raw_text = text

        date_label = "最新日期"
        latest_date = "未知"
        total_records = "--"
        status_str = "unknown"
        extra_info_lines: list[str] = []

        lines = text.split('\n')
        for line in lines:
            if "最新可用日" in line:
                date_label = "最新可用日"
                latest_date = line.split("：")[-1].strip()
            elif "最新日期" in line:
                latest_date = line.split("：")[-1].strip()
            elif "總記錄數" in line:
                total_records = line.split("：")[-1].strip()
            else:
                # 只有真正的「狀態：…」欄位才可改變燈號；placeholder
                # （例如「點擊『檢查數據狀態』…」）不應被誤判成待更新。
                stripped_line = line.strip()
                if stripped_line.startswith("狀態："):
                    status_str = stripped_line.split("：", 1)[1].strip()
                elif stripped_line.startswith("狀態:"):
                    status_str = stripped_line.split(":", 1)[1].strip()
            if (
                "指標檔數" in line
                or "已匯入期別" in line
                or "目前可用期別" in line
                or "待生效" in line
                or "區間" in line
                or "覆蓋率" in line
                or "解析通過率" in line
            ):
                extra_info_lines.append(line.strip())
            elif "讀取模式" in line or "提醒" in line:
                extra_info_lines.append(line.strip())

        self.date_label.setText(
            f"<span style='color:{MIDNIGHT_ANALYST.text_secondary};'>{date_label}：</span>"
            f"<b style='color:{MIDNIGHT_ANALYST.text_primary};'>{latest_date}</b>"
        )
        self.records_label.setText(
            f"<span style='color:{MIDNIGHT_ANALYST.text_secondary};'>總記錄數：</span>"
            f"<b style='color:{MIDNIGHT_ANALYST.text_primary};'>{total_records}</b>"
        )

        if extra_info_lines:
            extra_info = "<br>".join(extra_info_lines)
            self.extra_label.setText(
                f"<span style='color:{MIDNIGHT_ANALYST.text_secondary};'>"
                f"{extra_info}</span>"
            )
            self.extra_label.setVisible(True)
        else:
            self.extra_label.setVisible(False)

        # 燈號只依明確 status token 判定，不再因為描述文字含「最新」就亮綠燈。
        self.indicator_label.setText(self._indicator_markup(status_str, text))

    @staticmethod
    def _indicator_markup(status: str, text: str = "") -> str:
        """把服務狀態轉為可理解且不會假綠的燈號。

        狀態卡是摘要層，不能把 ``partial``、``degraded``、
        ``action_required`` 與 ``running`` 全部壓成「待更新」；那些狀態
        對使用者代表不同的下一步。原始 machine token 仍保留在卡片內文，
        這裡只投影一個短的中文燈號。
        """
        raw_status = str(status or "").strip().lower()
        if not raw_status or raw_status in {"unknown", "未知", "未檢查"}:
            label, color = "未檢查", MIDNIGHT_ANALYST.text_muted
        elif (
            raw_status.startswith(("error", "failed", "failure", "exception"))
            or raw_status.startswith(("missing", "empty", "unavailable", "缺漏", "不可用"))
            or raw_status in {
                "異常",
                "schema_blocked",
                "schema_mismatch",
                "network_failed",
                "audit_unavailable",
                "blocked_provenance",
            }
            or any(marker in text for marker in ("錯誤", "失敗", "異常"))
        ):
            label, color = "異常", MIDNIGHT_ANALYST.status_error
        elif raw_status in {
            "ok",
            "success",
            "current",
            "normal",
            "正常",
            "最新",
            "完成",
        }:
            if "immutable" in text.lower() or "唯讀快照" in text:
                label, color = "待更新", MIDNIGHT_ANALYST.status_warning
            else:
                label, color = "最新", MIDNIGHT_ANALYST.status_success
        elif raw_status in {"running", "in_progress", "started", "執行中", "進行中"}:
            label, color = "進行中", MIDNIGHT_ANALYST.status_info
        elif raw_status in {"partial", "部分完成", "部分可用"}:
            label, color = "部分完成", MIDNIGHT_ANALYST.status_warning
        elif raw_status in {
            "degraded",
            "warning",
            "passed_with_warnings",
            "需注意",
            "freshness 異常",
        }:
            label, color = "需注意", MIDNIGHT_ANALYST.status_warning
        elif raw_status in {
            "action_required",
            "需處理",
            "attention",
            "blocked_insufficient_storage",
            "direct_chain_storage_preflight_blocked",
            "磁碟空間不足",
        }:
            color = (
                MIDNIGHT_ANALYST.status_error
                if raw_status in {
                    "blocked_insufficient_storage",
                    "direct_chain_storage_preflight_blocked",
                }
                else MIDNIGHT_ANALYST.status_warning
            )
            label = "需處理"
        elif raw_status in {
            "official_no_data",
            "no_data",
            "no_data_skipped_dates",
            "官方無資料",
        }:
            label, color = "官方無資料", MIDNIGHT_ANALYST.status_warning
        elif raw_status in {"date_mismatch", "日期不符"}:
            label, color = "日期不符", MIDNIGHT_ANALYST.status_warning
        elif raw_status in {
            "waiting_for_external_input",
            "waiting_for_formal_inputs",
            "waiting_for_time",
            "等待外部輸入",
            "等待 formal 輸入",
            "等待真實時間",
        }:
            label, color = "等待輸入", MIDNIGHT_ANALYST.status_warning
        elif raw_status in {
            "pending_human_review",
            "manual_review_required",
            "governance_review",
            "待人工覆核",
            "待治理審核",
        }:
            label, color = "待人工覆核", MIDNIGHT_ANALYST.status_warning
        elif raw_status in {
            "not_computable",
            "not_computable_cost_ledger_missing",
        } or raw_status.startswith("尚不可計算"):
            label, color = "尚不可計算", MIDNIGHT_ANALYST.status_warning
        elif raw_status in {
            "candidate_available",
            "candidate_only",
            "contract_only",
            "research_shadow",
            "research_only",
            "research_only_degraded",
            "ready_for_merge",
            "already_merged",
            "preview",
            "staging",
            "候選可用",
            "可併入候選",
            "已併入",
            "預覽",
            "候選暫存",
            "僅限候選",
            "僅有契約",
            "研究影子",
            "研究受限",
        }:
            label, color = "候選／研究", f"{MIDNIGHT_ANALYST.status_error}"
        elif raw_status in {
            "not_configured",
            "not_supplied",
            "not_observed",
            "not_available",
            "未設定",
            "未提供",
            "未觀測",
            "尚未觀測",
            "尚未建立",
        }:
            label, color = "未設定", MIDNIGHT_ANALYST.text_muted
        elif raw_status in {
            "blocked",
            "merge_blocked",
            "blocked_provenance",
            "已阻擋",
            "合併受阻",
            "來源證據受阻",
            "invalid",
            "格式異常",
        }:
            label, color = "已阻擋", MIDNIGHT_ANALYST.status_error
        else:
            label, color = "待更新", MIDNIGHT_ANALYST.status_warning
        return f"<span style='font-size:11px; color:{color};'>{label}</span>"

    def toPlainText(self) -> str:
        """相容 QTextEdit.toPlainText"""
        return self._raw_text

    def setReadOnly(self, ro: bool):
        """相容 QTextEdit.setReadOnly"""
        pass

    def setMaximumHeight(self, h: int):
        """相容 QTextEdit.setMaximumHeight"""
        pass

    def clear(self):
        """清除卡片"""
        self._raw_text = ""
        self.date_label.setText("最新日期：--")
        self.records_label.setText("總記錄數：--")
        self.extra_label.setVisible(False)
        self.indicator_label.setText(f"<span style='font-size:11px; color:{MIDNIGHT_ANALYST.text_secondary};'>未檢查</span>")


class _UpdateNavCategoryDelegate(QStyledItemDelegate):
    """在 12 項導覽列維持 12 個索引的前提下，視覺分組為正式資料／候選與研究／唯讀檢視。"""

    _GROUP_HEADERS = {
        0: "正式資料",
        7: "候選與研究",
        10: "唯讀檢視",
    }
    _GROUP_ACCENTS = {
        0: MIDNIGHT_ANALYST.accent,
        7: MIDNIGHT_ANALYST.status_warning,
        10: MIDNIGHT_ANALYST.status_info,
    }

    def _header_height(self, option: QStyleOptionViewItem) -> int:
        return option.fontMetrics.height() + 10

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:  # noqa: N802
        base = super().sizeHint(option, index)
        if index.row() in self._GROUP_HEADERS:
            return QSize(base.width(), base.height() + self._header_height(option))
        return base

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:  # noqa: N802
        title = self._GROUP_HEADERS.get(index.row())
        if title is None:
            super().paint(painter, option, index)
            return
        header_h = self._header_height(option)
        header_rect = QRect(option.rect.left(), option.rect.top(), option.rect.width(), header_h)
        painter.save()
        painter.fillRect(header_rect, QColor(MIDNIGHT_ANALYST.surface_2))
        accent_color = QColor(self._GROUP_ACCENTS.get(index.row(), MIDNIGHT_ANALYST.accent))
        painter.fillRect(QRect(header_rect.left(), header_rect.top() + 3, 3, header_h - 6), accent_color)
        painter.setPen(QColor(MIDNIGHT_ANALYST.border))
        painter.drawLine(header_rect.left(), header_rect.bottom(), header_rect.right(), header_rect.bottom())
        header_font = QFont(option.font)
        header_font.setPointSize(max(8, header_font.pointSize() - 1))
        header_font.setBold(True)
        painter.setFont(header_font)
        painter.setPen(accent_color)
        painter.drawText(header_rect.adjusted(10, 0, -6, 0), Qt.AlignVCenter | Qt.AlignLeft, title)
        painter.restore()

        item_option = QStyleOptionViewItem(option)
        item_option.rect = option.rect.adjusted(0, header_h, 0, 0)
        super().paint(painter, item_option, index)


class UpdateView(QWidget):
    """數據更新視圖"""

    def __init__(
        self,
        update_service: UpdateService,
        parent=None,
        *,
        p0_source_audit_path: str | Path | None = None,
        p0_license_evidence_path: str | Path | None = None,
        p0_source_decision_path: str | Path | None = None,
        data_update_status_path: str | Path | None = None,
        data_update_history_path: str | Path | None = None,
        data_freshness_status_path: str | Path | None = None,
        tpex_status_path: str | Path | None = None,
        program_readiness_path: str | Path | None = None,
        program_readiness_live_inspection: bool = False,
        weekly_collection_sidecar_path: str | Path | None = None,
    ):
        """初始化數據更新視圖

        Args:
            update_service: 數據更新服務實例
            parent: 父窗口
        """
        super().__init__(parent)
        self.update_service = update_service
        try:
            self._market_date_at_start: date | None = taiwan_market_today()
            self._market_date_error: str | None = None
        except Exception as exc:
            self._market_date_at_start = None
            self._market_date_error = str(exc).strip() or type(exc).__name__
        self.p0_source_audit_path = (
            Path(p0_source_audit_path).expanduser().resolve()
            if p0_source_audit_path is not None
            else None
        )
        self.p0_license_evidence_path = (
            Path(p0_license_evidence_path).expanduser().resolve()
            if p0_license_evidence_path is not None
            else None
        )
        self.p0_source_decision_path = (
            Path(p0_source_decision_path).expanduser().resolve()
            if p0_source_decision_path is not None
            else None
        )
        output_root = getattr(self.update_service.config, "output_root", None)
        meta_data_dir = getattr(
            self.update_service.config,
            "meta_data_dir",
            Path(getattr(self.update_service.config, "data_root", ".")) / "meta_data",
        )

        def _status_path(value: str | Path | None, fallback: Path | None) -> Path | None:
            if value is not None:
                return Path(value).expanduser().resolve()
            return fallback.expanduser().resolve() if fallback is not None else None

        output_root_path = Path(output_root) if output_root is not None else None
        self.weekly_receipt_root = output_root_path
        self.data_update_status_path = _status_path(
            data_update_status_path,
            output_root_path / "scheduled" / "data_update_quick" / "latest_status.json"
            if output_root_path is not None
            else None,
        )
        self.data_update_history_path = _status_path(
            data_update_history_path,
            output_root_path / "scheduled" / "data_update_quick" / "history.jsonl"
            if output_root_path is not None
            else None,
        )
        self.data_freshness_status_path = _status_path(
            data_freshness_status_path,
            output_root_path / "scheduled" / "data_freshness" / "latest_status.json"
            if output_root_path is not None
            else None,
        )
        self.tpex_status_path = _status_path(
            tpex_status_path,
            Path(meta_data_dir) / "tpex_full_refresh_status.json",
        )
        self.program_readiness_path = (
            Path(program_readiness_path).expanduser().resolve()
            if program_readiness_path is not None
            else None
        )
        self.program_readiness_live_inspection = bool(program_readiness_live_inspection)
        self.weekly_collection_sidecar_path = (
            Path(weekly_collection_sidecar_path).expanduser().resolve()
            if weekly_collection_sidecar_path is not None
            else (
                output_root_path
                / "scheduled"
                / "v2_2_weekly_collection"
                / "evidence_scheduler.db"
                if output_root_path is not None
                else None
            )
        )
        self._p0_control_center_service = P0SourceControlCenterService()
        self._p0_source_rows: list[dict[str, Any]] = []
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._responsive_narrow: bool | None = None
        self._loaded_detail_sources: set[str] = set()

        # Worker
        self.worker: Optional[TaskWorker] = None
        self._worker_coordinator = WorkerCoordinator[TaskWorker]()
        self._active_workers = self._worker_coordinator.active_workers
        self._last_progress = 0
        self._active_update_operation = "資料更新"
        self._active_update_start_date: str | None = None
        self._active_update_end_date: str | None = None
        self.tpex_refresh_state_file = Path(meta_data_dir) / "tpex_full_refresh_status.json"
        self._tpex_background_process: Optional[subprocess.Popen] = None
        self._tpex_cancel_file = self.tpex_refresh_state_file.with_name(
            self.tpex_refresh_state_file.name + ".cancel"
        )
        self._tpex_cancel_requested = False
        self._tpex_process_exit_code: int | None = None
        self._shutdown_requested = False
        self._institutional_daily_worker: TaskWorker | None = None
        self._daily_ohlc_worker: TaskWorker | None = None
        self._status_check_worker: TaskWorker | None = None

        self._setup_ui()

    def _start_worker(self, worker: TaskWorker, *, operation_kind: str = "read") -> TaskWorker:
        """保留背景 worker 生命週期，並阻擋寫入型工作彼此重疊。"""
        if self._shutdown_requested:
            # 關閉請求後，queued UI callback 仍可能抵達；預先標記 worker
            # 取消，讓呼叫端既有的 ``worker.start()`` 只完成一個短生命週期，
            # 不會在收尾期間重新啟動資料／網路／SQLite 工作。
            cancel = getattr(worker, "cancel", None)
            if callable(cancel):
                cancel(cooperative=True, wait=False)
        self.worker = self._worker_coordinator.start(
            worker,
            kind=operation_kind,
            exclusive=operation_kind == "write",
        )
        if operation_kind == "write":
            self._set_cancel_control_visible(True)
        # 先註冊清理 callback，再由呼叫端接上完成處理，讓完成回呼開始
        # 下一個唯讀狀態檢查時，前一個寫入 worker 已從互斥集合釋放。
        worker.finished.connect(
            lambda _payload, current_worker=worker: self._release_worker(current_worker)
        )
        worker.error.connect(
            lambda _message, current_worker=worker: self._release_worker(current_worker)
        )
        if hasattr(worker, "cancelled"):
            worker.cancelled.connect(lambda current_worker=worker: self._release_worker(current_worker))
            worker.cancelled.connect(lambda current_worker=worker: self._on_worker_cancelled(current_worker))
        return worker

    def _release_worker(self, worker: TaskWorker):
        self.worker = self._worker_coordinator.release(worker)
        if not self._worker_coordinator.has_active("write"):
            self._set_cancel_control_visible(False)

    def _set_cancel_control_visible(self, visible: bool) -> None:
        """控制目前寫入型 worker 的合作式取消按鈕。"""
        button = getattr(self, "cancel_update_btn", None)
        if button is None:
            return
        button.setVisible(visible)
        button.setEnabled(visible)
        if visible:
            button.setText("取消目前工作")

    def _request_current_worker_cancel(self) -> None:
        """送出非阻塞取消請求，等待服務在安全邊界收尾。"""
        workers = list(self._worker_coordinator.active_workers_for("write"))
        requested = 0
        for worker in workers:
            cancel = getattr(worker, "cancel", None)
            if not callable(cancel):
                continue
            try:
                cancel(cooperative=True, wait=False)
                requested += 1
            except Exception as exc:
                self._log(f"取消背景工作請求失敗：{exc}")

        button = getattr(self, "cancel_update_btn", None)
        if button is not None:
            button.setEnabled(False)
        message = (
            "已送出合作式取消，等待目前日期／檔案操作安全收尾…"
            if requested
            else "目前背景工作沒有可用的合作式取消介面，仍會等待其安全完成。"
        )
        if hasattr(self, "progress_label"):
            self.progress_label.setVisible(True)
            self.progress_label.setText(message)
        if hasattr(self, "log_text"):
            self._log(message)

    def _restore_write_controls_after_cancel(self) -> None:
        """取消後恢復可操作按鈕，避免 UI 永久停在「處理中」。"""
        defaults = {
            "quick_update_all_btn": "快速更新 (跳過大型合併)",
            "safe_update_all_btn": "安全更新 (完整 CSV + SQLite)",
            "daily_update_btn": "手動下載此資料源",
            "market_update_btn": "手動下載此資料源",
            "industry_update_btn": "手動下載此資料源",
            "broker_branch_update_btn": "手動下載此資料源",
            "merge_btn": "合併每日股價",
            "force_merge_btn": "強制重新合併所有每日股價",
            "merge_broker_branch_btn": "合併券商分點",
            "calculate_tech_btn": "計算技術指標",
            "institutional_flow_update_btn": "更新至最新候選",
            "credit_transaction_update_btn": "更新至最新候選",
            "tdcc_shareholding_update_btn": "抓取最新週候選",
            "monthly_revenue_fetch_btn": "抓取最新候選快照",
            "monthly_revenue_dry_run_btn": "先檢查，不寫入",
            "monthly_revenue_apply_btn": "確認後寫入歷史月營收",
        }
        for attr, label in defaults.items():
            button = getattr(self, attr, None)
            if button is None:
                continue
            button.setEnabled(True)
            button.setText(label)

    def _on_worker_cancelled(self, worker: TaskWorker) -> None:
        """顯示合作式取消已收尾，並清理共用進度狀態。"""
        self._release_worker(worker)
        self._invalidate_detail_cache()
        self._render_manual_update_summary(
            "cancelled",
            message="已送出合作式取消；已完成的檔案／資料庫寫入保留。",
        )
        self._restore_write_controls_after_cancel()
        sync_label = getattr(self, "sqlite_sync_status_label", None)
        if sync_label is not None and "執行中" in sync_label.text():
            self._set_sqlite_sync_status(
                {
                    "cancelled": True,
                    "source": "目前工作",
                    "message": "尚未完成 SQLite 同步",
                }
            )
        if hasattr(self, "progress_bar"):
            self.progress_bar.setVisible(False)
        if hasattr(self, "progress_label"):
            self.progress_label.setVisible(False)
        if hasattr(self, "log_text"):
            self._log("背景工作已取消；已完成的檔案／資料庫寫入保留，請重新檢查資料狀態。")

    def _attach_worker_cleanup(self, worker: TaskWorker):
        """向後相容的清理掛接；_start_worker 已先註冊同等保護。"""
        worker.finished.connect(lambda _payload, current_worker=worker: self._release_worker(current_worker))
        worker.error.connect(lambda _message, current_worker=worker: self._release_worker(current_worker))

    def _has_active_write_worker(self) -> bool:
        return self._worker_coordinator.has_active("write")

    def _reject_busy_write(self, operation_name: str) -> bool:
        """拒絕重疊寫入／匯出工作；唯讀狀態查詢仍可並行。"""
        if self._shutdown_requested:
            message = f"視窗正在安全關閉，略過「{operation_name}」的新工作。"
            if hasattr(self, "log_text"):
                self._log(message)
            return True
        if not self._has_active_write_worker() and not self.has_running_background_process():
            return False
        message = f"已有背景工作進行中，無法同時執行「{operation_name}」。請等待目前工作完成。"
        if hasattr(self, "log_text"):
            self._log(message)
        if hasattr(self, "parent"):
            QMessageBox.information(self, "背景工作進行中", message)
        return True

    def _reset_progress(self) -> None:
        self._last_progress = 0

    def _render_manual_update_summary(
        self,
        status: str,
        *,
        message: Any = "",
        result: Dict[str, Any] | None = None,
        progress: Any = None,
    ) -> None:
        """Render the current manual update attempt independently of scheduler artifacts."""

        payload = result if isinstance(result, dict) else {}
        label = getattr(self, "data_update_action_summary_label", None)
        if label is None:
            return

        def _count_items(value: Any) -> int | None:
            return len(value) if isinstance(value, (list, tuple, set)) else None

        text = format_manual_update_summary(
            self._active_update_operation,
            status,
            message or payload.get("message"),
            start_date=self._active_update_start_date,
            end_date=self._active_update_end_date,
            updated_count=_count_items(payload.get("updated_dates")),
            failed_count=_count_items(payload.get("failed_dates")),
            failed_step=payload.get("failed_step"),
            warnings=payload.get("warnings") or (),
            progress=progress,
        )
        label.setText(text)
        normalized = str(status or "unknown").strip().lower()
        tone = {
            "success": "success",
            "passed": "success",
            "completed": "success",
            "running": "info",
            "in_progress": "info",
            "cancelled": "warning",
            "failed": "error",
            "failure": "error",
            "error": "error",
        }.get(normalized, "warning" if normalized in {"warning", "partial"} else "info")
        _set_update_status_tone(label, tone)

    def _set_progress(self, message: str, percentage: int) -> int:
        """更新共用進度列，保證單一工作生命週期內不倒退。"""
        try:
            requested = max(0, min(100, int(percentage)))
        except (TypeError, ValueError):
            requested = self._last_progress
        displayed = max(self._last_progress, requested)
        self._last_progress = displayed
        if self.progress_bar.maximum() == 0:
            self.progress_bar.setRange(0, 100)
        self.progress_label.setText(message)
        self.progress_bar.setValue(displayed)
        return displayed

    @staticmethod
    def _safe_sync_record_count(value: Any) -> int:
        """把同步筆數正規化為非負整數，避免 UI 因 malformed payload 中止。"""
        try:
            return max(0, int(value or 0))
        except (TypeError, ValueError):
            return 0

    def _set_sqlite_sync_status(
        self,
        sync_result: Any,
        *,
        context: str = "",
    ) -> str:
        """在進度列下方投影最後一次 SQLite 同步結果。"""
        label = getattr(self, "sqlite_sync_status_label", None)
        payload = sync_result if isinstance(sync_result, dict) else {}
        source = str(payload.get("source") or context or "資料來源").strip()
        table = str(payload.get("table") or "").strip()
        records = self._safe_sync_record_count(payload.get("synced_records"))
        message = str(payload.get("message") or "").strip()
        if payload.get("cancelled"):
            state = "已取消"
            tone = "warning"
        elif payload.get("status") in {"running", "in_progress"}:
            state = "執行中"
            tone = "info"
        elif payload.get("success") is True:
            state = "完成"
            tone = "success"
        elif payload:
            state = "失敗"
            tone = "error"
        else:
            state = "尚未執行"
            tone = "info"

        details = [f"SQLite 同步：{state}"]
        if source and state != "尚未執行":
            details.append(f"來源 {source}")
        if table:
            details.append(f"table {table}")
        if state == "完成":
            details.append(f"{records:,} 筆")
        if message:
            details.append(message)
        display = "｜".join(details)
        if label is not None:
            label.setText(display)
            _set_update_status_tone(label, tone)
        return display

    def _collect_sqlite_sync_results(self, result: Any) -> list[dict[str, Any]]:
        """從一鍵更新結果收集所有 SQLite 同步步驟，包含失敗步驟。"""
        if not isinstance(result, dict):
            return []
        candidates: list[dict[str, Any]] = []
        for item in result.get("completed_steps") or []:
            if not isinstance(item, dict) or "同步" not in str(item.get("step", "")):
                continue
            payload = item.get("result")
            if isinstance(payload, dict):
                candidates.append(payload)
        failed_step = str(result.get("failed_step") or "")
        failed_payload = result.get("step_result")
        if "同步" in failed_step and isinstance(failed_payload, dict):
            candidates.append(failed_payload)
        return candidates

    def _set_sqlite_sync_status_from_update_all(self, result: Any) -> str:
        """顯示一鍵更新的 SQLite 同步彙總，避免只看到下載完成。"""
        payloads = self._collect_sqlite_sync_results(result)
        if not payloads:
            return self._set_sqlite_sync_status(None)
        failed = sum(1 for payload in payloads if payload.get("success") is False)
        records = sum(
            self._safe_sync_record_count(payload.get("synced_records"))
            for payload in payloads
        )
        state = "失敗" if failed else "完成"
        summary = {
            "success": failed == 0,
            "source": f"{len(payloads)} 個同步步驟",
            "table": "",
            "synced_records": records,
            "message": f"{state} {len(payloads) - failed}/{len(payloads)} 個步驟"
            f"，共 {records:,} 筆" if failed == 0 else
            f"{state} {failed}/{len(payloads)} 個步驟，共 {records:,} 筆",
        }
        return self._set_sqlite_sync_status(summary)

    def _invalidate_detail_cache(self) -> None:
        """寫入型工作完成後，強制下一次進入來源頁重新查詢。"""
        self._loaded_detail_sources.clear()

    def _read_tpex_background_state(self) -> Dict[str, Any]:
        """讀取目前 TPEX 狀態；狀態損壞時回傳空 payload 但不阻塞 UI。"""

        try:
            raw = json.loads(self.tpex_refresh_state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return raw if isinstance(raw, dict) else {}

    def _restore_tpex_background_controls(self) -> None:
        button = getattr(self, "tpex_background_btn", None)
        if button is None:
            return
        button.setEnabled(True)
        button.setText("背景補齊 TPEX + 技術指標")

    def _observe_tpex_background_process(self) -> bool:
        """回收已結束的 TPEX process，並把異常退出寫回明確狀態。"""

        process = self._tpex_background_process
        if process is None:
            return False
        try:
            exit_code = process.poll()
        except Exception as exc:  # pragma: no cover - OS handle failure path
            # Popen 的 process handle 不應在 view 壽命內失效；若 OS 回報
            # 例外，保留 process reference 並持續阻擋關閉，避免把未知的
            # 外部 writer 留在背景而造成資料／lock 風險。
            self._log(f"TPEX 背景程序狀態查詢失敗，暫緩關閉：{exc}")
            return True
        if exit_code is None:
            return True

        self._tpex_background_process = None
        try:
            self._tpex_process_exit_code = int(exit_code)
        except (TypeError, ValueError):
            self._tpex_process_exit_code = None

        state = self._read_tpex_background_state()
        status = str(state.get("status") or "").strip().lower()
        cancelled_completed = status == "cancelled" and bool(
            state.get("cancel_completed")
        )
        terminal_statuses = {"done", "done_with_warning", "failed"}
        # A non-zero child exit always wins over a stale success/cancellation
        # receipt.  The process has ended, so the UI may release the close
        # blocker, but the durable diagnostic must remain ``failed`` with the
        # observed exit code rather than claiming a safe cancellation.
        nonzero_exit_conflict = (
            self._tpex_process_exit_code is not None
            and self._tpex_process_exit_code != 0
            and (status in {"done", "done_with_warning"} or cancelled_completed)
        )
        if nonzero_exit_conflict:
            cancel_requested = bool(state.get("cancel_requested")) or self._tpex_cancel_file.exists()
            state.update(
                {
                    "status": "failed",
                    "cancel_requested": cancel_requested,
                    "cancel_completed": False,
                    "message": (
                        "TPEX 背景程序退出碼非零，覆寫舊的完成／取消收據，"
                        f"退出碼={exit_code}"
                    ),
                    "process_exit_code": self._tpex_process_exit_code,
                }
            )
            self._write_tpex_background_status(state)
        elif status not in terminal_statuses and not cancelled_completed:
            cancel_requested = bool(state.get("cancel_requested")) or self._tpex_cancel_file.exists()
            state.update(
                {
                    # A marker is only a request.  The child must write
                    # cancel_completed=True before the UI may call this a
                    # safe cancellation; a crash or partial state is failed.
                    "status": "failed",
                    "cancel_requested": cancel_requested,
                    "cancel_completed": False,
                    "message": f"TPEX 背景程序已結束但未完成安全收尾，退出碼={exit_code}",
                    "process_exit_code": self._tpex_process_exit_code,
                }
            )
            self._write_tpex_background_status(state)
        self._restore_tpex_background_controls()
        self._log(
            "TPEX 背景程序已結束："
            f"exit_code={self._tpex_process_exit_code}，狀態={state.get('status', status or 'unknown')}"
        )
        return False

    def _request_tpex_background_cancel(self) -> bool:
        """以 cancel marker 通知獨立流程在安全邊界停止。"""

        process = self._tpex_background_process
        if process is None or not self._observe_tpex_background_process():
            return False
        if self._tpex_cancel_requested:
            return True
        try:
            self._tpex_cancel_file.parent.mkdir(parents=True, exist_ok=True)
            self._tpex_cancel_file.write_text(
                datetime.now().isoformat(timespec="seconds"),
                encoding="ascii",
            )
            # The child owns the execution state JSON while it is alive.  Do
            # not read-then-write ``status=cancelling`` here: the child could
            # publish a terminal done/cancelled receipt between those two
            # operations and the UI would overwrite it.  The marker is the
            # sole cancellation request; the visible label is UI-local.
            self._tpex_cancel_requested = True
            self._set_tpex_background_status_label(
                "cancelling",
                message="已送出合作式取消，等待安全收尾…",
                level="warning",
            )
            self._log(
                f"已通知 TPEX 背景程序合作式取消：PID={getattr(process, 'pid', '-') }；"
                "不強制終止外部 writer。"
            )
            return True
        except Exception as exc:  # pragma: no cover - filesystem failure path
            self._log(f"TPEX 合作式取消通知失敗：{exc}")
            return False

    def _running_update_workers(self) -> list[TaskWorker]:
        """取得仍在跑的 local worker，丟棄已刪除／已結束 wrapper。"""

        running: list[TaskWorker] = []
        for worker in list(self._active_workers):
            try:
                is_running = bool(worker.isRunning())
            except RuntimeError:
                self._release_worker(worker)
                continue
            if is_running:
                running.append(worker)
            else:
                # native QThread 已停止但 queued result/cleanup 尚未抵達；
                # 不再把它當作關閉阻塞，且仍由 TaskWorker native finished
                # lifecycle 負責 QObject deferred deletion。
                self._release_worker(worker)
        return running

    def begin_shutdown(self) -> bool:
        """鎖住新工作並送出一次冪等的合作式關閉請求。"""

        self._shutdown_requested = True
        return self.request_cooperative_shutdown()

    def has_running_background_process(self) -> bool:
        """TPEX 獨立程序未結束時，主視窗不得假裝可安全關閉。"""

        return self._observe_tpex_background_process()

    def request_cooperative_shutdown(self) -> bool:
        """停止新工作、通知既有 worker／TPEX，回傳是否已安全完成。"""

        self._shutdown_requested = True
        for worker in self._running_update_workers():
            try:
                cancel = getattr(worker, "cancel", None)
            except RuntimeError:
                self._release_worker(worker)
                continue
            if not callable(cancel):
                continue
            try:
                cancel(cooperative=True, wait=False)
            except RuntimeError:
                self._release_worker(worker)
        self._request_tpex_background_cancel()
        return not self._running_update_workers() and not self.has_running_background_process()

    def _setup_ui(self):
        """設置 UI"""
        # 最外層主布局：左側導覽列固定、右側上方為分頁內容捲動區，
        # 右側下方固定停駐共用進度條、取消鈕、SQLite 同步狀態與日誌主控台。
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(12, 8, 12, 8)
        outer_layout.setSpacing(6)

        # 1. 隱藏的 Radio Buttons（保留底層代碼的屬性相容性，使之不受改動影響）
        self.hidden_widget = QWidget()
        hidden_layout = QVBoxLayout(self.hidden_widget)
        self.update_type_group = QButtonGroup(self)
        self.daily_radio = QRadioButton("每日股票數據")
        self.market_radio = QRadioButton("大盤指數數據")
        self.industry_radio = QRadioButton("產業指數數據")
        self.broker_branch_radio = QRadioButton("券商分點資料")
        self.update_type_group.addButton(self.daily_radio, 0)
        self.update_type_group.addButton(self.market_radio, 1)
        self.update_type_group.addButton(self.industry_radio, 2)
        self.update_type_group.addButton(self.broker_branch_radio, 3)
        self.daily_radio.setChecked(True)
        hidden_layout.addWidget(self.daily_radio)
        hidden_layout.addWidget(self.market_radio)
        hidden_layout.addWidget(self.industry_radio)
        hidden_layout.addWidget(self.broker_branch_radio)
        self.hidden_widget.setVisible(False)
        outer_layout.addWidget(self.hidden_widget)

        # 2. 隱藏的全域日期變數（使底層一鍵更新/單項更新抓取 UI 輸入的邏輯直接生效）
        self.end_date = QDateEdit()
        self.end_date.setDate(self._default_taiwan_market_qdate(self.end_date))
        self._configure_date_edit(self.end_date)
        self.lookback_days = QSpinBox()
        self.lookback_days.setRange(1, 365)
        self.lookback_days.setValue(10)

        # 3. 左右分欄的導覽區域
        workbench_layout = QHBoxLayout()
        workbench_layout.setSpacing(12)
        self.workbench_layout = workbench_layout

        # 左側導覽列
        self.nav_list = QListWidget()
        self.nav_list.setWordWrap(True)
        self.nav_list.setUniformItemSizes(False)
        self.nav_list.setObjectName("updateNavigation")
        self.nav_list.setFixedWidth(160)
        self.nav_list.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        self.nav_list.setItemDelegate(_UpdateNavCategoryDelegate(self.nav_list))

        self._nav_items = [
            ("all", "全部資料"),
            ("daily", "每日股價"),
            ("market", "大盤指數"),
            ("industry", "產業指數"),
            ("broker_branch", "券商分點"),
            ("technical", "技術指標"),
            ("monthly_revenue", "月營收"),
            ("institutional_flow", "三大法人"),
            ("credit_transaction", "信用交易"),
            ("tdcc_shareholding", "集保股權"),
            ("scheduler_status", "排程狀態"),
            ("db_inspector", "SQLite 資料檢視"),
        ]
        nav_group_tips = {
            "all": "【正式資料・總覽】全域狀態檢查、快速／安全更新與 Gate 缺口總覽",
            "daily": "【正式資料】TWSE + TPEX 每日股價維護、合併與 OHLC 檢查",
            "market": "【正式資料】加權與大盤指數下載並同步至 market_indices",
            "industry": "【正式資料】產業分類指數下載並同步至 industry_indices",
            "broker_branch": "【正式資料】MoneyDJ 追蹤分點下載、合併與同步至 broker_flows",
            "technical": "【正式資料】計算個股技術指標並同步至 technical_indicators",
            "monthly_revenue": "【正式資料／現況】MOPS 月營收候選抓取、檢查、寫入與現況研究",
            "institutional_flow": "【候選與研究 (隔離)】三大法人 Candidate DB 更新與固定批次檢視",
            "credit_transaction": "【候選與研究 (隔離)】信用交易 Candidate DB 更新",
            "tdcc_shareholding": "【候選與研究 (隔離)】集保股權最新週快照 Candidate DB 更新",
            "scheduler_status": "【唯讀檢視】唯讀排程狀態與 artifact 觀測",
            "db_inspector": "【唯讀檢視】唯讀 SQLite 資料表內容檢視",
        }
        for key, label in self._nav_items:
            self.nav_list.addItem(label)
            item = self.nav_list.item(self.nav_list.count() - 1)
            if item is not None and key in nav_group_tips:
                item.setToolTip(nav_group_tips[key])
        self._nav_visible_rows_height = ensure_visible_rows(self.nav_list, 5)

        # 右側主容器：上方可捲動分頁區 + 下方固定進度／日誌停駐區
        right_pane = QWidget(self)
        right_pane.setObjectName("updateRightPane")
        right_pane.setMinimumWidth(0)
        right_pane.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        right_layout = QVBoxLayout(right_pane)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(5)

        self.content_scroll = QScrollArea(right_pane)
        self.content_scroll.setObjectName("updateContentScroll")
        self.content_scroll.setFrameShape(QFrame.NoFrame)
        self.content_scroll.setWidgetResizable(True)
        self.content_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.content_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.content_scroll.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)

        # 右側堆疊視窗
        self.content_stack = CurrentPageStackedWidget()
        self.content_stack.setObjectName("updateContentWidget")
        self.content_stack.setMinimumWidth(0)
        self.content_stack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.content_widget = self.content_stack
        self.content_scroll.setWidget(self.content_stack)
        bind_scroll_area_viewport_width(self.content_scroll, self.content_stack)
        set_scroll_content_constraints(self.content_stack)
        right_layout.addWidget(self.content_scroll, stretch=1)

        # 建立看板（全部資料）頁面
        all_page = QWidget()
        all_page.setMinimumWidth(0)
        all_page.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.all_page = all_page
        all_layout = QVBoxLayout(all_page)
        all_layout.setSpacing(4)
        all_layout.setContentsMargins(0, 0, 4, 4)

        # 頂部標題列（窄窗時將標題與右側狀態檢查按鈕分行，避免互相擠壓）
        self._title_bar_layout = QBoxLayout(QBoxLayout.LeftToRight)
        self._title_bar_layout.setSpacing(8)
        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        title = QLabel("資料更新看板")
        title.setWordWrap(True)
        title_font = QFont()
        title_font.setPointSize(17)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setProperty("role", "page-title")
        title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; padding-bottom: 2px; "
            f"border-bottom: 2px solid {MIDNIGHT_ANALYST.accent};"
        )
        title_row.addWidget(title)
        title_row.addStretch()
        self._title_actions_row = QHBoxLayout()
        self._title_actions_row.setSpacing(6)
        info_btn = InfoButton("update", self)
        self._title_actions_row.addWidget(info_btn)
        self._title_bar_layout.addLayout(title_row, 1)
        self._title_bar_layout.addLayout(self._title_actions_row)
        all_layout.addLayout(self._title_bar_layout)

        # 看板說明
        desc_label = QLabel("此處提供整個系統的資料狀態概覽。您可以點選下方一鍵快速／安全更新同步最新資料，或點選左側進行個別資料維護。")
        desc_label.setProperty("role", "muted")
        desc_label.setStyleSheet("font-size: 12px;")
        desc_label.setWordWrap(True)
        desc_label.setMinimumWidth(0)
        desc_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.overview_more_button = create_more_actions_button(
            "展開看板說明",
            targets=[desc_label],
            expanded=False,
            tooltip_collapsed="展開看板說明",
            tooltip_expanded="收合看板說明",
            object_name="updateOverviewMoreButton",
            accessible_name="展開或收合數據更新看板說明",
            parent=all_page,
        )
        self._title_actions_row.insertWidget(self._title_actions_row.count() - 1, self.overview_more_button)
        all_layout.addWidget(desc_label)

        self.update_impact_label = QLabel(
            "資料影響：尚未檢查，不能判定資料是否可用。\n"
            "最後成功完成：未知｜股價資料日：未知｜技術指標資料日：未知"
        )
        self.update_impact_label.setWordWrap(True)
        self.update_impact_label.setTextFormat(Qt.PlainText)
        self.update_impact_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        _set_update_status_tone(self.update_impact_label, "info")
        all_layout.addWidget(self.update_impact_label)

        # 手動更新範圍與寫入操作放在檢查結果之後。
        action_group = QGroupBox("手動更新")
        action_group.setObjectName("updateImmediateActions")
        _set_update_group_tone(action_group, "info")
        action_group_vbox = QVBoxLayout(action_group)
        action_group_vbox.setContentsMargins(6, 2, 6, 4)
        action_group_vbox.setSpacing(4)

        self._all_date_controls_layout = QBoxLayout(QBoxLayout.LeftToRight)
        self._all_date_controls_layout.setContentsMargins(0, 0, 0, 0)
        self._all_date_controls_layout.setSpacing(8)

        all_date_primary_row = QHBoxLayout()
        all_date_primary_row.setSpacing(6)
        all_date_title = QLabel("更新範圍（全頁連動）:", action_group)
        all_date_title.setProperty("role", "muted")
        all_date_title.setStyleSheet("font-size: 11px;")
        self.all_end_date = QDateEdit(action_group)
        self.all_end_date.setDate(self._default_taiwan_market_qdate(self.all_end_date))
        self._configure_date_edit(self.all_end_date)
        self.all_end_date.setToolTip(
            "設定快速／安全更新與各子分頁共用的截止日期，修改後與左側各分頁同步連動。"
        )
        all_today_btn = QPushButton("今日", action_group)
        all_today_btn.setToolTip("將共用結束日期設定為台灣市場今日。")
        all_today_btn.clicked.connect(lambda _checked=False: self._set_shared_end_date_today("all"))
        all_date_primary_row.addWidget(all_date_title)
        all_date_primary_row.addWidget(self.all_end_date)
        all_date_primary_row.addWidget(self._create_calendar_button(self.all_end_date))
        all_date_primary_row.addWidget(all_today_btn)
        all_date_primary_row.addStretch(1)

        all_lookback_row = QHBoxLayout()
        all_lookback_row.setSpacing(6)
        all_lookback_label = QLabel("回溯:", action_group)
        all_lookback_label.setProperty("role", "muted")
        all_lookback_label.setStyleSheet("font-size: 11px;")
        self.all_lookback = QSpinBox(action_group)
        self.all_lookback.setRange(1, 365)
        self.all_lookback.setValue(10)
        self.all_lookback.setSuffix(" 個工作日")
        self.all_lookback.setMinimumWidth(116)
        self.all_lookback.setToolTip(
            "設定從結束日期往前推算的工作日天數（週一至週五），快速／安全更新與各分頁同步使用此範圍。"
        )
        all_lookback_row.addWidget(all_lookback_label)
        all_lookback_row.addWidget(self.all_lookback)
        all_lookback_row.addStretch(1)

        self._all_date_controls_layout.addLayout(all_date_primary_row)
        self._all_date_controls_layout.addLayout(all_lookback_row)
        self._all_date_controls_layout.addStretch(1)
        action_group_vbox.addLayout(self._all_date_controls_layout)

        self.all_date_range_preview_label = QLabel("", action_group)
        self.all_date_range_preview_label.setObjectName("updateSelectedDateRangePreview")
        self.all_date_range_preview_label.setProperty("role", "muted")
        self.all_date_range_preview_label.setStyleSheet("font-size: 11px; font-weight: 600;")
        self.all_date_range_preview_label.setWordWrap(True)
        action_group_vbox.addWidget(self.all_date_range_preview_label)

        self.all_end_date.dateChanged.connect(lambda _d: self._sync_dates("all"))
        self.all_lookback.valueChanged.connect(lambda _v: self._sync_dates("all"))

        actions_layout = QHBoxLayout()
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(10)
        self._actions_layout = actions_layout
        action_group_vbox.addLayout(actions_layout)
        all_layout.addWidget(action_group)

        self.data_update_action_summary_label = QLabel(
            "本次手動更新：尚未執行。\n"
            "排程時間軸與手動操作分開顯示，不會用舊結果代替本輪狀態。"
        )
        self.data_update_action_summary_label.setWordWrap(True)
        self.data_update_action_summary_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse
        )
        self.data_update_action_summary_label.setStyleSheet("font-size: 11px;")
        _set_update_status_tone(self.data_update_action_summary_label, "info")
        all_layout.addWidget(self.data_update_action_summary_label)

        # 核心資料與版本總覽列 + 領域狀態與下一步雙欄 + 檢視步驟鏈（對應資料更新與狀態首屏）
        self._build_update_overview_dashboard(all_page, all_layout)
        # 檢查入口與狀態卡後提供手動更新；領域表展開時也不會把按鈕推出首屏。
        all_layout.removeWidget(action_group)
        all_layout.removeWidget(self.data_update_action_summary_label)
        domain_matrix = all_page.findChild(QWidget, "updateDomainMatrixRow")
        if domain_matrix is not None:
            matrix_index = all_layout.indexOf(domain_matrix)
            all_layout.insertWidget(matrix_index, action_group)
            all_layout.insertWidget(matrix_index + 1, self.data_update_action_summary_label)
        else:
            all_layout.addWidget(action_group)
            all_layout.addWidget(self.data_update_action_summary_label)

        # 數據狀態卡片網格（精美 StatusCard 呈現，取代原先 status_group 內多個 TextEdit）
        # 我們將它們宣告為 class member，使底層 _on_status_checked 能直接使用
        self.daily_status_text = StatusCard("每日股票數據", "", self)
        self.daily_ohlc_check_status_label = QLabel(
            "尚未執行全庫 OHLC 檢查（需手動點擊）。\n"
            f"{_DAILY_OHLC_SCOPE_LIMITATION}",
            self.daily_status_text,
        )
        self.daily_ohlc_check_status_label.setWordWrap(True)
        self.daily_ohlc_check_status_label.setMinimumWidth(0)
        self.daily_ohlc_check_status_label.setTextFormat(Qt.PlainText)
        self.daily_ohlc_check_status_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse
        )
        self.daily_ohlc_check_status_label.setStyleSheet("font-size: 10px;")
        self.daily_status_text.layout().addWidget(self.daily_ohlc_check_status_label)
        _set_update_status_tone(self.daily_ohlc_check_status_label, "info")
        self.market_status_text = StatusCard("大盤指數數據", "", self)
        self.industry_status_text = StatusCard("產業指數數據", "", self)
        self.broker_branch_status_text = StatusCard("券商分點數據", "", self)
        self.technical_status_text = StatusCard("技術指標數據", "", self)
        self.monthly_revenue_status_text = StatusCard("月營收資料", "", self)

        # 卡片佈局
        cards_layout = QGridLayout()
        cards_layout.setSpacing(10)
        self._cards_layout = cards_layout
        self._status_cards = [
            self.daily_status_text,
            self.market_status_text,
            self.industry_status_text,
            self.broker_branch_status_text,
            self.technical_status_text,
            self.monthly_revenue_status_text,
        ]
        for card in self._status_cards:
            card.setMinimumWidth(0)
            card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._reflow_grid(cards_layout, self._status_cards, columns=3)
        all_layout.addLayout(cards_layout)

        # 更新流程時間軸：只投影明確指定的 latest_status artifact，避免卡片
        # 有數字、卻看不出那是何時完成或是否仍是舊結果。
        timeline_group = QGroupBox("資料更新時間軸（唯讀）")
        _set_update_group_tone(timeline_group)
        timeline_layout = QVBoxLayout(timeline_group)
        timeline_layout.setSpacing(8)
        timeline_layout.setContentsMargins(12, 12, 12, 12)
        self.data_update_timeline_summary_label = QLabel(
            "尚未檢查資料更新時間軸；不會沿用上一輪結果。"
        )
        self.data_update_timeline_summary_label.setWordWrap(True)
        self.data_update_timeline_summary_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse
        )
        self.data_update_timeline_summary_label.setProperty("role", "muted")
        self.data_update_timeline_summary_label.setStyleSheet("font-size: 11px;")
        timeline_layout.addWidget(self.data_update_timeline_summary_label)
        self.data_update_timeline_table = QTableWidget(0, 3)
        self.data_update_timeline_table.setHorizontalHeaderLabels(("步驟", "結果", "訊息"))
        self.data_update_timeline_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.data_update_timeline_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.data_update_timeline_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.data_update_timeline_table.setAlternatingRowColors(True)
        self.data_update_timeline_table.verticalHeader().setVisible(False)
        self.data_update_timeline_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeToContents
        )
        self.data_update_timeline_table.horizontalHeader().setStretchLastSection(True)
        self.data_update_timeline_table.setMinimumHeight(72)
        ensure_visible_rows(self.data_update_timeline_table, 5)
        self.data_update_timeline_table.setToolTip(
            "只顯示明確指定的更新 status artifact；缺失、失敗或過期不會被舊資料掩蓋。"
        )
        timeline_layout.addWidget(self.data_update_timeline_table)
        history_label = QLabel("最近執行歷史（append-only／唯讀）")
        history_label.setProperty("role", "muted")
        history_label.setStyleSheet("font-size: 11px;")
        timeline_layout.addWidget(history_label)
        self.data_update_timeline_history_table = QTableWidget(0, 4)
        self.data_update_timeline_history_table.setHorizontalHeaderLabels(
            ("時間", "結果", "Run", "資料區間")
        )
        self.data_update_timeline_history_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.data_update_timeline_history_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.data_update_timeline_history_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.data_update_timeline_history_table.setAlternatingRowColors(True)
        self.data_update_timeline_history_table.verticalHeader().setVisible(False)
        self.data_update_timeline_history_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeToContents
        )
        self.data_update_timeline_history_table.horizontalHeader().setStretchLastSection(True)
        self.data_update_timeline_history_table.setWordWrap(True)
        self.data_update_timeline_history_table.setVerticalScrollMode(
            QAbstractItemView.ScrollPerPixel
        )
        ensure_visible_rows(self.data_update_timeline_history_table, 5)
        self.data_update_timeline_history_table.setToolTip(
            "只讀取明確指定的 data-update-status-history.v1 JSONL；不會改寫或回填歷史。"
        )
        timeline_layout.addWidget(self.data_update_timeline_history_table)
        self.timeline_details_button = self._add_update_details(all_layout, timeline_group, "更新時間軸與執行歷史")

        # 候選與決策資料域群組
        candidate_group = QGroupBox("候選與決策資料域（治理檢視 / 尚未啟用）")
        _set_update_group_tone(candidate_group)
        candidate_layout = QGridLayout(candidate_group)
        candidate_layout.setSpacing(10)
        candidate_layout.setContentsMargins(12, 12, 12, 12)
        self._candidate_layout = candidate_layout

        self.institutional_status_text = StatusCard("三大法人數據", "", self)
        self.credit_status_text = StatusCard("信用交易數據", "", self)
        self.tdcc_status_text = StatusCard("集保股權數據", "", self)

        self._candidate_cards = [
            self.institutional_status_text,
            self.credit_status_text,
            self.tdcc_status_text,
        ]
        for card in self._candidate_cards:
            card.setMinimumWidth(0)
            card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._reflow_grid(candidate_layout, self._candidate_cards, columns=3)
        self.candidate_details_button = self._add_update_details(all_layout, candidate_group, "候選資料（不代表正式可用）")

        # P0 官方來源證據面板：與核心 SQLite/CSV 狀態同頁呈現，但明確保留
        # candidate／shadow 邊界，避免使用者誤以為「抓得到」就等於已核准。
        p0_group = QGroupBox("P0 官方來源證據（候選／唯讀，不參與評分）")
        _set_update_group_tone(p0_group)
        p0_layout = QVBoxLayout(p0_group)
        p0_layout.setSpacing(8)
        p0_layout.setContentsMargins(12, 12, 12, 12)
        self.p0_source_control_summary_label = QLabel(
            "尚未檢查 P0 證據；此區只讀取明確指定的稽核 artifact。"
        )
        self.p0_source_control_summary_label.setWordWrap(True)
        self.p0_source_control_summary_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.p0_source_control_summary_label.setProperty("role", "muted")
        self.p0_source_control_summary_label.setStyleSheet("font-size: 11px;")
        p0_layout.addWidget(self.p0_source_control_summary_label)

        self.p0_source_control_table = QTableWidget(0, 9)
        self.p0_source_control_table.setHorizontalHeaderLabels(
            (
                "來源",
                "治理／Machine",
                "實際路徑",
                "Fallback",
                "PIT／公告",
                "解析通過率／Rows",
                "License",
                "Owner／下游",
                "Probe 路徑狀態",
            )
        )
        self.p0_source_control_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.p0_source_control_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.p0_source_control_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.p0_source_control_table.setAlternatingRowColors(True)
        # P0 diagnostics contain long route/PIT/license explanations.  Keep the
        # table readable in the normal workbench width while retaining the full
        # value in the cell tooltip and allowing horizontal scrolling when a
        # narrower window cannot fit every bounded column.
        self.p0_source_control_table.setWordWrap(True)
        self.p0_source_control_table.setTextElideMode(Qt.ElideNone)
        self.p0_source_control_table.verticalHeader().setVisible(False)
        p0_header = self.p0_source_control_table.horizontalHeader()
        p0_header.setMinimumSectionSize(96)
        for column_index, width in {
            0: 190,  # 來源
            1: 180,  # governance / machine
            2: 260,  # 實際路徑
            3: 220,  # fallback
            4: 260,  # PIT / 公告
            5: 210,  # coverage / rows
            6: 220,  # license
            7: 180,  # owner / downstream
            8: 300,  # route probe
        }.items():
            p0_header.setSectionResizeMode(column_index, QHeaderView.Interactive)
            self.p0_source_control_table.setColumnWidth(column_index, width)
        p0_header.setStretchLastSection(False)
        self.p0_source_control_table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.p0_source_control_table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.p0_source_control_table.verticalHeader().setSectionResizeMode(
            QHeaderView.ResizeToContents
        )
        self.p0_source_control_table.setMinimumHeight(180)
        ensure_visible_rows(self.p0_source_control_table, 5)
        self.p0_source_control_table.setToolTip(
            "P0 row 只代表候選觀測與治理缺口；downstream eligibility 永遠為 none。"
        )
        p0_layout.addWidget(self.p0_source_control_table)
        self.p0_source_decision_detail_label = QLabel(
            "選取一個來源，分開查看 Owner 決議、資料／授權／PIT 缺口與下一步。"
        )
        self.p0_source_decision_detail_label.setWordWrap(True)
        self.p0_source_decision_detail_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse
        )
        self.p0_source_decision_detail_label.setProperty("role", "muted")
        self.p0_source_control_table.itemSelectionChanged.connect(
            self._render_selected_p0_source_decision_details
        )
        p0_layout.addWidget(self.p0_source_decision_detail_label)
        self.p0_details_button = self._add_update_details(all_layout, p0_group, "官方來源候選與接受條件")

        # 整體 readiness 面板：有指定整體 artifact 時只讀該檔；正式主程式
        # 未指定時，在背景唯讀盤點各 lane。P0 lane 使用同一頁已設定的 audit、
        # license 與 decision artifact；不在 UI 掃描來源或授予正式權限。
        readiness_group = QGroupBox("整體 Gate 與缺口（唯讀）")
        _set_update_group_tone(readiness_group)
        readiness_layout = QVBoxLayout(readiness_group)
        readiness_layout.setSpacing(8)
        readiness_layout.setContentsMargins(12, 12, 12, 12)
        self.program_readiness_summary_label = QLabel(
            "尚未盤點七個產品區域；此區只讀取明確指定的盤點資料。"
        )
        self.program_readiness_summary_label.setWordWrap(True)
        self.program_readiness_summary_label.setTextFormat(Qt.PlainText)
        self.program_readiness_summary_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse
        )
        self.program_readiness_summary_label.setProperty("role", "muted")
        self.program_readiness_summary_label.setStyleSheet("font-size: 11px;")
        readiness_layout.addWidget(self.program_readiness_summary_label)
        self.program_readiness_table = QTableWidget(0, 5)
        self.program_readiness_table.setHorizontalHeaderLabels(
            ("產品區域", "狀態", "進度／範圍", "缺口／阻擋原因", "下一步")
        )
        self.program_readiness_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.program_readiness_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.program_readiness_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.program_readiness_table.setAlternatingRowColors(True)
        self.program_readiness_table.verticalHeader().setVisible(False)
        self.program_readiness_table.setWordWrap(True)
        self.program_readiness_table.setTextElideMode(Qt.ElideNone)
        readiness_header = self.program_readiness_table.horizontalHeader()
        readiness_header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        readiness_header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        readiness_header.setSectionResizeMode(2, QHeaderView.Stretch)
        readiness_header.setSectionResizeMode(3, QHeaderView.Stretch)
        readiness_header.setSectionResizeMode(4, QHeaderView.Stretch)
        self.program_readiness_table.horizontalHeader().setStretchLastSection(True)
        self.program_readiness_table.setMinimumHeight(120)
        ensure_visible_rows(self.program_readiness_table, 5)
        self.program_readiness_table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.program_readiness_table.setToolTip(
            "固定顯示七個產品區域；未指定整體盤點資料時即時唯讀檢查。P0 只讀取明確設定的 audit、"
            "license 與 owner decision 檔，不會由 UI 發出網路請求；lane 狀態與 blocker 不會在 UI 自動解除。"
        )
        readiness_layout.addWidget(self.program_readiness_table)
        self.weekly_collection_details_button = QPushButton("檢視週收集明細與覆核")
        self.weekly_collection_details_button.setProperty("variant", "secondary")
        self.weekly_collection_details_button.setToolTip(
            "讀取 weekly collection sidecar 的候選與品質摘要；可另存具名人工覆核決定，不修改 sidecar、history 或核准投影，也不授 Gate credit。"
        )
        self.weekly_collection_details_button.clicked.connect(
            self._show_weekly_collection_details
        )
        readiness_layout.addWidget(self.weekly_collection_details_button)
        self.readiness_details_button = self._add_update_details(all_layout, readiness_group, "使用資格與完整阻擋原因")

        # 一鍵更新與輔助按鈕；容器已在標題下方建立，這裡只填入按鈕。
        self.quick_update_all_btn = QPushButton("快速更新 (跳過大型合併)")
        self.quick_update_all_btn.setMinimumHeight(30)
        self.quick_update_all_btn.setProperty("variant", "secondary")
        self.quick_update_all_btn.setToolTip(
            "【快速更新 (跳過大型合併)】\n"
            "速度優先。TWSE 每日股價、TPEX 每日股價與券商分點皆依上方工作日區間更新（預設最近 10 個工作日）。\n"
            "TPEX 使用官方歷史查詢 endpoint，會先跳過本機已有 CSV，只補缺少日期。\n"
            "資料會直接增量同步 SQLite，但跳過 stock_data_whole 與分點 merged.csv 的大型合併重寫。"
        )
        self.quick_update_all_btn.clicked.connect(self._execute_quick_update_all)

        self.safe_update_all_btn = QPushButton("安全更新 (完整 CSV + SQLite)")
        self.safe_update_all_btn.setMinimumHeight(30)
        self.safe_update_all_btn.setProperty("variant", "secondary")
        self.safe_update_all_btn.setToolTip(
            "【安全更新 (完整 CSV + SQLite)】\n"
            "TWSE／TPEX 每日股價與券商分點依上方工作日區間補齊，"
            "每日股價以日檔同步 SQLite，並重建每日股價大表與分點 merged.csv。"
        )
        self.safe_update_all_btn.clicked.connect(self._execute_safe_update_all)

        self.check_status_btn = QPushButton("檢查資料狀態")
        self.check_status_btn.setMinimumHeight(30)
        self.check_status_btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.check_status_btn.setProperty("variant", "primary")
        self.check_status_btn.setToolTip(
            "【檢查數據狀態】\n"
            "查詢並重新偵測 SQLite 資料庫與本地 Raw 原始檔案的最新交易日與總記錄數，\n"
            "並更新上方 6 張狀態卡片的狀態文字（最新 / 待更新 / 異常 / 未檢查）。\n"
            "檢查結果會同步呈現在頂部卡片與下方日誌主控台中。"
        )
        self.check_status_btn.clicked.connect(self._check_data_status)
        self.overview_jump_scheduler_btn = QPushButton("查看排程狀態", all_page)
        self.overview_jump_scheduler_btn.setObjectName("updateOverviewJumpSchedulerButton")
        self.overview_jump_scheduler_btn.setProperty("variant", "secondary")
        self.overview_jump_scheduler_btn.setAccessibleName("查看排程狀態與紀錄")
        self.overview_jump_scheduler_btn.setToolTip("前往排程狀態，查看已保存紀錄。")
        self.overview_jump_scheduler_btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.overview_jump_scheduler_btn.clicked.connect(
            lambda: self._jump_to_nav_key("scheduler_status")
        )

        self.check_daily_ohlc_btn = QPushButton("全庫 OHLC 檢查")
        self.check_daily_ohlc_btn.setMinimumHeight(30)
        self.check_daily_ohlc_btn.setProperty("variant", "ghost")
        self.check_daily_ohlc_btn.setToolTip(
            "僅檢查 SQLite daily_prices 已存在列的 OHLC 非 NULL 欄位存在度。\n"
            "此項為手動唯讀全表檢查；\n"
            "不會併入一般狀態／新鮮度檢查、啟動流程或排程；"
            "結果不代表數值有效、市場覆蓋、來源資格或 PIT。"
        )
        self.check_daily_ohlc_btn.clicked.connect(
            self._check_daily_prices_ohlc_completeness
        )

        self._action_buttons = [
            self.quick_update_all_btn,
            self.safe_update_all_btn,
            self.check_daily_ohlc_btn,
        ]
        for button in self._action_buttons:
            button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        actions_layout.addWidget(self.quick_update_all_btn)
        actions_layout.addWidget(self.safe_update_all_btn)
        self._title_actions_row.insertWidget(0, self.check_status_btn)
        self._title_actions_row.insertWidget(1, self.overview_jump_scheduler_btn)
        actions_layout.addWidget(self.check_daily_ohlc_btn)
        actions_layout.addStretch(1)
        all_layout.addStretch()

        self.content_stack.addWidget(all_page)

        # 建立其他分頁
        for key, label in self._nav_items[1:]:
            if key == "db_inspector":
                config = getattr(self.update_service, "config", None)
                if config is None or not getattr(config, "use_sqlite", False):
                    page = QWidget()
                    page.setMinimumWidth(0)
                    page.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
                    page_layout = QVBoxLayout(page)
                    page_layout.addWidget(QLabel("SQLite 未啟用或測試環境中無可用 Config"))
                    self.content_stack.addWidget(page)
                    continue

                from app_module.sqlite_inspector_service import SqliteInspectorService
                from ui_qt.widgets.sqlite_inspector_widget import SqliteInspectorWidget
                try:
                    # Inspector 本身採唯讀連線；資料庫不存在或不可用時仍保留
                    # 頁面，讓使用者看到 unavailable，而不是讓 MainWindow 啟動失敗。
                    service = SqliteInspectorService(config)
                    page = SqliteInspectorWidget(service, self)
                except Exception as exc:
                    page = QWidget()
                    page.setMinimumWidth(0)
                    page.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
                    page_layout = QVBoxLayout(page)
                    page_layout.addWidget(QLabel(f"SQLite 檢視不可用：{exc}"))
                self.content_stack.addWidget(page)
                continue

            page = QWidget()
            page.setMinimumWidth(0)
            page.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            page_layout = QVBoxLayout(page)
            page_layout.setContentsMargins(0, 0, 0, 0)
            page_layout.setSpacing(15)

            # 分頁標題
            if key == "scheduler_status":
                sched_hdr_wrap = QFrame(page)
                sched_hdr_wrap.setStyleSheet(
                    "QFrame { background: #16212E; border: 1px solid #263547; border-radius: 6px; padding: 4px 10px; }"
                )
                sh_l = QVBoxLayout(sched_hdr_wrap)
                sh_l.setContentsMargins(4, 2, 4, 2)
                sh_l.addWidget(
                    PageHeader(
                        "排程狀態",
                        "唯讀排程狀態與執行紀錄觀測",
                        info_topic="update",
                        parent=sched_hdr_wrap,
                    )
                )
                page_layout.addWidget(sched_hdr_wrap)
            else:
                sub_title_layout = QHBoxLayout()
                sub_title = QLabel(label)
                sub_title_font = QFont()
                sub_title_font.setPointSize(13)
                sub_title_font.setBold(True)
                sub_title.setFont(sub_title_font)
                sub_title.setProperty("role", "pageTitle")
                sub_title_layout.addWidget(sub_title)
                sub_title_layout.addStretch()
                sub_title_layout.addWidget(InfoButton("update", self))
                page_layout.addLayout(sub_title_layout)

            self._add_source_tab_content(page_layout, key)
            self.content_stack.addWidget(page)

        self.nav_list.currentRowChanged.connect(self._on_nav_changed)

        workbench_layout.addWidget(self.nav_list)
        workbench_layout.addWidget(right_pane, stretch=1)
        outer_layout.addLayout(workbench_layout, stretch=1)

        # 4. 右側欄底部全域共享的進度條與日誌 console（固定在滾動內容下方）
        self.progress_label = QLabel("")
        self.progress_label.setProperty("role", "muted")
        self.progress_label.setStyleSheet("font-size: 12px;")
        self.progress_label.setVisible(False)
        right_layout.addWidget(self.progress_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(False)
        right_layout.addWidget(self.progress_bar)

        self.cancel_update_btn = QPushButton("取消目前工作", self)
        self.cancel_update_btn.setObjectName("cancel_update_btn")
        self.cancel_update_btn.setVisible(False)
        self.cancel_update_btn.setEnabled(False)
        self.cancel_update_btn.setProperty("variant", "warning")
        self.cancel_update_btn.setToolTip(
            "送出合作式取消。系統會在目前 API 請求、日期或檔案寫入安全收尾後停止，"
            "不會強制終止正在使用 SQLite／檔案資源的執行緒。"
        )
        self.cancel_update_btn.clicked.connect(self._request_current_worker_cancel)
        right_layout.addWidget(self.cancel_update_btn)

        self.footer_scope_label = QLabel(
            "目前作用域：【正式資料】全部資料（維護正式 CSV 與 SQLite；不修改候選研究或歷史快照）",
            self,
        )
        self.footer_scope_label.setObjectName("updateFooterScopeLabel")
        self.footer_scope_label.setWordWrap(True)
        self.footer_scope_label.setStyleSheet("font-size: 11px;")
        _set_update_status_tone(self.footer_scope_label, "info")
        right_layout.addWidget(self.footer_scope_label)

        self.sqlite_sync_status_label = QLabel("SQLite 同步：尚未執行", self)
        self.sqlite_sync_status_label.setWordWrap(True)
        self.sqlite_sync_status_label.setStyleSheet("font-size: 11px;")
        _set_update_status_tone(self.sqlite_sync_status_label, "info")

        # 日誌 Console（與 SQLite 同步狀態共用同一水平尾列，避免窄窗垂直擠壓上方表格）
        self.log_toggle = QToolButton(self)
        self.log_toggle.setObjectName("updateLogToggle")
        self.log_toggle.setText("作業日誌")
        self.log_toggle.setAccessibleName("展開或收合作業日誌")
        self.log_toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.log_toggle.setArrowType(Qt.RightArrow)
        self.log_toggle.setCheckable(True)
        self.log_toggle.toggled.connect(self._set_log_expanded)
        footer_status_row = QHBoxLayout()
        footer_status_row.setContentsMargins(0, 0, 0, 0)
        footer_status_row.setSpacing(8)
        footer_status_row.addWidget(self.sqlite_sync_status_label, 1)
        footer_status_row.addWidget(self.log_toggle, 0)
        right_layout.addLayout(footer_status_row)
        self.log_group = QGroupBox("日誌主控台")
        log_group = self.log_group
        _set_update_group_tone(log_group)
        log_layout = QVBoxLayout(log_group)
        log_layout.setContentsMargins(10, 2, 10, 6)
        log_layout.setSpacing(4)

        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setObjectName("updateLogText")
        self.log_text.setProperty("role", "code")
        log_layout.addWidget(self.log_text)

        # 日誌輔助工具列放在底部，避免標題下方出現整條空白列
        log_toolbar = QHBoxLayout()
        log_toolbar.setContentsMargins(0, 0, 0, 0)
        log_toolbar.setSpacing(0)
        log_toolbar.addStretch()
        clear_log_btn = QPushButton("清除日誌")
        clear_log_btn.setObjectName("clearUpdateLog")
        clear_log_btn.setMinimumHeight(clear_log_btn.sizeHint().height())
        clear_log_btn.setProperty("variant", "ghost")
        clear_log_btn.clicked.connect(lambda: self.log_text.clear())
        log_toolbar.addWidget(clear_log_btn)
        log_layout.addLayout(log_toolbar)

        # 保持緊湊日誌區，但不可讓父視窗把工具列按鈕壓縮到只剩數像素。
        # 若目前平台字體／主題的自然最小高度較大，讓整頁 scroll 承接差額。
        log_group_minimum = log_group.minimumSizeHint().height()
        log_group.setMinimumHeight(log_group_minimum)
        log_group.setMaximumHeight(max(118, log_group_minimum))
        right_layout.addWidget(log_group)
        log_group.hide()

        # 初始化各資料區塊的顯示 (卡片)
        self.daily_status_text.setPlainText("點擊「檢查數據狀態」以查看數據狀態")
        self.market_status_text.setPlainText("點擊「檢查數據狀態」以查看數據狀態")
        self.industry_status_text.setPlainText("點擊「檢查數據狀態」以查看數據狀態")
        self.broker_branch_status_text.setPlainText("點擊「檢查數據狀態」以查看數據狀態")
        self.technical_status_text.setPlainText("點擊「檢查數據狀態」以查看數據狀態")
        self.monthly_revenue_status_text.setPlainText("點擊「檢查數據狀態」以查看數據狀態")
        self.institutional_status_text.setPlainText("點擊「檢查數據狀態」以查看數據狀態")
        self.credit_status_text.setPlainText("點擊「檢查數據狀態」以查看數據狀態")
        self.tdcc_status_text.setPlainText("點擊「檢查數據狀態」以查看數據狀態")

        self._refresh_date_range_preview()
        self.nav_list.setCurrentRow(0)

    @staticmethod
    def _create_core_domain_card(
        key: str,
        title: str,
        parent: QWidget,
    ) -> dict[str, Any]:
        """建立核心資料領域高對比摘要卡（純展示投影，不儲存或修改狀態）。"""

        frame = QFrame(parent)
        frame.setObjectName(f"updateCoreCard_{key}")
        frame.setMinimumWidth(0)
        frame.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        frame.setStyleSheet(
            f"QFrame#updateCoreCard_{key} {{"
            f" background-color: {MIDNIGHT_ANALYST.surface_2};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
            "}"
        )
        vbox = QVBoxLayout(frame)
        vbox.setContentsMargins(10, 6, 10, 6)
        vbox.setSpacing(2)

        top_row = QHBoxLayout()
        top_row.setSpacing(6)
        title_lbl = QLabel(title, frame)
        title_lbl.setStyleSheet(
            f"font-size: 12px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};"
        )
        title_lbl.setMinimumWidth(0)
        title_lbl.setWordWrap(True)
        badge_lbl = QLabel("尚未檢查", frame)
        badge_lbl.setObjectName(f"updateCoreCardBadge_{key}")
        badge_lbl.setStyleSheet(
            f"font-size: 10px; font-weight: bold; padding: 2px 6px;"
            f" border-radius: 4px; background-color: {MIDNIGHT_ANALYST.surface_3};"
            f" color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        badge_lbl.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        top_row.addWidget(title_lbl, 1)
        top_row.addWidget(badge_lbl, 0)
        vbox.addLayout(top_row)

        date_lbl = QLabel("資料日：未知", frame)
        date_lbl.setObjectName(f"updateCoreCardDate_{key}")
        date_lbl.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};"
        )
        date_lbl.setWordWrap(True)
        date_lbl.setMinimumWidth(0)
        vbox.addWidget(date_lbl)

        detail_lbl = QLabel("等待檢查狀態", frame)
        detail_lbl.setObjectName(f"updateCoreCardDetail_{key}")
        detail_lbl.setStyleSheet(
            f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        detail_lbl.setWordWrap(True)
        detail_lbl.setMinimumWidth(0)
        vbox.addWidget(detail_lbl)

        return {
            "frame": frame,
            "title": title_lbl,
            "badge": badge_lbl,
            "date": date_lbl,
            "detail": detail_lbl,
        }

    def _build_update_overview_dashboard(
        self,
        all_page: QWidget,
        all_layout: QVBoxLayout,
    ) -> None:
        """在六張詳細卡片上方建立四象限核心狀態卡、領域表、下一步與步驟鏈。"""

        hero_container = QWidget(all_page)
        hero_container.setObjectName("updateCoreDomainHeroRow")
        hero_container.setMinimumWidth(0)
        hero_container.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._core_cards_layout = QGridLayout(hero_container)
        self._core_cards_layout.setContentsMargins(0, 0, 0, 0)
        self._core_cards_layout.setSpacing(10)

        self._core_domain_cards = {
            "market": self._create_core_domain_card("market", "最新行情", hero_container),
            "industry": self._create_core_domain_card("industry", "產業與技術", hero_container),
            "decision": self._create_core_domain_card("decision", "每日決策快照", hero_container),
            "theme": self._create_core_domain_card("theme", "題材版本", hero_container),
        }
        self._core_domain_cards["market"]["title"].setToolTip("股價與大盤指數")
        self._core_domain_cards["industry"]["title"].setToolTip("產業指數與技術指標")
        self._core_domain_cards["decision"]["title"].setToolTip("已保存的每日決策快照（唯讀）")
        self._core_domain_cards["theme"]["title"].setToolTip("已保存的產業題材版本（唯讀）")
        self._core_card_widgets = [
            card["frame"] for card in self._core_domain_cards.values()
        ]
        self._reflow_grid(self._core_cards_layout, self._core_card_widgets, columns=4)
        all_layout.addWidget(hero_container)

        # 中段雙欄：左為領域狀態表，右為下一步引導
        matrix_row = QWidget(all_page)
        matrix_row.setObjectName("updateDomainMatrixRow")
        matrix_row.setMinimumWidth(0)
        matrix_row.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._domain_matrix_layout = QBoxLayout(QBoxLayout.LeftToRight, matrix_row)
        self._domain_matrix_layout.setContentsMargins(0, 0, 0, 0)
        self._domain_matrix_layout.setSpacing(10)

        matrix_left = QFrame(matrix_row)
        matrix_left.setObjectName("updateDomainOverviewCard")
        matrix_left.setMinimumWidth(0)
        matrix_left.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        matrix_left.setStyleSheet(
            f"QFrame#updateDomainOverviewCard {{"
            f" background-color: {MIDNIGHT_ANALYST.surface_2};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
            "}"
        )
        left_vbox = QVBoxLayout(matrix_left)
        left_vbox.setContentsMargins(8, 6, 8, 6)
        left_vbox.setSpacing(4)
        matrix_title = QLabel("資料領域狀態對照（區分「實際資料日」與「檢查／排程時間」）", matrix_left)
        matrix_title.setStyleSheet(
            f"font-size: 12px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};"
        )
        matrix_title.setWordWrap(True)
        left_vbox.addWidget(matrix_title)

        self.domain_overview_table = QTableWidget(4, 4, matrix_left)
        self.domain_overview_table.setObjectName("updateDomainOverviewTable")
        self.domain_overview_table.setHorizontalHeaderLabels(
            ("資料領域", "實際資料日", "狀態與時間", "建議下一步")
        )
        self.domain_overview_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.domain_overview_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.domain_overview_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.domain_overview_table.setAlternatingRowColors(True)
        self.domain_overview_table.verticalHeader().setVisible(False)
        self.domain_overview_table.verticalHeader().setSectionResizeMode(
            QHeaderView.ResizeToContents
        )
        self.domain_overview_table.setWordWrap(True)
        self.domain_overview_table.setTextElideMode(Qt.ElideNone)
        dom_header = self.domain_overview_table.horizontalHeader()
        dom_header.setStretchLastSection(False)
        dom_header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        dom_header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        dom_header.setSectionResizeMode(2, QHeaderView.Stretch)
        dom_header.setSectionResizeMode(3, QHeaderView.Stretch)
        self.domain_overview_table.setMinimumHeight(140)
        self.domain_overview_table.setMaximumHeight(420)
        # 長文字／高 DPI 超過表格高度時仍可捲動，不能把資料列裁掉。
        self.domain_overview_table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        left_vbox.addWidget(self.domain_overview_table)
        self.domain_selected_action = QPushButton("選取行情或產業列以查看資料來源", matrix_left)
        self.domain_selected_action.setObjectName("updateDomainSelectedAction")
        self.domain_selected_action.setProperty("variant", "secondary")
        self.domain_selected_action.setEnabled(False)
        self.domain_selected_action.clicked.connect(self._open_selected_domain)
        self.domain_overview_table.currentCellChanged.connect(self._domain_selection_changed)
        self.domain_overview_table.cellDoubleClicked.connect(
            lambda _row, _column: self._open_selected_domain()
        )
        left_vbox.addWidget(self.domain_selected_action, 0, Qt.AlignmentFlag.AlignLeft)

        self.domain_honest_history_note = QLabel(
            "覆蓋說明：目前系統未保存逐日 30 天更新成功矩陣，故不繪製假熱力方格；"
            "「排程執行失敗或未產生快照」不等同基礎股價損壞。"
        )
        self.domain_honest_history_note.setProperty("role", "muted")
        self.domain_honest_history_note.setStyleSheet("font-size: 11px;")
        self.domain_honest_history_note.setWordWrap(True)
        left_vbox.addWidget(self.domain_honest_history_note)

        self.next_step_card = QFrame(matrix_row)
        self.next_step_card.setObjectName("updateNextStepActionCard")
        self.next_step_card.setMinimumWidth(0)
        self.next_step_card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.next_step_card.setStyleSheet(
            f"QFrame#updateNextStepActionCard {{"
            f" background-color: {MIDNIGHT_ANALYST.surface_2};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
            "}"
        )
        right_vbox = QVBoxLayout(self.next_step_card)
        right_vbox.setContentsMargins(10, 8, 10, 8)
        right_vbox.setSpacing(6)
        next_title = QLabel("下一步與獨立流程邊界", self.next_step_card)
        next_title.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {MIDNIGHT_ANALYST.accent};"
        )
        right_vbox.addWidget(next_title)

        self.next_step_guidance_label = QLabel(
            "依領域的實際資料日與檢查結果，選擇要補齊的來源。",
            self.next_step_card,
        )
        self.next_step_guidance_label.setObjectName("updateNextStepGuidanceLabel")
        self.next_step_guidance_label.setWordWrap(True)
        self.next_step_guidance_label.setStyleSheet(
            f"font-size: 13px; color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        right_vbox.addWidget(self.next_step_guidance_label)

        boundary_note = QLabel(
            "獨立保護：行情更新只寫入價格／籌碼表，不會自動重算每日決策快照或觸發未授權排程。",
            self.next_step_card,
        )
        boundary_note.setProperty("role", "muted")
        boundary_note.setWordWrap(True)
        boundary_note.setStyleSheet("font-size: 10px;")
        right_vbox.addWidget(boundary_note)
        right_vbox.addStretch(1)

        self._domain_matrix_layout.addWidget(matrix_left, 5)
        self._domain_matrix_layout.addWidget(self.next_step_card, 2)
        all_layout.addWidget(matrix_row)

        # 三步檢查與更新步驟鏈
        self.step_chain_card = QFrame(all_page)
        self.step_chain_card.setObjectName("updateStepChainCard")
        self.step_chain_card.setMinimumWidth(0)
        self.step_chain_card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.step_chain_card.setStyleSheet(
            f"QFrame#updateStepChainCard {{"
            f" background-color: {MIDNIGHT_ANALYST.surface_2};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
            "}"
        )
        chain_vbox = QVBoxLayout(self.step_chain_card)
        chain_vbox.setContentsMargins(10, 8, 10, 8)
        chain_vbox.setSpacing(6)
        chain_title = QLabel(
            "建議核對順序（人工分項檢查；箭頭僅表建議步驟，並非自動串接管線）",
            self.step_chain_card,
        )
        chain_title.setStyleSheet(
            f"font-size: 12px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};"
        )
        chain_title.setWordWrap(True)
        chain_vbox.addWidget(chain_title)

        steps_row = QHBoxLayout()
        steps_row.setSpacing(8)
        self._step_chain_labels: dict[str, QLabel] = {}
        for idx, (skey, stitle) in enumerate((
            ("step1", "① 基礎行情與大盤日線"),
            ("step2", "② 產業指數、指標與月營收"),
            ("step3", "③ 排程與決策／題材快照（唯讀）"),
        )):
            if idx > 0:
                arrow = QLabel("➔", self.step_chain_card)
                arrow.setStyleSheet(
                    f"font-size: 14px; font-weight: bold; color: {MIDNIGHT_ANALYST.accent};"
                )
                arrow.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
                steps_row.addWidget(arrow)
            step_box = QFrame(self.step_chain_card)
            step_box.setMinimumWidth(0)
            step_box.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            step_box.setStyleSheet(
                f"background-color: {MIDNIGHT_ANALYST.surface_1};"
                f" border: 1px solid {MIDNIGHT_ANALYST.border};"
                f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
            )
            step_layout = QVBoxLayout(step_box)
            step_layout.setContentsMargins(8, 6, 8, 6)
            step_layout.setSpacing(2)
            head = QLabel(stitle, step_box)
            head.setStyleSheet(
                f"font-size: 11px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};"
            )
            head.setWordWrap(True)
            body = QLabel("待檢查", step_box)
            body.setObjectName(f"updateStepChainBody_{skey}")
            body.setStyleSheet(
                f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_secondary};"
            )
            body.setWordWrap(True)
            step_layout.addWidget(head)
            step_layout.addWidget(body)
            steps_row.addWidget(step_box, 1)
            self._step_chain_labels[skey] = body
        chain_vbox.addLayout(steps_row)
        self._add_update_details(all_layout, self.step_chain_card, "建議核對順序")

        self._sync_update_overview_dashboard(None)

    def _jump_to_nav_key(self, target_key: str) -> None:
        """從導引按鈕切換到左側指定導覽項目。"""
        for idx, (key, _label) in enumerate(getattr(self, "_nav_items", ())):
            if key == target_key:
                self.nav_list.setCurrentRow(idx)
                break

    def _read_decision_and_theme_readonly_summary(self) -> dict[str, Any]:
        """以唯讀方式讀取決策快照與題材研究版本摘要；路徑不存在時回傳未連接。"""

        result: dict[str, Any] = {
            "decision_date": None,
            "decision_rows": None,
            "decision_status": "尚未產生或未連接（唯讀）",
            "theme_version": None,
            "theme_status": "請至「產業與題材」頁核對版本",
        }
        config = getattr(self.update_service, "config", None)
        db_file = getattr(config, "db_file", None)
        if isinstance(db_file, (str, Path)):
            db_path = Path(db_file)
            if db_path.exists() and db_path.is_file():
                try:
                    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
                    try:
                        cur = conn.cursor()
                        has_tbl = cur.execute(
                            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='decision_desk_snapshots'"
                        ).fetchone()
                        if has_tbl:
                            row = cur.execute(
                                'SELECT MAX("decision_date"), COUNT(*) FROM "decision_desk_snapshots" '
                                'WHERE "snapshot_status" = ? AND "decision_date" <= ?',
                                ("active", datetime.now(timezone(timedelta(hours=8))).date().isoformat()),
                            ).fetchone()
                            if row and row[0]:
                                result["decision_date"] = str(row[0])
                                result["decision_rows"] = int(row[1] or 0)
                                result["decision_status"] = "已讀取有效保存快照"
                    finally:
                        conn.close()
                except Exception:
                    result["decision_status"] = "唯讀檢查失敗"
        return result

    @staticmethod
    def _apply_core_badge(badge: QLabel, text: str, level: str) -> None:
        palette = {
            "success": (MIDNIGHT_ANALYST.status_success, "#0b2624"),
            "warning": (MIDNIGHT_ANALYST.status_warning, "#221a10"),
            "error": (MIDNIGHT_ANALYST.status_error, "#27162d"),
            "info": (MIDNIGHT_ANALYST.status_info, "#0b1c27"),
            "muted": (MIDNIGHT_ANALYST.text_secondary, MIDNIGHT_ANALYST.surface_3),
        }
        fg, bg = palette.get(level, palette["muted"])
        badge.setText(text)
        badge.setStyleSheet(
            f"font-size: 10px; font-weight: bold; padding: 2px 6px;"
            f" border-radius: 4px; border: 1px solid {fg};"
            f" background-color: {bg}; color: {fg};"
        )

    def _sync_update_overview_dashboard(
        self,
        status: Dict[str, Any] | None,
        *,
        error_msg: str = "",
    ) -> None:
        """依最近一次狀態檢查結果同步四象限摘要卡、領域狀態表與步驟鏈。"""

        if not hasattr(self, "_core_domain_cards"):
            return

        payload = status if isinstance(status, dict) else {}
        has_checked = bool(payload or error_msg)
        if has_checked:
            ro_meta = self._read_decision_and_theme_readonly_summary()
        else:
            ro_meta = {
                "decision_date": None,
                "decision_rows": 0,
                "decision_status": "尚未讀取保存狀態",
            }

        def _entry_summary(key: str) -> tuple[str, str, int, str]:
            raw = payload.get(key)
            if not isinstance(raw, dict):
                return ("未知", "error" if error_msg else "muted", 0, "尚未檢查")
            latest = str(raw.get("latest_date") or "").strip() or "未知"
            cnt = _safe_nonnegative_int(raw.get("total_records"))
            st = str(raw.get("status") or "").strip().lower()
            freshness = str(raw.get("freshness_status") or "").strip().lower()
            if st.startswith("error") or st in {"failed", "failure", "invalid", "blocked"}:
                return (latest, "error", cnt, format_status_token(st))
            if freshness in {"stale", "lagging", "partial", "degraded"}:
                return (latest, "warning", cnt, format_status_token(freshness))
            if freshness in {"failed", "error", "blocked", "invalid"}:
                return (latest, "error", cnt, format_status_token(freshness))
            if st in {"ok", "current", "passed", "success", "completed"}:
                if freshness == "current" or st == "current":
                    return (latest, "success", cnt, "已檢查")
                return (latest, "info", cnt, "已檢查；新鮮度未確認")
            if st in {"stale", "degraded", "partial"}:
                return (latest, "warning", cnt, format_status_token(st))
            return (latest, "info" if payload else "muted", cnt, format_status_token(st) if st else "未知")

        daily_d, daily_lv, daily_cnt, daily_st = _entry_summary("daily_data")
        mkt_d, mkt_lv, mkt_cnt, _ = _entry_summary("market_index")
        ind_d, ind_lv, ind_cnt, _ = _entry_summary("industry_index")
        tech_d, tech_lv, tech_cnt, _ = _entry_summary("technical_indicators")
        rev_d, _, _, _ = _entry_summary("monthly_revenue")

        badge_text_map = {
            "success": "已檢查",
            "warning": "已落後／部分",
            "error": "檢查異常",
            "info": "已讀取",
            "muted": "待檢查",
        }

        # Card 1: 行情
        c_mkt = self._core_domain_cards["market"]
        if error_msg:
            c_mkt["date"].setText("檢查失敗")
            c_mkt["detail"].setText(f"錯誤：{error_msg[:80]}")
            self._apply_core_badge(c_mkt["badge"], "異常", "error")
        else:
            c_mkt["date"].setText(f"股價：{daily_d}")
            c_mkt["detail"].setText(f"大盤指數：{mkt_d}｜筆數 {daily_cnt:,}／{mkt_cnt:,}")
            lv = next((level for level in ("error", "warning", "muted", "info", "success")
                       if level in (daily_lv, mkt_lv)), "muted")
            self._apply_core_badge(c_mkt["badge"], badge_text_map.get(lv, "待檢查"), lv)

        # Card 2: 產業與技術
        c_ind = self._core_domain_cards["industry"]
        if error_msg:
            c_ind["date"].setText("檢查失敗")
            c_ind["detail"].setText("請先排除上方資料庫或網路檢查錯誤")
            self._apply_core_badge(c_ind["badge"], "異常", "error")
        else:
            c_ind["date"].setText(f"產業：{ind_d}")
            c_ind["detail"].setText(f"技術指標：{tech_d}｜筆數 {ind_cnt:,}／{tech_cnt:,}")
            lv2 = next((level for level in ("error", "warning", "muted", "info", "success")
                        if level in (ind_lv, tech_lv)), "muted")
            self._apply_core_badge(c_ind["badge"], badge_text_map.get(lv2, "待檢查"), lv2)

        # Card 3: 每日決策快照（唯讀）
        c_dec = self._core_domain_cards["decision"]
        dec_date = ro_meta.get("decision_date")
        dec_rows = ro_meta.get("decision_rows")
        if not has_checked:
            c_dec["date"].setText("待檢查")
            c_dec["detail"].setText(str(ro_meta.get("decision_status") or "待檢查"))
            self._apply_core_badge(c_dec["badge"], "待檢查", "muted")
        elif dec_date:
            is_behind = daily_d not in {"未知", ""} and str(dec_date).replace("-", "") < str(daily_d).replace("-", "")
            c_dec["date"].setText(f"快照日：{dec_date}")
            c_dec["detail"].setText(
                f"已保存 {dec_rows:,} 筆｜"
                + ("落後目前股價資料日（不自動重算）" if is_behind else "與行情更新獨立保存")
            )
            self._apply_core_badge(c_dec["badge"], "落後股價日" if is_behind else "已保存", "warning" if is_behind else "info")
        else:
            c_dec["date"].setText("未連結快照")
            c_dec["detail"].setText(str(ro_meta.get("decision_status") or "尚未產生"))
            self._apply_core_badge(c_dec["badge"], "唯讀未知", "muted")

        # Card 4: 產業題材版本（唯讀）
        c_thm = self._core_domain_cards["theme"]
        theme_note_full = "題材分類為獨立研究版本，不隨每日行情更新自動覆寫"
        c_thm["detail"].setToolTip(theme_note_full)
        if not has_checked:
            c_thm["date"].setText("待檢查")
            c_thm["detail"].setText("獨立研究版本，不隨行情覆寫")
            self._apply_core_badge(c_thm["badge"], "待檢查", "muted")
        else:
            c_thm["date"].setText("依研究快照版本")
            c_thm["detail"].setText("獨立研究版本，不隨行情覆寫")
            self._apply_core_badge(c_thm["badge"], "獨立版本", "info")

        # 領域狀態對照表
        timeline = payload.get("data_update_timeline")
        timeline = timeline if isinstance(timeline, dict) else {}
        timeline_st = str(timeline.get("status") or "unknown").strip().lower()
        checked_at = timeline.get("last_success_at") or timeline.get("checked_at") or "尚未讀取"
        table_rows = [
            (
                "每日股價與大盤",
                daily_d if not error_msg else "檢查異常",
                f"來源狀態：{daily_st}｜收據完成時間：{checked_at}",
                "點選「快速更新」補齊最近行情" if daily_lv != "success" else "行情已檢視，可核對下方卡片",
            ),
            (
                "產業指數與技術指標",
                ind_d if not error_msg else "檢查異常",
                f"技術指標資料日：{tech_d}",
                "若落後於股價日，請從左側進入分項維護",
            ),
            (
                "每日決策快照（獨立）",
                dec_date or "未知／未產生",
                "唯讀核對：決策結論僅在產出快照當下固定",
                "至「今日總覽」檢視快照原因",
            ),
            (
                "產業題材版本（獨立）",
                "由題材頁載入版本決定",
                "不與每日行情混用時間基準",
                "至「產業與題材」查看版本與資料日期",
            ),
        ]
        for r, cols in enumerate(table_rows):
            for c, val in enumerate(cols):
                item = QTableWidgetItem(val)
                item.setToolTip(val)
                self.domain_overview_table.setItem(r, c, item)
        self._fit_domain_overview_table_height()

        # 下一步引導
        if error_msg:
            self.next_step_guidance_label.setText(
                f"上輪狀態檢查失敗（{error_msg[:90]}）；建議先查看排程狀態與日誌再重試。"
            )
        elif timeline_st in {"failed", "failure", "error", "blocked", "stale"}:
            self.next_step_guidance_label.setText(
                "偵測到排程更新未完整完成或已過期。請查看排程狀態，核對未完成的步驟。"
            )
        elif daily_lv == "success" and mkt_lv == "success":
            self.next_step_guidance_label.setText(
                f"已讀取基礎行情（最新資料日 {daily_d}）；如需更新缺漏天數可執行快速更新，或查看排程紀錄。"
            )
        else:
            self.next_step_guidance_label.setText(
                "檢查完成後，可依各領域的實際資料日找出待更新的來源。"
            )

        # 步驟鏈
        if "step1" in getattr(self, "_step_chain_labels", {}):
            self._step_chain_labels["step1"].setText(
                f"股價 {daily_d}｜大盤 {mkt_d}" if not error_msg else "檢查異常，待重試"
            )
            self._step_chain_labels["step2"].setText(
                f"產業 {ind_d}｜技術 {tech_d}｜月營收 {rev_d}" if not error_msg else "待步驟①恢復"
            )
            self._step_chain_labels["step3"].setText(
                f"決策快照 {dec_date or '未連結'}｜排程 {format_status_token(timeline_st)}"
            )

    @staticmethod
    def _reflow_grid(
        layout: QGridLayout,
        widgets: list[QWidget],
        *,
        columns: int,
    ) -> None:
        """以固定欄數重排狀態卡，避免窄版六欄被壓成不可讀細條。"""

        while layout.count():
            layout.takeAt(0)
        for column in range(8):
            layout.setColumnStretch(column, 0)
        for column in range(columns):
            layout.setColumnStretch(column, 1)
        for index, widget in enumerate(widgets):
            layout.addWidget(widget, index // columns, index % columns)

    def _fit_domain_overview_table_height(self) -> None:
        """依實際欄寬重算資料領域對照表列高，避免多行文字在中途遭裁切。"""
        table = getattr(self, "domain_overview_table", None)
        if table is None or self._shutdown_requested:
            return
        table.resizeRowsToContents()
        rows_h = sum(max(table.rowHeight(i), 28) + 2 for i in range(table.rowCount()))
        header = table.horizontalHeader()
        hdr_h = max(30, header.height(), header.sizeHint().height())
        hbar = table.horizontalScrollBar()
        hbar_h = hbar.sizeHint().height() if hbar is not None and hbar.isVisible() else 0
        fitted_h = max(148, min(420, hdr_h + rows_h + hbar_h + 2 * table.frameWidth() + 8))
        table.setMinimumHeight(fitted_h)
        table.setMaximumHeight(fitted_h)
        table.updateGeometry()
        if hasattr(self, "all_page"):
            self.all_page.updateGeometry()
        if hasattr(self, "content_stack"):
            self.content_stack.updateGeometry()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        if hasattr(self, "domain_overview_table"):
            QTimer.singleShot(0, self, self._fit_domain_overview_table_height)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        """窄版將 Update 導覽、卡片與操作按鈕改為可讀的單欄／雙欄。"""

        super().resizeEvent(event)
        if not hasattr(self, "workbench_layout"):
            if hasattr(self, "domain_overview_table"):
                QTimer.singleShot(0, self, self._fit_domain_overview_table_height)
            return

        if hasattr(self, "_domain_matrix_layout"):
            self._domain_matrix_layout.setDirection(
                QBoxLayout.TopToBottom if self.width() < 1060 else QBoxLayout.LeftToRight
            )
        narrow = self.width() < 860
        if self._responsive_narrow != narrow:
            self._responsive_narrow = narrow
            if narrow:
                self.workbench_layout.setDirection(QBoxLayout.TopToBottom)
                if hasattr(self, "_title_bar_layout"):
                    self._title_bar_layout.setDirection(QBoxLayout.TopToBottom)
                if hasattr(self, "_all_date_controls_layout"):
                    self._all_date_controls_layout.setDirection(QBoxLayout.TopToBottom)
                self.nav_list.setMinimumWidth(0)
                self.nav_list.setMaximumWidth(16777215)
                self.nav_list.setMaximumHeight(self._nav_visible_rows_height)
                self.nav_list.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                self.content_stack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
                if hasattr(self, "_core_cards_layout"):
                    self._reflow_grid(self._core_cards_layout, self._core_card_widgets, columns=2)
                self._reflow_grid(self._cards_layout, self._status_cards, columns=2)
                self._reflow_grid(self._candidate_layout, self._candidate_cards, columns=1)
                self._actions_layout.setDirection(QBoxLayout.TopToBottom)
                for button in self._action_buttons:
                    button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            else:
                self.workbench_layout.setDirection(QBoxLayout.LeftToRight)
                if hasattr(self, "_title_bar_layout"):
                    self._title_bar_layout.setDirection(QBoxLayout.LeftToRight)
                if hasattr(self, "_all_date_controls_layout"):
                    self._all_date_controls_layout.setDirection(QBoxLayout.LeftToRight)
                self.nav_list.setFixedWidth(160)
                self.nav_list.setMaximumHeight(16777215)
                self.nav_list.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
                self.content_stack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
                if hasattr(self, "_core_cards_layout"):
                    self._reflow_grid(self._core_cards_layout, self._core_card_widgets, columns=4)
                self._reflow_grid(self._cards_layout, self._status_cards, columns=3)
                self._reflow_grid(self._candidate_layout, self._candidate_cards, columns=3)
                self._actions_layout.setDirection(QBoxLayout.LeftToRight)
                for button in self._action_buttons:
                    button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        if hasattr(self, "domain_overview_table"):
            QTimer.singleShot(0, self, self._fit_domain_overview_table_height)

    @staticmethod
    def _add_source_detail_status(layout: QVBoxLayout, key: str, parent: QWidget) -> None:
        """在來源分頁放置可見的唯讀狀態摘要。"""
        detail_status = QLabel("尚未檢查此資料源狀態", parent)
        detail_status.setWordWrap(True)
        detail_status.setStyleSheet("font-size: 12px;")
        _set_update_status_tone(detail_status, "info")
        setattr(parent, f"{key}_detail_status_label", detail_status)
        layout.addWidget(detail_status)

    def _set_tpex_background_status_label(
        self,
        status: str,
        *,
        message: str = "",
        updated_at: str = "",
        level: str = "info",
    ) -> None:
        """更新 TPEX 背景任務的可見狀態，避免只寫日誌而讓頁面看起來沒有反應。"""
        label = getattr(self, "tpex_background_status_label", None)
        if label is None:
            return

        status_text = {
            "running": "執行中",
            "cancelling": "取消收尾中",
            "done": "完成",
            "done_with_warning": "完成（有警告）",
            "failed": "失敗",
            "cancelled": "已取消",
            "unknown": "未知",
            "not_started": "尚未啟動",
        }.get(status, status or "未知")
        detail = f"｜最後更新：{updated_at}" if updated_at else ""
        if message:
            detail = f"{detail}｜{message}"
        label.setText(f"TPEX 背景任務：{status_text}{detail}")

        _set_update_status_tone(label, level if level in {"info", "success", "warning", "error"} else "info")

    def _open_saved_institutional_daily(self, pin: object, stock_code: str, generation: int) -> None:
        """原更新頁coordinator持有唯讀工作，依選取generation拒收舊回呼。"""
        widget = self.institutional_daily_widget
        requested_source_use_pin = widget.requested_source_use_pin
        if generation != widget.generation:
            return
        if self._shutdown_requested or self._institutional_daily_worker is not None:
            return
        cutoff = datetime.now().astimezone()

        def task(cancel_callback=None):
            if requested_source_use_pin is None:
                return self.update_service.read_saved_institutional_daily_batch(
                    pin,
                    stock_code=stock_code,
                    decision_cutoff=cutoff,
                    cancel_callback=cancel_callback,
                )
            return self.update_service.read_saved_institutional_daily_batch(
                pin,
                stock_code=stock_code,
                decision_cutoff=cutoff,
                cancel_callback=cancel_callback,
                source_use_pin=requested_source_use_pin,
            )

        worker = self._start_worker(TaskWorker(task), operation_kind="read")
        self._institutional_daily_worker = worker
        widget.set_loading(True)

        def current() -> bool:
            return not self._shutdown_requested and widget.generation == generation

        worker.finished.connect(
            lambda value: widget.show_result(value) if current() else None,
            Qt.ConnectionType.QueuedConnection,
        )
        worker.error.connect(
            lambda message: widget.show_error(message) if current() else None,
            Qt.ConnectionType.QueuedConnection,
        )

        def released():
            if self._institutional_daily_worker is worker:
                self._institutional_daily_worker = None
                if not self._shutdown_requested:
                    widget.set_loading(False)
        worker.native_thread_finished.connect(released, Qt.ConnectionType.QueuedConnection)
        worker.start()

    def _cancel_saved_institutional_daily(self) -> None:
        worker = self._institutional_daily_worker
        if worker is not None:
            worker.cancel(cooperative=True, wait=False)

    def _add_source_tab_content(self, layout: QVBoxLayout, key: str):
        """為個別資料源維護分頁建立專屬操作與手動配置界面"""
        if key == "institutional_flow":
            from ui_qt.widgets.institutional_daily_snapshot_widget import InstitutionalDailySnapshotWidget
            self.institutional_daily_widget = InstitutionalDailySnapshotWidget(self)
            self.institutional_daily_widget.readRequested.connect(self._open_saved_institutional_daily)
            self.institutional_daily_widget.cancelRequested.connect(self._cancel_saved_institutional_daily)
            layout.addWidget(self.institutional_daily_widget)
        if key in {"institutional_flow", "credit_transaction", "tdcc_shareholding", "scheduler_status"}:
            info_group = QGroupBox("資料域狀態與治理說明")
            _set_update_group_tone(info_group)
            info_layout = QVBoxLayout(info_group)
            info_layout.setSpacing(10)

            status_desc = {
                "institutional_flow": "『三大法人』屬 Phase 3C 候選研究資料 (Candidate Data)。\n"
                                      "安全邊界說明：目前獨立於正式資料庫外，嚴禁直接參與 ScoringEngine、Recommendation、Advice、Portfolio 或任何交易邏輯。\n"
                                      "可按上方按鈕抓取上次成功 checkpoint 之後至今日的官方交易日；如需完整歷史，再使用下方 CLI 命令。",
                "credit_transaction": "『信用交易 (融資融券)』屬 Phase 3C 候選研究資料 (Candidate Data)。\n"
                                      "安全邊界說明：獨立於正式資料庫外，嚴禁將融資券餘額假裝為 0 股或填入正式資料庫。\n"
                                      "可按上方按鈕抓取上次成功 checkpoint 之後至今日的官方交易日；如需兩年歷史，再使用下方 CLI 命令。",
                "tdcc_shareholding": "『集保股權』目前僅 OpenAPI `id=1-5` 提供最新單週公開資料，不支援歷史多日期輪詢回補 (BLOCKED_NO_HISTORICAL_ENDPOINT)。\n"
                                    "可按上方按鈕取得官方最新週 snapshot；資料日採官方 payload，不會冒充成執行日。",
                "scheduler_status": "此頁只讀取明確的 scheduled artifacts 來觀測排程執行狀態；每日資料更新 task 的註冊／執行，與 Evidence／ML 的生產寫入授權是不同層次。\n"
                                    "目前 `production_scheduler_allowed=false` 仍固定不變；此頁不手動觸發、不修改 Windows Task Scheduler，也不把單一工作成功解讀成整體排程或正式治理已通過。"
            }

            text_label = QLabel(status_desc.get(key, ""))
            text_label.setWordWrap(True)
            text_label.setProperty("role", "muted")
            text_label.setStyleSheet("font-size: 12px;")
            info_layout.addWidget(text_label)

            if key in {"institutional_flow", "credit_transaction", "tdcc_shareholding"}:
                cli_box = QTextEdit()
                cli_box.setReadOnly(True)
                cli_box.setMaximumHeight(80)
                if key == "tdcc_shareholding":
                    cmd_str = (
                        "$env:PHASE3C_CANDIDATE_DB_PATH = 'F:/Min/Python/Project/FA_Data_candidate/phase3c_candidate.db'\n"
                        "$endDate = (Get-Date).ToString('yyyy-MM-dd')\n"
                        "python scripts/update_phase3c_candidates.py `\n"
                        "  --date $endDate --sources tdcc --include-latest-tdcc `\n"
                        "  --db-path $env:PHASE3C_CANDIDATE_DB_PATH `\n"
                        "  --confirm apply-phase3c-candidate-ingestion"
                    )
                else:
                    source_arg = (
                        "institutional"
                        if key == "institutional_flow"
                        else "credit"
                    )
                    cmd_str = (
                        "$env:PHASE3C_CANDIDATE_DB_PATH = 'F:/Min/Python/Project/FA_Data_candidate/phase3c_candidate.db'\n"
                        "$startDate = (Get-Date).AddYears(-2).ToString('yyyy-MM-dd')\n"
                        "$endDate = (Get-Date).ToString('yyyy-MM-dd')\n"
                        "python scripts/update_phase3c_candidates.py `\n"
                        f"  --start-date $startDate --end-date $endDate `\n"
                        f"  --sources {source_arg} `\n"
                        "  --db-path $env:PHASE3C_CANDIDATE_DB_PATH `\n"
                        "  --confirm apply-phase3c-candidate-ingestion"
                    )
                cli_box.setPlainText(cmd_str)
                cli_box.setProperty("role", "code")
                info_layout.addWidget(QLabel("可複製的安全受控 CLI 回補命令 (寫入隔離 Candidate DB)："))
                info_layout.addWidget(cli_box)

            if key == "scheduler_status":
                self.scheduler_status_table = SchedulerStatusTable(self)
                info_layout.addWidget(self.scheduler_status_table)
                log_box = QTextEdit()
                self.scheduler_status_log_box = log_box
                log_box.setReadOnly(True)
                log_box.setPlaceholderText("背景排程尚未啟動，目前無執行日誌。")
                log_box.setProperty("role", "code")
                status_path = self.data_freshness_status_path
                if status_path is not None and status_path.exists():
                    try:
                        import json
                        status_data = json.loads(status_path.read_text(encoding="utf-8"))
                        if isinstance(status_data, dict):
                            log_box.setPlainText(format_data_freshness_preview(status_data))
                            self.scheduler_status_table.set_operations([
                                {
                                    "label": "data_freshness (初始預覽)",
                                    "status": status_data.get("status", "unknown"),
                                    "observed_at": status_data.get("updated_at") or status_data.get("timestamp") or "—",
                                    "summary": status_data.get("summary") or status_data.get("message") or "單一工作預覽；按「檢查此資料源狀態」載入全部。",
                                }
                            ])
                        else:
                            log_box.setPlainText("資料新鮮度 artifact 格式不符：預期 JSON object。")
                    except Exception as e:
                        log_box.setPlainText(f"加載資料新鮮度 artifact 失敗：{e}")
                elif status_path is None:
                    log_box.setPlainText("尚未設定資料新鮮度 artifact 路徑。")
                info_layout.addWidget(
                    QLabel(
                        "初始預覽：data_freshness/latest_status.json（單一工作；非整體 Scheduler 狀態）。"
                        "按「檢查此資料源狀態」後，才會載入 scheduled/* 的唯讀彙總。"
                    )
                )
                raw_drawer = CollapsibleSectionPanel("原始排程日誌明細", collapsed=True, parent=self)
                raw_drawer.content_layout.addWidget(log_box)
                info_layout.addWidget(raw_drawer)

            op_group = QGroupBox("資料檢查")
            _set_update_group_tone(op_group)
            button_layout = QHBoxLayout(op_group)
            check_btn = QPushButton("檢查此資料源狀態")
            check_btn.setMinimumHeight(35)
            check_btn.setProperty("variant", "ghost")
            check_btn.clicked.connect(lambda _checked=False, source=key: self._check_source_detail(source, force=True))
            button_layout.addWidget(check_btn)

            if key in {
                "institutional_flow",
                "credit_transaction",
                "tdcc_shareholding",
            }:
                update_btn = QPushButton(
                    "抓取最新週候選" if key == "tdcc_shareholding" else "更新至最新候選"
                )
                update_btn.setObjectName(f"{key}_update_btn")
                update_btn.setMinimumHeight(35)
                update_btn.setProperty("variant", "primary")
                update_btn.setToolTip(
                    "只寫入 PHASE3C_CANDIDATE_DB_PATH 指定的隔離 Candidate DB；"
                    "不會寫入正式 twstock.db，也不會接入評分／推薦／交易。"
                )
                update_btn.clicked.connect(
                    lambda _checked=False, source=key: self._execute_phase3c_candidate_update(source)
                )
                setattr(self, f"{key}_update_btn", update_btn)
                button_layout.addWidget(update_btn)
            button_layout.addStretch()

            # 操作列與狀態摘要優先，長篇治理說明／CLI 只放在後方，避免
            # 使用者進入子頁仍必須捲到頁尾才能按下更新或檢查。
            layout.addWidget(op_group)
            if (
                key in {"institutional_flow", "credit_transaction", "tdcc_shareholding"}
                and configured_candidate_db_path() is None
            ):
                candidate_path_warn = QLabel(
                    "提示：目前尚未設定有效的 PHASE3C_CANDIDATE_DB_PATH（.db 路徑），"
                    "執行「更新至最新候選／抓取最新週候選」前請先配置隔離 Candidate DB。"
                )
                candidate_path_warn.setWordWrap(True)
                candidate_path_warn.setStyleSheet("font-size: 11px;")
                _set_update_status_tone(candidate_path_warn, "warning")
                layout.addWidget(candidate_path_warn)
            # 候選資料源與排程頁也要有自己的唯讀狀態摘要；只更新頂部
            # 卡片／載入一次 raw JSON，會讓使用者無法判斷檢查是否完成。
            if key in {
                "institutional_flow",
                "credit_transaction",
                "tdcc_shareholding",
                "scheduler_status",
            }:
                self._add_source_detail_status(layout, key, self)
            # info_group 內含完整的來源／CLI 說明，保留在操作列之後。
            layout.addWidget(info_group)

            layout.addStretch()
            return
        descriptions = {
            "daily": "檢查與維護每日股價原始資料（TWSE + TPEX）與 SQLite 對應數據。此處支援增量合併與 Danger Zone 強制重新合併。",
            "market": "檢查與更新加權指數大盤數據。此處會將大盤資料同步儲存至資料庫的 market_indices 表。",
            "industry": "檢查與更新產業指數數據，可將各產業分類的歷史指數同步至 industry_indices 表。",
            "broker_branch": "維護 MoneyDJ 目前啟用的追蹤分點之買賣超資料，並可執行券商分點合併至 SQLite broker_flows 表。",
            "technical": "增量或全量重新計算個股的技術指標（KD, MACD, RSI 等），並高速批量儲存至資料庫中。",
            "monthly_revenue": "依序抓取候選快照、先檢查，再確認寫入。抓取時系統自動存檔；輸出檔名與資料版本由系統管理。",
        }

        desc_label = QLabel(descriptions.get(key, "檢查此資料來源的更新狀態。"))
        desc_label.setProperty("role", "muted")
        desc_label.setStyleSheet("font-size: 12px;")
        desc_label.setWordWrap(True)
        layout.addWidget(desc_label)

        if key == "monthly_revenue":
            self._monthly_revenue_preview_signature = None
            config_group = QGroupBox("使用其他來源檔案（進階；預設自動）")
            _set_update_group_tone(config_group)
            config_group.setCheckable(True)
            config_group.setChecked(False)
            config_content = QWidget(config_group)
            config_content.setObjectName("monthly_revenue_advanced_source_content")
            form_layout = QFormLayout(config_content)
            form_layout.setSpacing(8)

            self.monthly_revenue_snapshot_input = QLineEdit()
            self.monthly_revenue_snapshot_input.setObjectName("monthly_revenue_snapshot_input")
            default_snapshot = self._default_monthly_revenue_snapshot_path()
            self.monthly_revenue_snapshot_input.setText(
                str(default_snapshot) if default_snapshot is not None else ""
            )
            self.monthly_revenue_snapshot_input.setPlaceholderText(
                "尚無候選；請先抓取最新候選快照"
            )
            self.monthly_revenue_snapshot_input.setToolTip(
                "這是系統自動保存的全市場月營收候選快照。抓取會自動決定輸出檔名；如要改用其它已核對快照，再按「選擇候選」。"
            )
            self.monthly_revenue_snapshot_input.setReadOnly(True)
            snapshot_picker = QPushButton("選擇候選…")
            snapshot_picker.setObjectName("monthly_revenue_snapshot_picker")
            snapshot_picker.clicked.connect(self._choose_monthly_revenue_snapshot)
            snapshot_row = QWidget()
            snapshot_row_layout = QHBoxLayout(snapshot_row)
            snapshot_row_layout.setContentsMargins(0, 0, 0, 0)
            snapshot_row_layout.addWidget(self.monthly_revenue_snapshot_input, 1)
            snapshot_row_layout.addWidget(snapshot_picker)

            self.monthly_revenue_availability_input = QLineEdit()
            self.monthly_revenue_availability_input.setObjectName("monthly_revenue_availability_input")
            self.monthly_revenue_availability_input.setText(str(self._default_monthly_revenue_availability_path()))
            self.monthly_revenue_availability_input.setToolTip(
                "系統正式可得日對照檔，決定月營收從何時起可供歷史研究使用。一般情況保持預設，不需另選檔案。"
            )
            self.monthly_revenue_availability_input.setReadOnly(True)
            availability_picker = QPushButton("選擇對照…")
            availability_picker.setObjectName("monthly_revenue_availability_picker")
            availability_picker.clicked.connect(self._choose_monthly_revenue_availability)
            availability_row = QWidget()
            availability_row_layout = QHBoxLayout(availability_row)
            availability_row_layout.setContentsMargins(0, 0, 0, 0)
            availability_row_layout.addWidget(self.monthly_revenue_availability_input, 1)
            availability_row_layout.addWidget(availability_picker)

            self.monthly_revenue_source_version_input = QLineEdit()
            self.monthly_revenue_source_version_input.setObjectName("monthly_revenue_source_version_input")
            self.monthly_revenue_source_version_input.setReadOnly(True)

            # 從目前候選檔名推導版本；無法判讀時保持空白，不沿用舊版本。
            snapshot_path = self._default_monthly_revenue_snapshot_path()
            import re
            match = (
                re.search(r"_(\d{4}-\d{2}-\d{2})\.csv$", snapshot_path.name)
                if snapshot_path is not None
                else None
            )
            default_version = (
                f"mops-static-snapshot-monthly-revenue-{match.group(1)}"
                if match else ""
            )

            self.monthly_revenue_source_version_input.setText(default_version)
            self.monthly_revenue_source_version_input.setToolTip(
                "系統依候選快照日期自動產生的資料版本識別，不是輸出檔名；唯讀，避免來源配錯。"
            )

            def on_snapshot_changed(text: str):
                import re
                from pathlib import Path
                path = Path(text.strip())
                match = re.search(r"_(\d{4}-\d{2}-\d{2})\.csv$", path.name)
                if match:
                    self.monthly_revenue_source_version_input.setText(
                        f"mops-static-snapshot-monthly-revenue-{match.group(1)}"
                    )
                else:
                    self.monthly_revenue_source_version_input.clear()
                self._invalidate_monthly_revenue_preview()
                if hasattr(self, "monthly_revenue_candidate_hint_label"):
                    self._refresh_monthly_revenue_candidate_hint()
            self.monthly_revenue_snapshot_input.textChanged.connect(on_snapshot_changed)
            self.monthly_revenue_availability_input.textChanged.connect(
                lambda _text: self._invalidate_monthly_revenue_preview()
            )

            form_layout.addRow("候選快照（可選另一份）：", snapshot_row)
            form_layout.addRow("歷史可用日對照（系統預設）：", availability_row)
            form_layout.addRow("系統資料版本（自動，不需命名）：", self.monthly_revenue_source_version_input)
            config_layout = QVBoxLayout(config_group)
            config_layout.setContentsMargins(10, 6, 10, 8)
            config_layout.addWidget(config_content)
            config_content.hide()
            config_group.toggled.connect(config_content.setVisible)
            layout.addWidget(config_group)

            workflow_hint = QLabel(
                "操作順序：抓取最新候選快照 → 先檢查 → 確認後寫入。"
                "不必自行命名或指定輸出檔；只有要使用其它快照時才更換候選檔。"
            )
            workflow_hint.setWordWrap(True)
            workflow_hint.setProperty("role", "hint")
            layout.addWidget(workflow_hint)

            try:
                if self._market_date_error is not None:
                    raise RuntimeError(self._market_date_error)
                expected_period = self._latest_expected_monthly_revenue_period()
            except RuntimeError:
                expected_hint = (
                    "目前無法取得台灣市場日期，暫不推算預期月營收期別；"
                    "請確認系統時間服務後重試。"
                )
            else:
                expected_hint = (
                    f"預期檢查期別：{expected_period}（依台灣日期與公告節奏）；"
                    "下方抓取只建立候選快照，不會直接寫入正式資料庫。"
                )
            self.monthly_revenue_candidate_hint_label = QLabel(expected_hint)
            self.monthly_revenue_candidate_hint_label.setWordWrap(True)
            self.monthly_revenue_candidate_hint_label.setProperty("role", "hint")
            layout.addWidget(self.monthly_revenue_candidate_hint_label)
            self._monthly_revenue_expected_period_hint = expected_hint
            self._refresh_monthly_revenue_candidate_hint()

            op_group = QGroupBox("月營收資料操作")
            _set_update_group_tone(op_group)
            button_layout = QHBoxLayout(op_group)
            button_layout.setSpacing(10)

            monthly_check_btn = QPushButton("檢查此資料源狀態")
            monthly_check_btn.setObjectName("monthly_revenue_check_btn")
            monthly_check_btn.setMinimumHeight(35)
            monthly_check_btn.setProperty("variant", "ghost")
            monthly_check_btn.setToolTip("檢查本地與 SQLite 中目前月營收記錄筆數、最新年月與 PIT 狀態。")
            monthly_check_btn.clicked.connect(
                lambda _checked=False, source=key: self._check_source_detail(source, force=True)
            )
            button_layout.addWidget(monthly_check_btn)

            self.monthly_revenue_fetch_btn = QPushButton("抓取最新候選快照")
            self.monthly_revenue_fetch_btn.setObjectName("monthly_revenue_fetch_btn")
            self.monthly_revenue_fetch_btn.setMinimumHeight(35)
            self.monthly_revenue_fetch_btn.setToolTip(
                "向 MOPS 官方 static endpoint 取得通常應可用的最新月營收期別，"
                "只寫入 output/monthly_revenue_mops_snapshots 候選檔與 raw HTML；"
                "不寫入 SQLite，也不自動修改 availability mapping。"
            )
            self.monthly_revenue_fetch_btn.setProperty("variant", "warning")
            self.monthly_revenue_fetch_btn.clicked.connect(
                self._execute_monthly_revenue_candidate_fetch
            )
            button_layout.addWidget(self.monthly_revenue_fetch_btn)

            self.monthly_revenue_dry_run_btn = QPushButton("先檢查，不寫入")
            self.monthly_revenue_dry_run_btn.setObjectName("monthly_revenue_dry_run_btn")
            self.monthly_revenue_dry_run_btn.setMinimumHeight(35)
            self.monthly_revenue_dry_run_btn.setProperty("variant", "ghost")
            self.monthly_revenue_dry_run_btn.setToolTip("只檢查可回填筆數與診斷結果，不寫入正式資料庫。")
            self.monthly_revenue_dry_run_btn.clicked.connect(
                lambda _checked=False: self._execute_monthly_revenue_backfill(apply=False)
            )
            button_layout.addWidget(self.monthly_revenue_dry_run_btn)

            self.monthly_revenue_apply_btn = QPushButton("確認後寫入歷史月營收")
            self.monthly_revenue_apply_btn.setObjectName("monthly_revenue_apply_btn")
            self.monthly_revenue_apply_btn.setMinimumHeight(35)
            self.monthly_revenue_apply_btn.setEnabled(False)
            self.monthly_revenue_apply_btn.setToolTip(
                "先完成候選檢查；確認後依歷史可用日對照回填正式月營收與 PIT mapping。"
                "此流程不同於下方只更新現況研究資料。"
            )
            self.monthly_revenue_apply_btn.setProperty("variant", "success")
            self.monthly_revenue_apply_btn.clicked.connect(
                lambda _checked=False: self._execute_monthly_revenue_backfill(apply=True)
            )
            button_layout.addWidget(self.monthly_revenue_apply_btn)
            self.monthly_revenue_current_btn = QPushButton("更新現況研究資料")
            self.monthly_revenue_current_btn.setObjectName("monthly_revenue_current_btn")
            self.monthly_revenue_current_btn.setMinimumHeight(35)
            self.monthly_revenue_current_btn.setToolTip(
                "重驗兩市場raw HTML、來源hash與千元單位，轉成TWD後保留版本供現況研究。"
                "不回填公告時間，也不修改正式歷史PIT月營收。"
            )
            self.monthly_revenue_current_btn.clicked.connect(
                lambda _checked=False: self._execute_monthly_revenue_backfill(apply=True, current_only=True)
            )
            button_layout.addStretch()
            layout.addWidget(op_group)

            current_group = QGroupBox("只更新現況研究（獨立流程）")
            _set_update_group_tone(current_group, "muted")
            current_layout = QVBoxLayout(current_group)
            current_layout.addWidget(QLabel(
                "使用目前候選快照追加現況觀測；不使用歷史可得日對照，也不回填正式歷史 PIT。"
            ))
            current_layout.addWidget(self.monthly_revenue_current_btn)
            layout.addWidget(current_group)
            self._add_source_detail_status(layout, key, self)
            layout.addStretch()
            return

        # 針對需要日期設定的分頁（daily, market, industry, broker_branch）
        if key in {"daily", "market", "industry", "broker_branch"}:
            date_group = QGroupBox("手動下載日期範圍")
            _set_update_group_tone(date_group)
            date_layout = QFormLayout(date_group)
            date_layout.setSpacing(8)

            end_date_edit = QDateEdit()
            end_date_edit.setDate(
                self._default_taiwan_market_qdate(end_date_edit)
            )
            self._configure_date_edit(end_date_edit)
            end_date_edit.setToolTip(
                "【結束日期】\n"
                "設定下載或更新資料的截止日期。\n"
                "當您在任何一個分頁修改此日期，其他分頁的結束日期將同步聯動更新。"
            )
            today_btn = QPushButton("今日")
            today_btn.setMaximumWidth(52)
            today_btn.setToolTip("將結束日期設定為今天。")
            today_btn.clicked.connect(lambda _checked=False, k=key: self._set_shared_end_date_today(k))

            lookback_spin = QSpinBox()
            lookback_spin.setRange(1, 365)
            lookback_spin.setValue(10)
            lookback_spin.setSuffix(" 個工作日")
            lookback_spin.setToolTip(
                "【最近範圍（工作日）】\n"
                "設定從「結束日期」往前推算的工作日數量（自動略過週六、週日，含結束日共 N 個工作日）。\n"
                "當您在「全部資料」或任一分頁修改時，全部與各分頁區間會同步聯動更新。"
            )

            end_date_row = QHBoxLayout()
            end_date_row.addWidget(end_date_edit)
            end_date_row.addWidget(self._create_calendar_button(end_date_edit))
            end_date_row.addWidget(today_btn)
            end_date_row.addStretch()
            date_layout.addRow("結束日期:", end_date_row)
            date_layout.addRow("最近範圍:", lookback_spin)
            layout.addWidget(date_group)

            setattr(self, f"{key}_end_date", end_date_edit)
            setattr(self, f"{key}_lookback", lookback_spin)

            end_date_edit.dateChanged.connect(lambda _d, k=key: self._sync_dates(k))
            lookback_spin.valueChanged.connect(lambda _v, k=key: self._sync_dates(k))

            if key == "daily":
                self.end_date = end_date_edit
                self.lookback_days = lookback_spin

        # 針對技術指標計算分頁
        if key == "technical":
            tech_group = QGroupBox("技術指標計算配置")
            _set_update_group_tone(tech_group)
            tech_layout = QVBoxLayout(tech_group)
            tech_layout.setSpacing(8)

            mode_layout = QHBoxLayout()
            mode_layout.addWidget(QLabel("計算模式:"))

            self.tech_incremental_radio = QRadioButton("增量更新（只計算新數據）")
            self.tech_incremental_radio.setChecked(True)
            self.tech_incremental_radio.setToolTip(
                "【增量更新模式】\n"
                "僅針對資料庫中最新交易日或尚未計算過指標的新股價數據進行計算。\n"
                "計算速度極快，是日常更新的首選模式。"
            )
            mode_layout.addWidget(self.tech_incremental_radio)

            self.tech_force_all_radio = QRadioButton("強制全量更新（重新計算所有數據）")
            self.tech_force_all_radio.setToolTip(
                "【強制全量更新模式】\n"
                "忽略已計算好的歷史指標，重新對資料庫內的所有股票歷史數據計算技術指標。\n"
                "運算時間較長，通常僅在修改了技術指標算法邏輯時使用。"
            )
            mode_layout.addWidget(self.tech_force_all_radio)
            mode_layout.addStretch()
            tech_layout.addLayout(mode_layout)

            stock_form = QFormLayout()
            self.tech_stock_input = QLineEdit()
            self.tech_stock_input.setPlaceholderText("留空則處理所有股票，例如：2330")
            self.tech_stock_input.setToolTip(
                "【股票代號（選填）】\n"
                "如果只想重算特定一檔股票的技術指標，請在此輸入股票代號（如 2330）。\n"
                "若保持留空，則會對資料庫中所有的股票進行計算。"
            )
            stock_form.addRow("股票代號（可選）:", self.tech_stock_input)
            tech_layout.addLayout(stock_form)

            layout.addWidget(tech_group)

        # 操作按鈕面板
        op_group = QGroupBox("數據操作")
        _set_update_group_tone(op_group)
        if key == "daily":
            op_vbox = QVBoxLayout(op_group)
            op_vbox.setSpacing(8)
            button_layout = QHBoxLayout()
            button_layout.setSpacing(10)
            daily_row2_layout = QHBoxLayout()
            daily_row2_layout.setSpacing(10)
        else:
            button_layout = QHBoxLayout(op_group)
            button_layout.setSpacing(10)

        check_btn = QPushButton("檢查此資料源狀態")
        check_btn.setMinimumHeight(35)
        check_btn.setToolTip(
            "【檢查此資料源狀態】\n"
            "單獨檢查此項資料來源在本地原始檔案目錄以及 SQLite 資料庫中的最新狀態（最新日期、總記錄數），\n"
            "並更新頂部的對應數據卡片與下方日誌主控台。"
        )
        check_btn.setProperty("variant", "ghost")
        check_btn.clicked.connect(lambda _checked=False, source=key: self._check_source_detail(source, force=True))
        button_layout.addWidget(check_btn)

        if key in {"daily", "market", "industry", "broker_branch"}:
            update_btn = QPushButton("手動下載此資料源")
            setattr(self, f"{key}_update_btn", update_btn)
            update_btn.setMinimumHeight(35)
            update_tooltips = {
                "daily": (
                    "【手動下載此資料源（每日股價）】\n"
                    "依上方工作日區間同時抓取 TWSE 與 TPEX 單日 CSV 至 raw/daily_price/ 與 daily_price_tpex/，\n"
                    "同步 daily_prices 後增量計算技術指標。"
                ),
                "market": (
                    "【手動下載此資料源（大盤指數）】\n"
                    "依上方工作日區間下載大盤指數 CSV 至 raw/market_index/，\n"
                    "並在 SQLite 模式下同步寫入 market_indices 資料表。"
                ),
                "industry": (
                    "【手動下載此資料源（產業指數）】\n"
                    "依上方工作日區間下載產業指數 CSV 至 raw/industry/，\n"
                    "並在 SQLite 模式下同步寫入 industry_indices 資料表（支援部分市場成功寫入）。"
                ),
                "broker_branch": (
                    "【手動下載此資料源（券商分點）】\n"
                    "依上方工作日區間下載目前啟用的追蹤分點至 raw/broker_flow/，\n"
                    "並在 SQLite 模式下同步寫入 broker_flows 資料表。"
                ),
            }
            update_btn.setToolTip(update_tooltips[key])
            update_btn.setProperty("variant", "primary")
            update_btn.clicked.connect(lambda _checked=False, k=key: self._dispatch_update(k))
            button_layout.addWidget(update_btn)
            if key == "daily":
                self.daily_tab_check_ohlc_btn = QPushButton("全庫 OHLC 檢查")
                self.daily_tab_check_ohlc_btn.setObjectName("daily_tab_check_ohlc_btn")
                self.daily_tab_check_ohlc_btn.setMinimumHeight(35)
                self.daily_tab_check_ohlc_btn.setProperty("variant", "ghost")
                self.daily_tab_check_ohlc_btn.setToolTip(
                    "檢查 SQLite daily_prices 已存在資料列的 OHLC 欄位是否為 NULL（與首頁共用流程）；不檢查 CSV、零值或缺少的資料列。"
                )
                self.daily_tab_check_ohlc_btn.clicked.connect(self._check_daily_prices_ohlc_completeness)
                button_layout.addWidget(self.daily_tab_check_ohlc_btn)

                self.tpex_background_btn = QPushButton("背景補齊 TPEX + 技術指標")
                self.tpex_background_btn.setMinimumHeight(35)
                self.tpex_background_btn.setToolTip(
                    "【背景補齊 TPEX + 技術指標】\n"
                    "將以背景方式執行 TPEX 區間抓取（含 fallback / 重複日短路）、同步日價到 SQLite，並立即進行技術指標增量更新。\n"
                    "任務會寫入背景狀態檔，可用「檢查背景任務狀態」隨時查看最新進度。"
                )
                self.tpex_background_btn.setProperty("variant", "warning")
                self.tpex_background_btn.clicked.connect(self._execute_background_tpex_refresh)
                daily_row2_layout.addWidget(self.tpex_background_btn)

                self.tpex_background_status_btn = QPushButton("檢查背景任務狀態")
                self.tpex_background_status_btn.setMinimumHeight(35)
                self.tpex_background_status_btn.setToolTip(
                    "【檢查背景任務狀態】\n"
                    "讀取背景任務的 JSON 狀態檔，確認目前是 running / done / failed，以及 TPEX、SQLite、技術指標三個步驟結果。"
                )
                self.tpex_background_status_btn.setProperty("variant", "ghost")
                self.tpex_background_status_btn.clicked.connect(self._show_tpex_background_status)
                daily_row2_layout.addWidget(self.tpex_background_status_btn)

        if key == "daily":
            self.merge_btn = QPushButton("合併每日股價")
            self.merge_btn.setMinimumHeight(35)
            self.merge_btn.setProperty("variant", "success")
            self.merge_btn.setToolTip(
                "【合併每日股價】\n"
                "將本地 daily_price/ 與 daily_price_tpex/ 目錄下下載好的單日股價 CSV 檔案合併為 stock_data_whole.csv，\n"
                "並同步增量寫入 SQLite 資料庫的 daily_prices 表中。"
            )
            self.merge_btn.clicked.connect(self._execute_merge)
            daily_row2_layout.addWidget(self.merge_btn)
        elif key == "broker_branch":
            self.merge_broker_branch_btn = QPushButton("合併券商分點")
            self.merge_broker_branch_btn.setMinimumHeight(35)
            self.merge_broker_branch_btn.setProperty("variant", "success")
            self.merge_broker_branch_btn.setToolTip(
                "【合併券商分點】\n"
                "將本地 broker_flow/ 內目前啟用的追蹤分點買賣超 CSV 數據進行增量合併為 merged.csv，\n"
                "並同步寫入 SQLite 資料庫的 broker_flows 表中，供主力流向分析使用。"
            )
            self.merge_broker_branch_btn.clicked.connect(self._execute_merge_broker_branch)
            button_layout.addWidget(self.merge_broker_branch_btn)
        elif key == "technical":
            self.calculate_tech_btn = QPushButton("計算技術指標")
            self.calculate_tech_btn.setMinimumHeight(35)
            self.calculate_tech_btn.setProperty("variant", "success")
            self.calculate_tech_btn.setToolTip(
                "【計算技術指標】\n"
                "依據上方的指標配置，計算個股的 KD, MACD, RSI, ADX 與均線等技術指標，\n"
                "並將計算結果高速儲存至 SQLite 資料庫中。推薦與回測引擎非常依賴此指標，\n"
                "因此手動合併完股價後，務必要點擊此處計算技術指標，系統功能才能正常運作。"
            )
            self.calculate_tech_btn.clicked.connect(self._execute_calculate_technical_indicators)
            button_layout.addWidget(self.calculate_tech_btn)

        export_btn = QPushButton("匯出 CSV 備案")
        export_btn.setMinimumHeight(35)
        export_btn.setProperty("variant", "secondary")
        export_btn.setToolTip(
            "【匯出 CSV 備案】\n"
            "將 SQLite 資料庫中此資料來源所屬的資料表，匯出為 Excel 可直接開啟的\n"
            "UTF-8 with BOM 編碼的 CSV 檔案。您可以選擇匯出「最近範圍」或「全部歷史」。\n"
            "這屬於離線備份與人工調研的輔助備案功能，日常更新不需要使用。"
        )
        export_btn.clicked.connect(lambda _checked=False, source=key: self._execute_export_csv(source))
        button_layout.addWidget(export_btn)
        button_layout.addStretch()
        if key == "daily":
            daily_row2_layout.addStretch()
            op_vbox.addLayout(button_layout)
            op_vbox.addLayout(daily_row2_layout)
            daily_role_hint = QLabel(
                "分工說明：「手動下載此資料源」抓取 TWSE 和 TPEX、同步日價並增量計算技術指標；"
                "「背景補齊 TPEX + 技術指標」僅補齊 TPEX，並以獨立程序同步日價和計算技術指標。"
            )
            daily_role_hint.setWordWrap(True)
            daily_role_hint.setProperty("role", "muted")
            daily_role_hint.setStyleSheet("font-size: 11px;")
            op_vbox.addWidget(daily_role_hint)
        else:
            layout.addWidget(op_group)

        if key == "daily":
            layout.addWidget(op_group)
            self.daily_tab_ohlc_status_label = QLabel(
                "OHLC 完整度檢查：尚未執行。",
                self,
            )
            self.daily_tab_ohlc_status_label.setObjectName("daily_tab_ohlc_status_label")
            self.daily_tab_ohlc_status_label.setWordWrap(True)
            _set_update_status_tone(self.daily_tab_ohlc_status_label, "info")
            layout.addWidget(self.daily_tab_ohlc_status_label)

            self.tpex_background_status_label = QLabel(
                "TPEX 背景任務：尚未啟動｜尚未產生狀態檔",
                self,
            )
            self.tpex_background_status_label.setWordWrap(True)
            self._set_tpex_background_status_label("not_started", level="warning")
            layout.addWidget(self.tpex_background_status_label)

        if key in {"daily", "market", "industry", "broker_branch", "technical", "monthly_revenue"}:
            self._add_source_detail_status(layout, key, self)

        if key == "daily":
            danger_group = QGroupBox("高風險操作區 (Danger Zone)")
            _set_update_group_tone(danger_group, "danger")
            danger_layout = QVBoxLayout(danger_group)
            danger_layout.setSpacing(6)

            danger_desc = QLabel("強制重新合併會忽略既有合併結果並重建股價合併 CSV，再將可用日檔逐鍵同步至 SQLite。此操作可能耗時較長，不能保證修復缺失的來源資料。")
            danger_desc.setProperty("role", "muted")
            danger_desc.setStyleSheet("font-size: 11px;")
            danger_desc.setWordWrap(True)

            self.force_merge_btn = QPushButton("強制重新合併所有每日股價")
            self.force_merge_btn.setMinimumHeight(35)
            self.force_merge_btn.setProperty("variant", "danger")
            self.force_merge_btn.setToolTip(
                "【強制重新合併所有每日股價】\n"
                "重建合併 CSV，並將可用日檔逐鍵同步到 daily_prices。\n"
                "不會重建 SQLite 索引，也不能保證補齊缺少的日檔。"
            )
            self.force_merge_btn.clicked.connect(self._execute_force_merge)

            danger_layout.addWidget(danger_desc)
            danger_layout.addWidget(self.force_merge_btn)
            layout.addWidget(danger_group)

        layout.addStretch()

    def _default_monthly_revenue_snapshot_path(self) -> Path | None:
        config = getattr(self.update_service, "config", None)
        if config is None:
            return None
        snapshot_dir = getattr(config, "output_root", Path("")) / "monthly_revenue_mops_snapshots"
        selected = select_latest_monthly_revenue_snapshot(snapshot_dir)
        return selected

    def _refresh_monthly_revenue_candidate_hint(self) -> None:
        """明示目前選到的 CSV；沒有候選時指向系統自動輸出位置。"""

        label = getattr(self, "monthly_revenue_candidate_hint_label", None)
        if label is None:
            return
        snapshot_text = self.monthly_revenue_snapshot_input.text().strip()
        snapshot_path = Path(snapshot_text) if snapshot_text else None
        if (
            snapshot_path is not None
            and snapshot_path.is_file()
            and snapshot_path.suffix.casefold() == ".csv"
        ):
            state = f"目前候選：{snapshot_path.name}。"
        else:
            config = getattr(self.update_service, "config", None)
            output_root = getattr(config, "output_root", Path(""))
            output_dir = Path(output_root) / "monthly_revenue_mops_snapshots"
            state = (
                "目前沒有可用候選快照；請先按「抓取最新候選快照」。"
                f"系統會自動保存到：{output_dir}（檔名由系統建立）。"
            )
        base_hint = getattr(self, "_monthly_revenue_expected_period_hint", "")
        label.setText(f"{base_hint}\n{state}" if base_hint else state)

    def _default_monthly_revenue_availability_path(self) -> Path:
        config = getattr(self.update_service, "config", None)
        if config is None:
            return Path("")
        return getattr(config, "monthly_revenue_availability_file", Path(""))

    def _choose_monthly_revenue_snapshot(self) -> None:
        current = self.monthly_revenue_snapshot_input.text().strip()
        selected, _ = QFileDialog.getOpenFileName(
            self, "選擇月營收候選 CSV",
            str(Path(current).parent) if current else "", "CSV 檔案 (*.csv)"
        )
        if selected:
            self.monthly_revenue_snapshot_input.setText(selected)

    def _choose_monthly_revenue_availability(self) -> None:
        current = self.monthly_revenue_availability_input.text().strip()
        selected, _ = QFileDialog.getOpenFileName(
            self, "選擇正式歷史可得日對照 CSV",
            str(Path(current).parent) if current else "", "CSV 檔案 (*.csv)"
        )
        if selected:
            self.monthly_revenue_availability_input.setText(selected)

    def _monthly_revenue_input_signature(self) -> tuple[str, ...]:
        """將最近一次預覽綁定到輸入路徑、內容雜湊及版本標籤。"""
        signature: list[str] = []
        for raw_path in (
            self.monthly_revenue_snapshot_input.text().strip(),
            self.monthly_revenue_availability_input.text().strip(),
        ):
            path = Path(raw_path)
            try:
                hasher = sha256()
                with path.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        hasher.update(chunk)
                digest = hasher.hexdigest()
            except OSError:
                digest = "unreadable-or-missing"
            signature.extend((str(path.resolve(strict=False)), digest))
        signature.append(self.monthly_revenue_source_version_input.text().strip())
        return tuple(signature)

    def _invalidate_monthly_revenue_preview(self) -> None:
        self._monthly_revenue_preview_signature = None
        button = getattr(self, "monthly_revenue_apply_btn", None)
        if button is not None:
            button.setEnabled(False)

    def _set_monthly_revenue_buttons_enabled(self, enabled: bool):
        for attr in (
            "monthly_revenue_fetch_btn",
            "monthly_revenue_dry_run_btn",
            "monthly_revenue_apply_btn",
            "monthly_revenue_current_btn",
        ):
            button = getattr(self, attr, None)
            if button:
                if attr == "monthly_revenue_apply_btn":
                    preview_ready = getattr(
                        self, "_monthly_revenue_preview_signature", None
                    ) == self._monthly_revenue_input_signature()
                    button.setEnabled(enabled and preview_ready)
                else:
                    button.setEnabled(enabled)

    def _default_taiwan_market_qdate(self, date_edit: QDateEdit) -> QDate:
        """用頁面啟動時的台灣日期設定欄位；日期未知時不借用主機日期。"""

        market_date = self._market_date_at_start
        if market_date is None:
            date_edit.setEnabled(False)
            date_edit.setToolTip(
                "無法取得台灣市場日期，日期欄位已停用；確認時間服務後請重新開啟此頁。"
            )
            return QDate()
        return QDate(market_date.year, market_date.month, market_date.day)

    def _reject_if_startup_market_date_unknown(self) -> bool:
        if self._market_date_at_start is not None:
            return False
        QMessageBox.warning(
            self,
            "台灣市場日期不可用",
            "頁面啟動時無法取得台灣市場日期，未啟動資料更新。"
            "請確認時間服務後重新開啟此頁。",
        )
        return True

    @staticmethod
    def _safe_update_end_date() -> date:
        """回傳台灣市場日期；未知時拒絕推算查詢區間。"""
        try:
            return taiwan_market_today()
        except Exception as exc:
            raise RuntimeError("無法取得台灣市場日期，未推算或啟動資料更新。") from exc

    @classmethod
    def _latest_expected_monthly_revenue_period(
        cls, *, current: date | None = None
    ) -> str:
        """依月初／月中公告節奏提示本次應抓的月營收期別。"""

        current = current if current is not None else cls._safe_update_end_date()
        return expected_latest_monthly_revenue_period(current)

    def _candidate_update_window(self, source: str) -> tuple[str, str]:
        """取得候選來源的增量窗口；沒有 checkpoint 時只抓近 30 日。"""

        end_date = self._safe_update_end_date()
        if source == "tdcc_shareholding":
            return end_date.isoformat(), end_date.isoformat()

        start_date = end_date - timedelta(days=30)
        try:
            source_status = self.update_service.check_decision_data_status().get(source, {})
            # 增量依隔離候選資料的日期計算；正式資料可能領先或落後，
            # 不得把正式日期當成候選已完成的 checkpoint。
            latest = self._parse_status_date(source_status.get("candidate_latest_date"))
            if latest is not None:
                start_date = latest.date() + timedelta(days=1)
        except Exception:
            # 狀態查詢失敗時仍以 bounded 近 30 日窗口執行，真正的 runner
            # 會保留失敗摘要；不猜測更久的歷史範圍。
            pass
        if start_date > end_date:
            start_date = end_date
        return start_date.isoformat(), end_date.isoformat()

    def _execute_phase3c_candidate_update(self, source: str) -> None:
        """確認後更新單一 Phase 3C 候選來源，不觸碰正式 SQLite。"""

        if self._reject_busy_write("Phase 3C 候選資料"):
            return
        update_method = getattr(
            self.update_service, "update_phase3c_candidate_range", None
        )
        if not callable(update_method):
            QMessageBox.warning(
                self,
                "候選更新不可用",
                "目前 UpdateService 沒有提供受控 Phase 3C 候選更新方法；未執行任何寫入。",
            )
            return

        source_token = {
            "institutional_flow": "institutional",
            "credit_transaction": "credit",
            "tdcc_shareholding": "tdcc",
        }.get(source)
        if source_token is None:
            return
        source_label = {
            "institutional_flow": "三大法人",
            "credit_transaction": "信用交易",
            "tdcc_shareholding": "集保股權",
        }[source]
        try:
            start_date, end_date = self._candidate_update_window(source)
        except RuntimeError as exc:
            message = f"{exc}未啟動{source_label}候選更新。"
            self._log(message)
            QMessageBox.warning(self, "台灣市場日期不可用", message)
            return
        try:
            decision_status = self.update_service.check_decision_data_status()
        except Exception as exc:
            # 確認視窗仍應能說明「未取得狀態」，不能因候選 DB 暫時不可讀
            # 讓按鈕 callback 把整個 Qt event loop 弄成未處理例外。
            self._log(f"{source_label}候選狀態讀取失敗，仍保留安全確認邊界：{exc}")
            decision_status = {}
        current_status = (
            decision_status.get(source, {})
            if isinstance(decision_status, dict)
            else {}
        )
        candidate_path = str(current_status.get("candidate_db_path") or "未設定")
        if candidate_path in {
            "未設定",
            "未設定 PHASE3C_CANDIDATE_DB_PATH",
        }:
            QMessageBox.warning(
                self,
                "候選更新不可用",
                "尚未設定 PHASE3C_CANDIDATE_DB_PATH；為避免猜測或寫入正式資料，"
                "本次未執行任何候選更新。",
            )
            return
        reply = QMessageBox.question(
            self,
            f"確認更新{source_label}候選",
            f"將抓取 {start_date} ~ {end_date} 的官方資料並寫入隔離 Candidate DB：\n"
            f"{candidate_path}\n\n"
            "此操作不會寫入正式 twstock.db，也不會接入評分、推薦或交易邏輯。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return

        button = getattr(self, f"{source}_update_btn", None)
        if button is not None:
            button.setEnabled(False)
            button.setText("更新中...")
        self._active_update_operation = f"{source_label}候選更新"
        self._active_update_start_date = start_date
        self._active_update_end_date = end_date
        self._reset_progress()
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_label.setVisible(True)
        self.progress_label.setText(f"正在更新{source_label}候選資料...")
        self._render_manual_update_summary(
            "running",
            message=f"正在更新{source_label}候選資料…",
            progress=0,
        )
        self.log_text.clear()
        self._log(
            f"開始{source_label}候選更新：{start_date} ~ {end_date}；"
            "只寫入隔離 Candidate DB"
        )

        def task(progress_callback=None, cancel_callback=None):
            return update_method(
                start_date=start_date,
                end_date=end_date,
                sources=(source_token,),
                include_latest_tdcc_snapshot=source_token == "tdcc",
                allow_online_calendar_probe=True,
                progress_callback=progress_callback,
                cancel_callback=cancel_callback,
            )

        worker = self._start_worker(
            ProgressTaskWorker(task),
            operation_kind="write",
        )
        worker.progress.connect(self._on_phase3c_candidate_progress)
        worker.finished.connect(
            lambda result, current_source=source: self._on_phase3c_candidate_finished(
                current_source, result
            )
        )
        worker.error.connect(
            lambda error_msg, current_source=source: self._on_phase3c_candidate_error(
                current_source, error_msg
            )
        )
        self._attach_worker_cleanup(worker)
        worker.start()

    def _on_phase3c_candidate_progress(self, message: str, percentage: int) -> None:
        displayed = self._set_progress(message, percentage)
        self.progress_label.setText(message)
        self._render_manual_update_summary(
            "running",
            message=message,
            progress=displayed,
        )
        if displayed % 10 == 0 or displayed == 100:
            self._log(f"[候選更新 {displayed}%] {message}")

    def _on_phase3c_candidate_finished(
        self,
        source: str,
        result: Dict[str, Any],
    ) -> None:
        self._invalidate_detail_cache()
        button = getattr(self, f"{source}_update_btn", None)
        if button is not None:
            button.setEnabled(True)
            button.setText(
                "抓取最新週候選" if source == "tdcc_shareholding" else "更新至最新候選"
            )
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        message = str(result.get("message") or "候選更新完成")
        cancelled = result.get("cancelled") is True
        self._render_manual_update_summary(
            "cancelled" if cancelled else "success" if result.get("success") is True else "failed",
            result=result,
        )
        self._log(message)
        # 後續日期取消或失敗時，先前完整交易仍可能已提交；重讀以呈現部分結果。
        self._check_source_detail(source, force=True)
        if result.get("success") is True:
            QMessageBox.information(self, "候選資料更新完成", message)
        elif cancelled:
            QMessageBox.warning(self, "候選更新已安全取消", message)
        else:
            QMessageBox.warning(self, "候選資料更新未完成", message)

    def _on_phase3c_candidate_error(self, source: str, error_msg: str) -> None:
        self._invalidate_detail_cache()
        button = getattr(self, f"{source}_update_btn", None)
        if button is not None:
            button.setEnabled(True)
            button.setText(
                "抓取最新週候選" if source == "tdcc_shareholding" else "更新至最新候選"
            )
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        self._render_manual_update_summary("error", message=error_msg)
        self._log(f"候選資料更新失敗：{error_msg}", error=True)
        QMessageBox.critical(self, "候選資料更新失敗", error_msg)

    def _execute_monthly_revenue_candidate_fetch(self) -> None:
        """抓取通常應可用月份的 MOPS snapshot 候選。"""

        if self._reject_busy_write("月營收候選快照"):
            return
        fetch_method = getattr(
            self.update_service,
            "fetch_mops_monthly_revenue_snapshot_candidate",
            None,
        )
        if not callable(fetch_method):
            QMessageBox.warning(
                self,
                "月營收候選抓取不可用",
                "目前 UpdateService 沒有提供受控 MOPS 候選抓取方法；未執行任何寫入。",
            )
            return

        try:
            fetch_market_date = self._safe_update_end_date()
            target_period = self._latest_expected_monthly_revenue_period(
                current=fetch_market_date
            )
        except RuntimeError as exc:
            QMessageBox.warning(
                self,
                "台灣市場日期不可用",
                f"{exc}月營收候選抓取未啟動。",
            )
            return
        fetch_date = fetch_market_date.isoformat()
        output_dir = Path(self.update_service.config.output_root) / "monthly_revenue_mops_snapshots"
        reply = QMessageBox.question(
            self,
            "確認抓取月營收候選",
            f"將向 MOPS 官方端點抓取 {target_period} 月營收（抓取日 {fetch_date}），"
            f"並把候選檔寫入：\n{output_dir}\n\n"
            "這只建立候選 snapshot／raw HTML，不會寫入正式 SQLite 或 availability mapping。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return

        self._set_monthly_revenue_buttons_enabled(False)
        self._active_update_operation = "月營收候選快照抓取"
        self._active_update_start_date = target_period
        self._active_update_end_date = target_period
        self._reset_progress()
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_label.setVisible(True)
        self.progress_label.setText(f"正在抓取 {target_period} 月營收候選...")
        self._render_manual_update_summary(
            "running",
            message=f"正在抓取 {target_period} 月營收候選…",
            progress=0,
        )
        self.log_text.clear()
        self._log(
            f"開始抓取 MOPS 月營收候選：{target_period}；"
            "只寫入候選 snapshot／raw HTML"
        )

        def task(progress_callback=None, cancel_callback=None):
            return fetch_method(
                start_period=target_period,
                end_period=target_period,
                markets=("twse", "tpex"),
                fetch_date=fetch_date,
                sleep_seconds=0.5,
                progress_callback=progress_callback,
                cancel_callback=cancel_callback,
            )

        worker = self._start_worker(
            ProgressTaskWorker(task),
            operation_kind="write",
        )
        worker.progress.connect(self._on_monthly_revenue_candidate_progress)
        worker.finished.connect(self._on_monthly_revenue_candidate_finished)
        worker.error.connect(self._on_monthly_revenue_candidate_error)
        self._attach_worker_cleanup(worker)
        worker.start()

    def _on_monthly_revenue_candidate_progress(
        self,
        message: str,
        percentage: int,
    ) -> None:
        displayed = self._set_progress(message, percentage)
        self.progress_label.setText(message)
        self._render_manual_update_summary(
            "running",
            message=message,
            progress=displayed,
        )
        if displayed % 10 == 0 or displayed == 100:
            self._log(f"[月營收候選 {displayed}%] {message}")

    def _on_monthly_revenue_candidate_finished(self, result: Dict[str, Any]) -> None:
        self._invalidate_detail_cache()
        self._set_monthly_revenue_buttons_enabled(True)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        message = str(result.get("message") or "月營收候選抓取完成")
        cancelled = result.get("cancelled") is True
        self._render_manual_update_summary(
            "cancelled" if cancelled else "success" if result.get("success") is True else "failed",
            result=result,
        )
        output_csv = str(result.get("output_csv") or "").strip()
        if output_csv:
            self.monthly_revenue_snapshot_input.setText(output_csv)
        for diagnostic in result.get("diagnostics") or []:
            if isinstance(diagnostic, dict):
                self._log(
                    f"{diagnostic.get('code', 'candidate.diagnostic')}: "
                    f"{diagnostic.get('message', '')}"
                )
        self._log(message)
        if result.get("success") is True:
            QMessageBox.information(self, "月營收候選抓取完成", message)
            self._check_source_detail("monthly_revenue", force=True)
        elif cancelled:
            QMessageBox.warning(self, "月營收候選已安全取消", message)
        else:
            QMessageBox.warning(self, "月營收候選抓取未完成", message)

    def _on_monthly_revenue_candidate_error(self, error_msg: str) -> None:
        self._invalidate_detail_cache()
        self._set_monthly_revenue_buttons_enabled(True)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        self._render_manual_update_summary("error", message=error_msg)
        self._log(f"月營收候選抓取失敗：{error_msg}", error=True)
        QMessageBox.critical(self, "月營收候選抓取失敗", error_msg)

    def _execute_monthly_revenue_backfill(self, apply: bool = False, *, current_only: bool = False):
        """Run MOPS monthly revenue dry-run or controlled SQLite apply."""
        if self._reject_busy_write("月營收處理"):
            return
        input_signature = self._monthly_revenue_input_signature()
        if apply and not current_only and input_signature != getattr(
            self, "_monthly_revenue_preview_signature", None
        ):
            QMessageBox.warning(
                self,
                "請先檢查候選",
                "正式歷史回填前，請先檢查目前選取的候選檔與可得日對照；"
                "檢查通過後若更換檔案，需重新檢查。",
            )
            return
        if apply:
            reply = QMessageBox.question(
                self,
                "確認更新現況研究資料" if current_only else "確認寫入月營收",
                ("重驗官方原件及金額單位、備份SQLite後，追加現況研究觀測。\n\n"
                 "以現在的觀測時間提供現況研究，不回填歷史公告時間或正式PIT資格。")
                if current_only else
                "確定要正式寫入 fundamental_monthly_revenues 嗎？\n\n"
                "系統會先建立 SQLite 備份，再用 MOPS snapshot 與正式 availability mapping 回填月營收。",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return

        snapshot_text = self.monthly_revenue_snapshot_input.text().strip()
        if not snapshot_text:
            selected_snapshot = self._default_monthly_revenue_snapshot_path()
            if selected_snapshot is None:
                QMessageBox.warning(
                    self,
                    "尚無月營收候選快照",
                    "請先按「抓取最新候選快照」。完成後系統會自動帶入候選 CSV，"
                    "不需要自行命名或指定輸出檔。",
                )
                return
            snapshot_text = str(selected_snapshot)
            self.monthly_revenue_snapshot_input.setText(snapshot_text)
        snapshot_path = Path(snapshot_text)
        if not snapshot_path.is_file() or snapshot_path.suffix.casefold() != ".csv":
            QMessageBox.warning(
                self,
                "月營收候選快照無效",
                "請選擇既有候選 CSV，或先抓取最新候選快照；資料夾不能當作候選檔。",
            )
            return
        availability_text = self.monthly_revenue_availability_input.text().strip()
        source_version = self.monthly_revenue_source_version_input.text().strip()

        self._set_monthly_revenue_buttons_enabled(False)
        self._reset_progress()
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        self.progress_label.setVisible(True)
        self.progress_label.setText("正在處理 MOPS 月營收...")
        self.log_text.clear()
        mode_text = "現況研究更新" if current_only else "正式寫入" if apply else "dry-run"
        self._log(f"開始 MOPS 月營收 {mode_text}")
        self._log(f"MOPS snapshot: {snapshot_text}")
        self._log(f"Availability mapping: {availability_text}")

        def task(cancel_callback=None):
            if cancel_callback is not None and cancel_callback():
                return {"success": False, "cancelled": True, "message": "月營收處理已在開始前取消"}
            kwargs = {
                "snapshot_file": Path(snapshot_text) if snapshot_text else None,
                "availability_file": Path(availability_text) if availability_text else None,
                "source_version": source_version or None,
                "cancel_callback": cancel_callback,
            }
            if current_only:
                result = self.update_service.materialize_current_monthly_revenue(
                    snapshot_file=kwargs['snapshot_file'], apply=apply, cancel_callback=cancel_callback,
                )
            elif apply:
                result = self.update_service.apply_mops_monthly_revenue_backfill(**kwargs)
            else:
                result = self.update_service.dry_run_mops_monthly_revenue_backfill(**kwargs)
            # SQLite 回填是完整交易；交易期間按取消只在提交後回報，不切斷寫入。
            if isinstance(result, dict):
                result.setdefault("cancelled", False)
                if cancel_callback is not None and cancel_callback():
                    result["cancel_requested_after_commit"] = True
            return result

        worker = self._start_worker(TaskWorker(task), operation_kind="write")
        worker.finished.connect(
            lambda result, apply_mode=apply, only=current_only, signature=input_signature:
            self._on_monthly_revenue_finished(
                result, apply_mode, current_only=only, input_signature=signature
            )
        )
        worker.error.connect(self._on_monthly_revenue_error)
        self._attach_worker_cleanup(worker)
        worker.start()

    def _on_monthly_revenue_finished(
        self,
        result: Dict[str, Any],
        apply: bool,
        *,
        current_only: bool = False,
        input_signature: tuple[str, ...] | None = None,
    ):
        self._invalidate_detail_cache()
        self._set_monthly_revenue_buttons_enabled(True)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)

        message = result.get("message", "月營收處理完成")
        diagnostic_blocks = self._monthly_revenue_diagnostic_display(result)
        for block in diagnostic_blocks:
            self._log(block.replace("\n", " | "))
        if diagnostic_blocks:
            message = f"{message}\n\n" + "\n\n".join(diagnostic_blocks)
        cancelled = result.get("cancelled") is True
        if not apply and not current_only and result.get("ready_for_apply") is True:
            current_signature = self._monthly_revenue_input_signature()
            if input_signature == current_signature:
                self._monthly_revenue_preview_signature = current_signature
                self.monthly_revenue_apply_btn.setEnabled(True)
                self.monthly_revenue_apply_btn.setToolTip(
                    f"檢查通過：{result.get('normalized_record_count', 0):,} 筆；"
                    "按下後仍會重新驗證並先備份資料庫。"
                )
        elif not apply and not current_only:
            self._invalidate_monthly_revenue_preview()
        elif apply and not current_only:
            self._invalidate_monthly_revenue_preview()
        if result.get("cancel_requested_after_commit") is True:
            message = f"{message}（取消要求於交易提交後收到，完整交易已保留）"
        self._log(message)
        self._log(f"raw rows: {result.get('raw_row_count', 0):,}")
        self._log(f"normalized records: {result.get('normalized_record_count', result.get('inserted_count', 0)):,}")
        self._log(f"diagnostics: {result.get('diagnostic_count', 0):,}")
        backup_file = result.get("backup_file")
        if backup_file:
            self._log(f"SQLite backup: {backup_file}")

        if cancelled:
            self._render_manual_update_summary("cancelled", message=message, result=result)
            QMessageBox.warning(self, "月營收處理已安全取消", message)
        elif result.get("success", False):
            self._render_manual_update_summary("success", message=message, result=result)
            QMessageBox.information(self, "月營收處理完成", message)
            if apply:
                self._check_source_detail("monthly_revenue", force=True)
        else:
            self._render_manual_update_summary("failed", message=message, result=result)
            QMessageBox.warning(self, "月營收處理失敗", message)

    @staticmethod
    def _monthly_revenue_diagnostic_display(result: Any) -> List[str]:
        """將月營收 dry-run 診斷轉成可操作的繁中說明，不改變服務判定。"""
        if not isinstance(result, dict):
            return []
        diagnostics = result.get("diagnostics")
        if not isinstance(diagnostics, (list, tuple)):
            return []

        blocks: List[str] = []
        display_limit = 5
        for raw_diagnostic in diagnostics[:display_limit]:
            if not isinstance(raw_diagnostic, dict):
                blocks.append(
                    "診斷格式：無法辨識的診斷資料。\n"
                    "說明：目前無法安全判讀這筆診斷，也不代表檢查通過。\n"
                    "下一步：保留失敗狀態，查看原始 dry-run 結果並交維護者確認。"
                )
                continue

            raw_code = raw_diagnostic.get("code")
            code = raw_code.strip() if isinstance(raw_code, str) and raw_code.strip() else "（診斷代碼缺失）"
            raw_message = raw_diagnostic.get("message")
            detail = raw_message.strip() if isinstance(raw_message, str) and raw_message.strip() else "（沒有文字訊息）"
            if len(detail) > 800:
                detail = f"{detail[:800]}…（訊息已截斷，完整內容請查看原始結果）"

            explanation = "目前介面沒有這個診斷代碼的已知解讀；不會推定資料可用。"
            next_action = "保留檢查失敗，核對原始診斷後再處理；不要以此結果執行正式回填。"
            if code == "fundamental_availability.snapshot_mapping_incomplete":
                explanation = "候選月營收列缺少正式治理的可得日 mapping，因此無法確認何時可供使用。"
                next_action = (
                    "補齊並核准對應期間的正式可得日 mapping，再重新執行 dry-run。"
                    "不得以抓取日代替可得日；mapping 未完整前不可正式回填。"
                )
            elif code == "monthly_revenue.dry_run_error":
                lowered_detail = detail.casefold()
                if "snapshot 不存在" in lowered_detail or "snapshot file not found" in lowered_detail:
                    explanation = "指定的月營收候選快照檔不存在。"
                    next_action = (
                        "先使用「抓取最新候選快照」建立候選檔，再重新執行 dry-run；"
                        "抓取只建立候選，不會替代正式可得日 mapping。"
                    )

            blocks.append(
                f"診斷代碼：{code}\n"
                f"原始訊息：{detail}\n"
                f"說明：{explanation}\n"
                f"下一步：{next_action}"
            )

        omitted = len(diagnostics) - len(blocks)
        if omitted > 0:
            blocks.append(
                f"另有 {omitted} 筆診斷未在視窗中展開；請查看原始 dry-run 結果。"
            )
        return blocks

    def _on_monthly_revenue_error(self, error_msg: str):
        self._invalidate_detail_cache()
        self._set_monthly_revenue_buttons_enabled(True)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        self._log(f"錯誤：{error_msg}", error=True)
        QMessageBox.critical(self, "月營收處理失敗", error_msg)

    def _configure_date_edit(self, date_edit: QDateEdit):
        date_edit.setCalendarPopup(False)
        date_edit.setDisplayFormat("yyyy-MM-dd")
        date_edit.setMinimumWidth(132)
        date_edit.setMaximumWidth(150)

    def _create_calendar_button(self, date_edit: QDateEdit) -> QPushButton:
        button = QPushButton("日曆")
        button.setProperty("variant", "ghost")
        button.setToolTip("開啟日曆選擇日期")
        button.clicked.connect(lambda _checked=False, edit=date_edit, anchor=button: self._show_calendar_popup(edit, anchor))
        return button

    def _show_calendar_popup(self, date_edit: QDateEdit, anchor: QPushButton):
        popup = QFrame(None, Qt.Popup | Qt.FramelessWindowHint)
        popup.setFrameShape(QFrame.StyledPanel)
        popup_layout = QVBoxLayout(popup)
        popup_layout.setContentsMargins(4, 4, 4, 4)
        calendar = QCalendarWidget(popup)
        selected_date = date_edit.date()
        calendar.setGridVisible(True)
        calendar.setMinimumSize(340, 280)
        calendar.setCurrentPage(selected_date.year(), selected_date.month())
        calendar.setSelectedDate(selected_date)
        calendar.setStyleSheet(f"""
            QCalendarWidget QToolButton {{
                min-width: 44px;
                min-height: 24px;
                padding: 2px 6px;
                background: {MIDNIGHT_ANALYST.surface_2};
                color: {MIDNIGHT_ANALYST.text_primary};
                border: 1px solid {MIDNIGHT_ANALYST.border};
            }}
            QCalendarWidget QAbstractItemView {{
                font-size: 12px;
                min-width: 300px;
                min-height: 210px;
                background: {MIDNIGHT_ANALYST.surface_1};
                color: {MIDNIGHT_ANALYST.text_primary};
                selection-background-color: {MIDNIGHT_ANALYST.table_selected};
                selection-color: {MIDNIGHT_ANALYST.text_primary};
            }}
        """)
        calendar.clicked.connect(lambda selected, edit=date_edit, frame=popup: self._apply_calendar_date(edit, selected, frame))
        popup_layout.addWidget(calendar)
        screen = anchor.screen()
        popup.setScreen(screen)
        popup.adjustSize()
        self._calendar_popup = popup
        popup.show()
        area = screen.availableGeometry()
        origin = anchor.mapToGlobal(anchor.rect().bottomLeft())
        below = origin.y() + 1
        above = below - anchor.height() - popup.height()
        preferred_y = below if below + popup.height() <= area.bottom() + 1 else above
        max_x = area.right() + 1 - popup.width()
        max_y = area.bottom() + 1 - popup.height()
        popup.move(max(area.left(), min(origin.x(), max_x)), max(area.top(), min(preferred_y, max_y)))

    def _apply_calendar_date(self, date_edit: QDateEdit, selected_date: QDate, popup: QFrame):
        date_edit.setDate(selected_date)
        popup.close()

    def _set_shared_end_date_today(self, source_name: str):
        end_date_widget = getattr(self, f"{source_name}_end_date", None)
        if end_date_widget:
            try:
                market_date = self._safe_update_end_date()
            except RuntimeError as exc:
                QMessageBox.warning(self, "台灣市場日期不可用", str(exc))
                return
            end_date_widget.setEnabled(True)
            end_date_widget.setDate(
                QDate(market_date.year, market_date.month, market_date.day)
            )
            self._sync_dates(source_name)

    def _refresh_date_range_preview(self) -> None:
        """重新整理全部資料分頁的工作日更新區間預覽。"""
        preview = getattr(self, "all_date_range_preview_label", None)
        if preview is None or not hasattr(self, "end_date") or not hasattr(self, "lookback_days"):
            return
        try:
            start_date, end_date = self._get_selected_date_range()
            lookback_days = int(self.lookback_days.value())
            preview.setText(f"選定更新範圍：{start_date} ～ {end_date}（最近 {lookback_days} 個工作日）")
        except Exception:
            preview.setText("")

    def _sync_dates(self, source_name: str):
        """同步不同分頁的日期範圍元件"""
        try:
            end_date_widget = getattr(self, f"{source_name}_end_date", None)
            lookback_widget = getattr(self, f"{source_name}_lookback", None)

            if not end_date_widget or not lookback_widget:
                return

            target_date = end_date_widget.date()
            target_days = lookback_widget.value()

            # 同步全域變數 (供底層業務代碼使用)
            if self.end_date is not end_date_widget:
                self.end_date.blockSignals(True)
                self.end_date.setDate(target_date)
                self.end_date.blockSignals(False)
            if self.lookback_days is not lookback_widget:
                self.lookback_days.blockSignals(True)
                self.lookback_days.setValue(target_days)
                self.lookback_days.blockSignals(False)

            # 同步其他分頁（包含「全部資料」）的元件
            for name in ["all", "daily", "market", "industry", "broker_branch"]:
                if name == source_name:
                    continue

                other_date = getattr(self, f"{name}_end_date", None)
                other_days = getattr(self, f"{name}_lookback", None)

                if other_date:
                    other_date.blockSignals(True)
                    other_date.setDate(target_date)
                    other_date.blockSignals(False)

                if other_days:
                    other_days.blockSignals(True)
                    other_days.setValue(target_days)
                    other_days.blockSignals(False)
            self._refresh_date_range_preview()
        except Exception as exc:
            self._log(f"日期範圍同步失敗（{source_name}）：{exc}")

    def _dispatch_update(self, key: str):
        """代理各分頁的開始下載更新，並設定對應的 Radio 按鈕與日期"""
        radio_map = {
            "daily": self.daily_radio,
            "market": self.market_radio,
            "industry": self.industry_radio,
            "broker_branch": self.broker_branch_radio
        }
        radio_btn = radio_map.get(key)
        if radio_btn:
            radio_btn.setChecked(True)

        end_date_widget = getattr(self, f"{key}_end_date", None)
        lookback_widget = getattr(self, f"{key}_lookback", None)
        if end_date_widget and lookback_widget:
            self.end_date.setDate(end_date_widget.date())
            self.lookback_days.setValue(lookback_widget.value())

        self._execute_update()

    def _on_nav_changed(self, row: int):
        """切換工作台頁面並同步單項更新類型"""
        if row < 0:
            return
        self.content_stack.setCurrentIndex(row)
        key, label = self._nav_items[row]
        if hasattr(self, "footer_scope_label"):
            if key in {"institutional_flow", "credit_transaction", "tdcc_shareholding"}:
                scope_text = f"目前作用域：【候選與研究】{label}（僅寫入隔離 Candidate DB，不影響正式評分／決策表）"
                scope_tone = "warning"
            elif key in {"scheduler_status", "db_inspector"}:
                scope_text = f"目前作用域：【唯讀檢視】{label}（僅供唯讀核對，不會寫入資料或觸發排程）"
                scope_tone = "info"
            else:
                scope_text = f"目前作用域：【正式資料】{label}（維護正式 CSV 與 SQLite；不修改候選研究或歷史快照）"
                scope_tone = "info"
            self.footer_scope_label.setText(scope_text)
            _set_update_status_tone(self.footer_scope_label, scope_tone)

        show_footer = key != "db_inspector"
        if hasattr(self, "sqlite_sync_status_label"):
            self.sqlite_sync_status_label.setVisible(show_footer)
        if hasattr(self, "log_toggle"):
            self.log_toggle.setVisible(show_footer)
            self._set_log_expanded(self.log_toggle.isChecked())

        if key == "daily":
            self.daily_radio.setChecked(True)
        elif key == "market":
            self.market_radio.setChecked(True)
        elif key == "industry":
            self.industry_radio.setChecked(True)
        elif key == "broker_branch":
            self.broker_branch_radio.setChecked(True)
        elif key in {"institutional_flow", "credit_transaction", "tdcc_shareholding", "scheduler_status"}:
            pass
        elif key == "db_inspector":
            inspector_widget = self.content_stack.widget(row)
            if hasattr(inspector_widget, "refresh_tables"):
                inspector_widget.refresh_tables()
            return

        if key != "all" and key not in self._loaded_detail_sources:
            self._check_source_detail(key)

    def _check_data_status(self):
        """檢查數據狀態（防止重複點擊重入）"""
        if self._status_check_worker is not None:
            is_running = getattr(self._status_check_worker, "isRunning", None)
            if callable(is_running) and is_running():
                return
        try:
            self.check_status_btn.setEnabled(False)
            self.check_status_btn.setText("檢查中...")

            # 在背景執行
            def check_task():
                return self._get_overview_status()

            worker = self._start_worker(TaskWorker(check_task))
            self._status_check_worker = worker
            worker.finished.connect(self._on_status_checked)
            worker.error.connect(self._on_status_error)
            if hasattr(worker, "cancelled"):
                worker.cancelled.connect(
                    lambda: self._on_status_error("狀態檢查已取消")
                )
            self._attach_worker_cleanup(worker)
            worker.start()

        except Exception as e:
            self._status_check_worker = None
            QMessageBox.critical(self, "錯誤", f"檢查數據狀態失敗：\n{str(e)}")
            self.check_status_btn.setEnabled(True)
            self.check_status_btn.setText("檢查數據狀態")

    def _check_daily_prices_ohlc_completeness(self) -> None:
        """只由明確按鈕點擊啟動全表唯讀 OHLC 欄位檢查。"""
        if self._daily_ohlc_worker is not None:
            is_running = getattr(self._daily_ohlc_worker, "isRunning", None)
            if callable(is_running) and is_running():
                return

        self.check_daily_ohlc_btn.setEnabled(False)
        self.check_daily_ohlc_btn.setText("檢查中…")
        daily_btn = getattr(self, "daily_tab_check_ohlc_btn", None)
        if daily_btn is not None:
            daily_btn.setEnabled(False)
            daily_btn.setText("檢查中…")

        running_text = (
            "狀態：全庫檢查執行中；尚未取得結果。\n"
            f"{_DAILY_OHLC_SCOPE_LIMITATION}"
        )
        self.daily_ohlc_check_status_label.setText(running_text)
        _set_update_status_tone(self.daily_ohlc_check_status_label, "info")
        daily_lbl = getattr(self, "daily_tab_ohlc_status_label", None)
        if daily_lbl is not None:
            daily_lbl.setText(running_text)
            _set_update_status_tone(daily_lbl, "info")

        if not self._has_active_write_worker() and not self.has_running_background_process():
            self._active_update_operation = "全庫 OHLC 檢查"
            self._active_update_start_date = ""
            self._active_update_end_date = ""
            self._render_manual_update_summary(
                "running",
                message="正在執行全庫 daily_prices OHLC 欄位檢查…",
            )
        self._log("開始執行全庫 daily_prices OHLC 欄位檢查")

        check_method = getattr(
            self.update_service, "check_daily_prices_ohlc_completeness", None
        )
        if not callable(check_method):
            self._render_daily_ohlc_check_unknown(
                "更新服務未提供 check_daily_prices_ohlc_completeness 方法。",
                checked_at=datetime.now().astimezone().isoformat(timespec="seconds"),
            )
            self._finish_daily_ohlc_check()
            return

        try:
            worker = self._start_worker(
                TaskWorker(lambda: check_method()), operation_kind="read"
            )
            self._daily_ohlc_worker = worker
            worker.finished.connect(self._on_daily_ohlc_check_finished)
            worker.error.connect(self._on_daily_ohlc_check_error)
            if hasattr(worker, "cancelled"):
                worker.cancelled.connect(
                    lambda: self._on_daily_ohlc_check_error("檢查已取消。")
                )
            worker.start()
        except Exception as exc:
            self._on_daily_ohlc_check_error(
                f"無法啟動全庫 OHLC 檢查：{type(exc).__name__}。"
            )

    def _finish_daily_ohlc_check(self) -> None:
        self._daily_ohlc_worker = None
        self.check_daily_ohlc_btn.setEnabled(True)
        self.check_daily_ohlc_btn.setText("全庫 OHLC 檢查")
        daily_btn = getattr(self, "daily_tab_check_ohlc_btn", None)
        if daily_btn is not None:
            daily_btn.setEnabled(True)
            daily_btn.setText("全庫 OHLC 檢查")

    def _render_daily_ohlc_check_unknown(
        self, reason: str, *, checked_at: str = "未知（未提供）"
    ) -> None:
        unknown_text = (
            "狀態：未知\n"
            f"檢查時間：{checked_at}\n"
            "範圍：SQLite daily_prices 全表既有列（列數未知）\n"
            f"原因：{reason}\n"
            f"{_DAILY_OHLC_SCOPE_LIMITATION}"
        )
        self.daily_ohlc_check_status_label.setText(unknown_text)
        _set_update_status_tone(self.daily_ohlc_check_status_label, "warning")
        daily_lbl = getattr(self, "daily_tab_ohlc_status_label", None)
        if daily_lbl is not None:
            daily_lbl.setText(unknown_text)
            _set_update_status_tone(daily_lbl, "warning")
        if getattr(self, "_active_update_operation", "") == "全庫 OHLC 檢查":
            self._render_manual_update_summary("failed", message=f"未知（{reason}）")
        self._log(f"全庫 OHLC 檢查未知：{reason}")

    @staticmethod
    def _daily_ohlc_count(value: Any) -> int | None:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return None
        return value

    def _format_daily_ohlc_check_result(
        self, result: Any
    ) -> tuple[str | None, str, str, str]:
        """驗證服務彙總契約，未知結果不產生任何數字摘要。"""
        checked_at = "未知（服務未回傳）"
        optional_details: list[str] = []

        def unknown(reason: str) -> tuple[str | None, str, str, str]:
            if optional_details:
                reason = "\n".join((reason, *optional_details))
            return None, "warning", checked_at, reason

        if not isinstance(result, Mapping):
            return unknown("結果不是可辨識的 Mapping；未顯示任何計數。")

        checked_at_value = result.get("checked_at")
        checked_at = (
            str(checked_at_value).strip()
            if checked_at_value is not None and str(checked_at_value).strip()
            else "未知（服務未回傳）"
        )
        read_mode = str(result.get("read_mode") or "").strip()
        if read_mode:
            optional_details.append(f"讀取模式：{read_mode}")
        warnings = result.get("warnings")
        if isinstance(warnings, str):
            warning_values = (warnings,)
        elif isinstance(warnings, (list, tuple)):
            warning_values = warnings
        else:
            warning_values = ()
        optional_details.extend(
            f"檢查提醒：{warning.strip()}"
            for warning in warning_values
            if isinstance(warning, str) and warning.strip()
        )
        scope = result.get("scope")
        basis = result.get("basis")
        if scope != "all_existing_rows_in_sqlite_daily_prices":
            return unknown("服務回傳的全表範圍識別不符；未顯示任何計數。")
        if basis != "non_null_presence_only" or result.get("read_only") is not True:
            return unknown("服務未確認唯讀及非 NULL 存在度口徑；未顯示任何計數。")

        status = str(result.get("status") or "unknown").strip().lower()
        reason = str(result.get("reason") or "服務未提供原因。")
        if status == "unknown":
            return unknown(reason)

        required_counts = (
            ("total_records", "total_records"),
            ("complete_records", "complete_records"),
            ("partial_records", "partial_records"),
            ("all_ohlc_null_records", "all_ohlc_null_records"),
        )
        counts: dict[str, int] = {}
        for key, output_key in required_counts:
            parsed = self._daily_ohlc_count(result.get(key))
            if parsed is None:
                return unknown(f"服務回傳 {key} 缺失或無效；未顯示任何計數。")
            counts[output_key] = parsed

        missing_payload = result.get("missing_field_counts")
        if not isinstance(missing_payload, Mapping):
            return unknown("服務未回傳四個 OHLC 欄位缺值數；未顯示任何計數。")
        missing_counts: dict[str, int] = {}
        for field in ("open", "high", "low", "close"):
            parsed = self._daily_ohlc_count(missing_payload.get(field))
            if parsed is None:
                return unknown(f"服務回傳 {field} 缺值數缺失或無效；未顯示任何計數。")
            missing_counts[field] = parsed

        total = counts["total_records"]
        complete = counts["complete_records"]
        partial = counts["partial_records"]
        all_null = counts["all_ohlc_null_records"]
        if (
            complete + partial + all_null != total
            or any(value > total for value in missing_counts.values())
        ):
            return unknown("服務回傳的列數或欄位缺值數不一致；未顯示任何計數。")

        if status == "empty":
            if total != 0 or complete != 0 or partial != 0 or all_null != 0:
                return unknown("服務回報 empty，但列數並非 0；未顯示任何計數。")
            if any(missing_counts.values()):
                return unknown("服務回報 empty，但欄位缺值數並非 0；未顯示任何計數。")
            state_text = "daily_prices 是空表。"
            tone = "info"
        elif status == "complete":
            if total == 0 or complete != total or partial != 0 or all_null != 0:
                return unknown("服務回報 complete，但列數分類不一致；未顯示任何計數。")
            if any(missing_counts.values()):
                return unknown("服務回報 complete，但欄位缺值數不為 0；未顯示任何計數。")
            state_text = "所有既有列的 OHLC 欄位皆非 NULL。"
            tone = "info"
        elif status == "partial":
            if (
                total == 0
                or complete == total
                or partial == 0
                or all_null == total
            ):
                return unknown("服務回報 partial，但列數分類不一致；未顯示任何計數。")
            if not any(missing_counts.values()):
                return unknown("服務回報 partial，但欄位缺值數皆為 0；未顯示任何計數。")
            state_text = "存在 OHLC 欄位不完整的既有列。"
            tone = "warning"
        elif status == "all_null":
            if total == 0 or complete != 0 or partial != 0 or all_null != total:
                return unknown("服務回報 all_null，但列數分類不一致；未顯示任何計數。")
            if any(value != total for value in missing_counts.values()):
                return unknown("服務回報 all_null，但欄位缺值數不一致；未顯示任何計數。")
            state_text = "所有既有列的四個 OHLC 欄位皆為 NULL。"
            tone = "warning"
        else:
            return unknown(f"未支援的結果狀態 {status!r}；未顯示任何計數。")

        rows_text = (
            f"完整／部分／全空列：{complete}／{partial}／{all_null}"
            if total > 0
            else "完整／部分／全空列：0／0／0（分母 0，不計算完整率）"
        )
        missing_text = "｜".join(
            f"{label}缺值 {missing_counts[field]}"
            for field, label in (
                ("open", "開盤"),
                ("high", "最高"),
                ("low", "最低"),
                ("close", "收盤"),
            )
        )
        return (
            "\n".join(
                (
                    f"狀態：{state_text}",
                    f"檢查時間：{checked_at}",
                    f"範圍：SQLite daily_prices 全表既有列；列數：{total}",
                    rows_text,
                    f"OHLC 欄位缺值數：{missing_text}",
                    *optional_details,
                    _DAILY_OHLC_SCOPE_LIMITATION,
                )
            ),
            tone,
            checked_at,
            "",
        )

    def _on_daily_ohlc_check_finished(self, result: Any) -> None:
        text, tone, checked_at, reason = self._format_daily_ohlc_check_result(result)
        if text is None:
            self._render_daily_ohlc_check_unknown(
                reason,
                checked_at=checked_at,
            )
        else:
            self.daily_ohlc_check_status_label.setText(text)
            _set_update_status_tone(self.daily_ohlc_check_status_label, tone)
            daily_lbl = getattr(self, "daily_tab_ohlc_status_label", None)
            if daily_lbl is not None:
                daily_lbl.setText(text)
                _set_update_status_tone(daily_lbl, tone)
            first_line = text.splitlines()[0].strip() if text else "完成"
            summary_status = (
                "success"
                if tone == "success"
                else ("failed" if tone == "error" else "partial")
            )
            if getattr(self, "_active_update_operation", "") == "全庫 OHLC 檢查":
                self._render_manual_update_summary(
                    summary_status,
                    message=f"{first_line}（詳見分頁與技術狀態列）",
                )
            self._log(f"全庫 OHLC 檢查完成：{first_line}")
        self._finish_daily_ohlc_check()

    def _on_daily_ohlc_check_error(self, error_msg: str) -> None:
        self._render_daily_ohlc_check_unknown(
            str(error_msg).strip() or "檢查失敗；服務未提供錯誤原因。",
            checked_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        )
        self._finish_daily_ohlc_check()

    def _get_overview_status(self) -> Dict[str, Any]:
        """取得全部資料頁使用的輕量狀態"""
        if hasattr(self.update_service, "check_data_overview"):
            res = self.update_service.check_data_overview()
        else:
            res = self.update_service.check_data_status()

        # 呼叫 Service 層以維護架構邊界，不直連 SQLite
        if hasattr(self.update_service, "check_decision_data_status"):
            decision_status = self.update_service.check_decision_data_status()
            res.update(decision_status)
        else:
            # 測試或 Mock Service 時的向下相容預設值
            if 'institutional_flow' not in res:
                res['institutional_flow'] = {'total_records': 0, 'latest_date': '無', 'status': 'MISSING'}
            if 'credit_transaction' not in res:
                res['credit_transaction'] = {'total_records': 0, 'latest_date': '無', 'status': 'MISSING'}
            if 'tdcc_shareholding' not in res:
                res['tdcc_shareholding'] = {'total_records': 0, 'latest_date': '無', 'status': 'MISSING'}
        res["data_update_timeline"] = self._get_data_update_timeline()
        res["program_readiness"] = self._get_program_readiness()
        p0_center, p0_error, p0_reference = self._load_p0_source_control_center()
        return compose_source_status_projection(
            res,
            p0_control_center=p0_center,
            p0_load_error=p0_error,
            p0_reference=p0_reference,
        )

    def _get_program_readiness(self) -> Dict[str, Any]:
        """優先讀指定報告；正式主程式未指定時做背景唯讀即時盤點。"""

        try:
            freshness_paths = tuple(
                path
                for path in (
                    self.data_update_status_path,
                    self.data_freshness_status_path,
                )
                if path is not None
            )
            if self.program_readiness_path is not None:
                return load_program_readiness(
                    self.program_readiness_path,
                    freshness_reference_paths=freshness_paths,
                )
            if not self.program_readiness_live_inspection:
                return load_program_readiness(None)

            from scripts.inspect_program_readiness import inspect_program_readiness

            config = self.update_service.config
            data_root = getattr(config, "data_root", None)
            output_root = getattr(config, "output_root", None)
            if data_root is None or output_root is None:
                return load_program_readiness(None)
            report = inspect_program_readiness(
                data_root=data_root,
                output_root=output_root,
                p0_audit_path=self.p0_source_audit_path,
                p0_license_evidence_path=self.p0_license_evidence_path,
                p0_decision_path=self.p0_source_decision_path,
                training_as_of=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            )
            return project_program_readiness(report)
        except Exception as exc:
            # loader 已將常見 malformed 狀態轉成 fail-closed payload；這層
            # 仍保留最後防線，避免一個狀態 artifact 讓資料頁整體消失。
            return {
                "schema_version": "program-readiness.v1",
                "status": "invalid",
                "path": str(self.program_readiness_path)
                if self.program_readiness_path is not None
                else None,
                "workstreams": {},
                "lane_order": list(PROGRAM_READINESS_LANE_ORDER),
                "boundary": {
                    "read_only": True,
                    "writes_allowed": False,
                    "broker_order_allowed": False,
                    "formal_oos_allowed": False,
                    "production_scheduler_allowed": False,
                    "historical_replay_backfill_allowed": False,
                },
                "diagnostics": [
                    f"program_readiness_loader_error:{type(exc).__name__}:{exc}"
                ],
                "read_only": True,
                "writes_allowed": False,
            }

    def _get_data_update_timeline(self) -> Dict[str, Any]:
        """只讀取明確設定的更新狀態 artifact；讀取失敗時回傳可見的 fail-closed 結果。"""
        try:
            return load_data_update_timeline(
                update_status_path=self.data_update_status_path,
                freshness_status_path=self.data_freshness_status_path,
                tpex_status_path=self.tpex_status_path,
                history_path=self.data_update_history_path,
            )
        except Exception as exc:
            # 狀態面板不能因 artifact 異常而讓整個資料頁消失，也不能退回
            # 上一次成功摘要；保留明確診斷供 UI／log 排錯。
            return {
                "schema_version": "data-update-timeline.v1",
                "status": "invalid",
                "source": "scheduled_data_update",
                "last_success_at": None,
                "last_attempt_at": None,
                "age_seconds": None,
                "steps": [],
                "step_count": 0,
                "failed_step_count": 0,
                "history": {
                    "status": "invalid",
                    "configured": self.data_update_history_path is not None,
                    "available": False,
                    "records": [],
                    "record_count": 0,
                    "diagnostics": ["history:not_loaded"],
                },
                "diagnostics": [f"timeline_loader_error:{type(exc).__name__}:{exc}"],
                "boundary": {
                    "read_only": True,
                    "writes_allowed": False,
                    "network_allowed": False,
                    "explicit_paths_only": True,
                },
            }

    @staticmethod
    def _format_timeline_age(value: Any) -> str:
        try:
            seconds = max(0, int(value))
        except (TypeError, ValueError):
            return "未知"
        days, remainder = divmod(seconds, 24 * 60 * 60)
        hours, remainder = divmod(remainder, 60 * 60)
        minutes, _ = divmod(remainder, 60)
        if days:
            return f"{days} 天 {hours} 小時"
        if hours:
            return f"{hours} 小時 {minutes} 分"
        return f"{minutes} 分鐘"

    @staticmethod
    def _timeline_status_text(value: Any) -> str:
        raw_status = str(value or "").strip().lower()
        known_text = {
            "current": "最新",
            "partial": "部分可用",
            "degraded": "freshness 異常",
            "stale": "已過期",
            "candidate_available": "候選可用",
            "waiting_for_external_input": "等待外部輸入",
            "waiting_for_formal_inputs": "等待 Formal 輸入",
            "action_required": "需處理",
            "official_no_data": "官方無資料",
            "no_data": "官方無資料",
            "no_data_skipped_dates": "官方無資料",
            "date_mismatch": "日期不符",
            "network_error": "網路失敗",
            "transport_error": "傳輸失敗",
            "registry_error": "登錄檔異常",
            "blocked_insufficient_storage": "磁碟空間不足",
            "not_computable": "尚不可計算",
            "not_computable_cost_ledger_missing": "尚不可計算（成本帳缺漏）",
            "pending_human_review": "待人工覆核",
            "summary": "已讀取摘要",
            "ready": "已讀取",
            "attention": "需處理",
            "guarded": "受控",
            "running": "執行中",
            "failed": "失敗",
            "missing": "缺漏",
            "empty": "尚未建立",
            "invalid": "格式異常",
            "not_configured": "未設定",
            "passed": "完成",
            "success": "完成",
            "succeeded": "完成",
            "done": "完成",
            "ok": "完成",
            "completed": "完成",
            "failure": "失敗",
            "error": "錯誤",
            "blocked": "阻擋",
            "unknown": "未知",
        }.get(raw_status)
        if known_text is not None:
            return known_text
        # Keep the timeline in sync with the shared formatter for valid tokens
        # introduced by scheduled workers, while still exposing an unknown raw
        # token instead of silently claiming success.
        return format_status_token(raw_status)

    @staticmethod
    def _timeline_status_color(value: Any) -> str:
        return {
            "current": f"{MIDNIGHT_ANALYST.success}",
            "partial": f"{MIDNIGHT_ANALYST.status_warning}",
            "degraded": f"{MIDNIGHT_ANALYST.status_warning}",
            "stale": f"{MIDNIGHT_ANALYST.status_warning}",
            "candidate_available": f"{MIDNIGHT_ANALYST.status_warning}",
            "waiting_for_external_input": f"{MIDNIGHT_ANALYST.status_warning}",
            "waiting_for_formal_inputs": f"{MIDNIGHT_ANALYST.status_warning}",
            "action_required": f"{MIDNIGHT_ANALYST.status_warning}",
            "official_no_data": f"{MIDNIGHT_ANALYST.status_warning}",
            "no_data": f"{MIDNIGHT_ANALYST.status_warning}",
            "no_data_skipped_dates": f"{MIDNIGHT_ANALYST.status_warning}",
            "date_mismatch": f"{MIDNIGHT_ANALYST.status_warning}",
            "not_computable": f"{MIDNIGHT_ANALYST.status_warning}",
            "not_computable_cost_ledger_missing": f"{MIDNIGHT_ANALYST.status_warning}",
            "pending_human_review": f"{MIDNIGHT_ANALYST.status_warning}",
            "summary": f"{MIDNIGHT_ANALYST.status_warning}",
            "ready": f"{MIDNIGHT_ANALYST.success}",
            "attention": f"{MIDNIGHT_ANALYST.status_warning}",
            "guarded": f"{MIDNIGHT_ANALYST.status_warning}",
            "running": f"{MIDNIGHT_ANALYST.info}",
            "in_progress": f"{MIDNIGHT_ANALYST.info}",
            "started": f"{MIDNIGHT_ANALYST.info}",
            "failed": f"{MIDNIGHT_ANALYST.danger}",
            "failure": f"{MIDNIGHT_ANALYST.danger}",
            "error": f"{MIDNIGHT_ANALYST.danger}",
            "network_error": f"{MIDNIGHT_ANALYST.danger}",
            "transport_error": f"{MIDNIGHT_ANALYST.danger}",
            "registry_error": f"{MIDNIGHT_ANALYST.danger}",
            "schema_mismatch": f"{MIDNIGHT_ANALYST.danger}",
            "blocked_provenance": f"{MIDNIGHT_ANALYST.danger}",
            "blocked_insufficient_storage": f"{MIDNIGHT_ANALYST.danger}",
            "blocked": f"{MIDNIGHT_ANALYST.danger}",
            "missing": f"{MIDNIGHT_ANALYST.danger}",
            "invalid": f"{MIDNIGHT_ANALYST.danger}",
            "not_configured": f"{MIDNIGHT_ANALYST.text_secondary}",
            "unknown": f"{MIDNIGHT_ANALYST.text_secondary}",
            "passed": f"{MIDNIGHT_ANALYST.success}",
            "success": f"{MIDNIGHT_ANALYST.success}",
            "succeeded": f"{MIDNIGHT_ANALYST.success}",
            "done": f"{MIDNIGHT_ANALYST.success}",
            "ok": f"{MIDNIGHT_ANALYST.success}",
            "completed": f"{MIDNIGHT_ANALYST.success}",
        }.get(str(value or "").strip().lower(), f"{MIDNIGHT_ANALYST.text_primary}")

    def _render_data_update_timeline(self, payload: Any) -> None:
        """把更新時間軸及步驟結果投影到看板，並清除本輪沒有的舊列。"""
        label = getattr(self, "data_update_timeline_summary_label", None)
        table = getattr(self, "data_update_timeline_table", None)
        if label is None or table is None:
            return
        value = payload if isinstance(payload, dict) else {}
        status = str(value.get("status") or "not_configured")
        status_text = self._timeline_status_text(status)
        lines = [f"狀態：{status_text}（{status}）"]
        last_success = str(value.get("last_success_at") or "").strip()
        last_attempt = str(value.get("last_attempt_at") or "").strip()
        if last_success:
            lines.append(f"最後成功完成：{last_success}")
        elif last_attempt:
            lines.append(f"最後嘗試：{last_attempt}（本輪未取得成功完成證據）")
        else:
            lines.append("最後成功完成：未提供")
        age = value.get("age_seconds")
        if isinstance(age, int):
            lines.append(f"距今：{self._format_timeline_age(age)}")
        target_date = str(value.get("target_date") or "").strip()
        if target_date:
            lines.append(f"目標資料日：{target_date}")
        run_id = str(value.get("run_id") or "").strip()
        if run_id:
            lines.append(f"Run：{run_id}")
        freshness = value.get("artifacts", {}).get("freshness") if isinstance(value.get("artifacts"), dict) else None
        if isinstance(freshness, dict):
            freshness_status = str(freshness.get("status") or "").strip()
            if freshness_status:
                freshness_age = freshness.get("age_seconds")
                freshness_suffix = (
                    f"（距今 {self._format_timeline_age(freshness_age)}）"
                    if isinstance(freshness_age, int)
                    else ""
                )
                lines.append(
                    f"Freshness 檢查：{self._timeline_status_text(freshness_status)}"
                    f"（{freshness_status}）{freshness_suffix}"
                )
            daily_latest = str(
                freshness.get("daily_prices_latest_date")
                or freshness.get("daily_price_latest_date_key")
                or ""
            ).strip()
            technical_latest = str(
                freshness.get("technical_indicators_latest_date") or ""
            ).strip()
            if daily_latest or technical_latest:
                lines.append(
                    "Freshness 最新日："
                    f"日價={daily_latest or '未提供'}；"
                    f"技術指標={technical_latest or '未提供'}"
                )
            quick_status = str(
                freshness.get("data_update_quick_status") or ""
            ).strip()
            if quick_status:
                quick_line = (
                    f"Freshness 對應快速更新：{self._timeline_status_text(quick_status)}"
                    f"（{quick_status}）"
                )
                quick_checked = str(
                    freshness.get("data_update_quick_checked_date") or ""
                ).strip()
                quick_expected = str(
                    freshness.get("data_update_quick_expected_date") or ""
                ).strip()
                if quick_checked or quick_expected:
                    quick_line += (
                        f"；檢查日={quick_checked or '未提供'}"
                        f"；預期日={quick_expected or '未提供'}"
                    )
                lines.append(quick_line)
            file_checks = []
            if "twse_daily_price_file_exists_for_latest_date" in freshness:
                file_checks.append(
                    "TWSE 日檔="
                    + (
                        "存在"
                        if freshness["twse_daily_price_file_exists_for_latest_date"]
                        else "缺漏"
                    )
                )
            if "tpex_daily_price_file_exists_for_latest_date" in freshness:
                file_checks.append(
                    "TPEx 日檔="
                    + (
                        "存在"
                        if freshness["tpex_daily_price_file_exists_for_latest_date"]
                        else "缺漏"
                    )
                )
            if file_checks:
                lines.append("Freshness 原始日檔：" + "；".join(file_checks))
        tpex = value.get("artifacts", {}).get("tpex") if isinstance(value.get("artifacts"), dict) else None
        if isinstance(tpex, dict) and tpex.get("available"):
            tpex_status = str(tpex.get("status") or "unknown")
            tpex_at = str(tpex.get("completed_at") or "").strip()
            tpex_suffix = f"（{tpex_at}）" if tpex_at else ""
            lines.append(
                f"TPEX 背景：{self._timeline_status_text(tpex_status)}"
                f"（{tpex_status}）{tpex_suffix}"
            )
        history = value.get("history")
        if isinstance(history, dict):
            history_status = str(history.get("status") or "unknown").strip()
            history_count = history.get("record_count")
            if history_status == "current" and isinstance(history_count, int):
                lines.append(f"執行歷史：{history_count} 筆 append-only")
            elif history_status == "missing":
                lines.append("執行歷史：缺漏（新版 runner 尚未產生；不回填舊 latest）")
            elif history_status == "empty":
                lines.append("執行歷史：尚未建立（等待下一次真實排程）")
            elif history_status == "invalid":
                lines.append("執行歷史：格式異常（請修復 JSONL）")
            elif history.get("configured"):
                lines.append(f"執行歷史：{self._timeline_status_text(history_status)}")
        diagnostics = [str(item) for item in value.get("diagnostics", []) if str(item).strip()]
        if diagnostics:
            lines.append("診斷：" + "；".join(diagnostics[:3]))
        lines.append("邊界：唯讀、明確路徑、不啟動網路或寫入")
        label.setText("\n".join(lines))
        label.setStyleSheet(
            f"color: {self._timeline_status_color(status)}; font-size: 11px;"
        )

        table.setRowCount(0)
        steps = value.get("steps") if isinstance(value.get("steps"), list) else []
        for raw_step in steps:
            if not isinstance(raw_step, dict):
                continue
            row_index = table.rowCount()
            table.insertRow(row_index)
            raw_status = str(raw_step.get("status") or "unknown").strip().lower()
            cells = (
                str(raw_step.get("name") or "未命名步驟"),
                f"{self._timeline_status_text(raw_status)}（{raw_status}）",
                str(raw_step.get("message") or ""),
            )
            for column_index, cell in enumerate(cells):
                item = QTableWidgetItem(cell)
                if column_index == 1:
                    item.setToolTip(
                        f"{self._timeline_status_text(raw_status)}（{raw_status}）"
                    )
                    item.setForeground(QColor(self._timeline_status_color(raw_status)))
                else:
                    item.setToolTip(cell)
                table.setItem(row_index, column_index, item)

        history_table = getattr(self, "data_update_timeline_history_table", None)
        if history_table is None:
            return
        history_table.setRowCount(0)
        history = value.get("history") if isinstance(value.get("history"), dict) else {}
        records = history.get("records") if isinstance(history.get("records"), list) else []
        for raw_record in reversed(records[-32:]):
            if not isinstance(raw_record, dict):
                continue
            row_index = history_table.rowCount()
            history_table.insertRow(row_index)
            completed_at = str(
                raw_record.get("completed_at")
                or raw_record.get("started_at")
                or raw_record.get("captured_at")
                or "未知"
            )
            start_date = str(raw_record.get("start_date") or "")
            end_date = str(raw_record.get("end_date") or "")
            period = f"{start_date} ~ {end_date}" if start_date or end_date else "未提供"
            raw_status = str(raw_record.get("status") or "unknown").strip().lower()
            cells = (
                completed_at,
                f"{self._timeline_status_text(raw_status)}（{raw_status}）",
                str(raw_record.get("run_id") or "未知"),
                period,
            )
            for column_index, cell in enumerate(cells):
                item = QTableWidgetItem(cell)
                if column_index == 1:
                    item.setToolTip(
                        f"{self._timeline_status_text(raw_status)}（{raw_status}）"
                    )
                    item.setForeground(QColor(self._timeline_status_color(raw_status)))
                else:
                    item.setToolTip(cell)
                history_table.setItem(row_index, column_index, item)

    def _render_program_readiness(self, payload: Any) -> None:
        """把整體 readiness 的 bounded lane 摘要投影到唯讀表格。"""

        label = getattr(self, "program_readiness_summary_label", None)
        table = getattr(self, "program_readiness_table", None)
        if label is None or table is None:
            return
        value = payload if isinstance(payload, dict) else {}
        status = str(value.get("status") or "unknown").strip().lower() or "unknown"
        label.setText(format_program_readiness_summary(value))
        label.setToolTip(f"整體狀態代碼：{status}")
        label.setTextFormat(Qt.PlainText)
        label.setStyleSheet(
            f"color: {self._timeline_status_color(status)}; font-size: 11px;"
        )

        table.setRowCount(0)
        workstreams = value.get("workstreams")
        if not isinstance(workstreams, dict):
            workstreams = {}
        raw_order = value.get("lane_order")
        lane_order = (
            [
                str(item).strip()
                for item in raw_order
                if str(item).strip() in PROGRAM_READINESS_LANE_ORDER
            ]
            if isinstance(raw_order, list)
            else list(PROGRAM_READINESS_LANE_ORDER)
        )
        lane_order = list(dict.fromkeys(lane_order)) or list(
            PROGRAM_READINESS_LANE_ORDER
        )
        for lane in lane_order:
            raw_lane = workstreams.get(lane)
            lane_supplied = isinstance(raw_lane, dict)
            raw_lane = raw_lane if lane_supplied else {}
            raw_status = (
                str(raw_lane.get("status") or "not_supplied").strip().lower()
                or "not_supplied"
            )
            blockers_raw = raw_lane.get("blockers")
            blockers = (
                [str(item).strip() for item in blockers_raw if str(item).strip()]
                if isinstance(blockers_raw, list)
                else []
            )
            next_actions_raw = raw_lane.get("next_actions")
            next_actions = (
                [str(item).strip() for item in next_actions_raw if str(item).strip()]
                if isinstance(next_actions_raw, list)
                else []
            )
            if not lane_supplied:
                blockers = [f"readiness_lane_not_supplied:{lane}"]
                next_actions = ["重新產生包含此 lane 的完整 readiness artifact。"]
            progress_text = (
                format_program_readiness_lane_progress(lane, raw_lane)
                if lane_supplied
                else ""
            )
            next_text = "；".join(next_actions) or "無"
            if not lane_supplied or raw_lane.get("external_input_required") is True:
                next_text = f"{next_text}（需補資料、實測或人工審查）"
            progress_cell = progress_text or "未提供可量化進度"
            cells = (
                PROGRAM_READINESS_LANE_LABELS.get(lane, lane),
                format_status_token(raw_status),
                progress_cell,
                format_program_readiness_blockers(blockers, include_raw=False),
                next_text,
            )
            row_index = table.rowCount()
            table.insertRow(row_index)
            for column_index, cell in enumerate(cells):
                item = QTableWidgetItem(cell)
                item.setToolTip(cell)
                if column_index == 1:
                    item.setForeground(QColor(self._timeline_status_color(raw_status)))
                    item.setToolTip(f"狀態代碼：{raw_status}")
                elif column_index == 3:
                    raw_blockers = "\n".join(blockers) or "無"
                    item.setToolTip(f"完整阻擋原因代碼（供追查）：\n{raw_blockers}")
                table.setItem(row_index, column_index, item)
        table.resizeRowsToContents()

    def _show_weekly_collection_details(self) -> None:
        """Open bounded weekly sidecar details and optional candidate review actions."""

        dialog = QDialog(self)
        dialog.setWindowTitle("週 Evidence 收集明細與覆核")
        dialog.setMinimumSize(760, 520)
        layout = QVBoxLayout(dialog)
        detail = QTextEdit(dialog)
        detail.setReadOnly(True)
        packet_for_export: dict[str, Any] | None = None
        artifact_manifest_path: Path | None = None

        def _build_fresh_weekly_packet() -> dict[str, Any]:
            if self.weekly_collection_sidecar_path is None:
                raise ValueError("weekly collection sidecar is not configured")
            arguments: dict[str, Any] = {"include_failed": False}
            if artifact_manifest_path is not None:
                arguments.update(
                    artifact_manifest_path=artifact_manifest_path,
                    authorized_receipt_root=self.weekly_receipt_root,
                    authorized_recommendation_source_root=self.weekly_receipt_root,
                )
            return build_weekly_approval_input(
                self.weekly_collection_sidecar_path,
                **arguments,
            )
        receipt_picker = QComboBox(dialog)
        receipt_picker.setEnabled(False)
        receipt_picker.addItem("沒有可核驗的官方收據")
        receipt_status = QTextEdit(dialog)
        receipt_status.setReadOnly(True)
        receipt_status.setMaximumHeight(180)
        if self.weekly_collection_sidecar_path is None:
            detail.setPlainText(
                "未設定 weekly collection sidecar 路徑。\n"
                "此明細不會自行搜尋其他位置。"
            )
        else:
            try:
                packet = build_weekly_approval_input(
                    self.weekly_collection_sidecar_path,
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
            if self.weekly_receipt_root is None:
                receipt_status.setPlainText("未設定授權的 output_root，拒絕開啟收據。")
                return
            try:
                verified = read_verified_official_receipt(
                    self.weekly_receipt_root,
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
        load_manifest_button.setEnabled(self.weekly_collection_sidecar_path is not None)

        def _load_runbook_manifest() -> None:
            nonlocal artifact_manifest_path, packet_for_export
            if self.weekly_receipt_root is None:
                manifest_status.setText("未設定授權的 output_root，拒絕載入 manifest。")
                return
            selected_path, _ = QFileDialog.getOpenFileName(
                dialog,
                "選擇 Runbook 附件 manifest",
                str(self.weekly_receipt_root),
                "JSON manifest (*.json)",
            )
            if not selected_path:
                return
            artifact_manifest_path = Path(selected_path).expanduser().resolve(strict=False)
            try:
                packet = build_weekly_approval_input(
                    self.weekly_collection_sidecar_path,
                    include_failed=False,
                    artifact_manifest_path=artifact_manifest_path,
                    authorized_receipt_root=self.weekly_receipt_root,
                    authorized_recommendation_source_root=self.weekly_receipt_root,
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
            self.weekly_collection_sidecar_path is not None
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
            if self.weekly_collection_sidecar_path is None:
                return
            try:
                fresh_packet = _build_fresh_weekly_packet()
            except Exception as exc:
                QMessageBox.warning(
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
                QMessageBox.warning(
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
            selected_path, _ = QFileDialog.getSaveFileName(
                review_dialog,
                "選擇新的週 Evidence 覆核決定檔",
                f"evidence-weekly-review-{safe_id}.json",
                "JSON decision (*.json)",
                options=QFileDialog.Option.DontConfirmOverwrite,
            )
            if not selected_path:
                return
            try:
                output_path = write_weekly_review_decision_artifact(
                    fresh_packet,
                    self.weekly_collection_sidecar_path,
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
                        self.weekly_receipt_root
                        if artifact_manifest_path is not None
                        else None
                    ),
                    authorized_recommendation_source_root=(
                        self.weekly_receipt_root
                        if artifact_manifest_path is not None
                        else None
                    ),
                )
            except Exception as exc:
                QMessageBox.warning(
                    review_dialog,
                    "覆核決定未保存",
                    f"{type(exc).__name__}: {exc}",
                )
                return
            QMessageBox.information(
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
            self.weekly_collection_sidecar_path is not None
            and bool(packet_for_export and packet_for_export.get("records"))
        )

        def _export_review_packet() -> None:
            if self.weekly_collection_sidecar_path is None:
                return
            selected_path, _ = QFileDialog.getSaveFileName(
                dialog,
                "選擇新的週 Evidence 覆核候選檔案",
                "evidence-weekly-approval-input.json",
                "JSON packet (*.json)",
                options=QFileDialog.Option.DontConfirmOverwrite,
            )
            if not selected_path:
                return
            try:
                fresh_packet = _build_fresh_weekly_packet()
                if not fresh_packet.get("records"):
                    QMessageBox.warning(
                        dialog,
                        "候選已更新",
                        "重新讀取 sidecar 後已沒有待審候選；請重新開啟明細。",
                    )
                    return
                output_path = write_weekly_approval_input_packet(
                    fresh_packet,
                    selected_path,
                    sidecar_path=self.weekly_collection_sidecar_path,
                )
            except Exception as exc:
                QMessageBox.warning(
                    dialog,
                    "覆核候選未匯出",
                    f"{type(exc).__name__}: {exc}",
                )
                return
            QMessageBox.information(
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

    def _load_p0_source_control_center(
        self,
    ) -> tuple[P0SourceControlCenterDTO | None, str | None, str]:
        """只讀取明確指定的 P0 artifact；任何錯誤均回傳 fail-closed 投影。"""
        audit = None
        license_evidence = None
        decisions = ()
        references: list[str] = []
        try:
            if self.p0_source_audit_path is not None:
                references.append(str(self.p0_source_audit_path))
                if not self.p0_source_audit_path.is_file():
                    raise FileNotFoundError(
                        f"P0 稽核 artifact 不存在：{self.p0_source_audit_path}"
                    )
                parsed_audit = json.loads(self.p0_source_audit_path.read_text(encoding="utf-8"))
                if not isinstance(parsed_audit, dict):
                    raise TypeError("P0 稽核 artifact 根節點必須是 object")
                audit = parsed_audit
            if self.p0_license_evidence_path is not None:
                references.append(str(self.p0_license_evidence_path))
                if not self.p0_license_evidence_path.is_file():
                    raise FileNotFoundError(
                        f"P0 license 候選證據 artifact 不存在：{self.p0_license_evidence_path}"
                    )
                parsed_license = json.loads(
                    self.p0_license_evidence_path.read_text(encoding="utf-8")
                )
                if not isinstance(parsed_license, dict):
                    raise TypeError("P0 license 候選證據 artifact 根節點必須是 object")
                license_evidence = parsed_license
            if self.p0_source_decision_path is not None:
                references.append(str(self.p0_source_decision_path))
                if not self.p0_source_decision_path.is_file():
                    raise FileNotFoundError(
                        f"P0 owner decision artifact 不存在：{self.p0_source_decision_path}"
                    )
                parsed_decisions = json.loads(
                    self.p0_source_decision_path.read_text(encoding="utf-8")
                )
                decisions = parse_source_acceptance_decisions(parsed_decisions)
            center = self._p0_control_center_service.build(
                candidate_audit=audit,
                license_evidence=license_evidence,
                decisions=decisions,
            )
            reference = ", ".join(references) if references else "未設定（contract-only default）"
            return center, None, reference
        except Exception as exc:
            # 仍保留 13 項 contract rows，讓 UI 明確顯示「artifact 讀取失敗」；
            # 不能在讀取失敗時退回成看似正常的 research shadow。
            try:
                center = self._p0_control_center_service.build()
            except Exception:
                center = None
            reference = ", ".join(references) if references else "未設定"
            return center, f"{type(exc).__name__}: {exc}", reference

    @staticmethod
    def _p0_status_color(status: str) -> str:
        return {
            "research_shadow": f"{MIDNIGHT_ANALYST.status_error}",
            "contract_only": f"{MIDNIGHT_ANALYST.status_error}",
            "governance_review": f"{MIDNIGHT_ANALYST.warning}",
            "blocked_provenance": MIDNIGHT_ANALYST.status_error,
            "audit_unavailable": MIDNIGHT_ANALYST.status_error,
            "not_available": f"{MIDNIGHT_ANALYST.text_secondary}",
        }.get(str(status or "").strip().lower(), f"{MIDNIGHT_ANALYST.text_secondary}")

    @staticmethod
    def _p0_percent_text(value: Any) -> str:
        try:
            basis_points = int(value)
        except (TypeError, ValueError):
            return "未提供"
        if basis_points < 0 or basis_points > 10_000:
            return "未提供"
        return f"{basis_points // 100}.{basis_points % 100:02d}%"

    @staticmethod
    def _p0_count_text(value: Any) -> str:
        try:
            return f"{max(0, int(value or 0)):,}"
        except (TypeError, ValueError):
            return "--"

    @classmethod
    def _format_p0_source_row(cls, row: Dict[str, Any]) -> tuple[str, ...]:
        source_id = str(row.get("source_id") or "未知來源")
        label = str(row.get("label") or source_id)
        governance = str(row.get("governance_status") or "unknown")
        machine = str(row.get("machine_status") or "not_observed")
        route_id = str(row.get("acquisition_route_id") or "未觀測")
        route_ids = row.get("acquisition_route_ids") or []
        route_ids_text = ", ".join(str(item) for item in route_ids if str(item).strip())
        if route_ids_text and route_ids_text != route_id:
            route_display = f"{route_id}\n可用路徑：{route_ids_text}"
        else:
            route_display = route_id
        fallback_used = row.get("fallback_used")
        fallback_attempted = row.get("fallback_attempted")
        fallback_route = str(
            row.get("fallback_acquisition_route_id")
            or row.get("fallback_endpoint_id")
            or ""
        ).strip()
        fallback_outcome = str(
            row.get("fallback_probe_outcome")
            or row.get("fallback_official_status")
            or row.get("fallback_error_type")
            or ""
        ).strip()
        fallback_reason = str(row.get("fallback_reason") or "").strip()
        if fallback_used is True:
            fallback_from = str(row.get("fallback_from_route_id") or "來源未提供")
            fallback_display = f"是（{fallback_from}）"
            if fallback_route:
                fallback_display += f"\n採用路徑：{fallback_route}"
            if fallback_reason:
                fallback_display += f"\n{fallback_reason}"
        elif fallback_attempted is True:
            fallback_display = "否（已嘗試但未採用）"
            if fallback_outcome:
                fallback_display += f"\n結果：{fallback_outcome}"
            if fallback_route:
                fallback_display += f"\n替代路徑：{fallback_route}"
            requested_date = str(row.get("fallback_requested_date") or "").strip()
            observation_dates = row.get("fallback_observation_dates") or []
            observation_text = ", ".join(
                str(item) for item in observation_dates if str(item).strip()
            )
            if requested_date:
                fallback_display += f"\n要求日：{requested_date}"
            if observation_text:
                fallback_display += f"\n觀測日：{observation_text}"
            # 舊版正規化器會把 ``fallback_from:*`` 當作路徑 lineage 的
            # 合成說明；fallback 未採用時不能把它誤顯示成失敗原因。
            if fallback_reason and not fallback_reason.startswith("fallback_from:"):
                fallback_display += f"\n{fallback_reason}"
        elif fallback_used is False:
            fallback_display = "否"
        else:
            fallback_display = "未提供"
        pit_status = str(row.get("pit_status") or "未提供")
        availability = str(row.get("availability") or row.get("audit_status") or "未提供")
        pit_status_display = (
            "來源日期早於查詢日"
            if pit_status == "source_date_mismatch"
            else pit_status
        )
        pit_display = f"{pit_status_display}\n可得性：{format_status_token(availability)}"
        timestamp_kind = str(row.get("timestamp_kind") or "")
        probe_outcome = str(row.get("probe_outcome") or "")
        if timestamp_kind:
            pit_display += f"\nclass：{timestamp_kind}"
        if probe_outcome:
            pit_display += f"\nprobe：{probe_outcome}"
        coverage = cls._p0_percent_text(row.get("coverage_bp"))
        observed = cls._p0_count_text(row.get("observed_rows"))
        accepted = cls._p0_count_text(row.get("accepted_rows"))
        blocked = cls._p0_count_text(row.get("blocked_rows"))
        # 這裡的比例是 parser row-conservation 的 accepted/observed，
        # 不是官方市場 universe 的完整覆蓋率；明確寫出分母，避免
        # 「100%」被誤讀成來源已涵蓋所有證券／日期。
        coverage_display = (
            f"解析通過率 {coverage}（accepted/observed）\n"
            f"accepted {accepted} / observed {observed}\n"
            f"blocked {blocked}"
        )
        if availability == "stale_fallback_observed":
            fallback_observed = cls._p0_count_text(
                row.get("fallback_raw_row_count")
            )
            fallback_accepted = cls._p0_count_text(
                row.get("fallback_accepted_row_count")
            )
            fallback_dates = row.get("fallback_observation_dates") or []
            fallback_date_text = ", ".join(
                str(item) for item in fallback_dates if str(item).strip()
            ) or "日期未提供"
            coverage_display += (
                f"\n較早日 fallback：accepted {fallback_accepted} / "
                f"observed {fallback_observed}（{fallback_date_text}）"
                "；不可當作查詢日資料"
            )
        license_display = str(row.get("license_status") or "未提供")
        license_urls = row.get("license_evidence_urls") or []
        if license_urls:
            license_display += f"\n證據 URL：{len(license_urls)}"
        capture_status = str(row.get("license_evidence_capture_status") or "not_supplied")
        if capture_status != "not_supplied":
            license_display += (
                f"\n候選證據：{format_p0_license_capture_status(capture_status)}"
            )
        capture_hashes = row.get("license_evidence_content_sha256") or []
        if capture_hashes:
            license_display += f"\n內容 hash：{len(capture_hashes)}"
        keyword_groups = row.get("license_evidence_keyword_groups") or []
        if keyword_groups:
            license_display += f"\n限制提示：{len(keyword_groups)} 組"
        decision = str(row.get("decision_status") or "not_supplied")
        eligibility = str(row.get("downstream_eligibility") or "none")
        owner_display = f"{decision}\n下游：{eligibility}"
        route_probe_display = format_p0_route_probe_statuses(
            row.get("route_probe_statuses")
        )
        return (
            f"{label}\n{source_id}",
            f"{governance}\n{machine}",
            route_display,
            fallback_display,
            pit_display,
            coverage_display,
            license_display,
            owner_display,
            route_probe_display,
        )

    def _render_p0_source_control_status(self, payload: Any) -> None:
        """將 P0 projection 投影到可讀表格；不以顏色取代狀態文字。"""
        table = getattr(self, "p0_source_control_table", None)
        label = getattr(self, "p0_source_control_summary_label", None)
        if table is None or label is None:
            return
        value = payload if isinstance(payload, dict) else {}
        status = str(value.get("status") or "not_available")
        source_count = self._p0_count_text(value.get("source_count"))
        summary = value.get("summary") if isinstance(value.get("summary"), dict) else {}
        governance_counts = summary.get("governance_status_counts") or {}
        machine_counts = summary.get("machine_status_counts") or {}
        decision_counts = summary.get("decision_status_counts") or {}
        governance_text = ", ".join(
            f"{key} {self._p0_count_text(item)}"
            for key, item in governance_counts.items()
        ) or "未提供"
        machine_text = ", ".join(
            f"{key} {self._p0_count_text(item)}"
            for key, item in machine_counts.items()
        ) or "未提供"
        decision_text = ", ".join(
            f"{key} {self._p0_count_text(item)}"
            for key, item in decision_counts.items()
        ) or "未提供"
        license_capture_counts = summary.get("license_evidence_capture_status_counts") or {}
        lines = [
            f"P0 狀態：{status}｜來源：{source_count}｜治理：{governance_text}",
            f"Machine：{machine_text}｜Owner 決議：{decision_text}",
            "唯讀邊界：writes=false、formal_oos=false、scheduler=false、"
            "auto_accept=false、downstream_eligibility=none",
        ]
        if license_capture_counts and set(license_capture_counts) != {"not_supplied"}:
            license_capture_text = ", ".join(
                f"{key} {self._p0_count_text(item)}"
                for key, item in license_capture_counts.items()
            )
            lines.append(f"License 候選證據：{license_capture_text}")
        observed_rows = summary.get("observed_rows")
        accepted_rows = summary.get("accepted_rows")
        blocked_rows = summary.get("blocked_rows")
        if observed_rows is not None or accepted_rows is not None or blocked_rows is not None:
            lines.append(
                "Rows：observed {0} / accepted {1} / blocked {2}".format(
                    self._p0_count_text(observed_rows),
                    self._p0_count_text(accepted_rows),
                    self._p0_count_text(blocked_rows),
                )
            )
        fallback_attempted_count = summary.get("fallback_attempted_count")
        fallback_used_count = summary.get("fallback_used_count")
        fallback_rejected_count = summary.get("fallback_rejected_count")
        if any(
            value is not None
            for value in (
                fallback_attempted_count,
                fallback_used_count,
                fallback_rejected_count,
            )
        ):
            lines.append(
                "Fallback：已嘗試 {0}／已採用 {1}／未採用 {2}".format(
                    self._p0_count_text(fallback_attempted_count),
                    self._p0_count_text(fallback_used_count),
                    self._p0_count_text(fallback_rejected_count),
                )
            )
        route_probe_counts = summary.get("route_probe_status_counts") or {}
        route_count = summary.get("route_probe_count")
        route_attempted_count = summary.get("route_probe_attempted_count")
        if route_count is not None or route_attempted_count is not None or route_probe_counts:
            route_probe_text = "、".join(
                f"{key} {self._p0_count_text(item)}"
                for key, item in route_probe_counts.items()
            ) or "未提供"
            lines.append(
                "Probe 路徑：已嘗試 {0}／總數 {1}｜{2}".format(
                    self._p0_count_text(route_attempted_count),
                    self._p0_count_text(route_count),
                    route_probe_text,
                )
            )
        reference = str(value.get("reference") or "").strip()
        if reference:
            lines.append(f"Artifact：{reference}")
        load_error = str(value.get("load_error") or "").strip()
        if load_error:
            lines.append(f"讀取問題：{load_error}")
        label.setText("\n".join(lines))
        label.setStyleSheet(
            f"color: {self._p0_status_color(status)}; font-size: 11px;"
        )

        rows = value.get("rows") if isinstance(value.get("rows"), list) else []
        self._p0_source_rows = [row for row in rows if isinstance(row, dict)]
        table.setRowCount(0)
        for raw_row in self._p0_source_rows:
            row_index = table.rowCount()
            table.insertRow(row_index)
            display_values = self._format_p0_source_row(raw_row)
            for column_index, display_value in enumerate(display_values):
                item = QTableWidgetItem(display_value)
                item.setToolTip(display_value)
                if column_index == 1:
                    item.setForeground(QColor(self._p0_status_color(raw_row.get("governance_status", ""))))
                table.setItem(row_index, column_index, item)
            blockers = raw_row.get("blockers") or []
            owner_actions = raw_row.get("owner_actions") or []
            license_urls = raw_row.get("license_evidence_urls") or []
            extra = [str(item) for item in (*blockers, *owner_actions) if str(item).strip()]
            extra.extend(
                f"license_evidence_url={item}"
                for item in license_urls
                if str(item).strip()
            )
            fallback_diagnostics = []
            if raw_row.get("fallback_attempted") is True:
                fallback_diagnostics.append(
                    "fallback_attempted=true"
                )
            for key in (
                "fallback_probe_outcome",
                "fallback_official_status",
                "fallback_endpoint_id",
                "fallback_acquisition_route_id",
                "fallback_http_status",
                "fallback_requested_date",
                "fallback_error_type",
                "fallback_error",
                "fallback_payload_sha256",
                "fallback_payload_size_bytes",
                "primary_official_status",
            ):
                raw_value = raw_row.get(key)
                if raw_value not in (None, "", []):
                    fallback_diagnostics.append(f"{key}={raw_value}")
            for key in ("fallback_observation_dates", "fallback_quarantine_reasons"):
                values = raw_row.get(key) or []
                if values:
                    fallback_diagnostics.append(
                        f"{key}={';'.join(str(item) for item in values)}"
                    )
            extra.extend(fallback_diagnostics)
            if extra:
                for column_index in range(table.columnCount()):
                    item = table.item(row_index, column_index)
                    if item is not None:
                        item.setToolTip(f"{item.toolTip()}\n缺口／下一步：{'；'.join(extra)}")
        table.resizeRowsToContents()

    def _render_selected_p0_source_decision_details(self) -> None:
        label = getattr(self, "p0_source_decision_detail_label", None)
        table = getattr(self, "p0_source_control_table", None)
        if label is None or table is None:
            return
        row_index = table.currentRow()
        if row_index < 0 or row_index >= len(self._p0_source_rows):
            label.setText("選取一個來源，分開查看 Owner 決議、資料／授權／PIT 缺口與下一步。")
            return
        label.setText(format_p0_owner_decision_details(self._p0_source_rows[row_index]))

    def _get_source_detail(self, source: str) -> Dict[str, Any]:
        """取得單一資料來源詳細狀態並包成 UI 可套用的狀態 dict"""
        source_map = {
            "daily": "daily_data",
            "market": "market_index",
            "industry": "industry_index",
            "broker_branch": "broker_branch",
            "technical": "technical_indicators",
            "monthly_revenue": "monthly_revenue",
            "institutional_flow": "institutional_flow",
            "credit_transaction": "credit_transaction",
            "tdcc_shareholding": "tdcc_shareholding",
            "scheduler_status": "scheduler_status",
        }
        status_key = source_map.get(source, source)
        if hasattr(self.update_service, "check_source_detail"):
            return {status_key: self.update_service.check_source_detail(source)}
        return {status_key: self.update_service.check_data_status().get(status_key, {})}

    def _check_source_detail(self, source: str, force: bool = False):
        """背景載入單一資料來源的詳細狀態"""
        if not force and source in self._loaded_detail_sources:
            return

        def check_task():
            return {"source": source, "status": self._get_source_detail(source)}

        worker = self._start_worker(TaskWorker(check_task))
        worker.finished.connect(self._on_source_detail_checked)
        worker.error.connect(
            lambda error_msg, current_source=source: self._on_source_detail_error(
                current_source, error_msg
            )
        )
        self._attach_worker_cleanup(worker)
        worker.start()

    def _on_source_detail_checked(self, payload: Dict[str, Any]):
        """單一資料來源詳細狀態載入完成"""
        source = payload.get("source")
        status = payload.get("status", {})
        if source:
            self._loaded_detail_sources.add(source)
        source_key = {
            "daily": "daily_data",
            "market": "market_index",
            "industry": "industry_index",
            "broker_branch": "broker_branch",
            "technical": "technical_indicators",
            "monthly_revenue": "monthly_revenue",
            "institutional_flow": "institutional_flow",
            "credit_transaction": "credit_transaction",
            "tdcc_shareholding": "tdcc_shareholding",
            "scheduler_status": "scheduler_status",
        }.get(str(source or ""))
        if source_key:
            detail = status.get(source_key)
            if isinstance(detail, dict):
                self._set_status_card(source_key, detail)
        self._render_source_detail_status(str(source or ""), status)

    def _on_source_detail_error(self, source: str, error_msg: str) -> None:
        """只呈現單一來源詳情錯誤，避免污染全域狀態卡。"""
        self._loaded_detail_sources.discard(source)
        source_key = {
            "daily": "daily_data",
            "market": "market_index",
            "industry": "industry_index",
            "broker_branch": "broker_branch",
            "technical": "technical_indicators",
            "monthly_revenue": "monthly_revenue",
            "institutional_flow": "institutional_flow",
            "credit_transaction": "credit_transaction",
            "tdcc_shareholding": "tdcc_shareholding",
            "scheduler_status": "scheduler_status",
        }.get(source)
        detail = {
            "latest_date": None,
            "total_records": 0,
            "status": f"error: {error_msg}",
            "warnings": [f"error: {error_msg}"],
        }
        if source_key:
            self._set_status_card(source_key, detail)
            self._render_source_detail_status(source, {source_key: detail})
        source_label = {
            "daily": "每日股價",
            "market": "大盤指數",
            "industry": "產業指數",
            "broker_branch": "券商分點",
            "technical": "技術指標",
            "monthly_revenue": "月營收",
            "institutional_flow": "三大法人",
            "credit_transaction": "信用交易",
            "tdcc_shareholding": "集保股權",
            "scheduler_status": "排程狀態",
        }.get(source, source or "資料來源")
        self._log(f"{source_label}狀態檢查失敗：{error_msg}", error=True)
        QMessageBox.warning(
            self,
            "資料來源檢查失敗",
            f"{source_label}狀態檢查失敗：\n{error_msg}",
        )

    def _format_status_token(self, status: Any) -> str:
        return format_status_token(status)

    def _format_source_detail_summary(self, source: str, detail: Dict[str, Any]) -> str:
        return format_source_detail_summary(source, detail)

    def _render_source_detail_status(self, source: str, status: Dict[str, Any]) -> None:
        source_to_key = {
            "daily": "daily_data",
            "market": "market_index",
            "industry": "industry_index",
            "broker_branch": "broker_branch",
            "technical": "technical_indicators",
            "monthly_revenue": "monthly_revenue",
            "institutional_flow": "institutional_flow",
            "credit_transaction": "credit_transaction",
            "tdcc_shareholding": "tdcc_shareholding",
            "scheduler_status": "scheduler_status",
        }
        key = source_to_key.get(source)
        label = getattr(self, f"{source}_detail_status_label", None)
        if not key or label is None:
            return
        detail = status.get(key)
        if not isinstance(detail, dict):
            label.setText("尚未檢查此資料源狀態")
            return
        summary_txt = self._format_source_detail_summary(source, detail)
        label.setText(summary_txt)
        if source == "scheduler_status":
            label.hide()
            table = getattr(self, "scheduler_status_table", None)
            if table is not None:
                ops = detail.get("operations")
                if isinstance(ops, (list, tuple)):
                    table.set_operations(ops)
                elif isinstance(ops, dict):
                    table.set_operations([{"label": k, **(v if isinstance(v, dict) else {"summary": str(v)})} for k, v in ops.items()])
            log_box = getattr(self, "scheduler_status_log_box", None)
            if log_box is not None:
                try:
                    log_box.setPlainText(format_scheduler_operations_detail(detail))
                except Exception as exc:
                    log_box.setPlainText(f"排程狀態格式化失敗：{exc}")

    @staticmethod
    def _format_candidate_status_card(value: Dict[str, Any]) -> str:
        record_count = _safe_nonnegative_int(
            value.get("candidate_records", value.get("total_records"))
        )
        earliest = value.get("candidate_earliest_date", value.get("earliest_date")) or "無"
        latest = value.get("candidate_latest_date", value.get("latest_date")) or "無"
        formal_count = _safe_nonnegative_int(value.get("formal_records"))
        formal_latest = value.get("formal_latest_date") or "無"
        coverage = value.get("coverage_pct") or "0.0%"
        freshness_status = str(value.get("freshness_status") or "").strip().lower()
        status = format_status_token(
            "lagging" if freshness_status in {"lagging", "stale"} else value.get("status") or "MISSING"
        )
        disclaimer = value.get("disclaimer") or "候選研究資料，不參與評分"
        if record_count > 0:
            lines = [
                f"最新日期：{latest}\n"
                f"總記錄數：{record_count:,}\n"
                f"狀態：{status}\n"
                f"區間：{earliest} ~ {latest}\n"
                f"覆蓋率：{coverage}\n"
                f"正式資料：{formal_count:,} 筆，最新 {formal_latest}；狀態 {value.get('formal_status') or '未知'}\n"
                f"候選資料：{record_count:,} 筆，最新 {latest}；狀態 {value.get('candidate_status') or '未知'}\n"
                f"[{disclaimer}]"
            ]
            reference = value.get("freshness_reference_date")
            if freshness_status in {"lagging", "stale"} and reference:
                lines.append(f"新鮮度基準日：{reference}（候選最新日：{latest}）")
            return "\n".join(lines)
        return (
            f"最新日期：{latest}\n"
            f"總記錄數：{record_count:,}\n"
            f"正式資料：{formal_count:,} 筆，最新 {formal_latest}；狀態 {value.get('formal_status') or '未知'}\n"
            f"候選狀態：{value.get('candidate_status') or '未確認'}，候選最新 {latest}\n"
            f"狀態：{status} / 尚未匯入\n"
            f"[{disclaimer}]"
        )

    @staticmethod
    def _format_status_card_text(key: str, value: Dict[str, Any]) -> str:
        latest_date = value.get("latest_date") or "未知"
        try:
            total_records = max(0, int(value.get("total_records") or 0))
        except (TypeError, ValueError):
            total_records = 0
        status = value.get("status", "unknown")
        if key in {"institutional_flow", "credit_transaction", "tdcc_shareholding"}:
            return UpdateView._format_candidate_status_card(value)
        if key == "monthly_revenue":
            latest_period = value.get("latest_period") or latest_date
            latest_available_period = value.get("latest_available_period") or "尚無"
            latest_available_date = value.get("latest_available_date") or "尚無"
            next_available_date = value.get("next_available_date")
            try:
                pending_period_count = max(0, int(value.get("pending_period_count") or 0))
            except (TypeError, ValueError):
                pending_period_count = 0
            lines = [
                f"最新可用日：{latest_available_date}",
                f"已匯入期別：{latest_period}",
                f"目前可用期別：{latest_available_period}",
            ]
            if value.get("current_observed_period"):
                lines = [
                    f"目前查閱期別：{value['current_observed_period']}（已公告公司）",
                    f"現況觀測時間：{value.get('current_observed_at', '未知')}",
                    f"現況快照筆數：{value.get('current_observed_records', 0):,}",
                    f"歷史 PIT 可用期別：{latest_available_period}",
                    "公告覆蓋未齊；現況資料不授予歷史 PIT 資格。",
                ]
            lines.extend(format_monthly_revenue_candidate_lines(value))
            freshness_gap = format_monthly_revenue_freshness_gap(value)
            if freshness_gap:
                lines.append(freshness_gap)
            if pending_period_count and next_available_date:
                lines.append(
                    f"待生效：{pending_period_count} 個期別（{next_available_date} 起可用）"
                )
            lines.extend([
                f"總記錄數：{total_records:,}",
                f"狀態：{format_status_token('lagging' if freshness_gap else status)}",
            ])
            UpdateView._append_status_diagnostics(lines, value)
            freshness_gap = format_freshness_gap(value)
            if freshness_gap:
                lines.append(freshness_gap)
            return "\n".join(lines)
        if key == "broker_branch":
            lines = [
                f"最新日期：{latest_date}\n"
                f"實際天數：{_safe_nonnegative_int(value.get('date_count')):,} 天\n"
                f"雙榜紀錄 (E&B)：{_safe_nonnegative_int(value.get('dual_count')):,}\n"
                f"張數榜專屬 (E-only)：{_safe_nonnegative_int(value.get('e_only_count')):,}\n"
                f"金額榜專屬 (B-only)：{_safe_nonnegative_int(value.get('b_only_count')):,}\n"
                f"總記錄數：{total_records:,}\n"
                f"狀態：{format_status_token(status)}"
            ]
            UpdateView._append_status_diagnostics(lines, value)
            freshness_gap = format_freshness_gap(value)
            if freshness_gap:
                lines.append(freshness_gap)
            return "\n".join(lines)
        freshness_status = str(value.get("freshness_status") or "").strip().lower()
        if str(status).strip().lower() == "ok" and freshness_status != "current":
            if freshness_status in {"lagging", "stale", "degraded", "partial"}:
                display_status = format_status_token(freshness_status)
            else:
                display_status = "已讀取（待核驗）"
        else:
            display_status = format_status_token(status)
        lines = [
            f"最新日期：{latest_date}",
            f"總記錄數：{total_records:,}",
            f"狀態：{display_status}",
        ]
        if key == "technical_indicators" and value.get("file_count") is not None:
            lines.append(f"指標檔數：{_safe_nonnegative_int(value.get('file_count')):,}")
        UpdateView._append_status_diagnostics(lines, value)
        freshness_gap = format_freshness_gap(value)
        if freshness_gap:
            lines.append(freshness_gap)
        return "\n".join(lines)

    @staticmethod
    def _append_status_diagnostics(lines: list[str], value: Dict[str, Any]) -> None:
        read_mode = str(value.get("read_mode") or "").strip()
        if read_mode:
            lines.append(f"讀取模式：{read_mode}")
        warnings = value.get("warnings") or value.get("quality_warnings") or []
        for warning in list(warnings)[:2]:
            if str(warning).strip():
                lines.append(f"提醒：{warning}")

    def _set_status_card(self, key: str, value: Dict[str, Any]) -> None:
        card_map = {
            "daily_data": "daily_status_text",
            "market_index": "market_status_text",
            "industry_index": "industry_status_text",
            "broker_branch": "broker_branch_status_text",
            "technical_indicators": "technical_status_text",
            "monthly_revenue": "monthly_revenue_status_text",
            "institutional_flow": "institutional_status_text",
            "credit_transaction": "credit_status_text",
            "tdcc_shareholding": "tdcc_status_text",
        }
        card = getattr(self, card_map.get(key, ""), None)
        if card is not None:
            card.setPlainText(self._format_status_card_text(key, value))

    @staticmethod
    def _add_update_details(layout: QVBoxLayout, group: QWidget, title: str) -> QPushButton:
        """只收合呈現；既有阻擋條件與操作 callback 保留。"""
        button = QPushButton(f"展開：{title}")
        button.setCheckable(True)
        button.setProperty("variant", "ghost")
        button.setAccessibleName(f"展開唯讀明細：{title}")
        button.setToolTip("只切換唯讀明細的顯示，不會重新檢查或啟動更新。")
        button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        def set_expanded(expanded: bool) -> None:
            group.setVisible(expanded)
            button.setText(f"{'收合' if expanded else '展開'}：{title}")
            button.setAccessibleName(
                f"{'收合' if expanded else '展開'}唯讀明細：{title}"
            )

        button.toggled.connect(set_expanded)
        layout.addWidget(button)
        layout.addWidget(group)
        group.hide()
        return button

    def _domain_selection_changed(self, row: int, _column: int, _old_row: int, _old_column: int) -> None:
        if row == 0:
            self.domain_selected_action.setText("查看每日股價來源與維護")
        elif row == 1:
            self.domain_selected_action.setText("查看產業指數來源與維護")
        else:
            self.domain_selected_action.setText("選取行情或產業列以查看資料來源")
        self.domain_selected_action.setEnabled(row in (0, 1))

    def _open_selected_domain(self) -> None:
        """由領域狀態導向原維護頁，不自動執行更新。"""
        row = self.domain_overview_table.currentRow()
        key = {0: "daily", 1: "industry"}.get(row)
        if key is None:
            return
        index = next((i for i, (item, _label) in enumerate(self._nav_items) if item == key), -1)
        if index >= 0:
            self.nav_list.setCurrentRow(index)

    def _render_update_impact(self, status: Dict[str, Any]) -> None:
        """只翻譯當次回傳資料，不把成功收據或目標日期當作行情日期。"""
        timeline = status.get("data_update_timeline")
        timeline = timeline if isinstance(timeline, dict) else {}
        raw = str(timeline.get("status") or "unknown").strip().lower()
        if raw in {"current", "passed", "success", "completed", "done", "ok"}:
            impact = "已讀取更新收據；各來源是否可用仍須核對卡片與明細。"
            next_step = "核對資料日與來源狀態；有缺漏時再選擇個別更新。"
        elif raw == "running":
            impact = "資料更新仍在執行，尚不能視為本輪完成。"
            next_step = "等待安全完成或使用既有取消操作，再重新檢查。"
        elif raw in {"stale", "partial", "degraded", "failed", "failure", "error", "invalid", "blocked"}:
            impact = "本輪更新過期、未完整完成或有異常，不能據此判定資料已齊全。"
            next_step = "展開更新時間軸與阻擋明細，確認原因後再選擇更新。"
        else:
            impact = "更新來源未知或尚無可用收據，不能判定資料已齊全。"
            next_step = "按「檢查數據狀態」；仍未知時展開明細確認來源。"
        dates = []
        for key, name in (("daily_data", "股價資料日"), ("technical_indicators", "技術指標資料日")):
            value = status.get(key)
            value = value if isinstance(value, dict) else {}
            dates.append(f"{name}：{value.get('latest_date') or '未知'}")
        self.update_impact_label.setText(
            f"資料影響：{impact}\n"
            f"最後成功完成：{timeline.get('last_success_at') or '未知'}｜" + "｜".join(dates)
            + f"\n下一步：{next_step}"
        )
        _set_update_status_tone(self.update_impact_label, "info" if raw in {"current", "running"} else "warning")

    def _on_status_checked(self, status: Dict[str, Any]):
        """數據狀態檢查完成"""
        self._status_check_worker = None
        self.check_status_btn.setEnabled(True)
        self.check_status_btn.setText("檢查數據狀態")
        selections = []
        for table in (self.data_update_timeline_table, self.data_update_timeline_history_table,
                      self.program_readiness_table, self.p0_source_control_table):
            row = table.currentRow()
            # 歷史以 Run 身分返回，其餘表以步驟／lane／來源返回，不能沿用列號。
            column = 2 if table is self.data_update_timeline_history_table else 0
            item = table.item(row, column) if row >= 0 else None
            if item is not None:
                selections.append((table, column, item.text()))

        card_map = {
            "daily_data": "daily_status_text",
            "market_index": "market_status_text",
            "industry_index": "industry_status_text",
            "broker_branch": "broker_branch_status_text",
            "technical_indicators": "technical_status_text",
            "monthly_revenue": "monthly_revenue_status_text",
            "institutional_flow": "institutional_status_text",
            "credit_transaction": "credit_status_text",
            "tdcc_shareholding": "tdcc_status_text",
        }
        for key, attr in card_map.items():
            value = status.get(key)
            if isinstance(value, dict):
                self._set_status_card(key, value)
            else:
                # 部分 payload 不得沿用上一輪數字，否則會把舊資料誤當成目前狀態。
                card = getattr(self, attr, None)
                if card is not None:
                    card.setPlainText("尚未檢查")
        # 全域檢查也要刷新核心資料源頁面的 inline 摘要，避免卡片已是
        # 新值、頁面內仍殘留上一輪數字的 split-brain 顯示。
        for source in (
            "daily",
            "market",
            "industry",
            "broker_branch",
            "technical",
            "monthly_revenue",
            "institutional_flow",
            "credit_transaction",
            "tdcc_shareholding",
        ):
            self._render_source_detail_status(source, status)
        self._render_data_update_timeline(status.get("data_update_timeline"))
        self._render_program_readiness(status.get("program_readiness"))
        self._render_p0_source_control_status(status.get("p0_source_control"))
        self._render_update_impact(status)
        self._sync_update_overview_dashboard(status)
        for table, column, identity in selections:
            for row in range(table.rowCount()):
                item = table.item(row, column)
                if item is not None and item.text() == identity:
                    table.setCurrentCell(row, column)
                    break
        self._log(f"數據狀態檢查完成")

    def _on_status_error(self, error_msg: str):
        """數據狀態檢查出錯"""
        self._status_check_worker = None
        self.check_status_btn.setEnabled(True)
        self.check_status_btn.setText("檢查數據狀態")
        self._render_update_impact({"data_update_timeline": {"status": "error"}})
        self._sync_update_overview_dashboard(None, error_msg=error_msg)
        for attr in (
            "daily_status_text",
            "market_status_text",
            "industry_status_text",
            "broker_branch_status_text",
            "technical_status_text",
            "monthly_revenue_status_text",
            "institutional_status_text",
            "credit_status_text",
            "tdcc_status_text",
        ):
            card = getattr(self, attr, None)
            if card is not None:
                card.setPlainText(f"狀態：error: {error_msg}")
        error_detail = {
            "latest_date": None,
            "total_records": 0,
            "status": f"error: {error_msg}",
            # 讓各來源頁除了顯示異常外，也保留同一個可操作的失敗原因；
            # 否則全域卡片有訊息、頁面內摘要卻只剩空值，仍不足以排錯。
            "warnings": [error_msg],
        }
        source_to_key = {
            "daily": "daily_data",
            "market": "market_index",
            "industry": "industry_index",
            "broker_branch": "broker_branch",
            "technical": "technical_indicators",
            "monthly_revenue": "monthly_revenue",
            "institutional_flow": "institutional_flow",
            "credit_transaction": "credit_transaction",
            "tdcc_shareholding": "tdcc_shareholding",
        }
        for source, source_key in source_to_key.items():
            # 全域檢查失敗時，所有來源頁都必須同步清掉上一輪摘要；
            # 否則卡片顯示 error、頁面內文卻仍顯示舊的成功數字。
            self._render_source_detail_status(
                source,
                {source_key: dict(error_detail)},
            )
        self._render_p0_source_control_status(
            {
                "status": "audit_unavailable",
                "source_count": 0,
                "rows": [],
                "load_error": error_msg,
                "reference": "本輪狀態檢查失敗",
            }
        )
        self._render_data_update_timeline(
            {
                "status": "invalid",
                "last_success_at": None,
                "last_attempt_at": None,
                "steps": [],
                "diagnostics": [f"status_check_error:{error_msg}"],
            }
        )
        self._render_program_readiness(
            {
                "status": "invalid",
                "diagnostics": [f"status_check_error:{error_msg}"],
                "boundary": {
                    "read_only": True,
                    "writes_allowed": False,
                    "broker_order_allowed": False,
                    "formal_oos_allowed": False,
                    "production_scheduler_allowed": False,
                },
            }
        )
        QMessageBox.critical(self, "錯誤", f"檢查數據狀態失敗：\n{error_msg}")
        self._log(f"錯誤：{error_msg}", error=True)

    def _get_selected_date_range(self) -> tuple[str, str]:
        """取得目前 UI 選定的查找日期範圍"""
        end_date = self.end_date.date().toString("yyyy-MM-dd")
        lookback_days = self.lookback_days.value()
        return self._get_recent_business_day_range(end_date, lookback_days)

    @staticmethod
    def _get_recent_business_day_range(end_date: str, business_days: int) -> tuple[str, str]:
        """以週一至週五計算最近 N 個工作日，結束日仍保留使用者選定日期。"""
        end_date_obj = datetime.strptime(end_date, "%Y-%m-%d")
        remaining_days = max(1, int(business_days))
        cursor = end_date_obj
        start_date_obj = end_date_obj
        while remaining_days > 0:
            if cursor.weekday() < 5:
                start_date_obj = cursor
                remaining_days -= 1
            cursor = cursor - timedelta(days=1)
        return start_date_obj.strftime("%Y-%m-%d"), end_date

    def _get_tpex_reference_date(self, end_date: str) -> str:
        """將結束日調整為最近交易日（至少避開週末）。"""
        end_dt = datetime.strptime(end_date, "%Y-%m-%d")
        for _ in range(7):
            if end_dt.weekday() < 5:
                break
            end_dt = end_dt - timedelta(days=1)
        return end_dt.strftime("%Y-%m-%d")

    def _update_tpex_daily_prices(
        self,
        start_date: str,
        end_date: str,
        twse_no_data_dates: Optional[list[str]] = None,
        progress_callback: Optional[Callable[[str, int], None]] = None,
        cancel_callback: Optional[Callable[[], bool]] = None,
    ) -> Dict[str, Any]:
        """更新 TPEX 日價；舊 service 測試替身可退回單日 API。"""
        update_range = getattr(self.update_service, "update_tpex_daily_price_range", None)
        if update_range is not None:
            kwargs = {
                "delay_seconds": 1.0,
                "sync_to_sqlite": False,
                "force_refresh": False,
                "break_on_repeated_source_date": False,
                "twse_no_data_dates": twse_no_data_dates,
            }
            if progress_callback is not None:
                try:
                    parameters = inspect.signature(update_range).parameters.values()
                except (TypeError, ValueError):
                    parameters = ()
                if any(
                    parameter.name == "progress_callback"
                    or parameter.kind is inspect.Parameter.VAR_KEYWORD
                    for parameter in parameters
                ):
                    kwargs["progress_callback"] = progress_callback
            if cancel_callback is not None:
                try:
                    parameters = inspect.signature(update_range).parameters.values()
                except (TypeError, ValueError):
                    parameters = ()
                if any(
                    parameter.name in {"cancel_callback", "cancellation_callback"}
                    or parameter.kind is inspect.Parameter.VAR_KEYWORD
                    for parameter in parameters
                ):
                    kwargs["cancel_callback"] = cancel_callback
            return update_range(start_date, end_date, **kwargs)
        return self.update_service.update_tpex_daily_price(end_date)

    def _write_tpex_background_status(self, payload: Dict[str, Any]) -> bool:
        """寫入背景任務狀態 JSON，供狀態按鈕即時讀取。"""
        try:
            self.tpex_refresh_state_file.parent.mkdir(parents=True, exist_ok=True)
            payload.update({"updated_at": datetime.now().isoformat(timespec="seconds")})
            self.tpex_refresh_state_file.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            status = str(payload.get("status", "unknown"))
            level = "success" if status == "done" else "error" if status == "failed" else "info"
            self._set_tpex_background_status_label(
                status,
                message=str(payload.get("message", "") or ""),
                updated_at=str(payload.get("updated_at", "") or ""),
                level=level,
            )
            return True
        except Exception as exc:
            error_msg = f"狀態檔寫入失敗：{exc}"
            self._set_tpex_background_status_label("failed", message=error_msg, level="error")
            self._log(f"TPEX 背景任務 {error_msg}；未能可靠保存進度。")
            return False

    def _execute_background_tpex_refresh(self):
        """以獨立進程背景執行 TPEX + TWSE + 技術指標完整流程。"""
        if self._reject_busy_write("TPEX 背景補齊"):
            return
        if self.has_running_background_process():
            QMessageBox.information(
                self,
                "背景任務進行中",
                "TPEX 背景任務尚未結束，請先完成後再啟動下一次。",
            )
            return

        start_date, end_date = self._get_selected_date_range()
        script_path = self.update_service.scripts_dir / "run_tpex_full_refresh_and_technical.py"
        if not script_path.exists():
            QMessageBox.critical(self, "背景任務啟動失敗", f"找不到背景腳本：{script_path}")
            return

        # 測試／嵌入頁可注入不同 status path；cancel marker 必須跟著同一
        # 次 process state 走，不能沿用 constructor 的舊資料根目錄。
        self._tpex_cancel_file = self.tpex_refresh_state_file.with_name(
            self.tpex_refresh_state_file.name + ".cancel"
        )
        self._tpex_cancel_requested = False
        self._tpex_process_exit_code = None

        self.tpex_background_btn.setEnabled(False)
        self.tpex_background_btn.setText("背景補齊中...")

        initial_status = {
            "status": "running",
            "started_at": datetime.now().isoformat(timespec="seconds"),
            "mode": "tpex_full_refresh_and_technical",
            "start_date": start_date,
            "end_date": end_date,
            "cancel_file": str(self._tpex_cancel_file),
            "steps": {},
        }
        try:
            # 這是本 view 自己建立的 control marker；每次新 run 先清除
            # 上一次的取消請求，避免 stale marker 讓新工作一啟動就退出。
            self._tpex_cancel_file.unlink(missing_ok=True)
        except OSError as exc:
            self.tpex_background_btn.setEnabled(True)
            self.tpex_background_btn.setText("背景補齊 TPEX + 技術指標")
            self._log(f"無法清除上一輪 TPEX 取消 marker：{exc}")
            QMessageBox.critical(
                self,
                "背景任務啟動失敗",
                f"無法準備合作式取消控制檔：{self._tpex_cancel_file}\n{exc}",
            )
            return
        if not self._write_tpex_background_status(initial_status):
            self.tpex_background_btn.setEnabled(True)
            self.tpex_background_btn.setText("背景補齊 TPEX + 技術指標")
            QMessageBox.critical(
                self,
                "背景任務啟動失敗",
                "無法建立 TPEX 背景任務狀態檔，為避免任務進度無法追蹤，本次未啟動背景程序。",
            )
            return

        env = os.environ.copy()
        env["DATA_ROOT"] = str(self.update_service.config.data_root)
        env["OUTPUT_ROOT"] = str(self.update_service.config.output_root)
        env["PROFILE"] = str(self.update_service.config.profile)

        cmd = [
            sys.executable,
            str(script_path),
            "--start-date",
            start_date,
            "--end-date",
            end_date,
            "--state-file",
            str(self.tpex_refresh_state_file),
            "--cancel-file",
            str(self._tpex_cancel_file),
            "--delay-seconds",
            "1.0",
            "--sync-sqlite",
        ]
        creationflags = 0
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            creationflags = subprocess.CREATE_NO_WINDOW

        try:
            self._log("開始啟動 TPEX 背景補齊流程（含 SQLite 同步與技術指標增量檢查）")
            self._tpex_background_process = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
                creationflags=creationflags,
            )
            self._log(
                f"TPEX 背景任務已啟動，PID={self._tpex_background_process.pid}，可點『檢查背景任務狀態』查看進度。"
            )
        except Exception as exc:
            self.tpex_background_btn.setEnabled(True)
            self.tpex_background_btn.setText("背景補齊 TPEX + 技術指標")
            error_msg = f"背景任務啟動失敗：{exc}"
            self._write_tpex_background_status({"status": "failed", "message": error_msg})
            QMessageBox.critical(self, "背景任務啟動失敗", error_msg)

    def _show_tpex_background_status(self):
        """讀取並顯示背景任務 JSON 狀態。"""
        self._observe_tpex_background_process()
        if not self.tpex_refresh_state_file.exists():
            self._set_tpex_background_status_label("not_started", level="warning")
            QMessageBox.information(self, "背景任務狀態", "目前尚未啟動 TPEX 背景補齊任務。")
            return

        try:
            raw = json.loads(self.tpex_refresh_state_file.read_text(encoding="utf-8"))
            lines = [
                f"狀態：{raw.get('status', 'unknown')}",
                f"啟動時間：{raw.get('started_at', '-')}",
                f"最後更新：{raw.get('updated_at', '-')}",
                f"區間：{raw.get('start_date', '-') or '-'} 至 {raw.get('end_date', '-') or '-'}",
                f"模式：{raw.get('mode', '-')}",
            ]

            steps = raw.get("steps", {}) or {}
            twse = steps.get("twse_daily", {})
            tpex = steps.get("tpex_daily", {})
            sqlite = steps.get("sqlite", {})
            tech = steps.get("technical", {})

            def _fmt_step(name: str, payload: Dict[str, Any]) -> str:
                return (
                    f"{name}: {payload.get('status', '-')}, "
                    f"rows={payload.get('rows', '-')}, message={payload.get('message', '-') or '-'}"
                )

            lines.append("---")
            lines.append(_fmt_step("TWSE 每日", twse))
            lines.append(_fmt_step("TPEX 每日", tpex))
            lines.append(_fmt_step("SQLite", sqlite))
            lines.append(_fmt_step("技術指標", tech))

            if raw.get("status") == "failed":
                lines.append(f"錯誤訊息：{raw.get('message', '-')}")

            status = str(raw.get("status", "unknown"))
            level = (
                "success"
                if status in {"done", "done_with_warning"}
                else "error"
                if status == "failed"
                else "warning"
                if status in {"unknown", "cancelling", "cancelled"}
                else "info"
            )
            self._set_tpex_background_status_label(
                status,
                message=str(raw.get("message", "") or ""),
                updated_at=str(raw.get("updated_at", "") or ""),
                level=level,
            )
            # 背景任務狀態與總覽時間軸共用同一組明確 artifact；查詢後立即
            # 重畫，避免使用者看到 TPEX 已完成、總覽卻仍停在舊摘要。
            self._render_data_update_timeline(self._get_data_update_timeline())

            self._log("\n".join(lines))
            QMessageBox.information(self, "背景任務狀態", "\n".join(lines))

            if raw.get("status") in {"done", "done_with_warning", "failed", "cancelled"}:
                self._invalidate_detail_cache()
                self.tpex_background_btn.setEnabled(True)
                self.tpex_background_btn.setText("背景補齊 TPEX + 技術指標")
        except Exception as exc:
            self._set_tpex_background_status_label(
                "failed",
                message=f"讀取狀態失敗：{exc}",
                level="error",
            )
            self._log(f"TPEX 背景任務狀態讀取失敗：{exc}")
            QMessageBox.critical(self, "背景任務狀態", f"讀取狀態失敗：{exc}")
    def _run_update_all(
        self,
        mode="quick",
        progress_callback=None,
        cancellation_callback=None,
    ) -> Dict[str, Any]:
        start_date, end_date = self._get_selected_date_range()
        return self._run_update_all_request(
            mode, start_date, end_date, progress_callback, cancellation_callback
        )

    def _run_update_all_request(
        self,
        mode: str,
        start_date: str,
        end_date: str,
        progress_callback=None,
        cancellation_callback=None,
    ) -> Dict[str, Any]:
        return run_update_all(
            **{
                "mode": mode,
                "start_date": start_date,
                "end_date": end_date,
                "update_service": self.update_service,
                "get_overview_status": self._get_overview_status,
                "update_tpex_daily_prices": self._update_tpex_daily_prices,
                "run_incremental_technical": self._run_incremental_technical_if_needed,
                "tpex_warning_messages": self._tpex_warning_messages,
                "progress_callback": progress_callback,
                "cancellation_callback": cancellation_callback,
            }
        )

    def _run_incremental_technical_if_needed(
        self,
        progress_callback=None,
        cancellation_callback=None,
    ) -> Dict[str, Any]:
        """Skip technical indicator calculation when the overview already shows it is current."""
        if cancellation_callback is not None and cancellation_callback():
            return {
                "success": False,
                "cancelled": True,
                "message": "已取消：技術指標計算尚未開始",
            }
        status = self._get_overview_status()
        daily_latest = self._parse_status_date(status.get("daily_data", {}).get("latest_date"))
        technical_latest = self._parse_status_date(status.get("technical_indicators", {}).get("latest_date"))
        coverage_check = getattr(self.update_service, "check_technical_indicator_latest_coverage", None)
        coverage = coverage_check() if callable(coverage_check) else None

        if isinstance(coverage, dict) and coverage.get("success") and not coverage.get("is_current", True):
            message = (
                "技術指標最新日覆蓋不足，執行增量計算："
                f"{coverage.get('covered_stock_count', 0)}/{coverage.get('eligible_stock_count', 0)}"
            )
            if progress_callback:
                progress_callback(message, 88)
            self._log(message)
        elif daily_latest is not None and technical_latest is not None and technical_latest >= daily_latest:
            message = (
                f"技術指標已是最新（{technical_latest.strftime('%Y-%m-%d')}），"
                "跳過增量計算"
            )
            if progress_callback:
                progress_callback(message, 88)
            self._log(message)
            return {
                "success": True,
                "message": message,
                "skipped": True,
                "skip_reason": "technical_indicators_current",
                "daily_latest": daily_latest.strftime("%Y-%m-%d"),
                "technical_latest": technical_latest.strftime("%Y-%m-%d"),
                "total_stocks": 0,
                "success_count": 0,
                "fail_count": 0,
                "updated_stocks": [],
                "failed_stocks": [],
            }

        indicator_kwargs: dict[str, Any] = {
            "target_stock": None,
            "force_all": False,
            "start_date": None,
            "progress_callback": progress_callback,
            "incremental_lookback_days": 120,
        }
        if cancellation_callback is not None:
            try:
                parameters = inspect.signature(
                    self.update_service.calculate_technical_indicators
                ).parameters.values()
            except (TypeError, ValueError):
                parameters = ()
            if any(
                parameter.name in {"cancel_callback", "cancellation_callback"}
                or parameter.kind is inspect.Parameter.VAR_KEYWORD
                for parameter in parameters
            ):
                indicator_kwargs["cancel_callback"] = cancellation_callback
        return self.update_service.calculate_technical_indicators(**indicator_kwargs)

    @staticmethod
    def _parse_status_date(value: Any) -> Optional[datetime]:
        if value is None:
            return None
        value_str = str(value).strip()
        if not value_str or value_str.lower() in {"nan", "nat", "none"}:
            return None
        for fmt in ("%Y-%m-%d", "%Y%m%d"):
            try:
                return datetime.strptime(value_str[:10] if fmt == "%Y-%m-%d" else value_str[:8], fmt)
            except ValueError:
                continue
        return None

    @staticmethod
    def _tpex_warning_messages(result: Dict[str, Any]) -> list[str]:
        return tpex_warning_messages(result)

    def _run_safe_update_all(
        self,
        progress_callback=None,
        cancellation_callback=None,
    ) -> Dict[str, Any]:
        """執行保守的一鍵安全更新流程，供 UI worker 與測試共用，保持向後相容"""
        return self._run_update_all(
            mode="safe",
            progress_callback=progress_callback,
            cancellation_callback=cancellation_callback,
        )

    def _execute_quick_update_all(self):
        """以背景工作執行快速更新所有數據"""
        self._execute_update_all(mode="quick")

    def _execute_safe_update_all(self):
        """以背景工作執行安全更新所有數據"""
        self._execute_update_all(mode="safe")

    def _execute_update_all(self, mode="quick"):
        """以背景工作執行更新所有數據"""
        if self._reject_busy_write("全部資料更新"):
            return
        if self._reject_if_startup_market_date_unknown():
            return
        self._current_update_mode = mode
        self._active_update_operation = "快速更新" if mode == "quick" else "安全更新"
        self._active_update_start_date, self._active_update_end_date = (
            self._get_selected_date_range()
        )

        self.quick_update_all_btn.setEnabled(False)
        self.safe_update_all_btn.setEnabled(False)

        mode_name = "快速更新" if mode == "quick" else "安全更新"
        btn_text = "快速更新中..." if mode == "quick" else "安全更新中..."

        if mode == "quick":
            self.quick_update_all_btn.setText(btn_text)
        else:
            self.safe_update_all_btn.setText(btn_text)

        self._reset_progress()
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_label.setVisible(True)
        self.progress_label.setText(f"準備{mode_name}所有數據...")
        self._render_manual_update_summary(
            "running",
            message=f"準備{mode_name}所有數據…",
            progress=0,
        )
        self.log_text.clear()
        self._log(f"開始{mode_name}所有數據")

        worker = self._start_worker(
            ProgressTaskWorker(self._run_update_all, mode=mode),
            operation_kind="write",
        )
        worker.progress.connect(self._on_update_all_progress)
        worker.finished.connect(self._on_update_all_finished)
        worker.error.connect(self._on_update_all_error)
        self._attach_worker_cleanup(worker)
        worker.start()

    def _on_update_all_progress(self, message: str, progress: int):
        """更新更新流程進度"""
        mode_name = "快速更新" if getattr(self, "_current_update_mode", "quick") == "quick" else "安全更新"
        displayed = self._set_progress(message, progress)
        self._render_manual_update_summary(
            "running",
            message=message,
            progress=displayed,
        )
        if "SQLite" in message:
            self._set_sqlite_sync_status(
                {"status": "running", "source": message, "message": "正在同步"}
            )
        self._log(f"[{mode_name} {displayed}%] {message}")

    def _on_update_all_finished(self, result: Dict[str, Any]):
        """更新流程完成"""
        self._invalidate_detail_cache()
        sqlite_summary = self._set_sqlite_sync_status_from_update_all(result)
        self.quick_update_all_btn.setEnabled(True)
        self.safe_update_all_btn.setEnabled(True)
        self.quick_update_all_btn.setText("快速更新 (跳過大型合併)")
        self.safe_update_all_btn.setText("安全更新 (完整 CSV + SQLite)")
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)

        mode_name = "快速更新" if getattr(self, "_current_update_mode", "quick") == "quick" else "安全更新"

        self._render_manual_update_summary(
            "success" if result.get("success", False) else "failed",
            result=result,
        )

        if result.get("success", False):
            message = result.get("message", f"{mode_name}完成")
            warnings = result.get("warnings") or []
            if warnings:
                warning_text = "\n".join(str(warning) for warning in warnings)
                self._log(f"{message}；警告：{warning_text}")
                QMessageBox.warning(
                    self,
                    f"{mode_name}完成但有警告",
                    f"{message}\n\n{sqlite_summary}\n\n警告：\n{warning_text}",
                )
            else:
                self._log(message)
                QMessageBox.information(
                    self,
                    f"{mode_name}完成",
                    f"{message}\n\n{sqlite_summary}",
                )
            self._check_data_status()
            return

        failed_step = result.get("failed_step", "未知步驟")
        message = result.get("message", f"{mode_name}失敗")
        warnings = result.get("warnings") or []
        display_message = message
        if warnings:
            display_message = f"{message}\n\n警告：\n" + "\n".join(str(warning) for warning in warnings)
        display_message = f"{display_message}\n\n{sqlite_summary}"
        self._log(f"{mode_name}失敗：{failed_step} - {message}", error=True)
        QMessageBox.warning(self, f"{mode_name}未完成", f"{failed_step} 失敗：\n{display_message}")
        # 失敗也可能已經提交部分 CSV／SQLite；完成後重新讀取，避免卡片
        # 繼續顯示上一輪成功數字而掩蓋本輪實際 partial write。
        self._check_data_status()

    def _on_update_all_error(self, error_msg: str):
        """更新流程出錯"""
        self._invalidate_detail_cache()
        self.quick_update_all_btn.setEnabled(True)
        self.safe_update_all_btn.setEnabled(True)
        self.quick_update_all_btn.setText("快速更新 (跳過大型合併)")
        self.safe_update_all_btn.setText("安全更新 (完整 CSV + SQLite)")
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)

        mode_name = "快速更新" if getattr(self, "_current_update_mode", "quick") == "quick" else "安全更新"
        self._render_manual_update_summary("error", message=error_msg)
        self._log(f"{mode_name}錯誤：{error_msg}", error=True)

        error_display = error_msg
        if len(error_display) > 500:
            error_display = error_display[:500] + "\n\n（錯誤訊息過長，已截斷，請查看日誌獲取完整訊息）"
        QMessageBox.critical(self, f"{mode_name}失敗", error_display)
        self._check_data_status()

    def _execute_update(self):
        """執行數據更新"""
        if self._reject_busy_write("單一資料來源更新"):
            return
        if self._reject_if_startup_market_date_unknown():
            return
        # 獲取更新類型
        update_type = None
        if self.daily_radio.isChecked():
            update_type = 'daily'
        elif self.market_radio.isChecked():
            update_type = 'market'
        elif self.industry_radio.isChecked():
            update_type = 'industry'
        elif self.broker_branch_radio.isChecked():
            update_type = 'broker_branch'

        self._active_update_type = update_type
        self._active_update_operation = self._get_update_type_name(str(update_type))

        # 獲取查找範圍（與快速／安全更新一致，採工作日區間）
        start_date, end_date = self._get_selected_date_range()
        lookback_days = self.lookback_days.value()
        self._active_update_start_date = start_date
        self._active_update_end_date = end_date

        # 禁用按鈕
        current_update_btn = getattr(self, f"{update_type}_update_btn", None)
        if current_update_btn:
            current_update_btn.setEnabled(False)
            current_update_btn.setText("更新中...")

        # 顯示進度條
        self._reset_progress()
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_label.setVisible(True)
        self.progress_label.setText(f"正在更新{self._get_update_type_name(update_type)}...")
        self._render_manual_update_summary(
            "running",
            message=f"正在更新{self._get_update_type_name(update_type)}…",
            progress=0,
        )

        # 清空日誌
        self.log_text.clear()
        self._log(f"開始更新 {self._get_update_type_name(update_type)}")
        self._log(f"查找範圍：{start_date} 至 {end_date}（最近 {lookback_days} 個工作日）")
        self._log(f"說明：系統會在該範圍內查找缺失的日期並下載，合併時會合併所有數據")

        # 創建 Worker 任務
        def update_task(progress_callback=None, cancel_callback=None):
            import logging
            logger = logging.getLogger(__name__)
            try:
                logger.info(f"[UpdateView] 開始執行更新任務: update_type={update_type}")
                request = SourceUpdateRequest(str(update_type), start_date, end_date)
                result = request.execute(
                    self.update_service,
                    update_tpex_daily_prices=self._update_tpex_daily_prices,
                    tpex_warning_messages=self._tpex_warning_messages,
                    progress_callback=progress_callback,
                    cancellation_callback=cancel_callback,
                )
                logger.info(f"[UpdateView] 更新任務完成: success={result.get('success', False)}")
                return result
            except Exception as e:
                import traceback
                error_msg = f"更新任務執行時發生異常: {str(e)}\n{traceback.format_exc()}"
                logger.error(f"[UpdateView] {error_msg}")
                # ✅ 不要 raise，讓 Worker 的異常處理機制處理
                raise

        worker = self._start_worker(
            ProgressTaskWorker(update_task),
            operation_kind="write",
        )
        worker.progress.connect(self._on_update_progress)
        worker.finished.connect(self._on_update_finished)
        worker.error.connect(self._on_update_error)
        self._attach_worker_cleanup(worker)
        worker.start()

    def _on_update_progress(self, message: str, percentage: int):
        """更新進度回調"""
        displayed = self._set_progress(message, percentage)
        self._render_manual_update_summary(
            "running",
            message=message,
            progress=displayed,
        )
        if "SQLite" in message:
            self._set_sqlite_sync_status(
                {"status": "running", "source": message, "message": "正在同步"}
            )
        # 只在有實際進度變更時才記錄，避免日誌過多
        if displayed % 10 == 0 or displayed == 100:
            self._log(f"[進度 {displayed}%] {message}")

    def _on_update_finished(self, result: Dict[str, Any]):
        """更新完成"""
        self._invalidate_detail_cache()
        sqlite_summary = self._set_sqlite_sync_status(result.get("sqlite_sync"))
        # 恢復按鈕
        active_type = getattr(self, "_active_update_type", "daily")
        current_update_btn = getattr(self, f"{active_type}_update_btn", None)
        if current_update_btn:
            current_update_btn.setEnabled(True)
            current_update_btn.setText("手動下載此資料源")

        # 隱藏進度條
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)

        self._render_manual_update_summary(
            "success" if result.get("success", False) else "failed",
            result=result,
        )

        # 顯示結果
        if result.get('success', False):
            message = result.get('message', '更新完成')
            updated_dates = result.get('updated_dates', [])
            failed_dates = result.get('failed_dates', [])
            warnings = result.get('warnings', [])

            self._log(f"更新完成：{message}")
            if updated_dates:
                self._log(f"成功更新日期：{len(updated_dates)} 個")
            if failed_dates:
                self._log(f"失敗日期：{len(failed_dates)} 個")
            for warning in warnings:
                self._log(f"警告：{warning}")

            display_message = message
            if warnings:
                display_message = f"{message}\n\n警告：\n" + "\n".join(warnings)
            display_message = f"{display_message}\n\n{sqlite_summary}"

            QMessageBox.information(self, "更新完成", display_message)

            # 自動刷新數據狀態
            self._check_data_status()
        else:
            message = result.get('message', '更新失敗')
            warnings = result.get('warnings', [])
            if warnings:
                message = f"{message}\n\n警告：\n" + "\n".join(str(warning) for warning in warnings)
            message = f"{message}\n\n{sqlite_summary}"
            self._log(f"更新失敗：{message}", error=True)
            QMessageBox.warning(self, "更新未完整", message)
            self._check_data_status()

    def _on_update_error(self, error_msg: str):
        """更新出錯"""
        self._invalidate_detail_cache()
        # 恢復按鈕
        active_type = getattr(self, "_active_update_type", "daily")
        current_update_btn = getattr(self, f"{active_type}_update_btn", None)
        if current_update_btn:
            current_update_btn.setEnabled(True)
            current_update_btn.setText("手動下載此資料源")

        # 隱藏進度條
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)

        self._render_manual_update_summary("error", message=error_msg)

        # 顯示錯誤
        self._log(f"錯誤：{error_msg}", error=True)
        QMessageBox.critical(self, "更新失敗", f"數據更新失敗：\n{error_msg}")
        self._check_data_status()

    def _get_update_type_name(self, update_type: str) -> str:
        """獲取更新類型名稱"""
        return get_update_type_name(update_type)

    def _execute_merge(self):
        """執行數據合併（增量合併）"""
        if self._reject_busy_write("合併每日資料"):
            return
        # 確認對話框
        reply = QMessageBox.question(
            self,
            "確認合併",
            "確定要合併每日股票數據嗎？\n這將把 daily_price/ 目錄中的新 CSV 文件合併到 stock_data_whole.csv\n（只合併新數據，不會重新合併已有數據）",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply != QMessageBox.Yes:
            return

        self._do_merge(force_all=False)

    def _execute_force_merge(self):
        """執行強制重新合併所有數據"""
        if self._reject_busy_write("強制合併每日資料"):
            return
        data_root = (
            getattr(getattr(self.update_service, "config", None), "data_root", None)
            or getattr(getattr(self, "config", None), "data_root", None)
            or "{DATA_ROOT}"
        )
        msg_box = QMessageBox(self)
        msg_box.setIcon(QMessageBox.Warning)
        msg_box.setWindowTitle("確認強制合併")
        msg_box.setText("強制重新合併會重建股價合併 CSV，並同步可用日檔。")
        msg_box.setInformativeText(
            "此操作會重新讀取日檔並逐鍵同步 SQLite，可能需要較長時間；不會重建索引。"
            f"\n\n不會修改或刪除 {data_root} 底下的 raw CSV 原始檔案。"
            "\n\n建議在執行前確認近期備份狀態；若只是測試取消流程，請按「取消」。"
        )
        cancel_button = msg_box.addButton("取消", QMessageBox.RejectRole)
        confirm_button = msg_box.addButton("確認強制合併", QMessageBox.DestructiveRole)
        msg_box.setDefaultButton(cancel_button)
        msg_box.exec()
        if msg_box.clickedButton() is not confirm_button:
            return

        self._do_merge(force_all=True)

    def _do_merge(self, force_all: bool = False):
        """執行合併操作（內部方法）"""
        if self._reject_busy_write("強制合併每日資料" if force_all else "合併每日資料"):
            return
        self._active_update_operation = "強制重新合併每日股價" if force_all else "合併每日股價"
        self._active_update_start_date = ""
        self._active_update_end_date = ""
        # 禁用按鈕
        if force_all:
            self.force_merge_btn.setEnabled(False)
            self.force_merge_btn.setText("強制合併中...")
        else:
            self.merge_btn.setEnabled(False)
            self.merge_btn.setText("合併中...")

        # 顯示進度條
        self._reset_progress()
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_label.setVisible(True)
        if force_all:
            self.progress_label.setText("正在強制重新合併所有每日股票數據...")
            self._render_manual_update_summary("running", message="正在強制重新合併每日股價…", progress=0)
        else:
            self.progress_label.setText("正在合併每日股票數據...")
            self._render_manual_update_summary("running", message="正在合併每日股價…", progress=0)

        # 清空日誌
        self.log_text.clear()
        if force_all:
            self._log("開始強制重新合併所有每日股票數據")
        else:
            self._log("開始合併每日股票數據（增量模式）")

        # 創建 Worker 任務
        def merge_task(progress_callback=None, cancel_callback=None):
            import logging
            logger = logging.getLogger(__name__)
            try:
                logger.info(f"[UpdateView] 開始執行合併任務: force_all={force_all}")
                result = run_daily_merge_and_sync(
                    self.update_service,
                    force_all=force_all,
                    progress_callback=progress_callback,
                    cancellation_callback=cancel_callback,
                )
                logger.info(f"[UpdateView] 合併任務完成: success={result.get('success', False)}")
                return result
            except Exception as e:
                import traceback
                error_msg = f"合併任務執行時發生異常: {str(e)}\n{traceback.format_exc()}"
                logger.error(f"[UpdateView] {error_msg}")
                # ✅ 不要 raise，讓 Worker 的異常處理機制處理
                raise

        worker = self._start_worker(ProgressTaskWorker(merge_task), operation_kind="write")
        if hasattr(worker, "progress"):
            worker.progress.connect(self._on_merge_progress)
        worker.finished.connect(self._on_merge_finished)
        worker.error.connect(self._on_merge_error)
        self._attach_worker_cleanup(worker)
        worker.start()

    def _on_merge_progress(self, message: str, progress: int):
        """每日資料合併進度更新。"""

        displayed = self._set_progress(message, progress)
        self._render_manual_update_summary("running", message=message, progress=displayed)
        self._log(f"[每日合併 {displayed}%] {message}")

    def _on_merge_finished(self, result: Dict[str, Any]):
        """合併完成"""
        self._invalidate_detail_cache()
        if result.get("sqlite_sync") is not None:
            self._set_sqlite_sync_status(result.get("sqlite_sync"))
        # 恢復按鈕
        self.merge_btn.setEnabled(True)
        self.merge_btn.setText("合併每日股價")
        self.force_merge_btn.setEnabled(True)
        self.force_merge_btn.setText("強制重新合併所有每日股價")

        # 隱藏進度條
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        self._render_manual_update_summary(
            "success" if result.get("success", False) else "failed",
            result=result,
        )

        # 顯示結果
        if result.get('success', False):
            message = result.get('message', '合併完成')
            total_records = result.get('total_records', 0)
            merged_files = result.get('merged_files', 0)
            no_op = bool(result.get("no_op"))

            self._log(f"{'無需合併' if no_op else '合併完成'}：{message}")
            if no_op:
                self._log("本次沒有新資料，未建立新的整合檔備份。")
            if total_records > 0:
                self._log(f"總記錄數：{total_records:,}")
            if merged_files > 0:
                self._log(f"合併文件數：{merged_files}")

            QMessageBox.information(
                self,
                "資料已是最新" if no_op else "合併完成",
                (
                    f"{message}\n總記錄數：{total_records:,}\n"
                    "本次沒有新資料，未建立新的整合檔備份。"
                    if no_op
                    else f"{message}\n總記錄數：{total_records:,}"
                ),
            )

            # 自動刷新數據狀態
            self._check_data_status()
        else:
            message = result.get('message', '合併失敗')
            self._log(f"合併失敗：{message}", error=True)
            QMessageBox.warning(self, "合併失敗", message)

    def _on_merge_error(self, error_msg: str):
        """合併出錯"""
        self._invalidate_detail_cache()
        import logging
        logger = logging.getLogger(__name__)

        # ✅ 記錄錯誤
        logger.error(f"[UpdateView] 合併數據時發生錯誤: {error_msg}")

        # 恢復按鈕
        self.merge_btn.setEnabled(True)
        self.merge_btn.setText("合併每日股價")
        self.force_merge_btn.setEnabled(True)
        self.force_merge_btn.setText("強制重新合併所有每日股價")

        # 隱藏進度條
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        self._render_manual_update_summary("error", message=error_msg)

        # 顯示錯誤
        self._log(f"錯誤：{error_msg}", error=True)

        # ✅ 顯示更友好的錯誤訊息
        error_display = error_msg
        if len(error_msg) > 500:
            error_display = error_msg[:500] + "\n\n（錯誤訊息過長，已截斷，請查看日誌獲取完整信息）"

        QMessageBox.critical(
            self,
            "合併失敗",
            f"數據合併失敗：\n\n{error_display}\n\n請查看日誌獲取詳細信息。"
        )

    def _execute_merge_broker_branch(self):
        """執行券商分點資料合併"""
        if self._reject_busy_write("合併券商分點資料"):
            return
        # 確認對話框
        reply = QMessageBox.question(
            self,
            "確認合併",
            "確定要合併券商分點資料嗎？\n這將把各分點的 daily/ 目錄中的新 CSV 文件合併到 meta/merged.csv\n（只合併新數據，不會重新合併已有數據）",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply != QMessageBox.Yes:
            return

        self._active_update_operation = "合併券商分點"
        self._active_update_start_date = ""
        self._active_update_end_date = ""

        # 禁用按鈕
        self.merge_broker_branch_btn.setEnabled(False)
        self.merge_broker_branch_btn.setText("合併中...")

        # 顯示進度條
        self._reset_progress()
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_label.setVisible(True)
        self.progress_label.setText("正在合併券商分點資料...")
        self._render_manual_update_summary("running", message="正在合併券商分點資料…", progress=0)

        # 清空日誌
        self.log_text.clear()
        self._log("開始合併券商分點資料（增量模式）")

        # 創建 Worker 任務
        def merge_task(progress_callback=None, cancel_callback=None):
            import logging
            logger = logging.getLogger(__name__)
            try:
                logger.info(f"[UpdateView] 開始執行券商分點資料合併任務")
                result = run_broker_branch_merge_and_sync(
                    self.update_service,
                    progress_callback=progress_callback,
                    cancellation_callback=cancel_callback,
                )
                logger.info(f"[UpdateView] 券商分點資料合併任務完成: success={result.get('success', False)}")
                return result
            except Exception as e:
                import traceback
                error_msg = f"券商分點資料合併任務執行時發生異常: {str(e)}\n{traceback.format_exc()}"
                logger.error(f"[UpdateView] {error_msg}")
                raise

        worker = self._start_worker(ProgressTaskWorker(merge_task), operation_kind="write")
        if hasattr(worker, "progress"):
            worker.progress.connect(self._on_merge_broker_branch_progress)
        worker.finished.connect(self._on_merge_broker_branch_finished)
        worker.error.connect(self._on_merge_broker_branch_error)
        self._attach_worker_cleanup(worker)
        worker.start()

    def _on_merge_broker_branch_progress(self, message: str, progress: int):
        """券商分點合併進度更新。"""

        displayed = self._set_progress(message, progress)
        self._render_manual_update_summary("running", message=message, progress=displayed)
        self._log(f"[券商分點合併 {displayed}%] {message}")

    def _on_merge_broker_branch_finished(self, result: Dict[str, Any]):
        """券商分點資料合併完成"""
        self._invalidate_detail_cache()
        if result.get("sqlite_sync") is not None:
            self._set_sqlite_sync_status(result.get("sqlite_sync"))
        # 恢復按鈕
        self.merge_broker_branch_btn.setEnabled(True)
        self.merge_broker_branch_btn.setText("合併券商分點")

        # 隱藏進度條
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        self._render_manual_update_summary(
            "success" if result.get("success", False) else "failed",
            result=result,
        )

            # 顯示結果
        if result.get('success', False):
            message = result.get('message', '合併完成')
            merged_branches = result.get('merged_branches', [])
            new_records = result.get('new_records', 0)
            total_records = result.get('total_records', 0)
            date_range = result.get('date_range', {})

            self._log(f"合併完成：{message}")
            if merged_branches:
                self._log(f"成功合併的分點：{len(merged_branches)} 個")
            if new_records > 0:
                self._log(f"新增記錄數：{new_records:,}")
            if total_records > 0:
                self._log(f"總記錄數：{total_records:,}")

            # 構建詳細訊息
            detail_message = f"{message}\n\n成功合併分點：{len(merged_branches)} 個\n新增記錄：{new_records:,}\n總記錄：{total_records:,}"
            if date_range.get('start_date') and date_range.get('end_date'):
                detail_message += f"\n\n日期範圍：{date_range['start_date']} 至 {date_range['end_date']}"
                detail_message += f"\n最新日期：{date_range['end_date']}"

            QMessageBox.information(
                self,
                "券商分點資料合併完成",
                detail_message
            )

            # 自動刷新數據狀態
            self._check_data_status()
        else:
            message = result.get('message', '合併失敗')
            self._log(f"合併失敗：{message}", error=True)
            QMessageBox.warning(self, "合併失敗", message)

    def _on_merge_broker_branch_error(self, error_msg: str):
        """券商分點資料合併出錯"""
        self._invalidate_detail_cache()
        # 恢復按鈕
        self.merge_broker_branch_btn.setEnabled(True)
        self.merge_broker_branch_btn.setText("合併券商分點")

        # 隱藏進度條
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        self._render_manual_update_summary("error", message=error_msg)

        # 顯示錯誤
        self._log(f"錯誤：{error_msg}", error=True)

        # 顯示友好的錯誤訊息
        error_display = error_msg
        if len(error_msg) > 500:
            error_display = error_msg[:500] + "\n\n（錯誤訊息過長，已截斷，請查看日誌獲取完整信息）"

        QMessageBox.critical(
            self,
            "合併失敗",
            f"券商分點資料合併失敗：\n\n{error_display}\n\n請查看日誌獲取詳細信息。"
        )

    def _set_log_expanded(self, expanded: bool) -> None:
        self.log_toggle.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        self.log_group.setVisible(expanded and not self.log_toggle.isHidden())

    def _log(self, message: str, *, error: bool = False) -> None:
        """添加日誌"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.log_text.append(f"[{timestamp}] {message}")
        if error:
            self.log_toggle.setChecked(True)

    def _execute_calculate_technical_indicators(self):
        """執行技術指標計算"""
        if self._reject_busy_write("技術指標計算"):
            return
        # 獲取計算模式
        force_all = self.tech_force_all_radio.isChecked()

        # 獲取股票代號（如果指定）
        target_stock = self.tech_stock_input.text().strip()
        if not target_stock:
            target_stock = None

        # 確認對話框
        if force_all:
            reply = QMessageBox.question(
                self,
                "確認計算",
                "確定要強制全量更新技術指標嗎？\n\n"
                "這將重新計算所有股票的技術指標，可能需要較長時間。\n\n"
                "建議：只有在需要完全重建指標時才使用此功能。",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
        else:
            reply = QMessageBox.question(
                self,
                "確認計算",
                f"確定要計算技術指標嗎？\n\n"
                f"模式：增量更新（只計算新數據）\n"
                f"{'股票：' + target_stock if target_stock else '股票：全部'}",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes
            )

        if reply != QMessageBox.Yes:
            return

        self._active_update_operation = "計算技術指標"
        self._active_update_start_date = ""
        self._active_update_end_date = ""

        # 禁用按鈕
        self.calculate_tech_btn.setEnabled(False)
        self.calculate_tech_btn.setText("計算中...")

        # 顯示進度條
        self._reset_progress()
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_label.setVisible(True)
        self.progress_label.setText("準備開始計算技術指標...")

        # 清空日誌
        self.log_text.clear()
        mode_text = "強制全量更新" if force_all else "增量更新"
        stock_text = f"股票：{target_stock}" if target_stock else "股票：全部"
        self._render_manual_update_summary(
            "running",
            message=f"正在計算技術指標（{mode_text}，{stock_text}）…",
            progress=0,
        )
        self._log(f"開始計算技術指標（{mode_text}，{stock_text}）")

        # 創建 Worker 任務（使用 ProgressTaskWorker 支持進度回調）
        def calculate_task(progress_callback=None, cancel_callback=None):
            """技術指標計算任務（支持進度回調）"""
            import logging
            logger = logging.getLogger(__name__)
            try:
                logger.info(f"[UpdateView] 開始執行技術指標計算任務: target_stock={target_stock}, force_all={force_all}")
                indicator_kwargs: dict[str, Any] = {
                    "target_stock": target_stock,
                    "force_all": force_all,
                    "start_date": None,
                    "progress_callback": progress_callback,
                }
                if cancel_callback is not None:
                    try:
                        parameters = inspect.signature(
                            self.update_service.calculate_technical_indicators
                        ).parameters.values()
                    except (TypeError, ValueError):
                        parameters = ()
                    if any(
                        parameter.name in {"cancel_callback", "cancellation_callback"}
                        or parameter.kind is inspect.Parameter.VAR_KEYWORD
                        for parameter in parameters
                    ):
                        indicator_kwargs["cancel_callback"] = cancel_callback
                result = self.update_service.calculate_technical_indicators(
                    **indicator_kwargs
                )
                logger.info(f"[UpdateView] 技術指標計算任務完成: success={result.get('success', False)}")
                return result
            except Exception as e:
                import traceback
                error_msg = f"技術指標計算任務執行時發生異常: {str(e)}\n{traceback.format_exc()}"
                logger.error(f"[UpdateView] {error_msg}")
                raise

        worker = self._start_worker(
            ProgressTaskWorker(calculate_task),
            operation_kind="write",
        )
        worker.progress.connect(self._on_tech_progress)
        worker.finished.connect(self._on_tech_calculate_finished)
        worker.error.connect(self._on_tech_calculate_error)
        self._attach_worker_cleanup(worker)
        worker.start()

    def _on_tech_progress(self, message: str, progress: int):
        """技術指標計算進度更新"""
        displayed = self._set_progress(message, progress)
        self._render_manual_update_summary("running", message=message, progress=displayed)
        self._log(f"[進度 {displayed}%] {message}")

    def _on_tech_calculate_finished(self, result: Dict[str, Any]):
        """技術指標計算完成"""
        self._invalidate_detail_cache()
        # 恢復按鈕
        self.calculate_tech_btn.setEnabled(True)
        self.calculate_tech_btn.setText("計算技術指標")

        # 隱藏進度條
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        self._render_manual_update_summary(
            "success" if result.get("success", False) else "failed",
            result=result,
        )

        # 顯示結果
        if result.get('success', False):
            message = result.get('message', '計算完成')
            total_stocks = result.get('total_stocks', 0)
            success_count = result.get('success_count', 0)
            fail_count = result.get('fail_count', 0)
            insufficient_count = result.get('insufficient_data_count', 0)
            updated_stocks = result.get('updated_stocks', [])
            failed_stocks = result.get('failed_stocks', [])

            self._log(f"計算完成：{message}")
            if updated_stocks:
                self._log(f"成功更新的股票：{len(updated_stocks)} 檔")
                if len(updated_stocks) <= 10:
                    self._log(f"股票列表：{', '.join(updated_stocks)}")
            if failed_stocks:
                self._log(f"失敗的股票：{len(failed_stocks)} 檔")
                if len(failed_stocks) <= 10:
                    self._log(f"股票列表：{', '.join(failed_stocks)}")

            # 顯示詳細結果對話框
            detail_message = (
                f"技術指標計算完成\n\n"
                f"總處理股票數：{total_stocks}\n"
                f"成功處理數：{success_count}\n"
                f"失敗數：{fail_count}\n"
                f"數據不足股票數：{insufficient_count}\n"
                f"處理數據日期範圍：{result.get('start_date', '未知')} 至 {result.get('end_date', '未知')}"
            )

            QMessageBox.information(self, "計算完成", detail_message)
            self._check_source_detail("technical", force=True)
            self._check_data_status()
        else:
            message = result.get('message', '計算失敗')
            self._log(f"計算失敗：{message}", error=True)
            QMessageBox.warning(self, "計算失敗", message)
            self._check_source_detail("technical", force=True)

    def _on_tech_calculate_error(self, error_msg: str):
        """技術指標計算出錯"""
        self._invalidate_detail_cache()
        # 恢復按鈕
        self.calculate_tech_btn.setEnabled(True)
        self.calculate_tech_btn.setText("計算技術指標")

        # 隱藏進度條
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        self._render_manual_update_summary("error", message=error_msg)

        # 顯示錯誤
        self._log(f"錯誤：{error_msg}", error=True)

        # 顯示友好的錯誤訊息
        error_display = error_msg
        if len(error_msg) > 500:
            error_display = error_msg[:500] + "\n\n（錯誤訊息過長，已截斷，請查看日誌獲取完整信息）"

        QMessageBox.critical(
            self,
            "計算失敗",
            f"技術指標計算失敗：\n\n{error_display}\n\n請查看日誌獲取詳細信息。"
        )

    def _execute_export_csv(self, source: str):
        """執行 CSV 匯出邏輯（支援範圍選擇與非同步處理）"""
        if self._reject_busy_write("CSV 匯出"):
            return
        table_mapping = {
            "daily": "daily_prices",
            "market": "market_indices",
            "industry": "industry_indices",
            "broker_branch": "broker_flows",
            "technical": "technical_indicators",
        }

        table_name = table_mapping.get(source)
        if not table_name:
            QMessageBox.warning(self, "警告", f"未知的匯出來源：{source}")
            return

        # 1. 取得 UI 設定日期範圍並彈出選擇對話框
        start_date, end_date = self._get_selected_date_range()

        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("匯出 CSV 範圍選擇")
        msg_box.setText("請選擇要匯出的資料日期範圍：")
        msg_box.setInformativeText(
            f"目前的 UI 設定範圍：{start_date} 至 {end_date}\n\n"
            f"點選「最近範圍」將只匯出此區間資料。\n"
            f"點選「全部歷史」將匯出該資料表內的所有歷史資料。"
        )

        btn_range = msg_box.addButton("最近範圍", QMessageBox.ButtonRole.YesRole)
        btn_all = msg_box.addButton("全部歷史", QMessageBox.ButtonRole.NoRole)
        btn_cancel = msg_box.addButton("取消", QMessageBox.ButtonRole.RejectRole)

        msg_box.exec()

        if msg_box.clickedButton() == btn_cancel:
            return
        elif msg_box.clickedButton() == btn_range:
            s_date, e_date = start_date, end_date
        else:
            s_date, e_date = None, None

        # 2. 選擇檔案儲存路徑
        import os
        from pathlib import Path

        export_date = datetime.now().strftime("%Y%m%d")
        default_filename = f"{table_name}_export_{export_date}.csv"

        # 預設儲存於 config 的 data_root 或是 專案根目錄/exports
        default_dir = getattr(self.update_service.config, "data_root", Path.cwd())
        default_path = Path(default_dir) / default_filename

        from PySide6.QtWidgets import QFileDialog
        file_path_str, _ = QFileDialog.getSaveFileName(
            self,
            "選擇儲存的 CSV 檔案",
            str(default_path),
            "CSV 檔案 (*.csv)"
        )

        if not file_path_str:
            return

        target_path = Path(file_path_str)

        # 3. 啟動背景 Worker 執行匯出
        self._reset_progress()
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_label.setVisible(True)
        self.progress_label.setText(f"正在匯出 {table_name} 資料至 CSV...")
        self._log(f"開始匯出 {table_name} 資料至 {target_path}")

        def export_task(progress_callback=None, cancel_callback=None):
            kwargs: dict[str, Any] = {
                "table_name": table_name,
                "target_path": target_path,
                "start_date": s_date,
                "end_date": e_date,
            }
            if cancel_callback is not None:
                try:
                    parameters = inspect.signature(self.update_service.export_table_to_csv).parameters.values()
                except (TypeError, ValueError):
                    parameters = ()
                if any(
                    parameter.name in {"cancel_callback", "cancellation_callback"}
                    or parameter.kind is inspect.Parameter.VAR_KEYWORD
                    for parameter in parameters
                ):
                    kwargs["cancel_callback"] = cancel_callback
            if progress_callback is not None:
                try:
                    parameters = inspect.signature(self.update_service.export_table_to_csv).parameters.values()
                except (TypeError, ValueError):
                    parameters = ()
                if any(
                    parameter.name == "progress_callback"
                    or parameter.kind is inspect.Parameter.VAR_KEYWORD
                    for parameter in parameters
                ):
                    kwargs["progress_callback"] = progress_callback
            return self.update_service.export_table_to_csv(**kwargs)

        worker = self._start_worker(ProgressTaskWorker(export_task), operation_kind="write")
        if hasattr(worker, "progress"):
            worker.progress.connect(self._on_export_progress)

        def on_export_finished(result: Dict[str, Any]):
            self.progress_bar.setVisible(False)
            self.progress_label.setVisible(False)
            if result.get("success", False):
                msg = result.get("message", "匯出成功")
                self._log(f"匯出成功：{msg}")
                QMessageBox.information(self, "匯出完成", msg)
            else:
                msg = result.get("message", "匯出失敗")
                self._log(f"匯出失敗：{msg}", error=True)
                QMessageBox.warning(self, "匯出失敗", msg)

        def on_export_error(error_msg: str):
            self.progress_bar.setVisible(False)
            self.progress_label.setVisible(False)
            self._log(f"匯出出錯：{error_msg}", error=True)
            QMessageBox.critical(self, "匯出失敗", f"匯出過程發生錯誤：\n{error_msg}")

        worker.finished.connect(on_export_finished)
        worker.error.connect(on_export_error)
        self._attach_worker_cleanup(worker)
        worker.start()

    def _on_export_progress(self, message: str, progress: int):
        """CSV 匯出進度更新。"""

        displayed = self._set_progress(message, progress)
        self._log(f"[CSV 匯出 {displayed}%] {message}")

    def closeEvent(self, event):
        """關閉事件"""
        if not self.request_cooperative_shutdown():
            self._log("已送出合作式取消；背景工作結束後才可關閉資料更新頁。")
            event.ignore()
            return
        event.accept()
