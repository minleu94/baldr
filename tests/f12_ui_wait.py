"""Bounded Qt event-loop wait for the F12 journey."""

from __future__ import annotations

import time
from typing import Any


def wait_until(app: Any, predicate: Any, *, timeout: float, label: str) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError(f"timed out waiting for {label}")
