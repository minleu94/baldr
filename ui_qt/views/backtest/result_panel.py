"""
回測結果面板
包含所有實驗摘要、圖表、最佳化結果、比較與批次/推薦結果呈現分頁
"""

import logging
import os
from typing import Any
from copy import deepcopy

from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QListView, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QGroupBox, QTableView, QTextEdit, QComboBox, 
    QHeaderView, QListWidget, QListWidgetItem, QTabWidget, QPushButton, QLineEdit,
    QProgressBar, QSizePolicy,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from ui_qt.views.research_lab.run_registry_compare_widget import RunRegistryCompareWidget
from ui_qt.views.backtest.analyst_diagnostics_widget import AnalystDiagnosticsWidget
from app_module.decision_quality_dashboard_service import create_decision_quality_dashboard_service
from app_module.evidence_operations_history_dashboard_service import create_evidence_operations_history_dashboard_service
from app_module.evidence_weekly_history_save_service import save_candidate_weekly_review_history
from app_module.evidence_action_item_lifecycle import EvidenceActionItemLifecycleService
from app_module.forward_performance_dashboard_service import create_forward_performance_dashboard_service
from app_module.live_research_gap_dashboard_service import create_live_research_gap_dashboard_service
from app_module.scheduled_evidence_status_service import ScheduledEvidenceStatusService
from app_module.backtest_optimization_stability import OptimizationStabilitySummary
from app_module.signal_decay_dashboard_service import create_signal_decay_dashboard_service
from app_module.weekly_review_approval_service import create_weekly_review_approval_service
from ui_qt.views.evidence_review_view import EvidenceReviewView
from ui_qt.views.forward_performance_view import ForwardPerformanceView
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.monthly_return_heatmap import (
    EquityDrawdownPreviewWidget,
    MonthlyReturnHeatmapWidget,
)
from ui_qt.widgets.table_style import apply_financial_table_style
from ui_qt.widgets.layout_helpers import (
    create_more_actions_button,
    create_scroll_area,
    ensure_visible_rows,
)

logger = logging.getLogger(__name__)


class ResearchHistoryLookupWidget(QWidget):
    """三個既有 store 的共同查找入口；選取失效或取消不套舊 callback。"""

    def __init__(self, lookup, on_open, parent=None, *, performance_reader=None, performance_card=None):
        super().__init__(parent)
        self.lookup = lookup
        self.on_open = on_open
        self._owner = getattr(on_open, "__self__", None)
        self._worker = None
        self._request_id = 0
        self._closed = False
        self._entries = ()
        from app_module.research_history_lookup import REGISTRY_RESULT_TYPES
        self.performance_reader = performance_reader
        self.performance_card = performance_card
        self._registry_result_types = REGISTRY_RESULT_TYPES
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("查找名稱、股票、run ID 或結果種類")
        self.search.setAccessibleName("研究歷史查找文字")
        self.refresh = QPushButton("查找既有歷史")
        self.refresh.clicked.connect(self.refresh_entries)
        self.cancel = QPushButton("取消查找")
        self.cancel.clicked.connect(self.cancel_pending)
        controls.addWidget(self.search, 1)
        controls.addWidget(self.refresh)
        controls.addWidget(self.cancel)
        layout.addLayout(controls)
        self.entries = QListWidget()
        self.entries.setAccessibleName("legacy 與 Registry 研究歷史")
        self.entries.setMaximumHeight(160)
        self.entries.currentItemChanged.connect(self._selection_changed)
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.entries)
        self.status = QLabel("按查找讀取既有來源；不會建立資料庫或執行回測。每來源最多 200 筆。")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        self.open_result = QPushButton("開啟原結果")
        self.open_result.setEnabled(False)
        self.open_result.clicked.connect(self.open_selected)
        self.open_rule = QPushButton("查看保存規則")
        self.open_rule.setEnabled(False)
        self.open_rule.clicked.connect(lambda: self.open_selected(rule=True))
        self.show_history_card_button = QPushButton("查看歷史卡")
        self.show_history_card_button.setEnabled(False)
        self.show_history_card_button.clicked.connect(self.show_history_card)
        self.metadata_button = QPushButton("查看保存 metadata 與原因")
        self.metadata_button.clicked.connect(self.show_metadata)
        actions.addWidget(self.open_result)
        actions.addWidget(self.open_rule)
        actions.addWidget(self.show_history_card_button)
        actions.addWidget(self.metadata_button)
        layout.addLayout(actions)

    def show_metadata(self):
        from PySide6.QtWidgets import QDialog, QDialogButtonBox
        item = self.entries.currentItem()
        if item is None:
            return
        entry = item.data(Qt.ItemDataRole.UserRole)
        from ui_qt.views.backtest.research_run_evidence_summary import (
            summarize_research_run_evidence,
        )
        dialog = QDialog(self)
        dialog.setWindowTitle("原保存 metadata／支援界線")
        dialog.resize(680, 480)
        layout = QVBoxLayout(dialog)
        text = QTextEdit()
        text.setReadOnly(True)
        text.setPlainText(
            f"{entry.source_kind}／{entry.run_type}\n{entry.unsupported_reason}\n"
            f"--- 保存證據摘要 ---\n"
            f"{summarize_research_run_evidence(entry.metadata_json)}\n"
            f"metadata hash：{entry.metadata_sha256}\n"
            f"context hash：{entry.context_sha256}\n{entry.metadata_json}"
        )
        layout.addWidget(text)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        from ui_qt.utils.date_format import localize_button_box
        localize_button_box(buttons)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def _selection_changed(self, *_):
        self.cancel_pending()
        item = self.entries.currentItem()
        entry = item.data(Qt.ItemDataRole.UserRole) if item else None
        self.open_result.setEnabled(bool(entry and entry.result_supported))
        self.open_rule.setEnabled(bool(entry and entry.source_kind == "registry" and entry.run_type in
                                      {"single_backtest", "batch_backtest_stock", "fixed_basket_stock"}))
        self.show_history_card_button.setEnabled(bool(
            entry and entry.source_kind == "registry" and entry.result_supported is True
            and type(entry.run_type) is str and entry.run_type in self._registry_result_types
            and self.performance_reader is not None and self.performance_card is not None
        ))
        if entry:
            from ui_qt.views.backtest.research_run_evidence_summary import (
                summarize_research_run_evidence,
            )
            self.status.setText(
                f"{entry.source_kind}／{entry.run_type}｜"
                f"{entry.start_date or '未知'}～{entry.end_date or '未知'}｜"
                f"{entry.unsupported_reason or '按開啟核對原結果；比較資格仍由原比較入口決定。'}\n"
                f"{summarize_research_run_evidence(entry.metadata_json)}"
            )
            self.status.setToolTip(entry.metadata_json)

    def cancel_pending(self):
        self._request_id += 1
        if self._worker is not None:
            self._worker.cancel(cooperative=True, wait=False)
        if self.performance_card is not None:
            self.performance_card.clear_selection()
        self.status.setText("查找／開啟已取消；原結果保持。")

    def invalidate_and_clear(self):
        """新研究開始時取消歷史讀取並立即清卡。"""
        self.cancel_pending()

    def _filter(self, *_):
        self.entries.clear()
        needle = self.search.text().strip().casefold()
        for entry in self._entries:
            label = f"{entry.run_name}｜{entry.stock_code or '組合／未提供股票'}｜{entry.source_kind}／{entry.run_type}｜{entry.created_at}"
            if needle and needle not in (label + entry.run_id).casefold():
                continue
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, entry)
            item.setToolTip(entry.run_id + "\n" + entry.unsupported_reason)
            self.entries.addItem(item)

    def _start(self, task, apply, *, on_error=None):
        from ui_qt.workers.task_worker import TaskWorker
        if self._closed or self._worker is not None:
            return
        self._request_id += 1
        token = self._request_id
        def failed(message, *, presentation=False):
            if on_error is not None:
                on_error(message)
            elif presentation:
                self.status.setText("原結果呈現失敗：" + message)
            else:
                self.status.setText("來源讀取失敗；沒有套用部分結果：" + message)
        worker = TaskWorker(task)
        self._worker = worker
        self.refresh.setEnabled(False)
        def finished(value):
            if not self._closed and token == self._request_id:
                try:
                    apply(value)
                except Exception as exc:
                    failed(str(exc), presentation=True)
        def error(message):
            if not self._closed and token == self._request_id:
                failed(message)
        def cleanup():
            self._worker = None
            self.refresh.setEnabled(True)
            worker.deleteLater()
        worker.finished.connect(finished)
        worker.error.connect(error)
        worker.native_thread_finished.connect(cleanup)
        worker.start()

    def refresh_entries(self):
        if self._closed or self._worker is not None:
            return
        self.invalidate_and_clear()
        self.status.setText("查找既有來源中…")
        def apply(page):
            self._entries = page.entries
            self._filter()
            self.status.setText(f"讀取 {len(page.entries)} 筆；每來源上限 {page.per_source_limit}。"
                                + ("缺件／無法讀取：" + "；".join(page.diagnostics) if page.diagnostics else ""))
        self._start(self.lookup.list_entries, apply)

    def _history_card_failed(self, _message):
        if self.performance_card is not None:
            self.performance_card.clear_selection()
        self.status.setText("歷史卡讀取失敗；沒有套用部分結果。")

    def show_history_card(self):
        if self._closed:
            return
        item = self.entries.currentItem()
        if item is None or self._worker is not None:
            if self.performance_card is not None:
                self.performance_card.clear_selection()
            return
        expected = item.data(Qt.ItemDataRole.UserRole)
        if (
            getattr(expected, "source_kind", None) != "registry"
            or getattr(expected, "result_supported", None) is not True
            or type(getattr(expected, "run_type", None)) is not str
            or expected.run_type not in self._registry_result_types
            or self.performance_reader is None
            or self.performance_card is None
        ):
            if self.performance_card is not None:
                self.performance_card.clear_selection()
            return

        owner = self._owner
        owner_generation = getattr(owner, "_execution_generation", None)
        card_generation = self.performance_card.begin_selection(expected)

        def task(cancel_callback):
            def check_cancel():
                return (
                    bool(cancel_callback())
                    or self._closed
                    or owner_generation != getattr(owner, "_execution_generation", None)
                )
            return self.performance_reader.read_selected(
                expected,
                check_cancel=check_cancel,
            )

        def apply(card):
            if self._closed or owner_generation != getattr(owner, "_execution_generation", None):
                if getattr(self.performance_card, "generation", None) == card_generation:
                    self.performance_card.clear_selection()
                return
            self.performance_card.present_card(card_generation, expected, card)

        self.status.setText("核對所選 Registry 歷史結果中…")
        self._start(task, apply, on_error=self._history_card_failed)

    def open_selected(self, *, rule=False):
        if self._closed:
            return
        item = self.entries.currentItem()
        if item is None or self._worker is not None:
            return
        expected = item.data(Qt.ItemDataRole.UserRole)
        if not expected.result_supported:
            self.status.setText(expected.unsupported_reason + "\n" + expected.metadata_json)
            return
        generation = getattr(self._owner, "_execution_generation", None)
        def task():
            result = self.lookup.resolve(expected)
            if rule:
                from app_module.saved_strategy_rule_card import load_saved_strategy_rule_card
                return load_saved_strategy_rule_card(self.lookup.registry, result.result.metadata)
            return result
        def apply(result):
            if generation != getattr(self._owner, "_execution_generation", None):
                self.status.setText("研究已換成新執行；原開啟請求已忽略。")
                return
            if rule:
                from ui_qt.widgets.strategy_rule_card_dialog import StrategyRuleCardDialog
                dialog = StrategyRuleCardDialog(result.rule_card, result=result, parent=self)
                if result.rule_card.rule_status == "execution_contract_bound" and result.source_status == "source_ref_only":
                    dialog.qualification.setText("原執行的規則、成本與來源已核對；績效與正式資格仍不可評，不代表投資有效。")
                dialog.exec()
            else:
                self.on_open(result)
                result_panel = getattr(self._owner, "result_panel", None)
                history_button = getattr(result_panel, "research_history_button", None)
                if history_button is not None:
                    history_button.setChecked(False)
            self.status.setText("已核對原保存來源；沒有重跑或改寫來源。")
        self.status.setText("核對 exact kind／run／hash／股票／context 中…")
        self._start(task, apply)

    def closeEvent(self, event):
        self._closed = True
        self.cancel_pending()
        super().closeEvent(event)


class OptimizationStabilityDistribution(QWidget):
    """顯示單次保留 Top-5 有值參數的眾數集中度。"""

    MAX_VISIBLE_PARAMETERS = 8

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("optimizationStabilityDistribution")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(4, 2, 4, 2)
        self._layout.setSpacing(3)
        self.scope_label = QLabel(
            "依有效 objective 排序的目前保留最多前五名；條長是其中有值參數的眾數占比（bp）。"
            "不代表完整參數面、穩健性、OOS、績效或資格。"
        )
        self.scope_label.setAccessibleName("最佳化參數集中度範圍說明")
        self.scope_label.setWordWrap(True)
        self.scope_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.scope_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8pt;")
        self._layout.addWidget(self.scope_label)
        self._rows_layout = QVBoxLayout()
        self._rows_layout.setContentsMargins(0, 0, 0, 0)
        self._rows_layout.setSpacing(2)
        self._layout.addLayout(self._rows_layout)
        self._rows: list[QWidget] = []
        self.hide()

    def set_summary(self, summary: OptimizationStabilitySummary | None) -> None:
        self._clear_rows()
        if summary is None or summary.status != "available" or not summary.parameters:
            self.hide()
            return

        parameters = summary.parameters
        for index, parameter in enumerate(parameters[: self.MAX_VISIBLE_PARAMETERS]):
            row = QWidget(self)
            row.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(6)

            name_label = QLabel(parameter.name)
            name_label.setObjectName(f"optimizationParameterName_{index}")
            name_label.setMinimumWidth(80)
            name_label.setMaximumWidth(190)
            name_label.setToolTip(parameter.name)
            name_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 9pt;")
            row_layout.addWidget(name_label)

            value_bp = parameter.top5_concentration_bp
            present = parameter.top5_present_count
            total = parameter.top5_total_count
            if (
                type(value_bp) is int
                and 0 <= value_bp <= 10_000
                and type(present) is int
                and type(total) is int
                and 0 < present <= total
                and total > 0
            ):
                bar = QProgressBar(row)
                bar.setObjectName(f"optimizationConcentrationBar_{index}")
                bar.setRange(0, 10_000)
                bar.setValue(value_bp)
                bar.setTextVisible(False)
                bar.setFixedHeight(10)
                bar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                bar.setAccessibleName(f"{parameter.name} Top-5 有值參數眾數集中度")
                bar.setToolTip(
                    f"集中度 {value_bp} bp；Top-5 有值參數 {present}/{total}"
                )
                bar.setStyleSheet(
                    f"QProgressBar {{ border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 3px; }}"
                    "QProgressBar::chunk { background-color: #5B8DB8; border-radius: 2px; }"
                )
                row_layout.addWidget(bar, stretch=1)
                value_text = f"{value_bp} bp ({present}/{total})"
            else:
                value_text = f"未知 ({present}/{total})"
            value_label = QLabel(value_text)
            value_label.setObjectName(f"optimizationConcentrationValue_{index}")
            value_label.setMinimumWidth(105)
            value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            value_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 8pt;")
            row_layout.addWidget(value_label)
            self._rows_layout.addWidget(row)
            self._rows.append(row)

        omitted = len(parameters) - self.MAX_VISIBLE_PARAMETERS
        if omitted > 0:
            label = QLabel(f"另有 {omitted} 個參數；其餘仍見上方完整文字摘要。")
            label.setObjectName("optimizationConcentrationOmitted")
            label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8pt;")
            self._rows_layout.addWidget(label)
            self._rows.append(label)
        self.show()

    def _clear_rows(self) -> None:
        for row in self._rows:
            self._rows_layout.removeWidget(row)
            row.hide()
            row.setParent(None)
            row.deleteLater()
        self._rows.clear()


class BacktestResultPanel(QWidget):
    """回測結果面板"""

    _BACKTEST_MATPLOTLIB_FIGURE_SIZE = (10.8, 3.2)
    
    def __init__(self, parent_view, parent=None):
        """初始化結果面板
        
        Args:
            parent_view: 父視圖 BacktestView 實例，用於獲取服務和回調方法
            parent: 父窗口
        """
        super().__init__(parent)
        self.parent_view = parent_view
        
        # 預留的 trades_model 內部變數
        self._trades_model = None
        self._charts_available = False
        self._chart_widgets_initialized = False
        self._chart_widgets = {}
        self._chart_content_layouts = {}
        self._chart_placeholders = {}
        self._chart_error_labels = {}
        self._pending_chart_plots = {}
        self._rendered_chart_fingerprints: dict[str, str] = {}
        self._chart_tab_names: tuple[str, ...] = (
            "equity_chart",
            "drawdown_chart",
            "return_hist",
            "holding_hist",
        )
        self._portfolio_chart_widgets_initialized = False
        self._portfolio_chart_widgets = {}
        self._portfolio_chart_content_layouts = {}
        self._portfolio_chart_placeholders = {}
        self._portfolio_chart_error_labels = {}
        self._pending_portfolio_chart_plots = {}
        self._rendered_portfolio_chart_fingerprints: dict[str, str] = {}
        self._portfolio_chart_tab_names: tuple[str, ...] = (
            "portfolio_equity_chart",
            "portfolio_drawdown_chart",
        )
        self._pending_summary_equity_series: Any = None
        self._summary_equity_dirty = False
        self._pending_monthly_heatmap_series: Any = None
        self._monthly_heatmap_dirty = False
        
        self._setup_ui()
        
    @property
    def trades_model(self):
        return self._trades_model
        
    @trades_model.setter
    def trades_model(self, value):
        self._trades_model = value

    def set_trades_table_model(self, model) -> None:
        self._trades_model = model
        self.trades_table.setModel(model)
        has_rows = model is not None and model.rowCount() > 0
        self.trades_table.setVisible(has_rows)
        self.trades_empty_status.setVisible(not has_rows)
        self.trades_group.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding if has_rows else QSizePolicy.Policy.Maximum,
        )
        self._sync_unexecuted_guide_visibility()

    def _sync_unexecuted_guide_visibility(self) -> None:
        guide = getattr(self, "unexecuted_guide_card", None)
        if guide is None:
            return
        has_summary = bool(self.summary_text.toPlainText().strip())
        has_trades = self._trades_model is not None and self._trades_model.rowCount() > 0
        guide.setVisible(not has_summary and not has_trades)

    @property
    def charts_available(self) -> bool:
        return self._charts_available

    @property
    def chart_widgets_initialized(self) -> bool:
        return self._chart_widgets_initialized

    @property
    def portfolio_chart_widgets_initialized(self) -> bool:
        return self._portfolio_chart_widgets_initialized

    @staticmethod
    def _use_eager_charts() -> bool:
        """回退開關：設 BALDR_BACKTEST_EAGER_CHARTS=1 時切回首次一次建立全部圖表與即時重繪。"""
        import os
        raw = str(os.environ.get("BALDR_BACKTEST_EAGER_CHARTS", "")).strip().lower()
        return raw in {"1", "true", "yes", "on"}

    @classmethod
    def _chart_payload_fingerprint(cls, args: tuple, kwargs: dict) -> str:
        """計算圖表繪製參數的確定性內容指紋，同資料版本免重複重繪（不修改原始資料）。"""
        import hashlib
        import pandas as pd

        hasher = hashlib.sha256()

        def _feed(obj: object) -> None:
            if obj is None:
                hasher.update(b"N;")
            elif isinstance(obj, (bool, int, float, str)):
                hasher.update(f"P:{type(obj).__name__}:{obj!r};".encode("utf-8", errors="replace"))
            elif isinstance(obj, pd.Series):
                hasher.update(f"S:{len(obj)}:{obj.name!r}:".encode("utf-8", errors="replace"))
                if len(obj) > 0:
                    hasher.update(f"{obj.index[0]!r}:{obj.index[-1]!r}:".encode("utf-8", errors="replace"))
                    try:
                        hashed = pd.util.hash_pandas_object(obj, index=True)
                        hasher.update(hashed.to_numpy().tobytes())
                    except Exception:
                        hasher.update(repr(obj.tolist()).encode("utf-8", errors="replace"))
            elif isinstance(obj, pd.DataFrame):
                hasher.update(f"D:{obj.shape}:{tuple(obj.columns)!r}:".encode("utf-8", errors="replace"))
                if not obj.empty:
                    try:
                        hashed = pd.util.hash_pandas_object(obj, index=True)
                        hasher.update(hashed.to_numpy().tobytes())
                    except Exception:
                        hasher.update(repr(obj.values.tolist()).encode("utf-8", errors="replace"))
            elif isinstance(obj, (list, tuple)):
                hasher.update(f"L:{len(obj)}[".encode("utf-8"))
                for item in obj:
                    _feed(item)
                hasher.update(b"]")
            elif isinstance(obj, dict):
                hasher.update(f"M:{len(obj)}{{".encode("utf-8"))
                for key in sorted(obj.keys(), key=lambda k: str(k)):
                    _feed(key)
                    _feed(obj[key])
                hasher.update(b"}")
            else:
                hasher.update(f"O:{type(obj).__name__}:{obj!r};".encode("utf-8", errors="replace"))

        _feed(args)
        _feed(kwargs)
        return hasher.hexdigest()

    def _active_chart_name(self) -> str:
        tabs = getattr(self, "chart_tabs", None)
        if tabs is not None and 0 <= tabs.currentIndex() < len(self._chart_tab_names):
            return self._chart_tab_names[tabs.currentIndex()]
        return self._chart_tab_names[0]

    def _is_chart_slot_visible(self, name: str) -> bool:
        if not self._charts_available:
            return False
        if self.result_tab_key(self.result_tabs.currentIndex()) != "charts":
            return False
        return self._active_chart_name() == name

    def _active_portfolio_chart_name(self) -> str:
        tabs = getattr(self, "portfolio_chart_tabs", None)
        if tabs is not None and 0 <= tabs.currentIndex() < len(self._portfolio_chart_tab_names):
            return self._portfolio_chart_tab_names[tabs.currentIndex()]
        return self._portfolio_chart_tab_names[0]

    def _is_portfolio_chart_slot_visible(self, name: str) -> bool:
        if self.result_tab_key(self.result_tabs.currentIndex()) != "recommendation":
            return False
        detail_tabs = getattr(self, "portfolio_detail_tabs", None)
        if detail_tabs is not None and detail_tabs.currentIndex() != 0:
            return False
        return self._active_portfolio_chart_name() == name

    def _chart_widget(self, name: str):
        if name not in {"equity_chart", "drawdown_chart", "return_hist", "holding_hist"}:
            raise AttributeError(name)
        if not self.ensure_chart_widget(name):
            raise AttributeError(name)
        return self._chart_widgets[name]

    @property
    def equity_chart(self):
        return self._chart_widget("equity_chart")

    @property
    def drawdown_chart(self):
        return self._chart_widget("drawdown_chart")

    @property
    def return_hist(self):
        return self._chart_widget("return_hist")

    @property
    def holding_hist(self):
        return self._chart_widget("holding_hist")

    def ensure_chart_widget(self, name: str) -> bool:
        """按需建立單一可見圖表元件，並只回放該圖的待繪資料。"""
        if not self._charts_available or name not in self._chart_tab_names:
            return False
        if name not in self._chart_widgets:
            from ui_qt.widgets.fast_chart_widget import (
                create_drawdown_curve_widget,
                create_equity_curve_widget,
                create_holding_days_histogram_widget,
                create_trade_return_histogram_widget,
            )

            factories = {
                "equity_chart": create_equity_curve_widget,
                "drawdown_chart": create_drawdown_curve_widget,
                "return_hist": create_trade_return_histogram_widget,
                "holding_hist": create_holding_days_histogram_widget,
            }
            widget = factories[name]()
            self._set_backtest_matplotlib_figure_size(widget)
            placeholder = self._chart_placeholders.pop(name, None)
            if placeholder is not None:
                placeholder.hide()
                self._chart_content_layouts[name].removeWidget(placeholder)
                placeholder.deleteLater()
            self._chart_content_layouts[name].addWidget(widget)
            self._chart_widgets[name] = widget
            self._chart_widgets_initialized = True
        self._replay_pending_chart_plot(name)
        return True

    def ensure_chart_widgets(self) -> bool:
        """開啟圖表頁時預設只建立當前可見子圖；設回退開關時一次建立全部四圖。"""
        if not self._charts_available:
            return False
        if self._use_eager_charts():
            for name in self._chart_tab_names:
                self.ensure_chart_widget(name)
            return True
        return self.ensure_chart_widget(self._active_chart_name())

    def _on_chart_subtab_changed(self, index: int) -> None:
        if 0 <= index < len(self._chart_tab_names):
            if self.result_tab_key(self.result_tabs.currentIndex()) == "charts":
                self.ensure_chart_widget(self._chart_tab_names[index])

    @classmethod
    def _set_backtest_matplotlib_figure_size(cls, widget: QWidget) -> bool:
        """只縮短 Backtest 的 Matplotlib fallback 圖，不碰 Fast／Portfolio 圖。"""
        figure = getattr(widget, "figure", None)
        canvas = getattr(widget, "canvas", None)
        set_size_inches = getattr(figure, "set_size_inches", None)
        update_geometry = getattr(canvas, "updateGeometry", None)
        if not callable(set_size_inches) or not callable(update_geometry):
            return False

        set_size_inches(*cls._BACKTEST_MATPLOTLIB_FIGURE_SIZE, forward=False)
        update_geometry()
        return True

    def _replay_pending_chart_plot(self, name: str) -> None:
        entry = self._pending_chart_plots.get(name)
        if entry is None or name not in self._chart_widgets:
            return
        if len(entry) == 3:
            args, kwargs, fp = entry
        else:
            args, kwargs = entry
            fp = self._chart_payload_fingerprint(args, kwargs)
        if (
            self._rendered_chart_fingerprints.get(name) == fp
            and not self._chart_error_labels[name].isVisible()
        ):
            self._pending_chart_plots.pop(name, None)
            self._chart_widgets[name].show()
            return
        try:
            self._chart_widgets[name].show()
            self._chart_widgets[name].plot(*args, **kwargs)
        except Exception:
            logger.exception(
                "Could not render %s chart; retaining pending plot for retry.",
                name,
            )
            error_label = self._chart_error_labels[name]
            error_label.setText("此圖表未能繪製；重新切換分頁可重試。")
            error_label.setVisible(True)
            return
        self._rendered_chart_fingerprints[name] = fp
        self._pending_chart_plots.pop(name, None)
        error_label = self._chart_error_labels[name]
        error_label.clear()
        error_label.setVisible(False)

    def _replay_pending_chart_plots(self) -> None:
        for name in tuple(self._pending_chart_plots.keys()):
            if name in self._chart_widgets:
                self._replay_pending_chart_plot(name)

    def queue_chart_plot(self, name: str, *args, **kwargs) -> None:
        """保留尚未顯示或隱藏中的回測圖表結果，同資料版本免重繪，可見時即時繪製。"""
        if name not in {"equity_chart", "drawdown_chart", "return_hist", "holding_hist"}:
            raise KeyError(name)
        fp = self._chart_payload_fingerprint(args, kwargs)
        if (
            name in self._chart_widgets
            and self._rendered_chart_fingerprints.get(name) == fp
            and name not in self._pending_chart_plots
            and not self._chart_error_labels[name].isVisible()
        ):
            return
        eager = self._use_eager_charts()
        if eager and self._chart_widgets_initialized and name in self._chart_widgets:
            self._chart_widgets[name].show()
            self._chart_widgets[name].plot(*args, **kwargs)
            self._rendered_chart_fingerprints[name] = fp
            self._pending_chart_plots.pop(name, None)
            self._chart_error_labels[name].clear()
            self._chart_error_labels[name].hide()
            return
        if not eager and name in self._chart_widgets and self._is_chart_slot_visible(name):
            self._chart_widgets[name].show()
            self._chart_widgets[name].plot(*args, **kwargs)
            self._rendered_chart_fingerprints[name] = fp
            self._pending_chart_plots.pop(name, None)
            self._chart_error_labels[name].clear()
            self._chart_error_labels[name].hide()
            return
        self._pending_chart_plots[name] = (deepcopy(args), deepcopy(kwargs), fp)

    def invalidate_current_chart_result(self, message: str) -> None:
        """新執行／失敗時不沿用上筆圖表；保存的歷史原件不變。"""
        self._pending_chart_plots.clear()
        self._rendered_chart_fingerprints.clear()
        for widget in self._chart_widgets.values():
            widget.hide()
        for label in self._chart_error_labels.values():
            label.setText(message)
            label.show()

    def _portfolio_chart_widget(self, name: str):
        if name not in {"portfolio_equity_chart", "portfolio_drawdown_chart"}:
            raise AttributeError(name)
        if not self.ensure_portfolio_chart_widget(name):
            raise AttributeError(name)
        return self._portfolio_chart_widgets[name]

    @property
    def portfolio_equity_chart(self):
        return self._portfolio_chart_widget("portfolio_equity_chart")

    @property
    def portfolio_drawdown_chart(self):
        return self._portfolio_chart_widget("portfolio_drawdown_chart")

    def ensure_portfolio_chart_widget(self, name: str) -> bool:
        """按需建立單一推薦回放組合圖表並回放該圖待繪資料。"""
        if name not in self._portfolio_chart_tab_names:
            return False
        if name not in self._portfolio_chart_widgets:
            from ui_qt.widgets.fast_chart_widget import (
                create_drawdown_curve_widget,
                create_equity_curve_widget,
            )

            factories = {
                "portfolio_equity_chart": create_equity_curve_widget,
                "portfolio_drawdown_chart": create_drawdown_curve_widget,
            }
            widget = factories[name]()
            placeholder = self._portfolio_chart_placeholders.pop(name, None)
            if placeholder is not None:
                self._portfolio_chart_content_layouts[name].removeWidget(placeholder)
                placeholder.deleteLater()
            self._portfolio_chart_content_layouts[name].addWidget(widget)
            self._portfolio_chart_widgets[name] = widget
            self._portfolio_chart_widgets_initialized = True
        self._replay_pending_portfolio_chart_plot(name)
        return True

    def ensure_portfolio_chart_widgets(self) -> bool:
        """進入推薦回放結果頁時預設只建立當前可見組合圖；設回退開關時一次建立雙圖。"""
        if self._use_eager_charts():
            for name in self._portfolio_chart_tab_names:
                self.ensure_portfolio_chart_widget(name)
            return True
        return self.ensure_portfolio_chart_widget(self._active_portfolio_chart_name())

    def _on_portfolio_chart_subtab_changed(self, index: int) -> None:
        if 0 <= index < len(self._portfolio_chart_tab_names):
            if self.result_tab_key(self.result_tabs.currentIndex()) == "recommendation":
                self.ensure_portfolio_chart_widget(self._portfolio_chart_tab_names[index])

    def _replay_pending_portfolio_chart_plot(self, name: str) -> None:
        entry = self._pending_portfolio_chart_plots.get(name)
        if entry is None or name not in self._portfolio_chart_widgets:
            return
        if len(entry) == 3:
            args, kwargs, fp = entry
        else:
            args, kwargs = entry
            fp = self._chart_payload_fingerprint(args, kwargs)
        if (
            self._rendered_portfolio_chart_fingerprints.get(name) == fp
            and not self._portfolio_chart_error_labels[name].isVisible()
        ):
            self._pending_portfolio_chart_plots.pop(name, None)
            return
        try:
            self._portfolio_chart_widgets[name].plot(*args, **kwargs)
        except Exception:
            logger.exception(
                "Could not render %s chart; retaining pending plot for retry.",
                name,
            )
            error_label = self._portfolio_chart_error_labels[name]
            error_label.setText("此圖表未能繪製；重新切換分頁可重試。")
            error_label.setVisible(True)
            return
        self._rendered_portfolio_chart_fingerprints[name] = fp
        self._pending_portfolio_chart_plots.pop(name, None)
        error_label = self._portfolio_chart_error_labels[name]
        error_label.clear()
        error_label.setVisible(False)

    def _replay_pending_portfolio_chart_plots(self) -> None:
        for name in tuple(self._pending_portfolio_chart_plots.keys()):
            if name in self._portfolio_chart_widgets:
                self._replay_pending_portfolio_chart_plot(name)

    def queue_portfolio_chart_plot(self, name: str, *args, **kwargs) -> None:
        if name not in {"portfolio_equity_chart", "portfolio_drawdown_chart"}:
            raise KeyError(name)
        fp = self._chart_payload_fingerprint(args, kwargs)
        if (
            name in self._portfolio_chart_widgets
            and self._rendered_portfolio_chart_fingerprints.get(name) == fp
            and name not in self._pending_portfolio_chart_plots
            and not self._portfolio_chart_error_labels[name].isVisible()
        ):
            return
        eager = self._use_eager_charts()
        if (
            (eager and self._portfolio_chart_widgets_initialized and name in self._portfolio_chart_widgets)
            or (not eager and name in self._portfolio_chart_widgets and self._is_portfolio_chart_slot_visible(name))
        ):
            self._portfolio_chart_widgets[name].plot(*args, **kwargs)
            self._rendered_portfolio_chart_fingerprints[name] = fp
            self._pending_portfolio_chart_plots.pop(name, None)
            return
        self._pending_portfolio_chart_plots[name] = (deepcopy(args), deepcopy(kwargs), fp)

    def update_summary_equity_preview(self, equity_series: Any) -> None:
        """只在摘要分頁可見或強制即時模式時更新權益/回撤預覽，否則保留待顯示時繪製。"""
        preview = getattr(self, "summary_equity_preview", None)
        if preview is None:
            return
        if self._use_eager_charts() or self.result_tab_key(self.result_tabs.currentIndex()) == "summary":
            self._summary_equity_dirty = False
            self._pending_summary_equity_series = None
            preview.set_equity_series(equity_series)
        else:
            self._pending_summary_equity_series = equity_series
            self._summary_equity_dirty = True

    def update_monthly_heatmap(self, equity_series: Any) -> None:
        """只在圖表分頁可見或強制即時模式時更新月報酬熱力圖，否則保留待顯示時繪製。"""
        heatmap = getattr(self, "monthly_heatmap", None)
        if heatmap is None:
            return
        if self._use_eager_charts() or self.result_tab_key(self.result_tabs.currentIndex()) == "charts":
            self._monthly_heatmap_dirty = False
            self._pending_monthly_heatmap_series = None
            heatmap.set_equity_series(equity_series)
        else:
            self._pending_monthly_heatmap_series = equity_series
            self._monthly_heatmap_dirty = True

    def begin_shutdown(self) -> None:
        """視窗關閉前停止圖表輪詢、清理 WebEngine 頁面與 Matplotlib Figure。"""
        for widget in (*self._chart_widgets.values(), *self._portfolio_chart_widgets.values()):
            shutdown_fn = getattr(widget, "begin_shutdown", None)
            if callable(shutdown_fn):
                shutdown_fn()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._result_tab_widgets: dict[str, QWidget] = {}
        self._result_tab_content_widgets: dict[str, QWidget] = {}
        self._result_tab_titles: dict[str, str] = {}
        self._research_mode_id = "single_stock"
        self._chart_context_expanded = False

        context_row = QVBoxLayout()
        self.mode_context_label = QLabel()
        self.mode_context_label.setAccessibleName("目前研究模式")
        self.mode_context_label.setWordWrap(True)
        self.mode_context_label.setToolTip("結果頁會依研究模式只保留相關工作區；不代表資料被刪除")
        self.mode_context_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; padding: 5px 8px; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_badge}px;"
        )
        self.result_purpose_label = QLabel("結果目的：先看模式主結果，再用分析診斷與證據頁複核。")
        self.result_purpose_label.setAccessibleName("結果工作區目的")
        self.result_purpose_label.setWordWrap(True)
        self.result_purpose_label.setToolTip("提示目前結果工作區的閱讀順序")
        self.result_purpose_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 12px;"
        )
        context_row.addWidget(self.mode_context_label)
        context_row.addWidget(self.result_purpose_label)
        layout.addLayout(context_row)
        from app_module.research_history_lookup import ResearchHistoryLookup, ResearchHistoryReadBudget
        from app_module.strategy_historical_performance_read_service import StrategyHistoricalPerformanceReadService
        from ui_qt.widgets.historical_performance_widget import HistoricalPerformanceWidget
        legacy = getattr(self.parent_view, "run_repository", None)
        portfolio = getattr(self.parent_view, "portfolio_run_repository", None)
        lookup = ResearchHistoryLookup(registry=getattr(self.parent_view, "research_run_service", None),
            legacy_backtest_db=getattr(legacy, "db_path", None),
            legacy_portfolio_db=getattr(portfolio, "db_path", None),
            # UI serialized read budget; does not change saved artifact capacity policy.
            read_budget=ResearchHistoryReadBudget(64 * 1024 * 1024, 256 * 1024 * 1024))
        from app_module.saved_strategy_version_reader import SavedStrategyVersionReader
        from ui_qt.widgets.saved_strategy_version_lookup import SavedStrategyVersionLookupWidget
        lookup_row = QHBoxLayout()
        self.lookup_label = QLabel("補充查找（選用）")
        lookup_row.addWidget(self.lookup_label)
        self.saved_strategy_version_button = QPushButton("策略版本")
        self.saved_strategy_version_button.setCheckable(True)
        self.saved_strategy_version_button.setToolTip("查看保存的策略版本聲明與來源；不改變目前回測結果。")
        self.research_history_button = QPushButton("找已保存結果")
        self.research_history_button.setCheckable(True)
        self.research_history_button.setToolTip("按股票、名稱或 run ID 找原保存回測，再開啟同一筆結果。")
        self.paper_checkpoint_button = QPushButton("Paper 快照")
        self.paper_checkpoint_button.setCheckable(True)
        self.paper_checkpoint_button.setToolTip("查看 Paper 帳戶的原保存快照；與此頁的單股回測分開。")
        for button in (
            self.saved_strategy_version_button,
            self.research_history_button,
            self.paper_checkpoint_button,
        ):
            button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            lookup_row.addWidget(button)
        self.lookup_more_button = create_more_actions_button(
            targets=[self.saved_strategy_version_button, self.paper_checkpoint_button],
            expanded=False,
            tooltip_collapsed="展開策略版本與 Paper 快照補充查找",
            tooltip_expanded="收合策略版本與 Paper 快照補充查找",
            accessible_name="補充查找更多入口",
        )
        self.lookup_more_button.setObjectName("backtestResultLookupMore")
        self.saved_strategy_version_button.toggled.connect(
            lambda checked: self.lookup_more_button.setChecked(True) if checked else None
        )
        self.paper_checkpoint_button.toggled.connect(
            lambda checked: self.lookup_more_button.setChecked(True) if checked else None
        )
        lookup_row.addWidget(self.lookup_more_button)
        lookup_row.addStretch(1)
        layout.addLayout(lookup_row)

        version_group = QGroupBox("已保存策略版本（版本聲明／來源研究）")
        version_group.setCheckable(True)
        version_group.setChecked(False)
        self.saved_strategy_version_group = version_group
        version_layout = QVBoxLayout(version_group)
        self.saved_strategy_version_lookup = SavedStrategyVersionLookupWidget(
            SavedStrategyVersionReader(getattr(self.parent_view, "strategy_version_service", None), lookup),
            self.parent_view._open_research_history_result, version_group, owner=self.parent_view)
        version_layout.addWidget(self.saved_strategy_version_lookup)
        self.saved_strategy_version_lookup.setVisible(False)
        version_group.toggled.connect(self.saved_strategy_version_lookup.setVisible)
        layout.addWidget(version_group)

        history_group = QGroupBox("研究歷史查找（legacy／Registry／推薦回放）")
        history_group.setCheckable(True)
        history_group.setChecked(False)
        self.research_history_group = history_group
        history_layout = QVBoxLayout(history_group)
        self.history_performance_reader = StrategyHistoricalPerformanceReadService(lookup)
        self.history_performance_card = HistoricalPerformanceWidget(history_group)
        self.research_history_lookup = ResearchHistoryLookupWidget(
            lookup, self.parent_view._open_research_history_result, self.parent_view,
            performance_reader=self.history_performance_reader,
            performance_card=self.history_performance_card,
        )
        history_layout.addWidget(self.research_history_lookup)
        history_layout.addWidget(self.history_performance_card)
        self.research_history_lookup.setVisible(False)
        self.history_performance_card.setVisible(False)
        history_group.toggled.connect(self.research_history_lookup.setVisible)
        history_group.toggled.connect(self.history_performance_card.setVisible)
        layout.addWidget(history_group)

        from app_module.strategy_performance_read_service import StrategyPerformanceReadService
        from ui_qt.widgets.strategy_performance_widget import StrategyPerformanceWidget
        from ui_qt.widgets.paper_checkpoint_catalogue_lookup import (
            PaperCheckpointCatalogueLookupWidget,
        )

        paper_group = QGroupBox("Paper 帳戶保存快照（明示帳戶／截止時間）")
        paper_group.setCheckable(True)
        paper_group.setChecked(False)
        self.paper_checkpoint_group = paper_group
        paper_layout = QVBoxLayout(paper_group)
        self.paper_performance_reader = (
            StrategyPerformanceReadService(
                account_service=self.parent_view.paper_checkpoint_account_service
            )
            if self.parent_view.paper_checkpoint_account_service is not None
            else None
        )
        self.paper_performance_card = StrategyPerformanceWidget(paper_group)
        self.paper_checkpoint_lookup = PaperCheckpointCatalogueLookupWidget(
            account_service=self.parent_view.paper_checkpoint_account_service,
            performance_reader=self.paper_performance_reader,
            performance_card=self.paper_performance_card,
            disabled_reason=self.parent_view.paper_checkpoint_disabled_reason,
            parent=paper_group,
        )
        paper_layout.addWidget(self.paper_checkpoint_lookup)
        paper_layout.addWidget(self.paper_performance_card)
        self.paper_performance_card.setVisible(False)
        paper_group.toggled.connect(self.paper_checkpoint_lookup.setVisible)
        paper_group.toggled.connect(self.paper_checkpoint_lookup.on_group_toggled)
        paper_group.toggled.connect(self.paper_performance_card.setVisible)
        layout.addWidget(paper_group)

        lookup_pairs = (
            (self.saved_strategy_version_button, version_group),
            (self.research_history_button, history_group),
            (self.paper_checkpoint_button, paper_group),
        )
        self._lookup_pairs = lookup_pairs
        for button, group in lookup_pairs:
            button.toggled.connect(group.setChecked)
            group.toggled.connect(
                lambda checked, active_button=button, active_group=group:
                self._toggle_lookup_group(active_button, active_group, checked)
            )
            group.setVisible(False)
        
        self.result_tabs = QTabWidget()
        self.result_tabs.setAccessibleName("回測結果工作區")

        # Tab 1: 結果
        result_tab = QWidget()
        result_layout = QVBoxLayout(result_tab)
        result_layout.setSpacing(6)
        result_layout.setContentsMargins(5, 4, 5, 5)

        self.result_interpretation_label = QLabel(
            "閱讀順序：淨報酬 → 最大回撤 → 交易筆數 → 成本與資料限制；"
            "歷史結果只供比較，請搭配診斷與證據複核。"
        )
        self.result_interpretation_label.setWordWrap(True)
        self.result_interpretation_label.setAccessibleName("回測結果判讀限制")
        self.result_interpretation_label.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum
        )
        self.set_result_interpretation(
            self.result_interpretation_label.text(), level="info"
        )
        result_layout.addWidget(self.result_interpretation_label)
        
        # 績效摘要
        summary_group = QGroupBox("保存與匯出")
        summary_group.setObjectName("backtestExperimentSummary")
        summary_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.summary_group = summary_group
        summary_layout = QVBoxLayout()
        summary_layout.setContentsMargins(8, 6, 8, 6)
        summary_layout.setSpacing(5)
        self.return_basic_pair_button = QPushButton("返回兩策略對照")
        self.return_basic_pair_button.setToolTip("回到剛才選取的兩筆原保存 run；不重跑或重選策略。")
        self.return_basic_pair_button.clicked.connect(self._return_to_basic_pair)
        self.return_basic_pair_button.hide()
        summary_layout.addWidget(self.return_basic_pair_button)

        save_row = self.save_actions_layout = QHBoxLayout()
        self.save_current_result_button = QPushButton("保存這次回測")
        self.save_current_result_button.setAccessibleName("保存目前單股回測結果")
        self.save_current_result_button.setEnabled(False)
        self.save_current_result_button.clicked.connect(self.parent_view._save_backtest_result)
        self.add_to_comparison_button = QPushButton("加入比較籃")
        self.add_to_comparison_button.setEnabled(False)
        self.add_to_comparison_button.setToolTip("如尚未保存，先確認保存這筆結果，再帶到績效比較。")
        self.add_to_comparison_button.clicked.connect(self.parent_view._add_current_run_to_comparison)
        self.save_current_result_status = QLabel("尚無可保存的當次回測結果。")
        self.save_current_result_status.setAccessibleName("目前回測保存狀態")
        self.save_current_result_status.setWordWrap(True)
        save_row.addWidget(self.save_current_result_button)
        save_row.addWidget(self.add_to_comparison_button)
        save_row.addStretch(1)
        summary_layout.addLayout(save_row)
        summary_layout.addWidget(self.save_current_result_status)
        
        self.summary_text = QTextEdit()
        self.summary_text.setReadOnly(True)
        self.summary_text.setMinimumHeight(150)
        self.summary_text.setMaximumHeight(320)
        self.summary_text.setFont(QFont("Consolas", 9))
        summary_layout.addWidget(self.summary_text)
        self.summary_text.textChanged.connect(
            lambda: (
                self.summary_text.setVisible(bool(self.summary_text.toPlainText().strip())),
                self._sync_unexecuted_guide_visibility(),
            )
        )
        self.summary_text.hide()
        
        # 單股回測 Excel 匯出按鈕
        btn_layout = QHBoxLayout()
        self.export_report_btn = QPushButton("匯出 Excel 報告")
        self.export_report_btn.setEnabled(False)
        self.export_report_btn.setToolTip("匯出目前單股回測的詳細研究報告（報告僅輸出目前結果，不重新計算績效）")
        self.export_report_btn.clicked.connect(self.parent_view._export_single_backtest)
        btn_layout.addStretch()
        btn_layout.addWidget(self.export_report_btn)
        summary_layout.addLayout(btn_layout)
        
        summary_group.setLayout(summary_layout)
        result_layout.addWidget(summary_group)

        self.summary_equity_preview = EquityDrawdownPreviewWidget(result_tab)
        self.summary_equity_preview.expandRequested.connect(self._jump_to_charts_tab)
        result_layout.addWidget(self.summary_equity_preview)
        
        # 交易明細
        trades_group = QGroupBox("交易明細")
        trades_group.setObjectName("backtestTradeDetails")
        trades_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.trades_group = trades_group
        trades_layout = QVBoxLayout()
        
        self.trades_table = QTableView()
        apply_financial_table_style(self.trades_table)
        self.trades_table.setSelectionBehavior(QTableView.SelectRows)
        self.trades_table.setSortingEnabled(True)
        self.trades_table.horizontalHeader().setStretchLastSection(True)
        self.trades_table.setMinimumHeight(150)
        self.trades_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.trades_table.setFont(QFont("Consolas", 9))
        self.trades_empty_status = QLabel("此處目前沒有可顯示的交易明細。")
        self.trades_empty_status.setObjectName("backtestTradesEmptyStatus")
        self.trades_empty_status.setWordWrap(True)
        trades_layout.addWidget(self.trades_empty_status)
        
        # 啟用右鍵選單
        self.trades_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.trades_table.customContextMenuRequested.connect(self.parent_view._show_trades_table_context_menu)
        self.trades_table.hide()
        trades_layout.addWidget(self.trades_table)
        trades_group.setLayout(trades_layout)
        result_layout.addWidget(trades_group)

        self.unexecuted_guide_card = QFrame(result_tab)
        self.unexecuted_guide_card.setObjectName("backtestUnexecutedGuideCard")
        self.unexecuted_guide_card.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
        )
        self.unexecuted_guide_card.setStyleSheet(
            f"QFrame#backtestUnexecutedGuideCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            ""
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        guide_layout = QVBoxLayout(self.unexecuted_guide_card)
        guide_layout.setContentsMargins(12, 10, 12, 10)
        guide_layout.setSpacing(4)
        guide_title = QLabel("準備就緒｜尚未執行本輪回測", self.unexecuted_guide_card)
        guide_title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 12px; font-weight: 700; border: none;"
        )
        self.unexecuted_guide_body = QLabel(
            "1. 在左側確認實驗模式、股票代號／清單、日期區間與策略。\n"
            "2. 點擊上方執行按鈕開始回測，或按「找已保存結果」開啟歷史 run。\n"
            "3. 執行後此處將顯示原總報酬、最大回撤、權益曲線與交易明細（不與最新設定混讀）。",
            self.unexecuted_guide_card,
        )
        self.unexecuted_guide_body.setWordWrap(True)
        self.unexecuted_guide_body.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; border: none;"
        )
        guide_layout.addWidget(guide_title)
        guide_layout.addWidget(self.unexecuted_guide_body)
        result_layout.addWidget(self.unexecuted_guide_card)

        result_layout.addStretch(1)
        
        self._register_result_tab("summary", result_tab, "實驗摘要")

        # 分析師診斷：由 application boundary DTO 提供，不在 UI 內重算回測。
        self.analyst_diagnostics_widget = AnalystDiagnosticsWidget()
        self._register_result_tab("diagnostics", self.analyst_diagnostics_widget, "分析診斷")
        
        # Tab 2: 圖表
        if self.parent_view.chart_data_service:
            self._charts_available = True
            chart_tab = QWidget()
            chart_layout = QVBoxLayout(chart_tab)
            chart_layout.setContentsMargins(0, 0, 0, 0)
            
            run_select_row = QHBoxLayout()
            run_select_row.addWidget(QLabel("選擇回測結果:"))
            self.chart_run_combo = QComboBox()
            self.chart_run_combo.setEditable(False)
            self.chart_run_combo.setMinimumWidth(200)
            self.chart_run_combo.currentTextChanged.connect(self.parent_view._on_chart_run_changed)
            run_select_row.addWidget(self.chart_run_combo)
            self.chart_current_source_label = QLabel(
                getattr(self, "_pending_chart_source_text", None) or "目前圖表來源：未選擇"
            )
            self.chart_current_source_label.setAccessibleName("目前圖表來源 run ID")
            self.chart_current_source_label.setWordWrap(True)
            run_select_row.addWidget(self.chart_current_source_label, stretch=1)
            self.chart_context_toggle_btn = QPushButton("顯示研究脈絡與查找")
            self.chart_context_toggle_btn.setCheckable(True)
            self.chart_context_toggle_btn.setAccessibleName("顯示研究脈絡與查找")
            self.chart_context_toggle_btn.setToolTip(
                "展開或收合圖表頁上方的研究模式、結果目的與補充查找。"
            )
            self.chart_context_toggle_btn.clicked.connect(
                lambda checked: self._set_chart_context_expanded(checked)
            )
            self.chart_context_toggle_btn.hide()
            chart_layout.addLayout(run_select_row)

            chart_history_row = QHBoxLayout()
            self.chart_history_scope_label = QLabel("圖表歷史尚未載入。")
            self.chart_history_scope_label.setAccessibleName("圖表歷史載入範圍")
            chart_history_row.addWidget(self.chart_history_scope_label)
            chart_history_row.addStretch()
            chart_history_row.addWidget(self.chart_context_toggle_btn)
            self.load_older_chart_runs_btn = QPushButton("載入較舊結果")
            self.load_older_chart_runs_btn.clicked.connect(self.parent_view._load_older_chart_runs)
            self.load_older_chart_runs_btn.setEnabled(False)
            chart_history_row.addWidget(self.load_older_chart_runs_btn)
            chart_layout.addLayout(chart_history_row)
            
            chart_tabs = QTabWidget()
            self.chart_tabs = chart_tabs

            chart_specs = (
                ("equity_chart", "權益曲線"),
                ("drawdown_chart", "回撤曲線"),
                ("return_hist", "交易報酬"),
                ("holding_hist", "持有天數"),
            )
            for name, title in chart_specs:
                chart_page = QWidget()
                chart_page_layout = QVBoxLayout(chart_page)
                chart_page_layout.setContentsMargins(0, 0, 0, 0)
                placeholder = QLabel("圖表將於首次開啟此頁時載入。")
                placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
                error_label = QLabel()
                error_label.setWordWrap(True)
                error_label.setStyleSheet("color: #b00020; padding: 4px;")
                error_label.setVisible(False)
                chart_page_layout.addWidget(placeholder)
                chart_page_layout.addWidget(error_label)
                self._chart_content_layouts[name] = chart_page_layout
                self._chart_placeholders[name] = placeholder
                self._chart_error_labels[name] = error_label
                chart_tabs.addTab(chart_page, title)
            
            chart_tabs.currentChanged.connect(self._on_chart_subtab_changed)
            chart_layout.addWidget(chart_tabs)
            self.monthly_heatmap = MonthlyReturnHeatmapWidget(chart_tab)
            chart_layout.addWidget(self.monthly_heatmap)
            self._register_result_tab("charts", chart_tab, "圖表")
        
        # Tab 3: 最佳化結果
        if self.parent_view.optimizer_service:
            optimization_result_tab = QWidget()
            optimization_result_layout = QVBoxLayout(optimization_result_tab)
            
            optimization_result_group = QGroupBox("最佳化結果")
            optimization_result_layout_inner = QVBoxLayout()

            self.optimization_stability_label = QLabel()
            self.optimization_stability_label.setWordWrap(True)
            self.optimization_stability_label.setAccessibleName("最佳化 Top-N 穩定性摘要")
            self.optimization_stability_label.setToolTip(
                "只描述目前保留的 Top-N 探索性樣本，不是完整參數面、信賴區間或 OOS 證明。"
            )
            self.optimization_stability_label.setStyleSheet(
                f"padding: 7px; color: {MIDNIGHT_ANALYST.text_secondary}; "
                f"background: {MIDNIGHT_ANALYST.surface_2}; border: 1px solid {MIDNIGHT_ANALYST.border};"
            )
            optimization_result_layout_inner.addWidget(self.optimization_stability_label)
            self.optimization_stability_distribution = OptimizationStabilityDistribution()
            optimization_result_layout_inner.addWidget(self.optimization_stability_distribution)
            
            self.optimization_table = QTableView()
            apply_financial_table_style(self.optimization_table)
            self.optimization_table.setSelectionBehavior(QTableView.SelectRows)
            self.optimization_table.setSortingEnabled(True)
            self.optimization_table.horizontalHeader().setStretchLastSection(True)
            self.optimization_table.setMinimumHeight(200)
            self.optimization_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
            self.optimization_table.setFont(QFont("Consolas", 9))
            self.optimization_table.doubleClicked.connect(self.parent_view._apply_optimization_params)
            optimization_result_layout_inner.addWidget(self.optimization_table)
            
            apply_btn = QPushButton("套用選中參數")
            apply_btn.clicked.connect(self.parent_view._apply_optimization_params)
            optimization_result_layout_inner.addWidget(apply_btn)
            
            optimization_result_group.setLayout(optimization_result_layout_inner)
            optimization_result_layout.addWidget(optimization_result_group)
            
            self._register_result_tab("optimization", optimization_result_tab, "最佳化 / 驗證")
            
        # Tab 4: 比較
        if self.parent_view.run_repository:
            compare_tab = QWidget()
            compare_layout = QVBoxLayout(compare_tab)

            legacy_banner = QLabel(
                "Legacy 歷史：只讀相容舊 BacktestRunRepository 的歷史與比較；"
                "不是統一 Research evidence SSOT，不自動遷移，也不重算歷史。"
            )
            legacy_banner.setWordWrap(True)
            legacy_banner.setAccessibleName("Legacy 歷史說明")
            legacy_banner.setToolTip("Legacy repository compatibility boundary")
            legacy_banner.setStyleSheet(
                f"padding: 8px; color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_2}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            )
            compare_layout.addWidget(legacy_banner)
            
            history_group = QGroupBox("回測歷史")
            history_layout = QVBoxLayout()
            
            history_btn_row = QHBoxLayout()
            self.refresh_history_btn = QPushButton("重新整理")
            self.refresh_history_btn.clicked.connect(self.parent_view._refresh_history)
            history_btn_row.addWidget(self.refresh_history_btn)
            
            self.delete_history_btn = QPushButton("刪除選中")
            self.delete_history_btn.setProperty("variant", "danger")
            self.delete_history_btn.clicked.connect(self.parent_view._delete_history_runs)
            history_btn_row.addWidget(self.delete_history_btn)

            self.history_previous_btn = QPushButton("較新")
            self.history_previous_btn.clicked.connect(self.parent_view._history_previous_page)
            self.history_previous_btn.setEnabled(False)
            history_btn_row.addWidget(self.history_previous_btn)
            self.history_next_btn = QPushButton("較舊")
            self.history_next_btn.clicked.connect(self.parent_view._history_next_page)
            self.history_next_btn.setEnabled(False)
            history_btn_row.addWidget(self.history_next_btn)
            
            history_btn_row.addStretch()
            history_layout.addLayout(history_btn_row)
            
            self.history_list = QListWidget()
            self.history_list.setSelectionMode(QListWidget.ExtendedSelection)
            self.history_list.itemDoubleClicked.connect(self.parent_view._load_history_run)
            history_layout.addWidget(self.history_list)

            self.history_scope_label = QLabel("歷史尚未載入。")
            self.history_scope_label.setAccessibleName("回測歷史頁面範圍")
            history_layout.addWidget(self.history_scope_label)
            
            compare_btn = QPushButton("比較選中")
            compare_btn.clicked.connect(self.parent_view._compare_runs)
            history_layout.addWidget(compare_btn)
            
            history_group.setLayout(history_layout)
            compare_layout.addWidget(history_group)
            
            compare_result_group = QGroupBox("比較結果")
            compare_result_layout = QVBoxLayout()
            
            self.compare_table = QTableView()
            apply_financial_table_style(self.compare_table)
            self.compare_table.setSortingEnabled(True)
            self.compare_table.horizontalHeader().setStretchLastSection(True)
            self.compare_table.setSelectionBehavior(QTableView.SelectRows)
            self.compare_table.doubleClicked.connect(self.parent_view._on_compare_table_double_clicked)
            compare_result_layout.addWidget(self.compare_table)
            
            compare_result_group.setLayout(compare_result_layout)
            compare_layout.addWidget(compare_result_group)
            
            self._register_result_tab("legacy", compare_tab, "Legacy 歷史")
            
        # Tab 5: 批次結果
        if self.parent_view.batch_backtest_service:
            batch_result_tab = QWidget()
            batch_result_layout = QVBoxLayout(batch_result_tab)
            batch_result_layout.setSpacing(10)
            batch_result_layout.setContentsMargins(5, 5, 5, 5)

            self.batch_interpretation_label = QLabel(
                "比較目的：排行榜用來快速找出同一批次內相對值得複核的股票；"
                "整體統計用來觀察樣本分布與有效回測 coverage；獲利標的比例以有效回測為母體，"
                "不是交易筆勝率；排行榜的 WinRate% 只有在單檔交易明細有值時才代表交易筆勝率。"
                "此頁只整理已完成的批次回測結果，"
                "不代表正式策略判斷、交易建議或持倉調整。"
            )
            self.batch_interpretation_label.setWordWrap(True)
            self.batch_interpretation_label.setStyleSheet(
                f"padding: 8px 10px; color: {MIDNIGHT_ANALYST.text_secondary}; "
                f"background: {MIDNIGHT_ANALYST.surface_2}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
                ""
                f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
            )
            batch_result_layout.addWidget(self.batch_interpretation_label)
            
            sort_row = QHBoxLayout()
            sort_row.addWidget(QLabel("排序方式:"))
            self.batch_sort_combo = QComboBox()
            self.batch_sort_combo.addItems(["CAGR-MDD", "CAGR", "Sharpe", "MDD（回撤幅度）"])
            self.batch_sort_combo.currentTextChanged.connect(self.parent_view._on_batch_sort_changed)
            sort_row.addWidget(self.batch_sort_combo)
            sort_row.addStretch()
            
            self.export_batch_report_btn = QPushButton("匯出批次 Excel")
            self.export_batch_report_btn.setEnabled(False)
            self.export_batch_report_btn.setToolTip("匯出目前批次操作的排行榜與統計報告")
            self.export_batch_report_btn.clicked.connect(self.parent_view._export_batch_backtest)
            sort_row.addWidget(self.export_batch_report_btn)
            
            batch_result_layout.addLayout(sort_row)
            
            batch_leaderboard_group = QGroupBox("排行榜")
            batch_leaderboard_layout = QVBoxLayout()
            
            self.batch_leaderboard_table = QTableView()
            apply_financial_table_style(self.batch_leaderboard_table)
            self.batch_leaderboard_table.setSelectionBehavior(QTableView.SelectRows)
            self.batch_leaderboard_table.setSortingEnabled(False)
            self.batch_leaderboard_table.horizontalHeader().setStretchLastSection(True)
            self.batch_leaderboard_table.doubleClicked.connect(self.parent_view._on_batch_row_double_clicked)
            self.batch_leaderboard_table.setMinimumHeight(300)
            self.batch_leaderboard_table.setFont(QFont("Consolas", 9))
            batch_leaderboard_layout.addWidget(self.batch_leaderboard_table)
            
            batch_leaderboard_group.setLayout(batch_leaderboard_layout)
            batch_result_layout.addWidget(batch_leaderboard_group, stretch=2)
            
            batch_stats_group = QGroupBox("整體統計")
            batch_stats_layout = QVBoxLayout()
            
            self.batch_stats_text = QTextEdit()
            self.batch_stats_text.setReadOnly(True)
            # 摘要現在明確拆出 coverage、失敗／無交易與各中位數母體，
            # 保留足夠高度避免第 6/7 行被捲軸或容器裁切。
            self.batch_stats_text.setMaximumHeight(150)
            self.batch_stats_text.setFont(QFont("Consolas", 10))
            batch_stats_layout.addWidget(self.batch_stats_text)
            
            batch_stats_group.setLayout(batch_stats_layout)
            batch_result_layout.addWidget(batch_stats_group, stretch=1)
            
            self._register_result_tab("batch", batch_result_tab, "批次結果")
            
        # Tab 6: 推薦回放
        recommendation_portfolio_tab = QWidget()
        recommendation_portfolio_layout = QVBoxLayout(recommendation_portfolio_tab)
        recommendation_portfolio_layout.setSpacing(8)
        recommendation_portfolio_layout.setContentsMargins(5, 5, 5, 5)

        self.portfolio_interpretation_label = QLabel(
            "閱讀順序：組合淨值／回撤 → 交易筆數與持有期 → 成本與重播限制；"
            "回放結果只供歷史檢查。"
        )
        self.portfolio_interpretation_label.setWordWrap(True)
        self.portfolio_interpretation_label.setAccessibleName("推薦回放判讀限制")
        self.portfolio_interpretation_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; padding: 3px 0; font-size: 12px;"
        )
        recommendation_portfolio_layout.addWidget(self.portfolio_interpretation_label)
        
        self.portfolio_summary_text = QTextEdit()
        self.portfolio_summary_text.setReadOnly(True)
        self.portfolio_summary_text.setMaximumHeight(200)
        self.portfolio_summary_text.setFont(QFont("Consolas", 9))
        recommendation_portfolio_layout.addWidget(self.portfolio_summary_text)
        
        # 推薦回放 Excel 匯出按鈕列
        portfolio_btn_row = QHBoxLayout()
        portfolio_btn_row.addStretch()
        self.export_portfolio_report_btn = QPushButton("匯出回放 Excel")
        self.export_portfolio_report_btn.setEnabled(False)
        self.export_portfolio_report_btn.setToolTip("匯出推薦回放的組合持倉與個股貢獻報告")
        self.export_portfolio_report_btn.clicked.connect(self.parent_view._export_recommendation_replay)
        portfolio_btn_row.addWidget(self.export_portfolio_report_btn)
        recommendation_portfolio_layout.addLayout(portfolio_btn_row)
        
        self.portfolio_detail_tabs = QTabWidget()

        chart_container = QWidget()
        chart_layout = QVBoxLayout(chart_container)
        chart_layout.setContentsMargins(0, 0, 0, 0)
        self.portfolio_chart_tabs = QTabWidget()
        for name, title in (
            ("portfolio_equity_chart", "組合價值"),
            ("portfolio_drawdown_chart", "回撤"),
        ):
            chart_page = QWidget()
            chart_page_layout = QVBoxLayout(chart_page)
            placeholder = QLabel("圖表將於首次開啟此頁時載入。")
            placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
            error_label = QLabel()
            error_label.setWordWrap(True)
            error_label.setStyleSheet("color: #b00020; padding: 4px;")
            error_label.setVisible(False)
            self._portfolio_chart_content_layouts[name] = chart_page_layout
            self._portfolio_chart_placeholders[name] = placeholder
            self._portfolio_chart_error_labels[name] = error_label
            self.portfolio_chart_tabs.addTab(chart_page, title)
            chart_page_layout.addWidget(placeholder)
            chart_page_layout.addWidget(error_label)
        self.portfolio_chart_tabs.currentChanged.connect(self._on_portfolio_chart_subtab_changed)
        chart_layout.addWidget(self.portfolio_chart_tabs)
        self.portfolio_detail_tabs.addTab(chart_container, "圖表")
        
        self.portfolio_period_table = QTableView()
        self.portfolio_stock_table = QTableView()
        self.portfolio_trades_table = QTableView()
        
        for table in [
            self.portfolio_period_table,
            self.portfolio_stock_table,
            self.portfolio_trades_table
        ]:
            apply_financial_table_style(table)
            table.setSelectionBehavior(QTableView.SelectRows)
            table.setSortingEnabled(True)
            table.horizontalHeader().setStretchLastSection(True)
            table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
            table.setFont(QFont("Consolas", 9))
            
        period_tab = QWidget()
        period_layout = QVBoxLayout(period_tab)
        period_layout.setContentsMargins(0, 0, 0, 0)
        period_layout.addWidget(self.portfolio_period_table)
        self.portfolio_detail_tabs.addTab(period_tab, "期間明細")

        stock_tab = QWidget()
        stock_layout = QVBoxLayout(stock_tab)
        stock_layout.setContentsMargins(0, 0, 0, 0)
        stock_layout.addWidget(self.portfolio_stock_table)
        self.portfolio_detail_tabs.addTab(stock_tab, "個股貢獻")

        trades_tab = QWidget()
        trades_layout = QVBoxLayout(trades_tab)
        trades_layout.setContentsMargins(0, 0, 0, 0)
        trades_layout.addWidget(self.portfolio_trades_table)
        self.portfolio_detail_tabs.addTab(trades_tab, "交易紀錄")

        recommendation_portfolio_layout.addWidget(self.portfolio_detail_tabs, stretch=5)
        
        self._register_result_tab("recommendation", recommendation_portfolio_tab, "推薦回放")
        
        layout.addWidget(self.result_tabs)
        self.result_tabs.currentChanged.connect(self._on_result_tab_changed)

        if getattr(self.parent_view, "config", None):
            self.add_forward_performance_tab()
        if getattr(self.parent_view, "research_run_service", None):
            self.add_registry_compare_tab()

        self.set_research_mode("single_stock")
        self._on_result_tab_changed(self.result_tabs.currentIndex())

    def _on_result_tab_changed(self, index: int) -> None:
        """進入 Backtest 圖表時精簡脈絡列，離開時還原補充查找狀態。"""
        toggle = getattr(self, "chart_context_toggle_btn", None)
        if toggle is None:
            return
        tab_key = self.result_tab_key(index)
        if tab_key == "summary" and self._summary_equity_dirty and hasattr(self, "summary_equity_preview"):
            self._summary_equity_dirty = False
            pending_summary = self._pending_summary_equity_series
            self._pending_summary_equity_series = None
            self.summary_equity_preview.set_equity_series(pending_summary)
        in_charts = tab_key == "charts"
        toggle.setVisible(in_charts and getattr(self, "_strategy_lab_section", None) != "performance")
        if in_charts:
            self._set_chart_context_expanded(False)
            if self._monthly_heatmap_dirty and hasattr(self, "monthly_heatmap"):
                self._monthly_heatmap_dirty = False
                pending_heatmap = self._pending_monthly_heatmap_series
                self._pending_monthly_heatmap_series = None
                self.monthly_heatmap.set_equity_series(pending_heatmap)
            self.ensure_chart_widgets()
            return

        self._set_chart_context_controls_visible(True)

    def _set_chart_context_expanded(self, expanded: bool) -> None:
        """切換圖表頁的脈絡列；查找群組 checked 狀態不隨收合改變。"""
        self._chart_context_expanded = bool(expanded)
        self._set_chart_context_controls_visible(self._chart_context_expanded)
        if hasattr(self, "chart_context_toggle_btn"):
            self.chart_context_toggle_btn.blockSignals(True)
            self.chart_context_toggle_btn.setChecked(self._chart_context_expanded)
            self.chart_context_toggle_btn.setText(
                "收合研究脈絡與查找"
                if self._chart_context_expanded
                else "顯示研究脈絡與查找"
            )
            self.chart_context_toggle_btn.setAccessibleName(
                self.chart_context_toggle_btn.text()
            )
            self.chart_context_toggle_btn.blockSignals(False)

    def _set_chart_context_controls_visible(self, visible: bool) -> None:
        """顯示研究脈絡控制；各查找群組仍依原勾選狀態呈現。"""
        section = getattr(self, "_strategy_lab_section", None)
        visible = visible and section != "performance"
        for widget in (self.mode_context_label, self.result_purpose_label, self.lookup_label):
            widget.setVisible(visible and section is None)
        self.lookup_more_button.setVisible(visible)
        for button, group in self._lookup_pairs:
            button.setVisible(visible and (
                section is None or button is self.research_history_button or self.lookup_more_button.isChecked()
            ))
            group.setVisible(visible and group.isChecked())

    def set_strategy_lab_section(self, section: str) -> None:
        self._strategy_lab_section = section
        self._on_result_tab_changed(self.result_tabs.currentIndex())

    def _toggle_lookup_group(
        self, active_button: QPushButton, active_group: QGroupBox, checked: bool
    ) -> None:
        """一次只展開一種補充查找，讓結果摘要維持可讀。"""
        active_group.setVisible(checked and getattr(self, "_strategy_lab_section", None) != "performance")
        active_button.blockSignals(True)
        active_button.setChecked(checked)
        active_button.blockSignals(False)
        if not checked:
            return
        for button, group in (
            (self.saved_strategy_version_button, self.saved_strategy_version_group),
            (self.research_history_button, self.research_history_group),
            (self.paper_checkpoint_button, self.paper_checkpoint_group),
        ):
            if group is not active_group and group.isChecked():
                group.setChecked(False)

    def _register_result_tab(self, key: str, widget: QWidget, title: str) -> None:
        """以 semantic key 註冊可捲動結果頁，保留原始頁面供內容查找。"""
        self._result_tab_content_widgets[key] = widget
        for view in widget.findChildren(QAbstractItemView):
            if isinstance(view, QHeaderView) or not isinstance(view, (QTableView, QListView)):
                continue
            ensure_visible_rows(view, rows=5)

        scroll_area = create_scroll_area(
            widget,
            object_name=f"backtestResultScrollArea_{key}",
            # 診斷 KPI 以三欄呈現且每欄保留可讀寬度；超窄結果面板需能
            # 橫向查看完整 KPI 與表格欄位。
            horizontal_scroll=key == "diagnostics",
        )
        scroll_area.setAccessibleName(f"{title}內容捲動區")
        self._result_tab_widgets[key] = scroll_area
        self._result_tab_titles[key] = title
        self.result_tabs.addTab(scroll_area, title)

    def set_result_interpretation(self, text: str, *, level: str = "info") -> None:
        """Present the result reading guide with an explicit semantic state."""

        colors = {
            "info": (MIDNIGHT_ANALYST.status_info, MIDNIGHT_ANALYST.surface_2),
            "success": (MIDNIGHT_ANALYST.status_success, "#0b2624"),
            "warning": (MIDNIGHT_ANALYST.status_warning, "#221a10"),
            "error": (MIDNIGHT_ANALYST.status_error, "#27162d"),
        }
        color, background = colors.get(level, colors["info"])
        self.result_interpretation_label.setText(text)
        self.result_interpretation_label.setProperty("statusLevel", level)
        border_color = MIDNIGHT_ANALYST.border if level == "info" else color
        self.result_interpretation_label.setStyleSheet(
            f"color: {color}; background: {background}; "
            f"border: 1px solid {border_color}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; "
            "padding: 7px 9px; font-size: 12px;"
        )

    def result_tab_content_widget(self, key: str) -> QWidget | None:
        """依 semantic key 取得結果頁內層內容 widget。"""
        return self._result_tab_content_widgets.get(key)

    def result_tab_key(self, index: int) -> str | None:
        for key, widget in self._result_tab_widgets.items():
            if self.result_tabs.indexOf(widget) == index:
                return key
        return None

    def focus_result_tab(self, key: str) -> bool:
        widget = self._result_tab_widgets.get(key)
        if widget is None:
            return False
        index = self.result_tabs.indexOf(widget)
        if index < 0:
            return False
        self.result_tabs.setCurrentIndex(index)
        return True

    def _set_result_tab_visible(self, key: str, visible: bool) -> None:
        widget = self._result_tab_widgets.get(key)
        if widget is None:
            return
        index = self.result_tabs.indexOf(widget)
        if index < 0:
            return
        set_tab_visible = getattr(self.result_tabs, "setTabVisible", None)
        if callable(set_tab_visible):
            set_tab_visible(index, visible)
        else:
            # PySide6 舊版沒有 setTabVisible 時，至少停用而不讓使用者進入錯誤頁。
            self.result_tabs.setTabEnabled(index, visible)

    def set_research_mode(self, mode_id: str, *, reveal_single_detail: bool = False) -> None:
        """依研究目的篩選結果頁，並保證 primary tab 可見。"""
        mode = mode_id or "single_stock"
        mode_tabs = {
            "single_stock": {"summary", "diagnostics", "charts", "optimization", "legacy", "registry", "evidence"},
            "batch_stock": {"batch", "summary", "diagnostics", "charts", "registry", "evidence"},
            "fixed_basket": {"batch", "summary", "diagnostics", "charts", "registry", "evidence"},
            "recommendation_replay": {"recommendation", "registry", "evidence"},
            "strategy_research": {"optimization", "summary", "diagnostics", "charts", "legacy", "registry", "evidence"},
        }
        primary = {
            "single_stock": "summary",
            "batch_stock": "batch",
            "fixed_basket": "batch",
            "recommendation_replay": "recommendation",
            "strategy_research": "optimization",
        }.get(mode, "summary")
        allowed = mode_tabs.get(mode, mode_tabs["single_stock"])
        self._research_mode_id = mode
        for key in self._result_tab_widgets:
            self._set_result_tab_visible(key, key in allowed)

        current_key = self.result_tab_key(self.result_tabs.currentIndex())
        target = "summary" if reveal_single_detail else primary
        if current_key not in allowed or reveal_single_detail:
            if target in self._result_tab_widgets and target in allowed:
                self.focus_result_tab(target)
            else:
                for key in self._result_tab_widgets:
                    if key in allowed:
                        self.focus_result_tab(key)
                        break

        mode_labels = {
            "single_stock": "單股回測：摘要／診斷／圖表",
            "batch_stock": "批次回測：批次結果，可雙擊 drill-down",
            "fixed_basket": "固定清單逐檔回測：批次結果，不是共享現金組合",
            "recommendation_replay": "推薦回放：回放結果與證據",
            "strategy_research": "策略研究：最佳化／驗證與證據",
        }
        self.mode_context_label.setText(f"目前模式：{mode_labels.get(mode, mode)}")
        self.result_purpose_label.setText(
            "結果目的：雙擊批次單檔後可回到摘要與診斷；Registry 比較不等於可 promote。"
            if mode in {"batch_stock", "fixed_basket"}
            else "結果目的：先看模式主結果，再用分析診斷與證據頁複核。"
        )

    def update_analyst_diagnostics(self, diagnostics: object) -> None:
        if hasattr(self, "analyst_diagnostics_widget"):
            self.analyst_diagnostics_widget.set_diagnostics(diagnostics)

    def clear_analyst_diagnostics(self) -> None:
        if hasattr(self, "analyst_diagnostics_widget"):
            self.analyst_diagnostics_widget.clear()

    def add_registry_compare_tab(self):
        """將 Research Run Registry 比較頁掛入既有 Research Lab 結果分頁。"""
        existing = getattr(self, "run_registry_compare_widget", None)
        if existing is not None:
            return existing

        service = getattr(self.parent_view, "research_run_service", None)
        if service is None:
            return None

        self.run_registry_compare_widget = RunRegistryCompareWidget(
            service,
            on_open_recommendation_run=(
                self.parent_view._open_recommendation_registry_run
            ),
        )
        from app_module.basic_strategy_saved_pair import BasicStrategySavedPairReader
        self.run_registry_compare_widget.configure_basic_pair(
            BasicStrategySavedPairReader(service, self.research_history_lookup.lookup),
            self.research_history_lookup.lookup,
            self._open_basic_pair_detail,
            self.return_basic_pair_button.hide,
        )
        from ui_qt.views.research_lab.registry_period_pair_controller import (
            RegistryPeriodPairController,
        )
        self.period_pair_controller = RegistryPeriodPairController(
            service, self.parent_view.config, self.run_registry_compare_widget,
            lambda: self.parent_view._execution_generation, parent=self.parent_view,
        )
        # 僅轉交Main已載入的快照或明示失敗；這裡不讀來源、不產生信任錨點。
        self.period_pair_controller.set_daily_acceptances(
            getattr(self.parent_view, "calendar_daily_acceptances", None),
            configuration_error=getattr(self.parent_view, "calendar_daily_acceptance_error", ""),
        )
        registry_banner = QLabel(
            "升級策略仍須通過版本驗證；Registry 的比較結果不會自動升級策略。"
        )
        registry_banner.setWordWrap(True)
        registry_banner.setAccessibleName("研究 Registry 升級限制")
        registry_banner.setToolTip("Research Registry comparison and promotion evidence boundary")
        registry_banner.setStyleSheet(
            f"padding: 8px; color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
        )
        self.registry_promotion_banner = registry_banner
        registry_container = QWidget()
        registry_layout = QVBoxLayout(registry_container)
        registry_layout.addWidget(registry_banner)
        from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel
        from ui_qt.widgets.comparison_evidence_panel import compact_comparison_audit
        self.period_calendar_disclosure = CollapsibleSectionPanel(
            "推薦回放完整期間：日曆來源設定", collapsed=True,
        )
        compact_comparison_audit(self.period_calendar_disclosure)
        self.period_calendar_disclosure.content_layout.addWidget(self.period_pair_controller.calendar_controls)
        registry_layout.addWidget(self.period_calendar_disclosure)
        registry_layout.addWidget(self.run_registry_compare_widget)
        self._register_result_tab("registry", registry_container, "研究 Registry")
        self.set_research_mode(self._research_mode_id)
        return self.run_registry_compare_widget

    def set_strategy_lab_comparison_layout(self) -> None:
        widget = getattr(self, "run_registry_compare_widget", None)
        if widget is None or widget.property("strategyLabProductLayout"):
            return
        widget.use_product_layout()
        container = widget.parentWidget()
        if container is not None:
            layout = container.layout()
            layout.setContentsMargins(0, 0, 0, 0)
            layout.insertWidget(0, widget)
        self.registry_promotion_banner.hide()

    def _open_basic_pair_detail(self, selected: object) -> None:
        self.parent_view._open_research_history_result(selected)
        self.return_basic_pair_button.show()

    def _return_to_basic_pair(self) -> None:
        if getattr(self.parent_view, "_product_section", None) is not None:
            self.parent_view.returnToComparisonRequested.emit()
        self.set_research_mode("single_stock")
        self.focus_result_tab("registry")
        if self.run_registry_compare_widget is not None:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, self.run_registry_compare_widget.focus_basic_pair_result)
        self.return_basic_pair_button.hide()

    def add_forward_performance_tab(self):
        """Mount the read-only evidence review pages in Research Lab."""
        existing = getattr(self, "forward_performance_widget", None)
        if existing is not None:
            return existing

        config = getattr(self.parent_view, "config", None)
        if config is None:
            return None

        service = create_forward_performance_dashboard_service(config)
        self.forward_performance_widget = ForwardPerformanceView(service, auto_refresh=False)
        self.evidence_review_widget = EvidenceReviewView(
            forward_performance_widget=self.forward_performance_widget,
            live_gap_service=create_live_research_gap_dashboard_service(config),
            signal_decay_service=create_signal_decay_dashboard_service(config),
            decision_quality_service=create_decision_quality_dashboard_service(config),
            evidence_history_service=create_evidence_operations_history_dashboard_service(config),
            evidence_approval_service=create_weekly_review_approval_service(
                config,
                projection_path=os.environ.get("WEEKLY_EVIDENCE_HISTORY_PROJECTION_PATH"),
            ),
            evidence_history_service_factory=lambda db_path: create_evidence_operations_history_dashboard_service(
                config, db_path=db_path
            ),
            evidence_approval_service_factory=lambda db_path: create_weekly_review_approval_service(
                config,
                projection_path=os.environ.get(
                    "WEEKLY_EVIDENCE_HISTORY_PROJECTION_PATH"
                ),
                db_path=db_path,
            ),
            evidence_action_item_lifecycle_service_factory=lambda db_path, projection_path: EvidenceActionItemLifecycleService(
                config,
                db_path=db_path,
                projection_path=projection_path,
            ),
            evidence_candidate_history_save_service_factory=lambda db_path, **kwargs: save_candidate_weekly_review_history(
                config,
                db_path=db_path,
                authorized_receipt_root=getattr(config, "output_root", None),
                authorized_recommendation_source_root=getattr(
                    config, "output_root", None
                ),
                **kwargs,
            ),
            evidence_history_source_path=str(getattr(config, "db_file", "")),
            scheduled_status_service=ScheduledEvidenceStatusService(config),
            evidence_db_path=str(getattr(config, "db_file", "")),
            defer_hidden_panels=True,
        )
        self._register_result_tab("evidence", self.evidence_review_widget, "證據覆盤")
        self.set_research_mode(self._research_mode_id)
        return self.forward_performance_widget

    def _jump_to_charts_tab(self) -> None:
        tab_key_map = getattr(self, "_result_tab_widgets", None)
        if isinstance(tab_key_map, dict) and "charts" in tab_key_map:
            idx = self.result_tabs.indexOf(tab_key_map["charts"])
            if idx >= 0:
                self.result_tabs.setCurrentIndex(idx)
                if hasattr(self, "ensure_chart_widgets"):
                    self.ensure_chart_widgets()
                return
        for idx in range(self.result_tabs.count()):
            if "圖表" in self.result_tabs.tabText(idx):
                self.result_tabs.setCurrentIndex(idx)
                if hasattr(self, "ensure_chart_widgets"):
                    self.ensure_chart_widgets()
                return
