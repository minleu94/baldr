"""回測策略參數的型別化表單元件。"""

from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QSpinBox


def make_strategy_param_widget(name, info, parameter_display_names, add_choice_items, set_combo_raw_value):
    choices = []
    if isinstance(info, dict):
        kind = info.get("type", "float")
        value = info.get("default", 0)
        description = info.get("description") or name
        choices = info.get("choices", [])
    else:
        value = info
        description = name.replace("_", " ").title()
        if name == "threshold_mode":
            kind, choices = "choice", ["fixed", "quantile"]
        elif name == "quantile_method":
            kind, choices = "choice", ["nearest_rank"]
        else:
            kind = "int" if isinstance(value, int) else "float"
            if kind == "float":
                try:
                    value = float(value)
                except (ValueError, TypeError):
                    value = 0
    description = parameter_display_names.get(name, description)
    if kind == "choice":
        combo = QComboBox()
        add_choice_items(combo, name, choices)
        set_combo_raw_value(combo, value)
        return combo, description
    if kind == "int":
        integer = QSpinBox()
        if name in {"buy_quantile_bp", "sell_quantile_bp"}:
            integer.setRange(0, 10000)
        elif name == "quantile_warmup_observations":
            integer.setRange(60, 60)
        else:
            integer.setRange(0, 1000)
        integer.setValue(int(value))
        return integer, description
    decimal = QDoubleSpinBox()
    decimal.setRange(0, 1000)
    decimal.setDecimals(2)
    decimal.setValue(float(value))
    return decimal, description


_FIXED_THRESHOLD_PARAMS = ("buy_score", "sell_score")
_QUANTILE_THRESHOLD_PARAMS = (
    "buy_quantile_bp", "sell_quantile_bp", "quantile_warmup_observations", "quantile_method",
)


def update_strategy_threshold_visibility(widgets, labels, combo_raw_value):
    threshold = widgets.get("threshold_mode")
    if not threshold or not isinstance(threshold, QComboBox):
        return
    fixed = combo_raw_value(threshold) == "fixed"
    for names, visible in ((_FIXED_THRESHOLD_PARAMS, fixed), (_QUANTILE_THRESHOLD_PARAMS, not fixed)):
        for name in names:
            if name in widgets:
                widgets[name].setVisible(visible)
                labels[name].setVisible(visible)


def update_optimization_threshold_visibility(widgets, combo_raw_value):
    info = widgets.get("threshold_mode")
    if not info:
        return
    threshold = info.get("fixed")
    if not threshold or not isinstance(threshold, QComboBox):
        return
    fixed = combo_raw_value(threshold) == "fixed"
    for names, visible in ((_FIXED_THRESHOLD_PARAMS, fixed), (_QUANTILE_THRESHOLD_PARAMS, not fixed)):
        for name in names:
            if name in widgets and "row_widget" in widgets[name]:
                widgets[name]["row_widget"].setVisible(visible)
