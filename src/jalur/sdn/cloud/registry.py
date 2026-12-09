"""registry.py — 云侧端点配置与持久化（凭据受保护）。

端点配置放独立文件 jalur_cloud.json，**不放**控制器状态文件
（jalur_controller.json 明确不含凭据）。

凭据用 lib.secrets.protect 保护：Windows 走 DPAPI（当前用户可解），
其他平台降级为带标记的明文，降级原因由调用方如实展示——静默降级
等于把密码明文写进配置文件。

仍然遵守两条：不引入数据库（JSON 文件）、核心零依赖（只用标准库）。
"""
from __future__ import annotations

import json
import os

from .base import CloudAdapter

FILENAME = "jalur_cloud.json"
# 更名历史：netwright → jalur（v4.8.0 改名）；旧文件仍然读
LEGACY_FILENAMES = ("netwright_cloud.json",)
VERSION = 1
KINDS = ("k8s", "openstack")


class CloudEndpoint:
    """一个云侧接入点。secret 存的是**保护后的** token。"""

    __slots__ = ("name", "kind", "url", "secret", "username", "project",
                 "domain", "region", "ca_file", "verify", "incluster")

    def __init__(self, name: str, kind: str, url: str = "", secret: str = "",
                 username: str = "", project: str = "", domain: str = "",
                 region: str = "", ca_file: str = "", verify: bool = True,
                 incluster: bool = False):
        self.name = str(name or "").strip()
        self.kind = str(kind or "").strip().lower()
        self.url = str(url or "").strip()
        self.secret = str(secret or "").strip()
        self.username = str(username or "").strip()
        self.project = str(project or "").strip()
        self.domain = str(domain or "").strip()
        self.region = str(region or "").strip()
        self.ca_file = str(ca_file or "").strip()
        self.verify = bool(verify)
        self.incluster = bool(incluster)

    def to_dict(self) -> dict:
        return {"name": self.name, "kind": self.kind, "url": self.url,
                "secret": self.secret, "username": self.username,
                "project": self.project, "domain": self.domain,
                "region": self.region, "ca_file": self.ca_file,
                "verify": self.verify, "incluster": self.incluster}

    @classmethod
    def from_dict(cls, data: dict) -> "CloudEndpoint":
        data = data or {}
        return cls(name=data.get("name", ""), kind=data.get("kind", ""),
                   url=data.get("url", ""), secret=data.get("secret", ""),
                   username=data.get("username", ""), project=data.get("project", ""),
                   domain=data.get("domain", ""), region=data.get("region", ""),
                   ca_file=data.get("ca_file", ""),
                   verify=bool(data.get("verify", True)),
                   incluster=bool(data.get("incluster", False)))

    def public_dict(self) -> dict:
        """对外/界面用的摘要：**不含凭据**。"""
        return {"name": self.name, "kind": self.kind, "url": self.url,
                "username": self.username, "project": self.project,
                "region": self.region, "ca_file": self.ca_file,
                "verify": self.verify, "incluster": self.incluster,
                "has_secret": bool(self.secret)}

    def to_adapter_dict(self) -> dict:
        """构造适配器用的完整参数（含受保护的凭据）。"""
        return self.to_dict()


def protect_secret(plain: str) -> tuple:
    """明文 -> 存储 token。返回 (token, 降级原因)。

    降级原因非空 = 这台机器上只能明文存，界面必须如实提示。
    """
    from jalur.lib.secrets import last_error, protect
    if not plain:
        return "", ""
    token = protect(plain)
    return token, last_error()


class CloudRegistry:
    """云侧端点集合（内存 + JSON 文件）。"""

    def __init__(self, endpoints=None):
        self._endpoints: dict = {}
        for endpoint in (endpoints or ()):
            if isinstance(endpoint, CloudEndpoint):
                item = endpoint
            else:
                item = CloudEndpoint.from_dict(endpoint)
            if item.name:
                self._endpoints[item.name] = item

    def all(self) -> list:
        return list(self._endpoints.values())

    def get(self, name: str):
        return self._endpoints.get(str(name or "").strip())

    def upsert(self, endpoint) -> CloudEndpoint:
        """新增或覆盖一个端点。参数不合法直接抛 ValueError（不猜、不静默修正）。"""
        if not isinstance(endpoint, CloudEndpoint):
            endpoint = CloudEndpoint.from_dict(endpoint)
        if not endpoint.name:
            raise ValueError("端点名不能为空")
        if endpoint.kind not in KINDS:
            raise ValueError(f"未知云侧类型：{endpoint.kind!r}（支持 {', '.join(KINDS)}）")
        if not endpoint.url and not (endpoint.kind == "k8s" and endpoint.incluster):
            raise ValueError("缺少云侧访问地址")
        self._endpoints[endpoint.name] = endpoint
        return endpoint

    def remove(self, name: str) -> bool:
        return self._endpoints.pop(str(name or "").strip(), None) is not None

    def to_dict(self) -> dict:
        return {"version": VERSION,
                "endpoints": [e.to_dict() for e in self.all()]}

    @classmethod
    def from_dict(cls, data: dict) -> "CloudRegistry":
        data = data or {}
        return cls(data.get("endpoints") or [])

    def save(self, base_dir: str) -> bool:
        path = os.path.join(base_dir, FILENAME)
        if not self.all():
            # 没有端点就把旧文件删掉——免得留下过期配置还在生效
            try:
                if os.path.exists(path):
                    os.remove(path)
                return True
            except OSError:
                return False
        tmp = path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
            return True
        except OSError:
            return False

    def load(self, base_dir: str) -> bool:
        path = os.path.join(base_dir, FILENAME)
        if not os.path.exists(path):
            for legacy_name in LEGACY_FILENAMES:
                legacy = os.path.join(base_dir, legacy_name)
                if os.path.isfile(legacy):
                    path = legacy
                    break
        try:
            with open(path, encoding="utf-8") as f:
                payload = json.load(f)
        except (OSError, ValueError):
            return False
        if not isinstance(payload, dict):
            return False
        self._endpoints = {}
        for raw in payload.get("endpoints") or []:
            item = CloudEndpoint.from_dict(raw)
            if item.name:
                self._endpoints[item.name] = item
        return True


def build_adapter(endpoint, transport=None) -> CloudAdapter:
    """按类型造适配器。未知类型抛 ValueError（不猜厂商）。"""
    if isinstance(endpoint, CloudEndpoint):
        data = endpoint.to_adapter_dict()
    else:
        data = dict(endpoint or {})
    kind = str(data.get("kind") or "").strip().lower()
    if kind == "k8s":
        from .k8s import K8sAdapter
        return K8sAdapter(data, transport=transport)
    if kind == "openstack":
        from .openstack import OpenStackAdapter
        return OpenStackAdapter(data, transport=transport)
    raise ValueError(f"未知云侧类型：{kind!r}（支持 {', '.join(KINDS)}）")
