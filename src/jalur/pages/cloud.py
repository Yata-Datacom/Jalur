"""cloud.py — 云侧接入工作区（云网融合 M3 的图形入口）。

REST 早就有了 /api/v2/cloud/*，但界面里看不见——"云网融合"如果不落在
屏幕上，就只是又一组接口。

本页只做三件事：
  * 管理云侧端点（K8s / OpenStack）：地址、凭据（加密后落盘）、CA 等；
  * **只读**拉取云侧网段（K8s 的 service 地址、OpenStack 的 subnet）；
  * 把云侧网段与租户地址池做**重叠比对**——配置都对但路由黑洞的元凶。

三条红线都还在：
  * 云侧只读：没有写云侧的按钮，也没有从云侧下发配置的按钮；
  * 缺参数就报错，不猜默认值；
  * 预演/比对不改任何状态。
"""
from __future__ import annotations
from jalur.i18n import tr, trf

import threading
import tkinter as tk
from tkinter import messagebox

from jalur.sdn.cloud import (CloudEndpoint, CloudError, build_adapter,
                                 compare_overlaps, protect_secret)
from jalur.theme import FONT_MONO, FONT_SMALL, theme
from jalur.widgets import (DataTable, Page, ScrollFrame, SectionCard, StatTile,
                               WButton, page_header, toast)

KINDS = (("k8s", "Kubernetes"), ("openstack", "OpenStack"))


class CloudPage(Page):
    """云侧端点管理 + 只读拉取 + 与租户地址池的重叠比对。"""

    def __init__(self, master, app):
        super().__init__(master, app)
        page_header(self, tr("云侧接入"),
                    tr("只读拉取云侧网段，与租户地址池做重叠比对"),
                    tr("云网融合 / 云侧"))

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
        self.tile_endpoints = StatTile(kpi, tr("云侧端点"), "0", tr("已配置的接入点"), tone="accent")
        self.tile_networks = StatTile(kpi, tr("云侧网段"), "0", tr("只读拉取到的地址"), tone="info")
        self.tile_overlap = StatTile(kpi, tr("与租户重叠"), "0", tr("地址池撞车的条数"), tone="ok")
        self.tile_last = StatTile(kpi, tr("上次拉取"), "—", tr("本会话最近一次"), tone="info")
        for i, tile in enumerate((self.tile_endpoints, self.tile_networks,
                                  self.tile_overlap, self.tile_last)):
            tile.grid(row=0, column=i, sticky="ew",
                      padx=(0, 10) if i < 3 else (0, 0))

        # ── 左列：端点清单 + 端点表单 ──
        left = tk.Frame(body, bg=theme.bg)
        left.grid(row=1, column=0, sticky="nsew", padx=(0, 10))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=1)

        list_card = SectionCard(left, title=tr("云侧端点"),
                                 desc=tr("凭据加密后单独存一份文件，不进控制器状态"))
        list_card.grid(row=0, column=0, sticky="nsew")
        WButton(list_card.actions, text=tr("刷新"),
                command=self.refresh).pack(side=tk.LEFT)
        WButton(list_card.actions, text=tr("删除选中"),
                command=self.remove_endpoint).pack(side=tk.LEFT, padx=(6, 0))
        cols = ("name", "kind", "url", "state")
        heads = {"name": tr("端点"), "kind": tr("类型"), "url": tr("地址"), "state": tr("状态")}
        self.table = DataTable(list_card.body, list(cols), heads,
                               {"name": 80, "kind": 66, "url": 190, "state": 56},
                               height=4)
        self.table.pack(fill=tk.BOTH, expand=True)
        self.tree = self.table.tree
        self.tree.tag_configure("ok", foreground=theme.ok)
        self.tree.tag_configure("err", foreground=theme.err)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        form_card = SectionCard(left, title=tr("端点配置"),
                                desc=tr("K8s 用 Bearer token；OpenStack 用用户名 + 密码"))
        form_card.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        self.var_name = tk.StringVar()
        self.var_url = tk.StringVar()
        self.var_secret = tk.StringVar()
        self.var_username = tk.StringVar()
        self.var_project = tk.StringVar()
        self.var_domain = tk.StringVar()
        self.var_region = tk.StringVar()
        self.var_ca = tk.StringVar()
        self.var_verify = tk.BooleanVar(value=True)
        self.var_incluster = tk.BooleanVar(value=False)
        self.kind = tk.StringVar(value="k8s")

        row = tk.Frame(form_card.body, bg=theme.panel)
        row.pack(fill=tk.X, pady=(6, 0))
        tk.Label(row, text=tr("类型"), width=8, anchor="w", bg=theme.panel,
                 fg=theme.muted, font=FONT_SMALL).pack(side=tk.LEFT)
        self.mb_kind = tk.Menubutton(row, text="Kubernetes", bg=theme.panel_alt,
                                     fg=theme.fg, relief=tk.FLAT,
                                     highlightthickness=0, cursor="hand2",
                                     font=FONT_SMALL)
        self.kind_menu = tk.Menu(self.mb_kind, tearoff=0, font=FONT_SMALL)
        self.mb_kind["menu"] = self.kind_menu
        for key, label in KINDS:
            self.kind_menu.add_command(label=label,
                                        command=lambda k=key, lab=label:
                                        self._set_kind(k, lab))
        self.mb_kind.pack(side=tk.LEFT, ipady=2, padx=(0, 8))

        self._field(form_card.body, tr("端点名"), self.var_name, tr("必填，唯一"))
        self._field(form_card.body, tr("访问地址"), self.var_url,
                    tr("https://… 或 http://…/v3"))
        self._field(form_card.body, tr("凭据"), self.var_secret,
                    tr("token / 密码（留空表示不改）"), secret=True)
        self._field(form_card.body, tr("用户名"), self.var_username, "OpenStack")
        self._field(form_card.body, tr("项目"), self.var_project, "OpenStack")
        self._field(form_card.body, tr("域"), self.var_domain, tr("默认 Default"))
        self._field(form_card.body, tr("区域"), self.var_region, "OpenStack")
        self._field(form_card.body, tr("CA 文件"), self.var_ca, tr("自签证书时指定"))

        checks = tk.Frame(form_card.body, bg=theme.panel)
        checks.pack(fill=tk.X, pady=(8, 0))
        tk.Checkbutton(checks, text=tr("校验证书"), variable=self.var_verify,
                       bg=theme.panel, fg=theme.fg, selectcolor=theme.panel,
                       activebackground=theme.panel, activeforeground=theme.fg,
                       font=FONT_SMALL).pack(side=tk.LEFT)
        tk.Checkbutton(checks, text=tr("in-cluster（读 SA token）"),
                       variable=self.var_incluster, bg=theme.panel, fg=theme.fg,
                       selectcolor=theme.panel, activebackground=theme.panel,
                       activeforeground=theme.fg, font=FONT_SMALL).pack(
            side=tk.LEFT, padx=(12, 0))

        btns = tk.Frame(form_card.body, bg=theme.panel)
        btns.pack(fill=tk.X, pady=(10, 0))
        WButton(btns, text=tr("保存端点"), bg=theme.accent,
                command=self.save_endpoint).pack(side=tk.LEFT)
        WButton(btns, text=tr("拉取云侧网段"),
                command=self.pull).pack(side=tk.LEFT, padx=(6, 0))
        WButton(btns, text=tr("拉取并比对租户重叠"),
                command=self.pull_and_compare).pack(side=tk.LEFT, padx=(6, 0))

        # ── 右列：云侧网段 + 与租户的重叠 ──
        right = tk.Frame(body, bg=theme.bg)
        right.grid(row=1, column=1, sticky="nsew", padx=(10, 0))
        right.columnconfigure(0, weight=1)
        right.rowconfigure(2, weight=1)

        net_card = SectionCard(right, title=tr("云侧网段（只读）"),
                               desc=tr("K8s service 地址 / OpenStack subnet"))
        net_card.grid(row=0, column=0, sticky="ew")
        self.table_net = DataTable(net_card.body, ["name", "kind", "cidr", "detail"],
                                   {"name": tr("云侧对象"), "kind": tr("类型"), "cidr": tr("地址段"),
                                    "detail": tr("说明")},
                                   {"name": 150, "kind": 72, "cidr": 118, "detail": 150},
                                   height=5)
        self.table_net.pack(fill=tk.BOTH, expand=True)
        self.tree_net = self.table_net.tree
        self.tree_net.tag_configure("ok", foreground=theme.ok)
        self.tree_net.tag_configure("err", foreground=theme.err)

        cmp_card = SectionCard(right, title=tr("与租户地址池的重叠"),
                               desc=tr("撞车 = 配置都对、路由却黑洞"))
        cmp_card.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        self.table_cmp = DataTable(cmp_card.body, ["tenant", "pool", "cloud", "cidr"],
                                   {"tenant": tr("租户"), "pool": tr("租户网段"),
                                    "cloud": tr("云侧对象"), "cidr": tr("云侧地址段")},
                                   {"tenant": 90, "pool": 118, "cloud": 150, "cidr": 118},
                                   height=5)
        self.table_cmp.pack(fill=tk.BOTH, expand=True)
        self.tree_cmp = self.table_cmp.tree
        self.tree_cmp.tag_configure("err", foreground=theme.err)

        self.txt_note = self._code_text(right, 5)
        self.txt_note.grid(row=2, column=0, sticky="ew", pady=(8, 0))

        self._clouds = []
        self._last_pull = ""
        self.refresh()

    # ── 小工具 ─────────────────────────────────────────────────────
    @property
    def registry(self):
        return self.app.controller_store.cloud

    def _field(self, parent, label: str, var: tk.StringVar, hint: str = "",
               secret: bool = False):
        row = tk.Frame(parent, bg=theme.panel)
        row.pack(fill=tk.X, pady=(6, 0))
        tk.Label(row, text=label, width=8, anchor="w", bg=theme.panel,
                 fg=theme.muted, font=FONT_SMALL).pack(side=tk.LEFT)
        tk.Entry(row, textvariable=var, width=26, bg=theme.panel, fg=theme.fg,
                 relief=tk.FLAT, insertbackground=theme.fg,
                 highlightthickness=1, highlightbackground=theme.line,
                 highlightcolor=theme.accent, font=FONT_MONO,
                 show="*" if secret else "").pack(
            side=tk.LEFT, ipady=3, padx=(0, 8))
        if hint:
            tk.Label(row, text=hint, bg=theme.panel, fg=theme.faint,
                     font=FONT_SMALL).pack(side=tk.LEFT)

    def _code_text(self, parent, height: int) -> tk.Text:
        txt = tk.Text(parent, height=height, bg=theme.code_bg, fg=theme.code_fg,
                      relief=tk.FLAT, font=FONT_MONO, highlightthickness=0,
                      insertbackground=theme.code_fg, wrap="word", padx=10, pady=8)
        txt.config(state=tk.DISABLED)
        return txt

    @staticmethod
    def _set_text(widget: tk.Text, content: str):
        widget.config(state=tk.NORMAL)
        widget.delete("1.0", tk.END)
        widget.insert("1.0", content)
        widget.config(state=tk.DISABLED)

    def _set_kind(self, key: str, label: str):
        self.kind.set(key)
        self.mb_kind.config(text=label)

    # ── 刷新 ───────────────────────────────────────────────────────
    def refresh(self):
        rows, tags = [], []
        for endpoint in self.registry.all():
            rows.append((endpoint.name, endpoint.kind, endpoint.url or "—",
                         tr("已配置") if endpoint.secret or endpoint.incluster else tr("缺凭据")))
            tags.append(("ok",) if (endpoint.secret or endpoint.incluster)
                        else ("err",))
        with self.table.preserve_selection():
            self.table.set_rows(rows, tags)
        self.tile_endpoints.set(str(len(self.registry.all())), tr("已配置的接入点"))

    def _on_select(self, _event=None):
        idx = self.table.selected_indices()
        if not idx:
            return
        rows = self.registry.all()
        if idx[0] >= len(rows):
            return
        endpoint = rows[idx[0]]
        self.var_name.set(endpoint.name)
        self.var_url.set(endpoint.url)
        self.var_username.set(endpoint.username)
        self.var_project.set(endpoint.project)
        self.var_domain.set(endpoint.domain)
        self.var_region.set(endpoint.region)
        self.var_ca.set(endpoint.ca_file)
        self.var_verify.set(endpoint.verify)
        self.var_incluster.set(endpoint.incluster)
        self.var_secret.set("")        # 不回显已保存的凭据
        for key, label in KINDS:
            if key == endpoint.kind:
                self._set_kind(key, label)
        self._set_text(self.txt_note,
                       "已选中端点 %s（凭据不回显；留空保存表示保持原凭据不变）"
                       % endpoint.name)

    # ── 动作：端点配置 ─────────────────────────────────────────────
    def save_endpoint(self):
        name = self.var_name.get().strip()
        if not name:
            messagebox.showwarning(tr("保存端点"), tr("请先填端点名"))
            return
        plain = self.var_secret.get()
        token = ""
        downgrade = ""
        if plain:
            token, downgrade = protect_secret(plain)
        else:
            existing = self.registry.get(name)
            token = existing.secret if existing else ""
        endpoint = CloudEndpoint(
            name=name, kind=self.kind.get(), url=self.var_url.get().strip(),
            secret=token, username=self.var_username.get().strip(),
            project=self.var_project.get().strip(),
            domain=self.var_domain.get().strip(),
            region=self.var_region.get().strip(),
            ca_file=self.var_ca.get().strip(),
            verify=bool(self.var_verify.get()),
            incluster=bool(self.var_incluster.get()))
        try:
            self.registry.upsert(endpoint)
        except ValueError as exc:
            messagebox.showwarning(tr("保存被拒绝"), str(exc))
            return
        if not self.registry.save(self.app.base_dir):
            toast(self.app, "端点 %s 已保存到内存，但落盘失败" % name, "warn")
            self.app.set_status("云侧端点 %s 落盘失败，重启后会丢失" % name)
        else:
            toast(self.app, "云侧端点已保存：%s" % name, "ok")
            self.app.set_status("云侧端点 %s 已保存" % name)
        if downgrade:
            toast(self.app, "凭据未能加密，已按明文保存：%s" % downgrade, "warn")
        self.var_secret.set("")
        self.refresh()

    def remove_endpoint(self):
        idx = self.table.selected_indices()
        if not idx:
            messagebox.showinfo(tr("删除端点"), tr("请先在清单里选中一个端点"))
            return
        rows = self.registry.all()
        if idx[0] >= len(rows):
            return
        name = rows[idx[0]].name
        if not messagebox.askyesno(tr("删除端点"), "确定删除端点 %s？" % name):
            return
        self.registry.remove(name)
        if not self.registry.save(self.app.base_dir):
            toast(self.app, "端点 %s 已从内存移除，但落盘失败" % name, "warn")
            self.app.set_status("云侧端点 %s 落盘失败，重启后会回来" % name)
        else:
            toast(self.app, "端点已删除：%s" % name, "ok")
        self.refresh()

    # ── 动作：只读拉取 ─────────────────────────────────────────────
    def pull(self):
        self._pull(compare=False)

    def pull_and_compare(self):
        self._pull(compare=True)

    def _pull(self, compare: bool):
        idx = self.table.selected_indices()
        if not idx:
            messagebox.showinfo(tr("拉取云侧网段"), tr("请先在清单里选中一个端点"))
            return
        rows = self.registry.all()
        if idx[0] >= len(rows):
            return
        endpoint = rows[idx[0]]
        self.app.set_status("正在只读拉取 %s …" % endpoint.name)

        def worker():
            try:
                adapter = build_adapter(endpoint)
                clouds = adapter.networks()
                warnings = list(getattr(adapter, "warnings", []))
                error = ""
            except CloudError as exc:
                clouds, warnings, error = [], [], str(exc)
            except ValueError as exc:
                clouds, warnings, error = [], [], str(exc)
            self.app.post_ui(lambda: self._pull_done(endpoint, clouds, warnings,
                                                     error, compare))

        threading.Thread(target=worker, daemon=True).start()

    def _pull_done(self, endpoint, clouds, warnings, error, compare):
        if error:
            self._set_text(self.txt_note, "拉取失败：%s" % error)
            toast(self.app, "拉取失败：%s" % error, "warn")
            self.app.set_status("云侧拉取失败：%s" % endpoint.name)
            return
        self._clouds = clouds
        rows = []
        tags = []
        for cloud in clouds:
            rows.append((cloud.name, cloud.kind, cloud.cidr or "—", cloud.detail))
            tags.append(("ok",) if cloud.cidr else ())
        self.table_net.set_rows(rows, tags)
        self.tile_networks.set(str(len(clouds)), tr("只读拉取到的对象"))
        self._last_pull = tr("刚刚")
        self.tile_last.set(self._last_pull, tr("本会话最近一次"))

        lines = ["端点：%s（%s）" % (endpoint.name, endpoint.kind),
                 "拉取到 %d 个云侧对象（只读，未做任何写操作）" % len(clouds)]
        lines += ["  · 告警：%s" % w for w in warnings]

        if compare:
            tenants = self.app.controller_store.tenants.all()
            result = compare_overlaps(tenants, clouds)
            self._fill_compare(result)
            lines.append("")
            lines.append("重叠比对：%d 条（比较了 %d 组网段）"
                         % (result["overlaps"], result["comparisons"]))
            if result["overlaps"]:
                names = sorted({r["tenant"] for r in result["rows"]})
                lines.append("重叠的租户：%s（两边配置都对，但路由会黑洞）"
                             % "、".join(names))
            else:
                lines.append(tr("没有重叠：租户地址池与云侧网段互不相交"))
            if result["skipped_invalid"]:
                lines.append("跳过 %d 个非法网段（不算重叠）" % result["skipped_invalid"])
            self.tile_overlap.set(str(result["overlaps"]), tr("地址池撞车的条数"),
                                  tone="err" if result["overlaps"] else "ok")
        self._set_text(self.txt_note, "\n".join(lines))
        toast(self.app, "已拉取 %s：%d 个云侧对象" % (endpoint.name, len(clouds)), "ok")
        self.app.set_status("云侧拉取完成：%s（%d 个对象）" % (endpoint.name, len(clouds)))

    def _fill_compare(self, result: dict):
        rows = []
        tags = []
        for row in result.get("rows") or []:
            rows.append((row["tenant"], row["tenant_cidr"], row["cloud"], row["cloud_cidr"]))
            tags.append(("err",))
        self.table_cmp.set_rows(rows, tags)
