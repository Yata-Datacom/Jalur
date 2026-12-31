"""系统管理 API：变更窗口、配置漂移检测、备份、Webhook。"""
import asyncio
import functools

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ...services.jalur_service import get_service

router = APIRouter()


# ── 变更窗口 ────────────────────────────────────────────────────────

@router.get("/system/change-window")
async def get_change_window_status():
    """获取当前变更窗口状态与规则列表。"""
    try:
        svc = get_service()
        manager = svc.change_window_manager
        allowed, report = manager.check_and_report()

        windows = []
        for w in manager.list_windows():
            windows.append({
                "name": w.name,
                "days_of_week": w.days_of_week,
                "start_time": w.start_time,
                "end_time": w.end_time,
                "description": w.description,
                "active_now": w.is_active(),
            })

        return {
            "ok": True,
            "allowed": allowed,
            "report": report,
            "windows": windows,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class ChangeWindowRequest(BaseModel):
    name: str
    days_of_week: list[int] = [0, 1, 2, 3, 4]  # 周一到周五
    start_time: str = "02:00"
    end_time: str = "06:00"
    description: str = ""


@router.post("/system/change-window")
async def add_change_window(req: ChangeWindowRequest):
    """添加变更窗口规则。"""
    try:
        from jalur.sdn.change_window import ChangeWindow

        svc = get_service()
        manager = svc.change_window_manager

        # 验证时间格式
        for t in (req.start_time, req.end_time):
            parts = t.split(":")
            if len(parts) != 2 or not all(p.isdigit() for p in parts):
                raise HTTPException(status_code=400, detail=f"时间格式错误：{t}（应为 HH:MM）")
            h, m = int(parts[0]), int(parts[1])
            if not (0 <= h <= 23 and 0 <= m <= 59):
                raise HTTPException(status_code=400, detail=f"时间超出范围：{t}")

        # 验证星期几
        for d in req.days_of_week:
            if not (0 <= d <= 6):
                raise HTTPException(status_code=400, detail=f"星期几超出范围：{d}（0=周一…6=周日）")

        window = ChangeWindow(
            name=req.name,
            days_of_week=req.days_of_week,
            start_time=req.start_time,
            end_time=req.end_time,
            description=req.description,
        )
        manager.add_window(window)

        return {
            "ok": True,
            "message": f"变更窗口 '{req.name}' 已添加",
            "window": {
                "name": window.name,
                "days_of_week": window.days_of_week,
                "start_time": window.start_time,
                "end_time": window.end_time,
                "description": window.description,
            },
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/system/change-window/{name}")
async def remove_change_window(name: str):
    """删除变更窗口规则。"""
    try:
        svc = get_service()
        manager = svc.change_window_manager

        if not manager.remove_window(name):
            raise HTTPException(status_code=404, detail=f"变更窗口 '{name}' 不存在")

        return {"ok": True, "message": f"变更窗口 '{name}' 已删除"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── 配置漂移检测 ────────────────────────────────────────────────────

@router.post("/system/drift-check")
async def trigger_drift_check(device_host: str = ""):
    """触发配置漂移检测（读现网配置 vs 最近快照）。

    :param device_host: 指定设备主机；留空则检测所有有快照的设备。
    """
    try:
        svc = get_service()
        # SSH/SNMP 现网读取是同步阻塞操作（每台最长 timeout 秒），
        # 放线程池避免卡住事件循环（与 devices.py get_device 同一模式）
        result = await asyncio.to_thread(
            functools.partial(svc.drift_check, host=device_host or None))
        return {"ok": True, **result}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── 配置备份 ────────────────────────────────────────────────────────

@router.post("/system/backup/{host}")
async def backup_device(host: str):
    """对单台设备做配置快照。"""
    try:
        svc = get_service()
        # 同上：SSH 读配置阻塞，放线程池
        result = await asyncio.to_thread(svc.backup_device, host)
        return {"ok": True, "backup": result}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/system/backups")
async def list_backups():
    """列出所有有快照的设备及其最新快照信息。"""
    try:
        svc = get_service()
        store = svc.store
        if not store.backups:
            return {"ok": True, "devices": []}

        devices = store.backups.devices()
        result = []
        for name in devices:
            latest = store.backups.latest(name)
            if latest:
                result.append({
                    "device": name,
                    "filename": latest.filename,
                    "size": latest.size,
                    "timestamp": latest.ts,
                })
        return {"ok": True, "devices": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Webhook 管理 ────────────────────────────────────────────────────

class WebhookRequest(BaseModel):
    name: str
    url: str
    secret: str = ""
    events: list[str] = ["*"]
    timeout: float = 10.0
    max_retries: int = 3


@router.get("/system/webhooks")
async def list_webhooks():
    """列出所有 Webhook 配置。"""
    try:
        svc = get_service()
        webhooks = svc.webhook_manager.list_webhooks()
        return {
            "ok": True,
            "webhooks": [w.to_dict() for w in webhooks],
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/system/webhooks")
async def add_webhook(req: WebhookRequest):
    """添加 Webhook。"""
    try:
        from jalur.sdn.webhook import WebhookConfig

        svc = get_service()
        config = WebhookConfig(
            name=req.name,
            url=req.url,
            secret=req.secret,
            events=req.events,
            timeout=req.timeout,
            max_retries=req.max_retries,
        )
        svc.webhook_manager.add_webhook(config)

        return {
            "ok": True,
            "message": f"Webhook '{req.name}' 已添加",
            "webhook": config.to_dict(),
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/system/webhooks/{name}")
async def remove_webhook(name: str):
    """删除 Webhook。"""
    try:
        svc = get_service()
        if not svc.webhook_manager.remove_webhook(name):
            raise HTTPException(status_code=404, detail=f"Webhook '{name}' 不存在")
        return {"ok": True, "message": f"Webhook '{name}' 已删除"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/system/webhooks/deliveries")
async def list_webhook_deliveries(limit: int = 50):
    """列出 Webhook 投递历史。"""
    try:
        svc = get_service()
        deliveries = svc.webhook_manager.get_deliveries(limit=limit)
        return {
            "ok": True,
            "count": len(deliveries),
            "deliveries": [d.to_dict() for d in deliveries],
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── 系统信息 ────────────────────────────────────────────────────────

@router.get("/system/info")
async def system_info():
    """系统信息：版本、运行时间、功能模块状态。"""
    try:
        svc = get_service()
        # store 属性在未初始化时抛 RuntimeError——这里吞掉，runtime 段留空
        try:
            store = svc.store
        except RuntimeError:
            store = None

        info = {
            "ok": True,
            "version": "4.9.0",
            "api_version": "v2",
            "features": {
                "jwt_auth": True,
                "websocket": True,
                "topology_discovery": True,
                "intent_lifecycle": True,
                "change_window": True,
                "drift_detection": True,
                "config_backup": True,
                "webhook": True,
            },
        }

        if store:
            summary = store.summary()
            info["runtime"] = {
                "uptime_seconds": summary.get("uptime_s", 0),
                "topology_nodes": summary.get("nodes", 0),
                "topology_links": summary.get("links", 0),
                "policies_count": summary.get("policies", 0),
            }

        return info
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
