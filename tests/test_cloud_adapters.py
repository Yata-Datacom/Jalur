"""test_cloud_adapters.py — 云侧只读适配器（云网融合 M3 内核）。

守住三件事：
  1. K8s / OpenStack 的真实响应能被解析成云侧网段；
  2. 认证失败、缺参数、未知类型一律**报错**，不返回假数据；
  3. 云侧只读：适配器没有任何写云侧的入口。

"看起来已经连上云了"是这类工具最容易犯、也最贵的错——所以第 2、3 条
专门盯这个。
"""
from __future__ import annotations

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from netwright.sdn.cloud import (CloudEndpoint, CloudError, HttpResponse,  # noqa: E402
                                 build_adapter)
from netwright.sdn.cloud.k8s import K8sAdapter  # noqa: E402
from netwright.sdn.cloud.openstack import OpenStackAdapter  # noqa: E402


class FakeTransport:
    """按 URL 返回预置响应，并记录调用（headers 也留着查）。"""

    def __init__(self, responses: dict):
        self.responses = responses
        self.calls = []

    def __call__(self, method, url, headers=None, body=None, ca_file="",
                 verify=True, timeout=None):
        self.calls.append({"method": method, "url": url, "headers": headers or {},
                           "body": body, "ca_file": ca_file, "verify": verify})
        resp = self.responses.get(url)
        if resp is None:
            raise CloudError(f"未预期的请求：{method} {url}", status=404)
        if isinstance(resp, Exception):
            raise resp
        return resp


K8S = "https://k8s.example"
NAMESPACES = {"items": [{"metadata": {"name": "default"}},
                        {"metadata": {"name": "prod"}}]}
SERVICES = {"items": [{
    "metadata": {"namespace": "prod", "name": "web"},
    "spec": {"clusterIP": "10.96.0.10", "externalIPs": ["203.0.113.5"]},
    "status": {"loadBalancer": {"ingress": [{"ip": "198.51.100.7"}]}},
}]}
POLICIES = {"items": [{
    "metadata": {"namespace": "prod", "name": "deny-all"},
    "spec": {"policyTypes": ["Ingress"],
             "podSelector": {"matchLabels": {"app": "web"}}},
}]}


def _k8s_transport():
    return FakeTransport({
        f"{K8S}/api/v1/namespaces": HttpResponse(200, NAMESPACES),
        f"{K8S}/api/v1/services": HttpResponse(200, SERVICES),
        f"{K8S}/apis/networking.k8s.io/v1/networkpolicies": HttpResponse(200, POLICIES),
    })


def _k8s_endpoint(**kw):
    base = {"name": "k8s-prod", "kind": "k8s", "url": K8S, "secret": "tok"}
    base.update(kw)
    return CloudEndpoint(**base)


def test_k8s_parses_namespaces_services_and_policies():
    adapter = K8sAdapter(_k8s_endpoint().to_dict(), transport=_k8s_transport())
    items = adapter.networks()
    by_kind = {}
    for item in items:
        by_kind.setdefault(item.kind, []).append(item)

    assert len(by_kind["namespace"]) == 2
    assert {i.name for i in by_kind["namespace"]} == {"default", "prod"}

    # service 的三种地址都要抓出来，并且是 /32
    cidrs = {i.cidr for i in by_kind["service"]}
    assert cidrs == {"10.96.0.10/32", "203.0.113.5/32", "198.51.100.7/32"}
    assert all(i.name == "prod/web" for i in by_kind["service"])

    # NetworkPolicy 没有地址段，只作展示
    assert len(by_kind["networkpolicy"]) == 1
    policy = by_kind["networkpolicy"][0]
    assert policy.cidr == ""
    assert "app=web" in policy.detail


def test_k8s_sends_bearer_token():
    transport = _k8s_transport()
    K8sAdapter(_k8s_endpoint().to_dict(), transport=transport).networks()
    assert transport.calls
    for call in transport.calls:
        assert call["headers"]["Authorization"] == "Bearer tok"


def test_k8s_without_url_raises():
    adapter = K8sAdapter(_k8s_endpoint(url="").to_dict(), transport=_k8s_transport())
    with pytest.raises(CloudError):
        adapter.networks()


def test_k8s_without_token_raises():
    adapter = K8sAdapter(_k8s_endpoint(secret="").to_dict(), transport=_k8s_transport())
    with pytest.raises(CloudError):
        adapter.networks()


def test_k8s_networkpolicy_failure_does_not_break_pull():
    """老集群没有 networking.k8s.io/v1 —— 不该让整次拉取失败。"""
    transport = FakeTransport({
        f"{K8S}/api/v1/namespaces": HttpResponse(200, NAMESPACES),
        f"{K8S}/api/v1/services": HttpResponse(200, SERVICES),
    })
    adapter = K8sAdapter(_k8s_endpoint().to_dict(), transport=transport)
    items = adapter.networks()
    assert any(i.kind == "service" for i in items)
    assert adapter.warnings, "读不到 NetworkPolicy 应该留下告警"


def test_k8s_http_error_surfaces_as_cloud_error():
    transport = FakeTransport({
        f"{K8S}/api/v1/namespaces": CloudError("HTTP 401", status=401),
    })
    adapter = K8sAdapter(_k8s_endpoint().to_dict(), transport=transport)
    with pytest.raises(CloudError) as excinfo:
        adapter.networks()
    assert excinfo.value.status == 401


OS_AUTH = "http://keystone:5000/v3/auth/tokens"
OS_NET = "http://neutron:8774/v2.0"


def _os_transport(token="tok-123"):
    return FakeTransport({
        OS_AUTH: HttpResponse(200, {"token": {"catalog": [{
            "type": "network",
            "endpoints": [{"interface": "public", "url": OS_NET,
                           "region": "RegionOne"}]}]}},
            headers={"X-Subject-Token": token}),
        f"{OS_NET}/networks": HttpResponse(200, {"networks": [{"id": "n1",
                                                              "name": "ext-net"}]}),
        f"{OS_NET}/subnets": HttpResponse(200, {"subnets": [{"id": "s1",
                                                            "network_id": "n1",
                                                            "cidr": "10.20.30.0/24",
                                                            "name": "sub-1"}]}),
    })


def _os_endpoint(**kw):
    base = {"name": "os-prod", "kind": "openstack", "url": "http://keystone:5000",
            "secret": "pw", "username": "netops", "project": "net"}
    base.update(kw)
    return CloudEndpoint(**base)


def test_openstack_parses_subnets():
    adapter = OpenStackAdapter(_os_endpoint().to_dict(), transport=_os_transport())
    items = adapter.networks()
    assert len(items) == 1
    assert items[0].cidr == "10.20.30.0/24"
    assert items[0].name == "ext-net/sub-1"
    assert items[0].kind == "subnet"


def test_openstack_without_password_raises():
    adapter = OpenStackAdapter(_os_endpoint(secret="").to_dict(),
                                transport=_os_transport())
    with pytest.raises(CloudError):
        adapter.networks()


def test_openstack_without_username_raises():
    adapter = OpenStackAdapter(_os_endpoint(username="").to_dict(),
                                transport=_os_transport())
    with pytest.raises(CloudError):
        adapter.networks()


def test_openstack_missing_token_header_raises():
    transport = _os_transport(token="")
    adapter = OpenStackAdapter(_os_endpoint().to_dict(), transport=transport)
    with pytest.raises(CloudError):
        adapter.networks()


def test_build_adapter_rejects_unknown_kind():
    with pytest.raises(ValueError):
        build_adapter({"name": "x", "kind": "aws", "url": "https://h"})


def test_build_adapter_returns_right_type():
    assert isinstance(build_adapter({"name": "k", "kind": "k8s",
                                     "url": "https://h"}), K8sAdapter)
    assert isinstance(build_adapter({"name": "o", "kind": "openstack",
                                     "url": "https://h"}), OpenStackAdapter)


def test_adapters_expose_no_write_entry():
    """云侧只读：适配器上不许有写方法。"""
    forbidden = ("create", "update", "delete", "apply", "write", "post",
                 "modify", "set_")
    for adapter in (K8sAdapter({"name": "k", "kind": "k8s", "url": "https://h"}),
                    OpenStackAdapter({"name": "o", "kind": "openstack",
                                      "url": "https://h"})):
        for name in dir(adapter):
            if name.startswith("_"):
                continue
            assert not name.lower().startswith(forbidden), (
                f"{type(adapter).__name__} 出现了疑似写入口：{name}")


def test_http_transport_maps_http_error_to_cloud_error(monkeypatch):
    """真实传输层：HTTP 401/500 要变成带状态码的 CloudError。"""
    import urllib.error
    from netwright.sdn.cloud.base import HttpTransport

    def fake_urlopen(req, timeout=None, context=None):
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    with pytest.raises(CloudError) as excinfo:
        HttpTransport()("GET", "https://h/api")
    assert excinfo.value.status == 401
