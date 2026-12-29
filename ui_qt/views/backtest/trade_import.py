"""回測明細匯入持倉時的表單填入與來源組裝。"""

from PySide6.QtCore import QDate


def prefill_backtest_trade_dialog(
    dialog, stock_code, stock_name, price, qty, trade_date, unparsed_fields,
    is_forced_liquidation, side, get_selected_strategy_id,
):
    dialog.code_input.setText(stock_code)
    dialog.name_input.setText(stock_name)
    dialog.price_input.setValue(price)
    dialog.qty_input.setValue(qty)

    qdate = QDate.fromString(trade_date, "yyyy-MM-dd")
    if qdate.isValid():
        dialog.date_input.setDate(qdate)
    elif "交易日期" not in unparsed_fields:
        unparsed_fields.append("交易日期")

    note_prefix = "來自回測 (強制平倉)" if is_forced_liquidation else "來自回測"
    if unparsed_fields:
        note_prefix += f"\n⚠ 以下欄位未能自回測明細自動帶入，請手動核對並補填：{'、'.join(unparsed_fields)}"
    dialog.notes_input.setPlainText(note_prefix)

    if side == "sell":
        dialog.side_combo.setCurrentIndex(1)
    else:
        dialog.side_combo.setCurrentIndex(0)

    selected_strategy_id = get_selected_strategy_id()
    if selected_strategy_id:
        for idx in range(dialog.strategy_combo.count()):
            if dialog.strategy_combo.itemData(idx) == selected_strategy_id:
                dialog.strategy_combo.setCurrentIndex(idx)
                break

    return selected_strategy_id


def build_trade_record_source(
    current_run_id, current_run_params, current_report, run_repository, selected_strategy_id,
    row_data, is_forced_liquidation, build_backtest_trade_source, logger,
):
    run_id = current_run_id or "unsaved_backtest_run"
    run_name = ""
    strategy_id = ""
    if current_run_params:
        run_stock = current_run_params.get("stock_code", "")
        strategy_id = str(current_run_params.get("strategy_id", ""))
        run_name = str(current_run_params.get("run_name", "")).strip()
        if not run_name:
            run_name = f"{run_stock} {strategy_id}".strip()
    validation_status = ""
    if current_report and getattr(current_report, "validation_status", None):
        validation_status = str(current_report.validation_status.value)

    promoted_version_id = None
    if run_id and run_id != "unsaved_backtest_run" and run_repository:
        try:
            run_obj = run_repository.get_run(run_id)
            if run_obj:
                promoted_version_id = run_obj.promoted_version_id
        except Exception as e:
            logger.warning("查詢回測已升級版本 ID 失敗: %s", e)

    source = build_backtest_trade_source(
        run_id=run_id,
        run_name=run_name,
        strategy_id=strategy_id or str(selected_strategy_id or ""),
        validation_status=validation_status,
        trade_row=row_data,
        promoted_version_id=promoted_version_id,
    )
    source_summary = dict(source.source_summary or {})
    if is_forced_liquidation:
        source_summary["exit_reason"] = "強制平倉"

    return source, source_summary
