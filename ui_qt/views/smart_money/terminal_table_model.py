"""
Terminal Table Model
專門為 Smart Money Flow Scanner 設計的 QAbstractTableModel。
直接封裝 List[FlowSignalDTO]，不經過 DataFrame 轉換以保留強型別與自定義渲染所需的完整資料。
已優化：支援欄位點擊排序與滑鼠懸浮 (ToolTip) 近期趨勢數值顯示。
"""

from typing import List, Any, Sequence
from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex
from decision_module.flow_contracts import BranchFlowAggregation, FlowSignalDTO

# 自定義 Role 用於傳遞特定結構給 Delegate
ROLE_INTENSITY = Qt.UserRole + 1
ROLE_SPARKLINE = Qt.UserRole + 2
ROLE_BADGES = Qt.UserRole + 3
ROLE_SCORE = Qt.UserRole + 4
ROLE_NET_VOLUME = Qt.UserRole + 5

_SCORE_DEFINITION = (
    "買方主力規則分數，範圍 0–100；賣方列不計買方分數，通常為 0。不是勝率或機率。"
)
_CONCENTRATION_DEFINITION = (
    "最大單一分點的同方向淨量 ÷ 所有同方向分點淨量，僅計目前載入期間與資料；"
    "不是全市場或股權持有集中度。"
)


def _format_accessible_number(value: Any) -> str:
    """保留數值語意的文字呈現，供螢幕閱讀器與鍵盤替代內容使用。"""

    if value is None:
        return "N/A"
    if isinstance(value, bool):
        return str(value)
    try:
        if isinstance(value, int):
            return f"{value:,}"
        return f"{value:,.6g}"
    except (TypeError, ValueError):
        return str(value)


def _format_signed_accessible_number(value: Any) -> str:
    rendered = _format_accessible_number(value)
    if rendered in {"N/A", "0", "0.0"} or rendered.startswith(("+", "-")):
        return rendered
    return f"+{rendered}"


def _format_trend_accessible(details: Any, values: Any) -> str:
    """將 delegate 的 sparkline 資料投影成可朗讀的日期／數值。"""

    rendered: list[str] = []
    for item in details or ():
        if isinstance(item, dict):
            label = item.get("date") or item.get("time") or "未標示日期"
            value = item.get("value", item.get("net_qty"))
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            label, value = item[0], item[1]
        else:
            continue
        rendered.append(f"{label}：{_format_signed_accessible_number(value)}")

    if not rendered:
        for index, value in enumerate(values or (), start=1):
            rendered.append(f"第 {index} 點：{_format_signed_accessible_number(value)}")
    if not rendered:
        return "無資料"
    return "；".join(rendered)


def _format_badges_accessible(tags: Any) -> str:
    values = [str(tag).strip() for tag in (tags or ()) if str(tag).strip()]
    return "、".join(values) if values else "無"


def _format_data_quality_coverage(
    observed_count: int,
    estimated_count: int,
    unavailable_count: int,
) -> str:
    total = observed_count + estimated_count + unavailable_count
    if total <= 0:
        return "資料品質：未知（未提供事件分類計數）"

    observed_pct = observed_count / total * 100.0
    estimated_pct = estimated_count / total * 100.0
    unavailable_pct = unavailable_count / total * 100.0
    return (
        f"資料品質：真實 {observed_pct:.0f}%｜估算 {estimated_pct:.0f}%｜"
        f"不可用 {unavailable_pct:.0f}%"
    )


class TerminalTableModel(QAbstractTableModel):
    def __init__(self, signals: List[FlowSignalDTO], parent=None, semantics_by_code=None):
        super().__init__(parent)
        self.signals = signals
        self.semantics_by_code = semantics_by_code or {}
        self.net_scale = max((abs(row.aggregation.total_net_qty) for row in signals), default=0)

        # 定義欄位 (Column) 映射
        self.headers = [
            "分數", "股票", "淨買賣超", "集中度", "語意狀態", "5/20/60 日診斷", "信號", "近期趨勢"
        ]

    @staticmethod
    def _format_compact_qty(value: int | float | None) -> str:
        if value is None:
            return "N/A"

        try:
            numeric_value = float(value)
        except (TypeError, ValueError):
            return "N/A"

        sign = "+" if numeric_value > 0 else "-" if numeric_value < 0 else ""
        magnitude = abs(numeric_value)
        if magnitude >= 10000:
            return f"{sign}{magnitude / 10000:.1f}萬"
        return f"{sign}{int(round(magnitude)):,}"

    def _format_window_diagnostics(self, semantic) -> str:
        windows = (
            ("5D", getattr(semantic, "window_5", None)),
            ("20D", getattr(semantic, "window_20", None)),
            ("60D", getattr(semantic, "window_60", None)),
        )
        if any(window is None for _, window in windows):
            return "無語意診斷"
        return "｜".join(
            f"{label} {self._format_compact_qty(window.net_qty)}"
            for label, window in windows
        )

    def _accessible_cell_text(self, signal: FlowSignalDTO, semantic: Any, col: int) -> str:
        """提供每一格的完整文字，補足自定義 delegate 的圖形欄位。"""

        score = _format_accessible_number(getattr(signal, "smart_money_score", None))
        stock = f"{getattr(signal, 'stock_name', '')}（{getattr(signal, 'stock_code', '')}）"
        net_qty = _format_accessible_number(
            getattr(getattr(signal, "aggregation", None), "total_net_qty", None)
        )
        concentration = getattr(signal, "branch_concentration", None)
        try:
            concentration_text = f"{concentration:.0%}"
        except (TypeError, ValueError):
            concentration_text = _format_accessible_number(concentration)
        semantic_state = getattr(semantic, "primary_state", "未計算") if semantic else "未計算"
        diagnostics = self._format_window_diagnostics(semantic) if semantic else "無語意診斷"
        if col == 0:
            return f"分數：{score}。{_SCORE_DEFINITION}"
        if col == 1:
            return f"股票：{stock}"
        if col == 2:
            return f"淨量：{net_qty}"
        if col == 3:
            return f"集中度：{concentration_text}。{_CONCENTRATION_DEFINITION}"
        if col == 4:
            return f"語意狀態：{semantic_state}"
        if col == 5:
            return f"5／20／60 日診斷：{diagnostics}"
        if col == 6:
            return f"信號：{_format_badges_accessible(getattr(signal, 'signal_tags', ()))}"
        if col == 7:
            return (
                "近期趨勢："
                + _format_trend_accessible(
                    getattr(signal, "sparkline_details", ()),
                    getattr(signal, "sparkline_data", ()),
                )
            )
        return f"股票：{stock}"

    def rowCount(self, parent=QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self.signals)

    def columnCount(self, parent=QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self.headers)

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole) -> Any:
        if not index.isValid() or not (0 <= index.row() < len(self.signals)):
            return None

        signal = self.signals[index.row()]
        col = index.column()
        semantic = self.semantics_by_code.get(signal.stock_code)

        # -- 傳遞給 Delegate 的自定義 Role 資料 --
        if role == ROLE_INTENSITY:
            return signal.intensity_level
        if role == ROLE_SPARKLINE:
            return signal.sparkline_data
        if role == ROLE_BADGES:
            return signal.signal_tags
        if role == ROLE_SCORE:
            return signal.smart_money_score
        if role == ROLE_NET_VOLUME and col == 2:
            return signal.aggregation.total_net_qty, self.net_scale

        if role in (Qt.AccessibleTextRole, Qt.StatusTipRole):
            return self._accessible_cell_text(signal, semantic, col)

        # -- 預設的字串顯示 --
        if role == Qt.DisplayRole:
            if col == 0:
                suffix = "*" if getattr(signal, 'has_estimated_lots', False) else ""
                return f"{signal.smart_money_score:.1f}{suffix}"
            elif col == 1:
                suffix = " (金額估算)" if getattr(signal, 'has_estimated_lots', False) else ""
                return f"{signal.stock_code}  {signal.stock_name}{suffix}"
            elif col == 2:
                net = signal.aggregation.total_net_qty
                return f"{net:+,}" if net else "0"
            elif col == 3:
                return f"{signal.branch_concentration:.0%}"
            elif col == 4:
                return semantic.primary_state if semantic is not None else "未計算"
            elif col == 5:
                if semantic is None:
                    return "無語意診斷"
                return self._format_window_diagnostics(semantic)
            elif col == 6:
                return "" # 由 Delegate 繪製 Badges，不顯示字串
            elif col == 7:
                return "" # 由 Delegate 繪製 Sparkline，不顯示字串

        # -- 文字對齊 --
        if role == Qt.TextAlignmentRole:
            if col in [0, 2, 3]:
                return int(Qt.AlignRight | Qt.AlignVCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)

        # -- 滑鼠懸浮提示 (ToolTip) --
        if role == Qt.ToolTipRole:
            tooltip_lines = [f"{signal.stock_name}（{signal.stock_code}）"]
            if semantic is not None:
                tooltip_lines.append(f"語意狀態：{semantic.primary_state}")
                flags = "、".join(semantic.semantic_flags) if semantic.semantic_flags else "無"
                tooltip_lines.append(f"旗標：{flags}")
                for label, window in (
                    ("5日", semantic.window_5),
                    ("20日", semantic.window_20),
                    ("60日", semantic.window_60),
                ):
                    if window is None:
                        continue
                    concentration = window.top_concentration_bp
                    tooltip_lines.append(
                        f"{label} 淨量：{window.net_qty:+,} 張｜"
                        f"Top {window.top_n} quantity 集中度："
                        f"{concentration if concentration is not None else 'N/A'} bp"
                    )
                    tooltip_lines.append(
                        f"{label} 資料品質："
                        f"observed={window.observed_count} "
                        f"estimated={window.estimated_count} "
                        f"unavailable={window.unavailable_count}"
                    )
                tooltip_lines.extend(str(line) for line in getattr(semantic, "evidence_lines", ())[:6])
                tooltip_lines.append("-" * 35)

            # 計算並顯示資料品質覆蓋率
            obs_cnt = getattr(signal, 'observed_event_count', 0)
            est_cnt = getattr(signal, 'estimated_event_count', 0)
            unavail_cnt = getattr(signal, 'unavailable_event_count', 0)
            tooltip_lines.append(
                _format_data_quality_coverage(obs_cnt, est_cnt, unavail_cnt)
            )

            tooltip_lines.append("• MoneyDJ 榜單特性說明：")
            tooltip_lines.append("• MoneyDJ 分點買賣包含張數榜 (c=E) 與金額榜 (c=B)，均僅取前 50 名。")
            tooltip_lines.append("• 真實：事件進入張數榜，有真實張數。")
            tooltip_lines.append("• 估算：事件僅入金額榜，由收盤價精確估算張數。")
            tooltip_lines.append("• 不可用：事件僅入金額榜但無收盤價折算，張數未知 (不代表無交易，更非 0 交易)。")
            tooltip_lines.append("-" * 35)

            if getattr(signal, 'has_estimated_lots', False):
                tooltip_lines.append("注意：此期間包含歷史金額與股價折算之估計張數資料。")

            if hasattr(signal, 'sparkline_details') and signal.sparkline_details:
                tooltip_lines.append("近期每日主力淨進出明細 (不分週期)：")
                for d, val in signal.sparkline_details:
                    sign = "+" if val > 0 else ""
                    tooltip_lines.append(f"• {d}: {sign}{val:+,}張")
            if tooltip_lines:
                return "\n".join(tooltip_lines)

        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole) -> Any:
        if orientation == Qt.Horizontal and 0 <= section < len(self.headers):
            if role == Qt.ToolTipRole:
                if section == 0:
                    return _SCORE_DEFINITION
                if section == 3:
                    return _CONCENTRATION_DEFINITION
            if role == Qt.AccessibleTextRole:
                if section == 0:
                    return f"分數。{_SCORE_DEFINITION}"
                if section == 3:
                    return f"集中度。{_CONCENTRATION_DEFINITION}"
            if role in (Qt.DisplayRole, Qt.AccessibleTextRole, Qt.StatusTipRole):
                return self.headers[section]
        return None

    def get_signal_at(self, row: int) -> FlowSignalDTO:
        if 0 <= row < len(self.signals):
            return self.signals[row]
        return None

    def sort(self, column: int, order: Qt.SortOrder = Qt.AscendingOrder):
        """實作點擊欄位標頭時的排序邏輯"""
        self.layoutAboutToBeChanged.emit()
        reverse = (order == Qt.DescendingOrder)

        if column == 0:    # 分數
            self.signals.sort(key=lambda x: x.smart_money_score, reverse=reverse)
        elif column == 1:  # 股票
            self.signals.sort(key=lambda x: (x.stock_code, x.stock_name), reverse=reverse)
        elif column == 2:  # 淨量
            self.signals.sort(key=lambda x: x.aggregation.total_net_qty, reverse=reverse)
        elif column == 3:  # 集中度
            self.signals.sort(key=lambda x: x.branch_concentration, reverse=reverse)
        elif column == 4:
            self.signals.sort(
                key=lambda x: getattr(self.semantics_by_code.get(x.stock_code), "primary_state", ""),
                reverse=reverse,
            )

        self.layoutChanged.emit()


class StockBranchDetailTableModel(QAbstractTableModel):
    """個股分點明細保留整數張數，繪圖共用本次結果的零軸尺度。"""

    HEADERS = ("分點名稱", "買進張數", "賣出張數", "淨買賣超")
    QUANTITY_FIELDS = ("total_buy_qty", "total_sell_qty", "total_net_qty")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[BranchFlowAggregation] = []
        self.net_scale = 0
        self._sort_column = 3
        self._sort_order = Qt.SortOrder.DescendingOrder

    def set_rows(self, rows: Sequence[BranchFlowAggregation]) -> None:
        if not rows and not self.rows:
            return
        self.beginResetModel()
        self.rows = list(rows)
        self.net_scale = max(
            (abs(row.total_net_qty) for row in rows
             if row.usable_event_count > 0 and row.total_net_qty is not None), default=0,
        )
        self._sort_rows()
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.DisplayRole:
            return self.HEADERS[section] if 0 <= section < len(self.HEADERS) else None
        return None

    def get_row(self, index: QModelIndex) -> BranchFlowAggregation | None:
        if index.isValid() and 0 <= index.row() < len(self.rows):
            return self.rows[index.row()]
        return None

    def data(self, index, role=Qt.DisplayRole):
        row = self.get_row(index)
        if row is None:
            return None
        column = index.column()
        if role == Qt.TextAlignmentRole:
            alignment = Qt.AlignmentFlag.AlignLeft if column == 0 else Qt.AlignmentFlag.AlignRight
            return int(alignment | Qt.AlignmentFlag.AlignVCenter)
        if role == ROLE_NET_VOLUME and column == 3:
            net = self._quantity(row, column)
            return (net, self.net_scale) if net is not None else None
        if role not in (Qt.DisplayRole, Qt.AccessibleTextRole, Qt.ToolTipRole):
            return None
        if column == 0:
            return row.branch_display_name
        value = self._quantity(row, column)
        if value is None:
            return "張數未知" if column == 3 else "—"
        text = f"{value:+,}" if column == 3 and value else f"{value:,}"
        if not row.has_estimated_lots:
            return text
        return f"≈{text}" if role == Qt.DisplayRole and column < 3 else f"{text}（估）"

    def sort(self, column, order=Qt.SortOrder.AscendingOrder):
        if not 0 <= column < self.columnCount():
            return
        self._sort_column, self._sort_order = column, order
        if self.rows:
            self.beginResetModel()
            self._sort_rows()
            self.endResetModel()

    def _sort_rows(self) -> None:
        column = self._sort_column
        reverse = self._sort_order == Qt.SortOrder.DescendingOrder
        if column == 0:
            self.rows.sort(key=lambda row: row.branch_display_name, reverse=reverse)
            return
        known: list[tuple[int, BranchFlowAggregation]] = []
        unknown: list[BranchFlowAggregation] = []
        for row in self.rows:
            value = self._quantity(row, column)
            if value is None:
                unknown.append(row)
            else:
                known.append((value, row))
        known.sort(key=lambda item: item[0], reverse=reverse)
        self.rows[:] = [*(row for _, row in known), *unknown]

    def _quantity(self, row: BranchFlowAggregation, column: int) -> int | None:
        if row.usable_event_count <= 0:
            return None
        return getattr(row, self.QUANTITY_FIELDS[column - 1])
from collections import defaultdict

class BranchTrackerTableModel(QAbstractTableModel):
    """
    Branch Tracker Model: 讓 Branch 視角也能共用 TerminalScannerDelegate 渲染。
    動態將 BranchFlowAggregation 計算為 Intensity, Badges 與 Sparkline。
    """
    def __init__(self, aggregations: List[BranchFlowAggregation], parent=None):
        super().__init__(parent)
        # 依淨買賣超降序排序
        self.aggregations = sorted(aggregations, key=lambda x: x.total_net_qty, reverse=True)
        self.net_scale = max((abs(row.total_net_qty) for row in aggregations), default=0)
        self.headers = ["淨買賣超", "股票", "買進張數", "賣出張數", "信號", "近期趨勢"]

    def rowCount(self, parent=QModelIndex()) -> int:
        if parent.isValid(): return 0
        return len(self.aggregations)

    def columnCount(self, parent=QModelIndex()) -> int:
        if parent.isValid(): return 0
        return len(self.headers)

    @staticmethod
    def _branch_badges(agg: BranchFlowAggregation) -> list[str]:
        net = agg.total_net_qty
        if agg.unavailable_event_count and not agg.usable_event_count:
            return ["張數未知"]
        badges = ["買超" if net > 0 else "賣超" if net < 0 else "持平"]
        if abs(net) >= 1000:
            badges.append("強大 (STRONG)")
        elif abs(net) >= 500:
            badges.append("中等 (MED)")
        return badges

    def _accessible_cell_text(self, agg: BranchFlowAggregation, col: int) -> str:
        stock = f"{getattr(agg, 'stock_name', '')}（{getattr(agg, 'stock_code', '')}）"
        if col in (0, 2, 3) and agg.unavailable_event_count and not agg.usable_event_count:
            return "張數未知"
        if col == 0:
            return f"淨量：{_format_accessible_number(getattr(agg, 'total_net_qty', None))}"
        if col == 1:
            return f"股票：{stock}"
        if col == 2:
            return f"買進：{_format_accessible_number(getattr(agg, 'total_buy_qty', None))}"
        if col == 3:
            return f"賣出：{_format_accessible_number(getattr(agg, 'total_sell_qty', None))}"
        if col == 4:
            return f"信號：{_format_badges_accessible(self._branch_badges(agg))}"
        if col == 5:
            return (
                "近期趨勢："
                + _format_trend_accessible(
                    getattr(agg, "sparkline_details", ()),
                    getattr(agg, "sparkline_data", ()),
                )
            )
        return f"股票：{stock}"

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole) -> Any:
        if not index.isValid() or not (0 <= index.row() < len(self.aggregations)):
            return None

        agg = self.aggregations[index.row()]
        col = index.column()
        net = agg.total_net_qty

        # 動態計算 Intensity (-3 to 3)
        intensity = 0
        if net >= 1000: intensity = 3
        elif net >= 500: intensity = 2
        elif net >= 100: intensity = 1
        elif net <= -1000: intensity = -3
        elif net <= -500: intensity = -2
        elif net <= -100: intensity = -1

        if role == ROLE_INTENSITY:
            return intensity

        if role == ROLE_SPARKLINE:
            return agg.sparkline_data

        if role == ROLE_BADGES:
            return self._branch_badges(agg)

        quantity_unknown = agg.unavailable_event_count > 0 and agg.usable_event_count <= 0
        if role == ROLE_NET_VOLUME and col == 0:
            return None if quantity_unknown else (net, self.net_scale)

        if role == ROLE_SCORE:
            return min(abs(net) / 10, 100.0)

        if role in (Qt.AccessibleTextRole, Qt.StatusTipRole):
            return self._accessible_cell_text(agg, col)

        if role == Qt.DisplayRole:
            if quantity_unknown and col in (0, 2, 3):
                return "張數未知" if col == 0 else "—"
            if col == 0:
                return f"{net:+,}" if net else "0"
            elif col == 1:
                suffix = " (金額估算)" if getattr(agg, 'has_estimated_lots', False) else ""
                return f"{agg.stock_code}  {agg.stock_name}{suffix}"
            elif col == 2:
                return f"{agg.total_buy_qty:,}"
            elif col == 3:
                return f"{agg.total_sell_qty:,}"
            elif col == 4:
                return ""
            elif col == 5:
                return ""

        if role == Qt.TextAlignmentRole:
            if col in [0, 2, 3]:
                return int(Qt.AlignRight | Qt.AlignVCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)

        # -- 滑鼠懸浮提示 (ToolTip) --
        if role == Qt.ToolTipRole:
            tooltip_lines = [f"{agg.stock_name}（{agg.stock_code}）"]

            # 計算並顯示資料品質覆蓋率
            obs_cnt = getattr(agg, 'observed_event_count', 0)
            est_cnt = getattr(agg, 'estimated_event_count', 0)
            unavail_cnt = getattr(agg, 'unavailable_event_count', 0)
            tooltip_lines.append(
                _format_data_quality_coverage(obs_cnt, est_cnt, unavail_cnt)
            )

            tooltip_lines.append("• MoneyDJ 榜單特性說明：")
            tooltip_lines.append("• MoneyDJ 分點買賣包含張數榜 (c=E) 與金額榜 (c=B)，均僅取前 50 名。")
            tooltip_lines.append("• 真實：事件進入張數榜，有真實張數。")
            tooltip_lines.append("• 估算：事件僅入金額榜，由收盤價精確估算張數。")
            tooltip_lines.append("• 不可用：事件僅入金額榜但無收盤價折算，張數未知 (不代表無交易，更非 0 交易)。")
            tooltip_lines.append("-" * 35)

            if getattr(agg, 'has_estimated_lots', False):
                tooltip_lines.append("注意：此期間包含歷史金額與股價折算之估計張數資料。")

            if hasattr(agg, 'sparkline_details') and agg.sparkline_details:
                tooltip_lines.append("近期每日分點淨進出明細 (不分週期)：")
                for d, val in agg.sparkline_details:
                    sign = "+" if val > 0 else ""
                    tooltip_lines.append(f"• {d}: {sign}{val:+,}張")
            if tooltip_lines:
                return "\n".join(tooltip_lines)

        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole) -> Any:
        if orientation == Qt.Horizontal and role in (
            Qt.DisplayRole,
            Qt.AccessibleTextRole,
            Qt.StatusTipRole,
        ):
            if 0 <= section < len(self.headers):
                return self.headers[section]
        return None

    def sort(self, column: int, order: Qt.SortOrder = Qt.AscendingOrder):
        """實作分點追蹤表格點擊標頭排序"""
        self.layoutAboutToBeChanged.emit()
        reverse = (order == Qt.DescendingOrder)

        if column == 0:    # 淨量分數 (淨買賣超)
            self.aggregations.sort(key=lambda x: x.total_net_qty, reverse=reverse)
        elif column == 1:  # 股票
            self.aggregations.sort(key=lambda x: (x.stock_code, x.stock_name), reverse=reverse)
        elif column == 2:  # 買進
            self.aggregations.sort(key=lambda x: x.total_buy_qty, reverse=reverse)
        elif column == 3:  # 賣出
            self.aggregations.sort(key=lambda x: x.total_sell_qty, reverse=reverse)

        self.layoutChanged.emit()
