"""拓扑 API。"""
from fastapi import APIRouter, HTTPException

from ...services.jalur_service import get_service

router = APIRouter()


@router.get("/topology")
async def get_topology():
    """获取网络拓扑。"""
    try:
        topology = get_service().get_topology()
        return {
            "ok": True,
            **topology
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/topology/sync")
async def sync_topology():
    """同步拓扑（重新发现）。"""
    try:
        result = get_service().sync_topology()
        return {
            "ok": True,
            **result
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/topology/stats")
async def topology_stats():
    """拓扑统计信息。"""
    try:
        stats = get_service().get_topology_stats()
        return {
            "ok": True,
            "stats": stats
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))