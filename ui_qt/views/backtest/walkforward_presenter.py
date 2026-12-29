"""Train/Test 與 Walk-forward 結果投影與摘要。"""

import pandas as pd


def format_train_test_summary(train_report, test_report, build_train_test_reliability_notice):
    # 顯示結果
    summary_lines = [
        "=== Train-Test Split 驗證結果 ===",
        "",
        "【訓練集】",
        f"總報酬率: {train_report.total_return * 100:.2f}%",
        f"年化報酬率: {train_report.annual_return * 100:.2f}%",
        f"夏普比率: {train_report.sharpe_ratio:.2f}",
        f"最大回撤: {train_report.max_drawdown * 100:.2f}%",
        f"勝率: {train_report.win_rate * 100:.2f}%",
        "",
        "【測試集】",
        f"總報酬率: {test_report.total_return * 100:.2f}%",
        f"年化報酬率: {test_report.annual_return * 100:.2f}%",
        f"夏普比率: {test_report.sharpe_ratio:.2f}",
        f"最大回撤: {test_report.max_drawdown * 100:.2f}%",
        f"勝率: {test_report.win_rate * 100:.2f}%",
        "",
        "【退化分析】",
    ]

    # 計算退化程度
    train_sharpe = train_report.sharpe_ratio if train_report.sharpe_ratio != 0 else 0.01
    test_sharpe = test_report.sharpe_ratio
    degradation = (test_sharpe - train_sharpe) / abs(train_sharpe) * 100 if train_sharpe != 0 else 0

    summary_lines.append(f"夏普比率退化: {degradation:.2f}%")

    if degradation > -20:
        summary_lines.append("✓ 策略穩定性良好（退化 < 20%）")
    elif degradation > -50:
        summary_lines.append("⚠ 策略穩定性一般（退化 20-50%）")
    else:
        summary_lines.append("✗ 策略可能過擬合（退化 > 50%）")

    reliability_notice = build_train_test_reliability_notice(
        train_report,
        test_report,
    )
    summary_lines.extend(["", reliability_notice.message])

    return "\n".join(summary_lines)

def build_walkforward_frame(results):
    # 建立結果表格
    wf_data = []
    for r in results:
        wf_data.append({
            'Fold': len(wf_data) + 1,
            '訓練期': f"{r.train_period[0]} ~ {r.train_period[1]}",
            '測試期': f"{r.test_period[0]} ~ {r.test_period[1]}",
            '訓練Sharpe': r.train_metrics.get('sharpe_ratio'),
            '測試Sharpe': r.test_metrics.get('sharpe_ratio'),
            '退化%': r.degradation * 100 if r.degradation is not None else None,
            '測試報酬率%': (
                r.test_metrics['total_return'] * 100 if r.test_metrics.get('total_return') is not None else None
            ),
        })

    wf_df = pd.DataFrame(wf_data)
    return wf_df

def format_walkforward_summary(results, summary, build_walkforward_reliability_notice):
    # 顯示摘要
    summary_lines = [
        "=== Walk-forward 驗證結果 ===",
        f"總 Fold 數: {summary.get('total_folds', 0)}",
        f"平均訓練 Sharpe: {summary.get('avg_train_sharpe', 0):.2f}",
        f"平均測試 Sharpe: {summary.get('avg_test_sharpe', 0):.2f}",
        f"平均退化: {summary.get('avg_degradation', 0) * 100:.1f}%",
        f"一致性: {summary.get('consistency', 0) * 100:.1f}%",
        "",
        "詳細結果請查看交易明細表格"
    ]

    reliability_notice = build_walkforward_reliability_notice(
        results,
        summary,
    )
    summary_lines.extend(["", reliability_notice.message])

    return "\n".join(summary_lines)
