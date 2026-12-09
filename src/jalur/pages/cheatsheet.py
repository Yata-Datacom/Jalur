"""命令速查工作区页面。"""
from __future__ import annotations
from jalur.i18n import tr, trf

import tkinter as tk

from jalur.lib import cheatsheet
from jalur.theme import FONT_MONO, theme
from jalur.widgets import DataTable, Page, page_header


def header(title, desc, page):
    page_header(page, title, desc, tr("运维 / 命令速查"))


class CheatPage(Page):
    def __init__(self, master, app):
        super().__init__(master, app)
        header(tr("命令速查"), tr("场景 × 厂商 CLI 备忘；输入关键字即时过滤，双击行复制"), self)
        body = tk.Frame(self, bg=theme.bg)
        body.pack(fill=tk.BOTH, expand=True, padx=16, pady=(0, 12))
        row = tk.Frame(body, bg=theme.bg)
        row.pack(fill=tk.X, pady=(2, 6))
        tk.Label(row, text=tr("搜索:"), bg=theme.bg, fg=theme.muted).pack(side=tk.LEFT)
        self.ent = tk.Entry(row, bg=theme.panel, fg=theme.fg, relief=tk.FLAT, font=FONT_MONO, width=40, insertbackground=theme.fg)
        self.ent.pack(side=tk.LEFT, padx=(6, 0), ipady=4)
        self.ent.bind("<KeyRelease>", lambda e: self.refresh())
        self.var_count = tk.StringVar()
        tk.Label(row, textvariable=self.var_count, bg=theme.bg, fg=theme.muted, font=("", 9)).pack(side=tk.RIGHT)
        self.table = DataTable(
            body,
            columns=("scene", "vendor", "title", "cmd"),
            headings={"scene": tr("场景"), "vendor": tr("厂商"),
                      "title": tr("标题"), "cmd": tr("命令 / 说明")},
            widths={"scene": 110, "vendor": 130, "title": 180, "cmd": 440},
            height=18)
        self.table.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        self.tree = self.table.tree
        self.tree.bind("<Double-1>", self._copy)
        self.refresh()

    def refresh(self):
        rows = cheatsheet.search(self.ent.get())
        self.table.set_rows(rows)
        self.var_count.set(trf("{0} 条", len(rows)))

    def _copy(self, _ev=None):
        sel = self.tree.selection()
        if not sel:
            return
        self.app.clipboard_clear()
        self.app.clipboard_append(self.tree.item(sel[0], "values")[3])
        self.app.set_status(tr("已复制到剪贴板"))

