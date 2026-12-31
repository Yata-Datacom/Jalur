"""drift.py — 配置漂移检测（Configuration Drift Detection）。

功能：定期回读设备配置，与基线/上次快照对比，发现未授权的变更。

使用场景：
  * 安全审计：谁改了配置？
  * 故障排查：配置什么时候变的？
  * 合规检查：现网是否符合预期？

实现思路：
  1. 从备份系统读取最新快照作为基线
  2. SSH 回读当前配置
  3. 用 difflib 对比差异
  4. 记录漂移事件到 EventBus
"""
from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class DriftEvent:
    """配置漂移事件。"""
    device: str
    timestamp: str
    baseline_file: str
    current_config: str
    diff_lines: list[str] = field(default_factory=list)
    has_drift: bool = False
    
    def to_dict(self) -> dict:
        return {
            "device": self.device,
            "timestamp": self.timestamp,
            "baseline_file": self.baseline_file,
            "has_drift": self.has_drift,
            "diff_summary": f"{len(self.diff_lines)} 行差异",
            "diff_preview": self.diff_lines[:10],  # 前 10 行
        }


def detect_drift(device, backup_system, ssh_client=None) -> DriftEvent:
    """检测单个设备的配置漂移。
    
    :param device: Device 对象
    :param backup_system: ConfigBackup 实例
    :param ssh_client: SSH 客户端（可选，不传则只对比备份）
    :return: DriftEvent
    """
    from ..lib import ssh_client as ssh_mod
    
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    # 获取最新备份作为基线
    latest = backup_system.latest(device.host)
    if latest is None:
        return DriftEvent(
            device=device.display_name,
            timestamp=timestamp,
            baseline_file="",
            current_config="",
            diff_lines=["无基线配置，跳过检测"],
            has_drift=False
        )
    
    baseline_content = backup_system.read(latest)
    
    # 如果提供了 SSH 客户端，回读当前配置
    if ssh_client is None:
        ssh_client = ssh_mod
    
    try:
        # 根据厂商选择合适的命令
        if device.vendor in ("huawei", "h3c"):
            cmd = "display current-configuration"
        elif device.vendor == "cisco":
            cmd = "show running-config"
        else:
            cmd = "show configuration"  # 通用 fallback
        
        outputs = []
        for _title, _cmd, output, _err in ssh_client.run_commands(device, [cmd], timeout=30.0):
            outputs.append(output)
        
        current_content = "\n".join(outputs)
        
    except Exception as e:
        return DriftEvent(
            device=device.display_name,
            timestamp=timestamp,
            baseline_file=latest.filename,
            current_config="",
            diff_lines=[f"回读失败：{str(e)}"],
            has_drift=False
        )
    
    # 对比差异
    diff = list(difflib.unified_diff(
        baseline_content.splitlines(),
        current_content.splitlines(),
        fromfile=f"baseline/{latest.filename}",
        tofile="current/running-config",
        lineterm=""
    ))
    
    has_drift = len([line for line in diff if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))]) > 0
    
    return DriftEvent(
        device=device.display_name,
        timestamp=timestamp,
        baseline_file=latest.filename,
        current_config=current_content[:500],  # 只存前 500 字符
        diff_lines=diff,
        has_drift=has_drift
    )


def detect_drift_batch(devices: list, backup_system, bus=None, 
                       workers: int = 10, progress=None) -> list[DriftEvent]:
    """批量检测配置漂移。
    
    :param devices: Device 列表
    :param backup_system: ConfigBackup 实例
    :param bus: EventBus（可选，用于发布事件）
    :param workers: 并发数
    :param progress: 进度回调
    :return: DriftEvent 列表
    """
    # 注意：concurrent_utils 在 jalur.lib 包下，不在 sdn 包里（曾经写成 .concurrent_utils，
    # 一调用就 ImportError）。
    from ..lib.concurrent_utils import run_concurrent_batch
    
    def _check_one(device):
        return detect_drift(device, backup_system)
    
    results, cancelled = run_concurrent_batch(
        devices, _check_one, workers=workers, progress=progress)
    
    # 发布事件
    if bus is not None:
        for event in results:
            if event.has_drift:
                bus.publish(
                    "config.drift_detected",
                    f"设备 {event.device} 配置发生漂移（{len(event.diff_lines)} 行差异）",
                    severity="warning",
                    source="drift"
                )
    
    return results


def format_drift_report(events: list[DriftEvent]) -> str:
    """生成漂移检测报告（文本格式）。"""
    if not events:
        return "无设备需要检测"
    
    lines = ["配置漂移检测报告", "=" * 60]
    
    drifted = [e for e in events if e.has_drift]
    clean = [e for e in events if not e.has_drift]
    
    lines.append(f"\n总计：{len(events)} 台设备")
    lines.append(f"  漂移：{len(drifted)} 台")
    lines.append(f"  正常：{len(clean)} 台")
    
    if drifted:
        lines.append("\n【漂移设备详情】")
        for event in drifted:
            lines.append(f"\n设备：{event.device}")
            lines.append(f"时间：{event.timestamp}")
            lines.append(f"基线：{event.baseline_file}")
            lines.append(f"差异行数：{len(event.diff_lines)}")
            lines.append("\n差异预览（前 20 行）：")
            lines.extend(event.diff_lines[:20])
    
    return "\n".join(lines)