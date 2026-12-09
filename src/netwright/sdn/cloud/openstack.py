"""openstack.py — OpenStack 只读适配器（云网融合 M3）。

只读 Neutron 的 network 与 subnet，拿到的是**云侧真实的地址段**——
这正是拿来和租户地址池做重叠比对的输入。

认证走 Keystone v3（用户名 + 密码 + 项目），拿到 X-Subject-Token 后
从 token catalog 里找 network 服务的 endpoint；同样是 REST + JSON，
不需要 openstacksdk（那属于重量级依赖，按路线图走 optional-dependencies）。

只读：没有创建/修改网络与子网的入口。
"""
from __future__ import annotations

import json

from .base import CloudAdapter, CloudError, CloudNetwork


class OpenStackAdapter(CloudAdapter):
    """Keystone + Neutron 只读访问。"""

    kind = "openstack"
    label = "OpenStack"

    def _auth_base(self) -> str:
        base = self.require_url()
        if not base.endswith("/v3"):
            base += "/v3"
        return base

    def _authenticate(self) -> tuple[str, dict]:
        """返回 (token, catalog)。"""
        password = self.secret()
        if not password:
            raise CloudError("缺少 OpenStack 密码")
        user = str(self.endpoint.get("username") or "").strip()
        if not user:
            raise CloudError("缺少 OpenStack 用户名")
        domain = str(self.endpoint.get("domain") or "Default").strip() or "Default"
        project = str(self.endpoint.get("project") or "").strip()

        body: dict = {"auth": {"identity": {"methods": ["password"],
                                           "password": {"user": {"name": user,
                                                                 "domain": {"name": domain}},
                                                         "password": password}}}}
        if project:
            body["auth"]["scope"] = {"project": {"name": project,
                                                 "domain": {"name": domain}}}
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        resp = self.transport("POST", self._auth_base() + "/auth/tokens",
                              headers=headers,
                              body=json.dumps(body).encode("utf-8"),
                              ca_file=str(self.endpoint.get("ca_file") or ""),
                              verify=bool(self.endpoint.get("verify", True)))
        headers_map = {k.lower(): v for k, v in (getattr(resp, "headers", None) or {}).items()}
        token = headers_map.get("x-subject-token") or ""
        payload = getattr(resp, "payload", None)
        if not isinstance(payload, dict):
            payload = {}
        if not token:
            raise CloudError("Keystone 未返回 X-Subject-Token（认证失败？）")
        return token, payload.get("token") or {}

    def _neutron_base(self, catalog: dict) -> str:
        region = str(self.endpoint.get("region") or "").strip()
        for service in catalog.get("catalog") or []:
            if str(service.get("type") or "") != "network":
                continue
            endpoints = service.get("endpoints") or []
            usable = [e for e in endpoints
                      if str(e.get("interface") or "") in ("public", "internal")]
            if region:
                same = [e for e in usable if str(e.get("region") or "") == region]
                if same:
                    usable = same
            for endpoint in usable:
                url = str(endpoint.get("url") or "").strip()
                if url:
                    return url.rstrip("/")
        raise CloudError("token catalog 里没有 network 服务的 endpoint")

    def _get(self, base: str, path: str, token: str) -> dict:
        headers = {"X-Auth-Token": token, "Accept": "application/json"}
        resp = self.transport("GET", base + path, headers=headers,
                              ca_file=str(self.endpoint.get("ca_file") or ""),
                              verify=bool(self.endpoint.get("verify", True)))
        payload = getattr(resp, "payload", None)
        if not isinstance(payload, dict):
            raise CloudError(f"{base + path} 返回的不是 JSON 对象")
        return payload

    def networks(self) -> list:
        token, catalog = self._authenticate()
        base = self._neutron_base(catalog)
        net_payload = self._get(base, "/networks", token)
        sub_payload = self._get(base, "/subnets", token)

        names = {}
        for net in net_payload.get("networks") or []:
            names[str(net.get("id") or "")] = str(net.get("name") or net.get("id") or "")

        out = []
        for subnet in sub_payload.get("subnets") or []:
            net_id = str(subnet.get("network_id") or "")
            net_name = names.get(net_id, net_id)
            cidr = str(subnet.get("cidr") or "")
            sub_name = str(subnet.get("name") or "")
            out.append(CloudNetwork(name=f"{net_name}/{sub_name}" if sub_name else net_name,
                                    cidr=cidr, kind="subnet", source=self.name,
                                    detail=f"network {net_name}"))
        return out
