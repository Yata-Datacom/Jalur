"""Jalur Web API — 前后端分离的 REST API 服务。

功能：
  - REST API（/api/v2/*）
  - WebSocket 实时推送
  - JWT 认证（除 /health、/auth/token、/ 外全部需要 Bearer token）
  - 自动文档（/docs, /redoc）
"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from typing import Optional

from pathlib import Path

from fastapi import FastAPI, HTTPException, Depends, status, Request, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel

import jalur
from jalur import paths

from .api.v2 import devices, topology, intents, health, tasks, system, events, policies
from .websocket.manager import manager
from .auth import verify_token, create_access_token, check_admin_token

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# 安全方案
security = HTTPBearer(auto_error=False)


async def get_current_user(credentials: Optional[HTTPAuthorizationCredentials] = Depends(security)):
    """获取当前用户（从 token）；无/坏 token 一律 401。"""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="缺少认证凭据",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_info = verify_token(credentials.credentials)
    if user_info is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的认证凭据",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user_info


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理。"""
    import asyncio

    logger.info("Jalur Web API 启动中...")

    # 初始化服务层（数据目录：JALUR_DATA_DIR 环境变量优先；
    # 打包 exe 运行时默认 exe 同级目录，源码运行默认 ./data）
    from .services.jalur_service import JalurService
    service = JalurService.get_instance()
    data_dir = os.environ.get("JALUR_DATA_DIR")
    if not data_dir:
        from jalur import paths
        data_dir = paths.data_dir() if paths.is_frozen() else "./data"
    service.initialize(data_dir=data_dir)
    app.state.service = service

    # EventBus → WebSocket 桥：控制器内部事件（部署/回滚/漂移等）实时推给前端。
    # publish 在任意线程发生；用 call_soon_threadsafe 把广播调度回事件循环。
    loop = asyncio.get_running_loop()

    def _bridge_event(ev):
        payload = {
            "type": ev.topic,          # 前端读 msg.type（兼容旧字段名）
            "topic": ev.topic,
            "message": ev.message,
            "severity": ev.severity,
            "source": ev.source,
            "data": ev.data,
            "ts": ev.ts,
        }
        try:
            loop.call_soon_threadsafe(
                lambda: asyncio.create_task(manager.broadcast(payload)))
        except RuntimeError:
            pass  # 循环已关闭（shutdown 竞态），丢弃即可

    try:
        unsub = service.store.bus.subscribe(_bridge_event, "")
        app.state._event_bridge = _bridge_event
        app.state._event_unsub = unsub  # 保存取消函数，shutdown 时调用防重复订阅
    except Exception as exc:      # noqa: BLE001  桥接失败不影响 API 可用性
        logger.warning("EventBus→WebSocket 桥接注册失败：%s", exc)

    logger.info("服务层初始化完成（data_dir=%s）", data_dir)

    yield

    logger.info("Jalur Web API 关闭中...")

    # 关闭前落盘控制器状态（运行档案/拓扑等），优雅重启不丢数据
    service = getattr(app.state, "service", None)
    if service is not None:
        try:
            if service.save_state():
                logger.info("控制器状态已落盘")
        except Exception:      # noqa: BLE001  落盘失败不阻塞关闭
            logger.warning("控制器状态落盘失败", exc_info=True)

    # 取消事件订阅，防止下次启动时重复注册
    unsub = getattr(app.state, "_event_unsub", None)
    if callable(unsub):
        try:
            unsub()
        except Exception:
            pass


# 创建 FastAPI 应用
app = FastAPI(
    title="Jalur SDN Controller API",
    description="前后端分离的 SDN 控制器 REST API（JWT 认证）",
    version="4.9.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# 配置 CORS（生产部署用环境变量 JALUR_CORS_ORIGINS 覆盖，逗号分隔）
_default_origins = [
    "http://localhost:3000",
    "http://localhost:5173",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:5173",
    "http://localhost:8080",
]
_cors_env = os.environ.get("JALUR_CORS_ORIGINS", "")
allow_origins = [o.strip() for o in _cors_env.split(",") if o.strip()] or _default_origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

# 注册路由（devices/topology/intents/tasks/system 挂鉴权依赖；health 保持公开探活）
app.include_router(health.router, prefix="/api/v2", tags=["Health"])
app.include_router(devices.router, prefix="/api/v2", tags=["Devices"],
                   dependencies=[Depends(get_current_user)])
app.include_router(topology.router, prefix="/api/v2", tags=["Topology"],
                   dependencies=[Depends(get_current_user)])
app.include_router(intents.router, prefix="/api/v2", tags=["Intents"],
                   dependencies=[Depends(get_current_user)])
app.include_router(policies.router, prefix="/api/v2", tags=["Policies"],
                   dependencies=[Depends(get_current_user)])
app.include_router(tasks.router, prefix="/api/v2", tags=["Tasks"],
                   dependencies=[Depends(get_current_user)])
app.include_router(system.router, prefix="/api/v2", tags=["System"],
                   dependencies=[Depends(get_current_user)])
app.include_router(events.router, prefix="/api/v2", tags=["Events"],
                   dependencies=[Depends(get_current_user)])


class TokenRequest(BaseModel):
    username: str
    role: str = "user"
    admin_token: str = ""


@app.post("/api/v2/auth/token")
async def create_token(req: TokenRequest):
    """铸造访问 token：需要 JALUR_ADMIN_TOKEN 口令（未配置时端点关闭）。"""
    if not check_admin_token(req.admin_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="admin_token 无效或未配置 JALUR_ADMIN_TOKEN",
        )

    token = create_access_token(req.username, req.role)
    return {
        "ok": True,
        "access_token": token,
        "token_type": "bearer",
        "username": req.username,
        "role": req.role,
    }


@app.get("/api/v2/auth/me")
async def get_me(current_user: Optional[dict] = Depends(get_current_user)):
    """获取当前用户信息。"""
    return {
        "ok": True,
        "authenticated": True,
        "user": current_user,
    }


# WebSocket 端点（浏览器 WS 不能带 header，token 走 query param：?token=…）
@app.websocket("/ws/events")
async def websocket_events(websocket: WebSocket, token: str = ""):
    """实时事件推送；未携带有效 token 直接拒绝（1008）。"""
    user_info = verify_token(token) if token else None
    if user_info is None:
        await websocket.close(code=1008, reason="缺少或无效的认证凭据")
        return

    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except Exception as e:
        logger.error("WebSocket 错误：%s", e)
    finally:
        manager.disconnect(websocket)


# 全局异常处理（对外只给类型与通用信息，细节进日志）
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """全局异常处理器。"""
    logger.error("未捕获异常 %s %s: %s", request.method, request.url.path, exc,
                 exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "ok": False,
            "message": f"内部错误：{type(exc).__name__}",
        }
    )


# Web 控制台静态目录：源码运行=仓库根/web_frontend；打包后优先包内 _MEIPASS/web_frontend，
# 也允许 exe 同级目录自带（与 templates 同一套 resource_dir 规则）
_WEB_CONSOLE_DIR = Path(paths.resource_dir("web_frontend"))


@app.get("/")
async def root():
    """根路径：有控制台前端时返回 SPA 外壳（单进程模型，参照 netinspectd），
    否则返回 API 信息 JSON。"""
    index = _WEB_CONSOLE_DIR / "index.html"
    if index.is_file():
        return FileResponse(str(index), media_type="text/html")
    return {
        "name": "Jalur SDN Controller API",
        "version": jalur.__version__,
        "docs": "/docs",
        "health": "/api/v2/health",
        "auth": "/api/v2/auth/token",
    }


# 静态资源兜底挂载（放在所有显式路由之后：/api/*、/ws/*、/docs 优先匹配）。
# index.html 引用绝对路径 /css/*、/js/*，故直接挂目录根本身。
if _WEB_CONSOLE_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(_WEB_CONSOLE_DIR), html=True),
              name="web-console")


def main() -> None:
    """控制台入口（`jalur` 命令 / `python -m jalur_web.main`）：启动 Web 服务。"""
    import uvicorn
    uvicorn.run(
        "jalur_web.main:app",
        host=os.environ.get("JALUR_HOST", "127.0.0.1"),
                # 端口：JALUR_PORT 优先，其次 .env.example 文档的 API_PORT，默认 8000
        port=int(os.environ.get("JALUR_PORT") or os.environ.get("API_PORT") or "8000"),
        log_level="info",
    )


if __name__ == "__main__":
    main()
