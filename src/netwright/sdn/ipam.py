"""ipam.py — 轻量地址与 VNI 分配（零依赖：只做判断，不做服务）。

云网融合的第一块砖是"能表达租户"，而租户要落到两样东西上：
一段地址（网段）和 一个 VNI（VXLAN 段标识）。
本模块只提供纯函数与一个小结构——不落库、不发包、不连设备：

  * overlaps() —— 两个 CIDR 是否重叠（含完全相同 / 包含 / 部分交叠）；
  * find_conflicts() —— 找出互相重叠的网段对；
  * VniPool —— 一个 VNI 号段，顺序分配、跳过已用、耗尽即报错。

刻意不做：DHCP 服务、IPv6 前缀委派、数据库。
状态由上层 netwright.sdn.tenant.TenantRegistry 持有，
随控制器状态（netwright_controller.json）一起序列化。
"""
from __future__ import annotations

import ipaddress

MIN_VNI = 1
MAX_VNI = 16777215          # VXLAN VNI 是 24 bit


def _network(cidr: str):
    """解析 CIDR。非法输入抛 ValueError——不猜、不静默忽略。"""
    try:
        return ipaddress.ip_network(str(cidr).strip(), strict=False)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"非法网段 {cidr!r}: {exc}") from exc


def is_valid_cidr(cidr: str) -> bool:
    """网段是否合法（给"报冲突"用，不抛异常）。"""
    try:
        _network(cidr)
        return True
    except ValueError:
        return False


def overlaps(a: str, b: str) -> bool:
    """两个 CIDR 是否有重叠。"""
    return _network(a).overlaps(_network(b))


def find_conflicts(pairs) -> list[dict]:
    """pairs: [(owner, cidr)] -> 冲突列表。

    返回 [{"type": "cidr_overlap", "owners": [...], "cidrs": [...]}]。
    同一 owner 的两条网段重叠也会报出来——那是配置错误，不是租户间冲突，
    但同样得让人看见。
    """
    items = [(str(owner), str(cidr)) for owner, cidr in pairs]
    out: list[dict] = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            o1, c1 = items[i]
            o2, c2 = items[j]
            try:
                hit = overlaps(c1, c2)
            except ValueError:
                continue          # 非法网段由上层单独报，不混进重叠结论
            if hit:
                out.append({"type": "cidr_overlap",
                            "owners": [o1, o2] if o1 != o2 else [o1],
                            "cidrs": [c1, c2]})
    return out


class VniPool:
    """一个 VNI 号段：顺序分配，跳过已用，耗尽即报错。"""

    def __init__(self, start: int, end: int, used=None):
        start, end = int(start), int(end)
        if start > end:
            raise ValueError(f"VNI 段区间非法：{start} > {end}")
        if not (MIN_VNI <= start <= MAX_VNI) or not (MIN_VNI <= end <= MAX_VNI):
            raise ValueError(f"VNI 取值应在 {MIN_VNI}-{MAX_VNI}")
        self.start, self.end = start, end
        self.used: set[int] = {int(v) for v in (used or ())}

    def allocate(self) -> int:
        for vni in range(self.start, self.end + 1):
            if vni not in self.used:
                self.used.add(vni)
                return vni
        raise ValueError(f"VNI 段 {self.start}-{self.end} 已用尽")

    def peek(self) -> int | None:
        """下一个可用号（不占用）——给"预演"用。"""
        for vni in range(self.start, self.end + 1):
            if vni not in self.used:
                return vni
        return None

    def release(self, vni: int) -> None:
        self.used.discard(int(vni))

    def free_count(self) -> int:
        return (self.end - self.start + 1) - len(self.used)

    def to_dict(self) -> dict:
        return {"start": self.start, "end": self.end, "used": sorted(self.used)}

    @classmethod
    def from_dict(cls, data: dict) -> "VniPool":
        data = data or {}
        return cls(int(data.get("start", 10000)), int(data.get("end", 65535)),
                   used=data.get("used") or ())
