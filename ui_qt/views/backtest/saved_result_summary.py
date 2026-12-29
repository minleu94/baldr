"""已保存單股回測的唯讀績效摘要呈現。"""

from datetime import datetime
from decimal import Decimal

import pandas as pd


def format_saved_result_summary(run_data, run_id, saved_backtest_metric_projection):
    # 顯示摘要
    contract_declared, contract_metrics = saved_backtest_metric_projection(run_data)
    metric_source = contract_metrics if contract_declared else run_data
    if metric_source is None:
        metric_source = {}

    def saved_number(key: str, *, percent: bool = False) -> str:
        value = metric_source.get(key)
        if value is None:
            return "未知"
        try:
            number = Decimal(str(value))
            if not number.is_finite():
                return "未知"
            return f"{number * Decimal('100'):.2f}%" if percent else f"{number:.2f}"
        except (ValueError, ArithmeticError):
            return "未知"

    pair_count = metric_source.get("total_trades")
    if type(pair_count) is not int or pair_count < 0:
        pair_count = None
    summary_lines = [
        f"執行名稱: {run_data.get('run_name', '')}",
        f"Registry run：{run_id}",
        f"股票代號: {run_data.get('stock_code', '')}",
        f"日期範圍: {run_data.get('start_date', '')} ~ {run_data.get('end_date', '')}",
        f"策略: {run_data.get('strategy_id', '')}",
        "",
        "=== 績效摘要 ===",
        f"總報酬率: {saved_number('total_return', percent=True)}",
        f"年化報酬率: {saved_number('annual_return', percent=True)}",
        f"夏普比率: {saved_number('sharpe_ratio')}",
        f"最大回撤: {saved_number('max_drawdown', percent=True)}",
        f"勝率: {saved_number('win_rate', percent=True)}",
        f"總交易次數: {pair_count if pair_count is not None else '未知'}（已完成進出場配對）",
    ]
    saved_trades = run_data.get('trade_list')
    saved_detail_rows = len(saved_trades) if isinstance(saved_trades, pd.DataFrame) else None
    summary_lines.append(
        "同一保存 run｜完成進出場配對數："
        f"{pair_count if pair_count is not None else '未提供'}；"
        "實際成交筆數：此歷史紀錄未提供；"
        f"交易明細列數：{saved_detail_rows if saved_detail_rows is not None else '未提供'}；"
        "期末持股：此歷史紀錄未提供。"
    )
    if saved_detail_rows is not None and pair_count is not None and saved_detail_rows != pair_count:
        summary_lines.append("⚠ 保存的完成配對數與交易明細列數不一致；暫勿依明細判讀。")
    if pair_count == 0:
        summary_lines.append("尚無已完成交易；配對數為 0 不代表沒有成交或期末沒有持股。")

    return "\n".join(summary_lines)


def project_legacy_history_page(runs, page_index, has_older):
    """投影舊回測列表，不修改保存的資料與分頁游標。"""
    entries = []
    for run in runs:
        run_name = run.get("run_name", "")
        stock_code = run.get("stock_code", "")
        strategy_id = run.get("strategy_id", "")
        created_at = str(run.get("created_at") or "")
        try:
            date_str = datetime.fromisoformat(created_at.replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M")
        except (ValueError, TypeError):
            date_str = created_at[:16] if created_at else "保存時間未提供"
        entries.append((f"{run_name} | {stock_code} | {strategy_id} | {date_str}", run.get("run_id")))
    page_number = page_index + 1
    older_text = "尚有較舊結果" if has_older else "已到最舊結果"
    if not runs and page_number == 1:
        scope = "目前沒有保存的 legacy 回測結果"
    elif not runs:
        scope = "此頁沒有結果；請返回前一頁"
    else:
        scope = f"第 {page_number} 頁｜本頁 {len(runs)} 筆｜{older_text}"
    return entries, scope
