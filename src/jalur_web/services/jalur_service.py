"""服务层：连接 API 和现有业务逻辑。"""
from __future__ import annotations

import os
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

# 添加 src 到路径以导入现有模块（parents[2] = <repo>/src；旧写法多拼了一层 "src" 指向不存在的目录）
SRC_PATH = Path(__file__).resolve().parents[2]
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from jalur.lib.inventory import Inventory, Device
from jalur.sdn.store import ControllerStore
from jalur.sdn.events import EventBus


def _is_catalog_key(intent_key: str) -> bool:
    """intent_key 是否属于 sdn catalog 命名空间（而非 controller INTENTS）。"""
    from jalur.sdn.catalog import CATALOG
    return any(entry.key == intent_key for entry in CATALOG)


def _strip_catalog_prefix(intent_key: str) -> str:
    return intent_key.split(":", 1)[1] if intent_key.startswith("catalog:") else intent_key


# 意图风险粗判用的示例参数值（字段名 → 合理样例；缺省回落 "x"）
_SAMPLE_VALUES = {
    "interface": "GE0/0/1", "vlans": "10", "vlan": "10", "mode": "trunk",
    "state": "up", "asn": "65001", "remote_as": "65002", "peer": "10.0.0.1",
    "gateway": "10.0.0.1", "prefix": "24", "vni": "10001", "vrf": "",
    "acl": "3000", "src": "10.0.0.0", "dst": "10.0.1.0",
    "vlan_id": "10", "port": "1", "description": "sample",
}


class JalurService:
    """Jalur 服务层：封装业务逻辑供 API 调用。"""
    
    _instance: Optional["JalurService"] = None
    
    def __init__(self):
        self._store: Optional[ControllerStore] = None
        self._inventory: Optional[Inventory] = None
        self._initialized = False
        self._data_dir: Optional[str] = None
        # 拓扑同步互斥：check-then-set 有竞态（两个并发请求可能都通过检查），
        # 用锁把「检查+置位」做成原子操作
        self._sync_lock = threading.Lock()
        self._sync_in_progress = False
    
    @classmethod
    def get_instance(cls) -> "JalurService":
        """获取单例实例。"""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        """重置单例（测试隔离用：每个用例干净的 _initialized / store）。"""
        cls._instance = None
    
    def initialize(self, data_dir: str = "./data") -> None:
        """初始化服务。"""
        if self._initialized:
            return
        
        # 创建数据目录
        os.makedirs(data_dir, exist_ok=True)
        
        # 初始化清单（使用测试专用路径）
        inventory_path = os.path.join(data_dir, "inventory.json")
        self._inventory = Inventory(path=inventory_path)
        
        # 初始化事件总线
        bus = EventBus()
        
        # 配置备份系统（drift-check / compare_live 依赖；快照存 data_dir/backups/）
        # 注意：ConfigBackup.root = base_dir/backups，所以 base_dir 传 data_dir 本身
        from jalur.sdn.backup import ConfigBackup, DEFAULT_KEEP
        backups = ConfigBackup(data_dir, bus, keep=DEFAULT_KEEP)
        
        # 初始化控制器存储（挂上备份系统）
        self._store = ControllerStore(self._inventory, bus=bus, backups=backups)

        # 持久化接线：base_dir 供 nbapi 云端点落盘使用；启动时恢复上次保存的
        # 拓扑/运行档案/租户（首次启动无文件时 load 返回 False，不报错）
        self._data_dir = data_dir
        self._store.base_dir = data_dir
        self._store.load(data_dir)

        # 变更窗口管理器 + Webhook 管理器（system API 用）
        from jalur.sdn.change_window import ChangeWindowManager
        from jalur.sdn.webhook import WebhookManager
        self._change_window_manager = ChangeWindowManager()
        self._webhook_manager = WebhookManager(bus=bus)

        self._initialized = True

    def save_state(self) -> bool:
        """落盘控制器状态（拓扑/运行档案/策略/租户）。

        store.save 是原子写（mkstemp+replace），失败只记日志不抛异常——
        持久化是尽力而为，不能因为落盘失败把业务请求带崩。
        """
        if not self._initialized or not self._data_dir:
            return False
        try:
            return self._store.save(self._data_dir)
        except Exception:      # noqa: BLE001  落盘失败不影响内存态继续服务
            return False
    
    @property
    def store(self) -> ControllerStore:
        """获取控制器存储。"""
        if not self._initialized:
            raise RuntimeError("服务未初始化")
        return self._store
    
    @property
    def inventory(self) -> Inventory:
        """获取设备清单。"""
        if not self._initialized:
            raise RuntimeError("服务未初始化")
        return self._inventory
    
    @property
    def change_window_manager(self):
        """变更窗口管理器。"""
        if not self._initialized:
            raise RuntimeError("服务未初始化")
        return self._change_window_manager
    
    @property
    def webhook_manager(self):
        """Webhook 管理器。"""
        if not self._initialized:
            raise RuntimeError("服务未初始化")
        return self._webhook_manager
    
    # ========== 设备管理 ==========
    
    def list_devices(self, vendor: str = None, role: str = None) -> list[dict]:
        """列出设备（不做逐台 ping——N 台设备串行探测会拖垮请求；状态用 unknown，
        需要真实状态走 /devices/{host} 单台查询或巡检任务）。"""
        devices = self.inventory.devices

        # 过滤
        if vendor:
            devices = [d for d in devices if d.vendor == vendor]
        if role:
            devices = [d for d in devices if getattr(d, 'role', '') == role]

        return [
            {
                "host": d.host,
                "hostname": d.hostname or d.display_name,
                "vendor": d.vendor,
                "role": getattr(d, 'role', ''),
                "status": "unknown",
            }
            for d in devices
        ]

    def get_device(self, host: str) -> Optional[dict]:
        """获取单个设备（含一次轻量 SNMP 探测；失败回落 unknown，不猜 offline）。"""
        device = next((d for d in self.inventory.devices if d.host == host), None)
        if not device:
            return None

        status = "unknown"
        health_data = None
        try:
            from jalur.lib.health import collect
            # Device 模型暂无 snmp 字段；空 community 会被设备丢弃，默认 public（与 nbapi /health/snmp 一致）
            health_data = collect(device, community="public", timeout=2.0)
            if health_data.get("ok"):
                status = "online"
        except Exception:
            pass

        result = {
            "host": device.host,
            "hostname": device.hostname or device.display_name,
            "vendor": device.vendor,
            "role": getattr(device, 'role', ''),
            "status": status,
        }
        # SNMP 健康数据（探测成功时附带，供详情页展示）
        # ok 字段必须带上：前端 showDeviceDetail 靠 device.health.ok 判断是否渲染指标
        if health_data and health_data.get("ok"):
            result["health"] = {
                "ok": True,
                "cpu_util": health_data.get("cpu_util"),
                "mem_util": health_data.get("mem_util"),
                "uptime_hours": health_data.get("uptime_hours"),
            }
        return result

    def add_device(self, device_data: dict) -> dict:
        """添加设备。"""
        host = device_data.get("host")
        vendor = device_data.get("vendor")
        
        if not host or not vendor:
            raise ValueError("缺少必需字段：host 或 vendor")
        
        # 创建设备对象
        device = Device(
            host=host,
            vendor=vendor,
            username=device_data.get("username", ""),
            password=device_data.get("password", ""),
            hostname=device_data.get("hostname", ""),
            role=device_data.get("role", ""),
        )
        
        # 添加到清单
        self.inventory.add(device)

        result = {
            "host": device.host,
            "hostname": device.hostname,
            "vendor": device.vendor,
            "role": device.role,
            "status": "unknown",
        }
        # 凭据保护降级要如实告知（非 Windows / DPAPI 失败时密码是明文落盘）
        if self.inventory.protect_warning:
            result["warning"] = self.inventory.protect_warning
        return result

    def delete_device(self, host: str) -> bool:
        """删除设备（按 host 查找索引后删除；不存在返回 False）。"""
        for i, d in enumerate(self.inventory.devices):
            if d.host == host:
                self.inventory.remove(i)
                return True
        return False

    def get_device_stats(self) -> dict:
        """获取设备统计（状态未探测时 online/offline 均为 0，不猜数）。"""
        devices = self.inventory.devices

        stats = {
            "total": len(devices),
            "online": 0,
            "offline": 0,
            "by_vendor": {},
        }

        for device in devices:
            vendor = device.vendor
            stats["by_vendor"][vendor] = stats["by_vendor"].get(vendor, 0) + 1

        return stats
    
    # ========== 拓扑 ==========
    
    def get_topology(self) -> dict:
        """获取拓扑。"""
        graph = self.store.graph
        
        nodes = []
        for name, node in graph.nodes.items():
            nodes.append({
                "id": name,
                "label": node.name,
                "type": getattr(node, 'kind', 'switch'),
                "vendor": getattr(node, 'vendor', ''),
                "status": "online",
            })
        
        edges = []
        for edge in graph.edges:
            edges.append({
                "source": edge.a,
                "target": edge.b,
                "interface": edge.a_port,
                "status": "up",
            })
        
        return {
            "nodes": nodes,
            "edges": edges,
        }
    
    def sync_topology(self) -> dict:
        """同步拓扑（触发发现）。已有同步在跑时直接返回该任务，不重复起线程。"""
        from ..api.v2.tasks import create_task, complete_task, fail_task

        # 锁内完成「检查 + 置位」，消除 check-then-set 竞态
        with self._sync_lock:
            if self._sync_in_progress:
                return {
                    "task_id": None,
                    "message": "已有拓扑同步在进行中，请等待完成",
                }
            self._sync_in_progress = True

        task_id = f"sync-{int(time.time() * 1000)}-{uuid.uuid4().hex[:6]}"
        
        # 创建任务记录
        create_task(task_id, "topology_sync", "拓扑发现与同步")
        
        # 在后台线程中执行拓扑发现
        def _discover():
            try:
                from jalur.lib.discovery import discover_from_seeds
                
                devices = self.inventory.devices
                if not devices:
                    complete_task(task_id, result={"message": "没有设备可发现"})
                    return
                
                # 执行发现（depth=1 表示只查一跳邻居）
                result = discover_from_seeds(
                    devices=devices,
                    inventory=self.inventory,
                    depth=1,
                    timeout=15.0,
                    probe=True,
                    workers=10
                )
                
                # 更新拓扑图（走 store.apply_topology：内部做 Topology→NetworkGraph 转换 + 幂等合并）
                if result.get("topology"):
                    self.store.apply_topology(result["topology"])
                    self.save_state()   # 拓扑变了就落盘，重启后不丢

                complete_task(task_id, result={
                    "assets_found": len(result.get("assets", {})),
                    "nodes": len(self.store.graph.nodes),
                    "edges": len(self.store.graph.edges),
                })
                    
            except Exception as e:
                fail_task(task_id, error=str(e))
            finally:
                self._sync_in_progress = False
        
        # 启动后台线程
        thread = threading.Thread(target=_discover, daemon=True)
        thread.start()
        
        return {
            "task_id": task_id,
            "message": "拓扑同步已启动（后台执行）",
        }
    
    def get_topology_stats(self) -> dict:
        """获取拓扑统计。"""
        graph = self.store.graph
        
        stats = {
            "nodes": len(graph.nodes),
            "edges": len(graph.edges),
            "by_type": {},
        }
        
        for name, node in graph.nodes.items():
            node_type = getattr(node, 'kind', 'switch')
            stats["by_type"][node_type] = stats["by_type"].get(node_type, 0) + 1
        
        return stats
    
    # ========== 意图 ==========
    
    def list_intents(self) -> list[dict]:
        """列出可用意图（catalog + controller 两套命名空间）。

        params 保留完整结构（name/label/required/default），供前端动态建表单。
        deployable 标记是否走 lifecycle 下发通道（controller INTENTS 支持，catalog 仅预演）。
        risk 按「示例参数渲染出的命令」粗判（与 policy.compile 的 is_high_risk 同口径）——
        不硬编码 low：tenant_vlan_bind(cisco) 这类含 no shutdown 的意图要标 high。
        """
        from jalur.sdn.catalog import describe
        from jalur.lib.controller.intents import INTENTS as CONTROLLER_INTENTS

        catalog = describe()
        result = []

        # controller 命名空间（支持完整 plan→deploy 生命周期）
        for key, item in CONTROLLER_INTENTS.items():
            spec = item["spec"]
            result.append({
                "key": key,
                "name": spec.title,
                "description": spec.desc,
                "risk": self._estimate_intent_risk(key, spec),
                "params": [{"name": f.name, "label": f.label,
                            "required": f.required, "default": f.default or ""}
                           for f in spec.fields],
                "deployable": True,
                "namespace": "controller",
            })

        # sdn catalog 命名空间（仅预演，不走 lifecycle）
        for entry in catalog:
            key = entry.get("key", "")
            if key in CONTROLLER_INTENTS:
                continue  # 避免重复（如果两套有同名）
            result.append({
                "key": f"catalog:{key}",
                "name": entry.get("title", ""),
                "description": entry.get("desc", ""),
                "risk": entry.get("risk", "low"),
                "params": entry.get("params", []),
                "deployable": False,
                "namespace": "catalog",
            })

        return result

    @staticmethod
    def _estimate_intent_risk(intent_key: str, spec) -> str:
        """用示例参数渲染命令并粗判风险；渲染失败（缺必填等）回落 low。

        多厂商取「最坏情况」：任一厂商渲染出高风险命令即标 high
        （tenant_vlan_bind 在 cisco 下有 no shutdown，huawei 没有——
        列表页只能给一个 risk，按最保守的来）。
        """
        from jalur.lib.controller.intents import INTENTS, render_intent
        from jalur.sdn.model import is_high_risk

        sample = {f.name: (f.default or _SAMPLE_VALUES.get(f.name, "x"))
                  for f in spec.fields}
        vendors = list(INTENTS.get(intent_key, {}).get("render", {}).keys()) or ["huawei"]
        for vendor in vendors:
            try:
                commands = render_intent(intent_key, sample, vendor)
            except Exception:
                continue
            if any(is_high_risk(c) for c in commands):
                return "high"
        return "low"
    
    def plan_intent(self, intent_key: str, params: dict, device_hosts: list[str] = None) -> dict:
        """预演意图。

        两套意图命名空间：controller INTENTS（vlan_deploy 等，走 dry_run 渲染）
        与 sdn catalog（vlan_add 等，走 catalog.build_commands）。这里统一处理。
        """
        from jalur.lib.controller import deploy
        from jalur.sdn.catalog import build_commands

        # 获取设备
        devices = self.inventory.devices
        if device_hosts:
            devices = [d for d in devices if d.host in device_hosts]

        if intent_key.startswith("catalog:") or _is_catalog_key(intent_key):
            # catalog 命名空间：逐台设备编译命令（不连设备）
            plan_entries, skipped = [], []
            for dev in devices:
                try:
                    built = build_commands(_strip_catalog_prefix(intent_key), params, dev.vendor)
                except ValueError as exc:
                    skipped.append(f"{dev.display_name}: {exc}")
                    continue
                plan_entries.append({"device": dev.display_name, "host": dev.host,
                                     "vendor": dev.vendor, "commands": list(built["commands"])})
            return {"intent_key": intent_key, "plan": plan_entries, "skipped": skipped}

        # controller 命名空间：dry_run
        plan = deploy.dry_run(intent_key, params, devices)
        return {
            "intent_key": intent_key,
            "plan": plan["plan"],
            "skipped": plan["skipped"],
        }
    
    def deploy_intent(self, run_ids: list[str]) -> dict:
        """下发意图：走 nbapi 的异步任务通道（与 GUI REST / 外部脚本同一条路）。"""
        from jalur.sdn import nbapi

        status, body = nbapi.dispatch(
            self.store, "POST", "/api/v2/intents/deploy",
            {"run_ids": list(run_ids)}, headers={})
        if status != 202:
            raise RuntimeError(body.get("message") or f"下发请求被拒绝（HTTP {status}）")
        return {"task_id": body["task_id"], "message": body["message"]}

    def create_plan(self, intent_key: str, params: dict, device_hosts: list[str] = None) -> dict:
        """创建意图运行计划（走 nbapi，生成真实 PolicyRun 可供下发）。

        与 plan_intent（轻量预览、不建 run）不同：这里会调 lifecycle.create
        把意图编译成每台设备的 PolicyRun，返回带 id 的运行记录，供后续 deploy。
        """
        from jalur.sdn import nbapi

        body = {"intent_key": intent_key, "params": params or {}}
        if device_hosts:
            body["device_hosts"] = list(device_hosts)

        status, result = nbapi.dispatch(
            self.store, "POST", "/api/v2/intents/plan", body, headers={})
        if status != 200:
            raise RuntimeError(result.get("message") or f"计划创建失败（HTTP {status}）")
        self.save_state()   # lifecycle.create 产生了新运行档案，落盘保留
        return result

    def list_runs(self, limit: int = 50) -> list[dict]:
        """列出运行历史（lifecycle 最近档案，新在上）。"""
        runs = self.store.lifecycle.recent(limit)
        return [run.to_dict() for run in runs]

    def get_run(self, run_id: str) -> Optional[dict]:
        """获取单个运行详情。"""
        run = self.store.lifecycle.get(str(run_id))
        return run.to_dict() if run else None

    # ========== 备份与漂移检测 ==========

    def backup_device(self, host: str) -> dict:
        """对单台设备做配置快照（读现网配置 → 落盘 backups/）。"""
        device = next((d for d in self.inventory.devices if d.host == host), None)
        if not device:
            raise ValueError(f"设备 {host} 不存在")
        return self.store.backup_device(device)

    def drift_check(self, host: str = "", timeout: float = 20.0) -> dict:
        """漂移检测：读现网配置 vs 最新快照，返回 unified diff。

        :param host: 指定设备；留空则逐台检测（无快照的设备标记 skipped）。
        """
        devices = self.inventory.devices
        if host:
            devices = [d for d in devices if d.host == host]
            if not devices:
                raise ValueError(f"设备 {host} 不存在")

        results, skipped = [], []
        for dev in devices:
            # 没有快照的设备先跳过（提示用户先做备份）
            latest = self.store.backups.latest(dev.display_name) if self.store.backups else None
            if latest is None:
                skipped.append(f"{dev.display_name}: 尚无配置快照，请先执行备份")
                continue
            try:
                result = self.store.compare_live(dev, timeout=timeout)
                results.append(result)
            except Exception as exc:      # noqa: BLE001  单台失败不影响其他
                skipped.append(f"{dev.display_name}: {exc}")

        has_changes = any(r.get("has_changes") or r.get("diff") for r in results)
        return {
            "checked": len(results),
            "skipped": skipped,
            "results": results,
            "has_changes": has_changes,
        }


def get_service() -> "JalurService":
    """路由层取服务的唯一入口（每次请求现取，避免模块级导入钉死旧实例）。"""
    return JalurService.get_instance()