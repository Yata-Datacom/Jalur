"""事件历史 API。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from ...services.jalur_service import JalurService

router = APIRouter()


class EventResponse(BaseModel):
    """事件响应模型。"""
    topic: str
    message: str
    severity: str
    source: str
    data: dict | None = None
    ts: float


@router.get("/events", response_model=dict)
async def get_events(
    limit: int = 100,
    service: JalurService = Depends(JalurService.get_instance)
):
    """获取事件历史（从 EventBus.history）。
    
    Args:
        limit: 返回事件数量上限（默认 100，最大 500）
        
    Returns:
        {"events": [...], "count": int}
    """
    if limit < 1 or limit > 500:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="limit 必须在 1-500 之间"
        )
    
    try:
        # 从 EventBus 获取历史事件（按时间倒序）
        events = service.store.bus.snapshot(limit=limit)
        
        # 转换为响应格式
        event_list = []
        for ev in events:
            event_list.append({
                "id": ev.id,
                "topic": ev.topic,
                "type": ev.topic,  # 前端期望 type 字段
                "message": ev.message,
                "severity": ev.severity,
                "source": ev.source,
                "data": ev.data,
                "ts": ev.ts,
                "time": ev.time if hasattr(ev, 'time') else ""
            })
        
        return {
            "events": event_list,
            "count": len(event_list)
        }
        
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"获取事件历史失败：{str(exc)}"
        )
