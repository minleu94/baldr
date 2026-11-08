"""Bounded CLI for prospective local candidate forward-capture in the ML arena.

Only market-data endpoints are accessed; never invokes trading/order/account APIs.
Requires explicit --symbol arguments; does not embed or assume stock symbols.
Reuses data_module/fubon_readonly_runtime.py for credentials.
Never logs, prints, or serializes credentials, tokens, or certificate paths/passwords.
Candidate-only research artifacts; separate from DATA_ROOT, databases, and Drive/Colab.
"""

from __future__ import annotations

import argparse
import datetime
import math
import os
from pathlib import Path
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data_module.fubon_readonly_runtime import load_fubon_readonly_runtime
from data_module.ml_arena_forward_capture import (
    CaptureConfig,
    MAX_SYMBOLS,
    REQUEST_TIMEOUT_SECONDS,
    SYMBOL_REGEX,
    WEBSOCKET_OPERATION_TIMEOUT_SECONDS,
    capture_close_phase,
    capture_open_phase,
    create_run_directory,
    execute_bounded_request,
    sanitize_error_class,
    validate_output_root,
    validate_capture_window,
)


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Prospective candidate forward-capture CLI for ML arena evaluation.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--phase",
        choices=["close", "open"],
        required=True,
        help="Capture phase: 'close' for 240-calendar-day daily candles; 'open' for quotes and IR0001 WebSocket.",
    )
    parser.add_argument(
        "--source-date",
        required=True,
        help="Capture session date formatted as YYYY-MM-DD.",
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path("output/ml_arena_forward_capture"),
        help="Local directory destination for create-only candidate run folders.",
    )
    parser.add_argument(
        "--symbol",
        action="append",
        required=True,
        help="Explicit alphanumeric market symbol supplied by the operator. Repeat for each symbol; maximum 100.",
    )
    parser.add_argument(
        "--max-wait-seconds",
        type=float,
        default=600.0,
        help="Maximum wait time in seconds for open-phase streaming through 09:05:00 cutoff.",
    )
    return parser.parse_args(argv)


def _load_credentials():
    """Load read-only credentials from environment or Windows Credential Manager."""
    try:
        from keyring import get_password
    except ImportError:
        def get_password(service: str, username: str) -> str | None:
            return None

    return load_fubon_readonly_runtime(os.environ, get_password)


def main(argv: list[str] | None = None) -> int:
    args = parse_arguments(argv)

    # 1. 驗證來源日期格式。
    try:
        source_date = datetime.datetime.strptime(args.source_date, "%Y-%m-%d").date()
    except ValueError:
        print(f"error: invalid --source-date format '{args.source_date}'; expected YYYY-MM-DD")
        return 2

    # 2. 驗證明確指定的標的。
    raw_symbols = args.symbol or []
    deduped_symbols = list(dict.fromkeys(s.strip().upper() for s in raw_symbols if s.strip()))

    if not deduped_symbols:
        print("error: at least one explicit --symbol is required")
        return 2

    if len(deduped_symbols) > MAX_SYMBOLS:
        print(f"error: symbol count ({len(deduped_symbols)}) exceeds maximum allowed bound of {MAX_SYMBOLS}")
        return 2

    for sym in deduped_symbols:
        if not SYMBOL_REGEX.match(sym):
            print(f"error: symbol '{sym}' does not match expected alphanumeric pattern (4-6 characters)")
            return 2

    # 3. 驗證輸出目的地。
    try:
        validated_root = validate_output_root(args.output_root)
    except Exception as exc:
        print("error: --output-root must be the exact project output/ml_arena_forward_capture directory")
        return 2

    if not math.isfinite(args.max_wait_seconds):
        print("error: --max-wait-seconds must be finite")
        return 2
    try:
        config = CaptureConfig(
            phase=args.phase,
            source_date=source_date,
            symbols=tuple(deduped_symbols),
            output_root=validated_root,
            max_symbols=MAX_SYMBOLS,
            max_wait_seconds=args.max_wait_seconds,
        )
        validate_capture_window(config)
    except Exception as exc:
        print(f"error: capture window is invalid: {exc}")
        return 2

    # 4. 解析唯讀憑證。
    credentials = _load_credentials()
    if credentials is None:
        print("error: missing Fubon read-only credentials (environment or Windows Credential Manager)")
        return 2

    # 5. 初始化富邦 SDK 並完成驗證。
    try:
        from fubon_neo.sdk import FubonSDK
    except ImportError:
        print("error: fubon_neo SDK is not installed in the active environment")
        return 2

    try:
        sdk = FubonSDK()
        login = execute_bounded_request(
            lambda: sdk.apikey_login(
                credentials.personal_id,
                credentials.api_key,
                credentials.cert_path,
                credentials.cert_pass,
            ),
            timeout_seconds=REQUEST_TIMEOUT_SECONDS,
        )
        if not getattr(login, "is_success", False):
            print("error: authentication was rejected by the provider")
            return 1
        # 歷史與即時行情端點共用初始化後的唯讀 market-data client。
        execute_bounded_request(
            sdk.init_realtime,
            timeout_seconds=WEBSOCKET_OPERATION_TIMEOUT_SECONDS,
        )
    except Exception as auth_err:
        print(f"error: authentication failed: {sanitize_error_class(auth_err)}")
        return 1

    # 6. 建立本次執行目錄。
    try:
        run_dir = create_run_directory(validated_root, args.phase, source_date)
    except Exception as dir_err:
        print(f"error: failed creating candidate run directory: {sanitize_error_class(dir_err)}")
        return 1

    print(f"starting candidate forward capture | phase={config.phase} | date={config.source_date} | symbols={len(config.symbols)}")
    print(f"run directory: {run_dir}")

    # 7. 執行擷取階段。
    try:
        if config.phase == "close":
            manifest, captures = capture_close_phase(sdk, config, run_dir)
            succeeded = manifest.summary.get("succeeded", 0)
            degraded = manifest.summary.get("degraded", 0)
            failed = manifest.summary.get("failed", 0)
            print(
                f"close phase finished: status={manifest.run_status} | "
                f"succeeded={succeeded} | degraded={degraded} | failed={failed} | "
                f"data_artifact_bytes={manifest.summary.get('data_artifact_bytes', 0)}"
            )
        elif config.phase == "open":
            manifest, quote_captures, index_capture = capture_open_phase(sdk, config, run_dir)
            succeeded = manifest.summary.get("quotes_succeeded", 0)
            degraded = manifest.summary.get("quotes_degraded", 0)
            failed = manifest.summary.get("quotes_failed", 0)
            ws_events = manifest.summary.get("websocket_events_recorded", 0)
            ws_status = manifest.summary.get("websocket_status", "unknown")
            print(
                f"open phase finished: status={manifest.run_status} | "
                f"quotes_succeeded={succeeded} | quotes_degraded={degraded} | quotes_failed={failed} | "
                f"ir0001_events={ws_events} (ws_status={ws_status}) | "
                f"data_artifact_bytes={manifest.summary.get('data_artifact_bytes', 0)}"
            )
        else:
            print(f"error: unsupported phase '{config.phase}'")
            return 2

    except Exception as run_err:
        print(f"error: capture failed: {sanitize_error_class(run_err)}")
        return 1

    # 執行不完整或結果降級時，CLI 必須回傳非零狀態碼。
    if not manifest.is_complete or manifest.is_degraded:
        if manifest.summary.get("manifest_written") is False:
            print("error: run_manifest.json could not be written; inspect the run directory for partial artifacts")
        print(f"warning: run completed with degraded or incomplete status: {manifest.run_status}")
        return 3

    print(f"candidate capture completed cleanly: {run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
