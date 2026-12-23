"""
大盤指數視圖
顯示市場狀態檢測結果
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QBoxLayout, QGridLayout, QLabel,
    QPushButton, QTextEdit, QPlainTextEdit, QGroupBox, QSplitter,
    QScrollArea, QFrame, QSizePolicy, QDialog, QDialogButtonBox
)
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from typing import Optional, Dict, Any
from html import escape
import math
from decimal import Decimal
from numbers import Real

from app_module.regime_service import RegimeService
from app_module.dtos import RegimeResultDTO
from ui_qt.workers.task_worker import TaskWorker
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.research_date_presentation import source_data_date_text
from ui_qt.widgets.info_button import InfoButton
from ui_qt.widgets.layout_helpers import create_scroll_area
from ui_qt.shared_market_research_consumer import (
    SharedMarketResearchConsumer,
    SharedMarketResearchRead,
    shared_market_research_summary,
)


def _load_regime_detection(
    regime_service: RegimeService,
) -> tuple[RegimeResultDTO, Dict[str, Any] | None]:
    """只呼叫服務並整理結果；背景工作不得接觸 Qt widgets。"""
    dto_method = getattr(regime_service, "detect_regime_dto", None)
    if callable(dto_method):
        regime_result: RegimeResultDTO = dto_method().to_legacy()
    else:
        regime_result = regime_service.detect_regime()
    if regime_result.details.get("error"):
        raise ValueError(str(regime_result.details["error"]))
    strategy_config = regime_service.get_strategy_config(regime_result.regime)
    return regime_result, strategy_config


# ============================================================================
# 顏色常數定義（集中管理）- 深色主題優化
# ============================================================================
# 背景色（深色主題）
COLOR_BG_DARK = MIDNIGHT_ANALYST.surface_1
COLOR_BG_DARKER = MIDNIGHT_ANALYST.app_bg

# 市場狀態分類色（Tag Color）- 僅用於狀態名稱文字
COLOR_TAG_TREND = "#2e7d32"      # 深綠（趨勢追蹤）
COLOR_TAG_REVERSION = "#f57c00"  # 橙（均值回歸）
COLOR_TAG_BREAKOUT = "#1976d2"   # 藍（突破準備）
COLOR_TAG_DEFAULT = MIDNIGHT_ANALYST.text_muted

# 信心度顏色（深色主題下使用接近白色，確保可讀性）
COLOR_CONF_HIGH = MIDNIGHT_ANALYST.text_primary
COLOR_CONF_MEDIUM = MIDNIGHT_ANALYST.text_secondary
COLOR_CONF_LOW = MIDNIGHT_ANALYST.text_muted

# 文字顏色（深色主題）
COLOR_TEXT_PRIMARY = MIDNIGHT_ANALYST.text_primary
COLOR_TEXT_SECONDARY = MIDNIGHT_ANALYST.text_secondary
COLOR_TEXT_TERTIARY = MIDNIGHT_ANALYST.text_muted
COLOR_TEXT_TITLE = MIDNIGHT_ANALYST.text_secondary

# 分隔線顏色（深色主題）
COLOR_BORDER = MIDNIGHT_ANALYST.border


class _MAPositionGaugeWidget(QWidget):
    """以水平位階尺視覺化呈現收盤價與 MA20 / MA60 的相對距離。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._close: float | None = None
        self._ma20: float | None = None
        self._ma60: float | None = None
        self.setFixedHeight(18)

    def set_values(
        self,
        *,
        close: float | None,
        ma20: float | None,
        ma60: float | None,
    ) -> None:
        self._close = close
        self._ma20 = ma20
        self._ma60 = ma60
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = max(40, self.width())
        h = self.height()
        track_y = h // 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(MIDNIGHT_ANALYST.surface_1))
        painter.drawRoundedRect(4, track_y - 4, w - 8, 8, 4, 4)

        pts = [v for v in (self._close, self._ma20, self._ma60) if v is not None and math.isfinite(v)]
        if len(pts) < 2:
            painter.end()
            return
        lo = min(pts) * 0.985
        hi = max(pts) * 1.015
        span = max(1e-6, hi - lo)
        to_x = lambda v: int(10 + ((v - lo) / span) * max(10, w - 20))

        if self._ma60 is not None:
            mx = to_x(self._ma60)
            painter.setPen(QPen(QColor("#a855f7"), 2.5))
            painter.drawLine(mx, 3, mx, h - 3)
        if self._ma20 is not None:
            mx = to_x(self._ma20)
            painter.setPen(QPen(QColor("#f59e0b"), 2.5))
            painter.drawLine(mx, 3, mx, h - 3)
        if self._close is not None:
            cx = to_x(self._close)
            painter.setPen(QPen(QColor("#ffffff"), 1.5))
            painter.setBrush(QColor(MIDNIGHT_ANALYST.accent))
            painter.drawEllipse(cx - 5, track_y - 5, 10, 10)
        painter.end()


class MarketRegimeView(QWidget):
    effectiveDateChanged = Signal(str)
    """大盤指數視圖"""

    LAYER1_2_STACK_BREAKPOINT = 820
    
    def __init__(self, regime_service: RegimeService, parent=None):
        """初始化大盤指數視圖
        
        Args:
            regime_service: 市場狀態服務實例
            parent: 父窗口
        """
        super().__init__(parent)
        self.regime_service = regime_service
        self._regime_worker: TaskWorker | None = None
        self._last_regime_result: RegimeResultDTO | None = None
        self._regime_request_id = 0
        self._regime_view_closing = False
        self._auto_detected = False

        self._setup_ui()
        self.shared_research_consumer = SharedMarketResearchConsumer(self)
        self.shared_research_consumer.sourceChanged.connect(
            self._on_shared_research_source_changed
        )
        self.shared_research_consumer.resultReady.connect(
            self._on_shared_research_result
        )
        self.shared_research_consumer.failed.connect(
            self._on_shared_research_failure
        )

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        if (
            not self._auto_detected
            and self._last_regime_result is None
            and self.layer1_status.text() == "尚未檢測"
            and self._regime_worker is None
            and not self._is_shutting_down()
            and isinstance(self.regime_service, RegimeService)
        ):
            self._auto_detected = True
            QTimer.singleShot(0, self._start_regime_detection)
    
    def _setup_ui(self):
        """設置 UI"""
        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(0)
        page_content = QWidget()
        main_layout = QVBoxLayout(page_content)
        main_layout.setSpacing(6)
        main_layout.setContentsMargins(6, 4, 6, 4)
        
        # 標題列（標題 + 重新檢測按鈕 + InfoButton，省去額外按鈕列空間）
        title_layout = QHBoxLayout()
        title = QLabel("大盤指數")
        title_font = QFont()
        title_font.setPointSize(14)
        title_font.setBold(True)
        title.setFont(title_font)
        title_layout.addWidget(title)
        title_layout.addStretch()

        self.regime_loading_label = QLabel("")
        self.regime_loading_label.setObjectName("MarketRegimeLoadingStatus")
        self.regime_loading_label.setAccessibleName("市場狀態檢測狀態")
        self.regime_loading_label.setAccessibleDescription("尚未檢測。")
        self.regime_loading_label.setWordWrap(True)
        title_layout.addWidget(self.regime_loading_label)

        detect_btn = QPushButton("檢測市場狀態")
        detect_btn.setMinimumHeight(30)
        detect_btn.setObjectName("MarketRegimeDetectButton")
        detect_btn.setAccessibleName("檢測市場狀態")
        detect_btn.clicked.connect(self._start_regime_detection)
        self.detect_btn = detect_btn
        title_layout.addWidget(detect_btn)

        info_btn = InfoButton("market_regime", self)
        title_layout.addWidget(info_btn)
        main_layout.addLayout(title_layout)
        
        # 使用垂直分割器來分割市場狀態和策略建議（50/50）
        splitter = QSplitter(Qt.Vertical)
        splitter.setChildrenCollapsible(False)
        self._main_splitter = splitter
        
        # 上半部分：市場狀態顯示（三層資訊架構）
        status_group = QGroupBox("市場狀態")
        status_group.setStyleSheet(f"""
            QGroupBox {{
                background-color: {COLOR_BG_DARK};
                border: 1px solid {COLOR_BORDER};
                border-radius: {MIDNIGHT_ANALYST.radius_panel}px;
                margin-top: 8px;
                padding: 10px 6px 6px 6px;
            }}
            QGroupBox::title {{
                background-color: {COLOR_BG_DARK};
                color: {COLOR_TEXT_TITLE};
                subcontrol-origin: margin;
                left: 12px;
                padding: 1px 6px;
                border: 1px solid {MIDNIGHT_ANALYST.border_subtle};
                border-radius: {MIDNIGHT_ANALYST.radius_badge}px;
            }}
        """)
        status_layout = QVBoxLayout()
        status_layout.setContentsMargins(10, 8, 10, 8)
        status_layout.setSpacing(6)
        
        # Layer 1 + Layer 2: 寬版並排；窄版改為由上而下，避免來源條件被擠窄。
        layer1_2_container = QWidget()
        layer1_2_container.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Minimum,
        )
        self.layer1_2_container = layer1_2_container
        layer1_2_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.layer1_2_layout = layer1_2_layout
        layer1_2_layout.setContentsMargins(0, 0, 0, 0)
        layer1_2_layout.setSpacing(25)  # 增加間距
        
        # Layer 1: 市場結論層（Decision Layer）- 左側 60%
        layer1_widget = QWidget()
        layer1_widget.setStyleSheet(f"background-color: {COLOR_BG_DARK};")
        layer1_layout = QVBoxLayout()
        layer1_layout.setContentsMargins(0, 0, 0, 0)
        layer1_layout.setSpacing(8)  # 減少間距，讓信心度緊貼市場狀態
        
        # 移除"市場結論"標題，或降級為極小的標籤（視覺上幾乎不可見）
        # 市場狀態名稱是唯一視覺錨點
        self.layer1_title = QLabel("")  # 隱藏標題，不搶視覺焦點
        layer1_layout.addWidget(self.layer1_title)
        self.layer1_title.hide()  # 完全隱藏
        
        # 市場狀態 + 信心度並排成單行，緊接簡短說明（最多兩行，不浪費垂直空間）
        layer1_top_row = QHBoxLayout()
        layer1_top_row.setContentsMargins(0, 0, 0, 0)
        layer1_top_row.setSpacing(10)

        self.layer1_status = QLabel("尚未檢測")
        status_font = QFont()
        status_font.setPointSize(16)
        status_font.setBold(True)
        self.layer1_status.setFont(status_font)
        self.layer1_status.setStyleSheet(f"color: {COLOR_TAG_DEFAULT}; padding: 0; margin: 0;")
        layer1_top_row.addWidget(self.layer1_status)

        self.layer1_confidence = QLabel("")
        self.layer1_confidence.setTextFormat(Qt.RichText)
        confidence_font = QFont()
        confidence_font.setPointSize(10)
        confidence_font.setBold(False)
        self.layer1_confidence.setFont(confidence_font)
        self.layer1_confidence.setStyleSheet("padding: 0; margin: 0;")
        self.layer1_confidence.setToolTip(
            "規則匹配度是 detector 對目前資料符合規則的程度，不是未來勝率或成功機率。"
        )
        layer1_top_row.addWidget(self.layer1_confidence, 1)
        layer1_layout.addLayout(layer1_top_row)

        self.layer1_description = QLabel("")
        self.layer1_description.setWordWrap(True)
        desc_font = QFont()
        desc_font.setPointSize(9.5)
        self.layer1_description.setFont(desc_font)
        self.layer1_description.setStyleSheet(f"color: {COLOR_TEXT_SECONDARY}; padding-top: 2px;")
        layer1_layout.addWidget(self.layer1_description)

        # 大盤指標與規則體質摘要條（資料日期、大盤收盤、MA20/60、ADX/RSI）
        self.regime_metrics_strip = QFrame(layer1_widget)
        self.regime_metrics_strip.setObjectName("marketRegimeMetricsStrip")
        self.regime_metrics_strip.setFixedHeight(128)
        self.regime_metrics_strip.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self.regime_metrics_strip.setStyleSheet(
            f"QFrame#marketRegimeMetricsStrip {{"
            f" background-color: {MIDNIGHT_ANALYST.surface_2};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
            "}"
        )
        metrics_row = QGridLayout(self.regime_metrics_strip)
        metrics_row.setContentsMargins(10, 8, 10, 8)
        metrics_row.setHorizontalSpacing(10)
        metrics_row.setVerticalSpacing(6)
        self._regime_metric_labels: dict[str, QLabel] = {}
        self._regime_metric_cells: list[QWidget] = []
        for idx, (mkey, mtitle) in enumerate((
            ("date", "資料日期"),
            ("close", "大盤收盤"),
            ("ma", "MA20／MA60"),
            ("adx_rsi", "ADX／RSI"),
        )):
            cell_widget = QWidget(self.regime_metrics_strip)
            cell = QVBoxLayout(cell_widget)
            cell.setContentsMargins(0, 0, 0, 0)
            cell.setSpacing(2)
            mt = QLabel(mtitle, cell_widget)
            mt.setStyleSheet(f"font-size: 10px; color: {MIDNIGHT_ANALYST.text_muted}; border: none;")
            mv = QLabel("待檢測", cell_widget)
            mv.setObjectName(f"marketRegimeMetricValue_{mkey}")
            mv.setStyleSheet(f"font-size: 12px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary}; border: none;")
            mv.setWordWrap(True)
            cell.addWidget(mt)
            cell.addWidget(mv)
            metrics_row.addWidget(cell_widget, 0, idx)
            metrics_row.setColumnStretch(idx, 1)
            self._regime_metric_labels[mkey] = mv
            self._regime_metric_cells.append(cell_widget)
        self._regime_metrics_grid = metrics_row
        self.regime_metrics_strip.hide()
        layer1_layout.addWidget(self.regime_metrics_strip)
        
        layer1_layout.addStretch()
        layer1_widget.setLayout(layer1_layout)
        self.layer1_widget = layer1_widget
        layer1_2_layout.addWidget(layer1_widget, 3)  # stretch factor = 3 (60%)
        
        # Layer 2: 判斷摘要層（Explanation Summary）- 右側 40%
        layer2_widget = QWidget()
        layer2_widget.setStyleSheet(f"background-color: {COLOR_BG_DARK};")
        layer2_layout = QVBoxLayout()
        layer2_layout.setContentsMargins(0, 0, 0, 0)
        layer2_layout.setSpacing(4)
        
        # 標題：判斷摘要（緊湊單行）
        layer2_title = QLabel("判斷摘要")
        layer2_title_font = QFont()
        layer2_title_font.setPointSize(9)
        layer2_title_font.setBold(False)
        layer2_title.setFont(layer2_title_font)
        layer2_title.setStyleSheet(f"color: {COLOR_TEXT_TERTIARY}; padding-bottom: 2px; border-bottom: 1px solid {COLOR_BORDER};")
        layer2_layout.addWidget(layer2_title)
        
        # 判斷摘要內容（字級比市場結論小，行距略小）
        self.layer2_label = QLabel("", layer2_widget)
        self.layer2_label.setWordWrap(True)
        self.layer2_label.setAlignment(Qt.AlignTop)
        self.layer2_label.setTextFormat(Qt.RichText)  # 支持 HTML 格式
        summary_font = QFont()
        summary_font.setPointSize(9)  # 比市場結論小一級
        self.layer2_label.setFont(summary_font)
        self.layer2_label.setStyleSheet(f"color: {COLOR_TEXT_SECONDARY}; line-height: 1.4; padding: 0;")  # 減少 padding
        self.layer2_label.setText("點擊「檢測市場狀態」按鈕查看判斷摘要")
        # 保留相容的摘要文字供既有診斷與無障礙摘要讀取；視覺改由逐條狀態項呈現。
        self.layer2_label.setAccessibleName("市場狀態來源條件摘要")
        self.layer2_label.hide()

        self.layer2_conditions_layout = QVBoxLayout()
        self.layer2_conditions_layout.setContentsMargins(0, 0, 0, 0)
        self.layer2_conditions_layout.setSpacing(3)
        self.layer2_condition_rows: list[tuple[QFrame, QLabel, QLabel]] = []
        for index in range(3):
            row = QFrame()
            row.setObjectName(f"marketRegimeConditionRow_{index}")
            row.setFrameShape(QFrame.StyledPanel)
            row.setFrameShadow(QFrame.Plain)
            row.setStyleSheet(
                f"QFrame#marketRegimeConditionRow_{index} {{"
                f"background-color: {MIDNIGHT_ANALYST.surface_2}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; "
                f"border-radius: {MIDNIGHT_ANALYST.radius_badge}px; }}"
            )
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(6, 3, 6, 3)
            row_layout.setSpacing(6)
            status_label = QLabel("")
            status_label.setObjectName(f"marketRegimeConditionStatus_{index}")
            status_label.setAlignment(Qt.AlignCenter)
            status_label.setMinimumWidth(60)
            status_label.setStyleSheet(
                f"color: {COLOR_TEXT_PRIMARY}; font-weight: 700; "
                f"background-color: {MIDNIGHT_ANALYST.surface_1}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
                f"border-radius: {MIDNIGHT_ANALYST.radius_badge}px; padding: 2px 4px;"
            )
            condition_label = QLabel("")
            condition_label.setObjectName(f"marketRegimeConditionText_{index}")
            condition_label.setWordWrap(True)
            condition_label.setTextFormat(Qt.PlainText)
            condition_label.setStyleSheet(f"color: {COLOR_TEXT_SECONDARY}; border: none;")
            row_layout.addWidget(status_label, 0)
            row_layout.addWidget(condition_label, 1)
            self.layer2_conditions_layout.addWidget(row)
            self.layer2_condition_rows.append((row, status_label, condition_label))
            row.hide()

        self.layer2_empty_label = QLabel("點擊「檢測市場狀態」按鈕查看判斷摘要")
        self.layer2_empty_label.setObjectName("marketRegimeConditionEmpty")
        self.layer2_empty_label.setWordWrap(True)
        self.layer2_empty_label.setAccessibleName("市場狀態來源條件狀態")
        self.layer2_empty_label.setStyleSheet(f"color: {COLOR_TEXT_SECONDARY};")
        self.layer2_conditions_layout.addWidget(self.layer2_empty_label)
        layer2_layout.addLayout(self.layer2_conditions_layout)
        
        layer2_layout.addStretch()
        layer2_widget.setLayout(layer2_layout)
        self.layer2_widget = layer2_widget
        layer1_2_layout.addWidget(layer2_widget, 2)  # stretch factor = 2 (40%)
        
        layer1_2_container.setLayout(layer1_2_layout)
        self._sync_layer1_2_layout()
        status_layout.addWidget(layer1_2_container)
        
        # Layer 3: 技術體質視覺化（常駐縱向顯示，免手動展開或水平捲動）
        layer3_group = QGroupBox("技術體質視覺化")
        layer3_group.setCheckable(False)
        layer3_group.toggled.connect(self._on_layer3_toggled)
        layer3_group.setStyleSheet(f"""
            QGroupBox {{
                background-color: {COLOR_BG_DARK};
                border: 1px solid {COLOR_BORDER};
                border-radius: {MIDNIGHT_ANALYST.radius_panel}px;
                margin-top: 6px;
                padding: 10px 6px 6px 6px;
            }}
            QGroupBox::title {{
                background-color: {COLOR_BG_DARK};
                color: {COLOR_TEXT_TITLE};
                subcontrol-origin: margin;
                left: 12px;
                padding: 1px 6px;
                border: 1px solid {MIDNIGHT_ANALYST.border_subtle};
                border-radius: {MIDNIGHT_ANALYST.radius_badge}px;
            }}
        """)
        layer3_layout = QVBoxLayout()
        layer3_layout.setContentsMargins(8, 6, 8, 6)
        layer3_layout.setSpacing(4)

        self.layer3_toolbar = QWidget(layer3_group)
        layer3_toolbar_layout = QHBoxLayout(self.layer3_toolbar)
        layer3_toolbar_layout.setContentsMargins(0, 0, 0, 0)
        layer3_toolbar_layout.setSpacing(8)
        layer3_hint = QLabel("可向右捲動各分組，或開啟獨立視窗一次檢視全部指標。")
        layer3_hint.setStyleSheet(f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_muted};")
        layer3_toolbar_layout.addWidget(layer3_hint, 1)
        self.layer3_popout_btn = QPushButton("完整檢視全部指標 ↗", self.layer3_toolbar)
        self.layer3_popout_btn.setObjectName("marketRegimeLayer3PopoutBtn")
        self.layer3_popout_btn.clicked.connect(self._open_layer3_dialog)
        layer3_toolbar_layout.addWidget(self.layer3_popout_btn)
        layer3_layout.addWidget(self.layer3_toolbar)
        self.layer3_toolbar.hide()

        self.visual_indicators_panel = self._build_visual_indicators_panel(layer3_group)
        layer3_layout.addWidget(self.visual_indicators_panel)
        self.visual_indicators_panel.hide()
        
        # 不使用 ScrollArea，直接使用 Widget（內容不多，可以並排顯示）
        self.layer3_content = QWidget()
        # 改用 QHBoxLayout 來並排顯示 GroupBox
        self.layer3_layout = QHBoxLayout()
        self.layer3_layout.setContentsMargins(0, 0, 0, 0)
        self.layer3_layout.setSpacing(8)  # GroupBox 之間的間距
        self.layer3_content.setLayout(self.layer3_layout)
        
        self.layer3_scroll_area = create_scroll_area(
            self.layer3_content,
            object_name="marketRegimeLayer3ScrollArea",
            horizontal_scroll=True,
        )
        self.layer3_scroll_area.setAccessibleName("市場狀態技術細節水平捲動區")
        self.layer3_scroll_area.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.layer3_scroll_area.setMinimumHeight(220)
        layer3_layout.addWidget(self.layer3_scroll_area)
        layer3_group.setLayout(layer3_layout)
        status_layout.addWidget(layer3_group)

        self.regime_error_diagnostic_group = QGroupBox("技術診斷（收合）")
        self.regime_error_diagnostic_group.setObjectName(
            "marketRegimeErrorDiagnosticGroup"
        )
        self.regime_error_diagnostic_group.setCheckable(True)
        self.regime_error_diagnostic_group.setChecked(False)
        self.regime_error_diagnostic_group.setAccessibleName("市場狀態技術診斷")
        error_diagnostic_layout = QVBoxLayout(self.regime_error_diagnostic_group)
        error_diagnostic_layout.setContentsMargins(8, 6, 8, 6)
        self.regime_error_diagnostic_text = QPlainTextEdit(
            self.regime_error_diagnostic_group
        )
        self.regime_error_diagnostic_text.setObjectName(
            "marketRegimeErrorDiagnosticText"
        )
        self.regime_error_diagnostic_text.setAccessibleName("市場狀態原始技術診斷")
        self.regime_error_diagnostic_text.setReadOnly(True)
        self.regime_error_diagnostic_text.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self.regime_error_diagnostic_text.setMinimumHeight(64)
        self.regime_error_diagnostic_text.setMaximumHeight(180)
        error_diagnostic_layout.addWidget(self.regime_error_diagnostic_text)
        self.regime_error_diagnostic_group.toggled.connect(
            self._on_regime_error_diagnostic_toggled
        )
        status_layout.addWidget(self.regime_error_diagnostic_group)
        self.regime_error_diagnostic_group.hide()
        self.regime_error_diagnostic_text.hide()

        self.shared_research_summary_label = QLabel(
            "研究母體摘要與上方大盤指數判斷分開；尚未讀取共用快照。"
        )
        self.shared_research_summary_label.setWordWrap(True)
        self.shared_research_summary_label.setStyleSheet(
            f"color: {COLOR_TEXT_SECONDARY}; border-top: 1px solid {COLOR_BORDER}; padding-top: 8px;"
        )
        status_layout.addWidget(self.shared_research_summary_label)

        self.market_risk_label = QLabel(
            "風險與限制：尚未檢測；資料不足不能當成安全訊號。"
        )
        self.market_next_step_label = QLabel(
            "下一步：檢測市場狀態，核對資料日與依據後再查看產業或個股。"
        )
        for label in (self.market_risk_label, self.market_next_step_label):
            label.setWordWrap(True)
            label.setTextFormat(Qt.PlainText)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            label.setStyleSheet(f"color: {COLOR_TEXT_TERTIARY}; font-size: 9pt;")
            status_layout.addWidget(label)
        
        # 保存 layer3_group 的引用，以便控制顯示/隱藏
        self.layer3_group = layer3_group
        self.layer3_scroll_area.hide()
        
        status_group.setLayout(status_layout)
        self._status_group = status_group
        splitter.addWidget(status_group)
        
        # 下半部分：策略建議（深色主題，移除白底）
        strategy_group = QGroupBox("策略建議")
        strategy_group.setStyleSheet(f"""
            QGroupBox {{
                background-color: {COLOR_BG_DARK};
                border: 1px solid {COLOR_BORDER};
                border-radius: {MIDNIGHT_ANALYST.radius_panel}px;
                margin-top: 12px;
                padding: 14px 10px 10px 10px;
            }}
            QGroupBox::title {{
                background-color: {COLOR_BG_DARK};
                color: {COLOR_TEXT_TITLE};
                subcontrol-origin: margin;
                left: 15px;
                padding: 2px 8px;
                border: 1px solid {MIDNIGHT_ANALYST.border_subtle};
                border-radius: {MIDNIGHT_ANALYST.radius_badge}px;
            }}
        """)
        strategy_layout = QVBoxLayout()
        strategy_layout.setContentsMargins(16, 12, 16, 14)  # 縮小 top margin，減少留白
        strategy_layout.setSpacing(12)
        self.strategy_text = QTextEdit()
        self.strategy_text.setReadOnly(True)
        self.strategy_text.setMinimumHeight(180)
        self.strategy_text.setPlaceholderText("根據市場狀態自動顯示策略建議")
        # 深色主題樣式：深色背景，淺色文字
        strategy_font = QFont()
        strategy_font.setPointSize(10)
        self.strategy_text.setFont(strategy_font)
        self.strategy_text.setStyleSheet(f"""
            QTextEdit {{
                background-color: {COLOR_BG_DARK};
                color: {COLOR_TEXT_SECONDARY};
                border: 1px solid {COLOR_BORDER};
                border-radius: 3px;
                padding: 10px;
                line-height: 1.6;
            }}
        """)
        strategy_layout.addWidget(self.strategy_text)
        strategy_group.setLayout(strategy_layout)
        self._strategy_group = strategy_group
        splitter.addWidget(strategy_group)
        
        # 設置分割器比例為 50/50
        splitter.setSizes([1, 1])  # 使用相對比例，會自動適應視窗大小
        
        main_layout.addWidget(splitter, 1)  # 設置 stretch factor 為 1，讓分割器可以隨視窗縮放
        self.page_scroll_area = create_scroll_area(
            page_content, object_name="marketRegimePageScrollArea"
        )
        page_layout.addWidget(self.page_scroll_area)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._sync_layer1_2_layout()

    def _sync_layer1_2_layout(self) -> None:
        """窄版先呈現市場結論，再以完整寬度顯示來源條件。"""
        layout = getattr(self, "layer1_2_layout", None)
        container = getattr(self, "layer1_2_container", None)
        if layout is None or container is None:
            return

        stacked = self.width() < self.LAYER1_2_STACK_BREAKPOINT
        direction = (
            QBoxLayout.Direction.TopToBottom
            if stacked
            else QBoxLayout.Direction.LeftToRight
        )
        spacing = 14 if stacked else 25
        first_stretch, second_stretch = (1, 1) if stacked else (3, 2)
        if not (
            layout.direction() == direction
            and layout.spacing() == spacing
            and layout.stretch(0) == first_stretch
            and layout.stretch(1) == second_stretch
        ):
            layout.setDirection(direction)
            layout.setSpacing(spacing)
            layout.setStretch(0, first_stretch)
            layout.setStretch(1, second_stretch)
            layout.invalidate()
            container.updateGeometry()

        grid = getattr(self, "_regime_metrics_grid", None)
        cells = getattr(self, "_regime_metric_cells", ())
        if grid is not None and cells:
            cols = 2 if self.width() < 760 else 4
            if getattr(self, "_regime_metrics_cols", None) != cols:
                self._regime_metrics_cols = cols
                for i, cell_widget in enumerate(cells):
                    grid.removeWidget(cell_widget)
                    grid.addWidget(cell_widget, i // cols, i % cols)
                for c in range(4):
                    grid.setColumnStretch(c, 1 if c < cols else 0)
                if hasattr(self, "regime_metrics_strip"):
                    self.regime_metrics_strip.setFixedHeight(128 if cols == 2 else 60)
                    self.regime_metrics_strip.updateGeometry()

    def set_shared_research_source(self, source_view: object | None) -> None:
        self.shared_research_consumer.set_source(source_view)

    def begin_shutdown(self) -> bool:
        return self.shared_research_consumer.begin_shutdown()

    def _on_shared_research_source_changed(self, snapshot: object) -> None:
        if snapshot is None:
            self.shared_research_summary_label.setText(
                "研究母體摘要不可用；上方大盤指數判斷仍使用原本來源。"
            )
            self.shared_research_summary_label.setToolTip("")
            return
        self.shared_research_summary_label.setText(
            "共用研究母體讀取中；上方大盤指數判斷維持原本來源。"
        )
        self.shared_research_consumer.request()

    def _on_shared_research_result(self, read: SharedMarketResearchRead) -> None:
        summary, audit = shared_market_research_summary(read)
        self.shared_research_summary_label.setText(
            "研究母體摘要（與大盤指數判斷分開）\n" + summary
        )
        self.shared_research_summary_label.setToolTip(audit)

    def _on_shared_research_failure(self, message: str) -> None:
        self.shared_research_summary_label.setText(
            "研究母體摘要無法核驗；上方大盤指數判斷仍使用原本來源。"
        )
        self.shared_research_summary_label.setToolTip(str(message))

    def load_data_if_needed(self) -> None:
        """切回大盤頁時，嚴格重驗研究摘要，不重跑指數判斷。"""

        if self.shared_research_consumer.snapshot is None:
            self._on_shared_research_failure(
                "尚無已接受的研究快照；大盤指數判斷仍使用原本來源。"
            )
            return
        self.shared_research_summary_label.setText(
            "共用研究母體重新核驗中；上方大盤指數判斷維持原本來源。"
        )
        self.shared_research_consumer.request()
    
    def _detect_regime(self):
        """保留同步檢測入口，供既有直接呼叫者與測試使用。"""
        try:
            regime_result, strategy_config = _load_regime_detection(self.regime_service)
            self._render_regime_detection(regime_result, strategy_config)
        except Exception as e:
            self._show_regime_error(str(e))

    def _start_regime_detection(self) -> None:
        """以受管 worker 執行檢測，並讓按鈕保持單一進行中工作。"""
        if self._regime_worker is not None or self._is_shutting_down():
            return

        self._regime_request_id += 1
        request_id = self._regime_request_id
        self._clear_regime_result_for_loading()
        self.detect_btn.setEnabled(False)
        self.detect_btn.setText("正在檢測…")
        self.regime_loading_label.setText("檢測中：正在讀取市場資料…")
        self.regime_loading_label.setAccessibleDescription("市場狀態檢測進行中。")

        worker = TaskWorker(_load_regime_detection, self.regime_service)
        worker.finished.connect(
            lambda result, item=worker, rid=request_id: self._on_regime_detection_finished(
                item, rid, result
            )
        )
        worker.error.connect(
            lambda message, item=worker, rid=request_id: self._on_regime_detection_error(
                item, rid, message
            )
        )
        worker.cancelled.connect(
            lambda item=worker, rid=request_id: self._on_regime_detection_cancelled(
                item, rid
            )
        )
        worker.native_thread_finished.connect(
            lambda item=worker: self._release_regime_worker(item)
        )
        worker.native_thread_finished.connect(worker.deleteLater)
        self._regime_worker = worker
        try:
            worker.start()
        except Exception as exc:
            self._show_regime_error(str(exc))
            self._release_regime_worker(worker)
            worker.deleteLater()

    def _clear_regime_result_for_loading(self) -> None:
        """移除上次結果，避免檢測期間被誤認為目前資料。"""
        self.effectiveDateChanged.emit("")
        self._clear_regime_error_diagnostic()
        self.layer3_group.setChecked(False)
        self.layer3_group.hide()
        self.layer1_status.setText("檢測中…")
        self.layer1_status.setStyleSheet(
            f"color: {COLOR_TAG_DEFAULT}; padding: 5px 0;"
        )
        self.layer1_confidence.clear()
        self.layer1_description.setText("正在讀取市場資料並檢測。")
        self._update_regime_metrics_strip(None, state_text="檢測中…")
        self._clear_layer2_conditions("檢測中；上一輪來源條件已清除。")
        self._clear_layer3()
        self.strategy_text.clear()
        self.market_risk_label.setText(
            "風險與限制：檢測進行中，完成前請勿使用上一輪分類判讀。"
        )
        self.market_next_step_label.setText("下一步：等待市場資料與規則檢測完成。")

    def _update_regime_metrics_strip(
        self,
        regime_result: RegimeResultDTO | None,
        *,
        state_text: str = "待檢測",
    ) -> None:
        labels = getattr(self, "_regime_metric_labels", None)
        if not labels:
            return
        if regime_result is None:
            for lbl in labels.values():
                lbl.setText(state_text)
            return
        details = regime_result.details if isinstance(regime_result.details, dict) else {}
        date_str = source_data_date_text(details.get("date"))
        labels["date"].setText(date_str)

        def _fmt_num(val: Any) -> str:
            if val is None or isinstance(val, bool):
                return "未知"
            try:
                f = float(val)
            except (TypeError, ValueError):
                return "未知"
            return f"{f:,.2f}" if math.isfinite(f) else "未知"

        close_val = _fmt_num(details.get("close"))
        labels["close"].setText(close_val)
        ma20_val = _fmt_num(details.get("ma20"))
        ma60_val = _fmt_num(details.get("ma60"))
        labels["ma"].setText(f"{ma20_val}／{ma60_val}")
        adx_val = _fmt_num(details.get("adx") if details.get("adx") is not None else details.get("adx_value"))
        rsi_val = _fmt_num(details.get("rsi"))
        labels["adx_rsi"].setText(f"{adx_val}／{rsi_val}")

    def _render_regime_detection(
        self,
        regime_result: RegimeResultDTO,
        strategy_config: Dict[str, Any] | None,
    ) -> None:
        """只在 UI thread 呈現已完成的服務結果。"""
        self._clear_regime_error_diagnostic()
        self._update_layer1(regime_result)
        self._update_regime_metrics_strip(regime_result)
        self.effectiveDateChanged.emit(source_data_date_text(regime_result.details.get("date")))
        self._update_layer2(regime_result)
        self._update_layer3(regime_result)
        self._update_visual_indicators(regime_result)
        self.layer3_group.show()
        self._update_layer3_visibility()
        self.market_risk_label.setText(
            "風險與限制：規則匹配度不是勝率；此分類只描述原資料的規則狀態，"
            "不代表個股安全、未來方向或交易資格。"
            "來源：sqlite.market_indices（TAIEX）｜品質：依本機已讀觀測列計算，未附獨立 PIT 時鐘。"
        )
        if source_data_date_text(regime_result.details.get("date")) == "未知":
            self.market_risk_label.setText(
                self.market_risk_label.text() + " 資料日未知，請先核對來源。"
            )
        self.market_next_step_label.setText(
            "下一步：核對上方資料日、判斷摘要與視覺化技術指標，再切至產業或個股研究。"
        )

        if strategy_config:
            strategy_html = f"<div style='color: {COLOR_TEXT_SECONDARY}; line-height: 1.6;'>"
            strategy_html += f"<span style='color: {COLOR_TEXT_PRIMARY}; font-weight: bold;'>建議策略配置：</span><br/>"
            technical = strategy_config.get('technical', {})
            if technical.get('momentum', {}).get('enabled'):
                strategy_html += "  • 動量指標：RSI、MACD<br/>"
            if technical.get('trend', {}).get('enabled'):
                strategy_html += "  • 趨勢指標：ADX、移動平均線<br/>"
            patterns = strategy_config.get('patterns', {}).get('selected', [])
            if patterns:
                strategy_html += f"  • 圖形模式：{', '.join(patterns)}<br/>"
            signals = strategy_config.get('signals', {})
            volume_conditions = signals.get('volume_conditions', [])
            if volume_conditions:
                strategy_html += f"  • 成交量條件：{', '.join(volume_conditions)}<br/>"
            strategy_html += "</div>"
            self.strategy_text.setHtml(strategy_html)
        else:
            self.strategy_text.setHtml(
                f"<div style='color: {COLOR_TEXT_SECONDARY};'>無法獲取策略建議</div>"
            )

    def _show_regime_error(self, message: str) -> None:
        """顯示中性失敗摘要，並把原始診斷留在收合的純文字區。"""
        self.effectiveDateChanged.emit("")
        self.layer1_status.setText("檢測失敗")
        self.layer1_status.setStyleSheet(f"color: {COLOR_TAG_DEFAULT}; padding: 5px 0;")
        self.layer1_confidence.setText("")
        self.layer1_description.setStyleSheet(f"color: {COLOR_TEXT_SECONDARY}; padding-top: 5px; line-height: 1.4;")
        self.layer1_description.setTextFormat(Qt.TextFormat.PlainText)
        self.layer1_description.setText("來源或檢測失敗；本次市場分類未知。")
        self._update_regime_metrics_strip(None, state_text="檢測失敗")
        self._clear_layer2_conditions("本次來源或檢測失敗，沒有可用的條件狀態。")
        self.layer3_group.setChecked(False)
        self.layer3_group.hide()
        self._clear_layer3()
        self._set_regime_error_diagnostic(message or "未知錯誤")
        self.strategy_text.setPlainText("")
        self.market_risk_label.setText("風險與限制：本次來源或檢測失敗，不能使用市場分類判讀。")
        self.market_next_step_label.setText("下一步：核對資料來源與更新狀態後重試；不使用預設分類代替缺件。")

    def _set_regime_error_diagnostic(self, message: str) -> None:
        """逐字保留診斷原文；QPlainTextEdit 不解析 HTML 或多行內容。"""
        self.regime_error_diagnostic_group.setChecked(False)
        self.regime_error_diagnostic_text.setPlainText(message)
        self.regime_error_diagnostic_text.hide()
        self.regime_error_diagnostic_group.show()

    def _clear_regime_error_diagnostic(self) -> None:
        """載入或成功時移除前次診斷，避免與新狀態混淆。"""
        self.regime_error_diagnostic_group.setChecked(False)
        self.regime_error_diagnostic_text.clear()
        self.regime_error_diagnostic_text.hide()
        self.regime_error_diagnostic_group.hide()

    def _on_regime_error_diagnostic_toggled(self, checked: bool) -> None:
        self.regime_error_diagnostic_group.setTitle(
            "技術診斷（已展開）" if checked else "技術診斷（收合）"
        )
        self.regime_error_diagnostic_text.setVisible(checked)

    def _on_regime_detection_finished(
        self, worker: TaskWorker, request_id: int, payload: Any
    ) -> None:
        if (
            request_id != self._regime_request_id
            or self._is_shutting_down()
            or self._regime_worker is not worker
        ):
            return
        try:
            regime_result, strategy_config = payload
            self._render_regime_detection(regime_result, strategy_config)
        except Exception as exc:
            self._show_regime_error(str(exc))

    def _on_regime_detection_error(
        self, worker: TaskWorker, request_id: int, message: str
    ) -> None:
        if (
            request_id == self._regime_request_id
            and self._regime_worker is worker
            and not self._is_shutting_down()
        ):
            self._show_regime_error(message or "未知錯誤")

    def _on_regime_detection_cancelled(
        self, worker: TaskWorker, request_id: int
    ) -> None:
        if (
            request_id == self._regime_request_id
            and self._regime_worker is worker
            and not self._is_shutting_down()
        ):
            self._show_regime_error("檢測已取消")

    def _release_regime_worker(self, worker: TaskWorker) -> None:
        if self._regime_worker is not worker:
            return
        self._regime_worker = None
        if not self._is_shutting_down():
            self.detect_btn.setEnabled(True)
            self.detect_btn.setText("檢測市場狀態")
            self.regime_loading_label.clear()
            self.regime_loading_label.setAccessibleDescription("市場狀態檢測已結束。")

    def _is_shutting_down(self) -> bool:
        try:
            if self._regime_view_closing:
                return True
            ancestor = self.parentWidget()
            while ancestor is not None:
                if getattr(ancestor, "_shutdown_close_requested", False):
                    return True
                ancestor = ancestor.parentWidget()
        except RuntimeError:
            return True
        return False

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._regime_view_closing = True
        self._regime_request_id += 1
        self.begin_shutdown()
        super().closeEvent(event)
    
    def _update_layer1(self, regime_result: RegimeResultDTO):
        """更新 Layer 1：市場結論層（禁止技術指標名詞）
        
        顏色語意規則：
        - 市場狀態：使用分類色（Tag Color），僅用於狀態名稱文字
        - 信心度：使用中性色（Neutral Color），不使用情緒色（紅綠黃）
        """
        # 市場狀態（分類色 - 僅用於狀態名稱文字）
        regime = regime_result.regime
        regime_name = regime_result.regime_name_cn
        self.layer1_status.setText(regime_name)
        
        # 根據 regime 類型設置分類色（僅用於狀態名稱）
        if regime == 'Trend':
            status_color = COLOR_TAG_TREND
        elif regime == 'Breakout':
            status_color = COLOR_TAG_BREAKOUT
        elif regime == 'Reversion':
            status_color = COLOR_TAG_REVERSION
        else:
            status_color = COLOR_TAG_DEFAULT
        
        # 分類色僅套用在狀態名稱文字
        self.layer1_status.setStyleSheet(f"color: {status_color}; padding: 5px 0;")
        
        # 信心度（緊貼市場狀態，作為修飾語，視覺上服從市場狀態）
        confidence_pct = regime_result.confidence * 100
        if confidence_pct >= 80:
            # 高信心度：接近白色（但字重降低，不搶市場狀態的焦點）
            conf_color = COLOR_CONF_HIGH
            conf_level = "高"
        elif confidence_pct >= 60:
            # 中信心度：接近白色
            conf_color = COLOR_CONF_MEDIUM
            conf_level = "中"
        else:
            # 低信心度：淺灰
            conf_color = COLOR_CONF_LOW
            conf_level = "低"
        
        # 規則匹配度顯示：緊貼市場狀態，避免被誤讀為未來勝率。
        # 格式：(資料日期：2026-05-12 | 規則匹配度 82% 高)
        date_str = source_data_date_text(regime_result.details.get('date'))
        confidence_text = (
            f"<span style='color: {conf_color};'>"
            f"（資料日期：{date_str} | 規則匹配度 {confidence_pct:.0f}% {conf_level}）</span>"
        )
        self.layer1_confidence.setText(confidence_text)
        
        # 簡短描述（根據 regime 和 confidence 生成，不使用技術指標名詞）
        # 描述文字使用標準文字顏色，不使用分類色或情緒色
        description = self._generate_layer1_description(regime_result)
        self.layer1_description.setText(description)
    
    def _generate_layer1_description(self, regime_result: RegimeResultDTO) -> str:
        """只翻譯來源分類，不推定未來走勢或交易適合度。"""
        return {
            "Trend": "原資料符合趨勢類規則；方向與依據請看右側摘要。",
            "Breakout": "原資料符合突破準備類規則；這不表示突破已發生。",
            "Reversion": "原資料符合均值回歸類規則；這不表示價格必然回歸。",
        }.get(regime_result.regime, "市場分類未知；請核對來源與技術細節。")

    def _update_layer2(self, regime_result: RegimeResultDTO):
        """逐條呈現來源布林狀態（若來源僅提供數值則依實際數值推導）；缺件維持未知。"""
        details = regime_result.details if isinstance(regime_result.details, dict) else {}

        def _finite(key: str) -> float | None:
            val = details.get(key)
            if val is None or isinstance(val, bool) or not isinstance(val, (Real, Decimal)):
                return None
            f = float(val)
            return f if math.isfinite(f) else None

        def _derive_condition(key: str) -> bool | None:
            raw = details.get(key)
            if isinstance(raw, bool):
                return raw
            close_v = _finite("close")
            ma20_v = _finite("ma20")
            ma60_v = _finite("ma60")
            slope_v = _finite("ma20_slope")
            adx_v = _finite("adx") if _finite("adx") is not None else _finite("adx_value")
            pdi_v = _finite("plus_di")
            mdi_v = _finite("minus_di")
            bb_v = _finite("bb_bandwidth")
            rsi_v = _finite("rsi")
            if key == "close_above_ma60" and close_v is not None and ma60_v is not None:
                return close_v > ma60_v
            if key == "ma20_slope_positive" and slope_v is not None:
                return slope_v > 0
            if key == "plus_di_above_minus_di" and pdi_v is not None and mdi_v is not None:
                return pdi_v > mdi_v
            if key == "adx_low" and adx_v is not None:
                return adx_v < 25.0
            if key == "bandwidth_compressed" and bb_v is not None:
                return bb_v < 10.0
            if key == "price_in_range" and close_v is not None and ma20_v is not None:
                if ma60_v is not None:
                    return min(ma20_v, ma60_v) <= close_v <= max(ma20_v, ma60_v)
                return abs(close_v - ma20_v) <= abs(ma20_v) * 0.05
            if key == "rsi_oversold" and rsi_v is not None:
                return rsi_v <= 30.0
            return None

        reversion_third = (
            ("rsi_oversold", "動能符合超賣條件", "動能未符合超賣條件")
            if ("rsi_oversold" in details or _finite("rsi") is not None)
            else ("plus_di_above_minus_di", "+DI 高於 -DI（多方占優）", "+DI 未高於 -DI（空方主導）")
        )
        conditions = {
            "Trend": (
                ("close_above_ma60", "價格在中長期均線之上", "價格未在中長期均線之上"),
                ("ma20_slope_positive", "短期均線上升", "短期均線未上升"),
                ("plus_di_above_minus_di", "+DI 高於 -DI", "+DI 未高於 -DI"),
            ),
            "Breakout": (
                ("bandwidth_compressed", "波動率壓縮", "波動率未壓縮"),
                ("price_in_range", "價格在區間內", "價格未在區間內"),
                ("adx_low", "趨勢強度較低", "趨勢強度未符合低值條件"),
            ),
            "Reversion": (
                ("price_in_range", "價格在均線區間內", "價格未在均線區間內"),
                ("adx_low", "趨勢強度較低", "趨勢強度未符合低值條件"),
                reversion_third,
            ),
        }.get(regime_result.regime, ())
        self._clear_layer2_conditions(
            "判斷依據不足，請核對技術細節與來源。" if not conditions else ""
        )
        lines = []
        status_names = {True: "符合", False: "未符合"}
        for index, (key, positive, negative) in enumerate(conditions[:3]):
            value = _derive_condition(key)
            if value is True:
                text = positive
                status = status_names[True]
                badge_fg, badge_border = "#34d399", "#059669"
            elif value is False:
                text = negative
                status = status_names[False]
                badge_fg, badge_border = MIDNIGHT_ANALYST.status_warning, "#92400e"
            else:
                text = positive + "：未知（來源未提供）"
                status = "未知"
                badge_fg, badge_border = MIDNIGHT_ANALYST.text_muted, MIDNIGHT_ANALYST.border
            lines.append("• " + escape(text))
            row, status_label, condition_label = self.layer2_condition_rows[index]
            row.setProperty("condition_key", key)
            status_label.setObjectName(f"marketRegimeConditionStatus_{key}")
            status_label.setText(status)
            status_label.setStyleSheet(
                f"color: {badge_fg}; font-weight: 700; "
                f"background-color: {MIDNIGHT_ANALYST.surface_1}; "
                f"border: 1px solid {badge_border}; "
                f"border-radius: {MIDNIGHT_ANALYST.radius_badge}px; padding: 2px 4px;"
            )
            status_label.setAccessibleName(f"{text}狀態")
            status_label.setAccessibleDescription(f"來源條件狀態：{status}")
            condition_label.setObjectName(f"marketRegimeConditionText_{key}")
            condition_label.setText(text)
            condition_label.setAccessibleName("來源條件")
            condition_label.setAccessibleDescription(text)
            row.setAccessibleName(f"來源條件：{text}")
            row.setAccessibleDescription(f"狀態：{status}；條件：{text}")
            row.show()
        if conditions:
            self.layer2_empty_label.hide()
        summary = (
            "<div style='line-height: 1.6;'>"
            + "<br/>".join(lines or ["• 判斷依據不足，請核對技術細節與來源"])
            + "</div>"
        )
        self.layer2_label.setText(summary)
        self.layer2_label.setAccessibleDescription(
            "；".join(
                f"狀態：{status_label.text()}；條件：{condition_label.text()}"
                for _row, status_label, condition_label in self.layer2_condition_rows
                if status_label.text()
            ) or self.layer2_empty_label.text()
        )

    def _clear_layer2_conditions(self, message: str) -> None:
        """刷新或失敗時隱藏舊條件，並呈現目前的空態。"""
        for index, (row, status_label, condition_label) in enumerate(self.layer2_condition_rows):
            row.hide()
            row.setAccessibleName("")
            row.setAccessibleDescription("")
            row.setProperty("condition_key", "")
            status_label.clear()
            status_label.setAccessibleName("")
            status_label.setAccessibleDescription("")
            status_label.setObjectName(f"marketRegimeConditionStatus_{index}")
            condition_label.clear()
            condition_label.setAccessibleName("")
            condition_label.setAccessibleDescription("")
            condition_label.setObjectName(f"marketRegimeConditionText_{index}")
        self.layer2_empty_label.setText(message)
        self.layer2_empty_label.setAccessibleDescription(message)
        self.layer2_empty_label.setVisible(bool(message))
        self.layer2_label.setText("")
        self.layer2_label.setAccessibleDescription(message)

    def _build_visual_indicators_panel(self, parent: QWidget) -> QWidget:
        """建立常駐展開的技術指標視覺化儀表（均線位階、ADX 強度、+DI/-DI 對比、斜率與帶寬）。"""
        panel = QWidget(parent)
        panel.setObjectName("marketRegimeVisualGaugesPanel")
        grid = QGridLayout(panel)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)

        card_style = (
            f"QFrame#marketRegimeGaugeCard {{ background-color: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )

        # 1. 均線位階尺（全寬）
        ma_card = QFrame(panel)
        ma_card.setObjectName("marketRegimeGaugeCard")
        ma_card.setStyleSheet(card_style)
        ma_lay = QVBoxLayout(ma_card)
        ma_lay.setContentsMargins(8, 5, 8, 5)
        ma_lay.setSpacing(2)
        ma_top = QHBoxLayout()
        ma_title = QLabel("1. 均線位階（收盤 vs MA20/60）", ma_card)
        ma_title.setStyleSheet(f"font-size: 10.5px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none;")
        self._viz_ma_status = QLabel("—", ma_card)
        self._viz_ma_status.setStyleSheet(f"font-size: 10.5px; color: {COLOR_TEXT_SECONDARY}; border: none;")
        ma_top.addWidget(ma_title)
        ma_top.addStretch()
        ma_top.addWidget(self._viz_ma_status)
        ma_lay.addLayout(ma_top)
        self._viz_ma_gauge = _MAPositionGaugeWidget(ma_card)
        ma_lay.addWidget(self._viz_ma_gauge)
        self._viz_ma_hint = QLabel("", ma_card)
        self._viz_ma_hint.setWordWrap(True)
        self._viz_ma_hint.setStyleSheet(f"font-size: 9.5px; color: {COLOR_TEXT_TERTIARY}; border: none;")
        ma_lay.addWidget(self._viz_ma_hint)
        grid.addWidget(ma_card, 0, 0, 1, 2)

        # 2. 趨勢強度 (ADX)（左半）
        adx_card = QFrame(panel)
        adx_card.setObjectName("marketRegimeGaugeCard")
        adx_card.setStyleSheet(card_style)
        adx_lay = QVBoxLayout(adx_card)
        adx_lay.setContentsMargins(8, 5, 8, 5)
        adx_lay.setSpacing(3)
        adx_top = QHBoxLayout()
        adx_title = QLabel("2. 趨勢強度 ADX", adx_card)
        adx_title.setStyleSheet(f"font-size: 10.5px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none;")
        self._viz_adx_val = QLabel("—", adx_card)
        self._viz_adx_val.setStyleSheet(f"font-size: 10.5px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none;")
        adx_top.addWidget(adx_title)
        adx_top.addStretch()
        adx_top.addWidget(self._viz_adx_val)
        adx_lay.addLayout(adx_top)
        adx_track = QFrame(adx_card)
        adx_track.setFixedHeight(8)
        adx_track.setStyleSheet(
            f"background-color: {MIDNIGHT_ANALYST.surface_1}; border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 4px;"
        )
        adx_track_lay = QHBoxLayout(adx_track)
        adx_track_lay.setContentsMargins(0, 0, 0, 0)
        adx_track_lay.setSpacing(0)
        self._viz_adx_fill = QFrame(adx_track)
        self._viz_adx_fill.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.accent}; border-radius: 3px; border: none;")
        self._viz_adx_rest = QWidget(adx_track)
        adx_track_lay.addWidget(self._viz_adx_fill, 0)
        adx_track_lay.addWidget(self._viz_adx_rest, 100)
        self._viz_adx_track_lay = adx_track_lay
        adx_lay.addWidget(adx_track)
        adx_scale = QLabel("0 盤整 ｜ 20 門檻 ｜ 25+ 強趨勢", adx_card)
        adx_scale.setStyleSheet(f"font-size: 9.5px; color: {COLOR_TEXT_TERTIARY}; border: none;")
        adx_lay.addWidget(adx_scale)
        grid.addWidget(adx_card, 1, 0)

        # 3. 多空力道對比 (+DI vs -DI)（右半）
        di_card = QFrame(panel)
        di_card.setObjectName("marketRegimeGaugeCard")
        di_card.setStyleSheet(card_style)
        di_lay = QVBoxLayout(di_card)
        di_lay.setContentsMargins(8, 5, 8, 5)
        di_lay.setSpacing(3)
        di_top = QHBoxLayout()
        di_title = QLabel("3. 多空對比 +DI/-DI", di_card)
        di_title.setStyleSheet(f"font-size: 10.5px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none;")
        self._viz_di_summary = QLabel("—", di_card)
        self._viz_di_summary.setStyleSheet(f"font-size: 10.5px; color: {COLOR_TEXT_SECONDARY}; border: none;")
        di_top.addWidget(di_title)
        di_top.addStretch()
        di_top.addWidget(self._viz_di_summary)
        di_lay.addLayout(di_top)
        di_track = QFrame(di_card)
        di_track.setFixedHeight(8)
        di_track.setStyleSheet(
            f"background-color: {MIDNIGHT_ANALYST.surface_1}; border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 4px;"
        )
        di_track_lay = QHBoxLayout(di_track)
        di_track_lay.setContentsMargins(0, 0, 0, 0)
        di_track_lay.setSpacing(0)
        self._viz_plus_bar = QFrame(di_track)
        self._viz_plus_bar.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.market_up}; border: none; border-top-left-radius: 3px; border-bottom-left-radius: 3px;")
        self._viz_minus_bar = QFrame(di_track)
        self._viz_minus_bar.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.market_down}; border: none; border-top-right-radius: 3px; border-bottom-right-radius: 3px;")
        di_track_lay.addWidget(self._viz_plus_bar, 50)
        di_track_lay.addWidget(self._viz_minus_bar, 50)
        self._viz_di_track_lay = di_track_lay
        di_lay.addWidget(di_track)
        di_lbl_row = QHBoxLayout()
        self._viz_plus_lbl = QLabel("+DI —", di_card)
        self._viz_plus_lbl.setStyleSheet(f"font-size: 9.5px; color: {MIDNIGHT_ANALYST.market_up}; border: none;")
        self._viz_minus_lbl = QLabel("-DI —", di_card)
        self._viz_minus_lbl.setStyleSheet(f"font-size: 9.5px; color: {MIDNIGHT_ANALYST.market_down}; border: none;")
        di_lbl_row.addWidget(self._viz_plus_lbl)
        di_lbl_row.addStretch()
        di_lbl_row.addWidget(self._viz_minus_lbl)
        di_lay.addLayout(di_lbl_row)
        grid.addWidget(di_card, 1, 1)

        # 4. 月線斜率 & 布林帶寬（全寬雙欄）
        sb_card = QFrame(panel)
        sb_card.setObjectName("marketRegimeGaugeCard")
        sb_card.setStyleSheet(card_style)
        sb_lay = QGridLayout(sb_card)
        sb_lay.setContentsMargins(8, 5, 8, 5)
        sb_lay.setHorizontalSpacing(10)
        sb_lay.setVerticalSpacing(1)
        s_title = QLabel("4. 月線斜率（MA20）", sb_card)
        s_title.setStyleSheet(f"font-size: 10px; color: {COLOR_TEXT_TERTIARY}; border: none;")
        b_title = QLabel("5. 布林帶寬（波動）", sb_card)
        b_title.setStyleSheet(f"font-size: 10px; color: {COLOR_TEXT_TERTIARY}; border: none;")
        self._viz_slope_val = QLabel("—", sb_card)
        self._viz_slope_val.setStyleSheet(f"font-size: 12px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none;")
        self._viz_bb_val = QLabel("—", sb_card)
        self._viz_bb_val.setStyleSheet(f"font-size: 12px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none;")
        self._viz_slope_hint = QLabel("—", sb_card)
        self._viz_slope_hint.setStyleSheet(f"font-size: 9.5px; color: {COLOR_TEXT_SECONDARY}; border: none;")
        self._viz_bb_hint = QLabel("—", sb_card)
        self._viz_bb_hint.setStyleSheet(f"font-size: 9.5px; color: {COLOR_TEXT_SECONDARY}; border: none;")
        sb_lay.addWidget(s_title, 0, 0)
        sb_lay.addWidget(b_title, 0, 1)
        sb_lay.addWidget(self._viz_slope_val, 1, 0)
        sb_lay.addWidget(self._viz_bb_val, 1, 1)
        sb_lay.addWidget(self._viz_slope_hint, 2, 0)
        sb_lay.addWidget(self._viz_bb_hint, 2, 1)
        sb_lay.setColumnStretch(0, 1)
        sb_lay.setColumnStretch(1, 1)
        grid.addWidget(sb_card, 2, 0, 1, 2)

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        return panel

    def _update_visual_indicators(self, regime_result: RegimeResultDTO) -> None:
        details = regime_result.details if isinstance(regime_result.details, dict) else {}

        def _f(key: str) -> float | None:
            val = details.get(key)
            if val is None or isinstance(val, bool) or not isinstance(val, (Real, Decimal)):
                return None
            out = float(val)
            return out if math.isfinite(out) else None

        close_v = _f("close")
        ma20_v = _f("ma20")
        ma60_v = _f("ma60")
        self._viz_ma_gauge.set_values(close=close_v, ma20=ma20_v, ma60=ma60_v)
        if close_v is not None and ma20_v is not None and ma60_v is not None:
            if close_v > ma20_v and close_v > ma60_v:
                self._viz_ma_status.setText("收盤位於月/季線上方")
            elif close_v < ma20_v and close_v < ma60_v:
                self._viz_ma_status.setText("收盤位於月/季線下方")
            else:
                self._viz_ma_status.setText("收盤介於月/季線之間")
            self._viz_ma_hint.setText(
                f"藍點 收盤 {close_v:,.0f}｜黃線 MA20 {ma20_v:,.0f}｜紫線 MA60 {ma60_v:,.0f}"
            )
        else:
            self._viz_ma_status.setText("均線資料不足")
            self._viz_ma_hint.setText("來源未提供完整收盤與 MA20/MA60。")

        adx_v = _f("adx") if _f("adx") is not None else _f("adx_value")
        if adx_v is not None:
            desc = "強趨勢" if adx_v >= 25 else "溫和趨勢" if adx_v >= 20 else "盤整低強度"
            self._viz_adx_val.setText(f"{adx_v:.1f}（{desc}）")
            fill_pct = max(2, min(100, int(round((adx_v / 60.0) * 100))))
            self._viz_adx_track_lay.setStretch(0, fill_pct)
            self._viz_adx_track_lay.setStretch(1, 100 - fill_pct)
        else:
            self._viz_adx_val.setText("未知")
            self._viz_adx_track_lay.setStretch(0, 0)
            self._viz_adx_track_lay.setStretch(1, 100)

        pdi_v = _f("plus_di")
        mdi_v = _f("minus_di")
        if pdi_v is not None and mdi_v is not None and (pdi_v + mdi_v) > 0:
            total = pdi_v + mdi_v
            p_pct = max(5, min(95, int(round((pdi_v / total) * 100))))
            self._viz_di_track_lay.setStretch(0, p_pct)
            self._viz_di_track_lay.setStretch(1, 100 - p_pct)
            self._viz_plus_lbl.setText(f"多方 +DI {pdi_v:.1f}")
            self._viz_minus_lbl.setText(f"空方 -DI {mdi_v:.1f}")
            self._viz_di_summary.setText("多方力道占優" if pdi_v >= mdi_v else "空方力道占優")
        else:
            self._viz_di_track_lay.setStretch(0, 50)
            self._viz_di_track_lay.setStretch(1, 50)
            self._viz_plus_lbl.setText("多方 +DI 未知")
            self._viz_minus_lbl.setText("空方 -DI 未知")
            self._viz_di_summary.setText("未知")

        slope_v = _f("ma20_slope")
        if slope_v is not None:
            arrow = "↗ " if slope_v > 0 else "↘ " if slope_v < 0 else "→ "
            scol = MIDNIGHT_ANALYST.market_up if slope_v >= 0 else MIDNIGHT_ANALYST.market_down
            self._viz_slope_val.setText(f"{arrow}{slope_v:+.2f}%")
            self._viz_slope_val.setStyleSheet(f"font-size: 13px; font-weight: 700; color: {scol}; border: none;")
            self._viz_slope_hint.setText("月線翻揚向上" if slope_v > 0 else "月線持續下彎" if slope_v < 0 else "月線走平")
        else:
            self._viz_slope_val.setText("未知")
            self._viz_slope_hint.setText("—")

        bb_v = _f("bb_bandwidth")
        if bb_v is not None:
            self._viz_bb_val.setText(f"{bb_v:.2f}%")
            self._viz_bb_hint.setText(
                "波動壓縮（蓄勢中）" if bb_v <= 10 else "波動放大（發散中）" if bb_v >= 20 else "波動正常區間"
            )
        else:
            self._viz_bb_val.setText("未知")
            self._viz_bb_hint.setText("—")

    def _update_layer3(self, regime_result: RegimeResultDTO):
        """更新 Layer 3：技術細節層（所有指標與數值）"""
        # 清除舊內容
        self._clear_layer3()
        self._last_regime_result = regime_result
        
        details = regime_result.details
        
        # 指標名稱映射（統一顯示名稱，避免重複）
        indicator_map = {
            'close': '收盤價',
            'ma20': '20日均線',
            'ma60': '60日均線',
            'ma20_slope': 'MA20斜率',
            'adx': 'ADX',
            'adx_value': 'ADX數值',
            'adx_contribution': 'ADX貢獻度',
            'plus_di': '+DI',
            'minus_di': '-DI',
            'atr': 'ATR',
            'trend_distance': '趨勢距離(ATR標準化)',
            'distance_contribution': '距離貢獻度',
            'structure_score': '結構分',
            'strength_score': '強度分',
            'trend_confidence': '趨勢規則分',
            'bb_bandwidth': '布林帶寬度',
            'rsi': 'RSI',
            'reversion_score': '回歸分數',
            'breakout_score': '突破分數',
        }
        
        # 條件名稱映射
        condition_map = {
            'close_above_ma60': '價格高於60日均線',
            'ma20_slope_positive': 'MA20斜率為正',
            'plus_di_above_minus_di': '+DI高於-DI',
            'bandwidth_compressed': '波動率壓縮',
            'price_in_range': '價格在區間內',
            'adx_low': 'ADX較低',
            'volume_expanding': '成交量放大',
            'rsi_oversold': 'RSI超賣',
            'rsi_overbought': 'RSI超買',
            'price_deviation': '價格偏離',
        }
        
        # GroupBox 通用樣式（深色主題）
        groupbox_style = f"""
            QGroupBox {{
                background-color: {COLOR_BG_DARK};
                border: 1px solid {COLOR_BORDER};
                border-radius: {MIDNIGHT_ANALYST.radius_panel}px;
                margin-top: 10px;
                padding: 12px 8px 8px 8px;
            }}
            QGroupBox::title {{
                background-color: {COLOR_BG_DARK};
                color: {COLOR_TEXT_TITLE};
                subcontrol-origin: margin;
                left: 8px;
                padding: 2px 7px;
                border: 1px solid {MIDNIGHT_ANALYST.border_subtle};
                border-radius: {MIDNIGHT_ANALYST.radius_badge}px;
            }}
        """

        def make_detail_label(text: str, tooltip: Optional[str] = None) -> QLabel:
            label = QLabel(text)
            label.setWordWrap(True)
            label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
            if tooltip:
                label.setToolTip(tooltip)
            label.setStyleSheet(f"color: {COLOR_TEXT_SECONDARY};")
            return label

        def detail_value(key: str, value: Any) -> tuple[str, str | None]:
            """沿用來源數值格式，只補已確認的展示單位。"""
            unit = {
                "ma20_slope": "%",
                "bb_bandwidth": "%",
                "close": "點",
                "ma20": "點",
                "ma60": "點",
                "atr": "點",
            }.get(key)
            if value is None:
                return "未知", None
            if unit is not None and (
                isinstance(value, bool) or not isinstance(value, (Real, Decimal))
            ):
                return "未知", None
            if isinstance(value, (Real, Decimal)) and not isinstance(value, bool):
                try:
                    if not math.isfinite(float(value)):
                        return "未知", None
                except (OverflowError, TypeError, ValueError):
                    return "未知", None
            formatted = self._format_value(value)
            if unit is None:
                return formatted, None
            return f"{formatted} {unit}", f"來源原值：{value!r}（{unit}）"
        
        # 分類顯示（並排顯示，使用 stretch factor 讓寬度平均分配）
        # 1. 價格與均線
        price_group = QGroupBox("價格與均線")
        price_group.setStyleSheet(groupbox_style)
        price_group.setMinimumWidth(185)  # 設置最小寬度避免單位換行
        price_layout = QVBoxLayout()
        price_layout.setContentsMargins(8, 6, 8, 6)
        price_layout.setSpacing(4)
        for key in ['close', 'ma20', 'ma60', 'ma20_slope']:
            if key in details:
                value_text, value_tooltip = detail_value(key, details[key])
                price_layout.addWidget(
                    make_detail_label(
                        f"{indicator_map.get(key, key)}: {value_text}", value_tooltip
                    )
                )
        price_group.setLayout(price_layout)
        self.layer3_layout.addWidget(price_group, 1)  # stretch factor = 1
        
        # 2. 趨勢指標
        trend_group = QGroupBox("趨勢指標")
        trend_group.setStyleSheet(groupbox_style)
        trend_group.setMinimumWidth(175)
        trend_help = "ADX 衡量趨勢強度，不代表方向；+DI 高於 -DI 表示上行力量較強，反之偏弱。單一指標不可作為買賣訊號。"
        trend_group.setToolTip(trend_help)
        trend_layout = QVBoxLayout()
        trend_layout.setContentsMargins(8, 6, 8, 6)
        trend_layout.setSpacing(4)
        for key in ['adx', 'adx_value', 'adx_contribution', 'plus_di', 'minus_di', 'atr']:
            if key in details:
                value_text, value_tooltip = detail_value(key, details[key])
                trend_layout.addWidget(
                    make_detail_label(
                        f"{indicator_map.get(key, key)}: {value_text}",
                        "\n".join(item for item in (trend_help, value_tooltip) if item),
                    )
                )
        trend_group.setLayout(trend_layout)
        self.layer3_layout.addWidget(trend_group, 1)
        
        # 3. 評分與貢獻
        score_group = QGroupBox("評分與貢獻")
        score_group.setStyleSheet(groupbox_style)
        score_group.setMinimumWidth(150)
        score_help = "結構分、強度分與趨勢規則分是 0~1 的規則化分數；1 代表達到目前規則上限，不等於 100% 機率或未來勝率。"
        score_group.setToolTip(score_help)
        score_layout = QVBoxLayout()
        score_layout.setContentsMargins(8, 6, 8, 6)
        score_layout.setSpacing(4)
        for key in ['structure_score', 'strength_score', 'trend_confidence', 
                    'trend_distance', 'distance_contribution', 'reversion_score', 'breakout_score']:
            if key in details:
                value_text, _value_tooltip = detail_value(key, details[key])
                score_layout.addWidget(
                    make_detail_label(
                        f"{indicator_map.get(key, key)}: {value_text}",
                        score_help,
                    )
                )
        score_group.setLayout(score_layout)
        self.layer3_layout.addWidget(score_group, 1)
        
        # 4. 其他指標
        other_group = QGroupBox("其他指標")
        other_group.setStyleSheet(groupbox_style)
        other_group.setMinimumWidth(150)
        other_layout = QVBoxLayout()
        other_layout.setContentsMargins(8, 6, 8, 6)
        other_layout.setSpacing(4)
        has_other_indicators = False
        for key in ['bb_bandwidth', 'rsi']:
            if key in details:
                value_text, value_tooltip = detail_value(key, details[key])
                other_layout.addWidget(
                    make_detail_label(
                        f"{indicator_map.get(key, key)}: {value_text}", value_tooltip
                    )
                )
                has_other_indicators = True
        
        # 如果沒有其他指標，顯示提示訊息
        if not has_other_indicators:
            hint_label = QLabel("此市場狀態下無其他指標")
            hint_label.setStyleSheet(f"color: {COLOR_TEXT_TERTIARY}; font-style: italic;")
            other_layout.addWidget(hint_label)
        
        other_group.setLayout(other_layout)
        self.layer3_layout.addWidget(other_group, 1)
        
        # 5. 判斷條件
        condition_group = QGroupBox("判斷條件")
        condition_group.setStyleSheet(groupbox_style)
        condition_group.setMinimumWidth(180)  # 判斷條件文字較長，設置稍大的最小寬度
        condition_layout = QVBoxLayout()
        condition_layout.setContentsMargins(8, 6, 8, 6)
        condition_layout.setSpacing(4)
        has_conditions = False
        for key, value in details.items():
            if isinstance(value, bool) and key in condition_map:
                status = "✓" if value else "✗"
                status_color = COLOR_CONF_HIGH if value else COLOR_TEXT_TERTIARY
                label = QLabel(f"<span style='color: {status_color};'>{status}</span> {condition_map.get(key, key)}")
                label.setTextFormat(Qt.RichText)
                label.setWordWrap(True)
                label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
                label.setStyleSheet(f"color: {COLOR_TEXT_SECONDARY};")
                condition_layout.addWidget(label)
                has_conditions = True
        
        # 如果沒有判斷條件，顯示提示訊息
        if not has_conditions:
            hint_label = QLabel("此市場狀態下無判斷條件")
            hint_label.setStyleSheet(f"color: {COLOR_TEXT_TERTIARY}; font-style: italic;")
            condition_layout.addWidget(hint_label)
        
        condition_group.setLayout(condition_layout)
        self.layer3_layout.addWidget(condition_group, 1)
        
        # 6. 原始資料（未映射的欄位）
        raw_keys = [k for k in details.keys() 
                   if k not in indicator_map and k not in condition_map 
                   and k not in ['error', 'default']]
        if raw_keys:
            raw_group = QGroupBox("原始資料")
            raw_group.setStyleSheet(groupbox_style)
            raw_group.setMinimumWidth(150)
            raw_layout = QVBoxLayout()
            raw_layout.setContentsMargins(8, 6, 8, 6)
            raw_layout.setSpacing(4)
            for key in raw_keys:
                raw_layout.addWidget(make_detail_label(f"{key}: {self._format_value(details[key])}"))
            raw_group.setLayout(raw_layout)
            self.layer3_layout.addWidget(raw_group, 1)
        
        # 添加 stretch，讓 GroupBox 靠左對齊
        self.layer3_layout.addStretch()
    
    def _format_value(self, value: Any) -> str:
        """格式化數值顯示"""
        if isinstance(value, bool):
            return "是" if value else "否"
        elif isinstance(value, float):
            if abs(value) < 0.01:
                return f"{value:.4f}"
            elif abs(value) < 1:
                return f"{value:.3f}"
            else:
                return f"{value:.2f}"
        elif value is None:
            return "N/A"
        else:
            return str(value)
    
    def _clear_layer3(self):
        """清除 Layer 3 的內容"""
        self._last_regime_result = None
        while self.layer3_layout.count():
            item = self.layer3_layout.takeAt(0)
            widget = item.widget() if item is not None else None
            del item
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
    
    def _on_layer3_toggled(self, checked: bool):
        """Layer 3 折疊/展開切換"""
        # 更新標題文字，讓狀態一目了然
        if checked:
            self.layer3_group.setTitle("技術細節（已展開）")
        else:
            self.layer3_group.setTitle("技術細節（收合）")
        self._update_layer3_visibility()
    
    def _update_layer3_visibility(self):
        """更新 Layer 3 的可見性：直接縱向顯示視覺化儀表，隱藏冗餘橫向卡片與工具列。"""
        visible = self._last_regime_result is not None
        self.layer3_scroll_area.hide()
        if hasattr(self, "layer3_toolbar"):
            self.layer3_toolbar.hide()
        if hasattr(self, "visual_indicators_panel"):
            self.visual_indicators_panel.setVisible(visible)
        status_group = getattr(self, "_status_group", None)
        strategy_group = getattr(self, "_strategy_group", None)
        splitter = getattr(self, "_main_splitter", None)
        if status_group is not None and strategy_group is not None and splitter is not None:
            if visible:
                status_min = max(420, status_group.sizeHint().height())
                strategy_min = max(180, strategy_group.minimumSizeHint().height())
                status_group.setMinimumHeight(status_min)
                splitter.setMinimumHeight(status_min + strategy_min + 24)
                splitter.setSizes([status_min, strategy_min])
            else:
                status_group.setMinimumHeight(0)
                splitter.setMinimumHeight(0)
                splitter.setSizes([1, 1])

    def _open_layer3_dialog(self) -> None:
        """以獨立視窗完整格狀顯示所有技術細節分組，免去窄欄水平捲動。"""
        result = self._last_regime_result
        if result is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("大盤市場狀態 — 技術細節完整檢視")
        dialog.resize(860, 560)
        dialog.setStyleSheet(f"background-color: {COLOR_BG_DARK}; color: {COLOR_TEXT_PRIMARY};")
        root = QVBoxLayout(dialog)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        header = QLabel(
            f"狀態分類：{result.regime}｜資料日：{source_data_date_text(result.details.get('date'))}"
            "（規則匹配度與原數值僅供研究對照，非交易建議）"
        )
        header.setWordWrap(True)
        header.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY};")
        root.addWidget(header)

        scroll_host = QWidget(dialog)
        grid = QGridLayout(scroll_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)

        # 直接從 layer3_content 走訪 QGroupBox 子元件，避免 itemAt() 註冊 QWidgetItem wrapper。
        sections: list[QGroupBox] = [
            widget
            for widget in self.layer3_content.findChildren(
                QGroupBox, options=Qt.FindChildOption.FindDirectChildrenOnly
            )
            if self.layer3_layout.indexOf(widget) >= 0
        ]

        for pos, src_group in enumerate(sections):
            card = QGroupBox(src_group.title(), scroll_host)
            card.setStyleSheet(src_group.styleSheet())
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(10, 10, 10, 10)
            card_layout.setSpacing(6)
            for child in src_group.findChildren(QLabel):
                lbl = QLabel(child.text(), card)
                lbl.setTextFormat(child.textFormat())
                lbl.setWordWrap(True)
                lbl.setStyleSheet(child.styleSheet())
                if child.toolTip():
                    lbl.setToolTip(child.toolTip())
                card_layout.addWidget(lbl)
            card_layout.addStretch(1)
            grid.addWidget(card, pos // 3, pos % 3)

        for col in range(3):
            grid.setColumnStretch(col, 1)

        scroll = create_scroll_area(scroll_host, object_name="marketRegimeLayer3DialogScroll")
        root.addWidget(scroll, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, dialog)
        from ui_qt.utils.date_format import localize_button_box
        localize_button_box(buttons)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        root.addWidget(buttons)
        dialog.exec()
        dialog.deleteLater()

