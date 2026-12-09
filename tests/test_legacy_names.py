"""test_legacy_names.py — 改名后的旧数据文件兼容（v4.8.0）。

项目这是第三次改名（NetForge → NetWright → Jalur）。改名绝不能让人丢数据：
新名字的文件不存在时，程序必须自动去读旧名字的文件。

这组用例盯的就是"改名之后老用户的东西还在不在"。
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from jalur.lib.inventory import Inventory  # noqa: E402
from jalur.lib.settings import load_settings  # noqa: E402
from jalur.sdn.cloud.registry import CloudRegistry  # noqa: E402
from jalur.sdn.store import ControllerStore  # noqa: E402


def _write(path: str, payload: dict) -> str:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    return path


def test_settings_reads_legacy_netwright_file(tmp_path):
    _write(str(tmp_path / "netwright_settings.json"), {"theme_mode": "light"})
    data = load_settings(str(tmp_path))
    assert data["theme_mode"] == "light"


def test_settings_still_reads_netforge_file(tmp_path):
    _write(str(tmp_path / "netforge_settings.json"), {"theme_mode": "dark"})
    data = load_settings(str(tmp_path))
    assert data["theme_mode"] == "dark"


def test_new_settings_file_wins_over_legacy(tmp_path):
    _write(str(tmp_path / "netwright_settings.json"), {"theme_mode": "light"})
    _write(str(tmp_path / "jalur_settings.json"), {"theme_mode": "light",
                                                   "rest_port": 9000})
    data = load_settings(str(tmp_path))
    assert data["rest_port"] == 9000


def test_devices_reads_legacy_netwright_file(tmp_path):
    _write(str(tmp_path / "netwright_devices.json"),
           {"version": 2, "devices": [{"host": "192.0.2.10", "port": 22,
                                       "vendor": "huawei", "username": "admin",
                                       "password": "", "hostname": "core-1",
                                       "protocol": "ssh", "note": "",
                                       "role": "spine"}],
            "links": []})
    inv = Inventory(path=str(tmp_path / "jalur_devices.json"))
    assert [d.display_name for d in inv.devices] == ["core-1"]
    assert inv.devices[0].role == "spine"


def test_controller_reads_legacy_netwright_file(tmp_path):
    _write(str(tmp_path / "netwright_controller.json"),
           {"version": 2, "saved_at": 1.0, "topology": {"nodes": [], "edges": []},
            "tenants": {"vni_pool": {"start": 10000, "end": 65535, "used": []},
                        "tenants": [{"name": "acme", "desc": "", "vrf": "tenant-acme",
                                     "rd": "", "vni": 10000, "vlan": None,
                                     "pools": ["10.10.0.0/24"], "tags": []}]},
            "policies": []})
    store = ControllerStore(Inventory(path=str(tmp_path / "jalur_devices.json")))
    assert store.load(str(tmp_path)) is True
    assert [t.name for t in store.tenants.all()] == ["acme"]


def test_cloud_reads_legacy_netwright_file(tmp_path):
    _write(str(tmp_path / "netwright_cloud.json"),
           {"version": 1, "endpoints": [{"name": "k8s-prod", "kind": "k8s",
                                         "url": "https://k8s.example",
                                         "secret": "dpapi:abc"}]})
    registry = CloudRegistry()
    assert registry.load(str(tmp_path)) is True
    assert [e.name for e in registry.all()] == ["k8s-prod"]
