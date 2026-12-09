"""fabric.py — fabric 识别与租户编排（M2）。

M1 回答"租户是什么"（隔离域：地址 + VRF + VNI + VLAN）；
M2 回答"这个租户落到 fabric 上要改哪些设备、改成什么样"。

两条原则沿用既有代码：
  * **预演不改状态**：plan_tenant 只编译，不连设备、不写盘；
  * **做不到就报错**：认不出角色、缺参数、厂商不支持 → 明确说，不猜。

**已知边界**：这里生成的命令按华为 VRP / H3C Comware / 思科 NX-OS 语法编写，
**未在真机上验证过**——第一次下发前请先用 Dry-Run 预览。

角色识别规则（按优先级）：
  1. 设备清单里显式标注的 Device.role（spine / leaf / border）—— 唯一可信来源；
  2. 拓扑推断：设备图若是二分图，两侧即 spine 与 leaf。已标注的设备会**作为种子**
     决定哪一侧是 spine（2+2 对称 fabric 靠这一条就能推全）；
  3. 推不出来就留"未标注"并给 warning——不硬猜。
"""
from __future__ import annotations

import copy
import re

from .ipam import find_conflicts
from .policy import PolicyCompiler

ROLE_SPINE = "spine"
ROLE_LEAF = "leaf"
ROLE_BORDER = "border"
ROLE_UNKNOWN = "unknown"

_ASSIGNABLE = (ROLE_SPINE, ROLE_LEAF, ROLE_BORDER)


def _role_of(device) -> str:
    """设备上的标注角色；未知值不算标注。"""
    role = str(getattr(device, "role", "") or "").strip().lower()
    return role if role in _ASSIGNABLE else ""


def _adjacency(graph, names) -> dict:
    """names 集合内的无向邻接表。"""
    adj = {n: set() for n in names}
    for edge in getattr(graph, "edges", []) or []:
        a, b = getattr(edge, "a", ""), getattr(edge, "b", "")
        if a in adj and b in adj:
            adj[a].add(b)
            adj[b].add(a)
    return adj


def _components(adj) -> list:
    """连通分量（每个内部已排序）。"""
    seen, comps = set(), []
    for start in sorted(adj):
        if start in seen:
            continue
        stack, comp = [start], []
        seen.add(start)
        while stack:
            node = stack.pop()
            comp.append(node)
            for nb in sorted(adj[node]):
                if nb not in seen:
                    seen.add(nb)
                    stack.append(nb)
        comps.append(sorted(comp))
    return comps


def _bipartite(adj, comp):
    """二染色。返回 (side_a, side_b, ok)；有奇环则 ok=False。"""
    color = {}
    for start in comp:
        if start in color:
            continue
        color[start] = 0
        stack = [start]
        while stack:
            node = stack.pop()
            for nb in sorted(adj[node]):
                if nb not in color:
                    color[nb] = 1 - color[node]
                    stack.append(nb)
                elif color[nb] == color[node]:
                    return [], [], False
    a = sorted(n for n in comp if color[n] == 0)
    b = sorted(n for n in comp if color[n] == 1)
    return a, b, True


def _avg_degree(adj, side) -> float:
    if not side:
        return 0.0
    return sum(len(adj[n]) for n in side) / len(side)


def detect_fabric(graph, inventory=None) -> dict:
    """识别 fabric 的 spine / leaf / border。

    :param graph:      NetworkGraph（拓扑来源）
    :param inventory:  设备清单（角色标注来源）；为空则只用拓扑里的节点
    """
    devices = list(getattr(inventory, "devices", []) or [])
    if devices:
        names = [d.display_name for d in devices]
    else:
        names = sorted(getattr(graph, "nodes", {}) or {})
    warnings: list = []
    roles: dict = {}
    sources: dict = {}

    if not names:
        return {"spines": [], "leaves": [], "borders": [], "unknown": [],
                "roles": {}, "sources": {}, "pairs": [], "bipartite": True,
                "warnings": ["设备清单为空：没有可编排的设备"]}

    by_name = {d.display_name: d for d in devices}
    annotated = {}
    for name in names:
        dev = by_name.get(name)
        role = _role_of(dev) if dev is not None else ""
        if role:
            annotated[name] = role

    adj = _adjacency(graph, names)
    inferred: dict = {}
    bipartite = True

    for comp in _components(adj):
        a, b, ok = _bipartite(adj, comp)
        if not ok:
            bipartite = False
            head = "、".join(comp[:4]) + ("…" if len(comp) > 4 else "")
            warnings.append(f"连通分量 {head} 不是二分图（存在奇环或非 spine-leaf 结构），角色需人工标注")
            continue
        if not a or not b:
            continue
        side_of = {n: 0 for n in a}
        side_of.update({n: 1 for n in b})
        ann_spine = {side_of[n] for n in comp if annotated.get(n) == ROLE_SPINE}
        ann_leaf = {side_of[n] for n in comp if annotated.get(n) == ROLE_LEAF}
        if ann_spine and ann_leaf and ann_spine != ann_leaf:
            warnings.append("同一连通分量里 spine 与 leaf 的标注落在同一侧：拓扑与标注矛盾，请复核")
        if ann_spine:
            spine_side = next(iter(ann_spine))
        elif ann_leaf:
            spine_side = 1 - next(iter(ann_leaf))
        else:
            deg_a, deg_b = _avg_degree(adj, a), _avg_degree(adj, b)
            if abs(deg_a - deg_b) < 1e-9:
                head = "、".join(comp[:4]) + ("…" if len(comp) > 4 else "")
                warnings.append(f"连通分量 {head} 两侧平均度数相同，无法区分 spine/leaf，请人工标注其中一台")
                continue
            spine_side = 0 if deg_a > deg_b else 1
        for n in comp:
            if n in annotated:
                continue
            inferred[n] = ROLE_SPINE if side_of[n] == spine_side else ROLE_LEAF

    for name in names:
        if name in annotated:
            roles[name] = annotated[name]
            sources[name] = "annotated"
        elif name in inferred:
            roles[name] = inferred[name]
            sources[name] = "inferred"
        else:
            roles[name] = ROLE_UNKNOWN
            sources[name] = "unknown"

    for name, role in annotated.items():
        guess = inferred.get(name)
        if guess and guess != role:
            warnings.append(f"{name} 标注为 {role}，但拓扑推断为 {guess}（以标注为准）")

    pairs = []
    for edge in getattr(graph, "edges", []) or []:
        a, b = getattr(edge, "a", ""), getattr(edge, "b", "")
        ra, rb = roles.get(a), roles.get(b)
        if ra == ROLE_LEAF and rb == ROLE_SPINE:
            pairs.append([a, b])
        elif rb == ROLE_LEAF and ra == ROLE_SPINE:
            pairs.append([b, a])

    return {
        "spines": sorted(n for n, r in roles.items() if r == ROLE_SPINE),
        "leaves": sorted(n for n, r in roles.items() if r == ROLE_LEAF),
        "borders": sorted(n for n, r in roles.items() if r == ROLE_BORDER),
        "unknown": sorted(n for n, r in roles.items() if r == ROLE_UNKNOWN),
        "roles": roles,
        "sources": sources,
        "pairs": pairs,
        "bipartite": bipartite,
        "warnings": warnings,
    }


def _silent(compiler):
    """预演用的编译器：摘掉事件总线。

    fabric 一次编排要编译十几次（每台 leaf × 每个 spine），挂上总线会把事件环
    灌满；而且这些事件没有对应的运行档案——用户看着像"已经编译并待下发"，
    实际只是干跑。**预演就该什么都不留。**
    """
    if compiler is None:
        return PolicyCompiler()
    if getattr(compiler, "bus", None) is None:
        return compiler
    clone = copy.copy(compiler)          # 浅拷贝，保留子类行为
    clone.bus = None
    return clone


def _ip_re(ip):
    """按 IP 字面量匹配（带词边界：避免 10.0.0.1 命中 10.0.0.12）。"""
    text = str(ip or "").strip()
    if not text:
        return re.compile(r"(?!)")        # 永不匹配
    return re.compile(r"\b%s\b" % re.escape(text))


def _commands_by_device(policies) -> dict:
    out: dict = {}
    for p in policies:
        out.setdefault(p.device, []).extend(p.commands or ())
    return out


def plan_tenant(fabric, tenant, params, devices, compiler, registry=None) -> dict:
    """把一个租户编排成跨设备策略（预演：不连设备、不写盘）。

    :param fabric:    detect_fabric 的结果
    :param tenant:    netwright.sdn.tenant.Tenant
    :param params:    asn / gateway / prefix / vlan_id / loopbacks
    :param devices:   {display_name: Device}
    :param compiler:  sdn.policy.PolicyCompiler
    :param registry:  租户注册表（用于查网段冲突，可为 None）
    """
    params = params or {}
    checks: list = []
    errors: list = []
    compiler = _silent(compiler)          # 预演不写事件历史

    def add_check(name, ok, detail):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    leaves = list(fabric.get("leaves") or [])
    spines = list(fabric.get("spines") or [])

    # ── 参数校验：缺什么点名什么，不猜 ──
    asn = params.get("asn")
    gateway = str(params.get("gateway") or "").strip()
    prefix = params.get("prefix")
    vlan = params.get("vlan_id")
    if vlan in (None, ""):
        vlan = getattr(tenant, "vlan", None)
    loopbacks = {str(k): str(v) for k, v in (params.get("loopbacks") or {}).items()}

    if not asn:
        errors.append("缺少参数 asn（BGP AS 号）")
    if not gateway:
        errors.append("缺少参数 gateway（anycast 网关地址，所有 leaf 用同一个）")
    if prefix in (None, ""):
        errors.append("缺少参数 prefix（掩码长度）")
    if vlan in (None, ""):
        errors.append("租户未指定 VLAN ID：租户模型里没有，请在参数里给 vlan_id")
    missing = sorted(n for n in (set(leaves) | set(spines)) if not loopbacks.get(n))
    if missing:
        errors.append("缺少 Loopback 地址的设备：" + "、".join(missing))
    absent = sorted(n for n in (set(leaves) | set(spines)) if n not in devices)
    if absent:
        errors.append("拓扑里的设备不在设备清单中：" + "、".join(absent))
    if not leaves:
        errors.append("没有识别到 leaf：无法编排租户接入")

    # ── 编译（不连设备）──
    policies, skipped, compile_errors = [], [], []
    if not errors:
        for leaf in leaves:
            dev = devices.get(leaf)
            if dev is None:
                continue
            res = compiler.compile("tenant_vlan_bind", {
                "vlan_id": vlan, "vni": tenant.vni, "gateway": gateway,
                "prefix": prefix, "vrf": tenant.vrf}, [dev])
            policies += res.policies
            skipped += res.skipped
            compile_errors += res.errors
            for spine in spines:
                res = compiler.compile("fabric_evpn_peer", {
                    "neighbor_ip": loopbacks.get(spine, ""), "asn": asn,
                    "reflect": "no"}, [dev])
                policies += res.policies
                skipped += res.skipped
                compile_errors += res.errors
        for spine in spines:
            dev = devices.get(spine)
            if dev is None:
                continue
            for leaf in leaves:
                res = compiler.compile("fabric_evpn_peer", {
                    "neighbor_ip": loopbacks.get(leaf, ""), "asn": asn,
                    "reflect": "yes"}, [dev])
                policies += res.policies
                skipped += res.skipped
                compile_errors += res.errors

    cmds = _commands_by_device(policies)
    text = {name: "\n".join(cmds.get(name, [])) for name in cmds}

    # ── 一致性检查：查"编译出来的命令"，不是查输入（输入相同是同义反复）──
    add_check("bipartite", bool(fabric.get("bipartite")),
              "underlay 是二分图（spine-leaf 结构）" if fabric.get("bipartite")
              else "underlay 不是二分图，spine/leaf 划分不可信")
    add_check("leaf_present", bool(leaves),
              f"识别到 {len(leaves)} 台 leaf" if leaves else "没有 leaf")

    # 用带词边界的正则匹配，而不是裸子串：
    # 裸子串会让 110 命中 "vlan 1100"、10.0.0.1 命中 "10.0.0.12"——那是假绿灯。
    vlan_re = re.compile(r"\bvlan\s+%s\b" % re.escape(str(vlan)))
    vni_re = re.compile(r"\b(?:vni|vn-segment)\s+%s\b" % re.escape(str(tenant.vni)))
    gw_re = re.compile(r"\bip\s+address\s+%s\b" % re.escape(str(gateway)))

    binding_missing = []
    for name in leaves:
        body = text.get(name, "")
        if not (vlan_re.search(body) and vni_re.search(body) and gw_re.search(body)):
            binding_missing.append(name)
    add_check("leaf_binding", not binding_missing,
              "每台 leaf 的命令都带 VLAN/VNI/网关" if not binding_missing
              else "以下 leaf 的命令里缺 VLAN/VNI/网关：" + "、".join(binding_missing))

    pairing_missing = []
    for leaf in leaves:
        for spine in spines:
            if not _ip_re(loopbacks.get(spine)).search(text.get(leaf, "")):
                pairing_missing.append(f"{leaf}->{spine}")
            if not _ip_re(loopbacks.get(leaf)).search(text.get(spine, "")):
                pairing_missing.append(f"{spine}->{leaf}")
    add_check("evpn_pairing", not pairing_missing,
              "每个 leaf-spine 对在两侧命令里都出现" if not pairing_missing
              else "EVPN 邻居不成对：" + "、".join(pairing_missing[:6]))

    unsupported = [s for s in skipped if "暂不支持厂商" in str(s)]
    add_check("vendor_support", not compile_errors and not unsupported,
              "所有目标厂商都支持这两个意图"
              if not compile_errors and not unsupported
              else "；".join(([str(e) for e in compile_errors] + unsupported)[:3]))

    # 候选租户的池 vs 注册表里**其他**租户的池。
    # 同名条目跳过——那是它自己，不是冲突（租户已登记时再来编排，最容易自比自误报）。
    overlap = []
    self_entry = False
    if registry is not None:
        others = [t for t in registry.all() if t.name != tenant.name]
        self_entry = len(others) != len(registry.all())
        pairs = [(t.name, c) for t in others for c in t.pools]
        pairs += [(tenant.name, c) for c in (tenant.pools or ())]
        overlap = [c for c in find_conflicts(pairs)
                   if tenant.name in (c.get("owners") or [])]
    detail = "租户网段与其他租户不重叠"
    if self_entry:
        detail += "（注册表里的同名条目视为自身，未参与比较）"
    add_check("tenant_overlap", not overlap,
              detail if not overlap
              else "租户网段与其他租户重叠：" + str(overlap[:2]))

    ok = not errors and all(c["ok"] for c in checks)
    return {
        "ok": ok,
        "tenant": tenant.to_dict(),
        "fabric": {"leaves": leaves, "spines": spines},
        "checks": checks,
        "errors": errors,
        "compile_errors": compile_errors,
        "skipped": skipped,
        "policies": [p.to_dict() for p in policies],
        "policy_count": len(policies),
        "commands_total": sum(len(p.commands or ()) for p in policies),
    }
