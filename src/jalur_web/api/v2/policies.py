"""流表策略 API：薄委托层，转发到 jalur.sdn.nbapi（控制器语义接口）。

背景：GET /policies、POST /policies/compile、POST /openflow/validate 一直
存在于控制器北向接口（src/jalur/sdn/nbapi.py），但 web 控制台的 FastAPI 应用
没有挂载它们，#flows 页面会一直 404。本模块只做请求转发，不碰 sdn/ 核心。
鉴权由 include_router 挂载的 JWT 依赖统一处理；nbapi 侧在 store.auth 未配置
时保持开放（与 jalur_service.deploy_intent 同口径）。
"""
from fastapi import APIRouter, HTTPException

from ...services.jalur_service import get_service

router = APIRouter()


def _dispatch(method: str, path: str, body: dict | None = None):
    """委托 nbapi.dispatch；非 200 转成 HTTPException，200 原样透传载荷。"""
    from jalur.sdn import nbapi
    status, payload = nbapi.dispatch(
        get_service().store, method, path, body or {}, headers={})
    if status != 200:
        raise HTTPException(
            status_code=status,
            detail=payload.get("message") or f"请求失败（HTTP {status}）")
    return payload


@router.get("/policies")
async def list_policies(limit: int = 200):
    """最近编译的策略（含 OpenFlow flow 计划）。"""
    return _dispatch("GET", f"/api/v2/policies?limit={limit}")


@router.post("/policies/compile")
async def compile_policy(body: dict):
    """编译意图为策略：{intent_key, params, device_hosts?}。"""
    return _dispatch("POST", "/api/v2/policies/compile", body)


@router.post("/openflow/validate")
async def validate_openflow(body: dict):
    """flow 条目 dry-run 校验：{flows: [...]}。"""
    return _dispatch("POST", "/api/v2/openflow/validate", body)
