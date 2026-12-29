"""回測策略最佳化參數表單。"""

import logging
from typing import Any, Callable

from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QSpinBox, QWidget,
)


def update_optimization_params_form(
    layout: Any, group: Any, strategy_combo: Any, display_names: dict,
    registry: Any, logger: logging.Logger, reset_widgets: Callable,
    add_choice_items: Callable, set_combo_raw_value: Callable,
    threshold_changed: Callable, draft_changed: Callable,
) -> None:
    # 檢查參數最佳化區塊是否勾選
    # 如果沒有勾選，不更新參數最佳化表單
    if group is not None and not group.isChecked():
        # 如果沒有勾選，清空表單但不顯示提示
        while layout.count():
            child = layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()
        widgets = reset_widgets()
        return

    # 清除舊的參數控件
    while layout.count():
        child = layout.takeAt(0)
        if child.widget():
            child.widget().deleteLater()

    widgets = reset_widgets()

    # 獲取當前策略的參數
    strategy_id = strategy_combo.currentData()
    if not strategy_id:
        # 如果沒有選擇策略，顯示提示標籤
        hint_label = QLabel("請先選擇策略，參數範圍設定將自動顯示")
        hint_label.setStyleSheet("color: #888; font-style: italic;")
        layout.addRow(hint_label)
        return

    try:
        strategies = registry.list_strategies()
        info = strategies.get(strategy_id, {})

        # 處理 StrategyMeta 對象或字典（與 _on_strategy_changed 使用相同的邏輯）
        params = {}
        if isinstance(info, dict):
            # 統一參數讀取邏輯：優先讀取 params（baseline 格式），再讀取 default_params（StrategyMeta 格式）
            params = info.get('params', {})
            if not params:
                params = info.get('default_params', {})
        else:
            # StrategyMeta 對象
            params = getattr(info, 'default_params', {})

        # 如果 params 為空，嘗試從策略的 get_meta 獲取（直接從執行器類別獲取）
        if not params:
            meta = registry.get_strategy_meta(strategy_id)
            if meta is not None:
                if isinstance(meta, dict):
                    # baseline 策略格式：params 在 'params' 鍵下
                    params = meta.get('params', {})
                    # 如果還是沒有，嘗試 default_params
                    if not params:
                        params = meta.get('default_params', {})
                else:
                    # StrategyMeta 對象格式
                    params = getattr(meta, 'default_params', {})

        # 調試：確保參數被正確讀取
        if params:
            logger.info("[BacktestView] 參數最佳化：成功讀取到 {len(params)} 個參數: {list(params.keys())}")

        # 調試：打印參數信息（僅在開發時使用）
        if not params:
            logger.warning("[BacktestView] 警告：策略 {strategy_id} 沒有找到參數定義")
            logger.info("[BacktestView] info 類型: {type(info)}")
            if isinstance(info, dict):
                logger.info("[BacktestView] info keys: {list(info.keys())}")
                logger.info("[BacktestView] info['params']: {info.get('params', 'NOT FOUND')}")
                logger.info("[BacktestView] info['default_params']: {info.get('default_params', 'NOT FOUND')}")
            # 嘗試直接從執行器獲取
            meta = registry.get_strategy_meta(strategy_id)
            if meta is not None:
                logger.info("[BacktestView] 嘗試直接從執行器獲取...")
                logger.info("[BacktestView] get_meta() 返回類型: {type(meta)}")
                if isinstance(meta, dict):
                    logger.info("[BacktestView] meta keys: {list(meta.keys())}")
                    logger.info("[BacktestView] meta['params']: {meta.get('params', 'NOT FOUND')}")
                elif hasattr(meta, 'default_params'):
                    logger.info("[BacktestView] meta.default_params: {meta.default_params}")

        # 調試：確保參數被正確讀取
        if params:
            logger.info("[BacktestView] 成功讀取到 {len(params)} 個參數: {list(params.keys())}")

        # 為每個參數創建範圍設定控件
        logger.info("[BacktestView] 開始創建參數控件，共 {len(params)} 個參數")
        for param_name, param_info in params.items():
            logger.info("[BacktestView] 處理參數: {param_name}, 類型: {type(param_info)}, 值: {param_info}")
            choices = []
            if isinstance(param_info, dict):
                param_type = param_info.get('type', 'float')
                default_value = param_info.get('default', 0)
                description = param_info.get('description', param_name) or param_name
                choices = param_info.get('choices', [])
            else:
                # 簡單值格式，推斷類型
                default_value = param_info
                if param_name == 'threshold_mode':
                    param_type = 'choice'
                    choices = ['fixed', 'quantile']
                elif param_name == 'quantile_method':
                    param_type = 'choice'
                    choices = ['nearest_rank']
                elif isinstance(default_value, int):
                    param_type = 'int'
                elif isinstance(default_value, float):
                    param_type = 'float'
                else:
                    param_type = 'float'  # 預設為 float
                    try:
                        default_value = float(default_value)
                    except (ValueError, TypeError):
                        default_value = 0
                # 生成描述（使用參數名稱）
                description = param_name.replace('_', ' ').title()

            # 優先使用對照表中的繁體中文名稱
            if param_name in display_names:
                description = display_names[param_name]

            # 創建行容器 widget，以便於整行顯示/隱藏
            row_widget = QWidget()
            row_widget.setMinimumWidth(420)
            range_row = QHBoxLayout(row_widget)
            range_row.setContentsMargins(0, 0, 0, 0)
            range_row.setSpacing(6)

            # 參數名稱標籤
            label = QLabel(description + ":")
            label.setFixedWidth(104)
            range_row.addWidget(label)

            # 模式選擇（固定值/範圍）
            mode_combo = QComboBox()
            is_fixed_only = (
                param_type == 'choice'
                or param_name == 'quantile_warmup_observations'
            )
            if is_fixed_only:
                mode_combo.addItems(["固定值"])
                mode_combo.setEnabled(False)
            else:
                mode_combo.addItems(["固定值", "範圍"])
            mode_combo.setCurrentText("固定值")
            mode_combo.setMaximumWidth(80)
            range_row.addWidget(mode_combo)

            # 固定值輸入
            if param_type == 'choice':
                fixed_widget = QComboBox()
                add_choice_items(fixed_widget, param_name, choices)
                set_combo_raw_value(fixed_widget, default_value)
                if param_name == 'threshold_mode':
                    fixed_widget.currentIndexChanged.connect(
                        lambda _idx=False: threshold_changed()
                    )
            elif param_type == 'int':
                fixed_widget = QSpinBox()
                if param_name in {'buy_quantile_bp', 'sell_quantile_bp'}:
                    fixed_widget.setRange(0, 10000)
                elif param_name == 'quantile_warmup_observations':
                    fixed_widget.setRange(60, 60)
                else:
                    fixed_widget.setRange(0, 1000)
                fixed_widget.setValue(int(default_value))
            else:
                fixed_widget = QDoubleSpinBox()
                fixed_widget.setRange(0, 1000)
                fixed_widget.setValue(float(default_value))
                fixed_widget.setDecimals(2)

            # 範圍輸入（初始隱藏）
            range_widget = QWidget()
            range_widget.setMinimumWidth(300)
            range_layout = QHBoxLayout(range_widget)
            range_layout.setContentsMargins(0, 0, 0, 0)

            if param_type == 'choice':
                min_widget = QDoubleSpinBox()
                max_widget = QDoubleSpinBox()
                step_widget = QDoubleSpinBox()
                min_widget.setValue(0.0)
                max_widget.setValue(0.0)
                step_widget.setValue(0.0)
            elif param_type == 'int':
                min_widget = QSpinBox()
                max_widget = QSpinBox()
                step_widget = QSpinBox()
                if param_name in {'buy_quantile_bp', 'sell_quantile_bp'}:
                    min_widget.setRange(0, 10000)
                    max_widget.setRange(0, 10000)
                    step_widget.setRange(1, 10000)
                    min_widget.setValue(max(0, int(default_value) - 1000))
                    max_widget.setValue(min(10000, int(default_value) + 1000))
                    step_widget.setValue(100)
                elif param_name == 'quantile_warmup_observations':
                    min_widget.setRange(60, 60)
                    max_widget.setRange(60, 60)
                    step_widget.setRange(1, 1)
                    min_widget.setValue(60)
                    max_widget.setValue(60)
                    step_widget.setValue(1)
                else:
                    min_widget.setRange(0, 1000)
                    max_widget.setRange(0, 1000)
                    step_widget.setRange(1, 100)
                    min_widget.setValue(max(0, int(default_value) - 10))
                    max_widget.setValue(int(default_value) + 10)
                    step_widget.setValue(1)
            else:
                min_widget = QDoubleSpinBox()
                max_widget = QDoubleSpinBox()
                step_widget = QDoubleSpinBox()
                min_widget.setRange(0, 1000)
                max_widget.setRange(0, 1000)
                step_widget.setRange(0.1, 100)
                min_widget.setDecimals(2)
                max_widget.setDecimals(2)
                step_widget.setDecimals(2)
                min_widget.setValue(max(0.0, float(default_value) - 10))
                max_widget.setValue(float(default_value) + 10)
                step_widget.setValue(1.0)

            range_layout.addWidget(QLabel("最小:"))
            range_layout.addWidget(min_widget)
            range_layout.addWidget(QLabel("最大:"))
            range_layout.addWidget(max_widget)
            range_layout.addWidget(QLabel("步長:"))
            range_layout.addWidget(step_widget)

            # 使用容器 widget 來切換顯示（避免布局問題）
            container_widget = QWidget()
            container_layout = QHBoxLayout(container_widget)
            container_layout.setContentsMargins(0, 0, 0, 0)
            container_layout.setSpacing(5)

            # 將兩個 widget 都添加到容器中
            container_layout.addWidget(fixed_widget)
            container_layout.addWidget(range_widget)

            # 切換顯示（使用 lambda 確保閉包正確綁定）
            def make_mode_changed_handler(fixed, range_w, container):
                def handler(mode):
                    if mode == "固定值":
                        fixed.show()
                        range_w.hide()
                    else:  # 範圍
                        fixed.hide()
                        range_w.show()
                    # 強制更新布局
                    container.update()
                    container.updateGeometry()
                    # 強制父布局更新
                    if container.parent():
                        container.parent().update()
                return handler

            on_mode_changed = make_mode_changed_handler(fixed_widget, range_widget, container_widget)
            mode_combo.currentTextChanged.connect(on_mode_changed)
            mode_combo.currentIndexChanged.connect(lambda _index: draft_changed())
            if isinstance(fixed_widget, QComboBox):
                fixed_widget.currentIndexChanged.connect(lambda _index: draft_changed())
            else:
                fixed_widget.valueChanged.connect(lambda _value: draft_changed())
            for control in (min_widget, max_widget, step_widget):
                control.valueChanged.connect(lambda _value: draft_changed())
            # 初始化：顯示固定值，隱藏範圍
            on_mode_changed("固定值")

            range_row.addWidget(container_widget)
            range_row.addStretch()

            layout.addRow(row_widget)

            # 保存控件引用
            widgets[param_name] = {
                'mode': mode_combo,
                'fixed': fixed_widget,
                'min': min_widget,
                'max': max_widget,
                'step': step_widget,
                'type': param_type,
                'row_widget': row_widget,
                'range': range_widget
            }

        # 如果沒有參數，顯示提示
        if not widgets:
            logger.warning("[BacktestView] 警告：參數讀取成功但控件未創建，params: {params}")
            hint_label = QLabel("此策略沒有可最佳化的參數")
            hint_label.setStyleSheet("color: #888; font-style: italic;")
            layout.addRow(hint_label)
        else:
            logger.info("[BacktestView] 成功創建 {len(self.optimization_param_widgets)} 個參數控件")
            # 觸發一次最佳化面板門檻模式切換
            threshold_changed()
    except Exception as e:
        import traceback
        logger.info("[BacktestView] 更新最佳化參數表單失敗: {e}")
        logger.error(traceback.format_exc())


def collect_optimization_parameters(widgets_by_name, combo_raw_value):
    """保留固定值與掃描邊界，不根據顯示文字改寫 choice 的原值。"""
    from app_module.optimizer_service import ParamRange

    param_ranges = {}
    base_params = {}
    for name, widgets in widgets_by_name.items():
        if widgets["mode"].currentText() == "固定值":
            fixed = widgets["fixed"]
            base_params[name] = combo_raw_value(fixed) if isinstance(fixed, QComboBox) else fixed.value()
        else:
            kind = "int" if widgets["type"] == "int" else "float"
            param_ranges[name] = ParamRange(
                name=name, type=kind, values=[], min=widgets["min"].value(),
                max=widgets["max"].value(), step=widgets["step"].value(),
            )
    return param_ranges, base_params
