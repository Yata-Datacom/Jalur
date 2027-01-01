"""阶段 2 双写钩子测试：env 未设/库缺失 → no-op；钩子调用形状（仅元数据、不含凭据）。"""

from __future__ import annotations

import json
import os
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from jalur.lib.inventory import Device, Inventory  # noqa: E402


class _FakeStore:
    """记录 sync_local_tool 调用，替代真实共享文件。"""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.impl = None  # 可选覆盖：模拟共享文件异常等场景

    def sync_local_tool(self, tool, local_data, shared_path=None, **kwargs):
        if self.impl is not None:
            return self.impl(tool, local_data)
        self.calls.append((tool, local_data))
        return types.SimpleNamespace(added=[], updated=[], skipped=[])


@pytest.fixture
def fake_store(monkeypatch):
    fake = _FakeStore()
    module = types.ModuleType("inventory_store")
    module.sync_local_tool = fake.sync_local_tool
    monkeypatch.setitem(sys.modules, "inventory_store", module)
    return fake


def _inventory_with_device(tmp_path) -> Inventory:
    inv = Inventory(str(tmp_path / "jalur_devices.json"))
    inv.add(Device(host="10.1.0.1", port=22, vendor="cisco",
                   username="admin", password="s3cr3t",
                   hostname="r1", role="border", note="edge"))
    return inv


def test_save_without_env_is_noop(monkeypatch, tmp_path):
    monkeypatch.delenv("UNIFIED_INVENTORY_DIR", raising=False)
    inv = _inventory_with_device(tmp_path)
    inv.save()  # 不得抛异常
    assert os.path.isfile(inv.path)
    assert not (tmp_path / "unified_inventory.json").exists()


def test_save_with_env_but_library_missing_is_noop(monkeypatch, tmp_path):
    monkeypatch.setenv("UNIFIED_INVENTORY_DIR", str(tmp_path / "shared"))
    # sys.modules 置 None → import inventory_store 抛 ImportError
    monkeypatch.setitem(sys.modules, "inventory_store", None)
    inv = _inventory_with_device(tmp_path)
    inv.save()  # 不得抛异常
    assert os.path.isfile(inv.path)


def test_sync_error_never_blocks_save(monkeypatch, tmp_path, fake_store):
    monkeypatch.setenv("UNIFIED_INVENTORY_DIR", str(tmp_path / "shared"))

    def _boom(tool, local_data, shared_path=None, **kwargs):
        raise RuntimeError("shared file exploded")

    fake_store.impl = _boom
    inv = _inventory_with_device(tmp_path)
    inv.save()  # 不得抛异常
    assert os.path.isfile(inv.path)


def test_hook_call_shape_without_credentials(monkeypatch, tmp_path, fake_store):
    monkeypatch.setenv("UNIFIED_INVENTORY_DIR", str(tmp_path / "shared"))
    _inventory_with_device(tmp_path)  # add() 内部已触发一次 save()

    assert len(fake_store.calls) == 1
    tool, snapshot = fake_store.calls[0]
    assert tool == "jalur"
    dev = snapshot["devices"][0]
    assert dev["host"] == "10.1.0.1"
    assert dev["port"] == 22
    assert dev["vendor"] == "cisco"
    assert dev["hostname"] == "r1"
    # 白名单快照：凭据字段绝不进
    assert "username" not in dev and "password" not in dev
    blob = json.dumps(snapshot, ensure_ascii=False)
    assert "s3cr3t" not in blob