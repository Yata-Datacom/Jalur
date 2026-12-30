"""控制器工作区页面。"""
from __future__ import annotations
from jalur.i18n import tr, trf

import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

from jalur.lib.controller import deploy as deploy_mod
from jalur.lib.controller import intents as intents_mod
from jalur.lib.inventory import VENDORS
from jalur.theme import FONT_MONO, FONT_SMALL, theme
from jalur.widgets import (Page, SectionCard, make_table, page_header, toast,
                               WButton, zebra)


def header(title, desc, page):
    page_header(page, title, desc, tr("控制器 / 意图与策略"))


class ControllerPage(Page):
    """意图控制器（OpenDaylight 思路的极简实现）：

      拓扑页   —— LLDP 自动发现 + 画布可视化
      意图页   —— 表单声明意图 → Dry-Run 预览 → 确认下发 → 审计
      API 页   —— 北向 REST 服务开关（供自动化脚本调用）
    """

    def __init__(self, master, app):
        super().__init__(master, app)
        header(tr("意图与策略"), tr("声明意图，控制器翻译成各厂商命令：默认 Dry-Run，确认后才下发（全程审计）"), self)
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill=tk.BOTH, expand=True, padx=20, pady=(0, 16))
        self._topo_tab()
        self._intent_tab()
        self._catalog_tab()
        self._api_tab()
        self._runs_tab()

    # ────────── 拓扑 ──────────
    def _topo_tab(self):
        tab = tk.Frame(self.nb, bg=theme.bg)
        self.nb.add(tab, text=tr(" 拓扑发现 "))
        card = SectionCard(tab, title=tr("拓扑已迁移到独立工作区"),
                           desc=tr("画布支持缩放/拖拽/节点检查器，链路区分 LLDP 实测与台账来源"))
        card.pack(fill=tk.X, pady=(12, 8))
        row = tk.Frame(card.body, bg=theme.panel)
        row.pack(fill=tk.X)
        WButton(row, text=tr("◈ 打开拓扑工作区"),
                command=lambda: self.app.show("topology")).pack(side=tk.LEFT)
        WButton(row, text=tr("⟳ 立即发现"), command=self.discover).pack(side=tk.LEFT, padx=(8, 0))
        self.var_topo = tk.StringVar(value="")
        tk.Label(card.body, textvariable=self.var_topo, bg=theme.panel,
                 fg=theme.muted, font=("", 9)).pack(anchor="w", pady=(8, 0))

    def discover(self):
        """委托给拓扑工作区（发现逻辑与渲染只有一处实现）。"""
        topo_page = self.app.pages.get("topology")
        if topo_page is None:
            return
        self.app.show("topology")
        if hasattr(topo_page, "discover"):
            topo_page.discover()
        self.var_topo.set(tr("已切到拓扑工作区，发现进度见该页状态栏"))

    # ────────── 意图下发 ──────────
    def _intent_tab(self):
        tab = tk.Frame(self.nb, bg=theme.bg)
        self.nb.add(tab, text=tr(" 意图下发 "))
        self.intent_items = intents_mod.list_intents()

        top = SectionCard(tab, title=tr("声明意图"), desc=tr("意图目录驱动表单；控制器负责翻译成各厂商命令"))
        top.pack(fill=tk.X, pady=(12, 10))
        bar = tk.Frame(top.body, bg=theme.panel)
        bar.pack(fill=tk.X)
        tk.Label(bar, text=tr("意图类型"), bg=theme.panel, fg=theme.muted,
                 font=FONT_SMALL).pack(side=tk.LEFT)
        self.cmb_intent = ttk.Combobox(bar, state="readonly", width=22,
                                       values=[i["title"] for i in self.intent_items])
        self.cmb_intent.current(0)
        self.cmb_intent.pack(side=tk.LEFT, padx=(6, 18))
        self.cmb_intent.bind("<<ComboboxSelected>>", lambda e: self._render_fields())

        tk.Label(bar, text=tr("目标设备"), bg=theme.panel, fg=theme.muted,
                 font=FONT_SMALL).pack(side=tk.LEFT)
        self.cmb_target = ttk.Combobox(bar, state="readonly", width=26)
        self.cmb_target.pack(side=tk.LEFT, padx=(6, 0))

        self.fields_frame = tk.Frame(top.body, bg=theme.panel)
        self.fields_frame.pack(fill=tk.X, pady=(10, 0))

        bottom = SectionCard(tab, title=tr("Dry-Run 计划"), desc=tr("预览绝不连接设备；确认后才真实下发并审计"))
        bottom.pack(fill=tk.BOTH, expand=True)
        btns = tk.Frame(bottom.body, bg=theme.panel)
        btns.pack(fill=tk.X, pady=(0, 8))
        WButton(btns, text=tr("① Dry-Run 预览"), bg=theme.accent,
                command=self.dry_run).pack(side=tk.LEFT)
        self.btn_apply = WButton(btns, text=tr("② 确认下发"), bg=theme.warn, fg=theme.on(theme.warn),
                                 state=tk.DISABLED, command=self.apply)
        self.btn_apply.pack(side=tk.LEFT, padx=(8, 0))
        self.var_intent = tk.StringVar(value="")
        tk.Label(btns, textvariable=self.var_intent, bg=theme.panel, fg=theme.muted,
                 font=FONT_SMALL).pack(side=tk.RIGHT)

        self.preview = tk.Text(bottom.body, bg=theme.code_bg, fg=theme.code_fg, relief=tk.FLAT,
                               font=FONT_MONO, height=14, insertbackground=theme.code_fg,
                               highlightthickness=0, bd=0, padx=10, pady=8)
        self.preview.pack(fill=tk.BOTH, expand=True)
        self.preview.tag_config("dev", foreground=theme.chrome_accent,
                                font=("", 10, "bold"))
        self._render_fields()

    def _current_intent(self):
        title = self.cmb_intent.get()
        return next(i for i in self.intent_items if i["title"] == title)

    def _render_fields(self):
        for w in self.fields_frame.winfo_children():
            w.destroy()
        spec = self._current_intent()
        self.field_vars: dict[str, tk.StringVar] = {}
        for f in spec["fields"]:
            row = tk.Frame(self.fields_frame, bg=theme.panel)
            row.pack(fill=tk.X, pady=2)
            mark = "*" if f["required"] else ""
            tk.Label(row, text=f"{f['label']}{mark}", bg=theme.panel, fg=theme.muted,
                     width=16, anchor="w", font=FONT_SMALL).pack(side=tk.LEFT)
            var = tk.StringVar(value=f["default"] or "")
            self.field_vars[f["name"]] = var
            if f["type"] == "choice":
                w = ttk.Combobox(row, textvariable=var, state="readonly", width=28,
                                 values=[str(c) for c in f["choices"]])
                if f["choices"]:
                    w.current(0)
            else:
                w = tk.Entry(row, textvariable=var, bg=theme.panel, fg=theme.fg,
                             relief=tk.FLAT, width=32, insertbackground=theme.fg,
                             highlightthickness=1, highlightbackground=theme.line,
                             highlightcolor=theme.accent)
            w.pack(side=tk.LEFT, ipady=3, padx=(4, 0))
            if f["hint"]:
                tk.Label(row, text=f["hint"], bg=theme.panel, fg=theme.faint,
                         font=("Microsoft YaHei UI", 8)).pack(side=tk.LEFT, padx=(10, 0))
        # 目标设备下拉
        self.target_map = {f"{d.display_name} ({d.host}) · {VENDORS.get(d.vendor, d.vendor)}": d
                           for d in self.app.inventory.devices}
        self.cmb_target["values"] = [tr("(全部设备)")] + list(self.target_map)
        if self.target_map:
            self.cmb_target.current(0)

    def _target_devices(self):
        sel = self.cmb_target.get()
        if sel.startswith(tr("(全部")):
            return list(self.app.inventory.devices)
        dev = self.target_map.get(sel)
        return [dev] if dev else []

    def _collect(self):
        spec = self._current_intent()
        return {name: var.get() for name, var in self.field_vars.items()} | \
               {"_spec_title": spec["title"]}

    def dry_run(self):
        spec = self._current_intent()
        key = spec["key"]
        intent = {k: v for k, v in self._collect().items() if not k.startswith("_")}
        devices = self._target_devices()
        if not devices:
            messagebox.showinfo(tr("提示"), tr("设备清单为空，请先在「设备清单」页添加"))
            return
        try:
            plan = deploy_mod.dry_run(key, intent, devices)
        except ValueError as e:
            self.preview.delete("1.0", tk.END)
            self.preview.insert(tk.END, trf("✖ 参数错误：{0}", e), "dev")
            toast(self.app, trf("参数错误：{0}", e), "err")
            return
        self._last_plan = (key, intent)
        self.btn_apply.config(state=tk.NORMAL if plan["plan"] else tk.DISABLED)
        self.preview.delete("1.0", tk.END)
        self.preview.insert(tk.END, tr("── Dry-Run 计划（未连接任何设备）──\n"), "dev")
        for entry in plan["plan"]:
            self.preview.insert(tk.END, f"\n■ {entry['device']} ({entry['vendor']})\n", "dev")
            for c in entry["commands"]:
                self.preview.insert(tk.END, f"   {c}\n")
        for s in plan["skipped"]:
            self.preview.insert(tk.END, trf("\n⚠ 跳过 {0}\n", s))
        # 同时生成生命周期档案：Dry-Run 就是"已预演"，下一步可直接下发/校验/回滚
        try:
            runs = self.app.controller_store.lifecycle.create(key, intent, devices)
            for run in runs:
                self.app.controller_store.lifecycle.plan(run)
            self._runs_refresh()
            self.var_intent.set(trf("计划覆盖 {0} 台设备 · 已生成 {1} 条运行档案（见「运行档案」页）", len(plan['plan']), len(runs)))
        except Exception as exc:      # noqa: BLE001  档案失败不影响预览
            self.var_intent.set(trf("计划覆盖 {0} 台设备（档案生成失败：{1}）", len(plan['plan']), exc))

    def apply(self):
        if not getattr(self, "_last_plan", None):
            messagebox.showinfo(tr("提示"), tr("请先执行 Dry-Run 预览"))
            return
        key, intent = self._last_plan
        devices = self._target_devices()
        if not messagebox.askyesno(
                tr("确认下发"), tr("即将通过 SSH 真实下发以上命令。\n请确认已审阅 Dry-Run 预览。继续？")):
            return
        self.btn_apply.config(state=tk.DISABLED)
        self.var_intent.set(tr("下发中…"))

        def worker():
            result = deploy_mod.apply(key, intent, devices, progress=self._apply_progress)
            self.app.post_ui(lambda: self._apply_done(result))

        threading.Thread(target=worker, daemon=True).start()

    def _apply_progress(self, done, total):
        self.app.post_ui(lambda: self.var_intent.set(trf("下发中… {0}/{1}", done, total)))

    def _apply_done(self, result):
        self.btn_apply.config(state=tk.NORMAL)
        ok = sum(1 for r in result["results"] if r["status"] == "OK")
        warn = sum(1 for r in result["results"] if r["status"] == "WARNING")
        fail = sum(1 for r in result["results"] if r["status"] == "FAILED")
        self.var_intent.set(trf("下发完成：OK {0} · 警告 {1} · 失败 {2}", ok, warn, fail))
        toast(self.app, trf("意图下发完成：成功 {0} / 警告 {1} / 失败 {2}", ok, warn, fail),
              "ok" if fail == 0 and warn == 0 else "warn")
        self.preview.insert(tk.END, tr("\n── 下发结果 ──\n"), "dev")
        for r in result["results"]:
            mark = {"OK": "✓", "WARNING": "⚠", "FAILED": "✗"}.get(r["status"], "·")
            self.preview.insert(tk.END, f"{mark} {r['device']} → {r['status']}")
            if r["error"]:
                self.preview.insert(tk.END, f"  {r['error']}")
            self.preview.insert(tk.END, "\n")
        self.preview.see(tk.END)

    # ────────── REST API ──────────
    # ────────── 意图目录（D） ──────────
    def _catalog_tab(self):
        """把 sdn/catalog.py 的参数化意图接到界面：选条目 → 填参 → 生成命令（不下发）。"""
        from jalur.sdn.catalog import CATALOG

        tab = tk.Frame(self.nb, bg=theme.bg)
        self.nb.add(tab, text=tr("意图目录"))
        bar = tk.Frame(tab, bg=theme.bg)
        bar.pack(fill=tk.X, padx=12, pady=(8, 4))
        tk.Label(bar, text=tr("意图"), bg=theme.bg, fg=theme.muted,
                 font=FONT_SMALL).pack(side=tk.LEFT)
        self._catalog_entries = CATALOG
        self.cmb_catalog = ttk.Combobox(
            bar, state="readonly", width=24, font=FONT_SMALL,
            values=[f"{e.title}（{e.risk}）" for e in CATALOG])
        self.cmb_catalog.pack(side=tk.LEFT, padx=(6, 10))
        self.cmb_catalog.bind("<<ComboboxSelected>>", lambda _e: self._catalog_params())
        tk.Label(bar, text=tr("厂商"), bg=theme.bg, fg=theme.muted,
                 font=FONT_SMALL).pack(side=tk.LEFT)
        self.var_catalog_vendor = tk.StringVar(value="huawei")
        ttk.Combobox(bar, textvariable=self.var_catalog_vendor, state="readonly",
                     width=10, font=FONT_SMALL,
                     values=["huawei", "h3c", "cisco", "ruijie"]).pack(side=tk.LEFT, padx=(6, 10))
        WButton(bar, text=tr("生成命令"), command=self._catalog_preview).pack(side=tk.LEFT, padx=(0, 8))
        WButton(bar, text=tr("提交到运行档案"), command=self._catalog_adopt).pack(side=tk.LEFT)

        self._param_frame = tk.Frame(tab, bg=theme.bg)
        self._param_frame.pack(fill=tk.X, padx=12, pady=4)
        self._param_vars: dict[str, tk.StringVar] = {}
        tk.Label(tab, text=tr("预演结果（只生成命令，不下发；确认后再走「意图下发」）"),
                 bg=theme.bg, fg=theme.faint, font=FONT_SMALL,
                 anchor="w").pack(fill=tk.X, padx=12)
        self.txt_catalog = tk.Text(tab, height=12, font=FONT_MONO, bg=theme.panel_alt,
                                   fg=theme.fg, relief=tk.FLAT, wrap=tk.NONE,
                                   highlightthickness=1, highlightbackground=theme.line)
        self.txt_catalog.pack(fill=tk.BOTH, expand=True, padx=12, pady=(4, 12))
        self._catalog_params()

    def _catalog_entry(self):
        index = self.cmb_catalog.current()
        if index < 0:
            index = 0
            self.cmb_catalog.current(0)
        return self._catalog_entries[index]

    def _catalog_params(self):
        """按所选意图重建参数输入框（必填项标 *）。"""
        for child in self._param_frame.winfo_children():
            child.destroy()
        self._param_vars = {}
        entry = self._catalog_entry()
        for param in entry.params:
            row = tk.Frame(self._param_frame, bg=theme.bg)
            row.pack(fill=tk.X, pady=2)
            label = f"{param.label}{'*' if param.required else ''}"
            tk.Label(row, text=label, width=16, anchor="w", bg=theme.bg,
                     fg=theme.muted, font=FONT_SMALL).pack(side=tk.LEFT)
            var = tk.StringVar(value=param.default)
            self._param_vars[param.name] = var
            tk.Entry(row, textvariable=var, width=28, font=FONT_SMALL,
                     bg=theme.panel_alt, fg=theme.fg, relief=tk.FLAT,
                     highlightthickness=1,
                     highlightbackground=theme.line).pack(side=tk.LEFT)

    def _catalog_adopt(self):
        """把当前目录意图收进生命周期：按每台设备的厂商生成 Policy，进入 compiled。"""
        import uuid

        from jalur.sdn.catalog import build_commands
        from jalur.sdn.policy import Policy

        entry = self._catalog_entry()
        params = {name: var.get() for name, var in self._param_vars.items()}
        devices = list(self.app.inventory.devices)
        if not devices:
            toast(self.app, tr("设备清单为空，先添加设备或载入演示数据"), "info")
            return
        policies, failed = [], []
        for device in devices:
            vendor = getattr(device, "vendor", "huawei") or "huawei"
            try:
                plan = build_commands(entry.key, params, vendor)
            except ValueError as exc:
                failed.append(f"{device.host}: {exc}")
                continue
            policies.append(Policy(
                id=uuid.uuid4().hex[:12], intent_key=f"catalog:{entry.key}",
                intent_title=entry.title, params=dict(params),
                device=getattr(device, "display_name", "") or device.host,
                host=device.host, vendor=vendor,
                commands=tuple(plan["commands"]), risk=plan["risk"]))
        if not policies:
            toast(self.app, failed[0] if failed else tr("没有可下发的设备"), "warn")
            return
        runs = self.app.controller_store.lifecycle.adopt(
            policies, intent_title=trf("意图目录 / {0}", entry.title))
        if hasattr(self, "_runs_refresh"):
            try:
                self._runs_refresh()
            except Exception:      # noqa: BLE001
                pass
        toast(self.app, trf("已加入运行档案：{0} 台（等待预演）", len(runs)), "ok")
        if failed:
            toast(self.app, trf("{0} 台生成失败：{1}", len(failed), failed[0]), "warn")

    def _catalog_preview(self):
        from jalur.sdn.catalog import build_commands

        entry = self._catalog_entry()
        params = {name: var.get() for name, var in self._param_vars.items()}
        try:
            plan = build_commands(entry.key, params, self.var_catalog_vendor.get())
        except ValueError as exc:
            toast(self.app, str(exc), "warn")
            return
        lines = [tr("# 命令"), *plan["commands"], ""]
        if plan["reverse"]:
            lines += [tr("# 反向（可安全回滚）"), *plan["reverse"], ""]
        else:
            lines += [tr("# 反向：无（旧值未知，生命周期会判 rollback_blocked）"), ""]
        lines.append(trf("# 风险等级：{0}", plan['risk']))
        self.txt_catalog.delete("1.0", tk.END)
        self.txt_catalog.insert("1.0", "\n".join(lines))
    def _api_tab(self):
        tab = tk.Frame(self.nb, bg=theme.bg)
        self.nb.add(tab, text=" REST API ")

        card = SectionCard(tab, title=tr("北向接口"),
                           desc=tr("v1 面向脚本化既有功能，v2 是控制器语义接口（拓扑/事件/策略）"))
        card.pack(fill=tk.BOTH, expand=True, pady=(12, 10))
        info = (
            tr("v2 控制器接口\n  GET  /api/v2/health              健康与统计\n  GET  /api/v2/topology            控制器图（节点/链路）\n  GET  /api/v2/events?limit=50     事件流\n  GET  /api/v2/policies            已编译策略\n  GET  /api/v2/southbound          南向适配器与能力位\n  POST /api/v2/policies/compile    意图 → 策略（不连设备）\n  POST /api/v2/topology/sync       设备清单 → 图\n\nv1 兼容接口\n  GET  /api/devices · /api/intents · /api/topology\n  POST /api/dry-run · /api/apply（需 \"confirm\": true）\n\n示例\n  curl http://127.0.0.1:8899/api/v2/snapshot\n  curl -X POST http://127.0.0.1:8899/api/v2/policies/compile \\\n       -H \"Content-Type: application/json\" \\\n       -d '{\"intent_key\":\"vlan_deploy\",\"params\":{\"vlans\":\"10,20\"}}'\n"))
        tk.Label(card.body, text=info, bg=theme.panel, fg=theme.fg, font=FONT_MONO,
                 justify="left").pack(anchor="w")
        row = tk.Frame(card.body, bg=theme.panel)
        row.pack(fill=tk.X, pady=(10, 0))
        self.var_api = tk.StringVar(value=tr("API 服务未启动"))
        tk.Label(row, textvariable=self.var_api, bg=theme.panel, fg=theme.muted,
                 font=FONT_SMALL).pack(side=tk.LEFT)
        self.btn_api = WButton(row, text=tr("启动 REST 服务"), bg=theme.accent,
                               command=self.toggle_api)
        self.btn_api.pack(side=tk.RIGHT)

        tok = tk.Frame(card.body, bg=theme.panel)
        tok.pack(fill=tk.X, pady=(10, 0))
        tk.Label(tok, text="API Token", bg=theme.panel, fg=theme.muted,
                 font=FONT_SMALL).pack(side=tk.LEFT)
        self.var_token = tk.StringVar(value="")
        tk.Label(tok, textvariable=self.var_token, bg=theme.panel_alt, fg=theme.fg,
                 font=FONT_MONO, padx=8, pady=2).pack(side=tk.LEFT, padx=(8, 8))
        WButton(tok, text=tr("复制"), command=self.copy_token).pack(side=tk.LEFT, padx=(0, 6))
        WButton(tok, text=tr("轮换"), command=self.rotate_token).pack(side=tk.LEFT)
        tk.Label(tok, text=tr("除 /health 外，v2 请求都要带 Authorization: Bearer <token>"),
                 bg=theme.panel, fg=theme.faint, font=FONT_SMALL).pack(side=tk.RIGHT)
        self._refresh_token()

        audit = SectionCard(tab, title=tr("下发审计"), desc=tr("最近 30 条，新在上（不含密码）"))
        audit.pack(fill=tk.X)
        self.audit_text = tk.Text(audit.body, bg=theme.panel_alt, fg=theme.muted,
                                  relief=tk.FLAT, font=FONT_MONO, height=6,
                                  highlightthickness=0, bd=0, padx=8, pady=6)
        self.audit_text.pack(fill=tk.X)

    def _refresh_token(self):
        auth = getattr(self.app, "api_auth", None)
        self.var_token.set(auth.masked() if auth is not None else "（disabled）")

    def copy_token(self):
        auth = getattr(self.app, "api_auth", None)
        if auth is None:
            return
        self.app.clipboard_clear()
        self.app.clipboard_append(auth.token)
        toast(self.app, tr("API token 已复制到剪贴板"), "ok")

    def rotate_token(self):
        self.app.rotate_api_token()
        self._refresh_token()
        toast(self.app, tr("API token 已轮换：旧 token 立即失效"), "ok")

    def toggle_api(self):
        if self.app.controller_api.running:
            self.app.controller_api.stop()
            self.var_api.set(tr("API 服务未启动"))
            self.btn_api.config(text=tr("启动 REST 服务"), bg=theme.accent)
        else:
            self.app.controller_api.start()
            self.var_api.set(trf("API 运行中：http://127.0.0.1:{0}", self.app.controller_api.port))
            self.btn_api.config(text=tr("停止 REST 服务"), bg=theme.err)

    def refresh_audit(self):
        """把最近审计记录展示（最新 30 条，新在上）。"""
        entries = deploy_mod.audit_tail(30)
        box = getattr(self, "audit_text", None)
        if box is None:
            return
        box.delete("1.0", tk.END)
        for e in reversed(entries):
            box.insert(tk.END,
                       f"{e.get('time', '')}  {e.get('action', '')}  {e.get('intent', '')}  "
                       f"{e.get('device', e.get('skipped', ''))}  → {e.get('status', '')}\n")
        if not entries:
            box.insert(tk.END, tr("（暂无审计记录）"))

    # ────────── 运行档案（意图生命周期 GUI）──────────
    STATE_TEXT = {
        "compiled": tr("已编译"), "planned": tr("已预演"), "approved": tr("已批准"),
        "deploying": tr("下发中"), "deployed": tr("已下发"), "verified": tr("✓ 已校验"),
        "failed": tr("✖ 失败"), "rolled_back": tr("↩ 已回滚"), "rollback_blocked": tr("⚠ 不可回滚"),
    }
    STATE_TAG = {
        "verified": "ok", "rolled_back": "muted", "failed": "err",
        "rollback_blocked": "warn", "deploying": "warn", "deployed": "info",
    }

    def _runs_tab(self):
        tab = tk.Frame(self.nb, bg=theme.bg)
        self.nb.add(tab, text=tr(" 运行档案 "))

        card = SectionCard(tab, title=tr("意图运行档案"),
                           desc=tr("Dry-Run 即生成档案；下发 / 校验 / 回滚都在本页完成"))
        card.pack(fill=tk.BOTH, expand=True, pady=(12, 10))
        wrap, self.runs_tree = make_table(
            card.body,
            columns=["id", "device", "vendor", "state", "cmds", "risk", "reverse", "time"],
            headings={"id": tr("档案号"), "device": tr("设备"), "vendor": tr("厂商"),
                      "state": tr("状态"), "cmds": tr("命令"), "risk": tr("风险"),
                      "reverse": tr("回滚"), "time": tr("更新时间")},
            widths={"id": 90, "device": 140, "vendor": 90, "state": 90,
                    "cmds": 50, "risk": 60, "reverse": 90, "time": 140},
            height=10)
        wrap.pack(fill=tk.BOTH, expand=True)
        self.runs_tree.tag_configure("ok", foreground=theme.ok)
        self.runs_tree.tag_configure("warn", foreground=theme.warn)
        self.runs_tree.tag_configure("err", foreground=theme.err)
        self.runs_tree.tag_configure("muted", foreground=theme.muted)
        self.runs_tree.tag_configure("info", foreground=theme.accent)
        self.runs_tree.bind("<<TreeviewSelect>>", lambda _e: self._render_run_detail())

        btns = tk.Frame(card.body, bg=theme.panel)
        btns.pack(fill=tk.X, pady=(8, 0))
        self.btn_run_deploy = WButton(btns, text=tr("② 下发"), bg=theme.accent,
                                      command=lambda: self._run_action("deploy"))
        self.btn_run_deploy.pack(side=tk.LEFT, padx=(0, 6))
        self.btn_run_verify = WButton(btns, text=tr("③ 校验"),
                                      command=lambda: self._run_action("verify"))
        self.btn_run_verify.pack(side=tk.LEFT, padx=(0, 6))
        self.btn_run_rollback = WButton(btns, text=tr("↩ 回滚"),
                                        command=lambda: self._run_action("rollback"))
        self.btn_run_rollback.pack(side=tk.LEFT, padx=(0, 6))
        WButton(btns, text=tr("刷新"), command=self._runs_refresh).pack(side=tk.LEFT)
        self.var_run = tk.StringVar(value=tr("尚未创建运行档案"))
        tk.Label(btns, textvariable=self.var_run, bg=theme.panel, fg=theme.muted,
                 font=FONT_SMALL).pack(side=tk.RIGHT)

        detail_card = SectionCard(tab, title=tr("档案详情"), desc=tr("状态历史 / 检查项 / 反向命令"))
        detail_card.pack(fill=tk.BOTH, expand=True)
        self.run_detail = tk.Text(detail_card.body, height=8, bg=theme.panel_alt,
                                  fg=theme.fg, relief=tk.FLAT, font=FONT_MONO,
                                  highlightthickness=0, bd=0, padx=8, pady=6, wrap="word")
        self.run_detail.pack(fill=tk.BOTH, expand=True)
        self._runs_refresh()

    def _runs_refresh(self):
        lifecycle = getattr(self.app.controller_store, "lifecycle", None)
        if lifecycle is None or not hasattr(self, "runs_tree"):
            return
        runs = lifecycle.recent(50)
        self.runs_tree.delete(*self.runs_tree.get_children())
        for index, run in enumerate(runs):
            policy = run.policy
            iid = run.id
            if not iid:
                continue
            self.runs_tree.insert("", "end", iid=iid, values=(
                iid, run.device, getattr(policy, "vendor", ""),
                self.STATE_TEXT.get(run.state, run.state),
                len(getattr(policy, "commands", ())),
                getattr(policy, "risk", "low"),
                tr("可回滚") if run.can_rollback else tr("不可回滚"),
                time.strftime("%H:%M:%S", time.localtime(run.updated))))
            tag = self.STATE_TAG.get(run.state)
            if tag:
                self.runs_tree.item(iid, tags=(tag,))
            zebra(self.runs_tree, iid, index)
        self.var_run.set(trf("{0} 条运行档案", len(runs)) if runs else tr("尚未创建运行档案（先在「意图下发」做 Dry-Run）"))
        self._render_run_detail()

    def on_show(self):
        """R2 联动：从时间线跳来时切到运行档案并定位该档案（run_id 即行 iid）。"""
        focus = getattr(self.app, "pending_focus", None)
        if not focus or focus.get("key") != "controller":
            return
        self.app.pending_focus = None
        run_id = (focus.get("payload") or {}).get("run_id")
        if not run_id:
            return
        self.nb.select(3)               # 运行档案 tab
        self._runs_refresh()
        if self.runs_tree.exists(str(run_id)):
            self.runs_tree.selection_set(str(run_id))
            self.runs_tree.see(str(run_id))
            self._render_run_detail()

    def _selected_run(self):
        selection = self.runs_tree.selection()
        if not selection:
            return None
        return self.app.controller_store.lifecycle.get(selection[0])

    def _render_run_detail(self):
        box = getattr(self, "run_detail", None)
        if box is None:
            return
        box.delete("1.0", tk.END)
        run = self._selected_run()
        if run is None:
            box.insert(tk.END, tr("在上表选择一条档案查看详情。\n\n流程：Dry-Run（生成档案）→ 下发 → 校验 →（必要时）回滚"))
            return
        policy = run.policy
        box.insert(tk.END, trf("档案 {0} · {1}（{2}）\n", run.id, run.device, getattr(policy, 'vendor', '')))
        box.insert(tk.END, trf("意图：{0}  风险：{1}  状态：{2}\n", getattr(policy, 'intent_title', ''), getattr(policy, 'risk', 'low'), self.STATE_TEXT.get(run.state, run.state)))
        box.insert(tk.END, trf("命令（{0} 条）：\n", len(getattr(policy, 'commands', ()))))
        for command in getattr(policy, "commands", ()):
            box.insert(tk.END, f"  {command}\n")
        if run.reverse:
            box.insert(tk.END, trf("反向命令（{0} 条）：\n", len(run.reverse)))
            for command in run.reverse:
                box.insert(tk.END, f"  {command}\n")
        else:
            box.insert(tk.END, trf("回滚策略：{0}\n", run.reverse_reason or '未登记'))
        if run.checks:
            box.insert(tk.END, tr("检查项：\n"))
            for check in run.checks:
                mark = "✓" if check.get("ok") else "✖"
                box.insert(tk.END, f"  {mark} {check.get('name')}: {check.get('detail')}\n")
        box.insert(tk.END, tr("状态历史：\n"))
        for state, ts, note in run.history:
            box.insert(tk.END, f"  {time.strftime('%H:%M:%S', time.localtime(ts))}  "
                               f"{self.STATE_TEXT.get(state, state)}  {note}\n")
        if run.error:
            box.insert(tk.END, trf("错误：{0}\n", run.error))

    def _run_action(self, action: str):
        run = self._selected_run()
        if run is None:
            messagebox.showinfo(tr("提示"), tr("请先在上表选择一条运行档案"))
            return
        if action == "deploy" and run.state not in ("planned", "failed"):
            messagebox.showinfo(tr("提示"), trf("当前状态 {0} 不能下发；请在「意图下发」重新 Dry-Run", self.STATE_TEXT.get(run.state, run.state)))
            return
        if action == "rollback" and not run.can_rollback:
            messagebox.showwarning(tr("不可回滚"), run.reverse_reason or tr("该意图没有安全的反向命令"))
            return
        lifecycle = self.app.controller_store.lifecycle
        self.var_run.set(trf("{0} 执行中…", action))

        def worker():
            try:
                if action == "deploy":
                    result = lifecycle.deploy(run)
                elif action == "verify":
                    result = lifecycle.verify(run)
                else:
                    result = lifecycle.rollback(run)
            except Exception as exc:      # noqa: BLE001
                result = {"ok": False, "error": str(exc)}
            self.app.post_ui(lambda: self._run_done(action, result))

        self.app.set_status(trf("正在 {0}：{1}", action, run.device))
        threading.Thread(target=worker, daemon=True).start()

    def _run_done(self, action: str, result: dict):
        self._runs_refresh()
        ok = result.get("ok")
        state = self.STATE_TEXT.get(self._selected_run().state if self._selected_run() else "", "?")
        status = tr("完成") if ok else tr("失败")
        self.app.set_status(trf("{0} {1} · {2}", action, status, state))
        toast(self.app, trf("{0} {1}：{2}", action, tr("成功") if ok else tr("失败"), state),
              "ok" if ok else "err")
        if not ok and result.get("error"):
            messagebox.showwarning(trf("{0} 失败", action), str(result["error"])[:500])

