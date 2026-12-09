"""test_tenants_page.py — 租户与隔离域工作区（M2 的图形入口）。

守住三件事：
  1. 页面能打开，隔离域与冲突都列得出来；
  2. **预演只读不写**：点「预演」不动注册表、不占 VNI、不写盘；
  3. 登记 / 注销按规矩来：有冲突就拒绝，注销把 VNI 还回号段。

界面层最容易出的错就是"顺手把预演当真做了"——所以第 2 条专门盯这个。
"""
from __future__ import annotations

import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from netwright.lib.inventory import Device  # noqa: E402
from netwright.pages.tenants import TenantsPage  # noqa: E402
from netwright.sdn.store import FILENAME as STORE_FILE  # noqa: E402


@pytest.fixture()
def page(app):
    """打开租户页并把弹窗拦下来（messagebox 会阻塞测试）。"""
    import netwright.pages.tenants as mod
    app.show("tenants")
    p = app.pages["tenants"]
    assert isinstance(p, TenantsPage)
    p._warns = []
    mod.messagebox.showwarning = lambda *a, **k: p._warns.append(a[1] if len(a) > 1 else "")
    mod.messagebox.showinfo = lambda *a, **k: None
    mod.messagebox.askyesno = lambda *a, **k: True
    return p


def _clean(page):
    """清空注册表，避免用例之间互相影响。"""
    for t in list(page.registry.all()):
        page.registry.remove(t.name)


def test_page_opens_and_lists(app, page):
    _clean(page)
    page.refresh()
    assert page.table.tree.get_children() == ()
    page.var_name.set("acme")
    page.var_pools.set("10.10.0.0/24")
    page.var_vlan.set("110")
    page.add_tenant()
    page.refresh()
    rows = page.table.tree.get_children()
    assert len(rows) == 1
    values = page.table.tree.item(rows[0], "values")
    row = dict(zip(list(page.table.tree["columns"]), values))
    assert row["name"] == "acme" and row["vlan"] == "110"
    assert row["pools"] == "10.10.0.0/24" and row["state"] == "正常"
    assert page.tile_tenants.value_lbl.cget("text") == "1"
    _clean(page)


def test_preview_is_readonly(app, page):
    """预演：只算不写——注册表、VNI 号段、磁盘都不动。"""
    _clean(page)
    before_len = len(page.registry)
    before_free = page.registry.pool.free_count()
    page.var_name.set("probe")
    page.var_pools.set("10.99.0.0/24")
    page.preview_tenant()
    assert len(page.registry) == before_len, "预演把租户写进注册表了"
    assert page.registry.pool.free_count() == before_free, "预演占了 VNI"
    text = page.txt_plan.get("1.0", "end")
    assert "预演结论" in text and "probe" in text
    _clean(page)


def test_register_persists_to_disk(app, page):
    _clean(page)
    page.var_name.set("acme")
    page.var_pools.set("10.10.0.0/24")
    page.var_vlan.set("110")
    page.add_tenant()
    tenant = page.registry.get("acme")
    assert tenant is not None
    assert tenant.vni is not None and tenant.vni >= 10000
    assert tenant.vrf == "tenant-acme"
    path = os.path.join(app.base_dir, STORE_FILE)
    assert os.path.isfile(path), "登记后没有落盘"
    with open(path, encoding="utf-8") as fh:
        payload = json.load(fh)
    names = [t["name"] for t in (payload.get("tenants") or {}).get("tenants", [])]
    assert "acme" in names
    _clean(page)


def test_conflicting_tenant_is_rejected(app, page):
    _clean(page)
    page.var_name.set("acme")
    page.var_pools.set("10.10.0.0/24")
    page.add_tenant()
    assert page.registry.get("acme") is not None
    page.var_name.set("acme2")
    page.var_pools.set("10.10.0.0/25")     # 与 acme 重叠
    page.add_tenant()
    assert page.registry.get("acme2") is None, "网段重叠的租户不该登记成功"
    assert page._warns, "冲突必须给用户看，不能默默吞掉"
    _clean(page)


def test_remove_returns_vni(app, page):
    _clean(page)
    page.var_name.set("acme")
    page.var_pools.set("10.10.0.0/24")
    page.add_tenant()
    free_before = page.registry.pool.free_count()
    page.refresh()
    page.table.tree.selection_set("0")
    page.remove_selected()
    assert page.registry.get("acme") is None
    assert page.registry.pool.free_count() == free_before + 1, "VNI 没还回号段"


def test_fabric_roles_and_plan_are_readonly(app, page):
    """fabric 识别 + 编排预演：只编译，不下发、不写策略库。"""
    _clean(page)
    # 用 RFC 5737 文档保留段，别和演示数据（10.0.0.x）撞地址
    app.inventory.add(Device(host="192.0.2.1", hostname="spine-1",
                             role="spine", vendor="huawei"))
    app.inventory.add(Device(host="192.0.2.2", hostname="leaf-1",
                             role="leaf", vendor="huawei"))
    app.controller_store.sync_inventory()

    page.var_name.set("acme")
    page.var_pools.set("10.10.0.0/24")
    page.var_vlan.set("110")
    page.add_tenant()
    page.refresh()

    roles = page.txt_roles.get("1.0", "end")
    assert "spine" in roles and "leaf" in roles
    assert "spine-1" in roles and "leaf-1" in roles

    page.fill_loopback_template()
    template = page.txt_lb.get("1.0", "end")
    assert "spine-1=" in template and "leaf-1=" in template
    page.txt_lb.config(state="normal")
    page.txt_lb.delete("1.0", "end")
    page.txt_lb.insert("1.0", "spine-1=1.1.1.1\nleaf-1=2.2.2.2")
    page.txt_lb.config(state="disabled")

    page.var_asn.set("65000")
    page.var_gw.set("10.10.0.1")
    page.var_prefix.set("24")
    policies_before = len(app.controller_store.policies)
    page.preview_fabric()
    out = page.txt_fplan.get("1.0", "end")
    assert "一致性校验" in out
    assert len(app.controller_store.policies) == policies_before, "预演不该写策略库"
    _clean(page)


def test_register_reports_failed_persistence(app, page, monkeypatch):
    """落盘失败不能谎报成功——目录不可写时要明说。"""
    _clean(page)
    monkeypatch.setattr(app.controller_store, "save", lambda base_dir: False)
    page.var_name.set("acme")
    page.var_pools.set("10.10.0.0/24")
    page.add_tenant()
    assert page.registry.get("acme") is not None
    assert "落盘失败" in app.var_status.get(), (
        "落盘失败必须说出来：" + app.var_status.get())
    _clean(page)
