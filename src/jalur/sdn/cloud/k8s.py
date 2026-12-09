"""k8s.py — Kubernetes 只读适配器（云网融合 M3）。

只列三类对象，全部走 REST + JSON（标准库 urllib，核心零依赖）：

  * namespace      —— 有名字没网段，只作展示
  * service        —— ClusterIP / ExternalIP / LB Ingress 的地址段
  * networkpolicy  —— 有名字没网段（选择器语义），只作展示

认证两种：

  * in-cluster：读 /var/run/secrets/kubernetes.io/serviceaccount/ 下的
    token 与 ca.crt（集群里跑 Pod 时最省事）；
  * 显式地址 + Bearer token（凭据在本地是 DPAPI 保护过的）。

只读：这里没有任何写操作的入口——没实装的东西不假装有。
"""
from __future__ import annotations

import os

from .base import CloudAdapter, CloudError, CloudNetwork

SA_DIR = "/var/run/secrets/kubernetes.io/serviceaccount"


def _cidr_from_ip(ip: str) -> str:
    """单个地址 → /32（K8s 里 service 地址就是单点）。"""
    ip = str(ip or "").strip()
    if not ip or ip in ("None", "null"):
        return ""
    if "/" in ip:
        return ip
    if ":" in ip:                       # IPv6
        return f"{ip}/128"
    return f"{ip}/32"


class K8sAdapter(CloudAdapter):
    """Kubernetes API 只读访问。"""

    kind = "k8s"
    label = "Kubernetes"

    def _base(self) -> str:
        if self.url:
            return self.url.rstrip("/")
        if self.endpoint.get("incluster"):
            return "https://kubernetes.default.svc"
        raise CloudError("缺少 K8s API 地址（或勾选 in-cluster）")

    def _token(self) -> str:
        token = self.secret()
        if token:
            return token
        if self.endpoint.get("incluster"):
            path = os.path.join(SA_DIR, "token")
            try:
                with open(path, encoding="utf-8") as f:
                    return f.read().strip()
            except OSError as exc:
                raise CloudError(f"读取 in-cluster SA token 失败：{exc}") from exc
        raise CloudError("缺少 K8s 访问令牌")

    def _ca(self) -> str:
        ca_file = str(self.endpoint.get("ca_file") or "").strip()
        if ca_file:
            return ca_file
        if self.endpoint.get("incluster"):
            path = os.path.join(SA_DIR, "ca.crt")
            if os.path.exists(path):
                return path
        return ""

    def _get(self, path: str) -> dict:
        url = self._base() + path
        headers = {"Authorization": f"Bearer {self._token()}",
                   "Accept": "application/json"}
        resp = self.transport("GET", url, headers=headers,
                              ca_file=self._ca(),
                              verify=bool(self.endpoint.get("verify", True)))
        payload = resp.payload if hasattr(resp, "payload") else resp
        if not isinstance(payload, dict):
            raise CloudError(f"{url} 返回的不是 JSON 对象")
        return payload

    def _namespaces(self) -> list:
        items = self._get("/api/v1/namespaces").get("items") or []
        out = []
        for item in items:
            meta = item.get("metadata") or {}
            out.append(CloudNetwork(name=str(meta.get("name") or ""),
                                    kind="namespace", source=self.name,
                                    detail="命名空间（无地址段）"))
        return out

    def _services(self) -> list:
        items = self._get("/api/v1/services").get("items") or []
        out = []
        for item in items:
            meta = item.get("metadata") or {}
            spec = item.get("spec") or {}
            status = item.get("status") or {}
            ns = str(meta.get("namespace") or "")
            name = f"{ns}/{meta.get('name')}" if ns else str(meta.get("name") or "")
            addrs = []
            cluster_ip = _cidr_from_ip(spec.get("clusterIP"))
            if cluster_ip:
                addrs.append((cluster_ip, "ClusterIP"))
            for ext in spec.get("externalIPs") or []:
                cidr = _cidr_from_ip(ext)
                if cidr:
                    addrs.append((cidr, "ExternalIP"))
            ingress = ((status.get("loadBalancer") or {}).get("ingress") or [])
            for ing in ingress:
                cidr = _cidr_from_ip(ing.get("ip"))
                if cidr:
                    addrs.append((cidr, "LoadBalancer"))
            for cidr, kind in addrs:
                out.append(CloudNetwork(name=name, cidr=cidr, kind="service",
                                        source=self.name,
                                        detail=f"{kind} · {ns or 'default'}"))
        return out

    def _network_policies(self) -> list:
        try:
            items = self._get("/apis/networking.k8s.io/v1/networkpolicies").get("items") or []
        except CloudError as exc:
            # 老集群没有 networking.k8s.io/v1，或 RBAC 不给读——都不该让整次拉取失败
            self.warnings.append(f"NetworkPolicy 未读取：{exc}")
            return []
        out = []
        for item in items:
            meta = item.get("metadata") or {}
            spec = item.get("spec") or {}
            ns = str(meta.get("namespace") or "")
            name = f"{ns}/{meta.get('name')}" if ns else str(meta.get("name") or "")
            labels = ((spec.get("podSelector") or {}).get("matchLabels") or {})
            types = ",".join(spec.get("policyTypes") or [])
            selector = ",".join(f"{k}={v}" for k, v in sorted(labels.items()))
            detail = f"策略类型 {types or '未声明'}"
            if selector:
                detail += f" · 选择器 {selector}"
            out.append(CloudNetwork(name=name, kind="networkpolicy",
                                    source=self.name, detail=detail))
        return out

    def networks(self) -> list:
        out = []
        out.extend(self._namespaces())
        out.extend(self._services())
        out.extend(self._network_policies())
        return out
