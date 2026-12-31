"""webhook.py — Webhook 通知（集成外部系统）。

功能：事件发生时发送 HTTP 请求到外部系统（Slack/钉钉/企业微信等）。

使用场景：
  * 告警通知：配置漂移、设备离线等事件推送到 IM
  * 审计日志：关键操作同步到外部系统
  * 自动化集成：触发下游流程

实现思路：
  1. 订阅 EventBus 事件（topic 前缀匹配）
  2. 事件触发时异步发送 HTTP POST
  3. 支持重试和签名验证

安全约束：
  * URL 只允许 http/https（挡掉 file:// 等本地协议 → SSRF）
  * 拒绝内网 IP / localhost / link-local（防 SSRF 打到内部服务）
  * 不跟随重定向（防被利用跳转到内网）
  * secret 不进 to_dict()（序列化输出不含凭据）
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import threading
import time
import urllib.parse
import urllib.request
import urllib.error
from dataclasses import dataclass, field


@dataclass
class WebhookConfig:
    """Webhook 配置。"""
    name: str
    url: str
    secret: str = ""  # 可选，用于签名验证
    events: list[str] = field(default_factory=lambda: ["*"])  # 订阅的 topic 前缀，"*" 表示全部
    timeout: float = 10.0
    max_retries: int = 3
    retry_delay: float = 2.0

    def to_dict(self) -> dict:
        # 注意：secret 是有意的——序列化输出不能带凭据
        return {
            "name": self.name,
            "url": self.url,
            "events": self.events,
            "timeout": self.timeout,
        }


@dataclass
class WebhookDelivery:
    """Webhook 投递记录。"""
    webhook_name: str
    event_topic: str
    payload: dict
    success: bool
    status_code: int = 0
    error: str = ""
    timestamp: float = field(default_factory=time.time)
    retries: int = 0

    def to_dict(self) -> dict:
        return {
            "webhook": self.webhook_name,
            "event": self.event_topic,
            "success": self.success,
            "status": self.status_code,
            "error": self.error,
            "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.timestamp)),
            "retries": self.retries,
        }


def _validate_url(url: str) -> str:
    """只放行 http/https；拒绝内网 IP / localhost / link-local——防 SSRF。"""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"webhook URL 仅支持 http/https：{url!r}")
    if not parsed.netloc:
        raise ValueError(f"webhook URL 缺少主机名：{url!r}")

    # 提取 hostname（去掉端口）
    hostname = parsed.hostname
    if not hostname:
        raise ValueError(f"webhook URL 无法解析主机名：{url!r}")

    # 拒绝 localhost / loopback
    if hostname in ("localhost", "127.0.0.1", "::1"):
        raise ValueError(f"webhook URL 不允许指向 localhost：{url!r}")

    # 尝试解析 IP，拒绝内网 / link-local / 保留地址
    try:
        ip = ipaddress.ip_address(hostname)
        if (ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
            raise ValueError(f"webhook URL 不允许指向内网/保留 IP：{url!r}")
    except ValueError as e:
        # 不是合法 IP，是域名——放行（DNS rebinding 风险留给部署层防护）
        if "Invalid literal" in str(e) or "does not appear to be an IPv4" in str(e):
            pass
        else:
            raise

    return url


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """禁止重定向——防 SSRF 跳转到内网。"""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(
            req.full_url, code, f"redirect blocked (SSRF guard): {msg}", headers, fp
        )


class WebhookManager:
    """Webhook 管理器。"""

    def __init__(self, bus=None):
        self._webhooks: dict[str, WebhookConfig] = {}
        self._deliveries: list[WebhookDelivery] = []
        self._lock = threading.Lock()
        self._bus = bus

        # 订阅全部事件（topic_prefix=""）；EventBus.subscribe(callback, prefix)
        if bus is not None:
            bus.subscribe(self._on_event, "")

    def add_webhook(self, config: WebhookConfig) -> None:
        """添加 Webhook 配置（URL 协议校验）。"""
        _validate_url(config.url)
        with self._lock:
            self._webhooks[config.name] = config

    def remove_webhook(self, name: str) -> bool:
        """移除 Webhook。"""
        with self._lock:
            if name in self._webhooks:
                del self._webhooks[name]
                return True
            return False

    def list_webhooks(self) -> list[WebhookConfig]:
        """列出所有 Webhook。"""
        with self._lock:
            return list(self._webhooks.values())

    def _on_event(self, event) -> None:
        """EventBus 回调：事件触发时投递到所有匹配的 Webhook。"""
        topic = getattr(event, 'topic', '') or ''

        with self._lock:
            webhooks = list(self._webhooks.values())

        for webhook in webhooks:
            # 检查是否订阅了该 topic（前缀匹配；"*" 全订阅）
            if "*" not in webhook.events and not any(
                    topic.startswith(prefix) for prefix in webhook.events):
                continue

            # 异步投递（不阻塞事件总线）
            thread = threading.Thread(
                target=self._deliver_webhook,
                args=(webhook, event),
                daemon=True
            )
            thread.start()

    def _deliver_webhook(self, webhook: WebhookConfig, event) -> None:
        """投递事件到单个 Webhook（带重试）。"""
        payload = self._build_payload(event)
        topic = getattr(event, 'topic', '') or 'unknown'

        for attempt in range(webhook.max_retries):
            delivery = WebhookDelivery(
                webhook_name=webhook.name,
                event_topic=topic,
                payload=payload,
                success=False
            )

            try:
                status_code, error = self._send_http(webhook, payload)
                delivery.status_code = status_code
                delivery.error = error
                delivery.success = (200 <= status_code < 300)
                delivery.retries = attempt

            except Exception as e:
                delivery.error = str(e)
                delivery.retries = attempt

            # 记录投递结果
            with self._lock:
                self._deliveries.append(delivery)
                # 只保留最近 100 条
                if len(self._deliveries) > 100:
                    self._deliveries = self._deliveries[-100:]

            if delivery.success:
                break

            # 重试前等待
            if attempt < webhook.max_retries - 1:
                time.sleep(webhook.retry_delay)

    def _build_payload(self, event) -> dict:
        """构建 Webhook payload。"""
        return {
            "event": getattr(event, 'topic', 'unknown'),
            "message": getattr(event, 'message', ''),
            "severity": getattr(event, 'severity', 'info'),
            "source": getattr(event, 'source', ''),
            "timestamp": time.time(),
            "data": getattr(event, 'data', {}),
        }

    def _send_http(self, webhook: WebhookConfig, payload: dict) -> tuple[int, str]:
        """发送 HTTP POST 请求。"""
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "Jalur-SDN/4.9",
        }

        # 添加签名（如果配置了 secret）
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        if webhook.secret:
            signature = hmac.new(
                webhook.secret.encode('utf-8'),
                body,
                hashlib.sha256
            ).hexdigest()
            headers["X-Webhook-Signature"] = f"sha256={signature}"

        req = urllib.request.Request(
            webhook.url,
            data=body,
            headers=headers,
            method='POST'
        )

        try:
            # 使用自定义 opener 禁止重定向（防 SSRF）
            opener = urllib.request.build_opener(_NoRedirectHandler)
            with opener.open(req, timeout=webhook.timeout) as resp:
                return resp.status, ""
        except urllib.error.HTTPError as e:
            return e.code, str(e)
        except Exception as e:
            return 0, str(e)

    def get_deliveries(self, limit: int = 50) -> list[WebhookDelivery]:
        """获取投递历史。"""
        with self._lock:
            return self._deliveries[-limit:]


# 预定义的 Webhook 模板
PRESET_WEBHOOKS = {
    "slack": lambda url, **kwargs: WebhookConfig(
        name="slack",
        url=url,
        **kwargs
    ),
    "dingtalk": lambda url, secret="", **kwargs: WebhookConfig(
        name="dingtalk",
        url=url,
        secret=secret,
        **kwargs
    ),
}


def create_webhook_manager(bus=None) -> WebhookManager:
    """创建 Webhook 管理器。"""
    return WebhookManager(bus=bus)