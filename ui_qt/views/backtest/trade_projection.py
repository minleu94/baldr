"""回測交易列的顯示與持倉匯入資料投影。"""

from collections.abc import Callable, Mapping
from typing import Any

import pandas as pd


def project_trade_row(
    df: pd.DataFrame, row: int, run_params: Mapping[str, Any] | None,
    fallback_code: Callable[[], str], today: Callable[[], str],
) -> tuple[dict, str, str, str, float, float, str, list[str], bool]:
    row_data = df.iloc[row].to_dict()
    # 欄位提取
    stock_code = ""
    for col in ['stock_code', '證券代號', '代號', '股號']:
        if col in df.columns:
            stock_code = str(df.iloc[row].get(col, ''))
            break
    if not stock_code and run_params:
        stock_code = str(run_params.get("stock_code", "")).strip()
    if not stock_code:
        stock_code = fallback_code()

    stock_name = ""
    for col in ['stock_name', '證券名稱', '名稱', '股名']:
        if col in df.columns:
            stock_name = str(df.iloc[row].get(col, ''))
            break
    if not stock_name:
        stock_name = stock_code

    side = "buy"
    for col in ['side', '買賣', '交易別']:
        if col in df.columns:
            val = str(df.iloc[row].get(col, '')).lower()
            if 'sell' in val or '賣' in val:
                side = "sell"
            break

    unparsed_fields: list[str] = []
    price = 0.0
    price_found = False
    for col in ['price', '價格', '單價', '成交價', '進場價格']:
        if col in df.columns:
            raw_price = df.iloc[row].get(col)
            if raw_price not in (None, "") and not pd.isna(raw_price):
                try:
                    price = float(raw_price)
                    price_found = True
                    break
                except (TypeError, ValueError):
                    pass
    if not price_found:
        unparsed_fields.append("價格")

    qty = 0.0
    qty_found = False
    for col in ['quantity', 'qty', '數量', '交易股數', '股數']:
        if col in df.columns:
            raw_qty = df.iloc[row].get(col)
            if raw_qty not in (None, "") and not pd.isna(raw_qty):
                try:
                    qty = float(raw_qty)
                    qty_found = True
                    break
                except (TypeError, ValueError):
                    pass
    if not qty_found:
        unparsed_fields.append("股數")

    trade_date = today()
    date_found = False
    for col in ['date', '日期', '交易日期', '進場日期']:
        if col in df.columns:
            val = str(df.iloc[row].get(col, '') or '').strip()
            if len(val) >= 10:
                trade_date = val[:10]
                date_found = True
                break
    if not date_found:
        unparsed_fields.append("交易日期")

    for key, value in [
        ("證券代號", stock_code),
        ("證券名稱", stock_name),
        ("買賣", "賣出" if side == "sell" else "買入"),
        ("交易日期", trade_date),
        ("價格", price),
        ("交易股數", qty),
    ]:
        if value not in ("", None) and (key not in row_data or row_data.get(key) in ("", None)):
            row_data[key] = value

    # 檢查是否為強制平倉
    is_forced_liquidation = False
    for val in row_data.values():
        if isinstance(val, str) and "強制平倉" in val:
            is_forced_liquidation = True
            break

    return (row_data, stock_code, stock_name, side, price, qty, trade_date,
            unparsed_fields, is_forced_liquidation)
