"""UpdateView 單一資料源更新 request。"""

from __future__ import annotations

from dataclasses import dataclass
import inspect
from typing import Any, Callable


ProgressCallback = Callable[[str, int], None]
CancellationCallback = Callable[[], bool]


def _supports_progress_keyword(method: Any) -> bool:
    """保留舊 service double 相容性，同時讓新 service 接收即時進度。"""
    try:
        parameters = inspect.signature(method).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        parameter.name == "progress_callback"
        or parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    )


def _supports_named_keyword(method: Any, name: str) -> bool:
    """檢查 callable 是否接受指定 callback keyword。"""
    try:
        parameters = inspect.signature(method).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        parameter.name == name
        or parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    )


def _invoke_with_optional_progress(
    method: Any,
    *args: Any,
    progress_callback: ProgressCallback | None,
    cancellation_callback: CancellationCallback | None = None,
    **kwargs: Any,
) -> Any:
    call_kwargs = dict(kwargs)
    if progress_callback is not None and _supports_progress_keyword(method):
        call_kwargs["progress_callback"] = progress_callback
    if cancellation_callback is not None:
        if _supports_named_keyword(method, "cancel_callback"):
            call_kwargs["cancel_callback"] = cancellation_callback
        elif _supports_named_keyword(method, "cancellation_callback"):
            call_kwargs["cancellation_callback"] = cancellation_callback
    return method(*args, **call_kwargs)


def _invoke_with_optional_cancellation(
    method: Any,
    *args: Any,
    cancellation_callback: CancellationCallback | None,
    **kwargs: Any,
) -> Any:
    """只對新版 service 傳遞合作式取消 callback。"""
    if cancellation_callback is not None:
        if _supports_named_keyword(method, "cancel_callback"):
            return method(*args, cancel_callback=cancellation_callback, **kwargs)
        if _supports_named_keyword(method, "cancellation_callback"):
            return method(*args, cancellation_callback=cancellation_callback, **kwargs)
    return method(*args, **kwargs)


def _map_nested_progress(
    callback: ProgressCallback | None,
    start: int,
    end: int,
) -> ProgressCallback | None:
    """把來源子流程進度映射到 UpdateView 的外層區間。"""
    if callback is None:
        return None

    def report(message: str, percentage: int) -> None:
        try:
            inner = max(0, min(100, int(percentage)))
        except (TypeError, ValueError):
            inner = 0
        mapped = start + round((end - start) * inner / 100)
        callback(message, mapped)

    return report


def _build_sqlite_sync_payload(
    sqlite_result: Any,
    *,
    source: str,
    table: str,
) -> dict[str, Any]:
    """將 sync_source_to_sqlite 回傳正規化為 UI 可讀的結構化摘要。"""
    if isinstance(sqlite_result, dict):
        payload = dict(sqlite_result)
        payload.setdefault("source", source)
        payload.setdefault("table", table)
        return payload
    return {
        "success": bool(sqlite_result),
        "source": source,
        "table": table,
        "synced_records": 0,
        "message": str(sqlite_result),
    }


def _sync_sqlite_after_source_update(
    update_service: Any,
    result: dict[str, Any],
    *,
    source: str,
    table: str,
    start_date: str | None = None,
    end_date: str | None = None,
    progress_callback: ProgressCallback | None = None,
    progress_percentage: int = 75,
    progress_message: str = "",
    cancellation_callback: CancellationCallback | None = None,
) -> tuple[dict[str, Any], bool]:
    """在單一來源下載或合併完成後，視設定增量同步至對應 SQLite 資料表。"""
    has_industry_captures = bool(
        source == "industry_index"
        and getattr(update_service, "_pending_industry_capture_manifests", None)
    )
    if not bool(getattr(getattr(update_service, "config", None), "use_sqlite", False)) and not has_industry_captures:
        return result, False
    sync_method = getattr(update_service, "sync_source_to_sqlite", None)
    if not callable(sync_method):
        return result, False
    if progress_callback and progress_message:
        progress_callback(progress_message, progress_percentage)
    if cancellation_callback is not None and cancellation_callback():
        return {
            "success": False,
            "cancelled": True,
            "message": f"已取消：{progress_message or source}",
            "updated_dates": list(result.get("updated_dates", [])),
            "failed_dates": list(result.get("failed_dates", [])),
        }, True

    if start_date is not None and end_date is not None:
        sync_args: tuple[Any, ...] = (source, start_date, end_date)
    else:
        try:
            positional = [
                p
                for p in inspect.signature(sync_method).parameters.values()
                if p.kind in (
                    inspect.Parameter.POSITIONAL_ONLY,
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                )
            ]
        except (TypeError, ValueError):
            positional = []
        if len(positional) >= 3:
            sync_args = (source, None, None)
        else:
            sync_args = (source,)
    sqlite_result = _invoke_with_optional_cancellation(
        sync_method,
        *sync_args,
        cancellation_callback=cancellation_callback,
    )
    sqlite_sync = _build_sqlite_sync_payload(
        sqlite_result, source=source, table=table
    )
    result["sqlite_sync"] = sqlite_sync
    if isinstance(sqlite_result, dict) and sqlite_result.get("cancelled"):
        return sqlite_result, True

    warnings = list(result.get("warnings", []))
    if not sqlite_sync.get("success", True):
        result["success"] = False
        warnings.append(
            f"同步 {source} 到 SQLite 失敗: {sqlite_sync.get('message', 'unknown error')}"
        )
    else:
        result["synced_records"] = int(result.get("synced_records", 0)) + int(
            sqlite_sync.get("synced_records", 0) or 0
        )
    if warnings:
        result["warnings"] = list(dict.fromkeys(warnings))
    return result, False


def _normalize_operation_result(result: Any, *, default_message: str) -> dict[str, Any]:
    """確保單一來源／合併回傳可安全附加同步摘要。"""
    if isinstance(result, dict):
        return dict(result)
    return {"success": bool(result), "message": default_message}


def _wrap_merge_progress(progress_callback: ProgressCallback | None) -> ProgressCallback | None:
    """保留合併原始百分比回報，只將 100% 留給後續 SQLite 同步收尾。"""
    if progress_callback is None:
        return None

    def report_merge(message: str, percentage: int) -> None:
        pct = max(0, int(percentage))
        progress_callback(message, 95 if pct >= 100 else pct)

    return report_merge


def run_daily_merge_and_sync(
    update_service: Any,
    *,
    force_all: bool = False,
    progress_callback: ProgressCallback | None = None,
    cancellation_callback: CancellationCallback | None = None,
) -> dict[str, Any]:
    """合併每日股價 CSV，並以日檔逐鍵同步 SQLite。"""
    if cancellation_callback is not None and cancellation_callback():
        return {
            "success": False,
            "cancelled": True,
            "message": "已取消：每日股價合併尚未開始",
            "merged_files": 0,
            "total_records": 0,
        }
    merge_progress = _wrap_merge_progress(progress_callback)
    raw_result = _invoke_with_optional_progress(
        update_service.merge_daily_data,
        force_all=force_all,
        progress_callback=merge_progress,
        cancellation_callback=cancellation_callback,
    )
    result = _normalize_operation_result(raw_result, default_message="每日股價合併完成")
    if result.get("cancelled") or not result.get("success", False):
        return result

    result, cancelled = _sync_sqlite_after_source_update(
        update_service,
        result,
        source="daily_price_files",
        table="daily_prices",
        progress_callback=progress_callback,
        progress_percentage=96,
        progress_message="同步每日股價至 SQLite",
        cancellation_callback=cancellation_callback,
    )
    if cancelled:
        return result
    if progress_callback and result.get("success", False):
        progress_callback("每日股價合併與 SQLite 同步完成", 100)
    return result


def run_broker_branch_merge_and_sync(
    update_service: Any,
    *,
    progress_callback: ProgressCallback | None = None,
    cancellation_callback: CancellationCallback | None = None,
) -> dict[str, Any]:
    """合併券商分點 CSV，並在啟用 SQLite 時同步至 broker_flows。"""
    if cancellation_callback is not None and cancellation_callback():
        return {
            "success": False,
            "cancelled": True,
            "message": "已取消：券商分點合併尚未開始",
            "merged_branches": [],
            "merged_files": 0,
            "new_records": 0,
            "total_records": 0,
        }
    merge_progress = _wrap_merge_progress(progress_callback)
    raw_result = _invoke_with_optional_progress(
        update_service.merge_broker_branch_data,
        progress_callback=merge_progress,
        cancellation_callback=cancellation_callback,
    )
    result = _normalize_operation_result(raw_result, default_message="券商分點合併完成")
    if result.get("cancelled") or not result.get("success", False):
        return result

    result, cancelled = _sync_sqlite_after_source_update(
        update_service,
        result,
        source="broker_branch",
        table="broker_flows",
        progress_callback=progress_callback,
        progress_percentage=96,
        progress_message="同步券商分點至 SQLite",
        cancellation_callback=cancellation_callback,
    )
    if cancelled:
        return result
    if progress_callback and result.get("success", False):
        progress_callback("券商分點合併與 SQLite 同步完成", 100)
    return result


@dataclass(frozen=True)
class SourceUpdateRequest:
    update_type: str
    start_date: str
    end_date: str

    def execute(
        self,
        update_service: Any,
        *,
        update_tpex_daily_prices: Callable[[str, str], dict[str, Any]],
        tpex_warning_messages: Callable[[dict[str, Any]], list[str]],
        progress_callback: ProgressCallback | None = None,
        cancellation_callback: CancellationCallback | None = None,
    ) -> dict[str, Any]:
        if cancellation_callback is not None and cancellation_callback():
            return {
                "success": False,
                "cancelled": True,
                "message": "已取消：每日資料更新尚未開始",
                "updated_dates": [],
                "failed_dates": [],
            }
        if self.update_type == "daily":
            return self._execute_daily(
                update_service,
                update_tpex_daily_prices=update_tpex_daily_prices,
                tpex_warning_messages=tpex_warning_messages,
                progress_callback=progress_callback,
                cancellation_callback=cancellation_callback,
            )
        if self.update_type == "market":
            return self._execute_download_and_sync(
                update_service,
                download_fn=lambda: _invoke_with_optional_cancellation(
                    update_service.update_market,
                    self.start_date,
                    self.end_date,
                    cancellation_callback=cancellation_callback,
                ),
                download_label="更新大盤指數資料",
                sync_source="market_index",
                sync_table="market_indices",
                sync_label="同步大盤指數至 SQLite",
                progress_callback=progress_callback,
                cancellation_callback=cancellation_callback,
            )
        if self.update_type == "industry":
            return self._execute_download_and_sync(
                update_service,
                download_fn=lambda: _invoke_with_optional_cancellation(
                    update_service.update_industry,
                    self.start_date,
                    self.end_date,
                    cancellation_callback=cancellation_callback,
                ),
                download_label="更新產業指數資料",
                sync_source="industry_index",
                sync_table="industry_indices",
                sync_label="同步產業指數至 SQLite",
                sync_on_partial_captures=True,
                progress_callback=progress_callback,
                cancellation_callback=cancellation_callback,
            )
        if self.update_type == "broker_branch":
            nested_progress = _map_nested_progress(progress_callback, 15, 75)
            return self._execute_download_and_sync(
                update_service,
                download_fn=lambda: _invoke_with_optional_progress(
                    update_service.update_broker_branch,
                    start_date=self.start_date,
                    end_date=self.end_date,
                    progress_callback=nested_progress,
                    cancellation_callback=cancellation_callback,
                ),
                download_label="更新券商分點資料",
                sync_source="broker_branch_files",
                sync_table="broker_flows",
                sync_label="同步券商分點至 SQLite",
                sync_start_date=self.start_date,
                sync_end_date=self.end_date,
                progress_callback=progress_callback,
                cancellation_callback=cancellation_callback,
            )
        raise ValueError(f"未知的更新類型：{self.update_type}")

    @staticmethod
    def _execute_download_and_sync(
        update_service: Any,
        *,
        download_fn: Callable[[], Any],
        download_label: str,
        sync_source: str,
        sync_table: str,
        sync_label: str,
        sync_start_date: str | None = None,
        sync_end_date: str | None = None,
        sync_on_partial_captures: bool = False,
        progress_callback: ProgressCallback | None = None,
        cancellation_callback: CancellationCallback | None = None,
    ) -> dict[str, Any]:
        """執行單一來源下載，並在完成或具備有效 capture 時同步 SQLite。"""
        if progress_callback:
            progress_callback(download_label, 15)
        raw_result = download_fn()
        result = _normalize_operation_result(raw_result, default_message=f"{download_label}完成")
        if result.get("cancelled"):
            return result
        original_success = bool(result.get("success", False))
        has_partial_captures = bool(
            sync_on_partial_captures
            and (
                result.get("capture_manifests")
                or result.get("partial_capture")
                or result.get("captured_markets")
            )
        )
        if not original_success and not has_partial_captures:
            return result

        result, cancelled = _sync_sqlite_after_source_update(
            update_service,
            result,
            source=sync_source,
            table=sync_table,
            start_date=sync_start_date,
            end_date=sync_end_date,
            progress_callback=progress_callback,
            progress_percentage=78,
            progress_message=sync_label,
            cancellation_callback=cancellation_callback,
        )
        if cancelled:
            return result
        # 若原本為 partial capture 失敗批次，不能因為已投影成功日期就把整批標成成功。
        if not original_success:
            result["success"] = False
        elif progress_callback and result.get("success", False):
            progress_callback(f"{download_label}完成", 100)
        return result

    def _execute_daily(
        self,
        update_service: Any,
        *,
        update_tpex_daily_prices: Callable[[str, str], dict[str, Any]],
        tpex_warning_messages: Callable[[dict[str, Any]], list[str]],
        progress_callback: ProgressCallback | None,
        cancellation_callback: CancellationCallback | None,
    ) -> dict[str, Any]:
        def cancelled(message: str) -> dict[str, Any]:
            if progress_callback:
                progress_callback(message, 100)
            return {
                "success": False,
                "cancelled": True,
                "message": message,
                "updated_dates": [],
                "failed_dates": [],
            }

        if progress_callback:
            progress_callback("更新 TWSE 每日股價", 15)
        if cancellation_callback is not None and cancellation_callback():
            return cancelled("已取消：TWSE 每日股價更新")
        twse_progress = _map_nested_progress(progress_callback, 15, 30)
        result = _invoke_with_optional_progress(
            update_service.update_daily,
            self.start_date,
            self.end_date,
            progress_callback=twse_progress,
            cancellation_callback=cancellation_callback,
        )
        if isinstance(result, dict) and result.get("cancelled"):
            return result
        if not result.get("success", False):
            # TWSE 若已明確失敗，不能拿既有日檔繼續做 TPEX／SQLite／指標寫入。
            # 只有成功但帶有 no_data_skipped_dates 的官方無交易日才允許繼續。
            warnings = list(result.get("warnings", []))
            failed_dates = [
                str(item)
                for item in result.get("failed_dates", [])
                if str(item).strip()
            ]
            if failed_dates:
                warnings.append(f"TWSE 每日股價缺少日期：{', '.join(sorted(set(failed_dates)))}")
            result["warnings"] = list(dict.fromkeys(warnings))
            if progress_callback:
                progress_callback("TWSE 每日股價更新失敗，已停止後續寫入", 30)
            return result
        if progress_callback:
            progress_callback("更新 TPEX 每日收盤行情", 30)
        if cancellation_callback is not None and cancellation_callback():
            return cancelled("已取消：TPEX 每日股價更新")
        tpex_progress = _map_nested_progress(progress_callback, 30, 50)
        tpex_result = _invoke_with_optional_progress(
            update_tpex_daily_prices,
            self.start_date,
            self.end_date,
            progress_callback=tpex_progress,
            cancellation_callback=cancellation_callback,
        )
        if isinstance(tpex_result, dict) and tpex_result.get("cancelled"):
            return tpex_result
        warnings = list(result.get("warnings", []))
        tpex_warnings = tpex_warning_messages(tpex_result)
        if tpex_result.get("success", False) and not tpex_warnings:
            result["message"] = (
                f"{result.get('message', '每日股票數據更新完成')}\n"
                f"TPEX 每日股價更新: {tpex_result.get('message', '完成')}"
            )
            result["updated_dates"] = list(result.get("updated_dates", [])) + list(
                tpex_result.get("updated_dates", [])
            )
        else:
            result["success"] = False
            if tpex_warnings:
                warnings.extend(f"TPEX 每日股價更新: {item}" for item in tpex_warnings)
            else:
                warnings.append(
                    f"TPEX 每日股價更新: {tpex_result.get('message', 'unknown error')}"
                )
            result["message"] = (
                f"{result.get('message', '每日股票數據更新完成')}\n"
                f"TPEX 每日股價更新未完整：{tpex_result.get('message', 'unknown error')}"
            )

        if progress_callback:
            progress_callback("同步每日股價到 SQLite", 55)
        if cancellation_callback is not None and cancellation_callback():
            return cancelled("已取消：每日股價 SQLite 同步")
        sqlite_result = _invoke_with_optional_cancellation(
            update_service.sync_source_to_sqlite,
            "daily_price_files",
            self.start_date,
            self.end_date,
            cancellation_callback=cancellation_callback,
        )
        # 保留結構化同步結果，讓 UI 不必只從自然語言 message 猜測
        # SQLite 是否真的完成，以及實際寫入了多少筆。
        sqlite_sync = _build_sqlite_sync_payload(
            sqlite_result,
            source="daily_price_files",
            table="daily_prices",
        )
        result["sqlite_sync"] = sqlite_sync
        if isinstance(sqlite_result, dict) and sqlite_result.get("cancelled"):
            return sqlite_result
        if not sqlite_sync.get("success", True):
            result["success"] = False
            warnings.append(
                "同步 daily_price_files 到 SQLite 失敗: "
                f"{sqlite_sync.get('message', 'unknown error')}"
            )
            result["warnings"] = list(dict.fromkeys(warnings))
            return result
        else:
            result["synced_records"] = int(result.get("synced_records", 0)) + int(
                sqlite_sync.get("synced_records", 0) or 0
            )

        if progress_callback:
            progress_callback("更新技術指標（增量）", 85)
        if cancellation_callback is not None and cancellation_callback():
            return cancelled("已取消：技術指標計算")

        def report_indicator_progress(message: str, percentage: int) -> None:
            """把技術計算的局部進度壓在單一來源流程的 85–99%。"""
            if progress_callback is None:
                return
            try:
                inner = max(0, min(100, int(percentage)))
            except (TypeError, ValueError):
                inner = 0
            progress_callback(message, 85 + round(inner * 0.14))

        indicator_result = _invoke_with_optional_progress(
            update_service.calculate_technical_indicators,
            target_stock=None,
            force_all=False,
            start_date=None,
            progress_callback=report_indicator_progress,
            cancellation_callback=cancellation_callback,
        )
        if isinstance(indicator_result, dict) and indicator_result.get("cancelled"):
            return indicator_result
        if not indicator_result.get("success", False):
            result["success"] = False
            warnings.append(
                f"技術指標計算失敗: {indicator_result.get('message', 'unknown error')}"
            )
        if warnings:
            result["warnings"] = list(dict.fromkeys(warnings))
        if progress_callback and result.get("success", False):
            progress_callback("每日資料更新完成", 100)
        return result
