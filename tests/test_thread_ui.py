"""线程模型红线：后台线程不碰 Tk（统一走 app.post_ui 投递队列）。

覆盖三件事：
1. post_ui 的回调在**主线程**执行（回调要碰 Tk，只能在主线程跑）；
2. 窗口关闭后投递是 no-op——这正是原来跨线程 after 的失败路径
   （worker 里抛 RuntimeError: main thread is not in main loop）；
3. 源码级回归围栏：页面层不得再出现 self.app.after(...)（除主线程定时器）。
"""
from __future__ import annotations

import ast
import os
import threading
import time

import pytest
import tkinter as tk

pytest.importorskip("tkinter")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES = os.path.join(ROOT, "src", "netwright", "pages")

# 页面层唯一合法的 self.app.after：运维中心的 60 秒轮询定时器（主线程调用）
ALLOWED_APP_AFTER = {("ops.py", "_schedule_drift")}


def _drain(app, until=None, timeout=5.0):
    """转事件循环直到回调被执行（投递队列的定时器间隔是 40ms）。

    给了 until 就提前收尾——否则每个用例都要白等满 timeout。
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        app.update()
        if until is not None and until():
            return True
        time.sleep(0.02)
    return until is None


def test_post_ui_runs_callback_on_main_thread(app):
    """回调必须在主线程跑——worker 只负责入队。"""
    seen: dict = {}

    def cb():
        seen["thread"] = threading.current_thread()
        seen["done"] = True

    worker = threading.Thread(target=lambda: app.post_ui(cb))
    worker.start()
    worker.join()
    assert "done" not in seen, "回调不该在 worker 线程里直接执行"

    _drain(app, until=lambda: "done" in seen)
    assert seen.get("done"), "回调没有被主线程取出执行"
    assert seen["thread"] is threading.main_thread(), "回调跑在了非主线程上"


def test_post_ui_is_noop_after_closing(app):
    """窗口关闭后投递必须是 no-op，不能抛 RuntimeError。"""
    was = app._closing
    app._closing = True
    try:
        errors: list = []

        def worker():
            try:
                app.post_ui(lambda: None)
            except Exception as exc:      # noqa: BLE001
                errors.append(exc)

        t = threading.Thread(target=worker)
        t.start()
        t.join()
        assert not errors, f"关闭后投递抛异常：{errors}"
    finally:
        app._closing = was


def test_drain_swallows_tclerror_and_app_survives(app):
    """回调抛 TclError（控件已销毁）时不能把界面带崩。"""
    ran: list = []

    def bad():
        ran.append(1)
        raise tk.TclError("控件已销毁")

    app.post_ui(bad)
    _drain(app, until=lambda: bool(ran))
    assert ran, "回调没有被执行"
    app.update()          # 应用仍然活着


def test_pages_never_schedule_ui_from_app_after():
    """红线围栏：后台线程不得直接调 after(...)。

    新的后台线程统一用 app.post_ui(...)，它只做 queue.put，不碰 Tk。
    两条规则：
    1. worker() 里不许出现任何 after(...) 调用（self.after / self.app.after 都算）；
    2. 页面层只有运维中心那个 60s 主线程定时器可以用 self.app.after。
    """
    offenders: list = []
    for name in sorted(os.listdir(PAGES)):
        if not name.endswith(".py"):
            continue
        with open(os.path.join(PAGES, name), encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=name)
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            for sub in ast.walk(node):
                if not (isinstance(sub, ast.Call)
                        and isinstance(sub.func, ast.Attribute)
                        and sub.func.attr == "after"):
                    continue
                target = sub.func.value
                is_app = isinstance(target, ast.Attribute) and target.attr == "app"
                is_self = isinstance(target, ast.Name) and target.id == "self"
                if node.name == "worker" and (is_app or is_self):
                    offenders.append(f"{name}:{sub.lineno} 在 worker() 里调了 after()")
                elif is_app and (name, node.name) not in ALLOWED_APP_AFTER:
                    offenders.append(f"{name}:{sub.lineno} 在 {node.name}() 里")
    assert not offenders, ("页面层又出现了后台线程直接调 after 的写法"
                           "（请改用 app.post_ui）：\n" + "\n".join(offenders))
