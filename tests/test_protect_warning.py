"""凭据保护降级必须可见：DPAPI 不可用时密码明文落盘，不能静默。"""
from __future__ import annotations

import base64
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from netwright.lib import secrets                       # noqa: E402
from netwright.lib.inventory import Device, Inventory   # noqa: E402


def _plain(pwd: str) -> str:
    return "plain:" + base64.b64encode(pwd.encode("utf-8")).decode("ascii")


def _encrypted(pwd: str) -> str:
    return "dpapi:" + base64.b64encode(pwd.encode("utf-8")).decode("ascii")


def test_protect_roundtrip_unchanged():
    """加密/解密往返不受影响（老数据仍能读）。"""
    token = secrets.protect("Pass@123")
    assert secrets.protection_kind(token) in ("dpapi", "plain")
    assert secrets.unprotect(token) == "Pass@123"


def test_plain_token_is_flagged(tmp_path):
    inv = Inventory(str(tmp_path / "netwright_devices.json"))
    msg = inv._protect_warning([{"host": "192.0.2.7", "password": _plain("pw")}])
    assert "192.0.2.7" in msg
    assert "明文" in msg


def test_encrypted_token_is_not_flagged(tmp_path):
    inv = Inventory(str(tmp_path / "netwright_devices.json"))
    assert inv._protect_warning([{"host": "192.0.2.7", "password": _encrypted("pw")}]) == ""


def test_empty_password_is_not_flagged(tmp_path):
    inv = Inventory(str(tmp_path / "netwright_devices.json"))
    assert inv._protect_warning([{"host": "192.0.2.7", "password": ""}]) == ""


def test_save_records_warning_when_downgraded(tmp_path, monkeypatch):
    """端到端：protect() 降级时，save() 必须留下可见告警。"""
    monkeypatch.setattr(secrets, "protect", lambda v: _plain(v))
    inv = Inventory(str(tmp_path / "netwright_devices.json"))
    inv.add(Device(host="192.0.2.9", password="Pass@123"))
    assert inv.protect_warning
    assert "192.0.2.9" in inv.protect_warning


def test_save_clears_stale_warning(tmp_path, monkeypatch):
    """上一次降级留下的告警不能粘住：下一次加密成功就该清空。"""
    inv = Inventory(str(tmp_path / "netwright_devices.json"))
    monkeypatch.setattr(secrets, "protect", lambda v: _plain(v))
    inv.add(Device(host="192.0.2.9", password="pw"))
    assert inv.protect_warning
    monkeypatch.setattr(secrets, "protect", lambda v: _encrypted(v))
    inv.add(Device(host="192.0.2.10", password="pw"))
    assert inv.protect_warning == ""


def test_dpapi_failure_is_recorded(monkeypatch):
    """DPAPI 调用失败不再被静默吞掉——原因要留下来。"""
    def boom(raw, protect):
        raise OSError("DPAPI 不可用")

    monkeypatch.setattr(secrets, "_IS_WIN", True)
    monkeypatch.setattr(secrets, "_dpapi_call", boom)
    token = secrets.protect("pw")
    assert token.startswith("plain:")
    assert "DPAPI" in secrets.last_error()


def test_non_windows_records_reason(monkeypatch):
    monkeypatch.setattr(secrets, "_IS_WIN", False)
    token = secrets.protect("pw")
    assert token.startswith("plain:")
    assert secrets.last_error()


def test_successful_protect_clears_error(monkeypatch):
    """加密成功就不该留降级原因（否则告警会一直粘着）。"""
    monkeypatch.setattr(secrets, "_IS_WIN", False)
    secrets.protect("pw")
    assert secrets.last_error()
    monkeypatch.setattr(secrets, "_IS_WIN", True)
    monkeypatch.setattr(secrets, "_dpapi_call", lambda raw, protect: b"encrypted")
    secrets.protect("pw")
    assert secrets.last_error() == ""
