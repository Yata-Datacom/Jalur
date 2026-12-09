"""tenant.py — 租户资源模型（云网融合的第一块地基）。

这里的"租户" = 一个隔离域：一段地址 + 一个 VRF + 一个 VNI，
外加它要连到哪些云/网侧对端。

为什么这是第一块砖：云网融合的本质不是"接云"，而是
共享物理网络 + 逻辑隔离 + 端到端策略。没有这一层，
所谓融合就退化成"又多了几份设备配置模板"——而模板库早就有了。

本模块只描述与校验资源：不生成命令、不连设备、不发包。
命令编译留给 netwright.sdn.policy，下发留给既有生命周期链路
（预演 -> 批准 -> 下发 -> 校验 -> 回滚）。

两条设计原则沿用项目既有约定：
  * 缺参数就报错，不猜默认值；
  * 预演不改状态（TenantRegistry.plan 与 dry-run 同一原则）。
"""
from __future__ import annotations

from dataclasses import dataclass

from .ipam import VniPool, find_conflicts, is_valid_cidr

DEFAULT_VNI_START = 10000
DEFAULT_VNI_END = 65535


@dataclass(frozen=True)
class VRF:
    """租户 VRF。RD 形如 65000:1001（自治系统号:租户号）。"""

    name: str
    rd: str = ""

    def to_dict(self) -> dict:
        return {"name": self.name, "rd": self.rd}

    @classmethod
    def from_dict(cls, data: dict) -> "VRF":
        data = data or {}
        return cls(str(data.get("name", "")), str(data.get("rd", "")))


@dataclass(frozen=True)
class Tenant:
    """一个隔离域。

    name   租户标识（唯一）
    vrf    绑定的 VRF 名（缺省 tenant-<name>）
    rd     路由区分符
    vni    VXLAN 段标识（None = 由注册表分配）
    pools  地址池，CIDR 列表
    tags   自由标签（业务线、区域等）
    """

    name: str
    desc: str = ""
    vrf: str = ""
    rd: str = ""
    vni: int | None = None
    vlan: int | None = None     # VLAN ID（VXLAN 里与 VNI 平级；不自动从 VNI 推）
    pools: tuple = ()
    tags: tuple = ()

    def to_dict(self) -> dict:
        return {"name": self.name, "desc": self.desc, "vrf": self.vrf,
                "rd": self.rd, "vni": self.vni, "vlan": self.vlan,
                "pools": list(self.pools), "tags": list(self.tags)}

    @classmethod
    def from_dict(cls, data: dict) -> "Tenant":
        data = data or {}
        vni = data.get("vni")
        vlan = data.get("vlan")
        return cls(
            name=str(data.get("name", "")),
            desc=str(data.get("desc", "")),
            vrf=str(data.get("vrf", "")),
            rd=str(data.get("rd", "")),
            vni=int(vni) if vni not in (None, "") else None,
            vlan=int(vlan) if vlan not in (None, "") else None,
            pools=tuple(str(p) for p in (data.get("pools") or ())),
            tags=tuple(str(t) for t in (data.get("tags") or ())),
        )


def describe_conflicts(conflicts) -> str:
    """把冲突列表拼成人话（给异常信息和界面用）。"""
    parts = []
    for c in conflicts:
        kind = c.get("type", "?")
        owners = "、".join(c.get("owners") or [])
        if kind == "cidr_overlap":
            parts.append(f"网段重叠（{owners}）：{' 与 '.join(c.get('cidrs') or [])}")
        elif kind == "duplicate_vni":
            parts.append(f"VNI 重复（{owners}）：{c.get('vni')}")
        elif kind == "duplicate_tenant":
            parts.append(f"租户名已存在（{owners}）")
        elif kind == "vrf_rd_mismatch":
            parts.append(f"同一 VRF 对应了不同 RD（{owners}）：{c.get('vrf')}")
        elif kind == "rd_reused":
            parts.append(f"同一 RD 用在不同 VRF（{owners}）：{c.get('rd')}")
        elif kind == "invalid_cidr":
            parts.append(f"非法网段：{c.get('cidr')}")
        elif kind == "invalid_vlan":
            parts.append(f"VLAN ID 非法：{c.get('vlan')}")
        elif kind == "vni_exhausted":
            parts.append("VNI 号段已用尽")
        else:
            parts.append(f"{kind}（{owners}）")
    return "；".join(parts)


class TenantRegistry:
    """租户注册表：租户集合 + VNI 段 + 冲突检测。

    状态全在内存，随控制器状态文件序列化；不引入数据库。
    """

    def __init__(self, vni_start: int = DEFAULT_VNI_START,
                 vni_end: int = DEFAULT_VNI_END,
                 tenants=None, vni_pool=None):
        self.pool = vni_pool or VniPool(vni_start, vni_end)
        self._tenants: dict[str, Tenant] = {}
        for t in (tenants or ()):
            self._tenants[t.name] = t
            if t.vni is not None:
                self.pool.used.add(int(t.vni))

    # ── 查询 ──────────────────────────────────────────────────────
    def get(self, name: str) -> Tenant | None:
        return self._tenants.get(str(name))

    def all(self) -> list:
        return list(self._tenants.values())

    def __len__(self) -> int:
        return len(self._tenants)

    def __iter__(self):
        return iter(self._tenants.values())

    def __contains__(self, name) -> bool:
        return str(name) in self._tenants

    # ── 预演（不改任何状态）────────────────────────────────────────
    def plan(self, name: str, desc: str = "", vrf: str = "", rd: str = "",
             pools=(), tags=(), vni=None, vlan=None) -> dict:
        """算一遍"登记这个租户会怎样"：分到什么 VNI、撞了什么。

        与 dry-run 同一原则——只读不写。
        """
        name = str(name).strip()
        conflicts: list[dict] = []
        if not name:
            conflicts.append({"type": "invalid_name", "owners": []})
        elif name in self._tenants:
            conflicts.append({"type": "duplicate_tenant", "owners": [name]})

        pools = tuple(str(p).strip() for p in (pools or ()))
        for cidr in pools:
            if not is_valid_cidr(cidr):
                conflicts.append({"type": "invalid_cidr", "owners": [name], "cidr": cidr})

        if vni is None:
            vni_plan = self.pool.peek()
            if vni_plan is None:
                conflicts.append({"type": "vni_exhausted", "owners": [name]})
        else:
            vni_plan = int(vni)
            if vni_plan in self.pool.used:
                conflicts.append({"type": "duplicate_vni", "owners": [name], "vni": vni_plan})

        # VLAN ID 可以缺省（编排时再定），给了就必须合法
        vlan_plan = None
        if vlan not in (None, ""):
            try:
                vlan_plan = int(vlan)
            except (TypeError, ValueError):
                conflicts.append({"type": "invalid_vlan", "owners": [name], "vlan": vlan})
            else:
                if not (1 <= vlan_plan <= 4094):
                    conflicts.append({"type": "invalid_vlan", "owners": [name],
                                      "vlan": vlan_plan})

        # 网段冲突：候选 vs 现有
        pairs = [(t.name, c) for t in self._tenants.values() for c in t.pools]
        pairs += [(name, c) for c in pools]
        for c in find_conflicts(pairs):
            if name in c.get("owners", []):
                conflicts.append(c)

        # VRF / RD 一致性
        for t in self._tenants.values():
            if vrf and t.vrf == vrf and rd and t.rd and t.rd != rd:
                conflicts.append({"type": "vrf_rd_mismatch",
                                  "owners": [name, t.name], "vrf": vrf})
            if rd and t.rd == rd and vrf and t.vrf and t.vrf != vrf:
                conflicts.append({"type": "rd_reused", "owners": [name, t.name], "rd": rd})

        return {
            "tenant": {"name": name, "desc": desc,
                       "vrf": vrf or f"tenant-{name}", "rd": rd,
                       "vlan": vlan_plan,
                       "pools": list(pools), "tags": list(tags or ())},
            "vni": vni_plan,
            "conflicts": conflicts,
            "ok": not conflicts,
        }

    # ── 变更 ──────────────────────────────────────────────────────
    def add(self, tenant: Tenant) -> Tenant:
        """登记租户：分配 VNI（未指定时）+ 校验冲突。冲突即抛 ValueError。"""
        plan = self.plan(tenant.name, tenant.desc, tenant.vrf, tenant.rd,
                         tenant.pools, tenant.tags, tenant.vni, tenant.vlan)
        if not plan["ok"]:
            raise ValueError(f"租户 {tenant.name} 存在冲突：{describe_conflicts(plan['conflicts'])}")
        vni = plan["vni"]
        final = Tenant(name=tenant.name, desc=tenant.desc,
                       vrf=tenant.vrf or f"tenant-{tenant.name}",
                       rd=tenant.rd, vni=vni, vlan=plan["tenant"].get("vlan"),
                       pools=tuple(tenant.pools), tags=tuple(tenant.tags))
        self._tenants[final.name] = final
        if vni is not None:
            self.pool.used.add(int(vni))
        return final

    def remove(self, name: str) -> bool:
        """注销租户并归还它的 VNI。"""
        t = self._tenants.pop(str(name), None)
        if t is None:
            return False
        if t.vni is not None:
            self.pool.release(int(t.vni))
        return True

    # ── 全表冲突扫描 ──────────────────────────────────────────────
    def conflicts(self) -> list:
        """当前所有租户之间的冲突（网段重叠 / VNI 重复 / VRF-RD 不一致）。"""
        pairs = [(t.name, c) for t in self._tenants.values() for c in t.pools]
        out = find_conflicts(pairs)

        by_vni: dict = {}
        for t in self._tenants.values():
            if t.vni is not None:
                by_vni.setdefault(int(t.vni), []).append(t.name)
        for vni, names in by_vni.items():
            if len(names) > 1:
                out.append({"type": "duplicate_vni", "owners": names, "vni": vni})

        by_vrf: dict = {}
        for t in self._tenants.values():
            if t.vrf:
                by_vrf.setdefault(t.vrf, []).append(t)
        for vrf, ts in by_vrf.items():
            if len({t.rd for t in ts if t.rd}) > 1:
                out.append({"type": "vrf_rd_mismatch",
                            "owners": [t.name for t in ts], "vrf": vrf})

        by_rd: dict = {}
        for t in self._tenants.values():
            if t.rd:
                by_rd.setdefault(t.rd, []).append(t)
        for rd, ts in by_rd.items():
            if len({t.vrf for t in ts if t.vrf}) > 1:
                out.append({"type": "rd_reused", "owners": [t.name for t in ts], "rd": rd})
        return out

    # ── 序列化 ────────────────────────────────────────────────────
    def to_dict(self) -> dict:
        return {"vni_pool": self.pool.to_dict(),
                "tenants": [t.to_dict() for t in self.all()]}

    @classmethod
    def from_dict(cls, data: dict) -> "TenantRegistry":
        data = data or {}
        pool = VniPool.from_dict(data.get("vni_pool") or {})
        tenants = [Tenant.from_dict(t) for t in (data.get("tenants") or [])]
        return cls(tenants=tenants, vni_pool=pool)
