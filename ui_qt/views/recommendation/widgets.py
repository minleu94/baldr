"""推薦頁的文字與結果表格元件。"""

from math import ceil

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QKeyEvent, QPainter, QResizeEvent, QTextOption
from PySide6.QtWidgets import QAbstractSlider, QScrollArea, QTableView, QTextEdit

from ui_qt.theme import MIDNIGHT_ANALYST


class _RecommendationReasonText(QTextEdit):
    """展開後依完整文件高度排版，交外層頁面捲動。"""

    def __init__(self) -> None:
        super().__init__()
        self._expanded = False
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.document().documentLayout().documentSizeChanged.connect(self._sync_height)

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = expanded
        # 若 Native 字型或父版面限制高度，仍可捲到文件末尾。
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._sync_height()

    def _sync_height(self, *_args: object) -> None:
        height = max(520, ceil(self.document().size().height()) + 24) if self._expanded else 140
        if self.minimumHeight() != height:
            self.setMinimumHeight(height)
            self.updateGeometry()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._sync_height()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """展開全文時將閱讀導覽鍵交給外層頁面捲動。"""

        if self._expanded and (
            self.verticalScrollBar().maximum() == self.verticalScrollBar().minimum()
        ):
            key = event.key()
            modifiers = event.modifiers()
            action = None
            if key == Qt.Key.Key_PageDown and modifiers == Qt.KeyboardModifier.NoModifier:
                action = QAbstractSlider.SliderAction.SliderPageStepAdd
            elif key == Qt.Key.Key_PageUp and modifiers == Qt.KeyboardModifier.NoModifier:
                action = QAbstractSlider.SliderAction.SliderPageStepSub
            elif key == Qt.Key.Key_Home and modifiers in (
                Qt.KeyboardModifier.NoModifier,
                Qt.KeyboardModifier.ControlModifier,
            ):
                action = QAbstractSlider.SliderAction.SliderToMinimum
            elif key == Qt.Key.Key_End and modifiers in (
                Qt.KeyboardModifier.NoModifier,
                Qt.KeyboardModifier.ControlModifier,
            ):
                action = QAbstractSlider.SliderAction.SliderToMaximum

            if action is not None:
                parent = self.parentWidget()
                while parent is not None and not isinstance(parent, QScrollArea):
                    parent = parent.parentWidget()
                if isinstance(parent, QScrollArea):
                    outer_bar = parent.verticalScrollBar()
                    if outer_bar.maximum() > outer_bar.minimum():
                        outer_bar.triggerAction(action)
                        event.accept()
                        return

        # 文字區尚可自行捲動、尚未展開，或找不到外層頁面時，維持 QTextEdit 原行為。
        super().keyPressEvent(event)


class _RecommendationResultsTableView(QTableView):
    """在空表格原位說明結果區用途，不另佔一段版面。"""

    EMPTY_TITLE = "目前沒有可顯示的列"
    EMPTY_BODY = (
        "此處會顯示推薦列或同次篩選紀錄。請先看上方執行／讀回摘要；"
        "若尚未執行，設定條件後按「執行推薦」。"
    )

    def has_empty_rows(self) -> bool:
        model = self.model()
        return model is None or model.rowCount() == 0

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().paintEvent(event)
        if not self.has_empty_rows():
            return

        viewport = self.viewport()
        if viewport.width() < 80 or viewport.height() < 60:
            return
        painter = QPainter(viewport)
        try:
            bounds = viewport.rect().adjusted(20, 12, -20, -12)
            center_y = bounds.center().y()
            title_font = QFont(self.font())
            title_font.setBold(True)
            title_font.setPointSize(max(title_font.pointSize(), 11))
            painter.setFont(title_font)
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
            painter.drawText(
                bounds.left(),
                center_y - 20,
                bounds.width(),
                30,
                Qt.AlignmentFlag.AlignCenter,
                self.EMPTY_TITLE,
            )
            body_font = QFont(self.font())
            body_font.setPointSize(max(9, body_font.pointSize() - 1))
            painter.setFont(body_font)
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
            painter.drawText(
                bounds.left(),
                center_y + 8,
                bounds.width(),
                52,
                Qt.AlignmentFlag.AlignHCenter
                | Qt.AlignmentFlag.AlignTop
                | Qt.TextFlag.TextWordWrap,
                self.EMPTY_BODY,
            )
        finally:
            painter.end()
            return
        self._responsive_layout_timer.stop()
        event.accept()
