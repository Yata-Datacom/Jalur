"""deploy.py — 部署流水线：意图 → Dry-Run 计划 →（确认）→ SSH 下发 → 审计日志。"""
from __future__ import annotations

import json
import os
import sys
import threading
from datetime import datetime

from ..concurrent_utils import run_concurrent_batch, format_cancelled_message
from . import intents as intents_mod

AUDIT_FILE = "jalur_audit.log"
_lock = threading.Lock()


def _base_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def audit_path() -> str:
    return os.path.join(_base_dir(), AUDIT_FILE)


def _audit(entry: dict):
    entry = {"time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), **entry}
    try:
        with _lock:
            with open(audit_path(), "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def audit_tail(limit: int = 100) -> list[dict]:
    """读取审计日志最后 N 条（从文件尾分块回读，避免大文件占满内存）。

    实现说明：文本模式下 open() 后 tell() 在 0，必须显式 seek 到尾部；
    分块边界可能切断 UTF-8 多字节字符或 JSON 行——用 errors='replace'
    的字节级读取 + 按行重组来规避（见 _read_tail_lines）。
    """
    try:
        with _lock:
            lines = _read_tail_lines(audit_path(), limit)
    except OSError:
        return []

    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def _read_tail_lines(path: str, limit: int) -> list[str]:
    """从文件尾向前读，返回最后 limit 行（字节模式，边界安全，保持原顺序）。

    每轮 chunk 覆盖的文件区间更靠前：本轮切出的完整行要 **prepend** 到
    已收集列表前面，多轮拼接后整体仍是文件正序。
    """
    lines: list[str] = []
    chunk_size = 8192
    with open(path, "rb") as f:
        f.seek(0, 2)                      # 显式到文件尾
        pos = f.tell()
        carry = b""                       # 上一轮读到的"半行"（在更前面）
        while pos > 0 and len(lines) < limit:
            read_size = min(chunk_size, pos)
            f.seek(pos - read_size)
            chunk = f.read(read_size)
            pos -= read_size
            # chunk 的开头可能是半行：与 carry 拼接后按行切分
            data = chunk + carry
            parts = data.split(b"\n")
            carry = parts[0]              # 第一段可能不完整，留到下一轮
            new_lines = [p.decode("utf-8", errors="replace")
                         for p in parts[1:] if p]
            lines = new_lines + lines     # 本轮的行在文件里更靠前 → 前置
        if carry and len(lines) < limit:  # 文件头还剩一段完整行
            lines = [carry.decode("utf-8", errors="replace")] + lines
    return lines[-limit:]


def dry_run(intent_key: str, intent: dict, devices: list) -> dict:
    """Dry-Run：把意图渲染成每台设备的命令计划，绝不连设备。

    :param devices: inventory.Device 列表
    :return: {"intent_key", "plan": [{"device", "vendor", "commands"}], "skipped": [...]}
    """
    plan, skipped = [], []
    for dev in devices:
        try:
            cmds = intents_mod.render_intent(intent_key, intent, dev.vendor)
        except ValueError as e:
            # 参数校验失败 → 全局报错；厂商不支持 → 该设备跳过
            if "暂不支持厂商" in str(e):
                skipped.append(f"{dev.display_name}: {e}")
                continue
            raise
        plan.append({"device": dev.display_name, "host": dev.host,
                     "vendor": dev.vendor, "commands": cmds})
    return {"intent_key": intent_key, "plan": plan, "skipped": skipped}


def apply(intent_key: str, intent: dict, devices: list, timeout: float = 15.0,
          progress=None, workers: int = 20, cancel=None) -> dict:
    """真实下发：并发 SSH 执行意图命令，逐条记录审计。调用方自行放线程。

    :param workers: 并发 worker 数（默认 20，最大 100）
    :param cancel: 可选取消探针（返回 True 表示要求停止）
    :return: {"results": [{"device","status","outputs","error"}], "skipped"}
    """
    plan = dry_run(intent_key, intent, devices)
    from ..ssh_client import run_commands

    def _apply_one(entry: dict) -> dict:
        dev = next((d for d in devices if d.display_name == entry["device"]), None)
        if dev is None:
            return {"device": entry["device"], "status": "SKIPPED", "outputs": [], "error": ""}
        out = {"device": entry["device"], "status": "OK", "outputs": [], "error": ""}
        try:
            for _title, cmd, output, err in run_commands(dev, entry["commands"],
                                                         timeout=timeout):
                out["outputs"].append({"command": cmd, "output": output[:2000],
                                       "error": err})
                if err:
                    out["status"] = "WARNING"
        except Exception as e:
            out["status"], out["error"] = "FAILED", str(e)
        _audit({"action": "intent.apply", "intent": intent_key,
                "params": {k: v for k, v in intent.items() if "password" not in k.lower()},
                "device": entry["device"], "vendor": entry["vendor"],
                "commands": entry["commands"], "status": out["status"]})
        return out

    results, cancelled = run_concurrent_batch(
        plan["plan"], _apply_one, workers=workers, progress=progress, cancel=cancel)

    for s in plan["skipped"]:
        _audit({"action": "intent.apply", "intent": intent_key, "skipped": s, "status": "SKIPPED"})
    if cancelled:
        done = len(results)
        total = len(plan["plan"])
        plan["skipped"].append(format_cancelled_message(done, total, "下发"))
    return {"results": results, "skipped": plan["skipped"]}


def discover_topology(devices: list, timeout: float = 12.0, progress=None) -> object:
    """SSH 采集各设备 LLDP/CDP 邻居 → 构建拓扑（阻塞；调用方放线程）。

    不支持拓扑发现命令的厂商（linux/generic）自动跳过。
    """
    from .. import ssh_client
    from . import topology as topo_mod

    outputs = []
    total = len(devices)
    done = 0
    for dev in devices:
        cmds = topo_mod.DISCOVERY_COMMANDS.get(dev.vendor)
        if not cmds:
            done += 1
            continue
        try:
            parts = []
            for _title, _cmd, output, _err in ssh_client.run_commands(dev, cmds,
                                                                     timeout=timeout):
                parts.append(output)
            outputs.append((dev.display_name, dev.vendor, "\n".join(parts)))
        except Exception:
            pass  # 单台失败不影响整体拓扑
        done += 1
        if progress:
            progress(done, total)
    return topo_mod.build_topology(outputs)
