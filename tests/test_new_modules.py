"""webhook / change_window / drift 三个新模块的行为测试（M3 回归）。

不连任何真实设备与外部系统：HTTP 投递用打桩，时间窗口用固定 datetime。
"""
import time
from datetime import datetime

from jalur.sdn.events import EventBus
from jalur.sdn.webhook import (WebhookConfig, WebhookManager, _validate_url)
from jalur.sdn.change_window import ChangeWindow, ChangeWindowManager


# ── webhook ────────────────────────────────────────────────────────

def test_webhook_subscribes_and_delivers():
    """EventBus 事件 → 匹配的 webhook 收到投递（subscribe 参数序 + topic 字段）。"""
    bus = EventBus()
    mgr = WebhookManager(bus=bus)

    received = []

    def fake_send(webhook, payload):
        received.append(payload)
        return 200, ""

    mgr._send_http = fake_send
    mgr.add_webhook(WebhookConfig(name="t", url="http://example.invalid/hook",
                                  events=["config."]))

    bus.publish("config.drift", "有差异", severity="warning")
    bus.publish("device.up", "上线了")          # 不匹配 events=["config."]，不应投递
    _wait_until(lambda: len(received) >= 1, timeout=3.0)

    assert len(received) == 1, f"应只投递匹配 topic 的事件，实际 {len(received)}"
    assert received[0]["event"] == "config.drift"
    assert received[0]["severity"] == "warning"


def test_webhook_rejects_non_http_url():
    """file:// 等本地协议一律拒绝（SSRF 防线）。"""
    import pytest
    with pytest.raises(ValueError):
        _validate_url("file:///etc/passwd")
    with pytest.raises(ValueError):
        _validate_url("gopher://x/y")
    mgr = WebhookManager()
    with pytest.raises(ValueError):
        mgr.add_webhook(WebhookConfig(name="bad", url="ftp://h/p"))


def test_webhook_config_to_dict_omits_secret():
    """序列化输出不得携带 secret。"""
    cfg = WebhookConfig(name="s", url="http://x/y", secret="topsecret")
    assert "secret" not in cfg.to_dict()


def _wait_until(cond, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


# ── change_window ──────────────────────────────────────────────────

def test_change_window_midnight_crossing():
    """跨午夜窗口（周五 22:00-06:00）：周六凌晨仍属窗口内。"""
    w = ChangeWindow(name="night", days_of_week=[4], start_time="22:00", end_time="06:00")

    fri_23 = datetime(2026, 12, 11, 23, 0)     # 周五（weekday=4）
    sat_01 = datetime(2026, 12, 12, 1, 0)      # 周六凌晨：前一天开的窗口还没关
    sat_23 = datetime(2026, 12, 12, 23, 0)     # 周六晚：没开窗
    fri_12 = datetime(2026, 12, 11, 12, 0)     # 周五白天：没到开窗时间

    assert w.is_active(fri_23) is True
    assert w.is_active(sat_01) is True, "跨午夜的凌晨段应继承前一天的窗口"
    assert w.is_active(sat_23) is False
    assert w.is_active(fri_12) is False


def test_change_window_normal():
    """普通窗口（周一到五 02:00-06:00）回归。"""
    w = ChangeWindow(name="dawn", days_of_week=[0, 1, 2, 3, 4],
                     start_time="02:00", end_time="06:00")

    assert w.is_active(datetime(2026, 12, 7, 3, 0)) is True     # 周一凌晨
    assert w.is_active(datetime(2026, 12, 7, 10, 0)) is False    # 周一上午
    assert w.is_active(datetime(2026, 12, 12, 3, 0)) is False    # 周六凌晨


def test_change_window_manager_empty_is_open():
    """无窗口规则 = 随时可变更。"""
    mgr = ChangeWindowManager()
    assert mgr.is_open() is True
    ok, report = mgr.check_and_report()
    assert ok and "无窗口限制" in report
