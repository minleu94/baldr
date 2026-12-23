"""04 綜合選股｜自訂篩選工作區（四維統一條件積木、一鍵範本、草稿態與雙層分離漏斗）。"""
from __future__ import annotations

from decimal import Decimal
import os
from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app_module.screener_custom_engine import (
    CustomScreenerQueryResult,
    DataUniverseStats,
    EliminationStep,
    FilterCriterionSpec,
    ScreenerResultRow,
    query_latest_screener_snapshot_date,
    run_custom_screener_query,
)
from app_module.screener_preset_store import (
    ScreenerPresetRecord,
    default_screener_preset_path,
    delete_screener_preset,
    load_screener_presets,
    save_screener_preset,
    validate_preset_criteria,
)
from app_module.ui_visual_readonly_service import resolve_twstock_db_path
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel
from ui_qt.widgets.empty_state_card import EmptyStateCard
from ui_qt.widgets.table_delegates import NumericTableDelegate
from ui_qt.workers.task_worker import TaskWorker


def _resolve_default_db_path() -> Path:
    return resolve_twstock_db_path()


class FilterCriterionRow(QWidget):
    """統一單條條件元件：[勾選框] 指標名稱 | 運算子下拉 | 數值輸入框 [尾碼單位]。"""

    changed = Signal()

    def __init__(
        self,
        *,
        key: str,
        dimension: str,
        label: str,
        mode: str = "numeric",  # "numeric" | "choice" | "flag"
        default_op: str = ">=",
        default_val: float = 0.0,
        default_max: float = 100.0,
        min_val: float = -99999.0,
        max_val: float = 9999999.0,
        decimals: int = 1,
        unit: str = "",
        choices: tuple[tuple[str, str], ...] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.key = key
        self.dimension = dimension
        self.label_text = label
        self.mode = mode
        self.unit = unit
        self.setObjectName(f"screenerCriterion_{key}")

        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(4)

        self.checkbox = QCheckBox(label, self)
        self.checkbox.setObjectName(f"screenerCriterionCheck_{key}")
        self.checkbox.setStyleSheet(f"QCheckBox {{ color: {MIDNIGHT_ANALYST.text_primary}; }}")
        self.checkbox.stateChanged.connect(self._on_changed)
        row.addWidget(self.checkbox, 1)

        self.op_combo: QComboBox | None = None
        self.val_spin: QDoubleSpinBox | None = None
        self.max_spin: QDoubleSpinBox | None = None
        self.tilde_label: QLabel | None = None
        self.choice_combo: QComboBox | None = None

        if mode == "numeric":
            self.op_combo = QComboBox(self)
            self.op_combo.addItem(">=", ">=")
            self.op_combo.addItem("<=", "<=")
            self.op_combo.addItem("介於", "between")
            idx = self.op_combo.findData(default_op)
            if idx >= 0:
                self.op_combo.setCurrentIndex(idx)
            self.op_combo.setFixedWidth(64)
            self.op_combo.currentIndexChanged.connect(self._sync_between_visibility)
            self.op_combo.currentIndexChanged.connect(self._on_changed)
            row.addWidget(self.op_combo)

            self.val_spin = QDoubleSpinBox(self)
            self.val_spin.setRange(min_val, max_val)
            self.val_spin.setDecimals(decimals)
            self.val_spin.setValue(default_val)
            self.val_spin.setMinimumWidth(92)
            self.val_spin.valueChanged.connect(self._on_changed)
            row.addWidget(self.val_spin)

            self.tilde_label = QLabel("~", self)
            self.max_spin = QDoubleSpinBox(self)
            self.max_spin.setRange(min_val, max_val)
            self.max_spin.setDecimals(decimals)
            self.max_spin.setValue(default_max)
            self.max_spin.setMinimumWidth(92)
            self.max_spin.valueChanged.connect(self._on_changed)
            row.addWidget(self.tilde_label)
            row.addWidget(self.max_spin)
            self._sync_between_visibility()

            if unit:
                u_lbl = QLabel(unit, self)
                u_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
                row.addWidget(u_lbl)
        elif mode == "choice":
            self.choice_combo = QComboBox(self)
            for c_key, c_label in choices:
                self.choice_combo.addItem(c_label, c_key)
            self.choice_combo.currentIndexChanged.connect(self._on_changed)
            row.addWidget(self.choice_combo)

    def _sync_between_visibility(self) -> None:
        if self.op_combo is None or self.max_spin is None or self.tilde_label is None:
            return
        is_between = self.op_combo.currentData() == "between"
        self.tilde_label.setVisible(is_between)
        self.max_spin.setVisible(is_between)

    def _on_changed(self) -> None:
        self.changed.emit()

    def set_value(self, *, checked: bool, op: str = ">=", val: float | None = None, max_val: float | None = None, choice: str | None = None) -> None:
        self.checkbox.blockSignals(True)
        self.checkbox.setChecked(checked)
        self.checkbox.blockSignals(False)
        if self.op_combo is not None:
            self.op_combo.blockSignals(True)
            idx = self.op_combo.findData(op)
            if idx >= 0:
                self.op_combo.setCurrentIndex(idx)
            self.op_combo.blockSignals(False)
            self._sync_between_visibility()
        if self.val_spin is not None and val is not None:
            self.val_spin.blockSignals(True)
            self.val_spin.setValue(val)
            self.val_spin.blockSignals(False)
        if self.max_spin is not None and max_val is not None:
            self.max_spin.blockSignals(True)
            self.max_spin.setValue(max_val)
            self.max_spin.blockSignals(False)
        if self.choice_combo is not None and choice is not None:
            self.choice_combo.blockSignals(True)
            idx = self.choice_combo.findData(choice)
            if idx >= 0:
                self.choice_combo.setCurrentIndex(idx)
            self.choice_combo.blockSignals(False)

    def to_spec(self) -> FilterCriterionSpec | None:
        if not self.checkbox.isChecked():
            return None
        if self.mode == "flag":
            return FilterCriterionSpec(self.key, self.dimension, self.label_text, "flag", unit=self.unit)
        if self.mode == "choice" and self.choice_combo is not None:
            return FilterCriterionSpec(
                self.key,
                self.dimension,
                self.label_text,
                "choice",
                choice_value=str(self.choice_combo.currentData() or ""),
            )
        op = str(self.op_combo.currentData() or ">=") if self.op_combo is not None else ">="
        val = Decimal(str(self.val_spin.value())) if self.val_spin is not None else None
        max_v = Decimal(str(self.max_spin.value())) if (self.max_spin is not None and op == "between") else None
        return FilterCriterionSpec(
            self.key,
            self.dimension,
            self.label_text,
            op,
            value=val,
            max_value=max_v,
            unit=self.unit,
        )


class DataUniverseBar(QFrame):
    """第一層｜資料母體涵蓋條（區分缺件檔數與條件不符合）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("screenerDataUniverseBar")
        self.setStyleSheet(
            f"QFrame#screenerDataUniverseBar {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; padding: 4px 8px; }}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(2)
        self.label = QLabel("資料母體：等待查詢", self)
        self.label.setObjectName("screenerDataUniverseLabel")
        self.label.setWordWrap(True)
        self.label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9.5pt; border: none;")
        layout.addWidget(self.label)

    def update_stats(self, stats: DataUniverseStats) -> None:
        parts = [
            f"全市場 {stats.total_stocks:,} 檔",
            f"具基準日價量 {stats.price_available:,} 檔",
        ]
        if stats.revenue_available is not None:
            parts.append(f"具月營收 {stats.revenue_available:,} 檔")
        if stats.chips_available is not None:
            parts.append(f"具法人籌碼 {stats.chips_available:,} 檔")
        text = " → ".join(parts)
        if stats.missing_notes:
            text += f"（{'；'.join(stats.missing_notes)}，不等於條件不符合）"
        self.label.setText(text)


class EliminationFunnelWidget(QFrame):
    """第二層｜逐條條件淘汰橫條（含歸零瓶頸高亮）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("screenerEliminationFunnel")
        self.setStyleSheet(
            f"QFrame#screenerEliminationFunnel {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(8, 6, 8, 6)
        self._layout.setSpacing(4)
        self._steps: tuple[EliminationStep, ...] = ()

    @property
    def steps(self) -> tuple[EliminationStep, ...]:
        return self._steps

    def update_steps(self, steps: tuple[EliminationStep, ...]) -> None:
        self._steps = steps
        while self._layout.count():
            item = self._layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        if not steps:
            lbl = QLabel("尚未套用篩選條件", self)
            lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; border: none;")
            self._layout.addWidget(lbl)
            return

        for step in steps:
            row_w = QWidget(self)
            row_l = QHBoxLayout(row_w)
            row_l.setContentsMargins(0, 0, 0, 0)
            row_l.setSpacing(8)
            lbl = QLabel(step.step_label, row_w)
            lbl.setFixedWidth(250)
            lbl.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.warning if step.is_bottleneck else MIDNIGHT_ANALYST.text_primary}; "
                f"font-weight: {'700' if step.is_bottleneck else '500'}; border: none;"
            )
            bar = QProgressBar(row_w)
            bar.setRange(0, 100)
            bar.setValue(max(0, min(100, int(round(float(step.pct_of_start))))))
            bar.setTextVisible(False)
            bar.setFixedHeight(10)
            bar_col = MIDNIGHT_ANALYST.warning if step.is_bottleneck else MIDNIGHT_ANALYST.accent
            bar.setStyleSheet(
                f"QProgressBar {{ background: {MIDNIGHT_ANALYST.surface_1}; border: none; border-radius: 4px; }}"
                f"QProgressBar::chunk {{ background: {bar_col}; border-radius: 4px; }}"
            )
            cnt_txt = f"{step.surviving_count:,} 檔 ({step.pct_of_start:.1f}%)"
            if step.is_bottleneck:
                cnt_txt += "  ⚠ 瓶頸條件（篩除至 0 檔）"
            cnt_lbl = QLabel(cnt_txt, row_w)
            cnt_lbl.setMinimumWidth(190)
            cnt_lbl.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.warning if step.is_bottleneck else MIDNIGHT_ANALYST.text_secondary}; "
                f"font-weight: {'700' if step.is_bottleneck else '400'}; border: none;"
            )
            row_l.addWidget(lbl)
            row_l.addWidget(bar, 1)
            row_l.addWidget(cnt_lbl)
            self._layout.addWidget(row_w)


class ScreenerCustomFilterWorkspace(QWidget):
    """04 綜合選股 → 自訂篩選：四維條件積木 + 範本 + 草稿態 + 雙層分離漏斗。"""

    stockSelected = Signal(str)
    openDataUpdateRequested = Signal()
    verifySourcesRequested = Signal()

    def __init__(
        self,
        *,
        db_path_resolver: Callable[[], Path] | None = None,
        preset_store_path: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("screenerCustomFilterWorkspace")
        self._db_path_resolver = db_path_resolver or _resolve_default_db_path
        self._preset_store_path = preset_store_path or default_screener_preset_path()
        self._saved_presets: dict[str, ScreenerPresetRecord] = {}
        self._is_dirty = False
        self._has_queried = False
        self._as_of_date: str | None = None
        self._worker: TaskWorker | None = None
        self._last_result: CustomScreenerQueryResult | None = None
        self._rows_by_idx: tuple[ScreenerResultRow, ...] = ()
        self._criteria_rows: dict[str, FilterCriterionRow] = {}
        self._dimension_panels: dict[str, CollapsibleSectionPanel] = {}
        self._horizon_mode: str = "all"
        self._active_preset_key: str | None = None
        self._horizon_buttons: dict[str, QPushButton] = {}
        self._preset_buttons: dict[str, tuple[QPushButton, str]] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(6)

        # 頂部緊湊基準日與來源自動鎖定列
        snap_bar = QFrame(self)
        snap_bar.setObjectName("screenerSnapshotSummaryBar")
        snap_bar.setStyleSheet(
            f"QFrame#screenerSnapshotSummaryBar {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        snap_l = QHBoxLayout(snap_bar)
        snap_l.setContentsMargins(8, 4, 8, 4)
        snap_l.setSpacing(8)
        self.snapshot_label = QLabel("基準日：偵測中…", snap_bar)
        self.snapshot_label.setObjectName("screenerAutoSnapshotLabel")
        self.snapshot_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 600; border: none;")
        snap_l.addWidget(self.snapshot_label, 1)
        self.switch_snapshot_btn = QPushButton("切換基準日／核驗來源", snap_bar)
        self.switch_snapshot_btn.setObjectName("screenerSwitchSnapshotBtn")
        self.switch_snapshot_btn.clicked.connect(self.verifySourcesRequested.emit)
        snap_l.addWidget(self.switch_snapshot_btn)
        self.apply_button = QPushButton("套用條件", snap_bar)
        self.apply_button.setObjectName("screenerCustomApplyButton")
        self.apply_button.setProperty("variant", "primary")
        self.apply_button.clicked.connect(self.apply_filters)
        snap_l.addWidget(self.apply_button)
        root.addWidget(snap_bar)

        # 目標天期（Horizon-First）切換列
        horizon_row = QHBoxLayout()
        horizon_row.setContentsMargins(0, 0, 0, 0)
        horizon_row.setSpacing(6)
        horizon_lbl = QLabel("目標天期：", self)
        horizon_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; font-weight: 600;")
        horizon_row.addWidget(horizon_lbl)
        for h_key, h_label in (
            ("all", "全部條件"),
            ("short", "⚡ 短線波段（H10–H20）"),
            ("long", "🛡️ 中長線配置（H120–H360）"),
        ):
            h_btn = QPushButton(h_label, self)
            h_btn.setObjectName(f"screenerHorizon_{h_key}")
            h_btn.setCheckable(True)
            h_btn.setMinimumHeight(28)
            h_btn.clicked.connect(lambda _c=False, k=h_key: self.set_horizon_mode(k))
            self._horizon_buttons[h_key] = h_btn
            horizon_row.addWidget(h_btn)
        self.horizon_hint_label = QLabel("可先依持有天期聚焦對應條件與範本。", self)
        self.horizon_hint_label.setObjectName("screenerHorizonHintLabel")
        self.horizon_hint_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt;")
        horizon_row.addWidget(self.horizon_hint_label, 1)
        root.addLayout(horizon_row)

        # 常用條件範本列
        preset_row = QHBoxLayout()
        preset_row.setContentsMargins(0, 0, 0, 0)
        preset_row.setSpacing(6)
        preset_lbl = QLabel("常用範本：", self)
        preset_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
        preset_row.addWidget(preset_lbl)
        for p_key, p_label, p_horizon in (
            ("momentum_20d", "20日動能強勢", "short"),
            ("rev_inst", "營收成長＋法人買超", "short"),
            ("ma_vol", "均線多頭＋量增", "short"),
            ("long_value_def", "中長線防禦估值", "long"),
            ("long_quality_growth", "中長線獲利成長", "long"),
        ):
            btn = QPushButton(p_label, self)
            btn.setObjectName(f"screenerPreset_{p_key}")
            btn.setCheckable(True)
            btn.setMinimumHeight(28)
            btn.clicked.connect(lambda _c=False, k=p_key: self.apply_preset(k))
            self._preset_buttons[p_key] = (btn, p_horizon)
            preset_row.addWidget(btn)
        preset_row.addStretch(1)
        clear_btn = QPushButton("↺ 清空條件", self)
        clear_btn.setObjectName("screenerPreset_clear")
        clear_btn.setMinimumHeight(28)
        clear_btn.setToolTip("取消目前勾選的所有篩選條件")
        clear_btn.setStyleSheet(
            f"QPushButton {{ padding: 3px 12px; border-radius: 12px; font-size: 9pt; font-weight: 600; "
            f"background: rgba(239, 68, 68, 0.10); color: {MIDNIGHT_ANALYST.danger}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.danger}; }}"
            f"QPushButton:hover {{ background: rgba(239, 68, 68, 0.22); }}"
        )
        clear_btn.clicked.connect(lambda _c=False: self.apply_preset("clear"))
        self._preset_buttons["clear"] = (clear_btn, "clear")
        preset_row.addWidget(clear_btn)
        root.addLayout(preset_row)

        # 使用者自訂具名 Preset 儲存／載入列（版本化 JSON，跨重開保留）
        user_preset_row = QHBoxLayout()
        user_preset_row.setContentsMargins(0, 0, 0, 0)
        user_preset_row.setSpacing(6)
        user_preset_lbl = QLabel("我的條件組：", self)
        user_preset_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
        user_preset_row.addWidget(user_preset_lbl)
        self.saved_preset_combo = QComboBox(self)
        self.saved_preset_combo.setObjectName("screenerSavedPresetCombo")
        self.saved_preset_combo.setMinimumWidth(180)
        user_preset_row.addWidget(self.saved_preset_combo)
        self.load_preset_btn = QPushButton("載入條件組", self)
        self.load_preset_btn.setObjectName("screenerLoadPresetBtn")
        self.load_preset_btn.clicked.connect(self._on_load_saved_preset_clicked)
        user_preset_row.addWidget(self.load_preset_btn)
        self.save_preset_btn = QPushButton("儲存目前條件…", self)
        self.save_preset_btn.setObjectName("screenerSavePresetBtn")
        self.save_preset_btn.clicked.connect(self._on_save_preset_clicked)
        user_preset_row.addWidget(self.save_preset_btn)
        self.delete_preset_btn = QPushButton("刪除", self)
        self.delete_preset_btn.setObjectName("screenerDeletePresetBtn")
        self.delete_preset_btn.clicked.connect(self._on_delete_saved_preset_clicked)
        user_preset_row.addWidget(self.delete_preset_btn)
        self.preset_status_label = QLabel("", self)
        self.preset_status_label.setObjectName("screenerPresetStatusLabel")
        self.preset_status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt;")
        user_preset_row.addWidget(self.preset_status_label, 1)
        root.addLayout(user_preset_row)

        # 空資料狀態卡（僅無可用 DB 時顯示）
        self.empty_card = EmptyStateCard(
            "找不到可用資料庫或行情快照",
            "請先前往「資料與更新」建立本機行情與基本面快照，再使用自訂篩選。",
            action_text="前往資料與更新",
            parent=self,
        )
        if self.empty_card.action_button is not None:
            self.empty_card.action_button.clicked.connect(self.openDataUpdateRequested.emit)
        self.empty_card.hide()
        root.addWidget(self.empty_card)

        # 主體左右分割：左四維條件積木 / 右雙層漏斗 + 結果表
        self.main_splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.main_splitter.setChildrenCollapsible(False)

        left_scroll = QScrollArea(self.main_splitter)
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QFrame.Shape.NoFrame)
        left_host = QWidget()
        left_layout = QVBoxLayout(left_host)
        left_layout.setContentsMargins(0, 0, 4, 0)
        left_layout.setSpacing(6)

        and_badge = QLabel("條件組合：AND 交集（所有已勾選條件須同時符合；缺資料標的不視為條件不符）", left_host)
        and_badge.setWordWrap(True)
        and_badge.setObjectName("screenerAndLogicBadge")
        and_badge.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.accent_hover}; background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.accent}; border-radius: 4px; padding: 3px 8px; font-weight: 700;"
        )
        left_layout.addWidget(and_badge)

        self._build_four_dimensions(left_layout, left_host)
        left_layout.addStretch(1)
        left_scroll.setWidget(left_host)
        left_scroll.setMinimumWidth(330)
        self.main_splitter.addWidget(left_scroll)

        # 右側結果區
        right_panel = QWidget(self.main_splitter)
        right_l = QVBoxLayout(right_panel)
        right_l.setContentsMargins(4, 0, 0, 0)
        right_l.setSpacing(6)

        self.dirty_banner = QLabel("條件已變更，目前仍顯示上次查詢結果（請按「套用新條件」更新）", right_panel)
        self.dirty_banner.setObjectName("screenerDirtyBanner")
        self.dirty_banner.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.warning}; background: rgba(245, 158, 11, 0.12); "
            f"border: 1px solid {MIDNIGHT_ANALYST.warning}; border-radius: 4px; padding: 3px 8px; font-size: 9pt;"
        )
        self.dirty_banner.hide()
        right_l.addWidget(self.dirty_banner)

        self.loading_bar = QProgressBar(right_panel)
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setFixedHeight(6)
        self.loading_bar.hide()
        right_l.addWidget(self.loading_bar)

        self.universe_bar = DataUniverseBar(right_panel)
        right_l.addWidget(self.universe_bar)

        self.funnel_widget = EliminationFunnelWidget(right_panel)
        right_l.addWidget(self.funnel_widget)

        self.zero_guidance_label = QLabel(
            "目前符合 0 檔，請放寬上方橘色標示之瓶頸條件",
            right_panel,
        )
        self.zero_guidance_label.setObjectName("screenerZeroGuidanceLabel")
        self.zero_guidance_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.warning}; background: rgba(245, 158, 11, 0.10); "
            f"border: 1px solid {MIDNIGHT_ANALYST.warning}; border-radius: 4px; padding: 6px 10px; font-weight: 700;"
        )
        self.zero_guidance_label.hide()
        right_l.addWidget(self.zero_guidance_label)

        self.result_table = QTableView(right_panel)
        self.result_table.setObjectName("screenerCustomResultTable")
        self.result_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.result_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.result_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.result_table.verticalHeader().setVisible(False)
        num_delegate = NumericTableDelegate(parent=self.result_table)
        for col_idx in range(3, 9):
            self.result_table.setItemDelegateForColumn(col_idx, num_delegate)
        self.result_table.doubleClicked.connect(self._on_row_activated)
        self.result_model = QStandardItemModel(0, 9, self.result_table)
        self.result_model.setHorizontalHeaderLabels([
            "代號", "名稱", "產業", "收盤價", "漲跌幅%", "20日動能%", "20日均量(張)", "月營收YoY%", "法人5日(張)"
        ])
        self.result_table.setModel(self.result_model)
        self.result_table.setStyleSheet(
            f"QTableView {{ background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_primary}; "
            f"gridline-color: {MIDNIGHT_ANALYST.border}; border: 1px solid {MIDNIGHT_ANALYST.border}; }}"
            f"QHeaderView::section {{ background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; padding: 4px 6px; font-weight: 600; }}"
        )
        hdr = self.result_table.horizontalHeader()
        hdr.setStretchLastSection(True)
        for col_idx in range(9):
            hdr.setSectionResizeMode(
                col_idx,
                QHeaderView.ResizeMode.Stretch if col_idx in (1, 2) else QHeaderView.ResizeMode.ResizeToContents,
            )
        right_l.addWidget(self.result_table, 1)

        self.main_splitter.addWidget(right_panel)
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)
        self.main_splitter.setSizes([380, 740])
        root.addWidget(self.main_splitter, 1)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        if self._as_of_date is None and self._worker is None:
            self.refresh_snapshot_status()

    def _build_four_dimensions(self, parent_layout: QVBoxLayout, parent_host: QWidget) -> None:
        specs: tuple[tuple[str, bool, tuple[dict, ...]], ...] = (
            (
                "① 價量與技術",
                False,
                (
                    {"key": "close", "label": "收盤價", "default_op": ">=", "default_val": 10.0, "default_max": 2000.0, "min_val": 0.0, "unit": "元"},
                    {"key": "mom20", "label": "20日動能", "default_op": ">=", "default_val": 10.0, "default_max": 50.0, "unit": "%"},
                    {"key": "ma_align", "label": "均線排列", "mode": "choice", "choices": (("above_ma20", "站上 MA20"), ("above_ma60", "站上 MA60"), ("bull_align", "多頭排列"))},
                    {"key": "avg_vol", "label": "日均成交量", "default_op": ">=", "default_val": 500.0, "default_max": 50000.0, "min_val": 0.0, "decimals": 0, "unit": "張"},
                    {"key": "vol_ratio", "label": "量增倍數", "default_op": ">=", "default_val": 1.5, "default_max": 10.0, "min_val": 0.0, "unit": "倍"},
                    {"key": "rsi14", "label": "RSI(14)", "default_op": "between", "default_val": 40.0, "default_max": 75.0, "min_val": 0.0, "max_val": 100.0},
                ),
            ),
            (
                "② 基本面與營收",
                False,
                (
                    {"key": "rev_yoy", "label": "單月營收 YoY", "default_op": ">=", "default_val": 20.0, "default_max": 200.0, "unit": "%"},
                    {"key": "ytd_rev_yoy", "label": "累計營收 YoY", "default_op": ">=", "default_val": 15.0, "default_max": 200.0, "unit": "%"},
                    {"key": "rev_streak", "label": "連續成長月數", "default_op": ">=", "default_val": 3.0, "min_val": 1.0, "decimals": 0, "unit": "月"},
                    {"key": "pe", "label": "本益比 PE", "default_op": "<=", "default_val": 25.0, "default_max": 40.0, "min_val": 0.0, "unit": "倍"},
                    {"key": "pb", "label": "股價淨值比 PB", "default_op": "<=", "default_val": 3.0, "default_max": 6.0, "min_val": 0.0, "unit": "倍"},
                ),
            ),
            (
                "③ 籌碼與法人",
                True,
                (
                    {"key": "inst_5d", "label": "三大法人5日淨買超", "default_op": ">=", "default_val": 1.0, "unit": "張", "decimals": 0},
                    {"key": "inst_streak", "label": "外資／投信連買", "default_op": ">=", "default_val": 2.0, "min_val": 1.0, "decimals": 0, "unit": "日"},
                ),
            ),
            (
                "④ 交易風險排除",
                True,
                (
                    {"key": "exclude_attention", "label": "排除注意股", "mode": "flag"},
                    {"key": "exclude_disposition", "label": "排除處置股", "mode": "flag"},
                    {"key": "exclude_low_liq", "label": "排除極低流動性", "default_op": ">=", "default_val": 100.0, "min_val": 0.0, "decimals": 0, "unit": "張"},
                ),
            ),
        )
        for dim_idx, (title, collapsed, items) in enumerate(specs):
            dim_key = ("price_tech", "fundamental", "chips", "risk")[dim_idx]
            panel = CollapsibleSectionPanel(title, collapsed=collapsed, parent=parent_host)
            panel.setObjectName(f"screenerDim_{dim_key}")
            self._dimension_panels[dim_key] = panel
            for item in items:
                row_w = FilterCriterionRow(dimension=dim_key, parent=panel, **item)
                row_w.changed.connect(self._on_row_manual_changed)
                self._criteria_rows[item["key"]] = row_w
                panel.content_layout.addWidget(row_w)
            parent_layout.addWidget(panel)
        self.set_horizon_mode("all")
        self.reload_saved_presets()

    def set_horizon_mode(self, mode: str) -> None:
        """依目標天期（all / short / long）自動展開對應條件維度與聚焦範本。"""
        if mode not in ("all", "short", "long"):
            return
        self._horizon_mode = mode
        for h_key, h_btn in self._horizon_buttons.items():
            selected = h_key == mode
            h_btn.setChecked(selected)
            border = MIDNIGHT_ANALYST.accent if selected else MIDNIGHT_ANALYST.border
            bg = MIDNIGHT_ANALYST.surface_3 if selected else MIDNIGHT_ANALYST.surface_2
            h_btn.setStyleSheet(
                f"QPushButton {{ padding: 3px 12px; border-radius: 6px; font-size: 9pt; "
                f"background: {bg}; color: {MIDNIGHT_ANALYST.text_primary}; "
                f"border: {'2px' if selected else '1px'} solid {border}; "
                f"font-weight: {'700' if selected else '400'}; }}"
            )

        hints = {
            "all": "顯示全部四維條件與短／中長線範本。",
            "short": "短線（H10–H20）：聚焦動能、均線與法人籌碼，留意流動性與 30bp 滑價。",
            "long": "中長線（H120–H360）：聚焦基本面成長、合理估值與風險排除，建議對照含息 TRI 基準。",
        }
        self.horizon_hint_label.setText(hints[mode])

        # 展開對應維度面板（不清除已勾選條件）
        if mode == "short":
            expand_keys = {"price_tech", "chips"}
        elif mode == "long":
            expand_keys = {"fundamental", "risk"}
        else:
            expand_keys = {"price_tech", "fundamental"}
        for d_key, panel in self._dimension_panels.items():
            if hasattr(panel, "set_collapsed"):
                panel.set_collapsed(d_key not in expand_keys)

        self._refresh_preset_styles()

    def _refresh_preset_styles(self) -> None:
        """區分「已選中範本」、「符合當前天期之可選範本」與「其他天期範本」，避免全部同時亮框。"""
        mode = self._horizon_mode
        for p_key, (btn, p_horizon) in self._preset_buttons.items():
            if p_horizon == "clear":
                continue
            is_active = p_key == self._active_preset_key
            btn.setChecked(is_active)
            matches_horizon = mode == "all" or p_horizon == mode
            if is_active:
                btn.setStyleSheet(
                    f"QPushButton {{ padding: 3px 12px; border-radius: 12px; font-size: 9pt; font-weight: 700; "
                    f"background: {MIDNIGHT_ANALYST.surface_3}; color: {MIDNIGHT_ANALYST.accent_hover}; "
                    f"border: 2px solid {MIDNIGHT_ANALYST.accent}; }}"
                )
            elif matches_horizon:
                btn.setStyleSheet(
                    f"QPushButton {{ padding: 3px 12px; border-radius: 12px; font-size: 9pt; font-weight: 500; "
                    f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_primary}; "
                    f"border: 1px solid {MIDNIGHT_ANALYST.border}; }}"
                    f"QPushButton:hover {{ border-color: {MIDNIGHT_ANALYST.accent}; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ padding: 3px 12px; border-radius: 12px; font-size: 9pt; "
                    f"background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_muted}; "
                    f"border: 1px dashed {MIDNIGHT_ANALYST.border}; }}"
                    f"QPushButton:hover {{ border-color: {MIDNIGHT_ANALYST.accent}; color: {MIDNIGHT_ANALYST.text_primary}; }}"
                )

    def refresh_snapshot_status(self) -> None:
        """自動偵測並鎖定最新可讀快照日（不觸發完整查詢）。"""
        db_path = self._db_path_resolver()
        latest = query_latest_screener_snapshot_date(db_path)
        self._as_of_date = latest
        if latest:
            self.snapshot_label.setText(f"基準日：{latest}｜來源：正式資料庫（已就緒）")
            self.empty_card.hide()
            self.main_splitter.show()
            self.apply_button.setEnabled(True)
        else:
            self.snapshot_label.setText("基準日：未就緒（找不到可用資料庫）")
            self.empty_card.show()
            self.main_splitter.hide()
            self.apply_button.setEnabled(False)

    def _mark_dirty(self) -> None:
        self._is_dirty = True
        self.apply_button.setText("套用新條件（尚未重算）")
        self.apply_button.setStyleSheet(
            f"QPushButton {{ background-color: {MIDNIGHT_ANALYST.warning}; color: #0f172a; "
            f"font-weight: 700; border: 1px solid {MIDNIGHT_ANALYST.warning}; padding: 4px 12px; border-radius: 6px; }}"
        )
        if self._has_queried:
            self.dirty_banner.show()

    def _clear_dirty(self) -> None:
        self._is_dirty = False
        self.apply_button.setText("套用條件")
        self.apply_button.setStyleSheet("")
        self.dirty_banner.hide()

    def _on_row_manual_changed(self) -> None:
        if self._active_preset_key is not None:
            self._active_preset_key = None
            self._refresh_preset_styles()
        self._mark_dirty()

    def apply_preset(self, preset_key: str) -> None:
        """一鍵填入常用條件範本並進入草稿態（不自動重算）。"""
        for r in self._criteria_rows.values():
            r.blockSignals(True)
            r.set_value(checked=False)
            r.blockSignals(False)
        if preset_key == "clear":
            self._active_preset_key = None
            self._refresh_preset_styles()
            self._mark_dirty()
            return
        self._active_preset_key = preset_key
        if preset_key == "momentum_20d":
            self._criteria_rows["mom20"].set_value(checked=True, op=">=", val=10.0)
            self._criteria_rows["ma_align"].set_value(checked=True, choice="above_ma20")
            self._criteria_rows["avg_vol"].set_value(checked=True, op=">=", val=500.0)
            self._criteria_rows["exclude_disposition"].set_value(checked=True)
        elif preset_key == "rev_inst":
            self._criteria_rows["rev_yoy"].set_value(checked=True, op=">=", val=20.0)
            self._criteria_rows["inst_5d"].set_value(checked=True, op=">=", val=1.0)
            self._criteria_rows["avg_vol"].set_value(checked=True, op=">=", val=300.0)
        elif preset_key == "ma_vol":
            self._criteria_rows["ma_align"].set_value(checked=True, choice="bull_align")
            self._criteria_rows["vol_ratio"].set_value(checked=True, op=">=", val=1.5)
            self._criteria_rows["exclude_attention"].set_value(checked=True)
            self._criteria_rows["exclude_disposition"].set_value(checked=True)
        elif preset_key == "long_value_def":
            self._criteria_rows["pe"].set_value(checked=True, op="<=", val=18.0)
            self._criteria_rows["pb"].set_value(checked=True, op="<=", val=2.0)
            self._criteria_rows["avg_vol"].set_value(checked=True, op=">=", val=500.0)
            self._criteria_rows["exclude_disposition"].set_value(checked=True)
        elif preset_key == "long_quality_growth":
            self._criteria_rows["ytd_rev_yoy"].set_value(checked=True, op=">=", val=15.0)
            self._criteria_rows["rev_streak"].set_value(checked=True, op=">=", val=3.0)
            self._criteria_rows["pe"].set_value(checked=True, op="<=", val=25.0)
            self._criteria_rows["avg_vol"].set_value(checked=True, op=">=", val=300.0)
            self._criteria_rows["exclude_disposition"].set_value(checked=True)
        self._refresh_preset_styles()
        self._mark_dirty()

    def active_criteria(self) -> tuple[FilterCriterionSpec, ...]:
        specs: list[FilterCriterionSpec] = []
        for row_w in self._criteria_rows.values():
            spec = row_w.to_spec()
            if spec is not None:
                specs.append(spec)
        return tuple(specs)

    def apply_filters(self) -> None:
        """顯式觸發非同步唯讀查詢。"""
        if self._worker is not None:
            return
        db_path = self._db_path_resolver()
        criteria = self.active_criteria()
        as_of = self._as_of_date
        self.loading_bar.show()
        self.apply_button.setEnabled(False)

        worker = TaskWorker(run_custom_screener_query, db_path, criteria, as_of_date=as_of)
        self._worker = worker
        worker.finished.connect(self._on_query_finished)
        worker.error.connect(self._on_query_error)
        worker.finished.connect(lambda _res: self._cleanup_worker(worker))
        worker.error.connect(lambda _err: self._cleanup_worker(worker))
        worker.start()

    def _cleanup_worker(self, worker: TaskWorker) -> None:
        if self._worker is worker:
            self._worker = None
        self.loading_bar.hide()
        self.apply_button.setEnabled(True)

    def _on_query_finished(self, result: object) -> None:
        if not isinstance(result, CustomScreenerQueryResult):
            return
        self._last_result = result
        self._has_queried = True
        self._clear_dirty()
        if result.as_of_date:
            self._as_of_date = result.as_of_date
            self.snapshot_label.setText(f"基準日：{result.as_of_date}｜來源：{result.source_label}")
        self.universe_bar.update_stats(result.universe)
        self.funnel_widget.update_steps(result.funnel)
        self._populate_table(result.rows)

    def _on_query_error(self, message: str) -> None:
        self.snapshot_label.setText(f"查詢失敗：{message.splitlines()[0] if message else '未知錯誤'}")

    def _populate_table(self, rows: tuple[ScreenerResultRow, ...]) -> None:
        self._rows_by_idx = rows
        self.result_model.setRowCount(0)
        if hasattr(self, "zero_guidance_label"):
            self.zero_guidance_label.setVisible(self._has_queried and len(rows) == 0)
        for row in rows:
            def _num_item(val: Decimal | None, fmt: str = ",.2f", color_dir: bool = False) -> QStandardItem:
                it = QStandardItem("—" if val is None else format(val, fmt))
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if color_dir and val is not None:
                    if val > 0:
                        it.setForeground(QColor(MIDNIGHT_ANALYST.market_up))
                    elif val < 0:
                        it.setForeground(QColor(MIDNIGHT_ANALYST.market_down))
                return it

            items = [
                QStandardItem(row.stock_code),
                QStandardItem(row.stock_name),
                QStandardItem(row.industry),
                _num_item(row.close_price, ",.2f", False),
                _num_item(row.change_pct, "+,.2f", True),
                _num_item(row.momentum_20d_pct, "+,.1f", True),
                _num_item(row.volume_lots, ",.0f", False),
                _num_item(row.revenue_yoy_pct, "+,.1f", True),
                _num_item(row.inst_5d_net_lots, "+,.0f", True),
            ]
            self.result_model.appendRow(items)
        self.result_table.resizeColumnsToContents()

    def _on_row_activated(self, index) -> None:
        r = index.row()
        if 0 <= r < len(self._rows_by_idx):
            self.stockSelected.emit(self._rows_by_idx[r].stock_code)

    # ------------------------------------------------------------------
    # 版本化自訂 Preset 儲存與載入（項目 9）
    # ------------------------------------------------------------------

    def capture_criteria_state(self) -> dict[str, dict[str, object]]:
        """擷取目前所有已勾選條件的可序列化狀態。"""
        state: dict[str, dict[str, object]] = {}
        for key, row_w in self._criteria_rows.items():
            if not row_w.checkbox.isChecked():
                continue
            entry: dict[str, object] = {"checked": True}
            if row_w.op_combo is not None:
                entry["op"] = str(row_w.op_combo.currentData() or ">=")
            if row_w.val_spin is not None:
                entry["val"] = float(row_w.val_spin.value())
            if row_w.max_spin is not None and entry.get("op") == "between":
                entry["max_val"] = float(row_w.max_spin.value())
            if row_w.choice_combo is not None:
                entry["choice"] = str(row_w.choice_combo.currentData() or "")
            state[key] = entry
        return state

    def reload_saved_presets(self) -> None:
        """從本機版本化 Preset 檔重新載入下拉清單。"""
        result = load_screener_presets(self._preset_store_path)
        self._saved_presets = {rec.name: rec for rec in result.presets}
        current_name = self.saved_preset_combo.currentData()
        self.saved_preset_combo.blockSignals(True)
        self.saved_preset_combo.clear()
        if not result.presets:
            self.saved_preset_combo.addItem("（尚無自訂條件組）", "")
        else:
            for rec in result.presets:
                self.saved_preset_combo.addItem(f"{rec.name}（{len(rec.criteria)} 條件）", rec.name)
            if isinstance(current_name, str) and current_name in self._saved_presets:
                idx = self.saved_preset_combo.findData(current_name)
                if idx >= 0:
                    self.saved_preset_combo.setCurrentIndex(idx)
        self.saved_preset_combo.blockSignals(False)
        has_items = bool(result.presets)
        self.load_preset_btn.setEnabled(has_items)
        self.delete_preset_btn.setEnabled(has_items)
        if result.warnings:
            self.preset_status_label.setText("；".join(result.warnings))

    def save_current_preset(self, name: str) -> ScreenerPresetRecord:
        """儲存目前條件為具名版本化 Preset。"""
        state = self.capture_criteria_state()
        record = save_screener_preset(
            self._preset_store_path,
            name,
            horizon_mode=self._horizon_mode,
            criteria=state,
        )
        self.reload_saved_presets()
        idx = self.saved_preset_combo.findData(record.name)
        if idx >= 0:
            self.saved_preset_combo.setCurrentIndex(idx)
        self.preset_status_label.setText(f"已儲存條件組「{record.name}」（{len(record.criteria)} 項條件）")
        return record

    def load_saved_preset(self, name: str) -> tuple[bool, tuple[str, ...]]:
        """載入具名 Preset；自動忽略失效欄位並回傳 (是否成功, 失效欄位清單)。"""
        record = self._saved_presets.get(name)
        if record is None:
            self.reload_saved_presets()
            record = self._saved_presets.get(name)
        if record is None:
            self.preset_status_label.setText(f"找不到條件組「{name}」")
            return False, ()

        valid_criteria, stale_keys = validate_preset_criteria(
            record.criteria,
            self._criteria_rows.keys(),
        )
        self.set_horizon_mode(record.horizon_mode)
        for row_w in self._criteria_rows.values():
            row_w.set_value(checked=False)
        for key, entry in valid_criteria.items():
            row_w = self._criteria_rows[key]
            row_w.set_value(
                checked=bool(entry.get("checked", True)),
                op=str(entry.get("op") or ">="),
                val=entry.get("val"),
                max_val=entry.get("max_val"),
                choice=entry.get("choice"),
            )
        self._mark_dirty()
        if stale_keys:
            self.preset_status_label.setText(
                f"已載入「{record.name}」（略過已失效欄位：{', '.join(stale_keys)}）；請按「套用條件」。"
            )
        else:
            self.preset_status_label.setText(
                f"已載入「{record.name}」（{len(valid_criteria)} 項條件）；請按「套用條件」。"
            )
        return True, stale_keys

    def _on_save_preset_clicked(self) -> None:
        name, ok = QInputDialog.getText(self, "儲存自訂條件組", "請輸入條件組名稱：")
        clean = name.strip()
        if not ok or not clean:
            return
        try:
            self.save_current_preset(clean)
        except (OSError, ValueError) as exc:
            self.preset_status_label.setText(f"無法儲存條件組：{exc}")

    def _on_load_saved_preset_clicked(self) -> None:
        name = self.saved_preset_combo.currentData()
        if isinstance(name, str) and name:
            self.load_saved_preset(name)

    def _on_delete_saved_preset_clicked(self) -> None:
        name = self.saved_preset_combo.currentData()
        if not isinstance(name, str) or not name:
            return
        try:
            deleted = delete_screener_preset(self._preset_store_path, name)
        except (OSError, ValueError) as exc:
            self.preset_status_label.setText(f"無法刪除條件組：{exc}")
            return
        if deleted:
            self.reload_saved_presets()
            self.preset_status_label.setText(f"已刪除條件組「{name}」")
