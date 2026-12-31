"""Windows exe 入口：双击即起 Web 服务（API + 控制台 + WS），就绪后自动开浏览器。

架构不变：exe 只是 server+web 的启动器，行为与 `jalur serve` 一致；
环境变量 JALUR_HOST / JALUR_PORT / JALUR_DATA_DIR / JALUR_SECRET_KEY /
JALUR_ADMIN_TOKEN 同样生效；JALUR_NO_BROWSER=1 可禁止自动开浏览器（测试/无头场景）。
"""
from __future__ import annotations

import os
import sys
import threading
import time
import urllib.request
import webbrowser

# 源码直跑场景（python src/jalur_web/launcher.py）：先把 src 插进 sys.path
_SRC = os.path.normpath(os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "src"))
if os.path.isdir(_SRC) and _SRC not in sys.path:
    sys.path.insert(0, _SRC)


def _open_browser_when_ready(host: str, port: int, deadline_s: float = 60.0) -> None:
    """轮询健康端点，服务就绪后打开控制台；超时则放弃（服务可能仍在启动）。"""
    probe_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    deadline = time.time() + deadline_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(
                    f"http://{probe_host}:{port}/api/v2/health", timeout=1) as resp:
                if resp.status == 200:
                    webbrowser.open(f"http://{probe_host}:{port}/")
                    return
        except Exception:  # noqa: BLE001  服务未就绪属正常等待
            time.sleep(0.5)


def main() -> int:
    host = os.environ.get("JALUR_HOST", "127.0.0.1")
    port = int(os.environ.get("JALUR_PORT", "8000"))

    if os.environ.get("JALUR_NO_BROWSER") != "1" and sys.platform == "win32":
        threading.Thread(
            target=_open_browser_when_ready, args=(host, port), daemon=True).start()

    import uvicorn

    # 直接传 app 对象（而非字符串导入）：PyInstaller 才能静态追踪到jalur_web 依赖树
    from jalur_web.main import app

    uvicorn.run(app, host=host, port=port, log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())