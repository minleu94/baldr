"""由已核對跨組合投影呈現名單與逐股資訊。"""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app_module.screener_lens_projection import CombinedCandidate, CombinedLensProjection
from ui_qt.models.screener_combined_lens_model import ScreenerCombinedLensModel
from ui_qt.widgets.theme_widgets import EmptyStatePanel


class ScreenerCombinedPanel(QWidget):
    """保留表格選取及捲動狀態；詳情只呈現原投影提供的證據。"""

    lens_requested = Signal(str)
    prepare_requested = Signal()
    source_setup_requested = Signal()

    def __init__(self, parent: QWidget | None = None, *, inline_screen: bool = False) -> None:
        super().__init__(parent)
        self.setObjectName("screenerCombinedPanel")
        self._projection: CombinedLensProjection | None = None
        self._base_status = ""
        self._notice = ""
        self._compact = False
        self._showing_detail = False
        self._inline_screen = inline_screen
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)
        self.status = QLabel("尚無同版本、已核驗的完整組合結果。")
        self.status.setObjectName("screenerCombinedStatus")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 2, 0, 2)
        action_row.setSpacing(8)
        self.setup_source_button = QPushButton("① 前往載入／核驗來源")
        self.setup_source_button.setObjectName("screenerCombinedSetupSource")
        self.setup_source_button.setProperty("variant", "primary")
        self.setup_source_button.clicked.connect(self.source_setup_requested)
        self.setup_source_button.hide()
        action_row.addWidget(self.setup_source_button)
        self.prepare_button = QPushButton("查詢三種規則" if inline_screen else "② 一鍵查詢各組合（唯讀）")
        self.prepare_button.setObjectName("screenerPrepareLenses")
        self.prepare_button.clicked.connect(self.prepare_requested)
        self.prepare_button.hide()
        action_row.addWidget(self.prepare_button)
        action_row.addStretch(1)
        root.addLayout(action_row)
        self.empty_guidance = EmptyStatePanel(
            "尚未產生跨組合篩選名單",
            "為避免未核對資料造成誤判，進場不會自動執行查詢。\n"
            "步驟 1：點上方「① 前往載入／核驗來源」選擇並核驗快照。\n"
            "步驟 2：核驗完成後點「② 一鍵查詢各組合（唯讀）」，或從左側「組合清單」／上方「自訂條件」進行篩選。",
        )
        self.empty_guidance.setObjectName("screenerCombinedEmptyGuidance")
        root.addWidget(self.empty_guidance)
        self.body = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        root.addLayout(self.body, 1)
        self.table = QTableView()
        self.table.setObjectName("screenerCombinedTable")
        self.table.setAccessibleName("跨組合綜合名單")
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.model = ScreenerCombinedLensModel()
        self.table.setModel(self.model)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.selectionModel().currentChanged.connect(self._current_changed)
        self.body.addWidget(self.table, 2)
        self.detail = QWidget()
        self.detail.setObjectName("screenerCombinedDetail")
        detail_layout = QVBoxLayout(self.detail)
        detail_layout.setContentsMargins(4, 0, 0, 0)
        self.back = QPushButton("← 返回名單")
        self.back.clicked.connect(self.return_to_list)
        detail_layout.addWidget(self.back)
        self.detail_heading = QLabel("選取股票以查看命中理由")
        self.detail_heading.setWordWrap(True)
        detail_layout.addWidget(self.detail_heading)
        self.evidence_text = QPlainTextEdit()
        self.evidence_text.setObjectName("screenerCombinedEvidence")
        self.evidence_text.setReadOnly(True)
        detail_layout.addWidget(self.evidence_text, 1)
        self.lens_buttons = QVBoxLayout()
        detail_layout.addLayout(self.lens_buttons)
        self.body.addWidget(self.detail, 1)
        self.detail.hide()

    def set_compact(self, compact: bool) -> None:
        self._compact = compact
        self._sync_visibility()

    def set_source_setup_needed(self, needed: bool) -> None:
        """來源尚未載入或核驗時，引導先載入來源並停用一鍵組合查詢。"""
        self.setup_source_button.setVisible(needed)
        self.prepare_button.setEnabled(not needed)
        self.prepare_button.setToolTip(
            "請先載入並核驗研究來源後，再執行一鍵查詢各組合。"
            if needed
            else "在同一已核驗來源下查詢各組合並產生綜合名單。"
        )

    def set_unavailable(self, reason: str) -> None:
        self._projection = None
        self._base_status = ""
        self._notice = ""
        self.model.set_projection(None)
        self.status.setText(reason if self._inline_screen else f"綜合名單不可彙整：{reason}")
        self._showing_detail = False
        self._sync_visibility()

    def set_projection(self, projection: CombinedLensProjection) -> None:
        if projection == self._projection:
            return
        self._projection = projection
        self.model.set_projection(projection)
        self._base_status = (
            f"綜合名單：{len(projection.candidates)} 檔｜{len(projection.lens_counts)} 個已完成組合｜"
            f"決策日 {projection.source.decision_date}｜資料日 {projection.source.data_date}｜篩選用，非推薦"
        )
        if projection.source.availability_basis == "owner_t_plus_one":
            self._base_status += "｜Owner 核准 T+1 09:00（+08:00）可得研究假設；資料日為來源截止日，個股日期可不同；非歷史 PIT 證據"
        if projection.revenue_quality_checked_for_matches:
            self._base_status += "｜月營收品質：已排除降級與未知"
        else:
            self._base_status += "｜月營收降級品質尚未全面核對，名單可能包含降級股票"
        self._notice = ""
        self.status.setText(self._base_status)
        self._showing_detail = False
        self._sync_visibility()

    def set_result_notice(self, notice: str) -> None:
        """只更新既有結果的說明，不重建表格或改變閱讀位置。"""
        if self._projection is None or notice == self._notice:
            return
        self._notice = notice
        self.status.setText(f"{notice}｜{self._base_status}" if notice else self._base_status)

    def _current_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        candidate = self.model.data(current, Qt.ItemDataRole.UserRole)
        if not isinstance(candidate, CombinedCandidate) or self._projection is None:
            return
        self.detail_heading.setText(f"{candidate.stock_code}｜命中 {candidate.hit_count}/{candidate.lens_total} 組")
        pin = self._projection.source
        lines = [f"來源：{pin.source_key}", f"版本：{pin.identity}",
                 f"決策日：{pin.decision_date}；資料日：{pin.data_date}", ""]
        if candidate.unknown_lens_names:
            lines.extend(("以下組合資料未知、未評估或降級排除：" + "、".join(candidate.unknown_lens_names), ""))
        while self.lens_buttons.count():
            item = self.lens_buttons.takeAt(0)
            button = item.widget()
            if button is not None:
                button.deleteLater()
        for hit in candidate.evidence:
            lines.extend((f"{hit.lens_name}",
                          "入選理由：" + ("；".join(hit.reasons) if hit.reasons else "來源未提供"),
                          "注意事項：" + ("；".join(hit.warnings) if hit.warnings else "來源未提供"), ""))
            button = QPushButton(f"查看 {hit.lens_name}")
            button.clicked.connect(lambda _checked=False, key=hit.lens_id: self.lens_requested.emit(key))
            self.lens_buttons.addWidget(button)
        self.evidence_text.setPlainText("\n".join(lines))
        self._showing_detail = True
        self._sync_visibility()

    def return_to_list(self) -> None:
        self._showing_detail = False
        self._sync_visibility()
        self.table.setFocus(Qt.FocusReason.OtherFocusReason)

    def _sync_visibility(self) -> None:
        has_projection = self._projection is not None
        self.empty_guidance.setVisible(not self._inline_screen and not has_projection)
        self.table.setVisible(has_projection and not (self._compact and self._showing_detail))
        self.detail.setVisible(has_projection and self._showing_detail)
        self.back.setVisible(has_projection and self._compact and self._showing_detail)
