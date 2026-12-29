"""批次回測整體統計的只讀文字呈現。"""


def format_batch_stats(batch_result):
    stats = batch_result.overall_stats

    total_stocks = int(stats.get('total_stocks', 0) or 0)
    successful_stocks = int(stats.get('successful_stocks', 0) or 0)
    failed_stocks = int(
        stats.get('failed_stocks', max(total_stocks - successful_stocks, 0)) or 0
    )
    no_trade_stocks = int(stats.get('no_trade_stocks', 0) or 0)
    profitable_stocks = int(stats.get('profitable_stocks', 0) or 0)
    coverage = float(stats.get('coverage_bp', 0) or 0) / 10000.0
    if not coverage and total_stocks:
        coverage = successful_stocks / total_stocks
    profitable_rate = float(stats.get('profitable_rate_bp', 0) or 0) / 10000.0
    if not profitable_rate and successful_stocks:
        profitable_rate = profitable_stocks / successful_stocks
    stock_results = getattr(batch_result, "stock_results", None) or []
    cagr_sample_count = int(
        stats.get(
            'cagr_sample_count',
            sum(1 for result in stock_results if result.success and result.cagr is not None),
        )
        or 0
    )
    mdd_sample_count = int(
        stats.get(
            'mdd_sample_count',
            sum(1 for result in stock_results if result.success and result.mdd is not None),
        )
        or 0
    )
    cagr_median_text = (
        f"{stats.get('cagr_median', 0) * 100:.2f}%"
        if cagr_sample_count > 0 else "未知"
    )
    mdd_median_text = (
        f"{stats.get('mdd_median', 0) * 100:.2f}%"
        if mdd_sample_count > 0 else "未知"
    )
    stats_lines = [
        f"總標的數: {total_stocks} 檔",
        f"有效回測: {successful_stocks} 檔",
        f"Coverage（有效回測 / 總標的）: {coverage * 100:.1f}%",
        f"失敗／無交易: {failed_stocks} 檔（其中無交易 {no_trade_stocks} 檔）",
        f"獲利標的 / 有效回測: {profitable_stocks} / {successful_stocks}（{profitable_rate * 100:.1f}%；不是交易筆勝率）",
        f"CAGR 中位數（有效且有 CAGR，n={cagr_sample_count}）: {cagr_median_text}",
        f"MDD 中位數（有效且有 MDD，n={mdd_sample_count}）: {mdd_median_text}",
    ]

    return "\n".join(stats_lines)
