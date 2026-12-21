"""
批次回測服務 (Batch Backtest Service)
支援多檔股票批次回測，生成排行榜和整體統計
"""

import os
import logging
import pandas as pd
import numpy as np
import hashlib
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Dict, Any, Optional, Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from uuid import uuid4

from app_module.backtest_service import BacktestService
from app_module.backtest_repository import BacktestRunRepository
from app_module.backtest_contracts import profit_factor_projection
from decision_module.strategies.contracts import StrategySpec
from app_module.dtos import BacktestReportDTO
from app_module.exceptions import BacktestCancelledError
from app_module.research_run_dtos import ResearchRunMetadataDTO, canonical_json
from app_module.research_run_dated_equity import research_run_dated_equity_copy
from app_module.single_backtest_metrics_contract import (
    SINGLE_BACKTEST_METRICS_KEY,
    decode_single_backtest_metrics_contract,
)

logger = logging.getLogger(__name__)


def _batch_metric_values(report: BacktestReportDTO) -> dict[str, Optional[float]]:
    """保留新契約逐欄有效性，舊版沒有契約時沿用原值。"""
    raw_values: dict[str, Optional[float]] = {
        "cagr": report.annual_return,
        "sharpe": report.sharpe_ratio,
        "mdd": report.max_drawdown,
        "win_rate": report.win_rate,
    }
    manifest = report.details.get("data_manifest")
    if not isinstance(manifest, dict) or SINGLE_BACKTEST_METRICS_KEY not in manifest:
        return raw_values

    raw_metrics = {
        "total_return": report.total_return,
        "annual_return": report.annual_return,
        "sharpe_ratio": report.sharpe_ratio,
        "max_drawdown": report.max_drawdown,
        "win_rate": report.win_rate,
        "total_trades": report.total_trades,
        "expectancy": report.expectancy,
    }
    try:
        projection = decode_single_backtest_metrics_contract(
            manifest,
            raw_metrics,
            run_type="batch_backtest_stock",
            universe=[report.details.get("stock_code")],
        )
    except (ValueError, TypeError, OverflowError):
        return {key: None for key in raw_values}
    if projection is None:
        return {key: None for key in raw_values}
    return {
        "cagr": report.annual_return if projection["annual_return"] is not None else None,
        "sharpe": report.sharpe_ratio if projection["sharpe_ratio"] is not None else None,
        "mdd": report.max_drawdown if projection["max_drawdown"] is not None else None,
        "win_rate": report.win_rate if projection["win_rate"] is not None else None,
    }


def _run_batch_backtest_worker(
    config,
    stock_code: str,
    start_date: str,
    end_date: str,
    strategy_spec: StrategySpec,
    capital: float,
    fee_bps: float,
    slippage_bps: float,
    execution_price: str,
    stop_loss_pct: Optional[float],
    take_profit_pct: Optional[float],
    stop_loss_atr_mult: Optional[float],
    take_profit_atr_mult: Optional[float],
    sizing_mode: str,
    fixed_amount: Optional[float],
    risk_pct: Optional[float],
    max_positions: Optional[int],
    position_sizing: str,
    allow_pyramid: bool,
    allow_reentry: bool,
    reentry_cooldown_days: int,
    enable_limit_up_down: bool,
    enable_volume_constraint: bool,
    max_participation_rate: float,
    single_execution_callable: Optional[Callable] = None,
    lot_size: int = 1000,
) -> BacktestReportDTO:
    """在子進程中執行單檔回測的 Worker 函數 (Windows spawn 相容)"""

    import decision_module.strategies  # 確保子進程載入並註冊所有內建策略
    from app_module.backtest_service import BacktestService
    # 為防止多行程連線衝突，每個子行程重新實例化
    service = BacktestService(config)
    run_kwargs: Dict[str, Any] = dict(
        stock_code=stock_code,
        start_date=start_date,
        end_date=end_date,
        strategy_spec=strategy_spec,
        capital=capital,
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
        execution_price=execution_price,
        stop_loss_pct=stop_loss_pct,
        take_profit_pct=take_profit_pct,
        stop_loss_atr_mult=stop_loss_atr_mult,
        take_profit_atr_mult=take_profit_atr_mult,
        sizing_mode=sizing_mode,
        fixed_amount=fixed_amount,
        risk_pct=risk_pct,
        max_positions=max_positions,
        position_sizing=position_sizing,
        allow_pyramid=allow_pyramid,
        allow_reentry=allow_reentry,
        reentry_cooldown_days=reentry_cooldown_days,
        enable_limit_up_down=enable_limit_up_down,
        enable_volume_constraint=enable_volume_constraint,
        max_participation_rate=max_participation_rate,
        lot_size=lot_size,
    )
    report = (single_execution_callable(service, **run_kwargs)
              if single_execution_callable is not None else service.run_backtest(**run_kwargs))
    return report


@dataclass
class StockBacktestResult:
    """單檔股票回測結果"""
    stock_code: str
    run_id: Optional[str]  # 保存後的 run_id
    success: bool  # 是否成功
    error_reason: Optional[str] = None  # 失敗原因
    # 績效指標
    cagr: Optional[float] = None
    sharpe: Optional[float] = None
    mdd: Optional[float] = None
    total_trades: Optional[int] = None
    win_rate: Optional[float] = None
    profit_factor: Optional[float] = None
    # 原始報告（用於保存）
    report: Optional[BacktestReportDTO] = None
    profit_factor_status: str = "legacy_unversioned"
    profit_factor_semantics: Optional[str] = None


@dataclass
class BatchBacktestResultDTO:
    """批次回測結果 DTO"""
    batch_id: str
    batch_name: str
    stock_results: List[StockBacktestResult]
    overall_stats: Dict[str, Any]
    created_at: str


class BatchBacktestService:
    """批次回測服務"""

    def __init__(
        self,
        backtest_service: BacktestService,
        run_repository: Optional[BacktestRunRepository] = None,
        worker_callable: Callable = _run_batch_backtest_worker,
        research_run_service: Optional[Any] = None,
    ):
        """
        初始化批次回測服務

        Args:
            backtest_service: 單檔回測服務
            run_repository: 回測結果儲存庫（可選，用於保存結果）
            worker_callable: 用於並行計算的 Worker 函數
        """
        self.backtest_service = backtest_service
        self.run_repository = run_repository
        self.worker_callable = worker_callable
        self.research_run_service = research_run_service

    def run_batch_backtest(
        self,
        stock_codes: List[str],
        start_date: str,
        end_date: str,
        strategy_spec: StrategySpec,
        capital: float = 1000000.0,
        fee_bps: float = 14.25,
        slippage_bps: float = 5.0,
        execution_price: str = "next_open",
        stop_loss_pct: Optional[float] = None,
        take_profit_pct: Optional[float] = None,
        stop_loss_atr_mult: Optional[float] = None,
        take_profit_atr_mult: Optional[float] = None,
        sizing_mode: str = "all_in",
        fixed_amount: Optional[float] = None,
        risk_pct: Optional[float] = None,
        max_positions: Optional[int] = None,
        position_sizing: str = "equal_weight",
        allow_pyramid: bool = False,
        allow_reentry: bool = True,
        reentry_cooldown_days: int = 0,
        enable_limit_up_down: bool = True,
        enable_volume_constraint: bool = True,
        max_participation_rate: float = 0.05,
        lot_size: int = 1000,
        save_runs: bool = True,
        batch_name: Optional[str] = None,
        progress_callback: Optional[Any] = None,
        check_cancel: Optional[Callable[[], bool]] = None,
        parallel_threshold: Optional[int] = None,
        max_workers: Optional[int] = None,
        research_mode: str = "batch_stock",
        single_execution_callable: Optional[Callable] = None,
    ) -> BatchBacktestResultDTO:
        """
        執行批次回測

        Args:
            stock_codes: 股票代號列表
            start_date: 開始日期
            end_date: 結束日期
            strategy_spec: 策略規格
            capital: 初始資金（每檔獨立）
            fee_bps: 手續費
            slippage_bps: 滑價
            stop_loss_pct: 停損百分比
            take_profit_pct: 停利百分比
            sizing_mode: 部位 sizing 模式
            fixed_amount: 固定金額
            risk_pct: 風險百分比
            enable_limit_up_down: 啟用漲跌停限制
            enable_volume_constraint: 啟用成交量約束
            max_participation_rate: 最大參與率
            save_runs: 是否保存每個 run
            batch_name: 批次名稱（可選）
            progress_callback: 進度回調函數 (current, total, stock_code, message)
            check_cancel: 取消檢查回調 (返回 bool)
            parallel_threshold: 啟用並行計算的起點門檻 (None 或股票數比此值大才並行)
            max_workers: 最大工作進程數

        Returns:
            BatchBacktestResultDTO: 批次回測結果
        """
        if strategy_spec.strategy_id == "baldr_vcp_three_contractions_v1":
            raise ValueError("三段轉折收縮目前僅支持正常單股研究，批次保存契約尚未接受")
        if strategy_spec.strategy_id == "baldr_bollinger_squeeze_v1":
            raise ValueError("布林帶寬低點突破目前僅支持正常單股研究，批次保存契約尚未接受")
        if not stock_codes:
            raise ValueError("股票代號列表不能為空")

        # 生成批次 ID 和名稱
        batch_id = f"batch_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        if not batch_name:
            batch_name = f"批次回測_{len(stock_codes)}檔_{datetime.now().strftime('%Y%m%d_%H%M')}"

        stock_results = []
        total = len(stock_codes)
        batch_run_inputs: Dict[str, Any] = dict(
            start_date=start_date, end_date=end_date, strategy_spec=strategy_spec,
            capital=capital, fee_bps=fee_bps, slippage_bps=slippage_bps,
            execution_price=execution_price, stop_loss_pct=stop_loss_pct,
            take_profit_pct=take_profit_pct, stop_loss_atr_mult=stop_loss_atr_mult,
            take_profit_atr_mult=take_profit_atr_mult, sizing_mode=sizing_mode,
            fixed_amount=fixed_amount, risk_pct=risk_pct, max_positions=max_positions,
            position_sizing=position_sizing, allow_pyramid=allow_pyramid,
            allow_reentry=allow_reentry, reentry_cooldown_days=reentry_cooldown_days,
            enable_limit_up_down=enable_limit_up_down,
            enable_volume_constraint=enable_volume_constraint,
            max_participation_rate=max_participation_rate,
            lot_size=lot_size,
        )

        # 判斷是否需要啟用並行
        should_parallel = False
        if parallel_threshold is not None and len(stock_codes) >= parallel_threshold:
            should_parallel = True

        if not should_parallel:
            # ==================== 1. 循序路徑 (預設) ====================
            for idx, stock_code in enumerate(stock_codes, 1):
                # 每個股票處理前，先檢查取消
                if check_cancel and check_cancel():
                    raise BacktestCancelledError("批次回測任務已被使用者取消")

                if progress_callback:
                    progress_callback(idx, total, stock_code, f"正在回測 {stock_code} (循序)...")

                try:

                    run_kwargs: Dict[str, Any] = dict(batch_run_inputs, stock_code=stock_code)
                    report = (single_execution_callable(
                        self.backtest_service, **run_kwargs, check_cancel=check_cancel)
                        if single_execution_callable is not None
                        else self.backtest_service.run_backtest(**run_kwargs))

                    success = True
                    error_reason = None
                    if 'error' in report.details:
                        success = False
                        error_reason = report.details['error']
                    elif report.total_trades == 0:
                        success = False
                        error_reason = "無交易信號"
                    elif report.total_return == 0 and report.total_trades == 0:
                        success = False
                        error_reason = "資料不足"

                    metric_values = _batch_metric_values(report)
                    result = StockBacktestResult(
                        stock_code=stock_code,
                        run_id=None,
                        success=success,
                        error_reason=error_reason,
                        cagr=metric_values["cagr"],
                        sharpe=metric_values["sharpe"],
                        mdd=metric_values["mdd"],
                        total_trades=report.total_trades,
                        win_rate=metric_values["win_rate"],
                        **profit_factor_projection(report.details),
                        report=report
                    )

                    should_save = (report.total_trades > 0 or report is not None) and save_runs and self.run_repository
                    if should_save and self.run_repository is not None:
                        try:
                            # 循序路徑也必須顯式傳遞唯一 run_id，防止秒級覆寫
                            unique_run_id = f"run_{batch_id}_{stock_code}_{uuid4().hex[:8]}"
                            run_id = self.run_repository.save_run(
                                run_name=f"{batch_name}_{stock_code}",
                                stock_code=stock_code,
                                start_date=start_date,
                                end_date=end_date,
                                strategy_id=strategy_spec.strategy_id,
                                strategy_params=strategy_spec.config.get('params', {}),
                                capital=capital,
                                fee_bps=fee_bps,
                                slippage_bps=slippage_bps,
                                stop_loss_pct=stop_loss_pct,
                                take_profit_pct=take_profit_pct,
                                report=report,
                                notes=f"批次回測：{batch_name}" + (f" ({error_reason})" if error_reason else ""),
                                run_id=unique_run_id
                            )
                            self._save_batch_research_run(
                                legacy_run_id=run_id,
                                batch_id=batch_id,
                                batch_name=batch_name,
                                stock_code=stock_code,
                                start_date=start_date,
                                end_date=end_date,
                                strategy_spec=strategy_spec,
                                capital=capital,
                                fee_bps=fee_bps,
                                slippage_bps=slippage_bps,
                                stop_loss_pct=stop_loss_pct,
                                take_profit_pct=take_profit_pct,
                                execution_price=execution_price,
                                sizing_mode=sizing_mode,
                                report=report,
                                notes=f"批次回測：{batch_name}" + (f" ({error_reason})" if error_reason else ""),
                                research_mode=research_mode,
                                raw_run_params=run_kwargs,
                            )
                            result.run_id = run_id
                            logger.info(f"[BatchBacktestService] 已保存 {stock_code} 的回測結果 (run_id: {run_id})")
                        except Exception as e:
                            logger.error(f"[BatchBacktestService] 保存 {stock_code} 失敗: {e}")
                            result.error_reason = f"保存未完成：{type(e).__name__}: {(str(e).splitlines() or ['未知錯誤'])[0][:100]}"

                    stock_results.append(result)

                except Exception as e:
                    error_msg = str(e)
                    error_reason = f"回測失敗: {error_msg[:50]}"
                    result = StockBacktestResult(
                        stock_code=stock_code,
                        run_id=None,
                        success=False,
                        error_reason=error_reason
                    )
                    stock_results.append(result)
        else:
            # ==================== 2. 並行路徑 (ProcessPool) ====================
            if max_workers is None:
                max_workers = min(os.cpu_count() or 4, 8)

            # 手動初始化 ProcessPoolExecutor，避開 with 語意以利安全軟取消
            executor = ProcessPoolExecutor(max_workers=max_workers)

            max_in_flight = max_workers * 2
            submitted_idx = 0
            futures = {}
            cancellation_requested = False

            # 提交首批
            while submitted_idx < min(len(stock_codes), max_in_flight):
                code = stock_codes[submitted_idx]
                fut = executor.submit(
                    self.worker_callable,
                    self.backtest_service.config,
                    code, start_date, end_date, strategy_spec, capital,
                    fee_bps, slippage_bps, execution_price, stop_loss_pct,
                    take_profit_pct, stop_loss_atr_mult, take_profit_atr_mult,
                    sizing_mode, fixed_amount, risk_pct, max_positions,
                    position_sizing, allow_pyramid, allow_reentry,
                    reentry_cooldown_days, enable_limit_up_down,
                    enable_volume_constraint, max_participation_rate,
                    *((single_execution_callable, lot_size) if lot_size != 1000 else ((single_execution_callable,) if single_execution_callable is not None else ())),
                )
                futures[fut] = code
                submitted_idx += 1

            pending = set(futures.keys())
            completed_count = 0

            try:
                while pending:
                    # 1. 檢查取消旗標
                    if not cancellation_requested and check_cancel and check_cancel():
                        cancellation_requested = True
                        for fut in pending:
                            fut.cancel()
                        executor.shutdown(wait=False, cancel_futures=True)

                    # 2. wait 輪詢 (0.1 秒即時輪詢)
                    done, pending = wait(pending, timeout=0.1, return_when=FIRST_COMPLETED)

                    # 3. 處理已完成的結果 (若已取消則直接丟棄，不進行 DB 寫入)
                    for fut in done:
                        code = futures[fut]
                        completed_count += 1

                        if progress_callback and not cancellation_requested:
                            progress_callback(completed_count, total, code, f"正在回測 {code} (並行)...")

                        try:
                            report = fut.result()
                            if not cancellation_requested:
                                success = True
                                error_reason = None
                                if 'error' in report.details:
                                    success = False
                                    error_reason = report.details['error']
                                elif report.total_trades == 0:
                                    success = False
                                    error_reason = "無交易信號"
                                elif report.total_return == 0 and report.total_trades == 0:
                                    success = False
                                    error_reason = "資料不足"

                                metric_values = _batch_metric_values(report)
                                result = StockBacktestResult(
                                    stock_code=code,
                                    run_id=None,
                                    success=success,
                                    error_reason=error_reason,
                                    cagr=metric_values["cagr"],
                                    sharpe=metric_values["sharpe"],
                                    mdd=metric_values["mdd"],
                                    total_trades=report.total_trades,
                                    win_rate=metric_values["win_rate"],
                                    **profit_factor_projection(report.details),
                                    report=report
                                )

                                should_save = (report.total_trades > 0 or report is not None) and save_runs and self.run_repository
                                if should_save and self.run_repository is not None:
                                    try:
                                        # 並行路徑也必須顯式傳遞唯一 run_id
                                        unique_run_id = f"run_{batch_id}_{code}_{uuid4().hex[:8]}"
                                        run_id = self.run_repository.save_run(
                                            run_name=f"{batch_name}_{code}",
                                            stock_code=code,
                                            start_date=start_date,
                                            end_date=end_date,
                                            strategy_id=strategy_spec.strategy_id,
                                            strategy_params=strategy_spec.config.get('params', {}),
                                            capital=capital,
                                            fee_bps=fee_bps,
                                            slippage_bps=slippage_bps,
                                            stop_loss_pct=stop_loss_pct,
                                            take_profit_pct=take_profit_pct,
                                            report=report,
                                            notes=f"批次回測：{batch_name}" + (f" ({error_reason})" if error_reason else ""),
                                            run_id=unique_run_id
                                        )
                                        self._save_batch_research_run(
                                            legacy_run_id=run_id,
                                            batch_id=batch_id,
                                            batch_name=batch_name,
                                            stock_code=code,
                                            start_date=start_date,
                                            end_date=end_date,
                                            strategy_spec=strategy_spec,
                                            capital=capital,
                                            fee_bps=fee_bps,
                                            slippage_bps=slippage_bps,
                                            stop_loss_pct=stop_loss_pct,
                                            take_profit_pct=take_profit_pct,
                                            execution_price=execution_price,
                                            sizing_mode=sizing_mode,
                                            report=report,
                                            notes=f"批次回測：{batch_name}" + (f" ({error_reason})" if error_reason else ""),
                                            research_mode=research_mode,
                                            raw_run_params=dict(batch_run_inputs, stock_code=code),
                                        )
                                        result.run_id = run_id
                                    except Exception as e:
                                        logger.error(f"[BatchBacktestService] 保存 {code} 失敗: {e}")
                                        result.error_reason = f"保存未完成：{type(e).__name__}: {(str(e).splitlines() or ['未知錯誤'])[0][:100]}"
                                stock_results.append(result)
                        except Exception as e:
                            logger.error(f"{code} 並行回測異常: {e}")
                            if not cancellation_requested:
                                result = StockBacktestResult(
                                    stock_code=code,
                                    run_id=None,
                                    success=False,
                                    error_reason=f"回測失敗: {str(e)[:50]}"
                                )
                                stock_results.append(result)

                    # 4. 動態補進新任務 (補任務前雙重檢查取消)
                    if not cancellation_requested and not (check_cancel and check_cancel()):
                        while len(pending) < max_in_flight and submitted_idx < len(stock_codes):
                            code = stock_codes[submitted_idx]
                            fut = executor.submit(
                                self.worker_callable,
                                self.backtest_service.config,
                                code, start_date, end_date, strategy_spec, capital,
                                fee_bps, slippage_bps, execution_price, stop_loss_pct,
                                take_profit_pct, stop_loss_atr_mult, take_profit_atr_mult,
                                sizing_mode, fixed_amount, risk_pct, max_positions,
                                position_sizing, allow_pyramid, allow_reentry,
                                reentry_cooldown_days, enable_limit_up_down,
                                enable_volume_constraint, max_participation_rate,
                                *((single_execution_callable, lot_size) if lot_size != 1000 else ((single_execution_callable,) if single_execution_callable is not None else ())),
                            )
                            futures[fut] = code
                            pending.add(fut)
                            submitted_idx += 1

                # 當所有 running 任務完全清空退出
                if cancellation_requested:
                    raise BacktestCancelledError("批次回測任務已被使用者取消")

            finally:
                # 只有在未取消時才需要同步等待關閉。若已取消，已呼叫 shutdown(wait=False)
                if not cancellation_requested:
                    executor.shutdown(wait=True)

        # 計算整體統計
        overall_stats = self._calculate_overall_stats(stock_results)

        # 構建結果 DTO
        return BatchBacktestResultDTO(
            batch_id=batch_id,
            batch_name=batch_name,
            stock_results=stock_results,
            overall_stats=overall_stats,
            created_at=datetime.now().isoformat()
        )

    def _save_batch_research_run(
        self,
        *,
        legacy_run_id: str,
        batch_id: str,
        batch_name: str,
        stock_code: str,
        start_date: str,
        end_date: str,
        strategy_spec: StrategySpec,
        capital: float,
        fee_bps: float,
        slippage_bps: float,
        stop_loss_pct: Optional[float],
        take_profit_pct: Optional[float],
        execution_price: str,
        sizing_mode: str,
        report: BacktestReportDTO,
        notes: str,
        research_mode: str = "batch_stock",
        raw_run_params: Optional[dict[str, Any]] = None,
    ) -> None:
        if self.research_run_service is None:
            return

        details = dict(report.details or {})
        manifest = dict(details.get("data_manifest", {}) or {})
        execution = manifest.get("single_backtest_rule_execution")
        if execution is not None:
            if not isinstance(execution, dict):
                raise ValueError("批次單股規則來源格式錯誤")
            if (execution.get("stock_code") != stock_code
                    or execution.get("strategy_spec") != manifest.get("strategy_spec")
                    or not isinstance(execution.get("start_date"), str)
                    or not isinstance(execution.get("end_date"), str)
                    or not start_date <= execution["start_date"] <= execution["end_date"] <= end_date
                    or details.get("data_version") != execution.get("input_fingerprint")
                    or details.get("data_as_of_date") != execution.get("end_date")
                    or details.get("strategy_version") != strategy_spec.strategy_version):
                raise ValueError("批次單股規則來源與原執行身分不符")
        equity = details.get("equity_curve")
        trades = details.get("trade_list")
        if not isinstance(equity, pd.DataFrame):
            equity = pd.DataFrame()
        if not isinstance(trades, pd.DataFrame):
            trades = pd.DataFrame()

        metrics = self._report_metrics(report)
        normalized_params = dict(strategy_spec.config.get("params", {}) or {})
        run_type = "fixed_basket_stock" if research_mode == "fixed_basket" else "batch_backtest_stock"
        raw_params = {key: value for key, value in (raw_run_params or {}).items()
                      if key != "strategy_spec"}
        raw_params.update(stock_code=stock_code, start_date=start_date, end_date=end_date,
                          strategy_id=strategy_spec.strategy_id, strategy_params=normalized_params,
                          capital=capital, fee_bps=fee_bps, slippage_bps=slippage_bps,
                          stop_loss_pct=stop_loss_pct, take_profit_pct=take_profit_pct,
                          execution_price=execution_price, sizing_mode=sizing_mode)
        metadata = ResearchRunMetadataDTO(
            run_id=f"batch-backtest:{legacy_run_id}",
            run_name=f"{batch_name}_{stock_code}",
            run_type=run_type,
            strategy_id=strategy_spec.strategy_id,
            strategy_version=str(details.get("strategy_version", "")),
            parameter_contract_version=str(details.get("parameter_contract_version", "")),
            original_input={
                "source": "BatchBacktestService",
                "legacy_run_id": legacy_run_id,
                "batch_id": batch_id,
                "batch_name": batch_name,
                "research_mode": research_mode,
                "notes": notes,
                "raw_params": raw_params,
            },
            normalized_params=normalized_params,
            fallback_reason=dict(details.get("fallback_reason", {}) or {}),
            universe=[stock_code],
            start_date=execution["start_date"] if isinstance(execution, dict) else start_date,
            end_date=execution["end_date"] if isinstance(execution, dict) else end_date,
            data_cutoff_date=str(details.get("data_as_of_date", "")),
            data_fingerprint=str(details.get("data_version", "")),
            fingerprint_algorithm="sha256" if str(details.get("data_version", "")).startswith("sha256") else "",
            data_manifest=manifest,
            capital_cents=self._money_to_cents(capital),
            fee_bp_x100=self._bps_to_bp_x100(fee_bps),
            slippage_bp_x100=self._bps_to_bp_x100(slippage_bps),
            stop_loss_bp=self._pct_to_bp(stop_loss_pct),
            take_profit_bp=self._pct_to_bp(take_profit_pct),
            execution_price=str(details.get("execution_contract", execution_price)),
            sizing_mode=sizing_mode,
            metrics=metrics,
            regime_breakdown=dict(details.get("regime_breakdown", {}) or {}),
            benchmark_results=dict(details.get("benchmark_results", {}) or {}),
            payload_hash=self._research_payload_hash(
                {
                    "run_type": run_type,
                    "legacy_run_id": legacy_run_id,
                    "batch_id": batch_id,
                    "stock_code": stock_code,
                    "strategy_id": strategy_spec.strategy_id,
                    "normalized_params": normalized_params,
                    "metrics": metrics,
                }
            ),
            created_at=datetime.now().isoformat(),
        )
        if isinstance(execution, dict):
            from app_module.saved_strategy_rule_card import result_context_sha256
            from app_module.strategy_rule_card_readmodel import read_single_backtest_execution_rule_card

            execution_spec = StrategySpec.from_dict(manifest["strategy_spec"])
            if (execution_spec.strategy_id != strategy_spec.strategy_id
                    or execution_spec.strategy_version != strategy_spec.strategy_version
                    or execution_spec.config.get("params") != normalized_params):
                raise ValueError("批次單股規則來源與提交策略不符")
            card = read_single_backtest_execution_rule_card(execution_spec, execution)
            if card.reasons:
                raise ValueError("批次單股規則來源核對失敗：" + ",".join(card.reasons))
            metadata.data_manifest["rule_card_identity"] = asdict(replace(
                card.identity, context_sha256=result_context_sha256(metadata)))
        self.research_run_service.save_run(
            metadata,
            research_run_dated_equity_copy(equity),
            trades,
            **self._factor_save_kwargs(details),
        )

    def _report_metrics(self, report: BacktestReportDTO) -> dict[str, Any]:
        return {
            "total_return": report.total_return,
            "annual_return": report.annual_return,
            "sharpe_ratio": report.sharpe_ratio,
            "max_drawdown": report.max_drawdown,
            "win_rate": report.win_rate,
            "total_trades": report.total_trades,
            "expectancy": report.expectancy,
            **profit_factor_projection(report.details),
        }

    def _factor_save_kwargs(self, details: dict[str, Any]) -> dict[str, Any]:
        factor_records = details.get("factor_records")
        factor_decision_date = details.get("factor_decision_date")
        if not factor_records or factor_decision_date is None:
            return {}
        return {
            "factor_records": list(factor_records),
            "factor_decision_date": factor_decision_date,
        }

    def _research_payload_hash(self, payload: dict[str, Any]) -> str:
        digest = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
        return f"sha256:{digest}"

    def _money_to_cents(self, value: Any) -> int:
        return int((Decimal(str(value)) * Decimal("100")).to_integral_value(rounding=ROUND_HALF_UP))

    def _bps_to_bp_x100(self, value: Any) -> int:
        return int((Decimal(str(value)) * Decimal("100")).to_integral_value(rounding=ROUND_HALF_UP))

    def _pct_to_bp(self, value: Any) -> int | None:
        if value is None:
            return None
        return int((Decimal(str(value)) * Decimal("100")).to_integral_value(rounding=ROUND_HALF_UP))

    def _calculate_overall_stats(self, stock_results: List[StockBacktestResult]) -> Dict[str, Any]:
        """
        計算整體統計

        Args:
            stock_results: 股票結果列表

        Returns:
            整體統計字典
        """
        # 只有成功完成的結果才進入績效母體；失敗／無交易不可混入獲利比例。
        successful_results = [r for r in stock_results if r.success]
        failed_results = [r for r in stock_results if not r.success]
        no_trade_results = [
            r for r in failed_results
            if str(r.error_reason or "").strip() in {"無交易信號", "無交易訊號"}
        ]
        total_stocks = len(stock_results)
        failed_stocks = len(failed_results)
        coverage_bp = (
            int(
                (
                    Decimal(len(successful_results)) * Decimal("10000")
                    / Decimal(total_stocks)
                ).to_integral_value(rounding=ROUND_HALF_UP)
            )
            if total_stocks
            else 0
        )

        if not successful_results:
            return {
                'total_stocks': total_stocks,
                'successful_stocks': 0,
                'failed_stocks': failed_stocks,
                'no_trade_stocks': len(no_trade_results),
                'coverage_bp': coverage_bp,
                'profitable_stocks': 0,
                'win_rate': 0.0,
                'profitable_rate_bp': 0,
                'cagr_median': 0.0,
                'mdd_median': 0.0,
                'cagr_sample_count': 0,
                'mdd_sample_count': 0,
            }

        # 計算賺錢的股票數（CAGR > 0）
        profitable_stocks = sum(1 for r in successful_results if r.cagr and r.cagr > 0)

        # 保留舊欄位名稱供相容讀取；語意是標的層級獲利比例，不是交易筆勝率。
        win_rate = profitable_stocks / len(successful_results) if successful_results else 0.0

        # 提取 CAGR 和 MDD
        cagr_values = [r.cagr for r in successful_results if r.cagr is not None]
        mdd_values = [r.mdd for r in successful_results if r.mdd is not None]

        # 計算 median
        cagr_median = np.median(cagr_values) if cagr_values else 0.0
        mdd_median = np.median(mdd_values) if mdd_values else 0.0

        profitable_rate_bp = int(
            (
                Decimal(profitable_stocks) * Decimal("10000")
                / Decimal(len(successful_results))
            ).to_integral_value(rounding=ROUND_HALF_UP)
        )

        return {
            'total_stocks': total_stocks,
            'successful_stocks': len(successful_results),
            'failed_stocks': failed_stocks,
            'no_trade_stocks': len(no_trade_results),
            'coverage_bp': coverage_bp,
            'profitable_stocks': profitable_stocks,
            # 保留舊欄位供相容讀取；UI 會以 profitable_rate 顯示正確母體語義。
            'win_rate': win_rate,
            'profitable_rate_bp': profitable_rate_bp,
            'cagr_median': cagr_median,
            'mdd_median': mdd_median,
            'cagr_sample_count': len(cagr_values),
            'mdd_sample_count': len(mdd_values),
        }

    def create_leaderboard_dataframe(
        self,
        batch_result: BatchBacktestResultDTO,
        sort_by: str = "cagr_mdd"
    ) -> pd.DataFrame:
        """
        創建排行榜 DataFrame

        Args:
            batch_result: 批次回測結果
            sort_by: 排序方式（"cagr", "sharpe", "mdd", "cagr_mdd"）

        Returns:
            排行榜 DataFrame
        """
        data = []

        for result in batch_result.stock_results:
            pf = profit_factor_projection({
                "profit_factor": result.profit_factor, "profit_factor_status": result.profit_factor_status,
                "profit_factor_semantics": result.profit_factor_semantics,
            })
            row = {
                '股票代號': result.stock_code,
                'CAGR%': result.cagr * 100 if result.cagr is not None else None,
                'Sharpe': result.sharpe if result.sharpe is not None else None,
                'MDD%': result.mdd * 100 if result.mdd is not None else None,
                'Trades': result.total_trades if result.total_trades is not None else 0,
                'WinRate%': result.win_rate * 100 if result.win_rate is not None else None,
                'PF': pf['profit_factor'],
                'PF狀態': pf['profit_factor_status'],
                'PF語意': pf['profit_factor_semantics'],
                '是否成交': '是' if result.total_trades and result.total_trades > 0 else '否',
                '失敗原因': result.error_reason or '',
                'RunID': result.run_id if result.run_id else ''
            }
            data.append(row)

        df = pd.DataFrame(data)

        # 排序
        if sort_by == "cagr":
            df = df.sort_values('CAGR%', ascending=False, na_position='last')
        elif sort_by == "sharpe":
            df = df.sort_values('Sharpe', ascending=False, na_position='last')
        elif sort_by == "mdd":
            # MDD 通常是負值；以絕對回撤幅度排序，-10% 應優於 -50%。
            df = (
                df.assign(_MDDAbs=df['MDD%'].abs())
                .sort_values(['_MDDAbs', '股票代號'], ascending=[True, True], na_position='last')
                .drop(columns=['_MDDAbs'])
            )
        elif sort_by == "cagr_mdd":
            # CAGR - MDD 權衡（CAGR 越高越好，MDD 越小越好）
            df['Score'] = df.apply(
                lambda row: (row['CAGR%'] if pd.notna(row['CAGR%']) else -999) -
                           (abs(row['MDD%']) if pd.notna(row['MDD%']) else 999),
                axis=1
            )
            df = df.sort_values('Score', ascending=False, na_position='last', kind='stable')
            df = df.drop('Score', axis=1)
        else:
            # 預設按 CAGR-MDD 排序
            df['Score'] = df.apply(
                lambda row: (row['CAGR%'] if pd.notna(row['CAGR%']) else -999) -
                           (abs(row['MDD%']) if pd.notna(row['MDD%']) else 999),
                axis=1
            )
            df = df.sort_values('Score', ascending=False, na_position='last', kind='stable')
            df = df.drop('Score', axis=1)

        return df

