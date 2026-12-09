"""tenants.py — 租户与隔离域工作区（M1/M2 的图形入口）。

REST 早就有了 /api/v2/tenants 与 /api/v2/fabric，但界面里看不见——
"融合"这件事不落在屏幕上，就只是一堆接口。

本页只做三件事：
  * 列出隔离域（地址段 + VRF + VNI），并把冲突显出来；
  * 登记新租户：先「预演」（只读，看会分到什么 VNI、会撞什么），再真正登记；
  * 把租户编排到 fabric 上：识别 spine/leaf，跨设备预演命令并做一致性校验。

沿用既有原则：预演只读不写（不碰注册表、不写盘、不连设备）；
缺参数就报错不猜默认值；做不到就明说。
"""
from __future__ import annotations
from jalur.i18n import tr, trf

import tkinter as tk
from tkinter import messagebox

from jalur.sdn.fabric import detect_fabric, plan_tenant
from jalur.sdn.tenant import Tenant, describe_conflicts
from jalur.theme import FONT_MONO, FONT_SMALL, theme
from jalur.widgets import (DataTable, Page, ScrollFrame, SectionCard, StatTile,
                               WButton, page_header, toast)


def _split(text: str) -> tuple:
    """逗号 / 分号 / 空白分隔的列表输入（中文逗号也认）。"""
    raw = str(text or "").replace("，", ",").replace("；", ",").replace(";", ",")
    return tuple(p.strip() for p in raw.replace("\n", ",").split(",") if p.strip())


class TenantsPage(Page):
    """租户（隔离域）登记、冲突扫描与 fabric 编排预演。"""

    def __init__(self, master, app):
        super().__init__(master, app)
        page_header(self, tr("租户与隔离域"),
                    tr("隔离域 = 地址段 + VRF + VNI；预演只读不写"),
                    tr("云网融合 / 租户"))

        # 这页内容比一屏高（清单 + 登记表单 + 编排结果）——套滚动容器，
        # 别让下半截永远够不着。
        scroll = ScrollFrame(self)
        self.scroll = scroll
        scroll.pack(fill=tk.BOTH, expand=True, padx=20, pady=(0, 18))
        body = scroll.inner
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)

        # ── KPI ──
        kpi = tk.Frame(body, bg=theme.bg)
        kpi.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        for i in range(4):
            kpi.columnconfigure(i, weight=1)
        self.tile_tenants = StatTile(kpi, tr("租户"), "0", tr("已登记的隔离域"), tone="accent")
        self.tile_vni = StatTile(kpi, tr("VNI 余量"), "0", tr("号段里还剩多少"), tone="info")
        self.tile_conflict = StatTile(kpi, tr("冲突"), "0", tr("网段 / VNI / VRF-RD"),
                                      tone="ok")
        self.tile_fabric = StatTile(kpi, "fabric", "—", tr("spine / leaf 识别"), tone="info")
        for i, tile in enumerate((self.tile_tenants, self.tile_vni,
                                  self.tile_conflict, self.tile_fabric)):
            tile.grid(row=0, column=i, sticky="ew",
                      padx=(0, 10) if i < 3 else (0, 0))

        # ── 左列：租户清单 + 登记 ──
        left = tk.Frame(body, bg=theme.bg)
        left.grid(row=1, column=0, sticky="nsew", padx=(0, 10))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=1)

        list_card = SectionCard(left, title=tr("租户清单"),
                                desc=tr("隔离域：地址段 + VRF + VNI"))
        list_card.grid(row=0, column=0, sticky="nsew")
        WButton(list_card.actions, text=tr("刷新"),
                command=self.refresh).pack(side=tk.LEFT)
        WButton(list_card.actions, text=tr("注销选中"),
                command=self.remove_selected).pack(side=tk.LEFT, padx=(6, 0))
        cols = ("name", "vrf", "vlan", "vni", "pools", "state")
        heads = {"name": tr("租户"), "vrf": "VRF", "vlan": "VLAN",
                 "vni": "VNI", "pools": tr("网段"), "state": tr("状态")}
        self.table = DataTable(
            list_card.body, list(cols), heads,
            {"name": 72, "vrf": 104, "vlan": 38, "vni": 42,
             "pools": 92, "state": 32}, height=8)
        self.table.pack(fill=tk.BOTH, expand=True)
        self.tree = self.table.tree
        self.tree.tag_configure("ok", foreground=theme.ok)
        self.tree.tag_configure("err", foreground=theme.err)

        reg_card = SectionCard(left, title=tr("登记租户"),
                               desc=tr("先预演，再登记；有冲突会被拒绝"))
        reg_card.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        self.var_name = tk.StringVar()
        self.var_desc = tk.StringVar()
        self.var_vrf = tk.StringVar()
        self.var_rd = tk.StringVar()
        self.var_vlan = tk.StringVar()
        self.var_pools = tk.StringVar()
        self.var_tags = tk.StringVar()
        self._field(reg_card.body, tr("租户名"), self.var_name, tr("必填，唯一"))
        self._field(reg_card.body, tr("说明"), self.var_desc, tr("业务线 / 区域等"))
        self._field(reg_card.body, "VRF", self.var_vrf, tr("留空 = tenant-<租户名>"))
        self._field(reg_card.body, "RD", self.var_rd, "65000:1001")
        self._field(reg_card.body, "VLAN", self.var_vlan, tr("1-4094，可留空"))
        self._field(reg_card.body, tr("网段"), self.var_pools, tr("逗号分隔，如 10.10.0.0/24"))
        self._field(reg_card.body, tr("标签"), self.var_tags, tr("逗号分隔"))
        btns = tk.Frame(reg_card.body, bg=theme.panel)
        btns.pack(fill=tk.X, pady=(10, 0))
        WButton(btns, text=tr("预演（只读）"),
                command=self.preview_tenant).pack(side=tk.LEFT)
        WButton(btns, text=tr("登记"), bg=theme.accent,
                command=self.add_tenant).pack(side=tk.LEFT, padx=(6, 0))
        self.txt_plan = self._code_text(reg_card.body, 7)
        self.txt_plan.pack(fill=tk.BOTH, expand=True, pady=(8, 0))

        # ── 右列：fabric 角色 + 跨设备编排预演 ──
        right = tk.Frame(body, bg=theme.bg)
        right.grid(row=1, column=1, sticky="nsew", padx=(10, 0))
        right.columnconfigure(0, weight=1)

        fab_card = SectionCard(right, title=tr("fabric 角色"),
                               desc=tr("标注优先，拓扑推断兜底；推不出就留未标注"))
        fab_card.grid(row=0, column=0, sticky="ew")
        WButton(fab_card.actions, text=tr("重新识别"),
                command=self.refresh_roles).pack(side=tk.LEFT)
        self.txt_roles = self._code_text(fab_card.body, 8)
        self.txt_roles.pack(fill=tk.BOTH, expand=True)

        plan_card = SectionCard(right, title=tr("跨设备编排预演"),
                                desc=tr("把租户编成 leaf/spine 配置：只编译，不下发"))
        plan_card.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        self.mb_tenant = tk.Menubutton(plan_card.body, text=tr("（未选租户）"),
                                       bg=theme.panel_alt, fg=theme.fg,
                                       relief=tk.FLAT, highlightthickness=0,
                                       cursor="hand2", font=FONT_SMALL)
        self.mb_menu = tk.Menu(self.mb_tenant, tearoff=0, font=FONT_SMALL)
        self.mb_tenant["menu"] = self.mb_menu
        self.mb_tenant.pack(anchor="w")
        self.var_asn = tk.StringVar()
        self.var_gw = tk.StringVar()
        self.var_prefix = tk.StringVar()
        self.var_plan_vlan = tk.StringVar()
        self._field(plan_card.body, tr("AS 号"), self.var_asn, "65000")
        self._field(plan_card.body, tr("网关"), self.var_gw, tr("anycast 网关地址"))
        self._field(plan_card.body, tr("掩码"), self.var_prefix, tr("前缀长度，如 24"))
        self._field(plan_card.body, "VLAN", self.var_plan_vlan, tr("留空 = 用租户上的值"))
        tk.Label(plan_card.body, text=tr("Loopback 映射（每行 设备名=IP）"),
                 bg=theme.panel, fg=theme.muted,
                 font=FONT_SMALL).pack(anchor="w", pady=(8, 0))
        self.txt_lb = self._code_text(plan_card.body, 4, editable=True, wrap="none")
        self.txt_lb.pack(fill=tk.X, pady=(4, 0))
        pbtn = tk.Frame(plan_card.body, bg=theme.panel)
        pbtn.pack(fill=tk.X, pady=(8, 0))
        WButton(pbtn, text=tr("编排预演"), bg=theme.accent,
                command=self.preview_fabric).pack(side=tk.LEFT)
        WButton(pbtn, text=tr("填入设备模板"),
                command=self.fill_loopback_template).pack(side=tk.LEFT, padx=(6, 0))
        self.txt_fplan = self._code_text(plan_card.body, 9)
        self.txt_fplan.pack(fill=tk.BOTH, expand=True, pady=(8, 0))

        self._fabric = None
        self._names: list = []
        self.refresh()

    # ── 小工具 ─────────────────────────────────────────────────────
    @property
    def registry(self):
        return self.app.controller_store.tenants

    def _field(self, parent, label: str, var: tk.StringVar, hint: str = ""):
        row = tk.Frame(parent, bg=theme.panel)
        row.pack(fill=tk.X, pady=(6, 0))
        tk.Label(row, text=label, width=8, anchor="w", bg=theme.panel,
                 fg=theme.muted, font=FONT_SMALL).pack(side=tk.LEFT)
        tk.Entry(row, textvariable=var, width=26, bg=theme.panel, fg=theme.fg,
                 relief=tk.FLAT, insertbackground=theme.fg,
                 highlightthickness=1, highlightbackground=theme.line,
                 highlightcolor=theme.accent, font=FONT_MONO).pack(
            side=tk.LEFT, ipady=3, padx=(0, 8))
        if hint:
            tk.Label(row, text=hint, bg=theme.panel, fg=theme.faint,
                     font=FONT_SMALL).pack(side=tk.LEFT)

    def _code_text(self, parent, height: int, editable: bool = False,
                   wrap: str = "word") -> tk.Text:
        """终端块样式的文本区（深底 + 令牌前景色）。

        展示用的默认只读 + 自动换行——命令行很长，不换行会被切掉半句；
        要一行一条的输入框（Loopback 映射）传 editable=True, wrap="none"。
        """
        txt = tk.Text(parent, height=height, bg=theme.code_bg, fg=theme.code_fg,
                      relief=tk.FLAT, font=FONT_MONO, highlightthickness=0,
                      insertbackground=theme.code_fg, wrap=wrap,
                      padx=10, pady=8)
        if not editable:
            txt.config(state=tk.DISABLED)
        return txt

    @staticmethod
    def _set_text(widget: tk.Text, content: str):
        widget.config(state=tk.NORMAL)
        widget.delete("1.0", tk.END)
        widget.insert("1.0", content)
        widget.config(state=tk.DISABLED)

    # ── 刷新 ───────────────────────────────────────────────────────
    def refresh(self):
        reg = self.registry
        conflicts = reg.conflicts()
        by_tenant: dict = {}
        for c in conflicts:
            for owner in (c.get("owners") or []):
                by_tenant.setdefault(owner, []).append(c)

        rows, tags = [], []
        self._names = []
        for t in reg.all():
            self._names.append(t.name)
            hit = by_tenant.get(t.name, [])
            rows.append((t.name, t.vrf,
                         str(t.vlan) if t.vlan else "—",
                         str(t.vni) if t.vni is not None else "—",
                         "、".join(t.pools) or "—",
                         (tr("冲突") if hit else tr("正常"))))
            tags.append(("err",) if hit else ("ok",))
        with self.table.preserve_selection():
            self.table.set_rows(rows, tags)

        self.tile_tenants.set(str(len(reg)), tr("已登记的隔离域"))
        self.tile_vni.set(str(reg.pool.free_count()), tr("VNI 号段剩余"))
        self.tile_conflict.set(str(len(conflicts)), tr("当前冲突"),
                               tone="err" if conflicts else "ok")
        self.refresh_roles()
        self._rebuild_tenant_menu()

    def refresh_roles(self):
        store = self.app.controller_store
        fabric = detect_fabric(store.graph, store.inventory)
        self._fabric = fabric
        lines = []
        for key, label in (("spines", "spine"), ("leaves", "leaf"),
                           ("borders", "border"), ("unknown", tr("未标注"))):
            names = fabric.get(key) or []
            lines.append("%s（%d）：%s" % (label, len(names), "、".join(names) or "—"))
        src = fabric.get("sources") or {}
        annotated = [n for n, s in src.items() if s == "annotated"]
        inferred = [n for n, s in src.items() if s == "inferred"]
        lines.append("")
        lines.append("underlay 二分图：%s" % (tr("是") if fabric.get("bipartite") else tr("否")))
        lines.append("角色来源：清单标注 %d 台、拓扑推断 %d 台"
                     % (len(annotated), len(inferred)))
        warns = fabric.get("warnings") or []
        if warns:
            lines.append("")
            lines.append(tr("告警："))
            lines += ["  · %s" % w for w in warns]
        self._set_text(self.txt_roles, "\n".join(lines))
        self.tile_fabric.set("%d / %d" % (len(fabric.get("spines") or []),
                                          len(fabric.get("leaves") or [])),
                             "spine / leaf")

    def _rebuild_tenant_menu(self):
        self.mb_menu.delete(0, tk.END)
        if not self._names:
            self.mb_tenant.config(text=tr("（还没有租户）"))
            return
        for name in self._names:
            self.mb_menu.add_command(label=name,
                                     command=lambda n=name: self.mb_tenant.config(text=n))
        current = str(self.mb_tenant.cget("text")).strip()
        if current not in self._names:
            self.mb_tenant.config(text=self._names[0])

    # ── 动作：登记 ─────────────────────────────────────────────────
    def preview_tenant(self):
        """预演：只算不写——不碰注册表、不写盘。"""
        name = self.var_name.get().strip()
        if not name:
            messagebox.showwarning(tr("预演"), tr("请先填租户名"))
            return
        vlan_raw = self.var_vlan.get().strip()
        plan = self.registry.plan(
            name, self.var_desc.get().strip(), self.var_vrf.get().strip(),
            self.var_rd.get().strip(), _split(self.var_pools.get()),
            _split(self.var_tags.get()), None, vlan_raw or None)
        lines = ["租户 %s" % name,
                 "VRF：%s" % plan["tenant"]["vrf"],
                 "RD：%s" % (plan["tenant"]["rd"] or tr("（未指定）")),
                 "VNI：%s" % (plan["vni"] if plan["vni"] is not None else tr("（号段已用尽）")),
                 "网段：%s" % ("、".join(plan["tenant"]["pools"]) or tr("（无）"))]
        if plan["ok"]:
            lines.append("")
            lines.append(tr("预演结论：可以登记（未发现冲突）"))
        else:
            lines.append("")
            lines.append(tr("预演结论：存在冲突"))
            lines.append(describe_conflicts(plan["conflicts"]))
        self._set_text(self.txt_plan, "\n".join(lines))
        self.app.set_status("预演完成：%s（未改动任何状态）" % name)

    def add_tenant(self):
        """真正登记：冲突会被拒绝（ValueError 直接告诉用户原因）。"""
        name = self.var_name.get().strip()
        if not name:
            messagebox.showwarning(tr("登记"), tr("请先填租户名"))
            return
        vlan_raw = self.var_vlan.get().strip()
        vlan = None
        if vlan_raw:
            try:
                vlan = int(vlan_raw)
            except ValueError:
                messagebox.showwarning(tr("登记"), "VLAN 必须是整数：%r" % vlan_raw)
                return
            if not (1 <= vlan <= 4094):
                messagebox.showwarning(tr("登记"), "VLAN 取值应在 1-4094：%d" % vlan)
                return
        tenant = Tenant(
            name=name, desc=self.var_desc.get().strip(),
            vrf=self.var_vrf.get().strip(), rd=self.var_rd.get().strip(),
            vni=None, vlan=vlan,
            pools=_split(self.var_pools.get()), tags=_split(self.var_tags.get()))
        try:
            created = self.registry.add(tenant)
        except ValueError as exc:
            messagebox.showwarning(tr("登记被拒绝"), str(exc))
            return
        saved = self.app.controller_store.save(self.app.base_dir)
        self.refresh()
        self._set_text(self.txt_plan, "已登记：%s\nVRF：%s\nVNI：%s\n网段：%s"
                       % (created.name, created.vrf, created.vni,
                          "、".join(created.pools) or "—"))
        if saved:
            toast(self.app, "租户已登记：%s（VNI %s）" % (created.name, created.vni), "ok")
            self.app.set_status("租户 %s 已登记并落盘" % created.name)
        else:
            # 落盘失败要说出来——目录不可写时"看起来登记成功"最伤人
            toast(self.app, "租户 %s 已登记，但落盘失败" % created.name, "warn")
            self.app.set_status("租户 %s 已登记；落盘失败，重启后会丢失" % created.name)

    def remove_selected(self):
        idx = self.table.selected_indices()
        if not idx:
            messagebox.showinfo(tr("注销"), tr("请先在清单里选中一个租户"))
            return
        if idx[0] >= len(self._names):
            return
        name = self._names[idx[0]]
        if not messagebox.askyesno(tr("注销租户"),
                                   "注销 %s？它的 VNI 会归还号段。" % name):
            return
        if not self.registry.remove(name):
            messagebox.showinfo(tr("注销"), "租户 %s 不存在" % name)
            return
        saved = self.app.controller_store.save(self.app.base_dir)
        self.refresh()
        if saved:
            toast(self.app, "已注销 %s" % name, "ok")
            self.app.set_status("租户 %s 已注销" % name)
        else:
            toast(self.app, "已注销 %s，但落盘失败" % name, "warn")
            self.app.set_status("租户 %s 已注销；落盘失败，重启后会回来" % name)

    # ── 动作：fabric 编排预演 ──────────────────────────────────────
    def fill_loopback_template(self):
        """把识别到的 spine/leaf 列成模板——用户只填 IP，不用背设备名。"""
        fabric = self._fabric or detect_fabric(self.app.controller_store.graph,
                                               self.app.controller_store.inventory)
        names = list(fabric.get("spines") or []) + list(fabric.get("leaves") or [])
        self._set_text(self.txt_lb, "\n".join("%s=" % n for n in names))

    def _parse_loopbacks(self, text: str) -> dict:
        out: dict = {}
        for line in str(text or "").splitlines():
            line = line.strip()
            if not line or "=" not in line:
                continue
            name, ip = line.split("=", 1)
            name, ip = name.strip(), ip.strip()
            if name and ip:
                out[name] = ip
        return out

    def preview_fabric(self):
        """跨设备编排预演：只编译，不连设备、不写盘。"""
        store = self.app.controller_store
        name = self.mb_tenant.cget("text").strip()
        tenant = self.registry.get(name)
        if tenant is None:
            messagebox.showwarning(tr("编排预演"), tr("先选一个已登记的租户"))
            return
        fabric = self._fabric or detect_fabric(store.graph, store.inventory)
        params = {
            "asn": self.var_asn.get().strip(),
            "gateway": self.var_gw.get().strip(),
            "prefix": self.var_prefix.get().strip(),
            "loopbacks": self._parse_loopbacks(self.txt_lb.get("1.0", tk.END)),
        }
        vlan = self.var_plan_vlan.get().strip()
        if vlan:
            params["vlan_id"] = vlan
        devices = {d.display_name: d for d in store.inventory.devices}
        try:
            plan = plan_tenant(fabric, tenant, params, devices, store.compiler,
                                registry=self.registry)
        except Exception as exc:          # noqa: BLE001 编排失败要如实报出来
            self._set_text(self.txt_fplan, "编排预演失败：%s" % exc)
            messagebox.showwarning(tr("编排预演"), "预演失败：%s" % exc)
            return

        lines = ["结论：%s" % (tr("通过") if plan["ok"] else tr("未通过")),
                 "租户：%s（VNI %s）" % (tenant.name, tenant.vni),
                 "fabric：leaf %d 台、spine %d 台"
                 % (len(plan["fabric"]["leaves"]), len(plan["fabric"]["spines"])),
                 ""]
        lines.append(tr("一致性校验："))
        for c in plan["checks"]:
            lines.append("  %s %s — %s" % ("✓" if c["ok"] else "✖",
                                          c["name"], c["detail"]))
        if plan["errors"]:
            lines.append("")
            lines.append(tr("缺参数 / 错误："))
            lines += ["  · %s" % e for e in plan["errors"]]
        if plan["compile_errors"]:
            lines.append("")
            lines.append(tr("编译错误："))
            lines += ["  · %s" % e for e in plan["compile_errors"]]
        if plan["skipped"]:
            lines.append("")
            lines.append(tr("跳过："))
            lines += ["  · %s" % s for s in plan["skipped"]]
        lines.append("")
        lines.append("命令（共 %d 条，来自 %d 份策略）："
                     % (plan["commands_total"], plan["policy_count"]))
        by_device: dict = {}
        for p in plan["policies"]:
            by_device.setdefault(p["device"], []).extend(p.get("commands") or [])
        for dev in sorted(by_device):
            lines.append("")
            lines.append("[%s]" % dev)
            lines += ["  %s" % c for c in by_device[dev]]
        self._set_text(self.txt_fplan, "\n".join(lines))
        self.app.set_status("编排预演完成：%s（未下发任何命令）" % tenant.name)
