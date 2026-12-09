"""test_cloud_page.py — 云侧接入工作区（M3 的图形入口）。

守住：
  1. 页面能开，端点能存能删；
  2. 拉取是**只读**的：只填表，不碰租户、不写策略库；
  3. 云侧网段与租户地址池重叠时，重叠表必须列出来；
  4. 拉取失败要如实报，不能静默空白。

界面层最容易出的错就是"拉取顺手把什么改了"——所以第 2 条专门盯这个。
"""
from __future__ import annotations

import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from netwright.pages.cloud import CloudPage  # noqa: E402
from netwright.sdn.cloud import CloudError, CloudNetwork  # noqa: E402
from netwright.sdn.cloud.registry import FILENAME  # noqa: E402


class FakeAdapter:
    """替身云侧适配器：只返回预置数据（测试里绝不碰真网络）。"""

    def __init__(self, clouds=None, error=None, warnings=None):
        self.clouds = list(clouds or [])
        self.error = error
        self.warnings = list(warnings or [])

    def networks(self):
        if self.error is not None:
            raise self.error
        return self.clouds


@pytest.fixture()
def page(app):
    import netwright.pages.cloud as mod
    app.show("cloud")
    p = app.pages["cloud"]
    assert isinstance(p, CloudPage)
    p._warns = []
    mod.messagebox.showwarning = lambda *a, **k: p._warns.append(a[1] if len(a) > 1 else "")
    mod.messagebox.showinfo = lambda *a, **k: None
    mod.messagebox.askyesno = lambda *a, **k: True
    return p


def _drain(app, until, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if until():
            return True
        time.sleep(0.01)
    return False


def _add_endpoint(page, name="k8s-prod", url="https://k8s.example"):
    # app 夹具是模块级单实例，页面状态会跨用例残留——每次都回到干净起点
    for endpoint in list(page.registry.all()):
        page.registry.remove(endpoint.name)
    page.kind.set("k8s")
    page.var_name.set(name)
    page.var_url.set(url)
    page.var_secret.set("tok-123")
    page.save_endpoint()
    page.refresh()


def _select_first(page):
    rows = page.table.tree.get_children()
    assert rows
    page.table.tree.selection_set(rows[0])


def test_page_opens(app, page):
    assert page.registry.all() == []
    page.refresh()
    assert page.table.tree.get_children() == ()


def test_save_endpoint_persists(app, page):
    _add_endpoint(page)
    assert len(page.registry.all()) == 1
    endpoint = page.registry.get("k8s-prod")
    assert endpoint is not None
    assert endpoint.url == "https://k8s.example"
    # 凭据是加密后的形态，不是明文
    assert endpoint.secret != "tok-123"
    path = os.path.join(app.base_dir, FILENAME)
    assert os.path.exists(path)


def test_save_endpoint_rejects_unknown_kind(app, page):
    page.var_name.set("x")
    page.var_url.set("https://h")
    page.kind.set("aws")
    page.save_endpoint()
    assert page.registry.get("x") is None
    assert page._warns


def test_remove_endpoint(app, page):
    _add_endpoint(page)
    _select_first(page)
    page.remove_endpoint()
    assert page.registry.all() == []


def test_pull_lists_cloud_networks(app, page, monkeypatch):
    import netwright.pages.cloud as mod
    _add_endpoint(page)
    _select_first(page)
    monkeypatch.setattr(mod, "build_adapter", lambda endpoint: FakeAdapter([
        CloudNetwork(name="prod/web", cidr="10.96.0.10/32", kind="service",
                     source="k8s-prod"),
        CloudNetwork(name="prod", kind="namespace", source="k8s-prod"),
    ]))
    page.pull()
    assert _drain(app, lambda: page.table_net.tree.get_children())
    rows = page.table_net.tree.get_children()
    assert len(rows) == 2
    values = page.table_net.tree.item(rows[0], "values")
    assert values[2] == "10.96.0.10/32"


def test_pull_is_readonly(app, page, monkeypatch):
    """拉取只填表：不碰租户注册表，不写策略库。"""
    import netwright.pages.cloud as mod
    _add_endpoint(page)
    _select_first(page)
    monkeypatch.setattr(mod, "build_adapter", lambda endpoint: FakeAdapter([
        CloudNetwork(name="prod/web", cidr="10.96.0.10/32", kind="service"),
    ]))
    before_tenants = len(app.controller_store.tenants)
    before_policies = len(app.controller_store.policies)
    page.pull()
    assert _drain(app, lambda: page.table_net.tree.get_children())
    assert len(app.controller_store.tenants) == before_tenants
    assert len(app.controller_store.policies) == before_policies


def test_compare_lists_overlap(app, page, monkeypatch):
    import netwright.pages.cloud as mod
    _add_endpoint(page)
    _select_first(page)
    monkeypatch.setattr(mod, "build_adapter", lambda endpoint: FakeAdapter([
        CloudNetwork(name="vpc/sub-1", cidr="10.10.0.0/24", kind="subnet"),
    ]))
    app.controller_store.tenants.add(
        __import__("netwright.sdn.tenant", fromlist=["Tenant"]).Tenant(
            name="acme", pools=("10.10.0.0/24",)))
    page.pull_and_compare()
    assert _drain(app, lambda: page.table_cmp.tree.get_children())
    rows = page.table_cmp.tree.get_children()
    assert len(rows) == 1
    values = dict(zip(list(page.table_cmp.tree["columns"]),
                      page.table_cmp.tree.item(rows[0], "values")))
    assert values["tenant"] == "acme"
    assert values["pool"] == "10.10.0.0/24"
    assert values["cidr"] == "10.10.0.0/24"


def test_pull_failure_is_reported(app, page, monkeypatch):
    import netwright.pages.cloud as mod
    _add_endpoint(page)
    _select_first(page)
    monkeypatch.setattr(mod, "build_adapter", lambda endpoint: FakeAdapter(
        error=CloudError("HTTP 401", status=401)))
    page.pull()
    assert _drain(app, lambda: "拉取失败" in page.txt_note.get("1.0", "end"))
    text = page.txt_note.get("1.0", "end")
    assert "401" in text
