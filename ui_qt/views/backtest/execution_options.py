"""從回測表單讀取單股與批次共用的執行選項。"""


def read_trade_options(capital, fee, slippage, execution_price, stop_mode, stop_loss, take_profit, stop_loss_atr, take_profit_atr):
    capital_value = capital.value()
    fee_value = fee.value()
    slippage_value = slippage.value()
    execution_price_text = execution_price.currentText()
    price = "next_open" if "next_open" in execution_price_text else "close"
    if stop_mode.currentText() == "百分比模式":
        loss = stop_loss().value() / 100.0 if stop_loss().value() > 0 else None
        profit = take_profit().value() / 100.0 if take_profit().value() > 0 else None
        loss_atr = profit_atr = None
    else:
        loss = profit = None
        loss_atr = stop_loss_atr().value() if stop_loss_atr().value() > 0 else None
        profit_atr = take_profit_atr().value() if take_profit_atr().value() > 0 else None
    return {
        "capital": capital_value, "fee_bps": fee_value, "slippage_bps": slippage_value,
        "execution_price": price, "stop_loss_pct": loss, "take_profit_pct": profit,
        "stop_loss_atr_mult": loss_atr, "take_profit_atr_mult": profit_atr,
    }


def read_position_options(sizing, fixed_amount, risk_pct, enable_limit, enable_volume, max_participation, max_positions, position_sizing, allow_pyramid, allow_reentry, cooldown):
    sizing_map = {"全倉": "all_in", "固定金額": "fixed_amount", "風險百分比": "risk_based"}
    sizing_mode = sizing_map.get(sizing.currentText(), "all_in")
    fixed = fixed_amount().value() if sizing_mode == "fixed_amount" else None
    risk = risk_pct().value() / 100.0 if sizing_mode == "risk_based" else None
    limit = enable_limit.isChecked()
    volume = enable_volume.isChecked()
    participation = max_participation.value() / 100.0
    positions = max_positions.value() if max_positions.value() > 0 else None
    position_map = {"等權重": "equal_weight", "分數加權": "score_weight", "波動調整": "volatility_adjusted"}
    position_mode = position_map.get(position_sizing.currentText(), "equal_weight")
    pyramid = allow_pyramid.isChecked()
    reentry = allow_reentry.isChecked()
    cooldown_days = cooldown().value() if reentry else 0
    return {
        "sizing_mode": sizing_mode, "fixed_amount": fixed, "risk_pct": risk,
        "enable_limit": limit, "enable_volume": volume, "max_participation": participation,
        "max_positions": positions, "position_sizing": position_mode,
        "allow_pyramid": pyramid, "allow_reentry": reentry, "reentry_cooldown_days": cooldown_days,
    }
