"""任务管理 API。

两套任务源并存：
  * _tasks（本模块内存表）：sync_topology 等 web 侧自建任务；
  * store.tasks（sdn.TaskManager）：nbapi 意图下发等控制器任务。
查询端点先查 _tasks，未命中再回退 store.tasks——前端轮询任一套都能拿到。
"""
import threading

from fastapi import APIRouter, HTTPException

from ...services.jalur_service import get_service

router = APIRouter()

# 简单的任务存储（生产环境应使用 Redis 或数据库）
_tasks: dict[str, dict] = {}
_lock = threading.Lock()  # 保护 _tasks 的并发读写（后台线程写状态，API 线程读）


def _normalize_manager_task(record: dict) -> dict:
    """TaskManager 记录 → web API 任务形状（state 语义对齐：done→completed）。"""
    state = record.get("state", "pending")
    if state == "done":
        state = "completed"
    return {
        "id": record.get("id", ""),
        "type": record.get("name", ""),
        "description": record.get("name", ""),
        "state": state,
        "created_at": record.get("started") or record.get("finished") or 0,
        "started_at": record.get("started"),
        "finished_at": record.get("finished"),
        "result": record.get("result"),
        "error": record.get("error") or None,
    }


@router.get("/tasks/{task_id}")
async def get_task(task_id: str):
    """查询任务状态（_tasks 优先，回退 store.tasks）。"""
    with _lock:
        task = _tasks.get(task_id)

    if not task:
        # 回退：nbapi/控制器侧的 TaskManager
        try:
            store = get_service().store
            record = store.tasks.get(task_id) if store else None
        except RuntimeError:
            record = None
        if record:
            task = _normalize_manager_task(record)

    if not task:
        raise HTTPException(status_code=404, detail=f"任务 {task_id} 不存在或已过期")

    return {
        "ok": True,
        "task": task
    }


@router.get("/tasks")
async def list_tasks(limit: int = 50):
    """列出最近的任务（两套源合并，新在前）。"""
    with _lock:
        tasks = list(_tasks.values())[-limit:]

    # 合并 store.tasks（按 started/finished 排序取最近）
    try:
        store = get_service().store
        if store:
            for record in store.tasks.list(limit=limit):
                tasks.append(_normalize_manager_task(record))
    except RuntimeError:
        pass

    tasks.sort(key=lambda t: t.get("created_at") or 0, reverse=True)
    tasks = tasks[:limit]

    return {
        "ok": True,
        "count": len(tasks),
        "tasks": tasks
    }


def create_task(task_id: str, task_type: str, description: str):
    """创建任务记录（供其他模块调用）。"""
    import time

    with _lock:
        _tasks[task_id] = {
            "id": task_id,
            "type": task_type,
            "description": description,
            "state": "running",
            "created_at": time.time(),
            "started_at": time.time(),
            "finished_at": None,
            "result": None,
            "error": None,
        }

        # 只保留最近 100 个任务
        if len(_tasks) > 100:
            oldest = min(_tasks.keys(), key=lambda k: _tasks[k]["created_at"])
            del _tasks[oldest]


def update_task(task_id: str, state: str, result=None, error=None):
    """更新任务状态（供其他模块调用）。"""
    import time

    with _lock:
        task = _tasks.get(task_id)
        if not task:
            return

        task["state"] = state
        task["finished_at"] = time.time()

        if result:
            task["result"] = result
        if error:
            task["error"] = error


def complete_task(task_id: str, result=None):
    """标记任务完成。"""
    update_task(task_id, "completed", result=result)


def fail_task(task_id: str, error: str):
    """标记任务失败。"""
    update_task(task_id, "failed", error=error)