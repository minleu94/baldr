"""以單層導覽區分純自選、舊候選來源、代碼清單及 typed 研究收藏。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import QObject, QModelIndex, QSignalBlocker, Signal
from PySide6.QtWidgets import QComboBox, QLabel, QPushButton, QTabBar, QVBoxLayout, QWidget

from app_module.watchlist_service import (
    _bookmark_payload_id,
    _bookmark_source,
    decode_daily_market_research_bookmark,
)


from ui_qt import perf_trace


class WatchlistProductLayout(QObject):
    """不重建 WatchlistView/model 的頁面導覽與唯讀列篩選。"""

    comparisonRequested = Signal(object)

    _SECTIONS = (
        ("all", "全部股票"),
        ("pure_self", "純自選"),
        ("candidates", "候選池"),
        ("saved_codes", "代碼清單"),
        ("research_bookmarks", "研究收藏"),
        ("comparison", "來源內比較／返回原研究"),
    )

    def __init__(self, watchlist_view: QWidget) -> None:
        super().__init__(watchlist_view)
        self.watchlist_view = watchlist_view
        self._installed = False
        self._active_section = "candidates"
        self._connected_model: Any | None = None
        self._connected_selection_model: Any | None = None
        self._transitioning = False
        self._last_synced_sig: tuple[object, ...] | None = None

    def install(self) -> bool:
        """在既有頁面前插入單層導覽，不移動任何現有 widget。"""
        if self._installed:
            return True
        view = self.watchlist_view
        splitter = getattr(view, "main_splitter", None)
        scroll = getattr(view, "page_scroll", None)
        content = scroll.widget() if scroll is not None and hasattr(scroll, "widget") else None
        layout = content.layout() if isinstance(content, QWidget) else None
        if splitter is None or layout is None or splitter.count() < 2:
            return False

        self.content = content
        self.content_layout = layout
        self.main_splitter = splitter
        self.candidate_panel = splitter.widget(0)
        self.saved_codes_panel = getattr(view, "saved_codes_panel", splitter.widget(1))
        self.preview_panel = getattr(view, "selected_stock_preview_card", None)
        self.section_selector = QComboBox(content)
        self.section_selector.setObjectName("watchlistProductSectionSelector")
        self.section_selector.setAccessibleName("候選與保存資料區")
        self.section_selector.setToolTip("切換純自選、其他來源候選、股票代碼清單、保存研究或來源內比較。")
        for key, label in self._SECTIONS:
            self.section_selector.addItem(label, key)
        self.section_selector.hide()
        self.section_tabs = QTabBar(content)
        self.section_tabs.setObjectName("watchlistProductSectionTabs")
        self.section_tabs.setAccessibleName("自選與名單分頁")
        self.section_tabs.setExpanding(False)
        self.section_tabs.setUsesScrollButtons(True)
        for key, label in self._SECTIONS[:-1]:
            index = self.section_tabs.addTab(label)
            self.section_tabs.setTabData(index, key)

        self.section_status = QLabel(content)
        self.section_status.setObjectName("watchlistProductSectionStatus")
        self.section_status.setProperty("role", "muted")
        self.section_status.setWordWrap(True)
        self.structure_summary = QLabel("尚未載入清單；目前來源分布未知。", self.candidate_panel)
        self.structure_summary.setObjectName("watchlistLoadedStructureSummary")
        self.structure_summary.setProperty("role", "caption")
        self.structure_summary.setWordWrap(True)
        self.structure_summary.setStyleSheet("padding: 1px 2px;")
        self.structure_summary.setToolTip(
            "只摘要目前已載入列的既有來源欄位；不預抓即時或歷史行情。"
        )
        candidate_layout = self.candidate_panel.layout()
        table = getattr(view, "stocks_table", None)
        if isinstance(candidate_layout, QVBoxLayout) and table is not None:
            table_index = candidate_layout.indexOf(table)
            if table_index >= 0:
                candidate_layout.insertWidget(table_index, self.structure_summary)

        self.comparison_panel = QWidget(content)
        self.comparison_panel.setObjectName("watchlistOriginalComparisonPanel")
        comparison_layout = QVBoxLayout(self.comparison_panel)
        self.comparison_status = QLabel(
            "此處可開啟所選研究保存時的來源內比較；尚不支援另外建立或編輯獨立比較清單。"
            "請先在「保存研究與查詢」選取一筆研究。",
            self.comparison_panel,
        )
        self.comparison_status.setWordWrap(True)
        self.comparison_button = QPushButton("開啟來源內比較", self.comparison_panel)
        self.comparison_button.setObjectName("watchlistOpenOriginalComparison")
        self.comparison_button.setEnabled(False)
        self.comparison_button.setToolTip("返回所選研究保存時的來源內比較。")
        comparison_layout.addWidget(self.comparison_status)
        comparison_layout.addWidget(self.comparison_button)
        comparison_layout.addStretch(1)
        self.comparison_panel.hide()
        self.inline_comparison_button = QPushButton("開啟保存的來源內比較")
        self.inline_comparison_button.setObjectName("watchlistInlineOriginalComparison")
        self.inline_comparison_button.clicked.connect(self._request_comparison)
        self.inline_comparison_button.hide()
        if self.preview_panel is not None:
            self.preview_panel.layout().addWidget(self.inline_comparison_button)

        target = getattr(view, "_body_container", splitter)
        splitter_index = layout.indexOf(target)
        if splitter_index < 0:
            splitter_index = layout.indexOf(splitter)
        if splitter_index < 0:
            return False
        layout.insertWidget(splitter_index, self.section_tabs)
        layout.insertWidget(splitter_index + 1, self.section_status)
        layout.insertWidget(splitter_index + 3, self.comparison_panel, 1)

        self.section_selector.currentIndexChanged.connect(self._on_selector_changed)
        self.section_tabs.currentChanged.connect(
            lambda index: self.select_section(self.section_tabs.tabData(index)) if index >= 0 else None
        )
        self.comparison_button.clicked.connect(self._request_comparison)
        updated = getattr(view, "watchlistUpdated", None)
        if updated is not None and hasattr(updated, "connect"):
            updated.connect(self.sync_rows)
        loaded = getattr(view, "watchlistLoaded", None)
        if loaded is not None and hasattr(loaded, "connect"):
            loaded.connect(self.sync_rows)
        refresh_button = getattr(view, "refresh_btn", None)
        clicked = getattr(refresh_button, "clicked", None)
        if clicked is not None and hasattr(clicked, "connect"):
            # 既有同步讀取 callback 先執行；其後再對新 model 做純呈現同步。
            clicked.connect(self.sync_rows)

        configure = getattr(view, "configure_product_sections", None)
        if callable(configure):
            configure(self._candidate_row_visible)
        self._installed = True
        return self.select_section("pure_self")

    def _on_selector_changed(self, index: int) -> None:
        if self._transitioning or index < 0:
            return
        key = self.section_selector.itemData(index)
        if isinstance(key, str):
            self.select_section(key)

    def select_section(self, section: str) -> bool:
        """切換顯示區；只改 widget visibility 與現有表格的 row-hidden 狀態。"""
        if not self._installed or section not in {key for key, _ in self._SECTIONS}:
            return False
        self._active_section = section
        self._transitioning = True
        index = self.section_selector.findData(section)
        self.section_selector.setCurrentIndex(index)
        with QSignalBlocker(self.section_tabs):
            if index < self.section_tabs.count():
                self.section_tabs.setCurrentIndex(index)
        self._transitioning = False
        change_section = getattr(self.watchlist_view, "show_product_section", None)
        if callable(change_section):
            change_section(section)

        if section == "comparison":
            self.structure_summary.hide()
            self.main_splitter.hide()
            self.comparison_panel.show()
            self.section_status.show()
            self.section_status.setText(
                "此處可開啟所選研究保存時的來源內比較；尚不支援另外建立或編輯獨立比較清單。"
            )
            self.sync_rows()
            return True

        self.comparison_panel.hide()
        self.section_status.setVisible(True)
        self.main_splitter.show()
        if section == "saved_codes":
            self.structure_summary.hide()
            self.candidate_panel.hide()
            self.saved_codes_panel.show()
            if self.preview_panel is not None:
                self.preview_panel.hide()
            self.section_status.setText(
                "這類清單只保存股票代碼，不包含當時的研究條件或資料版本。"
            )
            self.sync_rows()
            return True

        self.candidate_panel.show()
        self.saved_codes_panel.hide()
        self.structure_summary.setVisible(section in {"all", "pure_self", "candidates"})
        if section == "all":
            self.section_status.setText(
                "同時顯示目前群組的手動股票、候選與研究收藏；原來源及保存身份各自保留。"
            )
        elif section == "pure_self":
            self.section_status.setText(
                "顯示手動加入的股票；可新增、移除或開啟個股研究。"
            )
        elif section == "candidates":
            self.section_status.setText(
                "保留其他來源的候選及未能核對的舊收藏，來源標記與原操作保持。"
            )
        else:
            self.section_status.setText(
                "已核對保存身份的研究與查詢；可回訪原來源。"
            )
        self.sync_rows()
        return True

    def sync_rows(self, *_args) -> bool:
        """重套既有 model 的純視覺列篩選，不讀服務、不寫入收藏。"""
        perf_trace.count("sync_rows_calls")
        table = getattr(self.watchlist_view, "stocks_table", None)
        self._connect_selection_model(
            table.selectionModel() if table is not None else None
        )
        model = getattr(self.watchlist_view, "stocks_model", None)
        if table is None or model is None or table.model() is not model:
            self._render_structure_summary(None, self._active_section)
            self._update_comparison_action()
            return False
        dataframe_reader = getattr(model, "getDataFrame", None)
        if not callable(dataframe_reader):
            self._render_structure_summary(None, self._active_section)
            self._update_comparison_action()
            return False
        try:
            row_count = model.rowCount()
        except (TypeError, ValueError):
            self._render_structure_summary(None, self._active_section)
            self._update_comparison_action()
            return False

        if self._connected_model is not model:
            self._disconnect_model_signals()
            model.layoutChanged.connect(self.sync_rows)
            model.modelReset.connect(self.sync_rows)
            self._connected_model = model

        section = self._active_section
        apply_filters = getattr(self.watchlist_view, "_apply_candidate_search", None)
        search_input = getattr(self.watchlist_view, "candidate_search_input", None)
        current_query = (
            search_input.text().strip().casefold()
            if search_input is not None and hasattr(search_input, "text")
            else ""
        )
        current_review_filter = getattr(self.watchlist_view, "_candidate_review_filter", "all")
        load_succeeded = bool(getattr(self.watchlist_view, "_watchlist_load_succeeded", False))
        expected_search_sig = (
            id(model),
            getattr(model, "_mutation_epoch", 0),
            section,
            current_query,
            current_review_filter,
            load_succeeded,
        )
        already_searched = (
            getattr(self.watchlist_view, "_last_applied_search_sig", None) == expected_search_sig
        )
        if callable(apply_filters) and not already_searched:
            apply_filters()

        sync_sig = (id(model), getattr(model, "_mutation_epoch", 0), section, row_count, load_succeeded)
        if already_searched and self._last_synced_sig == sync_sig:
            self._update_comparison_action()
            return True

        stats_reader = getattr(self.watchlist_view, "_last_section_row_stats", None)
        stats_getter = getattr(self.watchlist_view, "_get_lightweight_row_index", None)
        if (
            callable(stats_getter)
            and isinstance(stats_reader, tuple)
            and len(stats_reader) == 8
            and stats_reader[0] == section
            and getattr(self.watchlist_view, "_last_applied_search_sig", None) == expected_search_sig
        ):
            _, typed_count, unknown_count, pure_self_count, manual_cnt, other_cnt, unmarked_cnt, visible_count = stats_reader
            self._render_structure_summary_counts(
                section, visible_count, manual_cnt, other_cnt, unmarked_cnt
            )
        else:
            # 相容路徑：當獨立單元測試傳入 mock watchlist_view 而無輕量索引時，仍支援單次掃描。
            records = dataframe_reader().to_dict("records") if row_count > 0 else []
            selection_model = table.selectionModel()
            selected_row_indices = (
                {selected.row() for selected in selection_model.selectedRows()}
                if selection_model is not None
                else set()
            )
            hidden_selected = False
            typed_count = 0
            unknown_count = 0
            pure_self_count = 0
            summary_rows: list[Any] = []
            updates_were_enabled = table.updatesEnabled()
            if not callable(apply_filters):
                table.setUpdatesEnabled(False)
            try:
                for row_index, row in enumerate(records):
                    typed = self._verified_research_bookmark(row)
                    if typed:
                        typed_count += 1
                    elif self._row_declares_bookmark(row):
                        unknown_count += 1
                    visible = self._candidate_row_visible(row, typed=typed)
                    if not callable(apply_filters):
                        hide = not visible
                        if table.isRowHidden(row_index) != hide:
                            table.setRowHidden(row_index, hide)
                    if not visible and row_index in selected_row_indices:
                        hidden_selected = True
                    if visible:
                        summary_rows.append(row)
                    if not typed and str(row.get("source", "") or "").strip() == "manual":
                        pure_self_count += 1
            finally:
                if not callable(apply_filters):
                    table.setUpdatesEnabled(updates_were_enabled)

            if hidden_selected and selection_model is not None:
                selection_model.clearSelection()
                table.setCurrentIndex(QModelIndex())

            self._render_structure_summary(summary_rows, section)
        if section == "all":
            message = (
                f"目前群組包含手動股票 {pure_self_count} 筆、已核對研究收藏 {typed_count} 筆；"
                "其他來源與未核對資料也一併顯示。"
            )
        elif section == "research_bookmarks":
            message = f"已核對保存身份的研究與查詢：{typed_count} 筆；可回訪原來源。"
        elif section == "pure_self":
            message = f"顯示手動加入的股票：{pure_self_count} 筆；可新增、移除或開啟個股研究。"
        elif section == "candidates":
            message = (
                "保留其他來源的候選及未能核對的舊收藏，來源標記與原操作保持。"
                + (
                    f"另有 {unknown_count} 筆未能核對的舊收藏，仍保留在候選區。"
                    if unknown_count
                    else "未能核對的舊收藏：0 筆。"
                )
            )
        else:
            message = self.section_status.text()
        self.section_status.setText(message)
        self._last_synced_sig = sync_sig
        self._update_comparison_action()
        return True

    def _render_structure_summary_counts(
        self,
        section: str,
        visible_count: int | None,
        manual: int = 0,
        other: int = 0,
        unmarked: int = 0,
    ) -> None:
        if not hasattr(self, "structure_summary"):
            return
        if section not in {"all", "pure_self", "candidates"}:
            self.structure_summary.hide()
            return
        self.structure_summary.show()
        section_label = {"all": "全部股票", "pure_self": "純自選", "candidates": "候選池"}[section]
        if visible_count is None:
            text = f"{section_label}｜清單尚未載入；來源分布未知。"
        elif visible_count == 0:
            text = f"{section_label}｜目前已載入 0 列｜來源分布尚無列可計數。"
        else:
            text = (
                f"{section_label}｜目前已載入 {visible_count} 列｜"
                f"手動 {manual}｜其他來源 {other}｜來源未標註 {unmarked}"
            )
        self.structure_summary.setText(text)
        self.structure_summary.setAccessibleName(text)

    def _render_structure_summary(self, rows: list[Any] | None, section: str) -> None:
        if rows is None:
            self._render_structure_summary_counts(section, None)
            return
        manual = other = unmarked = 0
        for row in rows:
            raw_source = row.get("source", row.get("來源", ""))
            source = raw_source.strip() if isinstance(raw_source, str) else ""
            if source == "manual":
                manual += 1
            elif source:
                other += 1
            else:
                unmarked += 1
        self._render_structure_summary_counts(section, len(rows), manual, other, unmarked)

    def _candidate_row_visible(self, row: Any, *, typed: bool | None = None) -> bool:
        if typed is None:
            typed = self._verified_research_bookmark(row)
        if self._active_section == "research_bookmarks":
            return typed
        if self._active_section == "pure_self":
            return not typed and str(row.get("source", "") or "").strip() == "manual"
        return self._active_section != "candidates" or not typed

    @staticmethod
    def verify_bookmark_fields(code: str, source: str, source_id: str, payload: object) -> bool:
        if not isinstance(payload, Mapping) or not isinstance(payload.get("schema_version"), str):
            return False
        try:
            bookmark = decode_daily_market_research_bookmark(payload)
        except (TypeError, ValueError):
            return False
        payload_id = _bookmark_payload_id(dict(payload))
        typed_source = _bookmark_source(bookmark)
        return bool(
            type(payload_id) is str
            and payload_id
            and type(source_id) is str
            and source_id == payload_id
            and code
            and source
            and source == typed_source
            and getattr(bookmark, "stock_code", None) == code
        )

    def _verified_research_bookmark(self, row: object) -> bool:
        if not isinstance(row, Mapping) and not callable(getattr(row, "get", None)):
            return False
        return self.verify_bookmark_fields(
            str(row.get("證券代號", row.get("stock_code", "")) or "").strip(),
            str(row.get("source", "") or "").strip(),
            str(row.get("source_id", "") or "").strip(),
            row.get("research_bookmark"),
        )

    def _disconnect_model_signals(self) -> None:
        """解除舊 model 的同步連線，避免換表後累積保留 model。"""
        model = self._connected_model
        if model is None:
            return
        for signal_name in ("layoutChanged", "modelReset"):
            signal = getattr(model, signal_name, None)
            disconnect = getattr(signal, "disconnect", None)
            if callable(disconnect):
                try:
                    disconnect(self.sync_rows)
                except (RuntimeError, TypeError):
                    pass
        self._connected_model = None

    def _connect_selection_model(self, selection_model: Any | None) -> None:
        """比較按鈕只訂閱目前表格的 selectionModel。"""
        if self._connected_selection_model is selection_model:
            return
        old_model = self._connected_selection_model
        old_signal = getattr(old_model, "selectionChanged", None)
        disconnect = getattr(old_signal, "disconnect", None)
        if callable(disconnect):
            try:
                disconnect(self._update_comparison_action)
            except (RuntimeError, TypeError):
                pass
        self._connected_selection_model = selection_model
        new_signal = getattr(selection_model, "selectionChanged", None)
        connect = getattr(new_signal, "connect", None)
        if callable(connect):
            connect(self._update_comparison_action)

    def _row_declares_bookmark(self, row: object) -> bool:
        checker = getattr(self.watchlist_view, "_row_declares_research_bookmark", None)
        if callable(checker):
            return bool(checker(row))
        getter = getattr(row, "get", None)
        return callable(getter) and bool(getter("research_bookmark"))

    def _selected_composite_envelope(self) -> Any | None:
        table = getattr(self.watchlist_view, "stocks_table", None)
        model = getattr(self.watchlist_view, "stocks_model", None)
        if table is None or model is None or table.model() is not model:
            return None
        selection = table.selectionModel()
        selected = selection.selectedRows() if selection is not None else []
        if len(selected) != 1:
            return None
        try:
            row = model.getDataFrame().iloc[selected[0].row()]
        except (AttributeError, IndexError, TypeError, ValueError):
            return None
        checker = getattr(self.watchlist_view, "_row_is_composite_bookmark", None)
        exact_reader = getattr(self.watchlist_view, "_exact_research_bookmark_id_for_row", None)
        if not callable(checker) or not checker(row) or not callable(exact_reader):
            return None
        try:
            exact_id = exact_reader(row)
        except (AttributeError, KeyError, TypeError, ValueError):
            return None
        if not exact_id or not self._verified_research_bookmark(row):
            return None
        try:
            from ui_qt.views.watchlist_view import _decode_composite_envelope

            return _decode_composite_envelope(row.get("research_bookmark"))
        except (TypeError, ValueError):
            return None

    def _update_comparison_action(self, *_args) -> None:
        if not hasattr(self, "comparison_button"):
            return
        envelope = self._selected_composite_envelope()
        self.comparison_button.setEnabled(envelope is not None)
        self.inline_comparison_button.setVisible(
            self.preview_panel is not None
            and self._active_section == "research_bookmarks"
            and envelope is not None
        )
        if envelope is None:
            self.comparison_status.setText(
                "此處可開啟所選研究保存時的來源內比較；尚不支援另外建立或編輯獨立比較清單。請先在「保存研究與查詢」選取一筆研究。"
            )
        else:
            self.comparison_status.setText(
                "已選取研究；可開啟保存時的來源內比較並返回原研究。"
            )

    def _request_comparison(self, *_args) -> None:
        envelope = self._selected_composite_envelope()
        if envelope is None:
            self._update_comparison_action()
            return
        self.comparisonRequested.emit(envelope)
