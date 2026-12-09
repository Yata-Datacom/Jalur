"""租户资源模型（M1）：VNI 分配 / 网段冲突 / 预演不写状态 / 持久化 / REST。"""
from __future__ import annotations

import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from netwright.lib.inventory import Device, Inventory          # noqa: E402
from netwright.sdn import nbapi                                # noqa: E402
from netwright.sdn.ipam import VniPool, find_conflicts, overlaps   # noqa: E402
from netwright.sdn.store import ControllerStore, FILENAME       # noqa: E402
from netwright.sdn.tenant import Tenant, TenantRegistry        # noqa: E402


# ── VNI 号段 ────────────────────────────────────────────────────────
def test_vni_pool_allocates_sequentially():
    pool = VniPool(100, 103)
    assert [pool.allocate() for _ in range(3)] == [100, 101, 102]
    assert pool.free_count() == 1


def test_vni_pool_skips_used():
    pool = VniPool(100, 102, used={101})
    assert pool.allocate() == 100
    assert pool.allocate() == 102


def test_vni_pool_exhausted_raises():
    pool = VniPool(100, 101, used={100, 101})
    with pytest.raises(ValueError):
        pool.allocate()


def test_vni_pool_peek_does_not_consume():
    pool = VniPool(100, 101)
    assert pool.peek() == 100
    assert pool.peek() == 100
    assert pool.used == set()


# ── 网段冲突 ────────────────────────────────────────────────────────
def test_overlaps_detects_containment_and_partial():
    assert overlaps("10.0.0.0/24", "10.0.0.0/24")
    assert overlaps("10.0.0.0/16", "10.0.1.0/24")
    assert overlaps("10.0.0.0/24", "10.0.0.128/25")
    assert not overlaps("10.0.0.0/24", "10.0.1.0/24")


def test_find_conflicts_reports_pair():
    out = find_conflicts([("a", "10.0.0.0/24"), ("b", "10.0.0.0/24")])
    assert out and out[0]["type"] == "cidr_overlap"
    assert set(out[0]["owners"]) == {"a", "b"}


# ── 租户注册表 ──────────────────────────────────────────────────────
def test_plan_does_not_mutate_registry():
    reg = TenantRegistry()
    plan = reg.plan("t1", pools=["10.1.0.0/24"])
    assert plan["ok"] and plan["vni"] == 10000
    assert len(reg) == 0, "预演不得改状态"
    assert reg.pool.used == set()


def test_add_allocates_vni_and_default_vrf():
    reg = TenantRegistry()
    t = reg.add(Tenant(name="t1", pools=["10.1.0.0/24"]))
    assert t.vni == 10000
    assert t.vrf == "tenant-t1"
    assert reg.get("t1") is not None


def test_add_rejects_overlapping_pool():
    reg = TenantRegistry()
    reg.add(Tenant(name="t1", pools=["10.1.0.0/24"]))
    with pytest.raises(ValueError) as exc:
        reg.add(Tenant(name="t2", pools=["10.1.0.0/25"]))
    assert "网段重叠" in str(exc.value)


def test_plan_reports_conflicts_without_raising():
    reg = TenantRegistry()
    reg.add(Tenant(name="t1", pools=["10.1.0.0/24"]))
    plan = reg.plan("t2", pools=["10.1.0.0/24"])
    assert not plan["ok"]
    assert any(c["type"] == "cidr_overlap" for c in plan["conflicts"])


def test_duplicate_vni_is_reported():
    reg = TenantRegistry()
    reg.add(Tenant(name="t1"))
    plan = reg.plan("t2", vni=reg.get("t1").vni)
    assert not plan["ok"]
    assert any(c["type"] == "duplicate_vni" for c in plan["conflicts"])


def test_vrf_rd_mismatch_is_reported():
    reg = TenantRegistry()
    reg.add(Tenant(name="t1", vrf="vrf-a", rd="65000:1"))
    plan = reg.plan("t2", vrf="vrf-a", rd="65000:2")
    assert not plan["ok"]
    assert any(c["type"] == "vrf_rd_mismatch" for c in plan["conflicts"])


def test_invalid_cidr_is_reported():
    reg = TenantRegistry()
    plan = reg.plan("t1", pools=["不是网段"])
    assert not plan["ok"]
    assert any(c["type"] == "invalid_cidr" for c in plan["conflicts"])


def test_remove_returns_vni_to_pool():
    reg = TenantRegistry()
    reg.add(Tenant(name="t1"))
    assert reg.remove("t1")
    assert len(reg) == 0
    assert reg.add(Tenant(name="t2")).vni == 10000
    assert not reg.remove("不存在")


def test_registry_roundtrip():
    reg = TenantRegistry()
    reg.add(Tenant(name="t1", rd="65000:1", pools=["10.1.0.0/24"], tags=["core"]))
    back = TenantRegistry.from_dict(reg.to_dict())
    t = back.get("t1")
    assert t.rd == "65000:1"
    assert t.pools == ("10.1.0.0/24",)
    assert t.tags == ("core",)
    assert t.vni == reg.get("t1").vni


# ── 持久化 ──────────────────────────────────────────────────────────
def _store(tmp_path):
    return ControllerStore(Inventory(str(tmp_path / "devices.json")))


def test_store_persists_tenants(tmp_path):
    store = _store(tmp_path)
    store.tenants.add(Tenant(name="t1", pools=["10.9.0.0/24"]))
    assert store.save(str(tmp_path))
    again = _store(tmp_path)
    assert again.load(str(tmp_path))
    t = again.tenants.get("t1")
    assert t is not None and t.pools == ("10.9.0.0/24",)


def test_store_loads_v1_file_without_tenants(tmp_path):
    """v1 控制器状态文件没有 tenants 键 -> 保持空租户，不报错。"""
    (tmp_path / FILENAME).write_text(
        json.dumps({"version": 1, "saved_at": 1.0, "topology": {}, "policies": []}),
        encoding="utf-8")
    store = _store(tmp_path)
    assert store.load(str(tmp_path))
    assert len(store.tenants) == 0


# ── REST ────────────────────────────────────────────────────────────
def test_nbapi_tenant_routes(tmp_path):
    store = _store(tmp_path)
    status, body = nbapi.dispatch(store, "GET", "/api/v2/tenants")
    assert status == 200 and body["tenants"] == []

    status, body = nbapi.dispatch(store, "POST", "/api/v2/tenants/plan",
                                  {"name": "t1", "pools": ["10.9.0.0/24"]})
    assert status == 200 and body["ok"] and body["vni"] == 10000
    assert len(store.tenants) == 0, "预演不得写状态"

    status, body = nbapi.dispatch(store, "POST", "/api/v2/tenants",
                                  {"name": "t1", "pools": ["10.9.0.0/24"]})
    assert status == 200 and body["tenant"]["vni"] == 10000

    status, body = nbapi.dispatch(store, "GET", "/api/v2/tenants")
    assert status == 200 and len(body["tenants"]) == 1

    status, body = nbapi.dispatch(store, "POST", "/api/v2/tenants",
                                  {"name": "t2", "pools": ["10.9.0.0/24"]})
    assert status == 409 and body["ok"] is False
    assert "网段重叠" in body["message"]

    status, body = nbapi.dispatch(store, "GET", "/api/v2/conflicts")
    assert status == 200 and body["conflicts"] == []


def test_nbapi_tenant_requires_name(tmp_path):
    store = _store(tmp_path)
    status, body = nbapi.dispatch(store, "POST", "/api/v2/tenants", {})
    assert status == 400 and body["ok"] is False


# ── 设备角色 ────────────────────────────────────────────────────────
def test_device_role_roundtrip(tmp_path):
    path = str(tmp_path / "dev.json")
    inv = Inventory(path)
    inv.add(Device(host="192.0.2.1", vendor="huawei", role="leaf"))
    assert Inventory(path).devices[0].role == "leaf"

    out = inv.export_csv()
    assert "role" in out
    inv2 = Inventory(str(tmp_path / "dev2.json"))
    added, warns = inv2.import_csv(out)
    assert added == 1 and not warns
    assert inv2.devices[0].role == "leaf"


# ── 鉴权与参数校验 ──────────────────────────────────────────────────
def test_nbapi_tenant_write_needs_write_scope(tmp_path):
    """只读 token 调写接口必须 403（与既有 scope 规则一致）。"""
    from netwright.sdn.auth import TokenAuth

    store = ControllerStore(Inventory(str(tmp_path / "devices.json")),
                            auth=TokenAuth("master"))
    read_token = store.auth.issue("read", "只读观察员")
    headers = {"Authorization": f"Bearer {read_token}"}
    status, _ = nbapi.dispatch(store, "GET", "/api/v2/tenants", headers=headers)
    assert status == 200
    status, _ = nbapi.dispatch(store, "POST", "/api/v2/tenants", {"name": "t1"},
                               headers=headers)
    assert status == 403
    assert len(store.tenants) == 0


def test_nbapi_tenant_rejects_malformed_vni(tmp_path):
    """参数格式错是 400，不是 409（409 留给真冲突）。"""
    store = _store(tmp_path)
    status, body = nbapi.dispatch(store, "POST", "/api/v2/tenants",
                                  {"name": "t1", "vni": "不是数字"})
    assert status == 400 and body["ok"] is False
    assert len(store.tenants) == 0


def test_csv_import_rejects_unknown_role(tmp_path):
    inv = Inventory(str(tmp_path / "dev.json"))
    added, warns = inv.import_csv(
        "host,vendor,role\n192.0.2.1,huawei,switch\n")
    assert added == 1
    assert warns and "未识别" in warns[0]
    assert inv.devices[0].role == ""


def test_csv_import_accepts_known_role(tmp_path):
    inv = Inventory(str(tmp_path / "dev.json"))
    added, warns = inv.import_csv(
        "host,vendor,role\n192.0.2.1,huawei,leaf\n")
    assert added == 1 and not warns
    assert inv.devices[0].role == "leaf"


def test_legacy_csv_without_role_still_imports(tmp_path):
    inv = Inventory(str(tmp_path / "dev.json"))
    added, warns = inv.import_csv(
        "host,port,vendor,username,password\n192.0.2.1,22,huawei,admin,P1\n")
    assert added == 1 and not warns
    assert inv.devices[0].role == ""
