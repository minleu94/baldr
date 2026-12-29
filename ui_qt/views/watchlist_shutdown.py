"""觀察清單背景工作與子控制項的關閉排空檢查。"""
from collections.abc import Iterable
from typing import Protocol


class ShutdownControl(Protocol):
    def begin_shutdown(self) -> bool | None: ...


class RunningWorker(Protocol):
    def isRunning(self) -> bool: ...


def finish_watchlist_shutdown(
    strip: ShutdownControl | None,
    workers: Iterable[RunningWorker],
    technical: ShutdownControl,
    price: ShutdownControl,
    h20: ShutdownControl | None,
) -> bool:
    """每次均通知所有控制項，直到視覺條和載入工作全部結束。"""
    strip_result = strip.begin_shutdown() if strip is not None else True
    load_finished = not any(worker.isRunning() for worker in workers)
    technical_finished = technical.begin_shutdown()
    price_finished = price.begin_shutdown()
    h20_finished = h20.begin_shutdown() if h20 is not None else True
    return all((strip_result is None or strip_result, load_finished,
                technical_finished, price_finished, h20_finished))
