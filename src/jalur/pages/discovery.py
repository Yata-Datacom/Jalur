"""discovery.py — 资产盘点工作区页面（可视化 + 一键盘点 + 一键入清单）。"""
from __future__ import annotations
from jalur.i18n import tr, trf

import math
import threading
import tkinter as tk
from tkinter import ttk

from jalur.lib import discovery, loopdetect
from jalur.lib import history as hist
from jalur.theme import FONT, FONT_SMALL, FONT_MONO, theme
from jalur.widgets import DataTable, Page, page_header, WButton


class DiscoveryPage(Page):
    def __init__(self, master, app):
        super().__init__(master, app)
        page_header(self, tr("资产盘点"),
                    tr("从种子设备一键发现内网资产：LLDP/CDP 邻居 → ARP/MAC → IP 汇总 → 协议探测 → 关联分析"),
                    tr("资源 / 资产盘点"))
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill=tk.BOTH, expand=True, padx=20, pady=(0, 16))
        self._scan_tab()
        self._result_tab()
        self._topo_tab()
        self._loop_tab()

    # ── 盘点执行 ──
    def _scan_tab(self):
        tab = tk.Frame(self.nb, bg=theme.bg)
        self.nb.add(tab, text=tr(" 盘点 "))
        bar = tk.Frame(tab, bg=theme.bg)
        bar.pack(fill=tk.X, pady=(8, 4))
        ttk.Label(bar, text=tr("种子设备:"), style="H2.TLabel").pack(side=tk.LEFT)
        self.cmb_seed = ttk.Combobox(bar, state="readonly", width=26)
        self._refresh_seeds()
        self.cmb_seed.pack(side=tk.LEFT, padx=(6, 12))
        ttk.Label(bar, text=tr("递归跳数:"), style="H2.TLabel").pack(side=tk.LEFT)
        self.cmb_depth = ttk.Combobox(bar, state="readonly", width=4,
                                      values=("1", "2", "3"))
        self.cmb_depth.current(0)
        self.cmb_depth.pack(side=tk.LEFT, padx=(6, 12))
        self.var_probe = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text=tr("协议端口探测 (22/23/830)"), variable=self.var_probe,
                        style="TCheckbutton").pack(side=tk.LEFT, padx=(0, 12))
        self.btn_run = WButton(bar, text=tr("🚀 一键盘点"), bg=theme.accent, fg="white",
                                 relief=tk.FLAT, activebackground=theme.nav2,
                                 font=FONT, command=self.start)
        self.btn_run.pack(side=tk.LEFT, padx=(0, 12))
        WButton(bar, text=tr("导入清单（新增设备）"), bg=theme.ok, fg="white",
                  relief=tk.FLAT, activebackground=theme.nav2,
                  command=self.import_new).pack(side=tk.LEFT)
        self.var_prog = tk.StringVar(value=tr("选择种子设备后开始"))
        tk.Label(bar, textvariable=self.var_prog, bg=theme.bg, fg=theme.muted,
                 font=FONT_SMALL).pack(side=tk.RIGHT)
        self.progress = ttk.Progressbar(tab, mode="determinate")
        self.progress.pack(fill=tk.X, pady=(2, 8))

        cols = ("ip", "hostname", "vendor", "protocols", "source", "known")
        heads = {"ip": tr("IP 地址"), "hostname": tr("主机名"), "vendor": tr("厂商(推测)"),
                 "protocols": tr("管理协议"), "source": tr("发现来源"), "known": tr("清单")}
        self.table = DataTable(
            tab, list(cols), heads,
            {"ip": 150, "hostname": 170, "vendor": 120,
             "protocols": 150, "source": 150, "known": 90}, height=15,
            selectmode="extended")
        self.table.pack(fill=tk.BOTH, expand=True)
        self.tree = self.table.tree
        self.tree.tag_configure("new", foreground=theme.warn)
        self.tree.tag_configure("known", foreground=theme.ok)
        self.summary = tk.Label(tab, text="", bg=theme.bg, fg=theme.muted, font=FONT_SMALL)
        self.summary.pack(anchor="w", pady=(4, 0))

    def _result_tab(self):
        tab = tk.Frame(self.nb, bg=theme.bg)
        self.nb.add(tab, text=tr(" 原始输出 "))
        self.raw = tk.Text(tab, bg=theme.panel_alt, fg=theme.fg, relief=tk.FLAT,
                           font=FONT_MONO, insertbackground=theme.fg, wrap=tk.NONE)
        self.raw.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        self.raw.insert("1.0", tr("盘点后在这里查看各设备的原始采集输出。"))

    # ── 拓扑（复用控制器画布逻辑）──
    def _topo_tab(self):
        tab = tk.Frame(self.nb, bg=theme.bg)
        self.nb.add(tab, text=tr(" 拓扑 "))
        self.canvas = tk.Canvas(tab, bg=theme.panel_alt, highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True, pady=(6, 8))
        self.canvas.create_text(480, 300, text=tr("盘点后自动生成拓扑（LLDP/CDP 邻居关系）"),
                                fill=theme.muted, font=FONT_SMALL, tags="placeholder")
        self.loop_devices: set[str] = set()

    # ── 环路 / 漂移检测（联动盘点结果）──
    def _loop_tab(self):
        tab = tk.Frame(self.nb, bg=theme.bg)
        self.nb.add(tab, text=tr(" 环路/漂移 "))
        bar = tk.Frame(tab, bg=theme.bg)
        bar.pack(fill=tk.X, pady=(8, 4))
        ttk.Label(bar, text=tr("采集清单设备的 MAC 表 → 同机多口/跨机同 MAC = 环路线索；与上一轮快照比对 = 漂移"), style="H2.TLabel").pack(side=tk.LEFT)
        bar2 = tk.Frame(tab, bg=theme.bg)
        bar2.pack(fill=tk.X, pady=(0, 6))
        self.btn_loop = tk.Button(bar2, text=tr("🔍 检测环路/漂移"), bg=theme.accent_deep,
                                  fg="white", relief=tk.FLAT, activebackground=theme.accent,
                                  font=FONT, command=self.run_loop_detect)
        self.btn_loop.pack(side=tk.LEFT)
        self.var_loop = tk.StringVar(value="")
        tk.Label(bar2, textvariable=self.var_loop, bg=theme.bg, fg=theme.muted,
                 font=FONT_SMALL).pack(side=tk.RIGHT)

        cols = ("sev", "kind", "mac", "message")
        heads = {"sev": tr("级别"), "kind": tr("类型"), "mac": "MAC", "message": tr("说明")}
        self.loop_table = DataTable(
            tab, list(cols), heads,
            {"sev": 70, "kind": 100, "mac": 170, "message": 420}, height=13)
        self.loop_table.pack(fill=tk.BOTH, expand=True)
        self.loop_tree = self.loop_table.tree
        self.loop_tree.tag_configure("critical", foreground=theme.err)
        self.loop_tree.tag_configure("warning", foreground=theme.warn)
        self.loop_tree.tag_configure("ok", foreground=theme.ok)
        self.loop_tree.bind("<<TreeviewSelect>>", self._loop_select)

    def run_loop_detect(self):
        devices = [d for d in self.app.inventory.devices
                   if loopdetect.MAC_COMMANDS.get(d.vendor)]
        if not devices:
            import tkinter.messagebox as mb
            mb.showinfo("Jalur", tr("清单中没有支持 MAC 表采集的设备"))
            return
        self.btn_loop.config(state=tk.DISABLED)
        self.var_loop.set(trf("采集 MAC 表… 0/{0}", len(devices)))

        def worker():
            outputs = []
            raws = {}                       # 设备名 → MAC 表原始输出（供下轮 diff）
            for i, d in enumerate(devices, 1):
                try:
                    from jalur.lib import ssh_client as _ssh
                    outs = _ssh.run_commands(
                        d, [loopdetect.MAC_COMMANDS[d.vendor]], timeout=15)
                    text = chr(10).join(o for _t, _c, o, _e in outs)
                    outputs.append((d.display_name, text))
                    raws[d.display_name] = text
                except Exception:
                    pass
                n_devices = len(devices)
                self.app.post_ui(lambda i=i, n=n_devices:
                                 self.var_loop.set(trf("采集 MAC 表… {0}/{1}", i, n)))
            prev_snap = hist.load_snapshot("mac")
            prev = loopdetect.collect_records(
                [(name, text) for name, text in prev_snap.get("raws", {}).items()])
            curr = loopdetect.collect_records(outputs)
            alerts = loopdetect.find_loops(curr)
            if prev:
                alerts += loopdetect.diff_flapping(prev, curr)
            self.app.post_ui(lambda: self._loop_done(curr, alerts))

        threading.Thread(target=worker, daemon=True).start()

    def _loop_done(self, curr, alerts):
        self.btn_loop.config(state=tk.NORMAL)
        self.var_loop.set(trf("完成：{0} 条告警", len(alerts)))
        # 快照：保存本轮 + 原始文本供下轮 diff
        hist.save_snapshot("mac", {
            "records": [{"device": r.device, "intf": r.intf, "mac": r.mac}
                        for r in curr]})
        self._alerts = alerts
        if alerts:
            rows = [(
                tr("🔴 高危") if a.severity == "critical" else tr("🟠 中危"),
                {"same-device": tr("同机多口"), "cross-device": tr("跨设备"),
                 "flap": tr("漂移")}.get(a.kind, a.kind),
                a.mac, a.message) for a in alerts]
            tags = [(a.severity,) for a in alerts]
        else:
            rows = [("✅", "", "", tr("未发现环路/漂移线索"))]
            tags = [("ok",)]
        self.loop_table.set_rows(rows, tags)
        self.loop_devices = loopdetect.loop_devices(alerts)
        if getattr(self, "_last_topo", None):
            self._draw_topology(self._last_topo)   # 红圈高亮环路设备

    def _loop_select(self, _ev=None):
        sel = self.loop_tree.selection()
        if sel and getattr(self, "_alerts", None):
            a = self._alerts[int(sel[0])]
            import tkinter.messagebox as mb
            msg = a.message + chr(10) + chr(10).join(
                f"{d} {i}" for d, i in a.where)
            mb.showinfo(trf("环路线索 · {0}", a.mac), msg)

    def _refresh_seeds(self):
        seeds = [f"{d.display_name} ({d.host})" for d in self.app.inventory.devices]
        self.seed_map = {f"{d.display_name} ({d.host})": d
                         for d in self.app.inventory.devices}
        self.cmb_seed["values"] = seeds
        if seeds:
            self.cmb_seed.current(0)

    def refresh(self):
        self._refresh_seeds()

    def start(self):
        seed = self.seed_map.get(self.cmb_seed.get())
        if not seed:
            _msg(tr("提示"), tr("设备清单为空，请先在「设备清单」页添加种子设备"))
            return
        depth = int(self.cmb_depth.get())
        probe = self.var_probe.get()
        self.btn_run.config(state=tk.DISABLED)
        self.progress.config(value=0, maximum=100)
        self.var_prog.set(tr("盘点中…"))
        self.table.set_rows([])

        def worker():
            result = discovery.discover_from_seeds(
                [seed], self.app.inventory, depth=depth, probe=probe,
                progress=self._progress)
            self.app.post_ui(lambda: self._done(result))

        threading.Thread(target=worker, daemon=True).start()

    def _progress(self, done, total):
        pct = int(done / max(1, total) * 100)
        self.app.post_ui(lambda: (
            self.progress.config(value=pct),
            self.var_prog.set(trf("盘点中… {0}/{1}", done, total))))

    def _done(self, result):
        self.btn_run.config(state=tk.NORMAL)
        self.progress.config(value=100)
        assets = result["assets"]
        summary = result["summary"]
        self._result = result

        assets_sorted = sorted(assets.values(), key=lambda a: (not a.known, a.ip or a.key))
        self.table.set_rows(
            [(a.ip or "—", a.hostname or "—",
              a.vendor_guess or "—",
              ", ".join(a.protocols) or "—",
              " + ".join(sorted(a.source)) or "—",
              tr("已知") if a.known else tr("新增")) for a in assets_sorted],
            [("known",) if a.known else ("new",) for a in assets_sorted])
        by_vendor = " · ".join(f"{k}:{v}" for k, v in sorted(summary["by_vendor"].items()))
        self.summary.config(text=trf("资产 {0}（已知 {1} / 新增 {2}） · 链路 {3} 条 · {4}", len(assets), summary['known'], summary['new'], summary['links'], by_vendor))
        # 原始输出
        self.raw.delete("1.0", "end")
        self.raw.insert(tk.END, trf("访问过的设备：{0}\n", '、'.join(result['visited']) or '—'))
        if result["errors"]:
            self.raw.insert(tk.END, tr("错误：\n") + "\n".join(result["errors"]) + "\n\n")
        self._last_topo = result["topology"]
        self._draw_topology(result["topology"])
        self.app.set_status(trf("盘点完成：{0} 项资产", len(assets)))

    def _draw_topology(self, topo):
        c = self.canvas
        c.delete("all")
        nodes = sorted(topo.nodes) if topo else []
        if not nodes:
            c.create_text(480, 300, text=tr("未发现邻居"), fill=theme.muted, font=FONT_SMALL)
            return
        w = max(c.winfo_width(), 900)
        h = max(c.winfo_height(), 600)
        cx, cy, r = w / 2, h / 2, min(w, h) * 0.38
        pos = {n: (cx + r * math.cos(2 * math.pi * i / len(nodes)),
                   cy + r * math.sin(2 * math.pi * i / len(nodes)))
               for i, n in enumerate(nodes)}
        for a, ai, b, bi in topo.undirected_edges():
            if a in pos and b in pos:
                c.create_line(*pos[a], *pos[b], fill=theme.accent, width=2)
                mx, my = (pos[a][0] + pos[b][0]) / 2, (pos[a][1] + pos[b][1]) / 2
                c.create_text(mx, my, text=f"{ai}↔{bi}", fill=theme.muted, font=FONT_SMALL)
        for n, (x, y) in pos.items():
            is_new = not any(a.known and a.hostname == n for a in
                             getattr(self, "_result", {"assets": {}})["assets"].values())
            color = theme.warn if is_new else theme.ok
            in_loop = n in getattr(self, "loop_devices", set())
            c.create_oval(x - 13, y - 13, x + 13, y + 13, fill=color,
                          outline=theme.err if in_loop else "white",
                          width=4 if in_loop else 2)
            c.create_text(x, y + 25, text=n + (" ⚠" if in_loop else ""),
                          fill=theme.err if in_loop else theme.fg, font=FONT_SMALL)
        c.create_text(w - 140, 20, text=tr("● 已知设备"), fill=theme.ok, font=FONT_SMALL, anchor="w")
        c.create_text(w - 40, 20, text=tr("● 新发现"), fill=theme.warn, font=FONT_SMALL, anchor="w")

    def import_new(self):
        """把“新增”资产一键写入设备清单（凭据沿用种子设备，协议取探测结果）。"""
        result = getattr(self, "_result", None)
        if not result:
            _msg(tr("提示"), tr("请先执行盘点"))
            return
        seed = self.seed_map.get(self.cmb_seed.get())
        added = 0
        for a in result["assets"].values():
            if a.known or not a.ip:
                continue
            if self.app.inventory.find(a.ip, seed.port if seed else 22):
                continue
            from jalur.lib.inventory import Device
            self.app.inventory.devices.append(Device(
                host=a.ip, vendor=a.vendor_guess or seed.vendor,
                username=seed.username, password=seed.password,
                hostname=a.hostname, protocol="telnet" if "Telnet" in a.protocols and "SSH" not in a.protocols else "ssh",
                note=tr("资产盘点发现")))
            added += 1
        self.app.inventory.save()
        self.app.pages["inventory"].refresh()
        _msg(tr("导入完成"), trf("已把 {0} 台新发现设备加入清单（凭据沿用种子设备，请在清单页核对）", added))


def _msg(kind, text):
    import tkinter.messagebox as mb
    getattr(mb, kind.lower())("Jalur", text)
