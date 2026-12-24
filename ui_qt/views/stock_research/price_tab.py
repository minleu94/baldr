"""個股研究報告「價格與技術指標」分頁建構器與互動控制項（無 View 反向依賴）。"""

from __future__ import annotations

import calendar
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import hashlib
import json
from typing import Any

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app_module.chart_viewport_state import ChartViewportIdentity, ChartViewportState
from app_module.stock_chart_history_projection import StockChartHistoryProjection
from app_module.stock_research_chart_markers import (
    StockChartMarkerDTO,
    StockChartMarkerIdentityDTO,
)
from app_module.stock_research_chart_payload import (
    StockChartPayloadDTO,
    StockChartTechnicalPointDTO,
    project_stock_chart_payload,
)
from app_module.stock_research_external_chart import stock_external_chart_link
from app_module.stock_research_report_dtos import (
    StockPricePointDTO,
    StockResearchReportDTO,
    StockTechnicalSnapshotDTO,
    technical_history_saved_scope_limitation,
)
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.stock_research.formatters import (
    _aggregate_weekly_price_points,
    _chart_price_display_text,
    _join_or_missing,
    _price_point_source_tooltip,
    _quality_label,
    _slice_points_for_window,
    _stock_chart_metadata_text,
    _stock_chart_metadata_tooltip,
    _technical_metric_text,
)
from ui_qt.views.stock_research.tab_primitives import (
    add_table,
    missing_panel,
    wrapped_label,
)
from ui_qt.widgets.lightweight_stock_chart import LightweightStockChartWidget
from ui_qt.widgets.stock_price_chart import (
    StockPriceChartWidget,
    _chart_exact_decimal_text,
    _chart_integer_text,
    _chart_moving_average_text,
)
from ui_qt.widgets.stock_research_tab_cards import TechnicalDiagnosticsPanel
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel


def chart_viewport_identity(
    report: StockResearchReportDTO,
    payload: StockChartPayloadDTO,
    *,
    extension_identity: str = "",
) -> ChartViewportIdentity:
    """使用核驗後來源與完整列版本；未知身份不得跨載入保留範圍。"""

    source_ids = tuple(sorted({point.source_id for point in payload.price_points}))
    source_id = "|".join(source_ids) if source_ids and all(source_ids) else "unknown"
    version = "unknown"
    if extension_identity:
        version = extension_identity
    elif report.saved_technical_chart_json:
        version = str(json.loads(report.saved_technical_chart_json)["content_sha256"])
    elif payload.price_points and payload.price_hash_status == "verified":
        hashes = tuple(point.source_snapshot_hash for point in payload.price_points)
        technical_hashes = tuple(
            point.source_row_hash for line in payload.technical_lines for point in line.points
        )
        if all(hashes) and all(technical_hashes):
            version = hashlib.sha256(
                json.dumps((hashes, technical_hashes), separators=(",", ":")).encode()
            ).hexdigest()
    return ChartViewportIdentity(
        payload.stock_code,
        source_id,
        version,
        payload.cutoff_date,
        tuple((key, value) for key, value in payload.source_context if value.strip()),
    )


def add_chart_viewport_controls(
    layout: QVBoxLayout,
    chart: StockPriceChartWidget,
    payload: StockChartPayloadDTO,
    *,
    viewport: ChartViewportState,
    is_current: Callable[[], bool],
    is_closing: Callable[[], bool],
    on_chart_invalidated: Callable[[], None],
) -> None:
    """按鈕只切原 DTO；下方完整日期範圍表不跟著縮放。"""

    row = QHBoxLayout()
    controls: dict[str, QPushButton] = {}
    label = QLabel()
    label.setObjectName("stockResearchChartViewportRange")
    label.setWordWrap(True)

    def refresh() -> None:
        bounds = viewport.range
        label.setText(
            f"顯示 {bounds.first_date or '—'} ～ {bounds.last_date or '—'}"
            f"（{bounds.count}/{bounds.total} 筆）；下方精確表仍為全量。"
        )
        enabled = is_current() and bounds.count > 0
        controls["ZoomIn"].setEnabled(enabled and bounds.count > 1)
        controls["ZoomOut"].setEnabled(enabled and not bounds.is_full)
        controls["PanOlder"].setEnabled(enabled and bounds.start > 0)
        controls["PanNewer"].setEnabled(enabled and bounds.stop < bounds.total)
        controls["Reset"].setEnabled(enabled and not bounds.is_full)

    def change(action: str) -> None:
        if not is_current() or is_closing():
            return
        if action == "ZoomIn":
            viewport.zoom(1, 2)
        elif action == "ZoomOut":
            viewport.zoom(2)
        elif action == "Reset":
            viewport.reset()
        else:
            step = max(1, viewport.range.count // 4)
            viewport.pan(-step if action == "PanOlder" else step)
        try:
            chart.set_points(viewport.slice_points(payload.price_points))
            chart.set_technical_lines(payload.technical_lines)
            chart.set_markers(payload.verified_markers)
            refresh()
        except (RuntimeError, ValueError) as exc:
            chart.hide()
            on_chart_invalidated()
            for button in controls.values():
                button.setEnabled(False)
            label.setText("圖表目前無法重畫；下方同源精確表仍完整。")
            label.setToolTip(str(exc))

    for action, text in (
        ("ZoomIn", "放大"),
        ("ZoomOut", "縮小"),
        ("PanOlder", "往較早"),
        ("PanNewer", "往較新"),
        ("Reset", "重設全部"),
    ):
        button = QPushButton(text)
        button.setObjectName("stockResearchChart" + action)
        button.setFocusPolicy(Qt.StrongFocus)
        button.setAccessibleName("圖表" + text)
        button.setToolTip("只調整圖表可見日期槽；不查新行情、不改下方完整日期範圍表。")
        button.clicked.connect(lambda checked=False, key=action: change(key))
        controls[action] = button
        row.addWidget(button)
    row.addStretch()
    layout.addLayout(row)
    layout.addWidget(label)
    refresh()


def add_interactive_chart_controls(
    layout: QVBoxLayout,
    chart: LightweightStockChartWidget,
    payload: StockChartPayloadDTO,
    *,
    parent: QWidget,
    is_current: Callable[[], bool],
) -> None:
    """依已載入日期切換區間；滑鼠縮放／平移不需重新讀取資料。"""

    dates = tuple(point.data_date for point in payload.price_points)
    row = QHBoxLayout()
    range_label = QLabel("時間範圍")
    range_label.setToolTip("手動縮放或平移到自訂範圍時，期間按鈕會取消選取。")
    row.addWidget(range_label)
    range_group = QButtonGroup(parent)
    range_group.setExclusive(True)
    button_ranges: dict[QPushButton, tuple[str, str]] = {}

    def visible_dates_for(months: int | None) -> tuple[str, str] | None:
        if not dates:
            return None
        end = date.fromisoformat(dates[-1])
        if months is None:
            return dates[0], dates[-1]
        ordinal = max(12, end.year * 12 + end.month - 1 - months)
        year, month_index = divmod(ordinal, 12)
        month = month_index + 1
        day = min(end.day, calendar.monthrange(year, month)[1])
        threshold = date(year, month, day).isoformat()
        first = next((item for item in dates if item >= threshold), dates[0])
        return first, dates[-1]

    def show_months(months: int | None) -> None:
        visible = visible_dates_for(months)
        if not is_current() or visible is None:
            return
        chart.set_visible_dates(*visible)

    def sync_range_buttons(first_date: str, last_date: str) -> None:
        if not is_current():
            return
        matching = next(
            (
                button
                for button, date_range in button_ranges.items()
                if date_range == (first_date, last_date)
            ),
            None,
        )
        if matching is not None:
            matching.setChecked(True)
            return
        range_group.setExclusive(False)
        for button in range_group.buttons():
            button.setChecked(False)
        range_group.setExclusive(True)

    for label, months in (
        ("1 個月", 1),
        ("3 個月", 3),
        ("6 個月", 6),
        ("1 年", 12),
        ("5 年", 60),
        ("全部歷史", None),
    ):
        button = QPushButton(label)
        button.setObjectName(f"stockResearchInteractiveRange{months or 'All'}")
        button.setAccessibleName(
            "顯示本機資料庫可讀取的全部歷史圖表" if months is None else f"顯示最近{label}圖表"
        )
        button.setCheckable(True)
        visible = visible_dates_for(months)
        if visible is not None:
            button_ranges[button] = visible
        range_group.addButton(button)
        button.clicked.connect(lambda checked=False, value=months: show_months(value))
        row.addWidget(button)
    row.addStretch(1)
    layout.addLayout(row)
    chart.visibleDateRangeChanged.connect(sync_range_buttons)
    chart.chartReady.connect(lambda: show_months(6))


def open_interactive_chart_window(
    parent: QWidget,
    report: StockResearchReportDTO,
    payload: StockChartPayloadDTO,
    original_chart: StockPriceChartWidget | LightweightStockChartWidget,
    indicator_points: Sequence[StockPricePointDTO],
    *,
    extended: bool,
    is_current: Callable[[], bool],
    on_sync_date: Callable[[StockPriceChartWidget | LightweightStockChartWidget, str], None],
    reference_gap_dates: Sequence[str] = (),
    comparison_notice: str = "",
) -> None:
    """放大開啟當下已核對的圖表，保持與原來源及時間隔離。"""

    if not is_current():
        return
    dialog = QDialog(parent)
    dialog.setObjectName("stockResearchExpandedChartWindow")
    dialog.setWindowTitle(f"{report.stock_code} {report.stock_name}｜價格與技術")
    layout = QVBoxLayout(dialog)
    heading = QLabel(f"{report.stock_code} {report.stock_name}｜圖表截止日 {payload.cutoff_date}")
    heading.setWordWrap(True)
    layout.addWidget(heading)
    if extended:
        detail = "目前本機 SQLite 較長歷史，已核對報告重疊資料；來源品質與可得時間未知，非歷史 PIT。"
    else:
        detail = "使用開啟當下的報告價格資料；保存版本不借用目前行情。"
    notice = QLabel(detail + " 此視窗固定開啟時的資料，不會自動更新。\n" + comparison_notice)
    notice.setWordWrap(True)
    layout.addWidget(notice)
    chart = LightweightStockChartWidget(dialog)
    chart.setMinimumHeight(360)
    chart.set_data(
        payload,
        indicator_source_points=indicator_points,
        reference_gap_dates=reference_gap_dates,
    )
    add_interactive_chart_controls(
        layout,
        chart,
        payload,
        parent=dialog,
        is_current=is_current,
    )
    chart.dateSelected.connect(lambda day: on_sync_date(original_chart, day))
    layout.addWidget(chart, 1)
    close_button = QPushButton("關閉放大圖表")
    close_button.setObjectName("stockResearchCloseExpandedChart")
    close_button.clicked.connect(dialog.accept)
    layout.addWidget(close_button)
    guard = QTimer(dialog)
    guard.setInterval(250)
    guard.timeout.connect(lambda: dialog.reject() if not is_current() else None)
    guard.start()
    dialog.showMaximized()
    dialog.exec()
    if hasattr(chart, "begin_shutdown"):
        chart.begin_shutdown()
    dialog.deleteLater()


def add_price_technical_table(
    layout: QVBoxLayout,
    payload: StockChartPayloadDTO,
) -> None:
    """以一張窄表對齊每日收盤、均線與成交；精確欄位留在提示中。"""

    values_by_key: dict[str, dict[str, StockChartTechnicalPointDTO]] = {
        line.key.upper(): {point.data_date: point for point in line.points}
        for line in payload.technical_lines
    }

    def moving_average(key: str, data_date: str) -> str:
        point = values_by_key.get(key, {}).get(data_date)
        return _chart_moving_average_text(point.value if point is not None else None)

    table_points = tuple(reversed(payload.table_rows))
    rows = []
    foregrounds: list[tuple[str | None, ...]] = []
    for point in table_points:
        chg = point.change
        if chg is not None and chg > 0:
            chg_txt = f"▲ +{_chart_price_display_text(chg)}"
            chg_fg: str | None = MIDNIGHT_ANALYST.market_up
        elif chg is not None and chg < 0:
            chg_txt = f"▼ {_chart_price_display_text(chg)}"
            chg_fg = MIDNIGHT_ANALYST.market_down
        else:
            chg_txt = _chart_price_display_text(chg)
            chg_fg = None
        rows.append(
            (
                point.data_date,
                _chart_price_display_text(point.close_price),
                moving_average("MA20", point.data_date),
                moving_average("MA60", point.data_date),
                chg_txt,
                _chart_integer_text(point.volume),
            )
        )
        foregrounds.append((None, None, None, None, chg_fg, None))
    rows_tuple = tuple(rows)
    row_tooltips = []
    for point in table_points:
        details = [
            f"精確價量原值：開 {_chart_exact_decimal_text(point.open_price)}；"
            f"高 {_chart_exact_decimal_text(point.high_price)}；"
            f"低 {_chart_exact_decimal_text(point.low_price)}；"
            f"收 {_chart_exact_decimal_text(point.close_price)}；"
            f"漲跌 {_chart_exact_decimal_text(point.change)}；"
            f"成交量 {_chart_integer_text(point.volume)}；"
            f"成交額 {_chart_exact_decimal_text(point.turnover)}。",
            _price_point_source_tooltip(point),
        ]
        for key in ("MA20", "MA60"):
            line_point = values_by_key.get(key, {}).get(point.data_date)
            if line_point is not None:
                details.append(
                    f"{key} 顯示 {_chart_moving_average_text(line_point.value)}；"
                    f"原始 Decimal {_chart_exact_decimal_text(line_point.value)}；"
                    f"來源 {line_point.source_id or '未知'}；"
                    f"可得時間 {line_point.available_at or '未知'}；"
                    f"列 SHA-256 {line_point.source_row_hash or '未知'}。"
                )
        row_tooltips.append(tuple("\n".join(details) for _ in range(6)))

    group = QGroupBox("近期價格與均線")
    group.setObjectName("stockResearchPriceTechnicalGroup")
    group.setAccessibleName("近期價格與 MA20、MA60 明細")
    group_layout = QVBoxLayout(group)
    group_layout.setContentsMargins(8, 8, 8, 8)
    group_layout.setSpacing(6)
    description = wrapped_label(
        "以同一資料日對照收盤、MA20、MA60、漲跌與成交量；"
        "滑過圖表或表格可查完整 OHLC、成交額與來源。均線只在畫面顯示時四捨五入至兩位；"
        "漲跌缺值或方向不明時保留未提供，不補成 0 或推測漲跌方向。"
    )
    description.setObjectName("stockResearchPriceTechnicalHelp")
    group_layout.addWidget(description)
    table = add_table(
        group_layout,
        ("資料日", "收盤", "MA20", "MA60", "漲跌", "成交量"),
        rows_tuple,
        390,
        tooltips=tuple(row_tooltips),
        object_name="stockResearchPriceHistoryTable",
        numeric_columns=(1, 2, 3, 4, 5),
        max_visible_rows=6,
        balanced_columns=True,
        foregrounds=tuple(foregrounds),
    )
    table.setMaximumHeight(280)
    layout.addWidget(group)


def add_technical_metric_cards(
    layout: QVBoxLayout,
    technical: StockTechnicalSnapshotDTO | None,
    *,
    latest_close: Decimal | None = None,
) -> None:
    """渲染結構化單日技術指標卡片。"""

    if technical is None:
        layout.addWidget(missing_panel("截至日期沒有可核對的技術指標快照。"))
        return
    indicators = tuple(getattr(technical, "indicators", ()) or ())
    group = QGroupBox(f"結構化技術指標診斷｜資料日 {technical.data_date or '未知'}")
    group.setObjectName("stockResearchTechnicalMetricCards")
    group.setToolTip(
        "單日快照，只表示原來源提供的該日指標，不補成歷史序列。\n"
        f"來源：{technical.source_id or '未知'}；"
        f"可得時間：{technical.available_at or '未知'}；"
        f"品質：{technical.quality or '未知'}。"
    )
    group_layout = QVBoxLayout(group)
    group_layout.setContentsMargins(8, 8, 8, 8)
    group_layout.setSpacing(6)
    if not indicators:
        empty = wrapped_label("本次快照未提供可顯示的指標列。")
        empty.setObjectName("stockResearchTechnicalMetricCardsEmpty")
        group_layout.addWidget(empty)
    else:
        panel = TechnicalDiagnosticsPanel(
            technical,
            latest_close,
            quality_label_fn=_quality_label,
            exact_text_fn=_chart_exact_decimal_text,
            metric_text_fn=_technical_metric_text,
            parent=group,
        )
        group_layout.addWidget(panel)
    limitations = technical.limitations
    if limitations:
        group_layout.addWidget(wrapped_label(_join_or_missing(limitations, "")))
    layout.addWidget(group)


def add_chart_marker_details(
    layout: QVBoxLayout,
    markers: Sequence[StockChartMarkerDTO],
    *,
    host_width: int,
) -> None:
    """渲染可展開的圖表已核驗標記清單。"""

    if not markers:
        return
    toggle = QToolButton()
    toggle.setObjectName("stockResearchChartMarkerDetailsToggle")
    toggle.setText(f"圖上已核驗標記（{len(markers)}）展開")
    toggle.setCheckable(True)
    toggle.setAccessibleName(f"展開圖上已核驗標記，共 {len(markers)} 筆")
    details = QWidget()
    details.setObjectName("stockResearchChartMarkerDetails")
    details.setVisible(False)
    details_layout = QGridLayout(details)
    details_layout.setContentsMargins(0, 0, 0, 0)
    details_layout.setHorizontalSpacing(8)
    details_layout.setVerticalSpacing(6)
    columns = 2 if host_width < 840 else 3
    for index, marker in enumerate(markers):
        card = QFrame(details)
        card.setObjectName("stockResearchChartMarkerCard")
        card.setFrameShape(QFrame.Shape.StyledPanel)
        card.setStyleSheet(
            f"QFrame#stockResearchChartMarkerCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        card.setAccessibleName(f"{marker.event_date} {marker.label} 標記")
        card.setToolTip(
            f"類型：{marker.label}；帳本：{marker.account_id or '未知'}；"
            f"帳本種類：{marker.account_kind or '未知'}；來源：{marker.source_id or '未知'}；"
            f"列 SHA-256：{marker.source_row_hash or '未知'}。"
        )
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(8, 6, 8, 6)
        label = QLabel(
            f"{marker.event_date}  ·  {marker.label}  ·  {marker.account_id or '帳本未知'}"
        )
        label.setWordWrap(True)
        card_layout.addWidget(label)
        details_layout.addWidget(card, index // columns, index % columns)
    toggle.toggled.connect(details.setVisible)
    toggle.toggled.connect(
        lambda checked, button=toggle, count=len(markers): button.setText(
            f"圖上已核驗標記（{count}）{'收合' if checked else '展開'}"
        )
    )
    layout.addWidget(toggle)
    layout.addWidget(details)


@dataclass
class PriceTabRenderResult:
    """render_price_tab 回傳給 View 的最新狀態結果。"""

    chart_widget: StockPriceChartWidget | LightweightStockChartWidget | None
    viewport: ChartViewportState
    extension_rejected_error: str | None = None
    extension_cleared: bool = False


def render_price_tab(
    layout: QVBoxLayout,
    report: StockResearchReportDTO,
    *,
    chart_parent: QWidget | None,
    host_width: int,
    heading_widget: QWidget,
    expected_stock_code: str,
    cutoff_date: str | None,
    expected_source_context: dict[str, str] | None,
    marker_candidates: tuple[StockChartMarkerDTO, ...],
    marker_identities: tuple[StockChartMarkerIdentityDTO, ...],
    extension: StockChartHistoryProjection | None,
    chart_history_error: str,
    chart_history_worker_active: bool,
    selected_price_window: str,
    viewport: ChartViewportState,
    render_serial: int,
    chart_widget_cls: type[StockPriceChartWidget],
    is_current_chart: Callable[[StockPriceChartWidget | LightweightStockChartWidget], bool],
    is_closing: Callable[[], bool],
    is_external_link_current: Callable[[int, str], bool],
    on_chart_created: Callable[[StockPriceChartWidget | LightweightStockChartWidget | None], None],
    on_chart_invalidated: Callable[[], None],
    on_select_window: Callable[[str], None],
    on_start_history_read: Callable[[StockResearchReportDTO, str | None], None],
    on_sync_date: Callable[[StockPriceChartWidget | LightweightStockChartWidget, str], None],
    on_open_expanded_window: Callable[
        [
            StockResearchReportDTO,
            StockChartPayloadDTO,
            StockPriceChartWidget | LightweightStockChartWidget,
            Sequence[StockPricePointDTO],
            bool,
            Sequence[str],
            str,
        ],
        None,
    ],
) -> PriceTabRenderResult:
    """渲染價格與技術指標分頁內容，完全以明確參數與回呼協作。"""

    layout.addWidget(heading_widget)
    chart_report = extension.report if extension is not None else report
    projection = project_stock_chart_payload(
        chart_report,
        cutoff_date=cutoff_date,
        expected_stock_code=expected_stock_code,
        expected_source_context=expected_source_context,
        marker_candidates=marker_candidates,
        marker_identities=marker_identities,
    )
    extension_rejected_error: str | None = None
    extension_cleared = False
    if extension is not None and (projection.status == "rejected" or projection.payload is None):
        extension_rejected_error = projection.reason or "extended_projection_rejected"
        extension_cleared = True
        extension = None
        projection = project_stock_chart_payload(
            report,
            cutoff_date=cutoff_date,
            expected_stock_code=expected_stock_code,
            expected_source_context=expected_source_context,
            marker_candidates=marker_candidates,
            marker_identities=marker_identities,
        )
    payload = projection.payload
    if projection.status == "rejected" or payload is None:
        panel = missing_panel("股號、日期或來源核對失敗；已隱藏不一致資料。")
        panel.setToolTip(projection.reason or "來源核對失敗")
        layout.addWidget(panel)
        layout.addStretch()
        return PriceTabRenderResult(
            chart_widget=None,
            viewport=ChartViewportState(),
            extension_rejected_error=extension_rejected_error,
            extension_cleared=extension_cleared,
        )

    if selected_price_window in {"1Y", "3Y", "ALL"} and extension is None:
        on_start_history_read(report, cutoff_date)

    chart_limit_details: list[QWidget] = []
    chart_status_parts: list[str] = []
    effective_history_error = extension_rejected_error or chart_history_error
    if extension is not None:
        warmup_count = max(0, len(extension.indicator_source_points) - len(payload.price_points))
        warmup_note = (
            f"指標前置歷史 {warmup_count} 筆，資料不足的前段保留空白；有限暖機不保證完全收斂。"
        )
        history_notice = wrapped_label(
            "一般個股查詢｜圖表另讀目前本機 SQLite 的較長歷史，"
            "已與報告重疊日期逐列核對。來源品質與可得時間未知，"
            "不是原保存版本或歷史 PIT 證據。\n" + warmup_note
        )
        history_notice.setObjectName("stockResearchExtendedChartStatus")
        history_notice.setToolTip("\n".join(extension.limitations))
        chart_limit_details.append(history_notice)
        chart_status_parts.append(
            f"較長歷史 {len(payload.price_points)} 筆已與報告重疊日期核對；來源品質與可得時間未知"
        )
    elif effective_history_error:
        history_notice = wrapped_label("較長歷史無法與本次報告核對；目前保留報告原有價格資料。")
        history_notice.setObjectName("stockResearchExtendedChartStatus")
        history_notice.setToolTip(effective_history_error)
        chart_limit_details.append(history_notice)
        chart_status_parts.append("較長歷史未通過核對；目前顯示報告原有價格")
    elif chart_history_worker_active:
        history_notice = wrapped_label("正在背景核對較長歷史；目前先顯示報告原有資料。")
        history_notice.setObjectName("stockResearchExtendedChartStatus")
        chart_limit_details.append(history_notice)
        chart_status_parts.append("正在核對較長歷史；目前先顯示報告原有價格")
    else:
        chart_status_parts.append(f"本次圖表使用報告綁定的 {len(payload.price_points)} 筆價格")

    comparison_text = "本次圖表未對照目前指數資料；無法區分休市與缺行情，折線可能跨過缺日。"
    comparison_details = comparison_text
    gap_dates: tuple[str, ...] = ()
    if extension is not None:
        gap_dates = extension.comparison_gap_dates
        if extension.comparison_index_status in {"observed", "partial"}:
            preview = "、".join(gap_dates[:8]) or "無"
            if len(gap_dates) > 8:
                preview += "等"
            partial = "對照資料不完整；" if extension.comparison_index_status == "partial" else ""
            indicator_gap_note = (
                "可能缺行情日的價格與指標留白；RSI／MACD 只按有行情的收盤序列計算，"
                "跨缺口接續，不插值、不重置。"
                if gap_dates
                else "目前沒有檢出的指數參考缺口；RSI／MACD 只按有行情的收盤序列計算。"
            )
            comparison_text = (
                f"{partial}本機 TAIEX 有紀錄但個股無行情：{len(gap_dates)} 日（{preview}）。"
                "原因未知，非停牌判定；指數未涵蓋的日期可能漏掉，與個股市場的對應尚未核實。"
                + indicator_gap_note
            )
            gap_detail = "、".join(gap_dates[:50]) or "無"
            if len(gap_dates) > 50:
                gap_detail += f"……另有 {len(gap_dates) - 50} 日"
            comparison_details = (
                comparison_text + f"\n日期清單前 50 筆（共 {len(gap_dates)} 日）：" + gap_detail
            )
        else:
            comparison_text = (
                "本機 TAIEX 指數日期不可用或無有效資料，無法對照可能缺行情的日期；"
                "無法區分休市與缺行情，折線可能跨過缺日。"
            )
            comparison_details = comparison_text
    if payload.price_points:
        calendar_notice = wrapped_label(comparison_text)
        calendar_notice.setObjectName("stockResearchChartCalendarLimit")
        calendar_notice.setToolTip(comparison_details)
        calendar_notice.setAccessibleDescription(comparison_details)
        chart_limit_details.append(calendar_notice)
        if extension is not None and extension.comparison_index_status in {"observed", "partial"}:
            chart_status_parts.append(
                f"指數對照出 {len(gap_dates)} 個可能缺行情日；原因未知，不代表停牌"
            )
            if gap_dates:
                chart_status_parts.append(
                    "RSI／MACD 按有行情的收盤序列跨缺口接續計算，不插值、不重置；缺口日期留白"
                )
        else:
            chart_status_parts.append("無法完整對照可能缺行情日；圖線可能跨過缺日")

    if technical_history_saved_scope_limitation(report.research_context) is not None:
        if report.saved_technical_chart_json:
            chart_limit_details.append(
                wrapped_label(
                    "使用原保存版本的價格與MA20／MA60；不讀最新資料補圖。"
                    "價格未校正，來源可得時間未知不代表PIT。"
                )
            )
            chart_status_parts.append("顯示原保存圖表；不以目前行情補值")
        else:
            is_personal_h20 = report.research_context.get("source_kind") in {
                "personal_h20_saved_cohort",
                "personal_h20_research_bookmark",
            }
            missing_text = (
                "這筆保存的 H20 結果沒有綁定同版本價格／技術圖表；此處保留缺件，"
                "不混入目前行情。上方 H20 狀態仍依原保存證據顯示；可另開目前個股資料，"
                "那是不同來源的獨立研究。"
                if is_personal_h20
                else "這筆保存結果沒有可核驗的同版價格／MA圖表；保留缺件，不借今天資料。可使用「另開最新研究」獨立查看現況。"
            )
            panel = missing_panel(missing_text)
            panel.setObjectName("stockResearchSavedChartMissing")
            chart_limit_details.append(panel)
            chart_status_parts.append("原保存版本未綁定同版價格圖；未以目前行情代替")

    chart_status = QLabel("資料狀態｜" + "。".join(chart_status_parts) + "。")
    chart_status.setObjectName("stockResearchChartStatusSummary")
    chart_status.setProperty("role", "hint")
    chart_status.setWordWrap(True)
    layout.addWidget(chart_status)
    if chart_limit_details:
        details = CollapsibleSectionPanel(
            f"來源與缺行情詳情（{len(chart_limit_details)} 項）",
            collapsed=True,
        )
        details.setObjectName("stockResearchChartLimitDetails")
        details.toggle_button.setAccessibleName("展開圖表來源與缺行情詳情")
        for detail in chart_limit_details:
            details.content_layout.addWidget(detail)
        layout.addWidget(details)

    chart: StockPriceChartWidget | LightweightStockChartWidget | None = None
    try:
        viewport.load(
            tuple(point.data_date for point in payload.price_points),
            chart_viewport_identity(
                report,
                payload,
                extension_identity=extension.source_identity_sha256 if extension else "",
            ),
        )
        native = chart_widget_cls(parent=chart_parent, show_indicators=True)
        chart = native
        full_points = extension.indicator_source_points if extension else payload.price_points
        native.set_indicator_source_points(full_points)
        native.setFixedHeight(520)

        ctrl_bar = QWidget()
        ctrl_row = QHBoxLayout(ctrl_bar)
        ctrl_row.setContentsMargins(0, 0, 0, 0)
        ctrl_row.setSpacing(6)
        win_group = QButtonGroup(ctrl_bar)
        win_group.setExclusive(True)
        win_info = QLabel("", ctrl_bar)
        win_info.setObjectName("stockResearchPriceWindowInfo")
        win_info.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")

        def _set_price_window(
            win_key: str,
            _nat=native,
            _pts=payload.price_points,
            _tech=payload.technical_lines,
            _mk=payload.verified_markers,
            _lbl=win_info,
            _rep=report,
            _cut=cutoff_date,
            _ext=extension,
        ) -> None:
            on_select_window(win_key)
            if win_key in {"1Y", "3Y", "ALL"} and _ext is None:
                on_start_history_read(_rep, _cut)
            sliced = _slice_points_for_window(_pts, win_key)
            disp, weekly = _aggregate_weekly_price_points(sliced)
            _nat.set_points(disp)
            _nat.set_weekly_aggregated(weekly)
            _nat.set_technical_lines(_tech)
            _nat.set_markers(_mk)
            freq = "週線彙總" if weekly else "日線"
            if disp:
                _lbl.setText(f"{disp[0].data_date} ～ {disp[-1].data_date}（{len(disp)} 根{freq}）")

        initial_win = (
            selected_price_window
            if selected_price_window in {"3M", "6M", "1Y", "3Y", "ALL"}
            else "6M"
        )
        for win_key in ("3M", "6M", "1Y", "3Y", "ALL"):
            wb = QPushButton(win_key, ctrl_bar)
            wb.setObjectName(f"stockResearchPriceWindow_{win_key}")
            wb.setCheckable(True)
            wb.setFixedHeight(24)
            wb.setChecked(win_key == initial_win)
            wb.setStyleSheet(
                f"QPushButton {{ padding: 1px 9px; font-size: 9pt; border-radius: 10px; "
                f"color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_2}; }}"
                f"QPushButton:checked {{ color: {MIDNIGHT_ANALYST.text_primary}; "
                f"background: {MIDNIGHT_ANALYST.accent}; font-weight: 700; }}"
            )
            wb.clicked.connect(lambda _c=False, k=win_key: _set_price_window(k))
            win_group.addButton(wb)
            ctrl_row.addWidget(wb)
        ctrl_row.addWidget(win_info)
        ctrl_row.addStretch(1)

        sub_group = QButtonGroup(ctrl_bar)
        sub_group.setExclusive(True)
        for sub_key, sub_label in (
            ("volume", "成交量"),
            ("rsi", "RSI(14)"),
            ("macd", "MACD"),
            ("bb_width", "布林通道寬度"),
        ):
            sb = QPushButton(sub_label, ctrl_bar)
            sb.setObjectName(f"stockResearchSubchart_{sub_key}")
            sb.setCheckable(True)
            sb.setFixedHeight(24)
            sb.setChecked(sub_key == "rsi")
            sb.setStyleSheet(
                f"QPushButton {{ padding: 1px 9px; font-size: 9pt; border-radius: 10px; "
                f"color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_2}; }}"
                f"QPushButton:checked {{ color: {MIDNIGHT_ANALYST.text_primary}; "
                f"background: {MIDNIGHT_ANALYST.surface_3}; border: 1px solid {MIDNIGHT_ANALYST.accent}; font-weight: 700; }}"
            )
            sb.clicked.connect(lambda _c=False, k=sub_key, _nat=native: _nat.set_subchart_mode(k))
            sub_group.addButton(sb)
            ctrl_row.addWidget(sb)
        native.set_subchart_mode("rsi")
        if viewport.range.is_full or not viewport.range.count:
            _set_price_window(initial_win)
        else:
            initial_points = viewport.slice_points(payload.price_points)
            native.set_points(initial_points)
            native.set_weekly_aggregated(False)
            native.set_technical_lines(payload.technical_lines)
            native.set_markers(payload.verified_markers)
            win_info.setText(
                f"{initial_points[0].data_date} ～ {initial_points[-1].data_date}"
                f"（{len(initial_points)} 根日線）"
            )
        layout.addWidget(ctrl_bar)

        if gap_dates:
            layout.addWidget(wrapped_label("原生替代圖無法標示上述缺口；請依日期清單核對。"))
        chart.dateSelected.connect(lambda day, current=chart: on_sync_date(current, day))
        on_chart_created(chart)
        if QGuiApplication.platformName().lower() not in {"offscreen", "minimal"}:
            expand = QPushButton("放大互動圖表")
            expand.setObjectName("stockResearchExpandInteractiveChart")
            expand.clicked.connect(
                lambda _checked=False, current=chart: on_open_expanded_window(
                    report,
                    payload,
                    current,
                    extension.indicator_source_points if extension else payload.price_points,
                    extension is not None,
                    gap_dates,
                    comparison_text,
                )
            )
            layout.addWidget(expand, 0, Qt.AlignmentFlag.AlignRight)
        layout.addWidget(chart)
        chart_mode_text = {
            "ohlc_volume": "圖表：OHLC K 線、成交量、RSI(14) 與 MACD(12,26,9)；均線沿用既有技術來源。RSI／MACD 只由同源收盤價衍生作圖，不回用為推薦訊號。",
            "ohlc": "圖表：OHLC K 線、RSI(14) 與 MACD(12,26,9)；成交量缺值保留。指標只由同源收盤價衍生作圖。",
            "close": "圖表：收盤線、RSI(14) 與 MACD(12,26,9)；不完整 OHLC 不補值，指標只由同源收盤價衍生作圖。",
        }[chart.display_mode]
    except Exception as exc:
        if chart is not None:
            chart.hide()
            chart.deleteLater()
        chart = None
        on_chart_created(None)
        fallback_label = QLabel("原生圖表目前無法呈現；下方仍保留同一投影的精確價格資料。")
        fallback_label.setObjectName("stockResearchPriceChartFallback")
        fallback_label.setProperty("role", "muted")
        fallback_label.setWordWrap(True)
        fallback_label.setToolTip(str(exc).splitlines()[0] if str(exc) else "圖表初始化失敗")
        layout.addWidget(fallback_label)
        chart_mode_text = "原生圖表無法呈現；價格明細仍可檢視。"

    if isinstance(chart, StockPriceChartWidget):
        add_chart_viewport_controls(
            layout,
            chart,
            payload,
            viewport=viewport,
            is_current=lambda current=chart: is_current_chart(current),
            is_closing=is_closing,
            on_chart_invalidated=on_chart_invalidated,
        )

    keyboard_label = wrapped_label(
        "鍵盤：Tab 到圖表，左右鍵移動資料日，Home／End 到首末日，Esc 清除十字線；"
        "Tab 到日期範圍按鈕，以空白鍵操作。選取日同步下方同源精確表。"
    )
    keyboard_label.setObjectName("stockResearchChartKeyboardHelp")
    layout.addWidget(keyboard_label)
    link = stock_external_chart_link(payload.stock_code)
    external_button = QPushButton("TradingView 外部參考")
    external_button.setObjectName("stockResearchExternalChart")
    external_button.setFocusPolicy(Qt.StrongFocus)
    external_button.setEnabled(link is not None)
    external_button.setToolTip(
        "另開瀏覽器，需要連線；外部價格與本機保存來源獨立，無法鎖定原截止日，不回寫研究結果。"
        if link is not None
        else "此商品的交易所與 TradingView 代碼尚未核實，外部入口停用。"
    )
    if link is not None:
        url = link.url
        external_button.clicked.connect(
            lambda checked=False, serial=render_serial, code=payload.stock_code, target=url: QDesktopServices.openUrl(
                QUrl(target)
            )
            if is_external_link_current(serial, code)
            else False
        )
    layout.addWidget(external_button)
    layout.addWidget(wrapped_label("本機圖表與外部圖分開；外部圖不共用行情、截止日或歷史 PIT 資格。"))
    add_chart_marker_details(layout, payload.verified_markers, host_width=host_width)

    chart_mode_label = QLabel(chart_mode_text)
    chart_mode_label.setObjectName("stockResearchPriceChartMode")
    chart_mode_label.setProperty("role", "muted")
    chart_mode_label.setWordWrap(True)
    layout.addWidget(chart_mode_label)

    chart_range_label = QLabel(
        _stock_chart_metadata_text(
            report,
            payload.price_points,
            cutoff_date=payload.cutoff_date,
        )
        .replace("圖表範圍：", "完整來源範圍：", 1)
        .replace("資料範圍：", "完整來源範圍：", 1)
    )
    chart_range_label.setObjectName("stockResearchPriceChartRange")
    chart_range_label.setProperty("role", "muted")
    chart_range_label.setWordWrap(True)
    chart_range_label.setToolTip(
        _stock_chart_metadata_tooltip(
            report,
            payload.source_context,
            projection_reason=projection.reason,
            source_context_status=payload.source_context_status,
            price_source_status=payload.price_source_status,
            price_hash_status=payload.price_hash_status,
            price_availability_status=payload.price_availability_status,
            technical_status=payload.technical_status,
            marker_status=payload.marker_status,
            historical_pit_eligible=payload.historical_pit_eligible,
        )
    )
    layout.addWidget(chart_range_label)

    technical = payload.technical_snapshot
    history_label = QLabel(
        "RSI(14) 與 MACD(12,26,9) 由圖表同源收盤價以 Decimal 衍生，僅供視覺研究；"
        "暖機不足或價格缺值時保留空白，不插值。這不是保存來源指標、推薦訊號或歷史 PIT 證據。"
        " MA20（金色）／MA60（藍色）沿用既存歷史值，空值或缺列處斷線；"
        "暖機與可得時間未確認，不代表歷史 PIT。"
        if payload.technical_lines
        else "RSI(14) 與 MACD(12,26,9) 由圖表同源收盤價以 Decimal 衍生，只作圖表觀察；"
        "暖機不足或缺值處留白，不插值，亦不作推薦訊號或歷史 PIT 證據。"
        "沒有可核對的歷史 MA20／MA60 序列；不以單日快照或最新值補線。"
    )
    history_label.setObjectName("stockResearchTechnicalHistoryStatus")
    history_label.setWordWrap(True)
    history_label.setProperty("role", "muted")
    history_label.setToolTip("\n".join(payload.limitations))
    layout.addWidget(history_label)
    if payload.price_points:
        add_technical_metric_cards(
            layout, technical, latest_close=payload.price_points[-1].close_price
        )
        add_price_technical_table(layout, payload)
    else:
        layout.addWidget(missing_panel("沒有可顯示的價格資料；每日行情欄位未提供。"))
        add_technical_metric_cards(layout, technical)
    layout.addStretch()
    return PriceTabRenderResult(
        chart_widget=chart,
        viewport=viewport,
        extension_rejected_error=extension_rejected_error,
        extension_cleared=extension_cleared,
    )
