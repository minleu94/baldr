"""非模態個股研究報告對話框元件。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel, QTabWidget, QVBoxLayout, QWidget

from app_module.decision_continuity_controller import DecisionContinuityController
from app_module.decision_outcome_journey import DecisionOutcomeJourneyService
from app_module.research_session import ResearchStockContextDTO
from app_module.stock_research_report_service import StockResearchReportReadService
from ui_qt.widgets.decision_outcome_journey_widget import DecisionOutcomeJourneyWidget

if TYPE_CHECKING:
    from ui_qt.views.stock_research_report_view import StockResearchReportView


class StockResearchReportDialog(QDialog):
    """非模態單股報告視窗；關閉前會合作式取消背景讀取。"""

    def __init__(
        self,
        service: StockResearchReportReadService,
        context: ResearchStockContextDTO,
        *,
        stock_codes: Sequence[str] = (),
        journey_service: DecisionOutcomeJourneyService | None = None,
        continuity_controller: DecisionContinuityController | None = None,
        current_research_notice: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        from ui_qt.views.stock_research_report_view import StockResearchReportView

        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setModal(False)
        self._title_prefix = (
            "目前個股行情與資料（獨立研究）"
            if current_research_notice is not None
            else "個股研究報告"
        )
        self.setWindowTitle(f"{self._title_prefix}｜{context.stock_code}")
        self.setMinimumSize(360, 280)
        self.resize(1120, 760)
        layout = QVBoxLayout(self)
        if current_research_notice is not None:
            notice = QLabel(current_research_notice, self)
            notice.setObjectName("stockResearchIndependentCurrentNotice")
            notice.setWordWrap(True)
            notice.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(notice)
        self.dialog_tabs = QTabWidget()
        self.dialog_tabs.setObjectName("stockResearchDialogTabs")
        self.dialog_tabs.setDocumentMode(True)
        self.report_view: StockResearchReportView = StockResearchReportView(
            service,
            context,
            stock_codes=stock_codes,
            parent=self,
        )
        self.report_view.activeStockChanged.connect(self._on_report_stock_changed)
        if current_research_notice is not None:
            self.report_view.return_button.setText("關閉並返回原 H20 報告")
            self.report_view.return_button.setAccessibleName("關閉並返回原 H20 報告")
            self.report_view.return_button.setToolTip(
                "關閉這份目前行情的獨立研究；原保存 H20 報告與來源保持不變。"
            )
        self.report_view.activeContextChanged.connect(self._on_report_context_changed)
        self.dialog_tabs.addTab(self.report_view, "個股研究報告")
        self.journey_view: DecisionOutcomeJourneyWidget | None = None
        if journey_service is not None:
            self.journey_view = DecisionOutcomeJourneyWidget(
                journey_service,
                context,
                continuity_controller=continuity_controller,
                parent=self,
            )
            self.dialog_tabs.addTab(self.journey_view, "決策 → 結果")
        layout.addWidget(self.dialog_tabs)
        self._close_requested = False
        self.report_view.readyToClose.connect(self._maybe_accept_after_close)
        self.report_view.returnRequested.connect(self._begin_close)
        if self.journey_view is not None:
            self.journey_view.readyToClose.connect(self._maybe_accept_after_close)

    def set_context(
        self,
        context: ResearchStockContextDTO,
        *,
        stock_codes: Sequence[str] | None = None,
    ) -> None:
        self.setWindowTitle(f"{self._title_prefix}｜{context.stock_code}")
        if stock_codes is not None:
            self.report_view.set_stock_codes(stock_codes)
        self.report_view.set_context(context)

    def _on_report_stock_changed(self, stock_code: str) -> None:
        """同步報告頁內搜尋／上一檔切換後的外層視窗標題。"""

        code = str(stock_code).strip()
        if code:
            self.setWindowTitle(f"{self._title_prefix}｜{code}")

    def _on_report_context_changed(
        self,
        context: ResearchStockContextDTO | None,
    ) -> None:
        """讓 Journey 重新以 exact result_id + stock_code 驗證候選。"""

        if self.journey_view is not None:
            self.journey_view.set_context(context)

    def closeEvent(self, event: Any) -> None:  # noqa: N802 - Qt override
        self._close_requested = True
        report_ready = self.report_view.request_close()
        journey_ready = (
            True
            if self.journey_view is None
            else self.journey_view.request_close()
        )
        if not report_ready or not journey_ready:
            event.ignore()
            return
        super().closeEvent(event)

    def _begin_close(self) -> None:
        self._close_requested = True
        self.close()

    def _maybe_accept_after_close(self) -> None:
        if self._close_requested and not self.is_busy():
            self.accept()

    def is_busy(self) -> bool:
        return self.report_view.is_busy() or bool(
            self.journey_view is not None and self.journey_view.is_busy()
        )
