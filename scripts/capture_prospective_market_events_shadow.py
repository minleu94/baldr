"""CLI：執行 Forward 前瞻市場事件 Stage 1 影子擷取（零 SQLite 寫入）。"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from data_module.prospective_market_event_shadow_capture import (
    FetchResponse,
    ShadowSourceEndpoint,
    capture_stage1_shadow_batch,
)


def _http_fetch(endpoint: ShadowSourceEndpoint, *, timeout_seconds: float = 20.0) -> FetchResponse:
    started = datetime.now(timezone.utc).isoformat()
    data = urlencode(endpoint.request_form).encode("ascii") if endpoint.request_form else None
    req = Request(
        endpoint.url,
        data=data,
        headers={"Accept": "application/json", "User-Agent": "baldr-shadow-capture/1.0"},
    )
    with urlopen(req, timeout=timeout_seconds) as resp:  # noqa: S310
        body = resp.read()
        completed = datetime.now(timezone.utc).isoformat()
        return FetchResponse(
            final_url=str(resp.geturl()),
            http_status=int(resp.status),
            body=body,
            request_started_at=started,
            response_body_completed_at=completed,
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Forward Stage 1 影子市場事件擷取（不寫 SQLite）")
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--capture-date", required=True, help="YYYY-MM-DD (Asia/Taipei)")
    parser.add_argument("--timeout-seconds", type=float, default=20.0)
    args = parser.parse_args(argv)
    result = capture_stage1_shadow_batch(
        output_root=args.output_root,
        capture_date=args.capture_date,
        fetcher=lambda ep: _http_fetch(ep, timeout_seconds=args.timeout_seconds),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "captured_complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
