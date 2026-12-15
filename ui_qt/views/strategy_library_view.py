"""策略登記與保存版本的唯讀瀏覽頁。"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Callable

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGridLayout,
    QFrame,
    QGroupBox,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTreeView,
    QVBoxLayout,
    QWidget,
    QAbstractItemView,
)
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.layout_helpers import create_scroll_area
from ui_qt.widgets.page_header import PageHeader
from ui_qt.widgets.theme_widgets import ChevronComboBox, CollapsibleSectionPanel
from ui_qt.workers.task_worker import TaskWorker


def _plain(value: Any) -> str:
    """將來源欄位轉成純文字；缺值保留為明確未知。"""
    if value is None or value == "":
        return "未提供"
    if isinstance(value, (dict, list, tuple)):
        return repr(value)
    return str(value)


def _format_parameter_schema(value: Any) -> str:
    """把參數字典轉成精簡摘要文字；非預期結構保留原值。"""
    if not isinstance(value, dict) or not value:
        return _plain(value)
    lines: list[str] = []
    for name, spec in value.items():
        if not isinstance(spec, dict):
            lines.append(f"{name}：{spec}")
            continue
        desc = str(spec.get("description") or name)
        default_val = f"預設 {spec['default']}" if "default" in spec else "—"
        choices_val = (
            "可選 " + "／".join(str(c) for c in spec["choices"])
            if spec.get("choices")
            else "—"
        )
        lines.append(f"{desc}（{name}）：{default_val}，{choices_val}")
    return "\n".join(lines)


def _metadata_dict(value: Any) -> dict[str, Any] | None:
    """只讀取 StrategyMeta 或明確字典，不猜測其他物件欄位。"""
    converter = getattr(value, "to_dict", None)
    if callable(converter):
        try:
            value = converter()
        except Exception:
            return None
    return dict(value) if isinstance(value, dict) else None


def _semantic_version(meta: dict[str, Any] | None) -> str | None:
    if not meta:
        return None
    values = [meta[key] for key in ("strategy_version", "version") if key in meta]
    if not values or any(not isinstance(item, str) or not item or item != item.strip() for item in values):
        return None
    return values[0] if all(item == values[0] for item in values) else None


@dataclass(frozen=True)
class _VersionChoice:
    strategy_id: str
    version: str
    metadata: dict[str, Any] | None
    saved: dict[str, Any] | None

    @property
    def selectable(self) -> bool:
        return bool(
            self.metadata
            and self.metadata.get("strategy_id") == self.strategy_id
            and _semantic_version(self.metadata) == self.version
        )


class StrategyLibraryView(QWidget):
    """唯讀展示登記策略及已保存版本，明確選取才發送策略身分。"""

    strategySelected = Signal(str, str)
    savedParametersSelected = Signal(str, str, str, object)

    def __init__(self, registry=None, version_service=None, parent=None, *,
                 can_apply: Callable[[str, str], bool] | None = None) -> None:
        super().__init__(parent)
        if registry is None:
            from decision_module.strategies.registry import StrategyRegistry

            registry = StrategyRegistry
        self._registry = registry
        self._version_service = version_service
        self._can_apply = can_apply
        self._strategies: dict[str, dict[str, Any]] = {}
        self._choices: list[_VersionChoice] = []
        self._selected_strategy_id: str | None = None
        self._version_load_generation = 0
        self._version_load_worker: TaskWorker | None = None
        self._version_load_request: tuple[int, str] | None = None
        self._pending_version_load: tuple[int, str] | None = None
        self._version_load_closing = False
        self._applied_snapshot: dict[str, Any] | None = None
        self._current_preview_choice: _VersionChoice | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)
        self.page_header = PageHeader(
            "策略庫",
            "查閱登記策略、原保存參數與來源。",
            info_topic="strategy_library",
            parent=self,
        )
        self.select_button = QPushButton("以登記版準備回測")
        self.select_button.setEnabled(False)
        self.page_header.add_action(self.select_button, primary=True)
        root.addWidget(self.page_header)
        self.boundary_banner = self.page_header.subtitle_label
        self.boundary_banner.setToolTip("資格、資料與成本以各來源實際提供欄位為準。")

        split = QSplitter(Qt.Orientation.Horizontal)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜尋策略名稱、ID 或說明")
        self.strategy_list = QListWidget()
        self.strategy_list.setSpacing(3)
        self.strategy_list.setStyleSheet(
            f"QListWidget::item {{ padding: 10px 12px; border-radius: 7px; color: {MIDNIGHT_ANALYST.text_secondary}; }}"
            f"QListWidget::item:selected {{ background: {MIDNIGHT_ANALYST.table_selected}; color: {MIDNIGHT_ANALYST.accent}; }}"
            f"QListWidget::item:hover:!selected {{ background: {MIDNIGHT_ANALYST.table_hover}; }}"
        )
        left = QWidget()
        left.setMinimumWidth(155)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        self.strategy_count_label = QLabel("已登記策略")
        self.strategy_count_label.setWordWrap(True)
        left_layout.addWidget(self.strategy_count_label)
        left_layout.addWidget(self.search_edit)
        left_layout.addWidget(self.strategy_list, stretch=1)
        self.research_catalog_label = QLabel()
        self.research_catalog_label.setWordWrap(True)
        self.research_catalog_label.hide()
        left_layout.addWidget(self.research_catalog_label)
        split.addWidget(left)

        detail = QWidget()
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(14, 0, 0, 0)
        detail_layout.setSpacing(10)
        self.strategy_title = QLabel("請選擇已登記策略")
        self.strategy_title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.strategy_title.setWordWrap(True)
        self.strategy_title.setStyleSheet(f"font-size: 15pt; font-weight: 700; color: {MIDNIGHT_ANALYST.text_primary}")
        detail_layout.addWidget(self.strategy_title)
        self.version_combo = ChevronComboBox()
        self.version_combo.setAccessibleName("選取登記執行版或保存 ID")
        self.version_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.version_combo.setMinimumContentsLength(8)
        self._version_model = QStandardItemModel(0, 3, self)
        self._version_model.setHorizontalHeaderLabels(["版本", "保存 ID", "語意版號"])
        versions = QTreeView(self.version_combo)
        versions.setRootIsDecorated(False)
        versions.setItemsExpandable(False)
        versions.setHeaderHidden(False)
        self.version_combo.setModel(self._version_model)
        self.version_combo.setView(versions)
        versions.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        versions.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        versions.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.version_combo.setEnabled(False)
        detail_layout.addWidget(self.version_combo)
        version_status_row = QHBoxLayout()
        self.version_status_label = QLabel("尚未讀取保存版本")
        self.version_status_label.setAccessibleName("策略保存版本讀取狀態")
        self.version_status_label.setWordWrap(True)
        version_status_row.addWidget(self.version_status_label, stretch=1)
        self.retry_versions_button = QPushButton("重試讀取")
        self.retry_versions_button.setAccessibleName("重試讀取保存版本")
        self.retry_versions_button.setVisible(False)
        self.retry_versions_button.clicked.connect(self._retry_saved_versions)
        version_status_row.addWidget(self.retry_versions_button)
        detail_layout.addLayout(version_status_row)

        # 目前已套用版本 vs 預覽待套用版本差異對照卡
        self.version_diff_card = QFrame()
        self.version_diff_card.setObjectName("strategyVersionDiffCard")
        self.version_diff_card.setStyleSheet(
            f"QFrame#strategyVersionDiffCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        vdiff_vbox = QVBoxLayout(self.version_diff_card)
        vdiff_vbox.setContentsMargins(10, 8, 10, 8)
        vdiff_vbox.setSpacing(6)
        vdiff_title = QLabel("目前已套用版本 vs 預覽待套用版本差異", self.version_diff_card)
        vdiff_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.accent}; font-size: 11px; font-weight: 700; border: none;")
        vdiff_vbox.addWidget(vdiff_title)

        self._version_diff_columns_layout = QBoxLayout(QBoxLayout.LeftToRight)
        self._version_diff_columns_layout.setContentsMargins(0, 0, 0, 0)
        self._version_diff_columns_layout.setSpacing(8)

        applied_box = QFrame(self.version_diff_card)
        applied_box.setStyleSheet(
            f"QFrame {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 5px; }}"
        )
        applied_l = QVBoxLayout(applied_box)
        applied_l.setContentsMargins(8, 6, 8, 6)
        applied_l.setSpacing(2)
        applied_hdr = QLabel("目前已套用版本（回測草稿）", applied_box)
        applied_hdr.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 10px; font-weight: 700; border: none;")
        self.applied_version_summary_label = QLabel("尚未套用至回測草稿（點擊右上角按鈕可準備回測）", applied_box)
        self.applied_version_summary_label.setObjectName("strategyAppliedVersionSummary")
        self.applied_version_summary_label.setWordWrap(True)
        self.applied_version_summary_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11px; border: none;")
        applied_l.addWidget(applied_hdr)
        applied_l.addWidget(self.applied_version_summary_label)

        preview_box = QFrame(self.version_diff_card)
        preview_box.setStyleSheet(
            f"QFrame {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.accent}; border-radius: 5px; }}"
        )
        preview_l = QVBoxLayout(preview_box)
        preview_l.setContentsMargins(8, 6, 8, 6)
        preview_l.setSpacing(2)
        preview_hdr = QLabel("預覽待套用版本（目前選取）", preview_box)
        preview_hdr.setStyleSheet(f"color: {MIDNIGHT_ANALYST.accent}; font-size: 10px; font-weight: 700; border: none;")
        self.preview_version_summary_label = QLabel("尚未選取版本", preview_box)
        self.preview_version_summary_label.setObjectName("strategyPreviewVersionSummary")
        self.preview_version_summary_label.setWordWrap(True)
        self.preview_version_summary_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11px; border: none;")
        preview_l.addWidget(preview_hdr)
        preview_l.addWidget(self.preview_version_summary_label)

        self._version_diff_columns_layout.addWidget(applied_box, 1)
        self._version_diff_columns_layout.addWidget(preview_box, 1)
        vdiff_vbox.addLayout(self._version_diff_columns_layout)

        self.version_diff_summary_label = QLabel("差異摘要：尚未套用任何版本，目前僅為預覽狀態。", self.version_diff_card)
        self.version_diff_summary_label.setObjectName("strategyVersionDiffSummary")
        self.version_diff_summary_label.setWordWrap(True)
        self.version_diff_summary_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; border: none;")
        vdiff_vbox.addWidget(self.version_diff_summary_label)
        detail_layout.addWidget(self.version_diff_card)

        self.selection_notice = QLabel()
        self.selection_notice.setTextFormat(Qt.TextFormat.PlainText)
        self.selection_notice.setWordWrap(True)
        self.selection_notice.hide()
        detail_layout.addWidget(self.selection_notice)
        self.completeness_card = QFrame()
        self.completeness_card.setObjectName("strategyCompletenessCard")
        self.completeness_card.setStyleSheet(
            f"QFrame#strategyCompletenessCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: {MIDNIGHT_ANALYST.radius_sm}px; }}"
        )
        comp_layout = QHBoxLayout(self.completeness_card)
        comp_layout.setContentsMargins(10, 6, 10, 6)
        comp_layout.setSpacing(8)
        self.completeness_summary_label = QLabel("請選取策略以檢核欄位完整度與影響範圍。")
        self.completeness_summary_label.setObjectName("strategyCompletenessSummary")
        self.completeness_summary_label.setWordWrap(True)
        self.completeness_summary_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;"
        )
        self.show_missing_fields_toggle = QCheckBox("展開未提供欄位明細")
        self.show_missing_fields_toggle.setObjectName("strategyShowMissingFieldsToggle")
        self.show_missing_fields_toggle.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary};")
        self.show_missing_fields_toggle.setChecked(False)
        self.show_missing_fields_toggle.toggled.connect(lambda _c: self._sync_missing_row_visibility())
        comp_layout.addWidget(self.completeness_summary_label, 1)
        comp_layout.addWidget(self.show_missing_fields_toggle)
        detail_layout.addWidget(self.completeness_card)

        strategy_content_group = QGroupBox("策略內容與風險")
        self.strategy_content_group = strategy_content_group
        strategy_layout = QVBoxLayout(strategy_content_group)
        strategy_layout.setSpacing(10)
        self.strategy_summary_grid = QGridLayout()
        self.strategy_summary_grid.setSpacing(8)
        strategy_layout.addLayout(self.strategy_summary_grid)
        detail_container = QWidget(strategy_content_group)
        self.details = QFormLayout(detail_container)
        self.details.setContentsMargins(0, 0, 0, 0)
        strategy_layout.addWidget(detail_container)
        self.strategy_summary_cards: dict[str, QFrame] = {}
        qualification_group = QGroupBox("資料與資格判讀")
        self.qualification_group = qualification_group
        self.qualification_details = QFormLayout(qualification_group)
        self.advanced_details = CollapsibleSectionPanel("來源原文與進階身分", collapsed=True)
        advanced_form = QFormLayout()
        self.advanced_details.content_layout.addLayout(advanced_form)
        for form in (self.details, self.qualification_details, advanced_form):
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.detail_labels: dict[str, QLabel] = {}
        for key, title in (
            ("strategy_id", "策略 ID"),
            ("family", "策略家族"),
            ("description", "規則摘要"),
            ("entry", "入場條件"),
            ("exit", "出場條件"),
            ("regime", "適用情境"),
            ("risk_description", "風險與限制"),
            ("saved_parameters", "保存版本參數"),
            ("saved_config", "保存版本設定"),
            ("parameter_schema", "登記參數欄位"),
            ("required_features", "必要資料"),
            ("data_assumptions", "資料假設"),
            ("cost", "成本假設"),
            ("qualification", "來源資格欄位（原文，不代表核准）"),
            ("validation_status", "保存版驗證狀態（來源原值，不代表核准）"),
            ("metadata_source", "欄位來源"),
            ("source_identity", "保存來源身份"),
        ):
            label = QLabel("未提供")
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.detail_labels[key] = label
            if key in {"description", "entry", "exit", "regime", "risk_description"}:
                card = QFrame(strategy_content_group)
                card.setObjectName(f"strategySummaryCard_{key}")
                card.setStyleSheet(
                    f"QFrame#strategySummaryCard_{key} {{ background: {MIDNIGHT_ANALYST.surface_1}; "
                    f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
                    f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
                )
                card_layout = QVBoxLayout(card)
                card_layout.setContentsMargins(12, 10, 12, 10)
                card_layout.setSpacing(5)
                heading = QLabel(title, card)
                heading.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: 700;")
                card_layout.addWidget(heading)
                card_layout.addWidget(label)
                self.strategy_summary_cards[key] = card
                if key == "description":
                    self.strategy_summary_grid.addWidget(card, 0, 0, 1, 2)
                else:
                    card.hide()
                continue
            if key == "parameter_schema":
                self.parameter_table = QTableWidget(0, 3, self)
                self.parameter_table.setObjectName("strategyParameterTable")
                self.parameter_table.setHorizontalHeaderLabels(("參數說明", "預設值", "可選範圍"))
                self.parameter_table.verticalHeader().setVisible(False)
                self.parameter_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
                self.parameter_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
                self.parameter_table.setAlternatingRowColors(False)
                self.parameter_table.setWordWrap(True)
                self.parameter_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                self.parameter_table.setSizePolicy(self.parameter_table.sizePolicy().horizontalPolicy(), self.parameter_table.sizePolicy().verticalPolicy())
                self.parameter_table.setStyleSheet(
                    f"QTableWidget {{ background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_primary}; "
                    f"gridline-color: {MIDNIGHT_ANALYST.border}; border: 1px solid {MIDNIGHT_ANALYST.border}; }}"
                    f"QTableWidget::item {{ background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_primary}; padding: 4px 6px; }}"
                    f"QHeaderView::section {{ background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; "
                    f"border: 1px solid {MIDNIGHT_ANALYST.border}; padding: 4px 6px; font-weight: 600; }}"
                )
                hdr = self.parameter_table.horizontalHeader()
                hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
                hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
                hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
                label.hide()
                self.details.addRow(title, self.parameter_table)
                continue
            if key in {"metadata_source", "source_identity"}:
                target = advanced_form
            elif key in {
                "required_features", "data_assumptions", "cost",
                "qualification", "validation_status",
            }:
                target = self.qualification_details
            else:
                target = self.details
            target.addRow(title, label)
        detail_layout.addWidget(strategy_content_group)
        detail_layout.addWidget(qualification_group)
        detail_layout.addWidget(self.advanced_details)
        detail_layout.addStretch(1)
        detail_scroll = create_scroll_area(detail, object_name="strategyLibraryDetail")
        self.strategy_detail_scroll = detail_scroll
        detail_scroll.setAccessibleName("策略內容與來源資格詳細資料")
        detail_scroll.setAccessibleDescription(
            "策略說明、資料假設與資格狀態可在此捲動閱讀。"
        )
        split.addWidget(detail_scroll)
        split.setChildrenCollapsible(False)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 2)
        split.setSizes([190, 410])
        root.addWidget(split, stretch=1)

        self.search_edit.textChanged.connect(self._filter_strategies)
        self.strategy_list.currentItemChanged.connect(self._on_strategy_changed)
        self.version_combo.currentIndexChanged.connect(self._on_version_changed)
        self.select_button.clicked.connect(self._emit_selected_strategy)
        self.reload()

    def reload(self) -> bool:
        """重讀策略登記與版本清單；任何來源錯誤都呈現安全空頁。"""
        previous = self._selected_strategy_id
        try:
            raw = self._registry.list_strategies()
            if not isinstance(raw, dict):
                raise TypeError("策略登記清單格式不符")
            strategies: dict[str, dict[str, Any]] = {}
            for strategy_id, item in raw.items():
                metadata = _metadata_dict(item)
                if isinstance(strategy_id, str) and strategy_id and metadata is not None:
                    if not metadata.get("strategy_id"):
                        metadata["strategy_id"] = strategy_id
                    if metadata["strategy_id"] == strategy_id:
                        strategies[strategy_id] = metadata
        except Exception:
            strategies = {}

        self._strategies = strategies
        self.strategy_list.blockSignals(True)
        self.strategy_list.clear()
        for strategy_id, meta in strategies.items():
            label = str(meta.get("name") or strategy_id)
            item = QListWidgetItem(f"{label}\n{strategy_id}")
            item.setData(Qt.ItemDataRole.UserRole, strategy_id)
            item.setToolTip(_plain(meta.get("description")))
            self.strategy_list.addItem(item)
        self.strategy_list.blockSignals(False)
        self._filter_strategies(self.search_edit.text())
        restore = self._find_strategy_item(previous)
        if restore is None and self.strategy_list.count():
            restore = self.strategy_list.item(0)
        self.strategy_list.setCurrentItem(restore)
        if restore is None:
            self._version_load_generation += 1
            self._pending_version_load = None
            self._selected_strategy_id = None
            self._clear_details("策略來源目前不可用")
            self.version_status_label.setText("沒有可讀取的已登記策略。")
            self.version_status_label.setToolTip("")
        return bool(strategies)

    def _find_strategy_item(self, strategy_id: str | None) -> QListWidgetItem | None:
        if not strategy_id:
            return None
        for index in range(self.strategy_list.count()):
            item = self.strategy_list.item(index)
            if item.data(Qt.ItemDataRole.UserRole) == strategy_id:
                return item
        return None

    def _filter_strategies(self, text: str) -> None:
        query = text.strip().casefold()
        visible_count = 0
        for index in range(self.strategy_list.count()):
            item = self.strategy_list.item(index)
            strategy_id = item.data(Qt.ItemDataRole.UserRole)
            meta = self._strategies.get(strategy_id, {})
            haystack = " ".join(
                str(meta.get(key, "")) for key in ("name", "strategy_id", "description", "family")
            ).casefold()
            item.setHidden(bool(query and query not in haystack))
            visible_count += int(not item.isHidden())
        self.strategy_count_label.setText(f"已登記策略｜顯示 {visible_count}／{self.strategy_list.count()}")
        self.research_catalog_label.setText("找不到符合的策略。可清除搜尋。")
        self.research_catalog_label.setVisible(bool(query) and visible_count == 0)
        self._sync_selection_action()

    def _on_strategy_changed(self, current: QListWidgetItem | None, _previous) -> None:
        self._version_load_generation += 1
        generation = self._version_load_generation
        self._pending_version_load = None
        strategy_id = current.data(Qt.ItemDataRole.UserRole) if current is not None else None
        if not isinstance(strategy_id, str) or strategy_id not in self._strategies:
            self._selected_strategy_id = None
            self._clear_details("請選擇已登記策略")
            self.version_status_label.setText("未選擇策略。")
            self.version_status_label.setToolTip("")
            return
        self._selected_strategy_id = strategy_id
        strategy_name = str(self._strategies[strategy_id].get("name") or strategy_id)
        self._clear_details(f"{strategy_name}｜讀取版本中…")
        self.version_combo.clear()
        self.version_status_label.setText("讀取保存版本中…")
        self.version_status_label.setToolTip("")
        self.retry_versions_button.setEnabled(False)
        self.retry_versions_button.setVisible(False)
        if self._version_service is None:
            self._apply_version_rows(
                generation,
                strategy_id,
                (),
                unavailable="保存版本來源未提供。",
            )
            return
        if self._version_load_worker is not None:
            self._pending_version_load = (generation, strategy_id)
            return
        self._start_version_load(generation, strategy_id)

    def _start_version_load(self, generation: int, strategy_id: str) -> None:
        if self._version_load_closing:
            return
        if self._version_load_worker is not None:
            self._pending_version_load = (generation, strategy_id)
            return
        service = self._version_service
        if service is None:
            self._apply_version_rows(
                generation,
                strategy_id,
                (),
                unavailable="保存版本來源未提供。",
            )
            return
        reader = getattr(service, "list_versions", None)
        if not callable(reader):
            self._apply_version_rows(
                generation,
                strategy_id,
                (),
                unavailable="保存版本服務未提供讀取方法。",
            )
            return
        worker = TaskWorker(reader, strategy_id)
        self._version_load_worker = worker
        self._version_load_request = (generation, strategy_id)
        worker.finished.connect(self._on_version_load_finished)
        worker.error.connect(self._on_version_load_error)
        worker.cancelled.connect(self._on_version_load_cancelled)
        worker.native_thread_finished.connect(self._on_version_worker_finished)
        worker.native_thread_finished.connect(worker.deleteLater)
        try:
            worker.start()
        except Exception as exc:
            self._apply_version_rows(
                generation,
                strategy_id,
                (),
                unavailable=str(exc),
            )
            self._release_version_worker(worker)
            worker.deleteLater()

    def _on_version_load_finished(self, rows: object) -> None:
        worker = self._version_load_worker
        request = self._version_load_request
        if worker is None or request is None:
            return
        generation, strategy_id = request
        if not self._is_current_version_request(worker, generation, strategy_id):
            return
        self._apply_version_rows(
            generation,
            strategy_id,
            rows if isinstance(rows, list) else (),
        )

    def _on_version_load_error(self, message: str) -> None:
        worker = self._version_load_worker
        request = self._version_load_request
        if worker is None or request is None:
            return
        generation, strategy_id = request
        if not self._is_current_version_request(worker, generation, strategy_id):
            return
        self._apply_version_rows(
            generation,
            strategy_id,
            (),
            unavailable=str(message or "保存版本來源無法讀取。"),
        )

    def _on_version_load_cancelled(self) -> None:
        self._on_version_load_error("保存版本讀取已取消。")

    def _is_current_version_request(
        self, worker: TaskWorker, generation: int, strategy_id: str
    ) -> bool:
        return (
            not self._version_load_closing
            and self._version_load_worker is worker
            and generation == self._version_load_generation
            and strategy_id == self._selected_strategy_id
        )

    def _apply_version_rows(
        self,
        generation: int,
        strategy_id: str,
        rows: object,
        *,
        unavailable: str = "",
    ) -> None:
        if (
            self._version_load_closing
            or generation != self._version_load_generation
            or strategy_id != self._selected_strategy_id
        ):
            return
        saved_rows = rows if isinstance(rows, list) else []
        choices = self._choices_for(strategy_id, saved_rows)
        self._choices = choices
        self.version_combo.blockSignals(True)
        self.version_combo.clear()
        for choice in choices:
            saved_id = choice.saved["version_id"] if choice.saved is not None else "—"
            label = f"保存版 {choice.version} · {saved_id}" if choice.saved is not None else f"登記執行版 {choice.version}"
            row = [QStandardItem(text) for text in (label, saved_id, choice.version)]
            row[0].setData(choice, Qt.ItemDataRole.UserRole)
            for item in row:
                item.setEditable(False)
                item.setToolTip(item.text())
            self._version_model.appendRow(row)
        self.version_combo.blockSignals(False)
        self.version_combo.setEnabled(bool(choices))
        self.version_status_label.setToolTip(
            unavailable.splitlines()[0] if unavailable else ""
        )
        if unavailable:
            self.version_status_label.setText(
                "保存版本來源不可用；目前僅顯示登記版本。"
            )
            can_retry = bool(
                self._version_service is not None
                and callable(getattr(self._version_service, "list_versions", None))
            )
            self.retry_versions_button.setVisible(can_retry)
            self.retry_versions_button.setEnabled(can_retry)
        else:
            saved_count = sum(1 for choice in choices if choice.saved is not None)
            self.version_status_label.setText(
                f"保存版本來源已讀取；符合此策略 {saved_count} 筆。"
            )
            self.retry_versions_button.setVisible(False)
            self.retry_versions_button.setEnabled(False)
        if choices:
            self.version_combo.setCurrentIndex(0)
            self._render_choice(choices[0])
        else:
            self._render_choice(None)

    def _retry_saved_versions(self) -> None:
        strategy_id = self._selected_strategy_id
        if (
            self._version_load_closing
            or not isinstance(strategy_id, str)
            or strategy_id not in self._strategies
            or self._version_service is None
            or not callable(getattr(self._version_service, "list_versions", None))
        ):
            return
        self._version_load_generation += 1
        generation = self._version_load_generation
        strategy_name = str(self._strategies[strategy_id].get("name") or strategy_id)
        self._clear_details(f"{strategy_name}｜讀取版本中…")
        self.version_combo.clear()
        self.version_status_label.setText("讀取保存版本中…")
        self.version_status_label.setToolTip("")
        self.retry_versions_button.setVisible(False)
        self.retry_versions_button.setEnabled(False)
        if self._version_load_worker is not None:
            self._pending_version_load = (generation, strategy_id)
            return
        self._start_version_load(generation, strategy_id)

    def _on_version_worker_finished(self) -> None:
        worker = self._version_load_worker
        if worker is not None:
            self._release_version_worker(worker)

    def _release_version_worker(self, worker: TaskWorker) -> None:
        if self._version_load_worker is not worker:
            return
        self._version_load_worker = None
        self._version_load_request = None
        pending = self._pending_version_load
        self._pending_version_load = None
        if (
            pending is not None
            and not self._version_load_closing
            and pending[0] == self._version_load_generation
            and pending[1] == self._selected_strategy_id
        ):
            self._start_version_load(*pending)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._version_load_closing = True
        self._version_load_generation += 1
        self._pending_version_load = None
        worker = self._version_load_worker
        if worker is not None and worker.isRunning():
            worker.cancel(cooperative=True, wait=False)
        super().closeEvent(event)

    def _choices_for(
        self, strategy_id: str, saved_rows: list[dict[str, Any]]
    ) -> list[_VersionChoice]:
        current_version = _semantic_version(self._strategies.get(strategy_id))
        metadata_by_version: dict[str, dict[str, Any] | None] = {}

        def metadata_for(version: str) -> dict[str, Any] | None:
            if version in metadata_by_version:
                return metadata_by_version[version]
            try:
                metadata_by_version[version] = _metadata_dict(
                    self._registry.get_strategy_meta(strategy_id, version=version)
                )
            except Exception:
                metadata_by_version[version] = None
            return metadata_by_version[version]

        choices = []
        if current_version:
            choices.append(_VersionChoice(strategy_id, current_version, metadata_for(current_version), None))
        seen_ids: set[str] = set()
        for row in saved_rows:
            if not isinstance(row, dict) or row.get("strategy_id") != strategy_id:
                continue
            version = row.get("strategy_version")
            version_id = row.get("version_id")
            if (isinstance(version, str) and version and version == version.strip()
                    and isinstance(version_id, str) and version_id and version_id == version_id.strip()
                    and version_id not in seen_ids):
                seen_ids.add(version_id)
                choices.append(_VersionChoice(strategy_id, version, metadata_for(version), deepcopy(row)))
        return choices

    def _on_version_changed(self, index: int) -> None:
        choice = self.version_combo.itemData(index)
        self._render_choice(choice if isinstance(choice, _VersionChoice) else None)

    def _render_choice(self, choice: _VersionChoice | None) -> None:
        self._current_preview_choice = choice
        if choice is None:
            self._clear_details("此策略沒有可核對的語意版本")
            self._update_version_diff_card()
            return
        meta = choice.metadata or {}
        saved = choice.saved or {}
        self.strategy_title.setText(str(meta.get("name") or self._strategies.get(choice.strategy_id, {}).get("name") or choice.strategy_id))
        values = {
            "strategy_id": choice.strategy_id,
            "family": meta.get("family"),
            "description": meta.get("description"),
            "entry": meta.get("entry"),
            "exit": meta.get("exit"),
            "regime": meta.get("regime"),
            "risk_description": meta.get("risk_description"),
            "parameter_schema": meta.get("params", meta.get("default_params")),
            "saved_parameters": saved.get("params"),
            "saved_config": saved.get("config"),
            "required_features": meta.get("required_features"),
            "data_assumptions": meta.get("data_assumptions"),
            "cost": meta.get("cost"),
            "qualification": meta.get("qualification"),
            "validation_status": saved.get("validation_status"),
            "metadata_source": (
                "策略登記 metadata（缺欄位顯示未提供）；保存驗證狀態取自 StrategyVersion"
                if saved else "策略登記 metadata（缺欄位顯示未提供）；無匹配保存版本"
            ),
            "source_identity": (
                f"策略 {choice.strategy_id}｜版本 {choice.version}｜"
                f"保存版本 ID {_plain(saved.get('version_id'))}｜來源回測 {_plain(saved.get('source_run_id'))}"
                if saved else f"策略 {choice.strategy_id}｜版本 {choice.version}｜未提供保存版本身份"
            ),
        }
        for key, value in values.items():
            text = _format_parameter_schema(value) if key in ("parameter_schema", "saved_parameters") else _plain(value)
            self.detail_labels[key].setText(text)
        self._populate_parameter_table(values.get("parameter_schema"))
        self._update_completeness_summary(values)
        self._sync_missing_row_visibility()
        self._update_version_diff_card()
        self._sync_selection_action()

    def _populate_parameter_table(self, value: Any) -> None:
        table = getattr(self, "parameter_table", None)
        if table is None:
            return
        if not isinstance(value, dict) or not value:
            table.setRowCount(0)
            table.setFixedHeight(54)
            return
        table.setRowCount(len(value))
        for idx, (name, spec) in enumerate(value.items()):
            if isinstance(spec, dict):
                desc = str(spec.get("description") or name)
                default_val = str(spec["default"]) if "default" in spec else "—"
                choices_val = (
                    "／".join(str(c) for c in spec["choices"])
                    if spec.get("choices")
                    else "—"
                )
            else:
                desc = str(name)
                default_val = str(spec)
                choices_val = "—"
            c0 = QTableWidgetItem(desc)
            c0.setToolTip(f"參數鍵：{name}")
            c1 = QTableWidgetItem(default_val)
            c1.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            c2 = QTableWidgetItem(choices_val)
            for col_idx, item in enumerate((c0, c1, c2)):
                table.setItem(idx, col_idx, item)
        self._fit_parameter_table_height()
        QTimer.singleShot(0, self, self._fit_parameter_table_height)

    def _fit_parameter_table_height(self) -> None:
        table = getattr(self, "parameter_table", None)
        if table is None or self._version_load_closing:
            return
        if table.rowCount() == 0:
            table.setFixedHeight(54)
            return
        table.resizeRowsToContents()
        hdr = table.horizontalHeader()
        hdr_h = max(hdr.height(), hdr.sizeHint().height(), 32)
        rows_h = sum(table.rowHeight(r) + 2 for r in range(table.rowCount()))
        total_h = hdr_h + rows_h + 2 * table.frameWidth() + 8
        if total_h <= 540:
            table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            table.setFixedHeight(max(76, total_h))
        else:
            table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            table.setFixedHeight(540)
        table.updateGeometry()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        QTimer.singleShot(0, self, self._fit_parameter_table_height)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        if hasattr(self, "_version_diff_columns_layout"):
            self._version_diff_columns_layout.setDirection(
                QBoxLayout.TopToBottom if self.width() < 760 else QBoxLayout.LeftToRight
            )
        QTimer.singleShot(0, self, self._fit_parameter_table_height)

    def _clear_details(self, title: str) -> None:
        self._current_preview_choice = None
        self.strategy_title.setText(title)
        self.select_button.setEnabled(False)
        self.select_button.setText("以登記版準備回測")
        self.version_combo.setEnabled(False)
        for label in self.detail_labels.values():
            label.setText("未提供")
        self._populate_parameter_table(None)
        self.completeness_summary_label.setText("尚未載入策略欄位完整度。")
        self._sync_missing_row_visibility()
        self._update_version_diff_card()

    def _update_completeness_summary(self, values: dict[str, Any]) -> None:
        """清楚區分已定義項目與影響回測或判讀的缺漏欄位。"""
        field_titles = {
            "family": "策略家族",
            "entry": "入場條件",
            "exit": "出場條件",
            "regime": "適用情境",
            "risk_description": "風險與限制",
            "required_features": "必要資料",
            "data_assumptions": "資料假設",
            "cost": "成本假設",
            "qualification": "來源資格",
        }
        present = [
            title for key, title in field_titles.items()
            if _plain(values.get(key)) != "未提供"
        ]
        missing_rule = [
            title for key, title in (
                ("family", "策略家族"), ("entry", "入場條件"), ("exit", "出場條件"),
                ("regime", "適用情境"), ("risk_description", "風險與限制"),
            )
            if _plain(values.get(key)) == "未提供"
        ]
        missing_bt = [
            title for key, title in (
                ("required_features", "必要資料"), ("data_assumptions", "資料假設"),
                ("cost", "成本假設"), ("qualification", "來源資格"),
            )
            if _plain(values.get(key)) == "未提供"
        ]
        lines = []
        if present:
            lines.append("已提供：" + "、".join(present))
        if missing_rule:
            lines.append("判讀未提供（預設收合，不推定分類）：" + "、".join(missing_rule))
        if missing_bt:
            lines.append("影響回測／資格判讀之缺漏：" + "、".join(missing_bt) + "（前往回測前請依實際參數設定與檢查）。")
        if not missing_rule and not missing_bt:
            lines.append("所有核心說明與回測假設欄位均已提供。")
        present_summary = f"說明欄位 {len(present)} / {len(field_titles)}"
        summary = (
            f"{present_summary}｜規則與風險未提供 {len(missing_rule)} 項｜"
            f"影響回測／資格判讀之缺漏 {len(missing_bt)} 項"
            if missing_rule or missing_bt else "核心說明與回測假設皆已提供。"
        )
        self.completeness_summary_label.setText(summary)
        self.completeness_summary_label.setToolTip("\n".join(lines))

    def _sync_missing_row_visibility(self) -> None:
        show_all = self.show_missing_fields_toggle.isChecked()
        always_visible = {"strategy_id", "description"}
        # 摘要卡不在表單中，缺值收合後要重排，避免留下空格。
        visible_cards = []
        for key, card in self.strategy_summary_cards.items():
            if key == "description":
                continue
            self.strategy_summary_grid.removeWidget(card)
            if show_all or self.detail_labels[key].text() != "未提供":
                visible_cards.append(card)
            else:
                card.hide()
        for index, card in enumerate(visible_cards):
            span = 2 if index % 2 == 0 and index == len(visible_cards) - 1 else 1
            self.strategy_summary_grid.addWidget(card, 1 + index // 2, index % 2, 1, span)
            card.show()
        for form in (self.details, self.qualification_details):
            any_visible = False
            for key, label in self.detail_labels.items():
                field_widget = self.parameter_table if key == "parameter_schema" else label
                field_title_widget = form.labelForField(field_widget)
                if field_title_widget is None:
                    continue
                visible = show_all or (key in always_visible) or (label.text() != "未提供")
                field_title_widget.setVisible(visible)
                field_widget.setVisible(visible)
                if visible:
                    any_visible = True
            if form is self.qualification_details:
                self.qualification_group.setVisible(any_visible)

    @staticmethod
    def _extract_choice_params(choice: _VersionChoice) -> dict[str, Any]:
        saved = choice.saved or {}
        if isinstance(saved.get("params"), dict):
            return dict(saved["params"])
        meta = choice.metadata or {}
        raw = meta.get("params", meta.get("default_params"))
        if not isinstance(raw, dict):
            return {}
        out: dict[str, Any] = {}
        for k, v in raw.items():
            if isinstance(v, dict) and "default" in v:
                out[str(k)] = v["default"]
            else:
                out[str(k)] = v
        return out

    def set_applied_strategy(
        self,
        strategy_id: str,
        version: str,
        *,
        version_id: str | None = None,
        params: dict[str, Any] | None = None,
    ) -> None:
        """記錄目前已套用至回測的策略與版本，供與目前預覽版本並排比較差異。"""
        meta = self._strategies.get(strategy_id, {})
        name = str(meta.get("name") or strategy_id)
        self._applied_snapshot = {
            "strategy_id": strategy_id,
            "name": name,
            "version": version,
            "version_id": version_id,
            "params": dict(params) if isinstance(params, dict) else {},
        }
        self._update_version_diff_card()

    def _update_version_diff_card(self) -> None:
        if not hasattr(self, "applied_version_summary_label"):
            return
        applied = self._applied_snapshot
        if applied is None:
            self.applied_version_summary_label.setText(
                "尚未套用至回測草稿（點擊右上角按鈕即可套用）"
            )
        else:
            saved_part = f"｜保存 ID {applied['version_id']}" if applied.get("version_id") else "｜登記執行版"
            self.applied_version_summary_label.setText(
                f"{applied['name']} ({applied['strategy_id']})\n"
                f"版本 {applied['version']}{saved_part}"
            )

        choice = self._current_preview_choice
        if choice is None:
            self.preview_version_summary_label.setText("尚未選取策略或版本")
            self.version_diff_summary_label.setText("差異摘要：請先於左側選取策略以預覽版本內容。")
            return

        meta = choice.metadata or {}
        preview_name = str(meta.get("name") or self._strategies.get(choice.strategy_id, {}).get("name") or choice.strategy_id)
        saved_id = choice.saved["version_id"] if choice.saved is not None else None
        preview_params = self._extract_choice_params(choice)
        saved_part = f"｜保存 ID {saved_id}" if saved_id else "｜登記執行版"
        self.preview_version_summary_label.setText(
            f"{preview_name} ({choice.strategy_id})\n"
            f"版本 {choice.version}{saved_part}｜參數 {len(preview_params)} 項"
        )

        if applied is None:
            self.version_diff_summary_label.setText(
                f"差異摘要：尚未套用任何版本；目前預覽為 {choice.strategy_id} v{choice.version}"
                f"{'（保存版 ' + saved_id + '）' if saved_id else '（登記執行版）'}。"
            )
            return

        diffs: list[str] = []
        if applied["strategy_id"] != choice.strategy_id:
            diffs.append(f"策略不同（已套用 {applied['strategy_id']} → 預覽 {choice.strategy_id}）")
        elif applied["version"] != choice.version or applied.get("version_id") != saved_id:
            diffs.append(
                f"版本不同（已套用 v{applied['version']}{'/' + applied['version_id'] if applied.get('version_id') else ''} "
                f"→ 預覽 v{choice.version}{'/' + saved_id if saved_id else ''}）"
            )

        applied_params = applied.get("params") or {}
        if applied["strategy_id"] == choice.strategy_id and (applied_params or preview_params):
            all_keys = list(dict.fromkeys([*applied_params.keys(), *preview_params.keys()]))
            changed = [
                f"{k}: {applied_params.get(k, '預設')} → {preview_params.get(k, '預設')}"
                for k in all_keys
                if applied_params.get(k) != preview_params.get(k)
            ]
            if changed:
                diffs.append("參數差異：" + "；".join(changed[:4]) + (" 等" if len(changed) > 4 else ""))

        if not diffs:
            self.version_diff_summary_label.setText("差異摘要：目前預覽版本與已套用至回測草稿的版本完全一致。")
            self.version_diff_summary_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.status_success}; font-size: 11px; font-weight: 600; border: none;"
            )
        else:
            self.version_diff_summary_label.setText("差異摘要：" + "｜".join(diffs))
            self.version_diff_summary_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.status_warning}; font-size: 11px; font-weight: 600; border: none;"
            )

    def _emit_selected_strategy(self) -> None:
        choice = self.version_combo.currentData()
        if not self.select_button.isEnabled() or not isinstance(choice, _VersionChoice):
            return
        if choice.saved is not None:
            params = deepcopy(choice.saved["params"])
            self.set_applied_strategy(
                choice.strategy_id,
                choice.version,
                version_id=choice.saved["version_id"],
                params=params if isinstance(params, dict) else {},
            )
            self.savedParametersSelected.emit(
                choice.strategy_id, choice.version, choice.saved["version_id"], params,
            )
        elif self._choice_can_apply(choice):
            self.set_applied_strategy(
                choice.strategy_id,
                choice.version,
                params=self._extract_choice_params(choice),
            )
            self.strategySelected.emit(choice.strategy_id, choice.version)

    def _sync_selection_action(self) -> None:
        choice = self.version_combo.currentData()
        selected = self._find_strategy_item(self._selected_strategy_id)
        hidden = selected is not None and selected.isHidden()
        self.selection_notice.setText(
            f"仍選取 {self._selected_strategy_id}。請清除搜尋或選取可見策略。"
            if hidden else ""
        )
        self.selection_notice.setVisible(hidden)
        saved = choice.saved if isinstance(choice, _VersionChoice) else None
        self.select_button.setText(
            "複製此保存版參數為新草稿" if saved is not None else "以登記版準備回測"
        )
        ready = False
        if isinstance(choice, _VersionChoice) and self.version_combo.isEnabled() and not hidden:
            ready = isinstance(saved.get("params"), dict) if saved is not None else self._choice_can_apply(choice)
        self.select_button.setEnabled(ready)
        self.select_button.setToolTip(
            "目前選取無法套用；請選取可使用的版本或清除搜尋。" if not ready
            else "只準備新草稿，保留原保存紀錄。" if saved is not None
            else "準備目前登記執行版本的回測草稿。"
        )

    def _choice_can_apply(self, choice: _VersionChoice) -> bool:
        return choice.selectable and (
            self._can_apply is None or self._can_apply(choice.strategy_id, choice.version)
        )
