"""回測與推薦回放匯出資料的組裝。"""

def build_single_backtest_export_payload(report, current_run_params):
    from app_module.report_export_dtos import ReportMetadata, SingleBacktestExportPayload
    import pandas as pd
    from datetime import datetime

    details = {}
    if report and hasattr(report, "details"):
        details = report.details or {}

    data_version = details.get("data_version", "")
    strategy_version = details.get("strategy_version", "")
    regime = details.get("regime", "")
    benchmark = details.get("benchmark", "")

    execution_assumption = details.get("execution_price", "")
    if not execution_assumption and current_run_params:
        execution_assumption = current_run_params.get("execution_price", "")

    metadata = ReportMetadata(
        report_type="single_backtest",
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        data_as_of_date=details.get("data_as_of_date", ""),
        data_version=data_version,
        strategy_id=current_run_params.get("strategy_id", "") if current_run_params else "",
        strategy_version=strategy_version,
        regime=regime,
        benchmark=benchmark,
        execution_assumption=execution_assumption,
    )

    run_params = dict(current_run_params or {})
    metrics = {}
    if report:
        metrics = {
            "總報酬率": getattr(report, "total_return", 0.0),
            "年化報酬率": getattr(report, "annual_return", None),
            "最大回撤": getattr(report, "max_drawdown", 0.0),
            "交易次數": getattr(report, "total_trades", 0),
            "勝率": getattr(report, "win_rate", 0.0),
            "Sharpe": getattr(report, "sharpe_ratio", 0.0),
            "Sortino": getattr(report, "sortino_ratio", None),
        }

    validation_status = "N/A"
    validation_messages = []
    if report and getattr(report, "validation_status", None):
        validation_status = report.validation_status.value
        validation_messages = getattr(report, "validation_messages", [])

    validation = {
        "驗證狀態": validation_status,
        "驗證訊息": "\n".join(validation_messages) if validation_messages else "無警報",
    }

    trades = pd.DataFrame()
    if report and "trade_list" in details and isinstance(details["trade_list"], pd.DataFrame):
        trades = details["trade_list"]

    equity_curve = pd.DataFrame()
    if report and "equity_curve" in details and isinstance(details["equity_curve"], pd.DataFrame):
        equity_curve = details["equity_curve"]

    return SingleBacktestExportPayload(
        metadata=metadata,
        run_params=run_params,
        metrics=metrics,
        validation=validation,
        trades=trades,
        equity_curve=equity_curve,
    )


def build_batch_export_payload(batch_result, current_run_params, batch_service):
    from app_module.report_export_dtos import ReportMetadata, BatchBacktestExportPayload
    import pandas as pd
    from datetime import datetime

    details = {}
    if batch_result and hasattr(batch_result, "details"):
        details = batch_result.details or {}

    data_version = details.get("data_version", "")
    strategy_version = details.get("strategy_version", "")
    regime = details.get("regime", "")
    benchmark = details.get("benchmark", "")

    execution_assumption = details.get("execution_price", "")
    if not execution_assumption and current_run_params:
        execution_assumption = current_run_params.get("execution_price", "")

    metadata = ReportMetadata(
        report_type="batch_backtest",
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        data_as_of_date=details.get("data_as_of_date", ""),
        data_version=data_version,
        strategy_id=current_run_params.get("strategy_id", "") if current_run_params else "",
        strategy_version=strategy_version,
        regime=regime,
        benchmark=benchmark,
        execution_assumption=execution_assumption,
    )

    leaderboard = pd.DataFrame()
    if batch_result:
        leaderboard = batch_service.create_leaderboard_dataframe(
            batch_result,
            sort_by="cagr_mdd",
        )

    overall_stats = {}
    if batch_result:
        if hasattr(batch_result, "overall_stats"):
            overall_stats = dict(batch_result.overall_stats or {})

    return BatchBacktestExportPayload(
        metadata=metadata,
        leaderboard=leaderboard,
        overall_stats=overall_stats,
    )


def build_recommendation_replay_export_payload(result, config, run_snapshot):
    from app_module.report_export_dtos import ReportMetadata, RecommendationReplayExportPayload
    import pandas as pd
    from datetime import datetime

    config = config or {}

    details = {}
    if result and hasattr(result, "details"):
        details = result.details or {}

    strategy_config = config.get("strategy_config", {})
    data_version = details.get("data_version") or config.get("data_version", "")
    strategy_version = (
        details.get("strategy_version")
        or config.get("strategy_version")
        or strategy_config.get("strategy_version", "")
    )
    regime = details.get("regime") or config.get("regime", "")
    benchmark = details.get("benchmark") or config.get("benchmark", "")
    execution_assumption = (
        details.get("execution_price")
        or config.get("execution_price", "")
    )

    metadata = ReportMetadata(
        report_type="recommendation_replay",
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        data_as_of_date=(
            details.get("data_as_of_date")
            or config.get("data_as_of_date", "")
        ),
        data_version=data_version,
        strategy_id=strategy_config.get("strategy_id", ""),
        strategy_version=strategy_version,
        regime=regime,
        benchmark=benchmark,
        execution_assumption=execution_assumption,
    )

    run_snapshot = dict(
        run_snapshot or {}
    )
    run_params = {
        "初始資金": run_snapshot.get("initial_capital"),
        "單股最大持倉上限": run_snapshot.get("max_stocks"),
        "每期選股數": run_snapshot.get("top_n"),
        "調倉頻率": run_snapshot.get("rebalance_frequency"),
        "配置權重模式": run_snapshot.get("allocation_method"),
        "持有天數": run_snapshot.get("holding_days"),
        "開始日期": run_snapshot.get("start_date"),
        "結束日期": run_snapshot.get("end_date"),
    }

    summary = {}
    period_holdings = pd.DataFrame()
    stock_contribution = pd.DataFrame()
    trades = pd.DataFrame()
    equity_curve = pd.DataFrame()
    diagnostics = []
    improvement_hints = []

    if result:
        summary = dict(result.summary or {})
        period_holdings = result.period_holdings_dataframe()
        stock_contribution = result.stock_contribution_dataframe()
        trades = result.trades
        equity_curve = result.equity_curve
        diagnostics = getattr(result, "diagnostics", [])
        improvement_hints = getattr(result, "improvement_hints", [])

    return RecommendationReplayExportPayload(
        metadata=metadata,
        run_params=run_params,
        summary=summary,
        period_holdings=period_holdings,
        stock_contribution=stock_contribution,
        trades=trades,
        equity_curve=equity_curve,
        diagnostics=diagnostics,
        improvement_hints=improvement_hints,
    )
