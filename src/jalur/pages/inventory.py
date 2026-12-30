"""设备清单工作区页面（资源列表标杆：Drawer 编辑 + 状态 Tag + 批量操作浮层）。"""
from __future__ import annotations
from jalur.i18n import tr, trf

import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from jalur.lib import portscan, secrets as sec
from jalur.lib.errors import friendly_error
from jalur.lib.inventory import VENDORS, Device
from jalur.theme import FONT_SMALL, theme
from jalur.widgets import (
    DataTable, Drawer, Page, WButton, page_header, toast,
)


def header(title, desc, page):
    page_header(page, title, desc, tr("资源 / 设备清单"))


class InventoryPage(Page):
    def __init__(self, master, app):
        super().__init__(master, app)
        header(tr("设备清单"), tr("所有模块共用的设备与凭据中心；密码经 Windows DPAPI 加密落盘"), self)
        body = tk.Frame(self, bg=theme.bg)
        body.pack(fill=tk.BOTH, expand=True, padx=16, pady=(0, 12))

        # ── 工具栏（ghost 按钮）──
        bar = tk.Frame(body, bg=theme.bg)
        bar.pack(fill=tk.X, pady=(0, 8))
        for text, cmd in ((tr("＋ 添加设备"), self.add_dialog), (tr("✎ 编辑"), self.edit_dialog),
                          (tr("✖ 删除"), self.remove_sel), (tr("导入 CSV…"), self.import_csv),
                          (tr("导出 CSV"), self.export_csv), (tr("⚡ 在线检测"), self.alive_check),
                          (tr("🔌 测试连接"), self.test_connections),
                          (tr("🗄 备份配置"), self.backup_configs),
                          (tr("🗂 备份历史"), self.show_backups),
                          (tr("🧹 清除演示"), self.clear_demo)):
            WButton(bar, text=text, command=cmd).pack(side=tk.LEFT, padx=(0, 8))
        self.var_count = tk.StringVar()
        tk.Label(bar, textvariable=self.var_count, bg=theme.bg, fg=theme.muted,
                 font=FONT_SMALL).pack(side=tk.RIGHT)

        # ── 表格（R1 统一组件：行高 40 由全局样式；斑马纹；选中保持）──
        cols = ("name", "host", "port", "vendor", "protocol", "alive",
                "username", "password", "note")
        heads = {"name": tr("名称"), "host": tr("地址"), "port": tr("端口"), "vendor": tr("厂商"),
                 "protocol": tr("协议"), "alive": tr("在线"), "username": tr("用户名"),
                 "password": tr("密码"), "note": tr("备注")}
        widths = {"name": 140, "host": 130, "port": 55, "vendor": 125,
                  "protocol": 70, "alive": 80, "username": 100,
                  "password": 80, "note": 150}
        self.table = DataTable(body, list(cols), heads, widths,
                               height=18, selectmode="extended")
        self.table.pack(fill=tk.BOTH, expand=True)
        self.tree = self.table.tree   # 兼容既有按行号/iid 操作的习惯
        self.tree.tag_configure("ok", foreground=theme.ok)
        self.tree.tag_configure("warn", foreground=theme.warn)
        self.tree.bind("<Double-1>", lambda e: self.edit_dialog())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._update_batchbar())

        # ── 空状态：给三条最短路径，而不是只留一句话 ──
        self.empty = tk.Frame(body, bg=theme.bg)
        box = tk.Frame(self.empty, bg=theme.panel, highlightbackground=theme.line,
                       highlightthickness=1)
        box.pack(expand=True)
        tk.Label(box, text=tr("还没有设备"), bg=theme.panel, fg=theme.fg,
                 font=("Microsoft YaHei UI", 14, "bold")).pack(pady=(28, 4))
        tk.Label(box, text=tr("三条路，选一条开始："), bg=theme.panel, fg=theme.muted,
                 font=FONT_SMALL).pack()
        row = tk.Frame(box, bg=theme.panel)
        row.pack(pady=(14, 6))
        WButton(row, text=tr("① 载入演示数据"), bg=theme.accent_soft,
                command=self._load_demo).pack(side=tk.LEFT, padx=6)
        WButton(row, text=tr("② 手动添加设备"), command=self.add_dialog).pack(side=tk.LEFT, padx=6)
        WButton(row, text=tr("③ 导入 CSV 台账"), command=self.import_csv).pack(side=tk.LEFT, padx=6)
        tk.Label(box, text=tr("演示数据使用 192.0.2.x 文档网段，不会连到任何真实地址"),
                 bg=theme.panel, fg=theme.faint, font=FONT_SMALL).pack(pady=(0, 24))

        # ── 批量操作浮层（多选时出现）──
        self.batchbar = tk.Frame(body, bg=theme.accent_soft,
                                 highlightbackground=theme.accent, highlightthickness=1)
        self.batch_count = tk.StringVar()
        tk.Label(self.batchbar, textvariable=self.batch_count, bg=theme.accent_soft,
                 fg=theme.fg, font=FONT_SMALL).pack(side=tk.LEFT, padx=(12, 8))
        WButton(self.batchbar, text=tr("⚡ 批量在线检测"),
                command=self.alive_check).pack(side=tk.LEFT, padx=4, pady=6)
        WButton(self.batchbar, text=tr("✖ 批量删除"),
                command=self.remove_sel).pack(side=tk.LEFT, padx=4, pady=6)
        tk.Button(self.batchbar, text="×", bg=theme.accent_soft, fg=theme.muted,
                  relief=tk.FLAT, command=self._clear_sel, cursor="hand2").pack(
            side=tk.RIGHT, padx=8)
        self.batchbar.pack_forget()

        self.refresh()

    # ── 渲染 ──
    def refresh(self):
        # 自动刷新每 10 秒跑一次：先算一个轻量签名，没变化就不重建表格。
        # 重建一棵 Treeview 在几百台设备时并不便宜，而"什么都没变"是常态。
        devices = self.app.inventory.devices
        signature = (len(devices), tuple(
            (d.host, d.port, d.display_name, d.vendor, d.protocol, d.username,
             d.password, d.note, getattr(d, "_alive", None)) for d in devices))
        if signature == getattr(self, "_refresh_sig", None) and self.tree.get_children():
            return
        self._refresh_sig = signature
        rows, tags = [], []
        for d in devices:
            alive = getattr(d, "_alive", None)
            alive_text = "—" if alive is None else (tr("● 在线") if alive else tr("○ 离线"))
            rows.append((
                d.display_name, d.host, d.port, VENDORS.get(d.vendor, d.vendor),
                d.protocol.upper(), alive_text,
                d.username, sec.mask(d.password) if d.password else "", d.note))
            tags.append(("ok",) if alive is True else ("warn",) if alive is False else ())
        # R1：行重建 + 斑马纹 + 选中还原都收进 DataTable
        with self.table.preserve_selection():
            self.table.set_rows(rows, tags)
        self.var_count.set(trf("{0} 台设备", len(devices)))
        self._toggle_empty(not devices)
        self._update_batchbar()

    def _toggle_empty(self, show_empty: bool):
        if show_empty:
            self.empty.pack(fill=tk.BOTH, expand=True)
            self.table.pack_forget()
        else:
            self.empty.pack_forget()
            self.table.pack(fill=tk.BOTH, expand=True)

    # ── 选择/批量 ──
    def _selected_indices(self) -> list[int]:
        return sorted(int(s) for s in self.tree.selection())

    def _selected_devices(self) -> list:
        devices = self.app.inventory.devices
        return [devices[i] for i in self._selected_indices() if 0 <= i < len(devices)]

    def _selected_index(self):
        idx = self._selected_indices()
        return idx[0] if idx else None

    def _update_batchbar(self):
        sel = self._selected_indices()
        if len(sel) > 1:
            self.batch_count.set(trf("已选 {0} 台", len(sel)))
            self.batchbar.pack_forget()
            self.batchbar.pack(fill=tk.X, side=tk.BOTTOM, before=self.table,
                               pady=(6, 0))
        else:
            self.batchbar.pack_forget()

    def _clear_sel(self):
        self.tree.selection_remove(*self.tree.selection())

    def remove_sel(self):
        sel = self._selected_indices()
        if not sel:
            return
        if len(sel) == 1:
            msg = trf("确定删除 {0} 吗？", self.app.inventory.devices[sel[0]].display_name)
        else:
            msg = trf("确定删除选中的 {0} 台设备吗？", len(sel))
        if messagebox.askyesno(tr("删除"), msg):
            for i in reversed(sel):
                self.app.inventory.remove(i)
            self.refresh()
            self.app.refresh_dashboard()
            toast(self.app, trf("已删除 {0} 台设备", len(sel)), "ok")

    def alive_check(self):
        """一键在线检测：并发 ping，回填状态；批量操作浮层复用同一入口。"""
        import threading
        if not self.app.inventory.devices:
            toast(self.app, tr("清单为空"), "warn")
            return
        for d in self.app.inventory.devices:
            d._alive = None
        self.refresh()
        self.app.set_status(tr("在线检测中…"))

        def worker():
            try:
                for d in self.app.inventory.devices:
                    d._alive = portscan.ping_host(d.host, timeout_ms=800).alive
                self.app.post_ui(self.refresh)
            except Exception:      # noqa: BLE001  探测异常时放弃本轮刷新，不拖垮后台线程
                pass

        threading.Thread(target=worker, daemon=True).start()

    # ── Drawer 编辑表单 ──
    def add_dialog(self):
        self._device_drawer(None)

    def edit_dialog(self):
        idx = self._selected_index()
        if idx is None:
            toast(self.app, tr("请先选择一台设备（双击行可直接编辑）"), "warn")
            return
        self._device_drawer(idx)

    def _device_drawer(self, idx):
        dev = self.app.inventory.devices[idx] if idx is not None else Device(host="")
        is_edit = idx is not None
        drawer = Drawer(self, tr("编辑设备") if is_edit else tr("添加设备"), width=560)
        body = drawer.body

        tk.Label(body, text=tr("基本配置"), bg=theme.panel, fg=theme.muted,
                 font=FONT_SMALL).pack(anchor="w", pady=(0, 4))
        fields = [
            (tr("名称"), "hostname", "text", False, ""),
            (tr("地址 *"), "host", "text", True, ""),
            (tr("端口"), "port", "text", True, "22"),
            (tr("厂商"), "vendor", "choice", True, "huawei"),
            (tr("接入协议"), "protocol", "choice", True, "ssh"),
        ]
        sec_auth = tk.Label(body, text=tr("认证"), bg=theme.panel, fg=theme.muted,
                            font=FONT_SMALL)
        sec_auth.pack(anchor="w", pady=(12, 4))
        fields += [
            (tr("用户名"), "username", "text", False, ""),
            (tr("密码"), "password", "password", False, ""),
        ]
        sec_other = tk.Label(body, text=tr("其他"), bg=theme.panel, fg=theme.muted,
                             font=FONT_SMALL)
        sec_other.pack(anchor="w", pady=(12, 4))
        fields += [(tr("备注"), "note", "text", False, "")]

        vars_: dict[str, tk.StringVar] = {}
        err_labels: dict[str, tk.Label] = {}
        widgets_by_key: dict[str, tk.Widget] = {}

        def add_row(label, key, kind, required, value):
            row = tk.Frame(body, bg=theme.panel)
            row.pack(fill=tk.X, pady=(0, 8))
            head = tk.Frame(row, bg=theme.panel)
            head.pack(fill=tk.X)
            tk.Label(head, text=label + (" *" if required else ""), bg=theme.panel,
                     fg=theme.muted if not required else theme.fg,
                     font=FONT_SMALL).pack(side=tk.LEFT)
            var = tk.StringVar(value=value)
            vars_[key] = var
            if kind == "choice":
                w = ttk.Combobox(row, textvariable=var, state="readonly")
            elif kind == "password":
                w = tk.Entry(row, textvariable=var, bg=theme.panel_alt, fg=theme.fg,
                             relief=tk.FLAT, show="•", insertbackground=theme.fg)
            else:
                w = tk.Entry(row, textvariable=var, bg=theme.panel_alt, fg=theme.fg,
                             relief=tk.FLAT, insertbackground=theme.fg)
            w.pack(fill=tk.X, pady=(2, 0), ipady=4)
            widgets_by_key[key] = w
            err = tk.Label(row, text="", bg=theme.panel, fg=theme.err, font=FONT_SMALL)
            err.pack(anchor="w")
            err_labels[key] = err

        for label, key, kind, required, _v in fields:
            value = str(getattr(dev, key) or "")
            if key == "protocol":
                value = dev.protocol or "ssh"
            add_row(label, key, kind, required, value)
        # choice 选项
        vendor_cb = widgets_by_key["vendor"]
        vendor_cb["values"] = [f"{k} · {v}" for k, v in VENDORS.items()]
        vendor_cb.current(list(VENDORS).index(dev.vendor)
                          if dev.vendor in VENDORS else list(VENDORS).index("generic"))
        proto_cb = widgets_by_key["protocol"]
        proto_cb["values"] = ("ssh", "telnet")
        proto_cb.current(0 if (dev.protocol or "ssh") == "ssh" else 1)

        err_bar = tk.Label(body, text="", bg=theme.panel, fg=theme.err,
                           font=FONT_SMALL, wraplength=500, justify="left")
        err_bar.pack(anchor="w", pady=(8, 0))

        save_btn_holder = tk.Frame(body, bg=theme.panel)
        save_btn_holder.pack(fill=tk.X, pady=(12, 0))
        save_btn = WButton(save_btn_holder, text=tr("保存"), bg=theme.accent)

        def set_field_error(key, msg):
            err_labels[key].config(text=msg)
            w = widgets_by_key[key]
            if isinstance(w, tk.Entry):
                w.config(highlightbackground=theme.err, highlightcolor=theme.err,
                         highlightthickness=1)

        def clear_errors():
            for lb in err_labels.values():
                lb.config(text="")
            for w in widgets_by_key.values():
                if isinstance(w, tk.Entry):
                    w.config(highlightbackground=theme.panel_alt,
                             highlightthickness=0)

        def do_save():
            clear_errors()
            errors = {}
            host = vars_["host"].get().strip()
            if not host:
                errors["host"] = tr("主机地址不能为空")
            try:
                port = int(vars_["port"].get() or 22)
                if not (1 <= port <= 65535):
                    raise ValueError
            except ValueError:
                errors["port"] = tr("端口必须是 1-65535 的整数")
            if errors:
                for k, m in errors.items():
                    set_field_error(k, m)
                err_bar.config(text=tr("请修正上方标红的字段"))
                return
            vendor_val = vars_["vendor"].get().split(" · ")[0]
            new = Device(
                hostname=vars_["hostname"].get().strip(),
                host=host, port=port, vendor=vendor_val,
                username=vars_["username"].get().strip(),
                password=vars_["password"].get(),
                protocol=vars_["protocol"].get(),
                note=vars_["note"].get().strip())
            save_btn.config(text=tr("保存中…"), state=tk.DISABLED)
            err_bar.config(text="")

            def commit():
                try:
                    if is_edit:
                        self.app.inventory.update(idx, new)
                    else:
                        self.app.inventory.add(new)
                except (ValueError, IndexError) as e:
                    err_bar.config(text=str(e))
                    save_btn.config(text=tr("保存"), state=tk.NORMAL)
                    return
                drawer.close()
                self.refresh()
                self.app.refresh_dashboard()
                toast(self.app, tr("设备已保存"), "ok")
                self._warn_plaintext()

            self.after(180, commit)   # 短暂 loading 视觉反馈

        save_btn.config(command=do_save)
        WButton(save_btn_holder, text=tr("取消"), command=drawer.close).pack(
            side=tk.RIGHT, padx=(8, 0))
        save_btn.pack(side=tk.RIGHT)

    def _warn_plaintext(self):
        """凭据降级为明文落盘时必须明确告知——静默降级等于密码裸奔。"""
        msg = getattr(self.app.inventory, "protect_warning", "")
        if msg:
            messagebox.showwarning(
                tr("凭据未加密"),
                msg + tr("\n\n请确认该文件所在目录的访问权限，或改在受控环境使用。"))

    # ── 导入/导出/删除 ──
    def import_csv(self):
        path = filedialog.askopenfilename(filetypes=[("CSV", "*.csv"),
                                                     (tr("文本"), "*.txt"), (tr("全部"), "*.*")])
        if not path:
            return
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            text = f.read()
        added, warns = self.app.inventory.import_csv(text)
        self.refresh()
        self.app.refresh_dashboard()
        if added:
            toast(self.app, trf("导入 {0} 台设备", added), "ok")
        self._warn_plaintext()
        if warns:
            messagebox.showwarning(tr("导入完成（含告警）"),
                                   trf("导入 {0} 台设备\n", added) + "\n".join(warns[:8]))

    def export_csv(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            initialfile=f"devices_{datetime.now():%Y%m%d}.csv")
        if not path:
            return
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            f.write(self.app.inventory.export_csv())
        toast(self.app, trf("已导出到 {0}（不含密码）", path), "ok")

    # ── 连接测试（小白最容易卡住的一步：地址/端口/凭据到底通不通）──
    def _load_demo(self):
        """空状态里的「载入演示数据」：一键把界面填满，先看见再理解。"""
        from jalur import demo

        devices, links = demo.seed(self.app.inventory)
        self.app.controller_store.graph.clear()
        self.app.controller_store.sync_inventory()
        self.refresh()
        self.app.refresh_dashboard()
        self.app.event_bus.publish("demo.loaded",
                                   trf("已载入演示数据：{0} 台设备 / {1} 条链路", devices, links),
                                   source="inventory")
        toast(self.app, trf("演示数据就绪：{0} 台设备 / {1} 条链路", devices, links), "ok")
        self.app.set_status(tr("演示数据已载入，可去「拓扑」看看效果"))

    def test_connections(self):
        devices = self._selected_devices() or list(self.app.inventory.devices)
        if not devices:
            messagebox.showinfo(tr("提示"), tr("请先添加设备，或载入演示数据"))
            return
        results: list[str] = []

        def worker():
            from jalur.sdn.southbound import default_registry
            registry = default_registry()
            for device in devices:
                adapter = registry.for_device(device)
                if adapter is None:
                    results.append(trf("✖ {0}: 不支持的接入协议 {1}", device.display_name, device.protocol))
                    continue
                port = device.port or (23 if device.protocol == "telnet" else 22)
                try:
                    import socket
                    with socket.create_connection((device.host, port), timeout=2.5):
                        results.append(trf("✓ {0}: {1}:{2} 端口可达（{3}）", device.display_name, device.host, port, device.protocol.upper()))
                except OSError as exc:
                    results.append(trf("✖ {0}: {1}:{2} 不可达（{3}）", device.display_name, device.host, port, friendly_error(exc)))
            self.app.post_ui(self._test_done, results)

        self.app.set_status(trf("正在测试 {0} 台设备的连通性…", len(devices)))
        threading.Thread(target=worker, daemon=True).start()

    def _test_done(self, results: list):
        ok = sum(1 for r in results if r.startswith("✓"))
        self.app.set_status(trf("连通性测试完成：{0}/{1} 台端口可达", ok, len(results)))
        messagebox.showinfo(tr("连接测试结果"),
                            "\n".join(results[:20]) +
                            ("\n…" if len(results) > 20 else "") +
                            tr("\n\n端口可达只代表网络通；登录是否成功还要看用户名/密码。"))

    def clear_demo(self):
        """清除演示设备（备注为「演示数据」）及其链路。"""
        from jalur import demo

        if not demo.is_demo_loaded(self.app.inventory):
            messagebox.showinfo(tr("提示"), tr("当前清单里没有演示数据"))
            return
        if not messagebox.askyesno(tr("清除演示数据"),
                                   tr("将删除所有备注为「演示数据」的设备及其链路。\\n你自己的设备不受影响。继续？")):
            return
        removed = self.app.clear_demo_data()
        self.refresh()
        self.app.refresh_dashboard()
        toast(self.app, trf("已清除 {0} 台演示设备", removed), "info")

    # ── 配置备份（Oxidized 式：按设备存档，未变化不落盘）──
    def backup_configs(self):
        devices = self._selected_devices() or list(self.app.inventory.devices)
        if not devices:
            messagebox.showinfo(tr("提示"), tr("请先添加设备，或载入演示数据"))
            return
        store = self.app.controller_store
        if getattr(store, "backups", None) is None:
            messagebox.showwarning(tr("备份未启用"), tr("当前控制器没有配置备份目录"))
            return
        self.app.set_status(trf("正在备份 {0} 台设备的配置…", len(devices)))
        results: list[tuple] = []

        def worker():
            for device in devices:
                try:
                    entry = store.backup_device(device)
                    results.append((device.display_name, True, entry["file"],
                                    entry["changed"]))
                except Exception as exc:      # noqa: BLE001
                    results.append((device.display_name, False, friendly_error(exc), False))
            self.app.post_ui(self._backup_done, results)

        threading.Thread(target=worker, daemon=True).start()

    def _backup_done(self, results: list):
        ok = [r for r in results if r[1]]
        changed = [r for r in ok if r[3]]
        self.app.set_status(
            trf("配置备份完成：{0}/{1} 台成功，{2} 台有变化", len(ok), len(results), len(changed)))
        lines = []
        for name, success, detail, was_changed in results:
            if success:
                status = tr("已更新") if was_changed else tr("无变化")
                lines.append(trf("✓ {0}: {1}（{2}）", name, status, detail))
            else:
                lines.append(f"✖ {name}: {detail}")
        messagebox.showinfo(tr("配置备份结果"),
                            "\n".join(lines[:20]) +
                            ("\n…" if len(lines) > 20 else "") +
                            trf("\n\n存放目录：{0}", self.app.controller_store.backups.root))

    # ── 备份历史 / 差异（Oxidized 的 GUI 那一半）──
    def show_backups(self):
        devices = self._selected_devices()
        if not devices:
            messagebox.showinfo(tr("提示"), tr("请先选中一台设备，再查看它的备份历史"))
            return
        store = self.app.controller_store
        if getattr(store, "backups", None) is None:
            messagebox.showwarning(tr("备份未启用"), tr("当前控制器没有配置备份目录"))
            return
        dialog = BackupHistoryDialog(self.app, devices[0].display_name)
        dialog.focus_force()


class BackupHistoryDialog(tk.Toplevel):
    """列出某台设备的快照，并可对任意两份做 unified diff。"""

    def __init__(self, app, device: str):
        super().__init__(app)
        self.app = app
        self.device = device
        self.backup = app.controller_store.backups
        self.title(trf("备份历史 · {0}", device))
        self.configure(bg=theme.bg)
        self.transient(app)
        w, h = 900, 620
        x = app.winfo_rootx() + max(0, (app.winfo_width() - w) // 2)
        y = app.winfo_rooty() + max(0, (app.winfo_height() - h) // 2)
        self.geometry(f"{w}x{h}+{x}+{y}")

        head = tk.Frame(self, bg=theme.panel)
        head.pack(fill=tk.X)
        tk.Label(head, text=trf("{0} 的配置快照", device), bg=theme.panel, fg=theme.fg,
                 font=("Microsoft YaHei UI", 12, "bold")).pack(side=tk.LEFT, padx=14, pady=10)
        tk.Label(head, text=self.backup.root, bg=theme.panel, fg=theme.faint,
                 font=FONT_SMALL).pack(side=tk.RIGHT, padx=14)

        body = tk.Frame(self, bg=theme.bg)
        body.pack(fill=tk.BOTH, expand=True, padx=12, pady=10)
        body.columnconfigure(0, weight=0, minsize=250)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        left = tk.Frame(body, bg=theme.panel)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        tk.Label(left, text=tr("选择两份快照（按住 Ctrl 多选）"), bg=theme.panel,
                 fg=theme.muted, font=FONT_SMALL).pack(anchor="w", padx=10, pady=(8, 4))
        self.listbox = tk.Listbox(left, selectmode=tk.EXTENDED, bg=theme.panel,
                                  fg=theme.fg, relief=tk.FLAT, highlightthickness=0,
                                  font=("Consolas", 9), activestyle="none")
        self.listbox.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 8))
        btns = tk.Frame(left, bg=theme.panel)
        btns.pack(fill=tk.X, padx=10, pady=(0, 10))
        WButton(btns, text=tr("对比所选"), command=self._diff_selected).pack(side=tk.LEFT)
        WButton(btns, text=tr("最近两次"), command=self._diff_latest).pack(side=tk.LEFT, padx=(6, 0))
        WButton(btns, text=tr("与现网对比"), command=self._diff_live).pack(side=tk.LEFT, padx=(6, 0))
        WButton(btns, text=tr("↩ 恢复到设备"), command=self._restore_selected).pack(
            side=tk.LEFT, padx=(6, 0))

        right = tk.Frame(body, bg=theme.panel)
        right.grid(row=0, column=1, sticky="nsew")
        self.diff_text = tk.Text(right, bg=theme.code_bg, fg=theme.code_fg, relief=tk.FLAT,
                                 font=("Consolas", 9), wrap="none", bd=0,
                                 highlightthickness=0, padx=10, pady=8)
        self.diff_text.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        self.diff_text.tag_config("add", foreground="#7EE787")
        self.diff_text.tag_config("del", foreground="#FF7B72")
        self.diff_text.tag_config("meta", foreground="#8B949E")

        self.entries: list = []
        self._load()
        self.bind("<Escape>", lambda _e: self.destroy())

    def _load(self):
        self.listbox.delete(0, tk.END)
        self.entries = self.backup.history(self.device)
        if not self.entries:
            self.listbox.insert(tk.END, tr("（还没有快照：先点「🗄 备份配置」）"))
            self.diff_text.insert("1.0", tr("没有可对比的快照。"))
            return
        for entry in self.entries:
            self.listbox.insert(tk.END, f"{entry.time_text}   {entry.size // 1024} KB")
        if len(self.entries) >= 2:
            self._diff_latest()

    def _diff_latest(self):
        if len(self.entries) < 2:
            self._show(tr("只有一份快照，无法对比。再备份一次（内容有变化时）即可。"))
            return
        new, old = self.entries[0], self.entries[1]
        self._show(self.backup.diff_text(self.backup.read(old), self.backup.read(new),
                                         old.filename, new.filename))

    def _diff_selected(self):
        selection = list(self.listbox.curselection())
        if len(selection) != 2:
            self._show(tr("请按住 Ctrl 选中**两份**快照再点「对比所选」。"))
            return
        first, second = sorted(selection)
        old, new = self.entries[first], self.entries[second]
        self._show(self.backup.diff_text(self.backup.read(old), self.backup.read(new),
                                         old.filename, new.filename))

    def _diff_live(self):
        """读一次现网配置，和最近快照对比（不落盘）。"""
        store = self.app.controller_store
        device = next((d for d in store.inventory.devices
                       if d.display_name == self.device), None)
        if device is None:
            self._show(tr("设备清单里找不到这台设备（可能已被删除）。"))
            return
        self._show(tr("正在读取现网配置…（SSH/Telnet 需要几秒）"))

        def worker():
            try:
                result = store.compare_live(device)
            except Exception as exc:      # noqa: BLE001
                from jalur.lib.errors import friendly_error

                result = {"error": friendly_error(exc), "diff": ""}
            self.app.post_ui(lambda: self._show_live(result))

        threading.Thread(target=worker, daemon=True).start()

    def _show_live(self, result: dict):
        if result.get("error"):
            self._show(trf("读取失败：{0}", result['error']))
        elif result.get("has_changes"):
            self._show(result.get("diff") or "")
        else:
            self._show(tr("现网配置与最近一次快照一致（没有漂移）。"))

    # ── R3 危险操作：把一份快照恢复到设备 ──
    def _restore_selected(self):
        """选一份快照 → 二次确认 → 后台恢复（先自动备份当前配置）。

        线程模型遵守项目红线：SSH/下发在 worker 线程，worker **不碰 Tk**，
        只置脏标记；对话框自己用 after 轮询收尾（与 events 页同一约定）。
        """
        selection = list(self.listbox.curselection())
        if len(selection) != 1:
            self._show(tr("请先选中**一份**快照再点「恢复到设备」。"))
            return
        entry = self.entries[selection[0]]
        device = next((d for d in self.app.controller_store.inventory.devices
                       if d.display_name == self.device), None)
        if device is None:
            self._show(tr("设备清单里找不到这台设备（可能已被删除）。"))
            return
        try:
            text = self.backup.read(entry)
        except OSError as exc:
            self._show(trf("读取快照失败：{0}", exc))
            return
        n_lines = sum(1 for line in text.splitlines()
                      if line.strip() and not line.lstrip().startswith(("!", "#")))
        if not messagebox.askyesno(
                tr("恢复配置（危险操作）"),
                trf("将把快照恢复到设备「{0}」，将覆盖 {1} 行配置。\n快照：{2}\n确认后会先自动备份当前配置，再下发快照命令；恢复失败不会重试。\n\n确定继续吗？", self.device, n_lines, entry.filename)):
            return
        if getattr(self, "_restore_running", False):
            return
        self._restore_running = True
        self._restore_result = None
        self._restore_dirty = False
        self._show(tr("正在恢复：自动备份当前配置 → 下发快照命令…（请勿关闭本窗口）"))
        def worker():
            result = self.app.controller_store.restore_backup(device, entry.filename)
            self._restore_result = result     # 只置数据，不碰 Tk
            self._restore_dirty = True
        threading.Thread(target=worker, daemon=True).start()
        self.after(150, self._restore_poll)

    def _restore_poll(self):
        """主线程轮询 worker 结果（红线：后台线程不碰 Tk）。"""
        if getattr(self, "_restore_dirty", False):
            self._restore_dirty = False
            self._restore_running = False
            self._restore_done(self._restore_result or {})
            return
        if getattr(self, "_restore_running", False):
            self.after(150, self._restore_poll)

    def _restore_done(self, result: dict):
        if result.get("ok"):
            messagebox.showinfo(
                tr("恢复完成"),
                trf("将覆盖 {0} 行配置，已自动备份为 {1}；已发送 {2} 条命令。\n如需回退，请把这份备份再恢复一次。", result['commands'], result['pre_backup'], result['commands']))
            self._show(trf("已从 {0} 之前的快照恢复完成。", result['pre_backup']))
            self._load()
        else:
            messagebox.showerror(tr("恢复未完成"), result.get("error") or tr("未知错误"))
            self._show(trf("恢复未完成：{0}", result.get('error')))

    def _show(self, text: str):
        self.diff_text.delete("1.0", tk.END)
        if not text:
            self.diff_text.insert(tk.END, tr("两份快照内容一致，没有差异。"))
            return
        for line in text.splitlines():
            tag = ""
            if line.startswith("+") and not line.startswith("+++"):
                tag = "add"
            elif line.startswith("-") and not line.startswith("---"):
                tag = "del"
            elif line.startswith(("---", "+++", "@@")):
                tag = "meta"
            self.diff_text.insert(tk.END, line + "\n", tag)
