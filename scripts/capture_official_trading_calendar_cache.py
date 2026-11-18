"""Capture one bounded TWSE annual calendar response into repo output.

The command is an explicit source-maintenance operation. After
``--confirm-network`` it makes one OpenAPI GET and, on a year mismatch,
one official RWD GET. It records the accepted response bytes and
headers, and creates an immutable cache file under the repository ``output``
tree.  It never writes the market database, a formal clock, or a Paper ledger.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import json
import sys
from typing import Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_module.official_phase3c_fetcher import safe_request  # noqa: E402
from data_module.official_trading_calendar_cache import (  # noqa: E402
    capture_twse_calendar_cache,
    write_twse_calendar_cache,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", required=True, type=int)
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="新的 immutable cache 檔案，必須位於 repository output 下。",
    )
    parser.add_argument(
        "--confirm-network",
        action="store_true",
        help="允許向 TWSE 查詢年度休市表；OpenAPI 回錯年份時改用官方 RWD 查一次。",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if not args.confirm_network:
        _print_blocked(
            "未帶 --confirm-network；不發官方請求，也不建立 cache。"
        )
        return 1

    output = args.output.expanduser().resolve()
    allowed_root = (ROOT / "output").resolve()
    try:
        output.relative_to(allowed_root)
    except ValueError:
        _print_blocked("cache output 必須位於 repository output 下。")
        return 2

    requested_at = datetime.now(timezone.utc)
    network_attempts = 0

    def counted_request(
        url: str, *, params: dict[str, str], timeout_seconds: int, max_attempts: int
    ):
        nonlocal network_attempts
        network_attempts += 1
        return safe_request(
            url, params=params, timeout_seconds=timeout_seconds, max_attempts=max_attempts
        )

    try:
        cache = capture_twse_calendar_cache(
            calendar_year=args.year,
            requested_at=requested_at,
            clock=lambda: datetime.now(timezone.utc),
            request_fn=counted_request,
            timeout_seconds=10,
        )
        file_hash = write_twse_calendar_cache(
            output,
            cache,
            allowed_root=allowed_root,
        )
    except (OSError, RuntimeError, ValueError) as error:
        _print_blocked(f"{type(error).__name__}: {error}", network_attempts=network_attempts)
        return 2

    print(
        json.dumps(
            {
                "status": "official_calendar_cache_captured",
                "path": str(output),
                "file_sha256": file_hash,
                "content_sha256": cache["content_sha256"],
                "network_attempts": network_attempts,
                "schema_version": cache["schema_version"],
                "calendar_year": cache["calendar_year"],
                "coverage": cache["coverage"],
                "source": cache["source"],
                "captured_at_utc": cache["captured_at_utc"],
                "expires_at_utc": cache["expires_at_utc"],
                "candidate_only": True,
                "formal_clock_created": False,
                "formal_paths_written": False,
                "market_db_written": False,
                "paper_ledger_written": False,
                "broker_order_allowed": False,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


def _print_blocked(reason: str, *, network_attempts: int = 0) -> None:
    print(
        json.dumps(
            {
                "status": "blocked",
                "reason": reason,
                "network_attempts": network_attempts,
                "candidate_only": True,
                "formal_clock_created": False,
                "formal_paths_written": False,
                "market_db_written": False,
                "paper_ledger_written": False,
                "broker_order_allowed": False,
            },
            ensure_ascii=False,
            sort_keys=True,
        ),
        file=sys.stderr,
    )


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
