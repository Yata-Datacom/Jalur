"""test_cloud_api.py — 云侧 REST 接口（M3 的北向面）。

守住：
  * 端点增删走 /api/v2/cloud/*，凭据加密后落盘且**不回显**；
  * 拉取只读：只返回云侧对象，不改任何状态；
  * 比对返回的重叠条数与内核一致；
  * 缺参数 / 未知端点 / 云侧报错，都要如实报错而不是静默成功。
"""
from __future__ import annotations

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from netwright.lib.inventory import Inventory  # noqa: E402
from netwright.sdn.cloud import CloudError, CloudNetwork  # noqa: E402
from netwright.sdn.nbapi import dispatch  # noqa: E402
from netwright.sdn.store import ControllerStore  # noqa: E402
from netwright.sdn.tenant import Tenant  # noqa: E402


class FakeAdapter:
    def __init__(self, clouds=None, error=None):
        self.clouds = list(clouds or [])
        self.error = error
        self.warnings = []

    def networks(self):
        if self.error is not None:
            raise self.error
        return self.clouds


@pytest.fixture()
def store(tmp_path):
    st = ControllerStore(Inventory())
    st.base_dir = str(tmp_path)
    return st


def _upsert(store, **kw):
    body = {"name": "k8s-prod", "kind": "k8s", "url": "https://k8s.example",
            "secret": "tok-123"}
    body.update(kw)
    return dispatch(store, "POST", "/api/v2/cloud/endpoints", body)


def test_endpoints_list_is_empty(store):
    status, payload = dispatch(store, "GET", "/api/v2/cloud/endpoints")
    assert status == 200 and payload["ok"] is True
    assert payload["endpoints"] == []


def test_upsert_endpoint_requires_name(store):
    status, payload = _upsert(store, name="")
    assert status == 400 and payload["ok"] is False


def test_upsert_endpoint_rejects_unknown_kind(store):
    status, payload = _upsert(store, kind="aws")
    assert status == 400 and payload["ok"] is False
    assert "未知云侧类型" in payload["message"]


def test_upsert_endpoint_stores_protected_secret(store):
    status, payload = _upsert(store)
    assert status == 200 and payload["ok"] is True
    assert "secret" not in payload["endpoint"]
    assert payload["endpoint"]["has_secret"] is True

    stored = store.cloud.get("k8s-prod")
    assert stored.secret != "tok-123"

    path = os.path.join(store.base_dir, "netwright_cloud.json")
    assert os.path.exists(path)
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    assert "tok-123" not in raw


def test_endpoints_list_after_upsert(store):
    _upsert(store)
    status, payload = dispatch(store, "GET", "/api/v2/cloud/endpoints")
    assert status == 200
    assert len(payload["endpoints"]) == 1
    assert payload["endpoints"][0]["name"] == "k8s-prod"


def test_v4_prefix_is_equivalent(store):
    status, payload = dispatch(store, "GET", "/api/v4/cloud/endpoints")
    assert status == 200 and payload["ok"] is True


def test_upsert_without_secret_keeps_existing_one(store):
    """不带凭据的更新 = 保持原凭据（和界面语义一致）。"""
    _upsert(store)
    first = store.cloud.get("k8s-prod").secret
    status, _payload = _upsert(store, secret="")
    assert status == 200
    assert store.cloud.get("k8s-prod").secret == first


def test_remove_endpoint(store):
    _upsert(store)
    status, payload = dispatch(store, "POST", "/api/v2/cloud/remove",
                               {"name": "k8s-prod"})
    assert status == 200 and payload["ok"] is True
    assert store.cloud.all() == []


def test_remove_unknown_endpoint(store):
    status, payload = dispatch(store, "POST", "/api/v2/cloud/remove",
                               {"name": "nope"})
    assert status == 404


def test_pull_returns_cloud_objects(store, monkeypatch):
    import netwright.sdn.cloud as cloud_pkg
    _upsert(store)
    monkeypatch.setattr(cloud_pkg, "build_adapter", lambda endpoint: FakeAdapter([
        CloudNetwork(name="prod/web", cidr="10.96.0.10/32", kind="service"),
    ]))
    status, payload = dispatch(store, "POST", "/api/v2/cloud/pull",
                               {"name": "k8s-prod"})
    assert status == 200 and payload["ok"] is True
    assert payload["networks"][0]["cidr"] == "10.96.0.10/32"


def test_pull_unknown_endpoint(store):
    status, payload = dispatch(store, "POST", "/api/v2/cloud/pull", {"name": "x"})
    assert status == 404


def test_pull_failure_is_reported(store, monkeypatch):
    import netwright.sdn.cloud as cloud_pkg
    _upsert(store)
    monkeypatch.setattr(cloud_pkg, "build_adapter",
                        lambda endpoint: FakeAdapter(error=CloudError("HTTP 401")))
    status, payload = dispatch(store, "POST", "/api/v2/cloud/pull",
                               {"name": "k8s-prod"})
    assert status == 502
    assert "401" in payload["message"]


def test_compare_reports_overlap(store, monkeypatch):
    import netwright.sdn.cloud as cloud_pkg
    _upsert(store)
    store.tenants.add(Tenant(name="acme", pools=("10.10.0.0/24",)))
    monkeypatch.setattr(cloud_pkg, "build_adapter", lambda endpoint: FakeAdapter([
        CloudNetwork(name="vpc/sub-1", cidr="10.10.0.0/24", kind="subnet"),
    ]))
    status, payload = dispatch(store, "POST", "/api/v2/cloud/compare",
                               {"name": "k8s-prod"})
    assert status == 200 and payload["ok"] is True
    assert payload["overlaps"] == 1
    assert payload["rows"][0]["tenant"] == "acme"


def test_pull_does_not_change_state(store, monkeypatch):
    import netwright.sdn.cloud as cloud_pkg
    _upsert(store)
    before = len(store.tenants)
    monkeypatch.setattr(cloud_pkg, "build_adapter", lambda endpoint: FakeAdapter([
        CloudNetwork(name="vpc/sub-1", cidr="10.10.0.0/24", kind="subnet"),
    ]))
    dispatch(store, "POST", "/api/v2/cloud/pull", {"name": "k8s-prod"})
    assert len(store.tenants) == before
