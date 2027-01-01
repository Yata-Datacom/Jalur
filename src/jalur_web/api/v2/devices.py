"""设备管理 API。"""
from fastapi import APIRouter, HTTPException, Query
from typing import Optional

from ...services.jalur_service import get_service

router = APIRouter()


@router.get("/devices")
async def list_devices(
    vendor: Optional[str] = Query(None, description="按厂商过滤"),
    role: Optional[str] = Query(None, description="按角色过滤"),
    limit: int = Query(100, ge=1, le=1000, description="返回数量限制")
):
    """获取设备列表。"""
    try:
        devices = get_service().list_devices(vendor=vendor, role=role)
        return {
            "ok": True,
            "count": len(devices),
            "devices": devices[:limit]
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/devices/stats")
async def device_stats():
    """设备统计信息。"""
    try:
        stats = get_service().get_device_stats()
        return {
            "ok": True,
            "stats": stats
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/devices/{host}")
async def get_device(host: str):
    """获取单个设备详情。"""
    try:
        # SNMP 探测是同步阻塞操作（4 OID × 2s timeout），放线程池避免阻塞事件循环
        import asyncio
        device = await asyncio.to_thread(get_service().get_device, host)
        if not device:
            raise HTTPException(status_code=404, detail=f"设备 {host} 不存在")
        
        return {
            "ok": True,
            "device": device
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/devices")
async def add_device(device_data: dict):
    """添加新设备。"""
    try:
        # 验证必需字段
        required_fields = ["host", "vendor"]
        for field in required_fields:
            if field not in device_data:
                raise HTTPException(status_code=400, detail=f"缺少必需字段：{field}")
        
        device = get_service().add_device(device_data)
        
        return {
            "ok": True,
            "message": f"设备 {device['host']} 添加成功",
            "device": device
        }
    except HTTPException:
        raise
    except ValueError as e:
        # 同地址设备已存在等清单校验失败 → 客户端错误，不是服务器错误
        raise HTTPException(status_code=409, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/devices/{host}")
async def delete_device(host: str):
    """删除设备。"""
    try:
        success = get_service().delete_device(host)
        
        if not success:
            raise HTTPException(status_code=404, detail=f"设备 {host} 不存在")
        
        return {
            "ok": True,
            "message": f"设备 {host} 删除成功"
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))