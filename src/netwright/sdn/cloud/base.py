"""base.py — 云侧适配器契约与最小 HTTP 传输（云网融合 M3 的地基）。

云侧一律**只读**：只列资源、只做重叠比对，绝不往云里写，也绝不从云里
下发配置到设备。这条边界比功能本身重要——"看起来已经连上云了"是这类
工具最容易犯、也最贵的错。

为什么不用云厂商 SDK：核心零运行时依赖是本项目的硬边界
（见 docs/ROADMAP_CLOUD_SDN.md 第 1 节）。K8s 与 OpenStack 的只读接口
都是 REST + JSON，标准库 urllib 就够；重量级 SDK 以后进
optional-dependencies。

三条既有原则在这里继续成立：
  * 缺参数就报错，不猜默认值；
  * 能力没实装就抛 UnsupportedOperation；
  * 预演/只读不改状态。
"""
from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from ..southbound.base import UnsupportedOperation


class CloudError(RuntimeError):
    """云侧访问失败（认证 / 权限 / 网络 / 响应格式）。

    :param status: HTTP 状态码（没有则为 None）
    """

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class CloudNetwork:
    """云侧一个可参与比对的对象。

    cidr 为空 = 没有地址段的对象（例如 K8s 命名空间、NetworkPolicy）：
    只作展示，不参与重叠计算。
    """

    name: str
    cidr: str = ""
    kind: str = ""
    source: str = ""
    detail: str = ""

    def to_dict(self) -> dict:
        return {"name": self.name, "cidr": self.cidr, "kind": self.kind,
                "source": self.source, "detail": self.detail}


@dataclass
class HttpResponse:
    """一次 HTTP 调用的结果。"""

    status: int = 0
    payload: object = None
    headers: dict = field(default_factory=dict)
    text: str = ""


class HttpTransport:
    """最小 HTTP 传输：只用标准库 urllib（核心零依赖）。

    刻意只支持 GET/POST + JSON：云侧只读接口用不上更多，
    也不值得为它引入第三方 HTTP 库。
    """

    def __init__(self, timeout: float = 15.0):
        self.timeout = float(timeout)

    def _context(self, ca_file: str, verify: bool):
        if ca_file:
            return ssl.create_default_context(cafile=str(ca_file))
        if not verify:
            return ssl._create_unverified_context()
        return None

    def __call__(self, method: str, url: str, headers=None, body=None,
                 ca_file: str = "", verify: bool = True,
                 timeout: float | None = None) -> HttpResponse:
        req = urllib.request.Request(
            url, data=body, method=str(method).upper(), headers=headers or {})
        ctx = self._context(ca_file, verify)
        limit = self.timeout if timeout is None else float(timeout)
        try:
            if ctx is None:
                resp = urllib.request.urlopen(req, timeout=limit)
            else:
                resp = urllib.request.urlopen(req, timeout=limit, context=ctx)
            with resp:
                raw = resp.read()
                status = int(getattr(resp, "status", 0) or 0)
                resp_headers = {k.lower(): v for k, v in (resp.headers or {}).items()}
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:300]
            except Exception:            # noqa: BLE001
                detail = ""
            raise CloudError(
                f"{method} {url} 返回 HTTP {exc.code}"
                + (f"：{detail}" if detail else ""), status=int(exc.code)) from exc
        except urllib.error.URLError as exc:
            raise CloudError(f"{method} {url} 连接失败：{exc.reason}") from exc
        except OSError as exc:
            raise CloudError(f"{method} {url} 连接失败：{exc}") from exc

        text = raw.decode("utf-8", "replace")
        payload: object = text
        if text.strip():
            try:
                payload = json.loads(text)
            except ValueError:
                payload = text
        return HttpResponse(status=status, payload=payload, headers=resp_headers, text=text)


class CloudAdapter:
    """云侧适配器契约（只读）。

    子类实现 networks()，返回 CloudNetwork 列表。
    未实装的能力一律抛 UnsupportedOperation，不返回假数据。
    """

    kind = ""
    label = ""

    def __init__(self, endpoint: dict, transport=None):
        self.endpoint = dict(endpoint or {})
        self.transport = transport or HttpTransport()
        self.warnings: list[str] = []

    # ── 通用工具 ────────────────────────────────────────────────
    @property
    def name(self) -> str:
        return str(self.endpoint.get("name") or "")

    @property
    def url(self) -> str:
        return str(self.endpoint.get("url") or "").strip()

    def secret(self) -> str:
        """取明文凭据（存储里存的是保护过的 token）。"""
        raw = str(self.endpoint.get("secret") or "").strip()
        if not raw:
            return ""
        from netwright.lib.secrets import unprotect
        try:
            return unprotect(raw)
        except Exception as exc:        # noqa: BLE001
            raise CloudError(f"凭据解密失败：{exc}") from exc

    def require_url(self) -> str:
        if not self.url:
            raise CloudError(f"{self.label or self.kind} 缺少访问地址")
        return self.url.rstrip("/")

    def describe(self) -> dict:
        """端点摘要（**不含凭据**）。"""
        return {"kind": self.kind, "name": self.name, "url": self.url,
                "has_secret": bool(self.endpoint.get("secret")),
                "verify": bool(self.endpoint.get("verify", True))}

    def networks(self) -> list:
        """列出云侧网段/对象。子类必须实装。"""
        raise UnsupportedOperation(f"{self.label or self.kind} 适配器未实现 networks()")
