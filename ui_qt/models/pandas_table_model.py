"""
Pandas DataFrame 的 Qt Model
提供排序、欄位隱藏、filter/search 等功能
"""

from collections.abc import Callable, Mapping
from decimal import Decimal, InvalidOperation
import math
from PySide6.QtCore import QAbstractTableModel, Qt, QModelIndex, Signal
from PySide6.QtGui import QColor
import pandas as pd
import numpy as np
from typing import Optional, List, Dict, Any
from ui_qt.theme import MIDNIGHT_ANALYST


class PandasTableModel(QAbstractTableModel):
    """Pandas DataFrame 的 Qt Model"""
    
    # 自定義信號
    dataChanged = Signal(QModelIndex, QModelIndex)  # 數據改變信號
    
    def __init__(
        self,
        dataframe: pd.DataFrame,
        parent=None,
        red_positive_columns: Optional[set[str]] = None,
        decimal_places_by_column: Optional[Mapping[str, int]] = None,
        market_direction_columns: Optional[set[str]] = None,
        market_direction_value_columns: Optional[Mapping[str, str]] = None,
        sort_key: Callable[[str, Any], Any] | None = None,
        color_numeric_by_default: bool = True,
    ):
        """初始化 Model
        
        Args:
            dataframe: 要顯示的 DataFrame
            parent: 父對象
            red_positive_columns: 數值為正但語意代表跌幅 / 風險時，需用紅色顯示的欄位
            market_direction_value_columns: 以指定的同列數值來源欄決定顯示欄方向色
        """
        super().__init__(parent)
        self._dataframe = dataframe.copy()
        self._original_dataframe = dataframe.copy()  # 保存原始數據用於重置
        self._sort_column = -1
        self._sort_order = Qt.AscendingOrder
        self._sort_key = sort_key
        self._color_numeric_by_default = color_numeric_by_default
        self._visible_columns = list(dataframe.columns)  # 可見欄位列表
        self._column_positions_by_name = self._build_column_positions(
            self._dataframe.columns
        )
        self._red_positive_columns = set(red_positive_columns or ())
        self._market_direction_columns = set(market_direction_columns or ())
        self._market_direction_value_columns = self._validated_market_direction_value_columns(
            dataframe,
            market_direction_value_columns,
        )
        self._market_direction_source_positions = (
            self._build_market_direction_source_positions()
        )
        self._refresh_visible_source_positions()
        self._decimal_places_by_column = self._validated_decimal_places(
            dataframe,
            decimal_places_by_column,
        )
        self._row_count = 0
        self._cached_columns: list[list[Any]] = []
        self._mutation_epoch = 0
        self._rebuild_column_cache()

    def _rebuild_column_cache(self) -> None:
        """快取各欄 Python 清單，避免 Qt paint/滾動期間重複透過 iloc 讀取儲存格。"""
        self._row_count = len(self._dataframe)
        self._cached_columns = [
            self._dataframe.iloc[:, idx].tolist()
            for idx in range(len(self._dataframe.columns))
        ]
        self._mutation_epoch += 1

    @staticmethod
    def _is_missing_value(value: Any) -> bool:
        if value is None:
            return True
        if isinstance(value, float):
            return math.isnan(value)
        if isinstance(value, (int, str, Decimal, list, tuple, np.ndarray)):
            return False
        try:
            return bool(pd.isna(value))
        except (TypeError, ValueError):
            return False

    def column_values(self, column_name: str) -> list[Any]:
        """回傳指定欄名的快取序列（唯讀用途，不複製整張 DataFrame）。"""
        positions = self._column_positions_by_name.get(column_name)
        if not positions:
            return []
        pos = positions[0]
        if 0 <= pos < len(self._cached_columns):
            return self._cached_columns[pos]
        return []

    @staticmethod
    def _build_column_positions(columns: Any) -> dict[object, tuple[int, ...]]:
        """一次建立欄名到來源位置的索引，支援重名欄位。"""

        positions_by_name: dict[object, list[int]] = {}
        for position, column_name in enumerate(columns):
            positions_by_name.setdefault(column_name, []).append(position)
        return {
            column_name: tuple(positions)
            for column_name, positions in positions_by_name.items()
        }

    def _refresh_visible_source_positions(self) -> None:
        """依可見欄位順序快取來源位置，重名欄沿用 occurrence 對應。"""

        occurrences: dict[object, int] = {}
        source_positions: list[int] = []
        for column_name in self._visible_columns:
            positions = self._column_positions_by_name.get(column_name, ())
            occurrence = occurrences.get(column_name, 0)
            if positions:
                source_positions.append(positions[min(occurrence, len(positions) - 1)])
                occurrences[column_name] = occurrence + 1
            else:
                source_positions.append(-1)
        self._visible_source_positions = tuple(source_positions)

    def _build_market_direction_source_positions(self) -> dict[str, int]:
        """快取方向色引用的同列數值欄，缺少來源欄時保留無色語意。"""

        source_positions: dict[str, int] = {}
        for display_column, value_column in self._market_direction_value_columns.items():
            positions = self._column_positions_by_name.get(value_column, ())
            if positions:
                source_positions[display_column] = positions[0]
        return source_positions

    @staticmethod
    def _validated_decimal_places(
        dataframe: pd.DataFrame,
        options: Optional[Mapping[str, int]],
    ) -> dict[str, int]:
        """驗證 opt-in 顯示精度；不接受 bool 精度或過長格式。"""

        if options is None:
            return {}
        if not isinstance(options, Mapping):
            raise TypeError("decimal_places_by_column 必須是欄名到精度的 mapping")

        validated: dict[str, int] = {}
        for column, places in options.items():
            if type(column) is not str or not column:
                raise TypeError("Decimal 顯示欄名必須是非空字串")
            if column not in dataframe.columns:
                raise ValueError(f"Decimal 顯示欄位不存在：{column}")
            if type(places) is not int:
                raise TypeError("Decimal 顯示精度必須是 int，且不可為 bool")
            if not 0 <= places <= 8:
                raise ValueError("Decimal 顯示精度必須介於 0 到 8")
            validated[column] = places
        return validated

    @staticmethod
    def _format_configured_decimal(value: object, places: int) -> str:
        """只將合法有限 Decimal／整數轉為顯示文字，不改變底層數值。"""

        if type(value) is Decimal:
            if not value.is_finite():
                return "未知"
            return format(value, f".{places}f")
        if type(value) is bool or isinstance(value, np.bool_):
            return "未知"
        if type(value) is int:
            return format(Decimal(value), f".{places}f")
        if isinstance(value, np.integer):
            return format(Decimal(int(value)), f".{places}f")
        return "未知"

    @staticmethod
    def _validated_market_direction_value_columns(
        dataframe: pd.DataFrame,
        options: Optional[Mapping[str, str]],
    ) -> dict[str, str]:
        """驗證方向色的顯示欄到同列原數值來源欄映射。"""

        if options is None:
            return {}
        if not isinstance(options, Mapping):
            raise TypeError("market_direction_value_columns 必須是欄名映射")
        validated: dict[str, str] = {}
        for display_column, value_column in options.items():
            if (
                type(display_column) is not str
                or not display_column
                or type(value_column) is not str
                or not value_column
            ):
                raise TypeError("方向色顯示欄與來源欄必須是非空字串")
            if display_column not in dataframe.columns:
                raise ValueError(f"方向色顯示欄位不存在：{display_column}")
            if value_column not in dataframe.columns:
                raise ValueError(f"方向色來源欄位不存在：{value_column}")
            validated[display_column] = value_column
        return validated

    @staticmethod
    def _market_direction_color(value: object) -> QColor | None:
        """只為有限的原生數值來源選市場方向色；未知值不著色。"""

        if isinstance(value, (bool, np.bool_)):
            return None
        if not isinstance(value, (int, float, Decimal, np.integer, np.floating)):
            return None
        try:
            finite = value.is_finite() if isinstance(value, Decimal) else math.isfinite(value)
            if not finite:
                return None
            if value > 0:
                return QColor(MIDNIGHT_ANALYST.market_up)
            if value < 0:
                return QColor(MIDNIGHT_ANALYST.market_down)
            return QColor(MIDNIGHT_ANALYST.market_flat)
        except (InvalidOperation, OverflowError, TypeError, ValueError):
            return None
    
    def rowCount(self, parent=QModelIndex()) -> int:
        """返回行數"""
        return self._row_count
    
    def columnCount(self, parent=QModelIndex()) -> int:
        """返回列數（只計算可見欄位）"""
        return len(self._visible_columns)
    
    def data(self, index: QModelIndex, role: int = Qt.DisplayRole) -> Any:
        """返回指定索引的數據"""
        if not index.isValid():
            return None
        
        row = index.row()
        col = index.column()
        
        # 檢查索引範圍
        if row < 0 or row >= self._row_count:
            return None
        if col < 0 or col >= len(self._visible_columns):
            return None
        
        try:
            source_column = self._visible_source_positions[col]
            if source_column < 0 or source_column >= len(self._cached_columns):
                return None
            col_name = self._visible_columns[col]
            value = self._cached_columns[source_column][row]
            
            if role in (Qt.DisplayRole, Qt.ToolTipRole):
                decimal_places = self._decimal_places_by_column.get(col_name)
                if decimal_places is not None:
                    if role == Qt.ToolTipRole:
                        return "" if value is None else str(value)
                    return self._format_configured_decimal(value, decimal_places)

                # 處理列表/數組類型（如 tags）
                if isinstance(value, (list, tuple, np.ndarray)):
                    if len(value) == 0:
                        return ""
                    # 將列表轉換為字符串
                    return ", ".join(str(v) for v in value)
                
                # 處理 NaN
                if self._is_missing_value(value):
                    return ""
                
                # 格式化數值
                if isinstance(value, (int, float)):
                    # 如果是小數，保留2位
                    if isinstance(value, float) and abs(value) < 1000:
                        return f"{value:.2f}"
                    else:
                        return str(value)
                
                return str(value)
            
            elif role == Qt.TextAlignmentRole:
                # 對齊方式
                # 跳過列表/數組類型，避免布爾判斷錯誤
                if isinstance(value, (list, tuple, np.ndarray)):
                    return Qt.AlignLeft | Qt.AlignVCenter
                
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    if not (isinstance(value, float) and math.isnan(value)):
                        return Qt.AlignRight | Qt.AlignVCenter
                return Qt.AlignLeft | Qt.AlignVCenter
            
            elif role == Qt.ForegroundRole:
                # 文字顏色（可根據數值正負設置顏色）
                # 跳過列表/數組類型，避免布爾判斷錯誤
                if isinstance(value, (list, tuple, np.ndarray)):
                    return None

                if col_name in self._market_direction_columns:
                    return self._market_direction_color(value)
                direction_source_column = self._market_direction_source_positions.get(
                    col_name
                )
                if direction_source_column is not None and 0 <= direction_source_column < len(self._cached_columns):
                    direction_value = self._cached_columns[direction_source_column][row]
                    return self._market_direction_color(direction_value)
                
                if self._color_numeric_by_default and isinstance(value, (int, float)) and not isinstance(value, bool):
                    if not (isinstance(value, float) and math.isnan(value)):
                        if col_name in self._red_positive_columns and value != 0:
                            return QColor(255, 68, 68)
                        if value > 0:
                            return QColor(0, 255, 136)  # 綠色（正數）
                        elif value < 0:
                            return QColor(255, 68, 68)   # 紅色（負數）
                
                return None
        except Exception as e:
            # 捕獲所有異常，避免程式崩潰
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"PandasTableModel.data 錯誤: {e}, row={row}, col={col}")
            return None
        
        return None
    
    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole) -> Any:
        """返回表頭數據"""
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            if orientation == Qt.Horizontal:
                # 表頭懸停也回傳同一個可見欄名，包含被截斷的長欄名。
                if 0 <= section < len(self._visible_columns):
                    return self._visible_columns[section]
            elif section >= 0:
                # 返回行號（從1開始）
                return str(section + 1)
        
        return None
    
    def sort(self, column: int, order: Qt.SortOrder = Qt.AscendingOrder):
        """排序"""
        if column < 0 or column >= len(self._visible_columns):
            return
        
        col_name = self._visible_columns[column]
        
        # 檢查欄位是否存在
        if col_name not in self._dataframe.columns:
            return
        
        self._sort_column = column
        self._sort_order = order
        
        # 執行排序
        ascending = (order == Qt.AscendingOrder)
        sort_key = self._sort_key
        self._dataframe = self._dataframe.sort_values(
            by=col_name,
            ascending=ascending,
            na_position="last",
            kind="stable" if sort_key is not None else "quicksort",
            key=(lambda values: values.map(lambda value: sort_key(str(col_name), value)))
            if sort_key is not None else None,
        ).reset_index(drop=True)
        self._rebuild_column_cache()
        
        # 發送數據改變信號
        self.layoutChanged.emit()
    
    def setDataFrame(self, dataframe: pd.DataFrame):
        """更新 DataFrame"""
        self.beginResetModel()
        self._dataframe = dataframe.copy()
        self._original_dataframe = dataframe.copy()
        # 保持可見欄位（如果新 DataFrame 有這些欄位）
        self._visible_columns = [col for col in self._visible_columns if col in dataframe.columns]
        if not self._visible_columns:
            self._visible_columns = list(dataframe.columns)
        self._column_positions_by_name = self._build_column_positions(
            self._dataframe.columns
        )
        self._market_direction_source_positions = (
            self._build_market_direction_source_positions()
        )
        self._refresh_visible_source_positions()
        self._rebuild_column_cache()
        self.endResetModel()
    
    def getDataFrame(self) -> pd.DataFrame:
        """獲取當前 DataFrame"""
        return self._dataframe.copy()
    
    def setVisibleColumns(self, columns: List[str]):
        """設置可見欄位"""
        # 只保留 DataFrame 中存在的欄位
        valid_columns = [col for col in columns if col in self._dataframe.columns]
        if valid_columns:
            self.beginResetModel()
            self._visible_columns = valid_columns
            self._refresh_visible_source_positions()
            self.endResetModel()
    
    def getVisibleColumns(self) -> List[str]:
        """獲取可見欄位列表"""
        return self._visible_columns.copy()
    
    def filter(self, column: str, value: str):
        """過濾數據（簡單的字符串匹配）"""
        if column not in self._dataframe.columns:
            return
        
        if not value:
            # 重置為原始數據
            self.setDataFrame(self._original_dataframe)
            return
        
        # 過濾
        mask = self._dataframe[column].astype(str).str.contains(value, case=False, na=False)
        filtered_df = self._original_dataframe[mask].copy()
        self.setDataFrame(filtered_df)
    
    def resetFilter(self):
        """重置過濾"""
        self.setDataFrame(self._original_dataframe)


