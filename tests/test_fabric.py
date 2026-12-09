"""fabric 编排（M2）：角色识别 / 租户跨设备计划 / 一致性校验。

注意：fabric 生成的命令**未在真机上验证**，这里只断言"编译出的命令长什么样"。
"""
from __future__ import annotations

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from netwright.lib.inventory import Device, Inventory          # noqa: E402
from netwright.lib.controller.intents import render_intent      # noqa: E402
from netwright.sdn import nbapi                                # noqa: E402
from netwright.sdn.fabric import detect_fabric, plan_tenant    # noqa: E402
from netwright.sdn.model import NetworkGraph                   # noqa: E402
from netwright.sdn.policy import PolicyCompiler                # noqa: E402
from netwright.sdn.store import ControllerStore                # noqa: E402
from netwright.sdn.tenant import Tenant, TenantRegistry        # noqa: E402

SPINES = ("spine-01", "spine-02")
LEAVES = ("leaf-01", "leaf-02")
LOOPBACKS = {"spine-01": "10.0.0.1", "spine-02": "10.0.0.2",
             "leaf-01": "10.1.1.1", "leaf-02": "10.1.1.2"}


def _graph(spines=SPINES, leaves=LEAVES, vendor="huawei"):
    g = NetworkGraph()
    for s in spines:
        g.add_node(s, vendor=vendor, managed=True)
    for l in leaves:
        g.add_node(l, vendor=vendor, managed=True)
    for s in spines:
        for l in leaves:
            g.add_edge(s, l, "GE0/0/1", "GE0/0/1")
    return g


def _inventory(tmp_path, spines=SPINES, leaves=LEAVES, roles=None, vendor="huawei"):
    roles = roles or {}
    inv = Inventory(str(tmp_path / "dev.json"))
    for name in list(spines) + list(leaves):
        inv.add(Device(host=name, vendor=vendor, hostname=name,
                       role=roles.get(name, "")))
    return inv


def _params(**over):
    p = {"asn": 65001, "gateway": "10.20.0.1", "prefix": 24,
         "vlan_id": 1100, "loopbacks": dict(LOOPBACKS)}
    p.update(over)
    return p


def _tenant():
    return Tenant(name="acme", desc="示例租户", vrf="tenant-acme", rd="65000:1100",
                  vni=10100, vlan=1100, pools=["10.20.0.0/24"])


# ── 角色识别 ────────────────────────────────────────────────────────
def test_detect_fabric_empty_inventory():
    fab = detect_fabric(NetworkGraph(), Inventory.__new__(Inventory))
    assert fab["spines"] == [] and fab["leaves"] == []
    assert fab["warnings"]


def test_detect_fabric_annotation_seeds_the_partition(tmp_path):
    """2+2 对称 fabric：标一台 spine 就能把全网推出来。"""
    inv = _inventory(tmp_path, roles={"spine-01": "spine"})
    fab = detect_fabric(_graph(), inv)
    assert fab["spines"] == ["spine-01", "spine-02"]
    assert fab["leaves"] == ["leaf-01", "leaf-02"]
    assert fab["sources"]["spine-01"] == "annotated"
    assert fab["sources"]["leaf-01"] == "inferred"
    assert fab["bipartite"] is True


def test_detect_fabric_infers_by_degree(tmp_path):
    """2 spine + 4 leaf：无需标注也能按度数推出来。"""
    leaves = ("leaf-01", "leaf-02", "leaf-03", "leaf-04")
    inv = _inventory(tmp_path, leaves=leaves)
    fab = detect_fabric(_graph(leaves=leaves), inv)
    assert fab["spines"] == ["spine-01", "spine-02"]
    assert fab["leaves"] == list(leaves)


def test_detect_fabric_ambiguous_without_annotation(tmp_path):
    """对称且无标注 → 不硬猜，报 warning。"""
    inv = _inventory(tmp_path)
    fab = detect_fabric(_graph(), inv)
    assert fab["unknown"]
    assert any("无法区分" in w for w in fab["warnings"])


def test_detect_fabric_reports_non_bipartite(tmp_path):
    g = _graph()
    g.add_edge("leaf-01", "leaf-02", "GE0/0/2", "GE0/0/2")   # 制造奇环
    inv = _inventory(tmp_path)
    fab = detect_fabric(g, inv)
    assert fab["bipartite"] is False
    assert any("二分图" in w for w in fab["warnings"])


def test_detect_fabric_pairs_are_leaf_to_spine(tmp_path):
    inv = _inventory(tmp_path, roles={"spine-01": "spine"})
    fab = detect_fabric(_graph(), inv)
    assert fab["pairs"]
    for leaf, spine in fab["pairs"]:
        assert leaf in LEAVES and spine in SPINES


# ── 租户编排 ────────────────────────────────────────────────────────
def _plan(tmp_path, roles=None, params=None, tenant=None, vendor="huawei"):
    inv = _inventory(tmp_path, roles=roles, vendor=vendor)
    fab = detect_fabric(_graph(vendor=vendor), inv)
    devices = {d.display_name: d for d in inv.devices}
    return plan_tenant(fab, tenant or _tenant(), params or _params(),
                       devices, PolicyCompiler())


def test_plan_tenant_compiles_policies(tmp_path):
    plan = _plan(tmp_path, roles={"spine-01": "spine"})
    assert plan["ok"] is True, plan
    assert plan["policy_count"] > 0
    assert plan["commands_total"] > 0
    names = {c["name"] for c in plan["checks"]}
    assert {"bipartite", "leaf_present", "leaf_binding",
            "evpn_pairing", "vendor_support"} <= names
    assert all(c["ok"] for c in plan["checks"])


def test_plan_tenant_covers_every_device(tmp_path):
    plan = _plan(tmp_path, roles={"spine-01": "spine"})
    devices = {p["device"] for p in plan["policies"]}
    assert devices == set(SPINES) | set(LEAVES)


def test_plan_tenant_missing_loopback_names_devices(tmp_path):
    p = _params()
    p["loopbacks"] = {k: v for k, v in LOOPBACKS.items() if k != "leaf-02"}
    plan = _plan(tmp_path, roles={"spine-01": "spine"}, params=p)
    assert plan["ok"] is False
    assert any("leaf-02" in e for e in plan["errors"])


def test_plan_tenant_missing_vlan_is_reported(tmp_path):
    p = _params()
    p.pop("vlan_id")
    tenant = Tenant(name="acme", vrf="tenant-acme", vni=10100)
    plan = _plan(tmp_path, roles={"spine-01": "spine"}, params=p, tenant=tenant)
    assert plan["ok"] is False
    assert any("VLAN" in e for e in plan["errors"])


def test_plan_tenant_missing_gateway_is_reported(tmp_path):
    p = _params()
    p.pop("gateway")
    plan = _plan(tmp_path, roles={"spine-01": "spine"}, params=p)
    assert plan["ok"] is False
    assert any("gateway" in e for e in plan["errors"])


def test_plan_tenant_unsupported_vendor_fails(tmp_path):
    inv = _inventory(tmp_path, roles={"spine-01": "spine"}, vendor="linux")
    fab = detect_fabric(_graph(vendor="linux"), inv)
    devices = {d.display_name: d for d in inv.devices}
    plan = plan_tenant(fab, _tenant(), _params(), devices, PolicyCompiler())
    assert plan["ok"] is False
    assert plan["skipped"] or plan["compile_errors"]


def test_plan_tenant_detects_overlapping_tenant(tmp_path):
    reg = TenantRegistry()
    reg.add(Tenant(name="other", pools=["10.20.0.0/24"]))
    inv = _inventory(tmp_path, roles={"spine-01": "spine"})
    fab = detect_fabric(_graph(), inv)
    devices = {d.display_name: d for d in inv.devices}
    plan = plan_tenant(fab, _tenant(), _params(), devices, PolicyCompiler(),
                       registry=reg)
    check = [c for c in plan["checks"] if c["name"] == "tenant_overlap"][0]
    assert check["ok"] is False


def test_plan_tenant_overlap_skip_self_does_not_hide_conflicts(tmp_path):
    """跳过同名条目不能掩盖它与第三个租户的真实重叠。"""
    reg = TenantRegistry()
    reg.add(Tenant(name="acme", pools=["10.30.0.0/24"]))
    reg.add(Tenant(name="other", pools=["10.20.0.0/24"]))
    inv = _inventory(tmp_path, roles={"spine-01": "spine"})
    fab = detect_fabric(_graph(), inv)
    devices = {d.display_name: d for d in inv.devices}
    candidate = Tenant(name="acme", pools=["10.20.0.0/24"], vni=10100, vlan=1100)
    plan = plan_tenant(fab, candidate, _params(), devices,
                       PolicyCompiler(), registry=reg)
    check = [c for c in plan["checks"] if c["name"] == "tenant_overlap"][0]
    assert check["ok"] is False, check


def test_plan_tenant_overlap_ignores_its_own_registry_entry(tmp_path):
    """租户已登记在注册表里时，不把自己的网段当冲突（自比自误报）。"""
    reg = TenantRegistry()
    reg.add(Tenant(name="acme", pools=["10.20.0.0/24"]))
    inv = _inventory(tmp_path, roles={"spine-01": "spine"})
    fab = detect_fabric(_graph(), inv)
    devices = {d.display_name: d for d in inv.devices}
    plan = plan_tenant(fab, reg.get("acme"), _params(), devices,
                       PolicyCompiler(), registry=reg)
    check = [c for c in plan["checks"] if c["name"] == "tenant_overlap"][0]
    assert check["ok"] is True, check
    assert plan["ok"] is True, plan


# ── 意图渲染（命令形状）──────────────────────────────────────────────
def test_intent_render_vlan_bind_per_vendor():
    p = {"vlan_id": 1100, "vni": 10100, "gateway": "10.20.0.1",
         "prefix": 24, "vrf": "tenant-acme"}
    hw = render_intent("tenant_vlan_bind", p, "huawei")
    assert "vlan 1100" in hw
    assert "vxlan vni 10100" in hw
    assert "interface Vlanif1100" in hw
    assert "ip address 10.20.0.1 24" in hw
    assert "vpn-instance tenant-acme" in hw
    # 顺序：建 VLAN → 绑 VNI → 配三层口
    assert (hw.index("vlan 1100") < hw.index("vxlan vni 10100")
            < hw.index("interface Vlanif1100"))
    # 渲染器统一 strip，命令不带前导空格
    assert all(c == c.strip() for c in hw)

    cs = render_intent("tenant_vlan_bind", p, "cisco")
    assert "vn-segment 10100" in cs
    assert "ip address 10.20.0.1/24" in cs
    assert "fabric forwarding mode anycast-gateway" in cs

    h3 = render_intent("tenant_vlan_bind", p, "h3c")
    assert "interface Vlan-interface1100" in h3
    assert "vxlan vni 10100" in h3


def test_intent_render_evpn_peer_per_vendor():
    p = {"neighbor_ip": "10.0.0.1", "asn": 65001, "reflect": "yes"}
    hw = render_intent("fabric_evpn_peer", p, "huawei")
    assert "peer 10.0.0.1 as-number 65001" in hw
    assert "peer 10.0.0.1 reflect-client" in hw
    cs = render_intent("fabric_evpn_peer", p, "cisco")
    assert "neighbor 10.0.0.1 remote-as 65001" in cs
    assert "neighbor 10.0.0.1 route-reflector-client" in cs
    p2 = dict(p, reflect="no")
    assert not any("reflect-client" in c
                   for c in render_intent("fabric_evpn_peer", p2, "huawei"))
    assert not any("route-reflector-client" in c
                   for c in render_intent("fabric_evpn_peer", p2, "cisco"))


def test_intent_rejects_unsupported_vendor():
    with pytest.raises(ValueError):
        render_intent("tenant_vlan_bind",
                      {"vlan_id": 1, "vni": 2, "gateway": "10.0.0.1", "prefix": 24},
                      "linux")


def test_intent_rejects_bad_neighbor_ip():
    with pytest.raises(ValueError):
        render_intent("fabric_evpn_peer",
                      {"neighbor_ip": "不是地址", "asn": 65001}, "huawei")


# ── 租户 VLAN 字段 ─────────────────────────────────────────────────
def test_tenant_vlan_roundtrip():
    t = Tenant(name="acme", vni=10100, vlan=1100)
    back = Tenant.from_dict(t.to_dict())
    assert back.vlan == 1100 and back.vni == 10100
    assert Tenant.from_dict({"name": "x", "vlan": ""}).vlan is None


def test_registry_add_keeps_vlan():
    """登记租户时 VLAN 不能被吞掉（丢了就编不出接入配置）。"""
    reg = TenantRegistry()
    t = reg.add(Tenant(name="t1", vlan=1100))
    assert t.vlan == 1100
    assert TenantRegistry.from_dict(reg.to_dict()).get("t1").vlan == 1100


def test_registry_plan_reports_invalid_vlan():
    reg = TenantRegistry()
    plan = reg.plan("t1", vlan=1100)
    assert plan["ok"] and plan["tenant"]["vlan"] == 1100
    bad = reg.plan("t2", vlan=99999)
    assert not bad["ok"]
    assert any(c["type"] == "invalid_vlan" for c in bad["conflicts"])


# ── REST ────────────────────────────────────────────────────────────
def test_nbapi_fabric_routes(tmp_path):
    store = ControllerStore(Inventory(str(tmp_path / "dev.json")))
    store.inventory.add(Device(host="spine-01", vendor="huawei", role="spine"))
    store.inventory.add(Device(host="leaf-01", vendor="huawei"))
    store.graph.add_node("spine-01", vendor="huawei", managed=True)
    store.graph.add_node("leaf-01", vendor="huawei", managed=True)
    store.graph.add_edge("spine-01", "leaf-01", "GE0/0/1", "GE0/0/1")

    status, body = nbapi.dispatch(store, "GET", "/api/v2/fabric")
    assert status == 200 and body["ok"]
    assert body["spines"] == ["spine-01"]
    assert body["leaves"] == ["leaf-01"]

    status, body = nbapi.dispatch(store, "POST", "/api/v2/fabric/plan",
                                  {"tenant": "不存在"})
    assert status == 404

    store.tenants.add(Tenant(name="acme", vni=10100, vlan=1100))
    status, body = nbapi.dispatch(store, "POST", "/api/v2/fabric/plan", {
        "tenant": "acme", "asn": 65001, "gateway": "10.20.0.1", "prefix": 24,
        "loopbacks": {"spine-01": "10.0.0.1", "leaf-01": "10.1.1.1"}})
    assert status == 200 and body["ok"] is True, body
    assert body["policy_count"] > 0


def test_nbapi_fabric_plan_leaves_no_trace(tmp_path):
    """预演只读不写：不该往事件总线灌"已编译"事件，也不该产生运行档案。"""
    store = ControllerStore(Inventory(str(tmp_path / "dev.json")))
    store.inventory.add(Device(host="spine-01", vendor="huawei", role="spine"))
    store.inventory.add(Device(host="leaf-01", vendor="huawei"))
    store.graph.add_node("spine-01", vendor="huawei", managed=True)
    store.graph.add_node("leaf-01", vendor="huawei", managed=True)
    store.graph.add_edge("spine-01", "leaf-01", "GE0/0/1", "GE0/0/1")
    store.tenants.add(Tenant(name="acme", vni=10100, vlan=1100))

    before = len(store.bus.snapshot(limit=500))
    status, body = nbapi.dispatch(store, "POST", "/api/v2/fabric/plan", {
        "tenant": "acme", "asn": 65001, "gateway": "10.20.0.1", "prefix": 24,
        "loopbacks": {"spine-01": "10.0.0.1", "leaf-01": "10.1.1.1"}})
    assert status == 200 and body["ok"] is True, body
    after = store.bus.snapshot(limit=500)
    assert len(after) == before, [e.topic for e in after[before:]]
    assert not store.lifecycle.runs, "预演不应产生运行档案"


def test_nbapi_tenant_vlan_roundtrip(tmp_path):
    """vlan 要能从 REST 进、也能从 REST 读回来（否则 Tenant.vlan 是死字段）。"""
    store = ControllerStore(Inventory(str(tmp_path / "dev.json")))
    status, body = nbapi.dispatch(store, "POST", "/api/v2/tenants",
                                  {"name": "acme", "vlan": 1100})
    assert status == 200 and body["ok"], body
    assert body["tenant"]["vlan"] == 1100

    status, body = nbapi.dispatch(store, "GET", "/api/v2/tenants")
    assert status == 200
    assert body["tenants"][0]["vlan"] == 1100

    status, body = nbapi.dispatch(store, "POST", "/api/v2/tenants",
                                  {"name": "bad", "vlan": 99999})
    assert status == 400 and body["ok"] is False
