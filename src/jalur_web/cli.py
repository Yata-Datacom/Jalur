"""jalur 命令行入口（Linux / Windows 通用）。

子命令：
  serve   启动 Web 服务（API + 控制台 + WebSocket），默认子命令
  check   环境 / 配置自检：依赖、数据目录、密钥强度、可选探测在跑的服务
  version 打印 Jalur 与 Python 版本

环境变量：JALUR_HOST / JALUR_PORT / JALUR_DATA_DIR / JALUR_SECRET_KEY / JALUR_ADMIN_TOKEN
"""
from __future__ import annotations

import argparse
import os
import sys
from typing import Optional

# 仓库根直跑场景：先把 src 插进 sys.path（与 jalur_web.main 同一手法）
_SRC = os.path.normpath(os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "src"))
if os.path.isdir(_SRC) and _SRC not in sys.path:
    sys.path.insert(0, _SRC)

_WEAK_KEYS = {"change-this-in-production", "secret", "jalur", ""}


def _serve(host: str, port: int) -> int:
    import uvicorn

    uvicorn.run("jalur_web.main:app", host=host, port=port, log_level="info")
    return 0


def _check(url: str) -> int:
    """自检：硬失败退出码 1，仅告警退出码 0。"""
    from jalur import __version__

    problems: list[str] = []
    warns: list[str] = []

    print(f"Jalur {__version__} · Python {sys.version.split()[0]}")
    if sys.version_info < (3, 10):
        problems.append(f"Python 需 >=3.10，当前 {sys.version.split()[0]}")

    for mod in ("paramiko", "fastapi", "uvicorn", "jwt", "pydantic"):
        try:
            __import__(mod)
        except ImportError:
            problems.append(f"缺少依赖模块：{mod}（pip install -r requirements-web.txt）")

    data_dir = os.environ.get("JALUR_DATA_DIR", os.path.join(os.getcwd(), "data"))
    try:
        os.makedirs(data_dir, exist_ok=True)
        probe = os.path.join(data_dir, ".jalur-write-probe")
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(probe)
        print(f"[ok] 数据目录可写：{data_dir}")
    except OSError as e:
        problems.append(f"数据目录不可写：{data_dir}（{e}）")

    secret = os.environ.get("JALUR_SECRET_KEY", "")
    if not secret:
        warns.append("JALUR_SECRET_KEY 未设置：服务将随机生成会话密钥（重启后 JWT 失效）")
    elif secret in _WEAK_KEYS or len(secret.encode()) < 32:
        problems.append("JALUR_SECRET_KEY 过弱（<32 字节或默认值），认证端点会拒绝启动")
    else:
        print("[ok] JALUR_SECRET_KEY 强度合规")

    if not os.environ.get("JALUR_ADMIN_TOKEN"):
        warns.append("JALUR_ADMIN_TOKEN 未设置：无法签发登录 JWT（仅本地内网可接受）")
    else:
        print("[ok] JALUR_ADMIN_TOKEN 已设置")

    if url:
        try:
            import urllib.request
            with urllib.request.urlopen(url + "/api/v2/health", timeout=5) as resp:
                print(f"[ok] 服务探测 {url}：HTTP {resp.status}")
        except Exception as e:  # noqa: BLE001  自检要把失败如实报出来
            problems.append(f"服务探测失败 {url}：{e}")

    for w in warns:
        print(f"[warn] {w}")
    for p in problems:
        print(f"[FAIL] {p}")
    if problems:
        print("自检未通过")
        return 1
    print("自检通过")
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="jalur",
        description="Jalur SDN 控制器 Web 控制台：serve / check / version")
    sub = parser.add_subparsers(dest="cmd")

    p_serve = sub.add_parser("serve", help="启动 Web 服务（默认子命令）")
    p_serve.add_argument("--host", default=os.environ.get("JALUR_HOST", "127.0.0.1"),
                         help="监听地址（默认 $JALUR_HOST 或 127.0.0.1）")
    p_serve.add_argument("--port", type=int,
                         default=int(os.environ.get("JALUR_PORT", "8000")),
                         help="监听端口（默认 $JALUR_PORT 或 8000）")

    p_check = sub.add_parser("check", help="环境 / 配置自检")
    p_check.add_argument("--url", default="",
                         help="可选：探测在跑的服务（如 http://127.0.0.1:8000）")

    sub.add_parser("version", help="打印版本")

    args = parser.parse_args(argv)
    cmd = args.cmd or "serve"

    if cmd == "serve":
        return _serve(args.host, args.port)

    if cmd == "version":
        from jalur import __version__
        print(f"Jalur {__version__} · Python {sys.version.split()[0]}")
        return 0

    return _check(args.url)


if __name__ == "__main__":
    sys.exit(main())