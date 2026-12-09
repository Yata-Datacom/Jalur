"""运维中心：把 v3.30 的合规检查 / 路径追踪 / 漂移扫描接到界面上。

设计取舍：
  * 一个页面放三件事，避免在设备清单/拓扑/设置里各塞一个按钮，改动面最小；
  * 所有结论都来自 ``lib/compliance``、``sdn/pathtrace``、``sdn/schedule``，
    页面只做装配与展示（与项目"页面只做装配"的约定一致）；
  * 漂移扫描可能耗时，走后台线程，结果回主线程再刷表格（禁止后台碰 Tk）。
"""
from __future__ import annotations
from jalur.i18n import tr, trf

import threading
import time
import tkinter as tk
from tkinter import ttk

from jalur.lib.compliance import report as compliance_report
from jalur.sdn.schedule import drift_scan
from jalur.sdn.pathtrace import describe_path, shortest_path
from jalur.theme import FONT_SMALL, theme
from jalur.widgets import (DataTable, Page, SectionCard, WButton,
                               page_header, toast)


class OpsPage(Page):
    def __init__(self, master, app):
        super().__init__(master, app)
        hdr = page_header(self, tr("运维中心"), tr("合规检查 · 路径追踪 · 配置漂移"),
                          tr("系统 / 运维中心"))
        WButton(hdr.actions, text=tr("刷新"), command=self.refresh).pack(side=tk.LEFT)

        body = tk.Frame(self, bg=theme.bg)
        body.pack(fill=tk.BOTH, expand=True, padx=20, pady=(0, 18))
        body.rowconfigure(1, weight=1)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2)

        # ── 合规检查 ──
        self.card_compliance = SectionCard(
            body, title=tr("配置合规检查"),
            desc=tr("对最近一次备份快照跑规则集；命中项带行号与证据"))
        self.card_compliance.grid(row=0, column=0, rowspan=2, sticky="nsew",
                                  padx=(0, 12), pady=(0, 12))
        bar = tk.Frame(self.card_compliance.body, bg=theme.panel)
        bar.pack(fill=tk.X, pady=(0, 8))
        self.var_device = tk.StringVar()
        self.cmb_device = ttk.Combobox(bar, textvariable=self.var_device,
                                       state="readonly", width=24)
        self.cmb_device.pack(side=tk.LEFT, padx=(0, 8))
        WButton(bar, text=tr("检查"), command=self.run_compliance).pack(side=tk.LEFT, padx=(0, 8))
        WButton(bar, text=tr("检查全部"), command=lambda: self.run_compliance(all_devices=True)).pack(
            side=tk.LEFT)
        self.var_score = tk.StringVar(value=tr("未检查"))
        tk.Label(self.card_compliance.body, textvariable=self.var_score, bg=theme.panel,
                 fg=theme.muted, font=FONT_SMALL, anchor="w").pack(fill=tk.X)

        self.table = DataTable(
            self.card_compliance.body,
            columns=["device", "score", "severity", "rule", "evidence"],
            headings={"device": tr("设备"), "score": tr("得分"), "severity": tr("级别"),
                      "rule": tr("规则"), "evidence": tr("证据")},
            widths={"device": 120, "score": 60, "severity": 70, "rule": 200,
                    "evidence": 260},
            height=14)
        self.table.pack(fill=tk.BOTH, expand=True, pady=(8, 0))

        # ── 路径追踪 ──
        card_path = SectionCard(body, title=tr("路径追踪"),
                                desc=tr("拓扑上算源到目的经过哪些设备（只读）"))
        card_path.grid(row=0, column=1, sticky="nsew", pady=(0, 12))
        row = tk.Frame(card_path.body, bg=theme.panel)
        row.pack(fill=tk.X, pady=(0, 6))
        tk.Label(row, text=tr("源"), bg=theme.panel, fg=theme.muted).pack(side=tk.LEFT)
        self.var_src = tk.StringVar()
        self.cmb_src = ttk.Combobox(row, textvariable=self.var_src, width=14)
        self.cmb_src.pack(side=tk.LEFT, padx=(4, 8))
        tk.Label(row, text=tr("目的"), bg=theme.panel, fg=theme.muted).pack(side=tk.LEFT)
        self.var_dst = tk.StringVar()
        self.cmb_dst = ttk.Combobox(row, textvariable=self.var_dst, width=14)
        self.cmb_dst.pack(side=tk.LEFT, padx=(4, 8))
        WButton(row, text=tr("追踪"), command=self.run_path).pack(side=tk.LEFT, padx=(0, 6))
        WButton(row, text=tr("在拓扑上高亮"), command=self.highlight_on_topology).pack(side=tk.LEFT)
        self.var_path = tk.StringVar(value=tr("输入起点与终点后点「追踪」"))
        tk.Label(card_path.body, textvariable=self.var_path, bg=theme.panel,
                 fg=theme.fg, font=FONT_SMALL, anchor="w", justify=tk.LEFT,
                 wraplength=320).pack(fill=tk.X)

        # ── 漂移扫描 ──
        card_drift = SectionCard(body, title=tr("配置漂移"),
                                 desc=tr("与最近快照对比现网，只报有变化的设备"))
        card_drift.grid(row=1, column=1, sticky="nsew")
        self.btn_drift = WButton(card_drift.body, text=tr("立即扫描"),
                                 command=self.run_drift)
        self.btn_drift.pack(anchor="w", pady=(0, 6))
        self.var_drift = tk.StringVar(value=tr("尚未扫描"))
        settings = self.app.settings
        self.var_drift_daily = tk.BooleanVar(value=bool(settings.get("drift_daily", False)))
        self.var_drift_hours = tk.StringVar(value=str(settings.get("drift_hours", 24)))
        self._drift_interval = max(1.0, float(settings.get("drift_hours", 24))) * 3600
        self._last_drift = time.monotonic()
        daily_row = tk.Frame(card_drift.body, bg=theme.panel)
        daily_row.pack(fill=tk.X, pady=(0, 6))
        tk.Checkbutton(daily_row, text=tr("每日自动检查"), variable=self.var_drift_daily,
                       command=self._toggle_daily, bg=theme.panel, fg=theme.fg,
                       selectcolor=theme.panel_alt, activebackground=theme.panel,
                       activeforeground=theme.fg, highlightthickness=0, bd=0,
                       font=FONT_SMALL, cursor="hand2").pack(side=tk.LEFT)
        tk.Label(daily_row, text=tr("周期(小时)"), bg=theme.panel, fg=theme.muted,
                 font=FONT_SMALL).pack(side=tk.LEFT, padx=(10, 4))
        tk.Entry(daily_row, textvariable=self.var_drift_hours, width=5, font=FONT_SMALL,
                 bg=theme.panel_alt, fg=theme.fg, relief=tk.FLAT,
                 highlightthickness=1, highlightbackground=theme.line).pack(side=tk.LEFT)
        tk.Label(card_drift.body, textvariable=self.var_drift, bg=theme.panel,
                 fg=theme.muted, font=FONT_SMALL, anchor="w", justify=tk.LEFT,
                 wraplength=320).pack(fill=tk.X)

        # ── 设备健康（SNMP） ──
        card_health = SectionCard(body, title=tr("设备健康（SNMPv2c）"),
                                  desc=tr("标准 OID：CPU / 内存 / uptime；按 OID 单独报错"))
        card_health.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        hrow = tk.Frame(card_health.body, bg=theme.panel)
        hrow.pack(fill=tk.X, pady=(0, 6))
        tk.Label(hrow, text=tr("设备"), bg=theme.panel, fg=theme.muted,
                 font=FONT_SMALL).pack(side=tk.LEFT)
        self.var_health_device = tk.StringVar()
        self.cmb_health = ttk.Combobox(hrow, textvariable=self.var_health_device,
                                       width=26, font=FONT_SMALL)
        self.cmb_health.pack(side=tk.LEFT, padx=(6, 10))
        tk.Label(hrow, text="Community", bg=theme.panel, fg=theme.muted,
                 font=FONT_SMALL).pack(side=tk.LEFT)
        self.var_health_community = tk.StringVar(value="public")
        tk.Entry(hrow, textvariable=self.var_health_community, width=12,
                 font=FONT_SMALL, bg=theme.panel_alt, fg=theme.fg, relief=tk.FLAT,
                 highlightthickness=1,
                 highlightbackground=theme.line).pack(side=tk.LEFT, padx=(6, 10))
        self.btn_health = WButton(hrow, text=tr("采样"), command=self.run_health)
        self.btn_health.pack(side=tk.LEFT)
        self.var_health = tk.StringVar(value=tr("选择设备后点「采样」"))
        tk.Label(card_health.body, textvariable=self.var_health, bg=theme.panel,
                 fg=theme.fg, font=FONT_SMALL, anchor="w", justify=tk.LEFT,
                 wraplength=720).pack(fill=tk.X)
        self._health_busy = False

        self._drift_busy = False
        self.refresh()

    # ── 数据 ──
    def refresh(self):
        hosts = [d.host for d in self.app.inventory.devices]
        if hasattr(self, "cmb_device"):
            values = [f"{getattr(d, 'display_name', '') or d.host} ({d.host})"
                      for d in self.app.inventory.devices]
            self.cmb_device["values"] = values
            if values and not self.var_device.get():
                self.var_device.set(values[0])
        if hasattr(self, "var_src"):
            names = sorted(self.app.controller_store.graph.nodes)
            self.cmb_src["values"] = names
            self.cmb_dst["values"] = names
        return hosts

    def _selected_host(self) -> str:
        text = self.var_device.get()
        if "(" in text and text.endswith(")"):
            return text.rsplit("(", 1)[1][:-1]
        return text.strip()

    def run_compliance(self, all_devices: bool = False):
        store = self.app.controller_store
        backups = getattr(store, "backups", None)
        if backups is None:
            toast(self.app, tr("未配置备份目录，无法做合规检查"), "warn")
            return
        hosts = [d.host for d in self.app.inventory.devices] if all_devices else [
            self._selected_host()]
        hosts = [h for h in hosts if h]
        if not hosts:
            toast(self.app, tr("清单里没有设备"), "info")
            return
        rows, tags = [], []
        scores = []
        for host in hosts[:50]:
            entry = backups.latest(host)
            if entry is None:
                rows.append((host, "—", tr("提示"), tr("没有配置快照"), ""))
                tags.append(("info",))
                continue
            result = compliance_report(backups.read(entry), host)
            scores.append(result["score"])
            if not result["findings"]:
                rows.append((host, str(result["score"]), "OK", tr("未发现违规"), ""))
                tags.append(("ok",))
                continue
            for finding in result["findings"]:
                rows.append((host, str(result["score"]), finding["severity"],
                             finding["title"],
                             trf("第{0}行 {1}", finding['line_no'], finding['evidence']).strip()))
                tags.append((finding["severity"],))
        self.table.set_rows(rows, tags_by_row=tags)
        if scores:
            self.var_score.set(
                trf("已检查 {0} 台，平均 {1} 分，最低 {2} 分", len(scores), sum(scores) // len(scores), min(scores)))
        else:
            self.var_score.set(tr("没有可用快照：先到「设备清单」做一次备份"))

    def run_path(self):
        src = self.var_src.get().strip()
        dst = self.var_dst.get().strip()
        if not src or not dst:
            toast(self.app, tr("请填写起点与终点"), "info")
            return
        result = shortest_path(self.app.controller_store.graph, src, dst)
        self.var_path.set(describe_path(result))

    def highlight_on_topology(self):
        src = self.var_src.get().strip()
        dst = self.var_dst.get().strip()
        if not src or not dst:
            toast(self.app, tr("请填写起点与终点"), "info")
            return
        self.app.show("topology")
        page = self.app.pages.get("topology")
        if page is not None and hasattr(page, "show_path"):
            description = page.show_path(src, dst)
            toast(self.app, description, "info" if tr("不可达") not in description else "warn")

    def _toggle_daily(self):
        """持久化自动检查开关；周期改动下次生效。"""
        from jalur.lib.settings import save_settings

        enabled = bool(self.var_drift_daily.get())
        try:
            hours = max(1.0, float(self.var_drift_hours.get() or 24))
        except ValueError:
            hours = 24.0
            self.var_drift_hours.set("24")
        self._drift_interval = hours * 3600
        self.app.settings["drift_daily"] = enabled
        self.app.settings["drift_hours"] = hours
        save_settings(self.app.settings, self.app.base_dir)
        if enabled:
            self._last_drift = 0.0          # 开启后尽快跑一次
            self._schedule_drift()
            toast(self.app, f"已开启自动漂移检查（每 {hours:g} 小时）", "ok")
        else:
            toast(self.app, tr("已关闭自动漂移检查"), "info")

    def _schedule_drift(self):
        if not self.var_drift_daily.get():
            return
        if time.monotonic() - self._last_drift >= self._drift_interval:
            self._last_drift = time.monotonic()
            self.run_drift()
        try:
            self.app.after(60000, self._schedule_drift)
        except Exception:      # noqa: BLE001  页面销毁后停止轮询
            pass

    def run_health(self):
        """后台采样一台设备（网络操作不占主线程）。"""
        if self._health_busy:
            return
        host = self._selected_host()
        if not host:
            toast(self.app, tr("请先选择设备"), "info")
            return
        device = next((d for d in self.app.inventory.devices if d.host == host), None)
        if device is None:
            toast(self.app, trf("清单里没有 {0}", host), "warn")
            return
        community = (self.var_health_community.get() or "public").strip()
        self._health_busy = True
        self.btn_health.set_loading(True)
        self.var_health.set(tr("采样中…"))

        def worker():
            from jalur.lib.health import collect
            try:
                result = collect(device, community)
            except Exception as exc:      # noqa: BLE001
                result = {"ok": False, "error": str(exc)}
            self.app.post_ui(lambda r=result: self._health_done(r))

        threading.Thread(target=worker, daemon=True).start()

    def _health_done(self, result: dict):
        self._health_busy = False
        self.btn_health.set_loading(False)
        if result.get("error"):
            self.var_health.set(trf("采样失败：{0}", result['error']))
            return
        parts = []
        if "cpu_util" in result:
            parts.append(f"CPU {result['cpu_util']}%")
        if "mem_util" in result:
            parts.append(trf("内存 {0}%", result['mem_util']))
        if "uptime_hours" in result:
            parts.append(trf("运行 {0} 小时", result['uptime_hours']))
        errors = result.get("errors", {})
        text = " · ".join(parts) if parts else tr("没有取到可用指标")
        if errors:
            text += trf("；失败 {0} 项：{1}", len(errors), next(iter(errors)))
        self.var_health.set(text)

    def run_drift(self):
        if self._drift_busy:
            return
        self._drift_busy = True
        self.btn_drift.set_loading(True)
        self.var_drift.set(tr("扫描中…"))
        store = self.app.controller_store

        def worker():
            try:
                result = drift_scan(store)
            except Exception as exc:      # noqa: BLE001
                result = {"error": str(exc)}
            self.app.post_ui(lambda r=result: self._drift_done(r))

        threading.Thread(target=worker, daemon=True).start()

    def _drift_done(self, result: dict):
        self._drift_busy = False
        self.btn_drift.set_loading(False)
        if "error" in result:
            self.var_drift.set(trf("扫描失败：{0}", result['error']))
            toast(self.app, tr("漂移扫描失败"), "warn")
            return
        drifted = result.get("drifted", [])
        errors = result.get("errors", [])
        if drifted:
            names = "、".join(d["hostname"] or d["device"] for d in drifted[:5])
            self.var_drift.set(trf("发现 {0} 台漂移：{1}", len(drifted), names))
            toast(self.app, trf("{0} 台设备配置有变化", len(drifted)), "warn")
            for item in drifted:
                self.app.event_bus.publish(
                    "config.drift", trf("配置漂移：{0}", item['hostname'] or item['device']),
                    severity="warning", device=item["device"])
        else:
            self.var_drift.set(trf("已扫描 {0} 台，配置一致", result.get('scanned', 0)))
        if errors:
            self.var_drift.set(self.var_drift.get() + trf("；{0} 台连接失败", len(errors)))
