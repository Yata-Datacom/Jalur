"""inventory.py — 设备清单中心：所有模块共用的一份设备数据（JSON 持久化）。

字段：hostname(可选，默认 host) / host / port / vendor / username / password(受保护) / note
存储文件：程序目录下 jalur_devices.json（exe 同目录 / 仓库根目录）。
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
from dataclasses import asdict, dataclass

from . import secrets

FILENAME = "jalur_devices.json"
# 更名历史：netwright → jalur（v4.8.0 改名）；更早还有 netforge（3.4 之前）
LEGACY_FILENAMES = ("netwright_devices.json", "netforge_devices.json")

DEVICE_ROLES = ("spine", "leaf", "border", "host")   # fabric 角色（M1 仅标注，M2 编排时消费）

VENDORS = {
    "huawei": "华为 VRP",
    "h3c": "新华三 Comware",
    "cisco": "思科 IOS",
    "ruijie": "锐捷 RGOS",
    "linux": "Linux 服务器",
    "mikrotik": "MikroTik RouterOS",
    "vyos": "VyOS",
    "sonic": "SONiC",
    "huawei_ac": "华为 WLAN AC",
    "h3c_ac": "新华三 WLAN AC",
    "cisco_wlc": "思科 WLC（9800）",
    "generic": "通用",
}

BAD_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|]')


@dataclass
class Device:
    host: str
    port: int = 22
    vendor: str = "huawei"
    username: str = ""
    password: str = ""          # 内存中始终是明文；落盘时经 secrets.protect
    hostname: str = ""          # 显示名，可空
    protocol: str = "ssh"       # 接入协议：ssh / telnet
    note: str = ""
    role: str = ""             # fabric 角色：spine / leaf / border / host（空=未标注）

    @property
    def display_name(self) -> str:
        return self.hostname or self.host

    def to_storage(self) -> dict:
        d = asdict(self)
        d["password"] = secrets.protect(self.password)
        return d

    @classmethod
    def from_storage(cls, data: dict) -> Device:
        return cls(
            host=str(data.get("host", "")),
            port=int(data.get("port") or 22),
            vendor=str(data.get("vendor") or "huawei"),
            username=str(data.get("username", "")),
            password=secrets.unprotect(str(data.get("password", ""))),
            hostname=str(data.get("hostname", "")),
            protocol=str(data.get("protocol") or "ssh"),
            note=str(data.get("note", "")),
            role=clean_role(data.get("role")),
        )


@dataclass
class LedgerLink:
    device_host: str        # 本端设备（host）
    local_intf: str         # 本端接口
    peer_host: str          # 对端设备名/host
    peer_intf: str          # 对端接口


# ── 阶段 2：opt-in 双写共享清单（数据共享设计文档 §4） ──────────────────

# 进共享文件的元数据字段白名单——username/password 等凭据字段绝不进快照
_UNIFIED_FIELDS = ("host", "port", "vendor", "hostname", "role", "note")


def sync_unified_inventory(stored_devices: list) -> None:
    """把本地台账快照同步进共享清单文件（opt-in，零硬依赖）。

    仅当环境变量 ``UNIFIED_INVENTORY_DIR`` 已设置且 ``inventory_store`` 库
    可导入时才生效，缺一即零行为变化 no-op；快照按 ``_UNIFIED_FIELDS``
    白名单只带元数据（凭据不进）；双写的任何异常只记 warning，绝不阻塞
    本地保存主流程。
    """
    try:
        if not os.environ.get("UNIFIED_INVENTORY_DIR"):
            return
        try:
            from inventory_store import sync_local_tool
        except ImportError:
            return  # 库未安装：保持零安装气质，静默跳过
        snapshot = {"devices": [
            {k: d.get(k, "") for k in _UNIFIED_FIELDS} for d in stored_devices]}
        sync_local_tool("jalur", snapshot)
    except Exception:
        logging.getLogger(__name__).warning(
            "unified inventory sync failed (ignored)", exc_info=True)


class Inventory:
    """设备清单（内存 + 磁盘）：设备 + 台账链路。"""

    def __init__(self, path: str | None = None):
        self.path = path or os.path.join(_base_dir(), FILENAME)
        self.devices: list[Device] = []
        self.links: list[LedgerLink] = []
        # 最近一次落盘的凭据保护告警（DPAPI 不可用 → 密码明文写盘）
        self.protect_warning = ""
        self.load()

    # ── CRUD ──
    def add(self, dev: Device) -> Device:
        if not dev.host:
            raise ValueError("主机地址不能为空")
        if self.find(dev.host, dev.port):
            raise ValueError(f"已存在同地址设备: {dev.host}:{dev.port}")
        self.devices.append(dev)
        self.save()
        return dev

    def update(self, index: int, dev: Device):
        if not (0 <= index < len(self.devices)):
            raise IndexError("索引越界")
        if not dev.host:
            raise ValueError("主机地址不能为空")
        for i, other in enumerate(self.devices):
            if i != index and other.host == dev.host and other.port == dev.port:
                raise ValueError(f"已存在同地址设备: {dev.host}:{dev.port}")
        self.devices[index] = dev
        self.save()

    def remove(self, index: int):
        if not (0 <= index < len(self.devices)):
            raise IndexError("索引越界")
        self.devices.pop(index)
        self.save()

    def find(self, host: str, port: int) -> Device | None:
        for d in self.devices:
            if d.host == host and d.port == port:
                return d
        return None

    def by_vendor(self, vendor: str) -> list[Device]:
        return [d for d in self.devices if d.vendor == vendor]

    # ── 批量导入（CSV 文本：host,port,vendor,username,password,hostname,note）──
    def import_csv(self, text: str, replace: bool = False,
                   build_links: bool = True) -> tuple[int, list[str]]:
        """返回 (导入数, 警告列表)。表头行自动识别（host 或 地址 开头）。"""
        import csv
        import io
        warnings: list[str] = []
        rows = list(csv.reader(io.StringIO(text or "")))
        rows = [r for r in rows if any(str(c).strip() for c in r)]
        if not rows:
            return 0, ["内容为空"]
        header = [c.strip().lower() for c in rows[0]]
        colmap = {name: i for i, name in enumerate(header)}
        data_rows = rows[1:] if ("host" in colmap or "地址" in colmap or "ip" in colmap) else rows
        if data_rows is rows:
            colmap = {"host": 0, "port": 1, "vendor": 2, "username": 3, "password": 4}
        added = 0
        links_added = 0
        if replace:
            self.devices.clear()
        for n, row in enumerate(data_rows, start=2):
            def get(key, default="", _row=row, _map=colmap):
                i = _map.get(key)
                return str(_row[i]).strip() if i is not None and i < len(_row) and _row[i] else default
            host = get("host") or get("地址") or get("ip")
            if not host:
                warnings.append(f"第 {n} 行缺主机地址，已跳过")
                continue
            vendor = (get("vendor") or get("厂商") or "huawei").strip().lower()
            if vendor not in VENDORS:
                warnings.append(f"第 {n} 行厂商 {vendor} 未识别，按 generic 处理")
                vendor = "generic"
            try:
                port = int(get("port") or 22)
            except ValueError:
                port = 22
            protocol = (get("protocol") or get("协议") or "ssh").strip().lower()
            if protocol not in ("ssh", "telnet"):
                protocol = "ssh"
            role_val = (get("role") or get("角色") or "").strip().lower()
            if role_val and role_val not in DEVICE_ROLES:
                warnings.append(f"第 {n} 行角色 {role_val} 未识别"
                                f"（可选：{'、'.join(DEVICE_ROLES)}），已按未标注处理")
                role_val = ""
            dev = Device(host=host, port=port, vendor=vendor,
                         username=get("username") or get("用户名"),
                         password=get("password") or get("密码"),
                         hostname=get("hostname") or get("名称"),
                         role=role_val,
                         protocol=protocol,
                         note=get("note") or get("备注"))
            # 台账拓扑：本端接口 + 对端设备/接口（可选列）
            local_intf = get("local_intf") or get("本端接口")
            peer_dev = get("peer_device") or get("对端设备")
            peer_intf = get("peer_intf") or get("对端接口")
            has_link = bool(local_intf and peer_dev) and build_links
            if self.find(dev.host, dev.port):
                # 同一台设备在 CSV 里多次出现很常见（每行描述一条链路）：
                # 带链路信息就静默用于建拓扑，纯重复行才提示
                if not has_link:
                    warnings.append(f"第 {n} 行 {dev.host}:{dev.port} 已存在，跳过")
                    continue
            else:
                self.devices.append(dev)
                added += 1
            if has_link:
                self.links.append(LedgerLink(
                    device_host=host, local_intf=local_intf,
                    peer_host=peer_dev, peer_intf=peer_intf))
                links_added += 1
        if added or links_added:
            self.save()
        return added, warnings

    def export_csv(self, include_secrets: bool = False) -> str:
        """导出台账 CSV。

        :param include_secrets: 默认 **不导出密码**（导出物常被随手发到群里）；
                                只有明确要备份凭据时才置 True。
        """
        import csv
        import io
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(["host", "port", "vendor", "protocol", "username", "password",
                    "hostname", "note", "role"])
        for d in self.devices:
            w.writerow([d.host, d.port, d.vendor, d.protocol, d.username,
                        d.password if include_secrets else "",
                        d.hostname, d.note, d.role])
        return buf.getvalue()

    # ── 持久化 ──
    def load(self):
        self.devices = []
        self.links = []
        path = self.path
        migrated = False
        if not os.path.exists(path):
            for legacy_name in LEGACY_FILENAMES:
                legacy = os.path.join(os.path.dirname(path), legacy_name)
                if os.path.isfile(legacy):
                    path = legacy
                    migrated = True
                    break
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            skipped_devices = []  # 记录跳过的设备（DPAPI 不可用等）
            for d in data.get("devices", []):
                try:
                    self.devices.append(Device.from_storage(d))
                except ValueError as e:
                    # DPAPI 凭据在非 Windows 上无法解密——记录但继续
                    skipped_devices.append((d.get("host", "?"), str(e)))
                    continue
                except Exception:
                    continue  # noqa: S112  单条坏数据跳过，不中断导入
            if skipped_devices:
                # 保存告警信息供 UI 展示（用户知道哪些设备密码没加载）
                self.protect_warning = (
                    f"{len(skipped_devices)} 台设备凭据无法解密"
                    f"（{', '.join(h for h, _ in skipped_devices[:3])}...）"
                    if len(skipped_devices) > 3 else
                    f"{len(skipped_devices)} 台设备凭据无法解密："
                    + ", ".join(f"{h}({e})" for h, e in skipped_devices)
                )
            for lk in data.get("links", []):
                try:
                    self.links.append(LedgerLink(
                        device_host=str(lk.get("device_host", "")),
                        local_intf=str(lk.get("local_intf", "")),
                        peer_host=str(lk.get("peer_host", "")),
                        peer_intf=str(lk.get("peer_intf", ""))))
                except Exception:
                    continue
        except (OSError, ValueError):
            pass
        if migrated and self.devices:      # 一次性迁移：旧文件保留，新格式落盘
            try:
                self.save()
            except OSError:
                pass

    def save(self):
        stored = [d.to_storage() for d in self.devices]
        payload = {"version": 2, "devices": stored,
                   "links": [asdict(lk) for lk in self.links]}
        # 落盘后按"真正写出去的内容"自检保护等级，不靠加密函数自己说
        self.protect_warning = self._protect_warning(stored)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)
        sync_unified_inventory(stored)

    def _protect_warning(self, stored: list[dict]) -> str:
        """这次落盘里是否有"明文存储"的密码——有就必须让用户知道。

        DPAPI 只在 Windows 可用，调用失败时 protect() 会降级为 plain: 前缀。
        静默降级等于把密码明文写进清单文件，
        所以这里把告警文字备好，由界面明确提示。
        """
        plain = [d.get("host") or "?" for d in stored
                 if d.get("password") and secrets.protection_kind(d["password"]) == "plain"]
        if not plain:
            return ""
        hosts = "、".join(plain[:3]) + ("…" if len(plain) > 3 else "")
        reason = ("DPAPI 加密不可用" if secrets.IS_WINDOWS
                  else "当前系统不支持 DPAPI（仅 Windows 可加密）")
        detail = secrets.last_error()
        if detail:
            reason = f"{reason}——{detail}"
        return (f"{len(plain)} 台设备的密码将以明文写入 {os.path.basename(self.path)}"
                f"（{reason}）：{hosts}")


def clean_role(value) -> str:
    """角色是封闭枚举：读到的未知值按"未标注"处理（不把垃圾塞进模型）。"""
    v = str(value or "").strip().lower()
    return v if v in DEVICE_ROLES else ""


def safe_filename(name: str) -> str:
    return BAD_FILENAME_CHARS.sub("_", (name or "").strip()) or "unnamed"


def _base_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
