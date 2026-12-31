"""意图管理 API。"""
from fastapi import APIRouter, HTTPException, Query

from ...services.jalur_service import get_service

router = APIRouter()


@router.get("/intents")
async def list_intents():
    """获取可用的意图列表。"""
    try:
        intents = get_service().list_intents()
        return {
            "ok": True,
            "intents": intents
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/intents/plan")
async def plan_intent(intent_data: dict):
    """预演意图（轻量预览，不创建运行记录）。"""
    try:
        intent_key = intent_data.get("intent_key")
        params = intent_data.get("params", {})
        device_hosts = intent_data.get("device_hosts")
        
        if not intent_key:
            raise HTTPException(status_code=400, detail="缺少 intent_key")
        
        result = get_service().plan_intent(intent_key, params, device_hosts)
        
        return {
            "ok": True,
            **result
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/intents/create-plan")
async def create_plan(intent_data: dict):
    """创建意图运行计划（生成真实 PolicyRun，可供下发）。"""
    try:
        intent_key = intent_data.get("intent_key")
        params = intent_data.get("params", {})
        device_hosts = intent_data.get("device_hosts")

        if not intent_key:
            raise HTTPException(status_code=400, detail="缺少 intent_key")

        result = get_service().create_plan(intent_key, params, device_hosts)

        return {
            "ok": True,
            **result
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/intents/deploy")
async def deploy_intent(deploy_data: dict):
    """下发意图。"""
    try:
        run_ids = deploy_data.get("run_ids", [])
        
        if not run_ids:
            raise HTTPException(status_code=400, detail="缺少 run_ids")
        
        result = get_service().deploy_intent(run_ids)
        
        return {
            "ok": True,
            **result
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/intents/runs")
async def list_runs(limit: int = Query(50, ge=1, le=500, description="返回数量限制")):
    """获取运行历史。"""
    try:
        runs = get_service().list_runs(limit=limit)
        return {
            "ok": True,
            "runs": runs
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/intents/runs/{run_id}")
async def get_run(run_id: str):
    """获取单个运行详情。"""
    try:
        run = get_service().get_run(run_id)
        
        if not run:
            raise HTTPException(status_code=404, detail=f"运行记录 {run_id} 不存在")
        
        return {
            "ok": True,
            "run": run
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))