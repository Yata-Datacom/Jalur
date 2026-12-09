"""工具箱工作区页面。"""
from __future__ import annotations
from jalur.i18n import tr, trf

import random
import string
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from jalur.lib import netcalc, portscan
from jalur.theme import FONT_MONO, theme
from jalur.widgets import DataTable, Page, page_header, WButton


def header(title, desc, page):
    page_header(page, title, desc, tr("运维 / 工具箱"))


class ToolboxPage(Page):
    def __init__(self, master, app):
        super().__init__(master, app)
        header(tr("工具箱"), tr("子网计算(VLSM) · 端口扫描 · 在线检测 · 密码生成"), self)
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill=tk.BOTH, expand=True, padx=16, pady=(0, 12))
        self._subnet_tab()
        self._scan_tab()
        self._ping_tab()
        self._pwd_tab()

    # ── 子网计算 ──
    def _subnet_tab(self):
        tab = tk.Frame(self.nb, bg=theme.bg)
        self.nb.add(tab, text=tr(" 子网计算 "))
        row = tk.Frame(tab, bg=theme.bg)
        row.pack(fill=tk.X, pady=8)
        tk.Label(row, text=tr("网络 / CIDR:"), bg=theme.bg, fg=theme.muted).pack(side=tk.LEFT)
        self.ent = tk.Entry(row, bg=theme.panel, fg=theme.fg, relief=tk.FLAT, font=FONT_MONO, width=30, insertbackground=theme.fg)
        self.ent.insert(0, "192.168.10.130 255.255.255.0")
        self.ent.pack(side=tk.LEFT, padx=(8, 6), ipady=4)
        WButton(row, text=tr("计算"), bg=theme.accent, fg="white", relief=tk.FLAT, command=self.calc).pack(side=tk.LEFT, padx=(0, 6))
        tk.Label(row, text=tr("VLSM 主机数:"), bg=theme.bg, fg=theme.muted).pack(side=tk.LEFT, padx=(10, 4))
        self.ent_vlsm = tk.Entry(row, bg=theme.panel, fg=theme.fg, relief=tk.FLAT, font=FONT_MONO, width=16, insertbackground=theme.fg)
        self.ent_vlsm.insert(0, "100, 50, 20, 5")
        self.ent_vlsm.pack(side=tk.LEFT)
        WButton(row, text=tr("VLSM 划分"), bg=theme.nav2, fg=theme.fg, relief=tk.FLAT, command=self.vlsm).pack(side=tk.LEFT, padx=(6, 0))
        self.out = tk.Text(tab, bg=theme.panel, fg=theme.fg, relief=tk.FLAT, font=FONT_MONO, height=15, insertbackground=theme.fg)
        self.out.pack(fill=tk.BOTH, expand=True)
        self.out.tag_config("k", foreground=theme.muted)
        self.out.tag_config("hl", foreground=theme.accent)
        self.calc()

    def calc(self):
        try:
            info = netcalc.calc_subnet(self.ent.get())
        except ValueError as e:
            messagebox.showwarning(tr("输入有误"), str(e))
            return
        self.out.config(state=tk.NORMAL)
        self.out.delete("1.0", tk.END)
        for k, v in ((tr("网络地址"), info.network), (tr("广播地址"), info.broadcast),
                     (tr("子网掩码"), info.netmask), (tr("反掩码"), info.wildcard),
                     (tr("二进制掩码"), info.binary_mask), (tr("前缀"), f"/{info.prefix}"),
                     (tr("可用主机范围"), f"{info.first_host} ~ {info.last_host}"),
                     (tr("可用主机数"), trf("{0}（总地址 {1}）", info.usable_hosts, info.total_ips)),
                     (tr("类别 / 范围"), f"{info.ip_class} · {info.scope}")):
            self.out.insert(tk.END, f"{k:<14}", "k")
            self.out.insert(tk.END, v + "\n", "hl" if k in (tr("网络地址"), tr("可用主机数")) else ())
        self.out.config(state=tk.DISABLED)

    def vlsm(self):
        try:
            base = netcalc.cidr_normalize(self.ent.get())
            counts = [int(x) for x in self.ent_vlsm.get().replace("，", ",").split(",") if x.strip()]
            subs = netcalc.split_vlsm(base, counts)
        except ValueError as e:
            messagebox.showwarning(tr("VLSM 失败"), str(e))
            return
        self.out.config(state=tk.NORMAL)
        self.out.delete("1.0", tk.END)
        self.out.insert(tk.END, trf("母网 {0} VLSM 划分（从大到小）:\n\n", base), "hl")
        for i, s in enumerate(subs, 1):
            self.out.insert(tk.END, trf("子网{0}: {1}/{2}  可用 {3} 台  {4} ~ {5}\n", i, s.network, s.prefix, s.usable_hosts, s.first_host, s.last_host))
        self.out.config(state=tk.DISABLED)

    # ── 端口扫描 ──
    def _scan_tab(self):
        tab = tk.Frame(self.nb, bg=theme.bg)
        self.nb.add(tab, text=tr(" 端口扫描 "))
        row = tk.Frame(tab, bg=theme.bg)
        row.pack(fill=tk.X, pady=8)
        tk.Label(row, text=tr("主机:"), bg=theme.bg, fg=theme.muted).pack(side=tk.LEFT)
        self.s_host = tk.Entry(row, bg=theme.panel, fg=theme.fg, relief=tk.FLAT, font=FONT_MONO, width=18, insertbackground=theme.fg)
        self.s_host.insert(0, "192.0.2.1")
        self.s_host.pack(side=tk.LEFT, padx=(6, 12), ipady=4)
        tk.Label(row, text=tr("端口:"), bg=theme.bg, fg=theme.muted).pack(side=tk.LEFT)
        self.s_ports = tk.Entry(row, bg=theme.panel, fg=theme.fg, relief=tk.FLAT, font=FONT_MONO, width=28, insertbackground=theme.fg)
        self.s_ports.insert(0, "22, 23, 80, 443, 830, 3389")
        self.s_ports.pack(side=tk.LEFT, padx=(6, 12), ipady=4)
        self.s_btn = WButton(row, text=tr("扫描"), bg=theme.accent, fg="white", relief=tk.FLAT, command=self.scan)
        self.s_btn.pack(side=tk.LEFT)
        self.s_count = tk.StringVar()
        tk.Label(row, textvariable=self.s_count, bg=theme.bg, fg=theme.muted, font=("", 9)).pack(side=tk.RIGHT)
        self.s_table = self._make_tree(tab, ("port", "state", "service"),
                                       (tr("端口"), tr("状态"), tr("常见服务")), (100, 100, 220))
        self.s_tree = self.s_table.tree
        self.s_tree.tag_configure("open", foreground=theme.ok)

    def scan(self):
        try:
            ports = portscan.parse_ports(self.s_ports.get())
        except ValueError as e:
            messagebox.showwarning(tr("输入有误"), str(e))
            return
        host = self.s_host.get().strip()
        self.s_btn.config(state=tk.DISABLED)
        self.s_table.set_rows([])

        def worker():
            results = portscan.scan_ports(host, ports)
            self.app.post_ui(lambda: self._scan_done(results))

        threading.Thread(target=worker, daemon=True).start()

    def _scan_done(self, results):
        self.s_btn.config(state=tk.NORMAL)
        self.s_table.set_rows(
            [(r.port, r.state, r.service) for r in results],
            [("open",) if r.state == "open" else () for r in results])
        opened = sum(1 for r in results if r.state == "open")
        self.s_count.set(trf("{0} 个端口，开放 {1}", len(results), opened))

    # ── 在线检测 ──
    def _ping_tab(self):
        tab = tk.Frame(self.nb, bg=theme.bg)
        self.nb.add(tab, text=tr(" 在线检测 "))
        row = tk.Frame(tab, bg=theme.bg)
        row.pack(fill=tk.X, pady=8)
        tk.Label(row, text=tr("目标:"), bg=theme.bg, fg=theme.muted).pack(side=tk.LEFT)
        self.p_target = tk.Entry(row, bg=theme.panel, fg=theme.fg, relief=tk.FLAT, font=FONT_MONO, width=32, insertbackground=theme.fg)
        self.p_target.insert(0, "192.168.1.0/24")
        self.p_target.pack(side=tk.LEFT, padx=(6, 12), ipady=4)
        self.p_btn = WButton(row, text=tr("检测"), bg=theme.accent, fg="white", relief=tk.FLAT, command=self.ping)
        self.p_btn.pack(side=tk.LEFT)
        self.p_count = tk.StringVar()
        tk.Label(row, textvariable=self.p_count, bg=theme.bg, fg=theme.muted, font=("", 9)).pack(side=tk.RIGHT)
        self.p_table = self._make_tree(tab, ("ip", "alive", "delay"),
                                       (tr("IP 地址"), tr("状态"), tr("延迟(ms)")), (180, 100, 120))
        self.p_tree = self.p_table.tree
        self.p_tree.tag_configure("alive", foreground=theme.ok)

    def ping(self):
        try:
            ips = portscan.parse_ip_targets(self.p_target.get())
        except ValueError as e:
            messagebox.showwarning(tr("输入有误"), str(e))
            return
        self.p_btn.config(state=tk.DISABLED)
        self.p_table.set_rows([])

        def worker():
            results = portscan.sweep_hosts(ips)
            self.app.post_ui(lambda: self._ping_done(results))

        threading.Thread(target=worker, daemon=True).start()

    def _ping_done(self, results):
        self.p_btn.config(state=tk.NORMAL)
        self.p_table.set_rows(
            [(r.ip, tr("在线") if r.alive else tr("离线"),
              f"{r.delay_ms:.0f}" if r.alive else "—") for r in results],
            [("alive",) if r.alive else () for r in results])
        alive = sum(1 for r in results if r.alive)
        self.p_count.set(trf("{0}/{1} 台在线", alive, len(results)))

    # ── 密码生成 ──
    def _pwd_tab(self):
        tab = tk.Frame(self.nb, bg=theme.bg)
        self.nb.add(tab, text=tr(" 密码生成 "))
        row = tk.Frame(tab, bg=theme.bg)
        row.pack(fill=tk.X, pady=8)
        tk.Label(row, text=tr("长度:"), bg=theme.bg, fg=theme.muted).pack(side=tk.LEFT)
        self.w_len = tk.Spinbox(row, from_=8, to=64, width=5, bg=theme.panel, fg=theme.fg,
                                relief=tk.FLAT, insertbackground=theme.fg)
        self.w_len.delete(0, tk.END)
        self.w_len.insert(0, "16")
        self.w_len.pack(side=tk.LEFT, padx=(6, 12))
        self.w_upper = tk.BooleanVar(value=True)
        self.w_lower = tk.BooleanVar(value=True)
        self.w_digit = tk.BooleanVar(value=True)
        self.w_symbol = tk.BooleanVar(value=True)
        for text, var in ((tr("大写"), self.w_upper), (tr("小写"), self.w_lower),
                          (tr("数字"), self.w_digit), (tr("符号"), self.w_symbol)):
            ttk.Checkbutton(row, text=text, variable=var, style="TCheckbutton").pack(side=tk.LEFT, padx=(0, 8))
        WButton(row, text=tr("生成"), bg=theme.accent, fg="white", relief=tk.FLAT, command=self.gen_pwd).pack(side=tk.LEFT)
        self.w_out = tk.Entry(row, bg=theme.panel, fg=theme.ok, relief=tk.FLAT, font=FONT_MONO, width=34,
                              insertbackground=theme.fg, justify="center")
        self.w_out.pack(side=tk.LEFT, padx=(12, 0), ipady=5)

    def gen_pwd(self):
        pools = []
        if self.w_upper.get():
            pools.append(string.ascii_uppercase)
        if self.w_lower.get():
            pools.append(string.ascii_lowercase)
        if self.w_digit.get():
            pools.append(string.digits)
        if self.w_symbol.get():
            pools.append("!@#$%^&*-_=+?")
        if not pools:
            messagebox.showwarning(tr("提示"), tr("请至少选择一种字符集"))
            return
        length = max(8, min(64, int(self.w_len.get() or 16)))
        alphabet = "".join(pools)
        pwd = "".join(random.SystemRandom().choice(alphabet) for _ in range(length))
        self.w_out.config(show="")
        self.w_out.delete(0, tk.END)
        self.w_out.insert(0, pwd)

    def _make_tree(self, parent, cols, heads, widths):
        heads_d = dict(zip(cols, heads))
        widths_d = dict(zip(cols, widths))
        table = DataTable(parent, list(cols), heads_d, widths_d, height=14)
        table.pack(fill=tk.BOTH, expand=True, pady=(0, 8))
        return table

