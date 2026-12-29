"""單股回測執行觀測與診斷摘要的呈現。"""

from decimal import Decimal

import pandas as pd


def build_execution_summary(report, summary, set_execution_status):
    # 診斷指引與建議
    guides = []

    # 完成配對、實際成交與期末持股各讀原觀測；未知不能補成零。
    execution = report.details.get('execution_summary')
    fill_count = execution.get('trade_count') if isinstance(execution, dict) else None
    if type(fill_count) is not int or fill_count < 0:
        fill_count = None
    terminal_position = report.details.get('terminal_position')
    if type(terminal_position) is not int or terminal_position < 0:
        terminal_position = None
    if fill_count == 0:
        exec_diags = report.details.get('execution_diagnostics') or []
        lot_blocked = [
            d for d in exec_diags
            if isinstance(d, dict) and d.get("reason") in ("insufficient_cash_for_lot", "lot_size_limited", "zero_requested_shares")
        ]
        if lot_blocked:
            set_execution_status(
                "回測完成｜實際成交 0 筆（買進訊號曾觸發，但本金不足以買進 1 交易單位；建議改用「零股（1 股）」或調高初始資金）"
            )
        else:
            set_execution_status(
                "回測完成｜實際成交 0 筆（不是程式錯誤：這段期間策略沒有觸發買進訊號，原因見「實驗摘要」診斷）"
            )
    elif fill_count is None:
        set_execution_status("回測完成｜原結果部分欄位未提供（含成交筆數）")
    else:
        set_execution_status("回測完成｜顯示原始結果")
    trade_list_for_observation = report.details.get('trade_list')
    detail_rows = len(trade_list_for_observation) if isinstance(trade_list_for_observation, pd.DataFrame) else None
    observations = (
        f"當次執行觀測｜實際成交筆數：{fill_count if fill_count is not None else '未提供'}；"
        f"交易明細列數：{detail_rows if detail_rows is not None else '未提供'}；"
        f"期末持股：{str(terminal_position) + ' 股' if terminal_position is not None else '未提供'}。\n"
    )
    summary = observations + "\n" + summary
    if detail_rows is not None and detail_rows != report.total_trades:
        summary = (
            "⚠ 當次完成配對數與交易明細列數不一致；請核對同一份 run，暫勿依明細判讀。\n"
            + summary
        )
    score_diagnostics = report.details.get('score_diagnostics')
    try:
        score_known = isinstance(score_diagnostics, dict) and Decimal(str(score_diagnostics.get('max_score'))).is_finite()
        if score_known:
            threshold_mode = score_diagnostics.get('threshold_mode')
            if threshold_mode == 'fixed':
                score_known = Decimal(str(score_diagnostics.get('buy_score'))).is_finite()
            elif threshold_mode == 'quantile':
                # 診斷使用的分位數與觀測數也必須由本次報告明示。
                fields = ('buy_quantile_bp', 'sell_quantile_bp', 'warmup_ready_days',
                          'total_days', 'buy_hit_days', 'sell_hit_days', 'quantile_warmup_observations')
                score_known = all(type(score_diagnostics.get(key)) is int and score_diagnostics[key] >= 0 for key in fields)
                if score_known:
                    score_known = all(score_diagnostics[key] <= 10000 for key in ('buy_quantile_bp', 'sell_quantile_bp'))
            else:
                score_known = False
    except (ValueError, ArithmeticError):
        score_known = False
    # 1. 尚無完成配對，不代表沒有買入；缺成交／分數觀測時不推論門檻原因。
    exec_diags = report.details.get('execution_diagnostics') or []
    lot_blocked = [
        d for d in exec_diags
        if isinstance(d, dict) and d.get("reason") in ("insufficient_cash_for_lot", "lot_size_limited", "zero_requested_shares")
    ]
    if report.total_trades == 0 and lot_blocked:
        sample = lot_blocked[0]
        lot_sz = sample.get("lot_size") or report.details.get("lot_size") or 1000
        min_cost = sample.get("min_lot_cost")
        avail = sample.get("available_budget")
        cost_detail = (
            f"最低 1 單位需約 ${Decimal(str(min_cost)):,.0f}，當時可用資金 ${Decimal(str(avail)):,.0f}。"
            if min_cost is not None and avail is not None
            else f"目前交易單位為 {lot_sz} 股，可用資金不足 1 單位。"
        )
        guides.append(
            "\n=== 診斷建議：資金不足以買進 1 交易單位（非策略未觸發） ===\n"
            f"本輪共有 {len(lot_blocked)} 次買進訊號因資金不足以買進 1 單位（{lot_sz} 股）而未成交。{cost_detail}\n"
            "建議操作：\n"
            "  1. 在左側「修改資金與風控設定」將「交易單位」改為「零股（1 股，支援高價股）」。\n"
            "  2. 或使用初始資金快捷鈕調高本金（例如 300 萬／500 萬／1,000 萬）。"
        )
    elif report.total_trades == 0 and (fill_count != 0 or terminal_position != 0 or not score_known):
        guides.append(
            "\n=== 診斷：尚無已完成交易 ===\n"
            "已完成進出場配對數為 0，不能據此判定沒有成交。\n"
            "若仍有持股，期末權益包含未平倉估值，不是已實現損益。\n"
            "請核對分數可用性與成交明細；配對樣本不足不能作為完整績效或升級依據。"
        )
    elif report.total_trades == 0:
        score_diag = report.details.get('score_diagnostics', {})
        max_score = Decimal(str(score_diag['max_score']))
        buy_score = Decimal(str(score_diag['buy_score'])) if score_diag['threshold_mode'] == 'fixed' else None
        threshold_mode = score_diag['threshold_mode']

        no_trade_msg = (
            "\n=== 診斷建議：尚無已完成交易 ===\n"
            "已完成進出場配對數為 0；本輪明示未有實際成交。\n"
        )

        if threshold_mode == 'quantile':
            buy_quantile_bp = score_diag.get('buy_quantile_bp', 8000)
            sell_quantile_bp = score_diag.get('sell_quantile_bp', 4000)
            warmup_ready_days = score_diag.get('warmup_ready_days', 0)
            total_days = score_diag.get('total_days', 0)
            buy_hit_days = score_diag.get('buy_hit_days', 0)
            sell_hit_days = score_diag.get('sell_hit_days', 0)
            warmup_obs = score_diag.get('quantile_warmup_observations', 60)

            no_trade_msg += (
                f"具體原因：目前採用分位數門檻模式（買進分位數：{buy_quantile_bp/100:.1f}%, 賣出分位數：{sell_quantile_bp/100:.1f}%）。\n"
                f"暖機狀態：回測共 {total_days} 個交易日，其中 {warmup_ready_days} 個交易日已完成暖機（至少需滿 {warmup_obs} 個觀測日）。\n"
                f"命中次數：在已暖機交易日中，動態買進門檻命中 {buy_hit_days} 天，動態賣出門檻命中 {sell_hit_days} 天。\n"
            )
            no_trade_msg += (
                "建議操作（僅作研究假設，不代表績效改善；任何門檻調整都必須用未參與調整的 OOS / Walk-forward 再驗證）：\n"
                "  1. 降低「buy_quantile_bp」買入分位數基點，讓更多高分日能觸發進場（例如從 8000 降至 7000）。\n"
                "  2. 確保回測時間夠長（如超過 60 個交易日暖機期），否則暖機不足將不會產生任何交易。\n"
                "  3. 縮短「buy_confirm_days」連續確認天數。\n"
                "  4. 擴大回測日期範圍，以涵蓋更多市場週期與價格波動。"
            )
        else:
            if max_score < buy_score:
                no_trade_msg += f"具體原因：本標的最高分未達買進門檻 (最高分 {max_score:.1f} < 買進門檻 {buy_score:.1f})，因此未觸發買入信號。\n"
            else:
                no_trade_msg += f"具體原因：雖然最高分 ({max_score:.1f}) 有達到門檻 ({buy_score:.1f})，但因連續確認天數不足或處於交易冷卻期 (Cooldown)，或在回測結束前尚未形成完整進出場交易對。\n"
            no_trade_msg += (
                "建議操作（僅作研究假設，不代表績效改善；任何門檻調整都必須用未參與調整的 OOS / Walk-forward 再驗證）：\n"
                "  1. 降低「buy_score」買入門檻，讓指標能順利觸發進場。\n"
                "  2. 縮短「buy_confirm_days」連續確認天數。\n"
                "  3. 擴大回測日期範圍，以涵蓋更多市場週期與價格波動。"
            )
        guides.append(no_trade_msg)

    # 2. SOP FAIL / 交易量不足 (1-9次交易)
    elif 0 < report.total_trades < 10:
        insufficient_msg = (
            f"\n=== 診斷建議：SOP 驗證不通過 (樣本數不足) ===\n"
            f"原因：目前交易次數為 {report.total_trades} 次，低於 SOP 最低要求的 10 次交易樣本。\n"
            f"提示：\n"
            f"  - 您仍可透過右鍵點擊下方交易明細，將個別交易「記錄到持倉管理」中。\n"
            f"  - 但因為交易樣本不足，此版本無法進行正式版晉升 (Promote 按鈕已禁用)。\n"
            f"建議操作（僅作研究假設，不代表績效改善；任何門檻調整都必須用未參與調整的 OOS / Walk-forward 再驗證）：\n"
            f"  1. 擴大回測時間範圍 (例如拉長至 2~3 年以上) 以增加交易次數。\n"
            f"  2. 適度放寬進場門檻以獲得更多交易樣本。"
        )
        guides.append(insufficient_msg)

    # 3. Walk-forward 未執行 (當前報告非 WF 且未提供 WF 結果)
    if not report.details.get('walkforward_results'):
        wf_not_run_msg = (
            "\n=== 診斷建議：Walk-forward 驗證未執行 ===\n"
            "提示：此策略版本目前尚未通過 Walk-forward 滾動驗證，可能存在過擬合風險。\n"
            "建議操作：\n"
            "  - 勾選左側「進階驗證：Walk-forward 驗證」並執行，以確認策略在測試集(Out-of-Sample)的真實表現與魯棒性。"
        )
        guides.append(wf_not_run_msg)

    if guides:
        summary += "\n" + "\n".join(guides)

    return summary
