"""concurrent_utils.py — 并发执行工具（提取自 inspector.run_batch 和 deploy.apply 的公共模式）。

为什么需要：巡检、下发、发现等多个模块都需要"并发执行 + 取消支持 + 进度回调"，
重复代码太多。提取成通用工具后，各模块只需关注自己的业务逻辑。
"""
from __future__ import annotations

from concurrent import futures
from typing import Callable, TypeVar

T = TypeVar("T")
R = TypeVar("R")


def run_concurrent_batch(
    items: list[T],
    worker_fn: Callable[[T], R],
    workers: int = 20,
    progress: Callable[[int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
) -> tuple[list[R], bool]:
    """并发执行一批任务，支持取消和进度回调。

    :param items: 要处理的项列表
    :param worker_fn: 处理单个项的函数
    :param workers: 最大并发数（默认 20，上限 100）
    :param progress: 进度回调 (done, total)
    :param cancel: 取消探针，返回 True 表示要求停止
    :return: (结果列表, 是否被取消)
    
    特点：
    - 取消后 2 秒内收尾返回（不强杀已启动的任务）
    - 已完成的结果照常返回
    - 未开始的任务直接撤销
    """
    results: list[R] = []
    done = 0
    cancelled = False
    total = len(items)

    ex = futures.ThreadPoolExecutor(max_workers=max(1, min(workers, 100)))
    try:
        futs = {ex.submit(worker_fn, item): item for item in items}
        pending = set(futs)
        while pending:
            if cancel is not None and cancel():
                cancelled = True
                for fut in pending:
                    fut.cancel()
                break
            finished, pending = futures.wait(
                pending, timeout=0.2, return_when=futures.FIRST_COMPLETED)
            for fut in finished:
                results.append(fut.result())
                done += 1
                if progress:
                    progress(done, total)
    finally:
        ex.shutdown(wait=False, cancel_futures=True)

    return results, cancelled


def format_cancelled_message(done: int, total: int, action: str = "执行") -> str:
    """生成取消消息（统一格式）。"""
    rest = total - done
    return f"⚠ 已取消：剩余 {rest} 台未{action}（以上为已完成部分）"