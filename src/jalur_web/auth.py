"""认证模块：JWT token 签发与验证。

安全约定：
  * SECRET_KEY 必须来自环境变量 JALUR_SECRET_KEY；缺失时拒绝签发/验证
    （不再回退到硬编码默认值——那等于公开密钥）。
  * PyJWT 是硬依赖（requirements-web.txt 已列）；缺失直接报错，不静默降级。
  * token 端点需要 ADMIN_TOKEN（环境变量）口令才能铸造，防止匿名铸票。
"""
from __future__ import annotations

import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

try:
    import jwt
except ImportError as exc:      # pragma: no cover - 依赖缺失属于部署错误
    raise RuntimeError(
        "缺少 PyJWT：pip install PyJWT（或安装 requirements-web.txt）") from exc


def _secret_key() -> str:
    key = os.environ.get("JALUR_SECRET_KEY", "")
    if not key or key == "change-this-in-production":
        raise RuntimeError(
            "未设置 JALUR_SECRET_KEY：请生成强随机密钥并写入环境变量"
            "（例：python -c \"import secrets; print(secrets.token_hex(32))\"）")
    if len(key.encode("utf-8")) < 32:
        # HS256 要求密钥不少於 256 bit（RFC 7518 §3.2）；短密钥 PyJWT 会告警且强度不足
        raise RuntimeError(
            "JALUR_SECRET_KEY 强度不足：HS256 要求密钥至少 32 字节"
            "（例：python -c \"import secrets; print(secrets.token_hex(32))\"）")
    return key


ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24  # 24 小时

# 铸造 token 的管理口令（为空时 token 端点整体关闭）
ADMIN_TOKEN = os.environ.get("JALUR_ADMIN_TOKEN", "")


class AuthManager:
    """认证管理器。"""

    def __init__(self):
        self._tokens: dict[str, dict] = {}  # 非 JWT 降级路径的内存表（仅测试用）

    def create_token(self, username: str, role: str = "user") -> str:
        """创建 JWT token。"""
        expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        payload = {
            "sub": username,
            "role": role,
            "exp": expire,
            "iat": datetime.now(timezone.utc),
        }
        return jwt.encode(payload, _secret_key(), algorithm=ALGORITHM)

    def verify_token(self, token: str) -> Optional[dict]:
        """验证 token 并返回用户信息；无效/过期返回 None。"""
        try:
            payload = jwt.decode(token, _secret_key(), algorithms=[ALGORITHM])
        except jwt.ExpiredSignatureError:
            return None
        except jwt.InvalidTokenError:
            return None
        sub = payload.get("sub")
        if not sub:
            return None
        return {
            "username": sub,
            "role": payload.get("role", "user"),
        }

    def revoke_token(self, token: str) -> bool:
        """撤销 token（仅内存表路径有效；JWT 无状态，靠过期兜底）。"""
        if token in self._tokens:
            del self._tokens[token]
            return True
        return False


# 全局认证管理器
auth_manager = AuthManager()


def create_access_token(username: str, role: str = "user") -> str:
    """创建访问 token 的便捷函数。"""
    return auth_manager.create_token(username, role)


def verify_token(token: str) -> Optional[dict]:
    """验证 token 的便捷函数。"""
    return auth_manager.verify_token(token)


def check_admin_token(presented: str) -> bool:
    """校验铸造口令；ADMIN_TOKEN 未配置时一律拒绝（端点关闭）。"""
    if not ADMIN_TOKEN:
        return False
    return secrets.compare_digest(presented, ADMIN_TOKEN)
