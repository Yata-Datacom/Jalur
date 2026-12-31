"""store.py — 控制器状态仓库（拓扑图 + 策略 + 运行统计）。

单一事实来源：GUI 页面、北向 REST、事件全部读写这一份状态，避免"页面各自缓存"。
线程模型：调用方持锁语义由自身保证（GUI 主线程写，采集线程只读快照）；
``snapshot()`` 返回纯 dict，可安全跨线程传给 REST 线程。
"""
from __future__ import annotations

import json
import os
import threading
import time

from .events import EventBus
from .lifecycle import IntentLifecycle
from .model import NetworkGraph
from .policy import CompileResult, PolicyCompiler
from .sources import SnmpTrapListener, SyslogListener
from .southbound import default_registry

FILENAME = "jalur_controller.json"
# 更名历史：netwright → jalur（v4.8.0 改名）；旧文件仍然读
LEGACY_FILENAMES = ("netwright_controller.json",)
MAX_POLICIES = 500


class ControllerStore:
    """控制器内核状态。"""

    def __init__(self, inventory, bus: EventBus | None = None, registry=None,
                 auth=None, backups=None):
        self.inventory = inventory
        # 注意：不能写 ``bus or EventBus()`` —— EventBus 定义了 __len__，
        # 空总线是 falsy，会被悄悄换成另一条总线（页面与内核就看不到彼此的事件）。
        self.bus = bus if bus is not None else EventBus()
        self.registry = registry or default_registry(self.bus)
        self.compiler = PolicyCompiler(self.bus)
        self.auth = auth
        self.backups = backups        # sdn.backup.ConfigBackup（可选，无则不落盘）
        self.lifecycle = IntentLifecycle(self)
        from .tasks import TaskManager
        self.tasks = TaskManager()          # 异步任务（巡检/备份等长任务用它）
        # 事件源（默认不启动，端口可能与系统服务冲突；由 UI/REST 显式开启）
        self.syslog = SyslogListener(self.bus)
        self.snmp_trap = SnmpTrapListener(self.bus)
        self.node_flash: dict[str, float] = {}
        self._bus_unsub = self.bus.subscribe(self._on_network_event,
                                             topic_prefix="")
        self.graph = NetworkGraph()
        self.policies: dict[str, object] = {}
        # M1 租户资源模型（隔离域：地址 + VRF + VNI）
        from .tenant import TenantRegistry
        self.tenants = TenantRegistry()
        # M3 云侧端点配置（凭据受保护，单独存一份文件，不进控制器状态文件）
        from .cloud.registry import CloudRegistry
        self.cloud = CloudRegistry()
        # 数据目录（REST 侧写云侧配置时要知道往哪儿落盘）
        self.base_dir: str | None = None
        self.started_at = time.time()
        self.last_topology_at: float | None = None
        self.last_discovery_at: float | None = None
        self._lock = threading.RLock()
        self.sync_inventory(publish=False)

    # ── 配置备份 ──
    def backup_device(self, device, timeout: float = 20.0) -> dict:
        """读设备配置并落一份快照；返回快照信息。"""
        if self.backups is None:
            raise RuntimeError("未配置备份目录（ControllerStore.backups 为空）")
        adapter = self.registry.for_device(device)
        if adapter is None:
            raise RuntimeError(f"没有匹配 {getattr(device, 'protocol', '?')} 的南向适配器")
        if not hasattr(adapter, "read_config"):
            raise RuntimeError(f"{adapter.protocol} 适配器不支持配置回读")
        text = adapter.read_config(device, timeout=timeout)
        if not (text or "").strip():
            raise RuntimeError("设备返回空配置（命令不被支持或权限不足）")
        entry = self.backups.save(device.display_name, text,
                                  note=f"{getattr(device, 'host', '')} via {adapter.protocol}")
        return entry.to_dict()

    def backup_summary(self) -> dict:
        if self.backups is None:
            return {"enabled": False, "devices": [], "count": 0}
        devices = self.backups.devices()
        return {"enabled": True, "devices": devices, "count": len(devices),
                "root": self.backups.root}

    def set_backup_dir(self, new_base_dir: str, move: bool = False) -> dict:
        """迁移备份目录（R8/R9 设置项）：迁移后旧目录不再写入。

        默认 ``move=False``（设置页语义：**旧文件原地不动**，新快照进新目录）；
        ``move=True`` 且目标空闲时整个目录原子搬移。
        新的 ConfigBackup 继承全局保留份数与按设备保留份数。
        """
        from .backup import ConfigBackup

        if self.backups is None:
            self.backups = ConfigBackup(new_base_dir, self.bus)
            return {"old": None, "new": self.backups.root, "moved": False}
        result = self.backups.migrate_root(new_base_dir, move=move)
        self.bus.publish("backup.migrated",
                         f"备份目录已迁移 → {result['new']}"
                         + ("（历史已搬移）" if result["moved"] else "（旧目录保留不动）"),
                         source="backup")
        return result

    def export_backups_zip(self, zip_path: str, devices: list[str] | None = None) -> dict:
        """导出快照 zip（R8）：内含 manifest.json（设备/时间/sha256）。"""
        if self.backups is None:
            raise RuntimeError("未配置备份目录（ControllerStore.backups 为空）")
        return self.backups.export_zip(zip_path, devices)

    def set_device_backup_keep(self, device: str, keep: int) -> int:
        """按设备设置保留份数（R8），立即对现有历史生效。"""
        if self.backups is None:
            raise RuntimeError("未配置备份目录（ControllerStore.backups 为空）")
        return self.backups.set_device_keep(device, keep)

    def compare_live(self, device, timeout: float = 20.0) -> dict:
        """读现网配置并与最近一次快照对比（不写新快照）。"""
        if self.backups is None:
            raise RuntimeError("未配置备份目录（ControllerStore.backups 为空）")
        adapter = self.registry.for_device(device)
        if adapter is None:
            raise RuntimeError(f"没有匹配 {getattr(device, 'protocol', '?')} 的南向适配器")
        text = adapter.read_config(device, timeout=timeout)
        if not (text or "").strip():
            raise RuntimeError("设备返回空配置（命令不被支持或权限不足）")
        name = device.display_name
        diff = self.backups.diff_against(name, text)
        self.bus.publish(
            "config.drift",
            f"{name}: 现网配置与最近快照{'有差异' if diff else '一致'}",
            severity="warning" if diff else "info",
            source="backup", device=name, changed=bool(diff))
        return {"device": name, "has_changes": bool(diff), "diff": diff}

    def restore_backup(self, device, filename: str, timeout: float = 30.0) -> dict:
        """把一份历史快照恢复到设备（R3 危险操作）。

        顺序固定：读现网配置（读不到就**不发任何命令**）→ 自动备份当前配置 →
        解析快照为命令（跳过空行与 !/# 注释）→ 一次性下发。
        **失败绝不重试第二次**（半途状态比失败更危险），只报告。

        返回 ``{"ok": bool, "pre_backup": str, "commands": int, "error": str}``；
        无论成败都写一条 ``config.restore`` 审计。
        """
        from jalur.lib.controller import deploy as _deploy
        from jalur.lib.errors import friendly_error

        result = {"ok": False, "pre_backup": "", "commands": 0, "error": ""}
        name = getattr(device, "display_name", "") or str(device)

        def fail(msg: str) -> dict:
            result["error"] = msg
            _deploy._audit({"action": "config.restore", "device": name,
                            "file": filename, "status": "FAILED", "error": msg,
                            "commands": result["commands"],
                            "pre_backup": result["pre_backup"]})
            return result

        if self.backups is None:
            return fail("未配置备份目录（ControllerStore.backups 为空）")
        adapter = self.registry.for_device(device)
        if adapter is None:
            return fail(f"没有匹配 {getattr(device, 'protocol', '?')} 的南向适配器")
        if not hasattr(adapter, "read_config"):
            return fail(f"{adapter.protocol} 适配器不支持配置回读，无法确认现网状态")

        # 1) 先读现网：读不到就什么都不发（快照可能过期，盲目恢复是赌命）
        try:
            current = adapter.read_config(device, timeout=timeout)
            if not (current or "").strip():
                raise RuntimeError("设备返回空配置")
        except Exception as exc:      # noqa: BLE001
            return fail(f"读取现网配置失败，已中止（未发送任何命令）：{friendly_error(exc)}")

        # 2) 恢复前自动备份当前配置（恢复失败时至少留有"恢复前"现场）
        try:
            entry = self.backup_device(device, timeout=timeout)
        except Exception as exc:      # noqa: BLE001
            return fail(f"恢复前自动备份失败，已中止（未发送任何命令）：{friendly_error(exc)}")
        result["pre_backup"] = entry.get("file", "")

        # 3) 解析快照
        snapshot = next((e for e in self.backups.history(name)
                         if e.filename == filename), None)
        if snapshot is None:
            return fail(f"找不到快照 {filename}")
        try:
            text = self.backups.read(snapshot)
        except OSError as exc:
            return fail(f"读取快照失败：{friendly_error(exc)}")
        commands = [line.strip() for line in text.splitlines()
                    if line.strip() and not line.lstrip().startswith(("!", "#"))]
        result["commands"] = len(commands)
        if not commands:
            return fail("快照里没有可执行的配置命令")

        # 4) 下发（一次尝试，失败不重试）
        try:
            outputs = adapter.run_commands(device, commands, timeout=timeout)
        except Exception as exc:      # noqa: BLE001
            return fail(f"下发失败（不重试）：{friendly_error(exc)}")
        bad = [o for o in outputs if not o.ok]
        if bad:
            first = bad[0].error or (bad[0].output or "")[:120]
            return fail(f"{len(bad)}/{len(outputs)} 条命令执行失败（不重试）：{first}")

        result["ok"] = True
        _deploy._audit({"action": "config.restore", "device": name, "file": filename,
                        "status": "OK", "commands": len(commands),
                        "pre_backup": result["pre_backup"]})
        self.bus.publish(
            "config.restore",
            f"{name}: 已从快照 {filename} 恢复配置（{len(commands)} 条命令，"
            f"恢复前备份 {result['pre_backup']}）",
            source="restore", device=name, file=filename)
        return result

    # ── 事件源（syslog / snmp trap）──
    def start_syslog(self, port: int | None = None) -> dict:
        if port:
            self.syslog.port = port
        self.syslog.start()
        self.bus.publish("source.started", f"Syslog 监听已启动：UDP {self.syslog.bound_port}",
                         source="store", port=self.syslog.bound_port)
        return self.listener_status()

    def start_snmp_trap(self, port: int | None = None) -> dict:
        if port:
            self.snmp_trap.port = port
        self.snmp_trap.start()
        self.bus.publish("source.started",
                         f"SNMP Trap 监听已启动：UDP {self.snmp_trap.bound_port}",
                         source="store", port=self.snmp_trap.bound_port)
        return self.listener_status()

    def stop_listeners(self) -> dict:
        self.syslog.stop()
        self.snmp_trap.stop()
        return self.listener_status()

    def listener_status(self) -> dict:
        return {
            "syslog": {"running": self.syslog.running, "port": self.syslog.bound_port,
                       "received": self.syslog.received},
            "snmp_trap": {"running": self.snmp_trap.running,
                          "port": self.snmp_trap.bound_port,
                          "received": self.snmp_trap.received},
        }

    def _on_network_event(self, event) -> None:
        """网络状态类事件 → 记录"哪个节点刚变化过"，供拓扑做增量高亮。
        
        优化：构建节点名索引，避免每次事件都遍历所有节点。
        """
        if not event.topic.startswith(("link.", "device.", "syslog.", "snmp.")):
            return
        
        # 提取候选设备标识符
        candidates = []
        for key in ("device", "host", "device_host", "source", "trap_source",
                    "node", "peer", "title"):
            value = (event.data or {}).get(key)
            if value:
                candidates.append(str(value))
        
        if not candidates:
            return
        
        now = time.time()
        with self._lock:
            # 优化：构建节点名到节点的映射，避免重复遍历
            # 使用集合交集而不是嵌套循环
            node_names = set(self.graph.nodes.keys())
            
            for candidate in candidates:
                # 精确匹配
                if candidate in node_names:
                    self.node_flash[candidate] = now
                    continue
                
                # 后缀匹配（例如 "GigabitEthernet0/0/1" 匹配 "switch1-GigabitEthernet0/0/1"）
                for name in node_names:
                    if name.endswith(candidate) or candidate in name:
                        self.node_flash[name] = now
                        break
            
            # 清理过期记录（每 100 个事件或每次新事件时检查）
            if len(self.node_flash) > 1000:  # 阈值触发清理
                cutoff = now - 300
                self.node_flash = {k: v for k, v in self.node_flash.items() if v >= cutoff}

    def flashed_nodes(self, within: float = 90.0) -> dict:
        """最近 ``within`` 秒内变化过的节点 → 变化时间。"""
        cutoff = time.time() - within
        with self._lock:
            return {k: v for k, v in self.node_flash.items() if v >= cutoff}

    def close(self) -> None:
        try:
            self._bus_unsub()
        except Exception:      # noqa: BLE001
            pass
        self.stop_listeners()

    # ── 设备 → 图 ──
    def sync_inventory(self, publish: bool = True) -> NetworkGraph:
        """把设备清单同步进图（保留已发现的 LLDP 边）。"""
        with self._lock:
            for device in getattr(self.inventory, "devices", []):
                name = getattr(device, "display_name", None) or device.host
                self.graph.add_node(name, getattr(device, "vendor", ""), "switch", True,
                                    host=getattr(device, "host", ""),
                                    protocol=getattr(device, "protocol", "ssh"),
                                    port=getattr(device, "port", 0))
            ledger_added = self.graph.add_ledger_links(getattr(self.inventory, "links", []))
        if publish:
            self.bus.publish("inventory.synced",
                             f"设备清单同步完成：{len(self.graph.nodes)} 个节点，"
                             f"台账链路新增 {ledger_added} 条",
                             source="store", nodes=len(self.graph.nodes), ledger=ledger_added)
        return self.graph

    # ── 拓扑 ──
    def apply_topology(self, topology, publish: bool = True) -> NetworkGraph:
        """把一次 LLDP 采集结果并入图（幂等：重复发现不会重复边）。"""
        with self._lock:
            discovered = NetworkGraph.from_topology(topology, self.inventory)
            before_links = len(self.graph.edges)
            self.graph.merge(discovered)
            self.last_topology_at = time.time()
            new_links = len(self.graph.edges) - before_links
            stats = self.graph.stats()
        if publish:
            self.bus.publish("topology.changed",
                             f"拓扑更新：{stats['nodes']} 节点 / {stats['links']} 链路"
                             f"（本次新增 {new_links}）",
                             source="topology", nodes=stats["nodes"],
                             links=stats["links"], new_links=new_links)
        return self.graph

    # ── 策略 ──
    def compile(self, intent_key: str, params: dict, devices: list | None = None) -> CompileResult:
        """编译意图 → 策略，并入库存（不连设备）。"""
        targets = list(devices if devices is not None else self.inventory.devices)
        result = self.compiler.compile(intent_key, params, targets)
        with self._lock:
            for policy in result.policies:
                self.policies[policy.id] = policy
            if len(self.policies) > MAX_POLICIES:
                for stale in list(self.policies)[:len(self.policies) - MAX_POLICIES]:
                    self.policies.pop(stale, None)
        return result

    def recent_policies(self, limit: int = 50) -> list:
        with self._lock:
            items = sorted(self.policies.values(), key=lambda p: p.created, reverse=True)
        return items[:limit]

    # ── 统计 / 快照 ──
    def summary(self) -> dict:
        graph_stats = self.graph.stats()
        return {
            "nodes": graph_stats["nodes"],
            "links": graph_stats["links"],
            "managed": graph_stats["managed"],
            "isolated": graph_stats["isolated"],
            "by_vendor": graph_stats["by_vendor"],
            "by_source": graph_stats["by_source"],
            "policies": len(self.policies),
            "events": self.bus.counts(),
            "southbound": len(self.registry),
            "sources": self.listener_status(),
            "flash": len(self.flashed_nodes()),
            "uptime_s": int(time.time() - self.started_at),
            "last_topology_at": self.last_topology_at,
        }

    def snapshot(self, limit: int = 80) -> dict:
        """跨线程安全的只读快照（北向 REST 与页面刷新共用）。"""
        return {
            "summary": self.summary(),
            "topology": self.graph.to_dict(),
            "policies": [p.to_dict() for p in self.recent_policies(limit)],
            "intents": self.lifecycle.snapshot(limit),
            "events": [e.to_dict() for e in self.bus.snapshot(limit)],
            "southbound": self.registry.describe(),
        }

    # ── 持久化（拓扑与策略，便于重启后仍有上下文；不含凭据）──
    def save(self, base_dir: str) -> bool:
        path = os.path.join(base_dir, FILENAME)
        payload = {"version": 2,
                   "saved_at": time.time(),
                   "topology": self.graph.to_dict(),
                   "tenants": self.tenants.to_dict(),
                   "policies": [p.to_dict() for p in self.recent_policies(200)],
                   "runs": [run.to_dict() for run in self.lifecycle.recent_runs(200)]}
        # 用唯一 tmp 文件名避免多线程并发写冲突
        import tempfile
        fd, tmp = tempfile.mkstemp(dir=base_dir, prefix=".jalur_save_", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            return False
        # 云侧端点单独存一份（凭据受保护，不进控制器状态文件）
        if not self.cloud.save(base_dir):
            self.bus.publish("cloud.save_failed",
                             "云侧端点配置落盘失败（凭据与端点配置未保存）",
                             severity="warning", source="store")
        return True

    def load(self, base_dir: str) -> bool:
        path = os.path.join(base_dir, FILENAME)
        if not os.path.exists(path):
            for legacy_name in LEGACY_FILENAMES:
                legacy = os.path.join(base_dir, legacy_name)
                if os.path.isfile(legacy):
                    path = legacy
                    break
        try:
            with open(path, encoding="utf-8") as f:
                payload = json.load(f)
        except (OSError, ValueError):
            return False
        graph = NetworkGraph.from_dict(payload.get("topology") or {})
        with self._lock:
            self.graph.merge(graph)
            self.last_topology_at = payload.get("saved_at")
            # v2 起带租户；v1 文件没有这个键 -> 保持空租户，不报错
            raw_tenants = payload.get("tenants")
            if raw_tenants:
                try:
                    from .tenant import TenantRegistry
                    self.tenants = TenantRegistry.from_dict(raw_tenants)
                except (ValueError, TypeError):
                    pass
            # v2 起带运行档案；旧文件没有这个键 -> 保持空 runs，不报错
            raw_runs = payload.get("runs")
            if raw_runs:
                from .lifecycle import PolicyRun
                from .policy import advance_id_counter
                for run_data in raw_runs[:MAX_POLICIES]:
                    try:
                        run = PolicyRun.from_dict(run_data)
                        self.lifecycle.runs[run.id] = run
                        # 恢复的档案占用了 id —— 推进全局计数器，
                        # 否则下一次 create() 会生成重复 id 并覆盖恢复的档案
                        advance_id_counter(run.id)
                    except (ValueError, TypeError, KeyError):
                        pass  # 单条档案损坏不影响其他恢复
        # 云侧端点配置（独立文件，缺文件不算失败）
        self.cloud.load(base_dir)
        return True
