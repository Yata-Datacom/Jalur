"""widgets.py — 可复用 UI 组件库（云控制台风格，渐变为主视觉）。

  page_header  页面标题区（标题 + 说明 + 品牌强调线 + 右侧动作槽）
  Card         白色卡片容器（统一边框/圆角感/内边距）
  StatCard     总览统计卡（大数字 + 标签 + 打开按钮，顶部强调条）
  PillLabel    状态徽章（语义色：ok/warn/err/info）
  make_table   标准数据表（表头/列宽/斑马纹一次配好）
  DataTable    列表页统一组件（set_rows 批量渲染 + 斑马纹 + 选中保持）
  EmptyState   空状态占位
"""
from __future__ import annotations
from jalur.i18n import tr, trf

import contextlib
import os

import math

import tkinter as tk
from tkinter import ttk

from .theme import FONT, FONT_BOLD, FONT_SMALL, CONTENT_PAD, on_color, theme


def _lerp(c1: str, c2: str, t: float) -> str:
    """两个 #rrggbb 颜色之间线性插值。"""
    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    return f"#{int(r1 + (r2 - r1) * t):02x}{int(g1 + (g2 - g1) * t):02x}{int(b1 + (b2 - b1) * t):02x}"


class GradientFrame(tk.Canvas):
    """渐变背景容器：横向/纵向线性渐变，随尺寸变化重绘。

    性能设计：
      * 按 4px 分块绘制（视觉无损，绘制对象数量减 75%）；
      * 尺寸未变化时跳过重绘；
      * <Configure> 高频触发时用 after(16ms) 合并为一次绘制（防抖）。
    """

    _STEP = 4  # 渐变分块像素

    def __init__(self, master, c1: str, c2: str, direction: str = "h", **kw):
        super().__init__(master, highlightthickness=0, bd=0, **kw)
        self._c1, self._c2, self._dir = c1, c2, direction
        self._last_size = (0, 0)
        self._pending = False
        self.bind("<Configure>", self._on_configure)

    def set_colors(self, c1: str, c2: str):
        self._c1, self._c2 = c1, c2
        self._last_size = (0, 0)  # 强制重绘
        self.repaint()

    def _on_configure(self, _event=None):
        if self._pending:
            return
        self._pending = True
        self.after(16, self._debounced_repaint)

    def _debounced_repaint(self):
        self._pending = False
        if not self.winfo_exists():
            return
        size = (self.winfo_width(), self.winfo_height())
        if size == self._last_size:
            return
        self.repaint()

    def repaint(self):
        if not self.winfo_exists():
            return
        w = max(self.winfo_width(), 1)
        h = max(self.winfo_height(), 1)
        self._last_size = (w, h)
        self.delete("all")
        n = h if self._dir == "v" else w
        step = self._STEP
        for i in range(0, n, step):
            color = _lerp(self._c1, self._c2, i / max(1, n - 1))
            if self._dir == "v":
                self.create_line(0, i, w, i + step, fill=color)
            else:
                self.create_line(i, 0, i + step, h, fill=color)


class Card(tk.Frame):
    """标准卡片容器：panel 底色 + 1px 边框 + 统一内边距。"""

    def __init__(self, master, title: str = "", padding: int = 14, **kw):
        super().__init__(master, bg=theme.panel,
                         highlightbackground=theme.line, highlightthickness=1, **kw)
        self.body = tk.Frame(self, bg=theme.panel)
        self.body.pack(fill=tk.BOTH, expand=True, padx=padding, pady=padding)
        if title:
            tk.Label(self.body, text=title, bg=theme.panel, fg=theme.fg,
                     font=FONT_BOLD).pack(anchor="w", pady=(0, 8))


class Page(tk.Frame):
    """工作区页面基类：持有 app 引用（inventory/controller_api 等）。"""

    def __init__(self, master, app):
        super().__init__(master, bg=theme.bg)
        self.app = app


class PageHeader(tk.Frame):
    """控制台页面头：面包屑 + 标题 + 说明 + 右侧动作槽（DLUX 风格）。

    用法：``hdr = PageHeader(self, "拓扑", "实时链路视图", "控制器 / 拓扑")``；
    动作按钮塞进 ``hdr.actions``。
    """

    def __init__(self, parent, title: str, desc: str = "", crumb: str = ""):
        super().__init__(parent, bg=theme.bg)
        row = tk.Frame(self, bg=theme.bg)
        row.pack(fill=tk.X, pady=(0, 10))
        left = tk.Frame(row, bg=theme.bg)
        left.pack(side=tk.LEFT, fill=tk.X, expand=True)
        if crumb:
            tk.Label(left, text=crumb, bg=theme.bg, fg=theme.faint,
                     font=FONT_SMALL).pack(anchor="w")
        tk.Label(left, text=title, bg=theme.bg, fg=theme.fg,
                 font=("Microsoft YaHei UI", 16, "bold")).pack(anchor="w")
        if desc:
            tk.Label(left, text=desc, bg=theme.bg, fg=theme.muted,
                     font=FONT_SMALL).pack(anchor="w", pady=(2, 0))
        self.actions = tk.Frame(row, bg=theme.bg)
        self.actions.pack(side=tk.RIGHT, anchor="e")


def page_header(parent: tk.Frame, title: str, desc: str = "", crumb: str = "") -> PageHeader:
    """页面标题区（控制台风格）。返回 PageHeader，可用 .actions 追加动作按钮。"""
    hdr = PageHeader(parent, title, desc, crumb)
    hdr.pack(fill=tk.X, padx=CONTENT_PAD, pady=(CONTENT_PAD, 8))
    return hdr


class WButton(tk.Button):
    """语义化按钮：按传入的语义色自动保证前景/背景对比度 + 完整交互反馈。

    六态视觉：
      normal（语义底色）/ hover（±8% 亮度）/ press（±18% 更明显）/
      focus（同 hover 描边）/ disabled（50% 淡化字色）/ loading（文字切换）
    """

    def __init__(self, master, **kw):
        bg = kw.pop("bg", None)
        fg = kw.pop("fg", None)
        ab = kw.pop("activebackground", None)
        af = kw.pop("activeforeground", None)
        deep = getattr(theme, "accent_deep", theme.accent)
        # 强色底上的字必须算出来：不同皮肤的强调色明暗差很远，
        # 写死白字会出现"白字压浅色底"（松石 #2DD4BF 上就看不见）
        strong = {theme.accent: (deep, on_color(deep)),
                  deep: (deep, on_color(deep)),
                  theme.ok: (theme.ok, on_color(theme.ok)),
                  theme.warn: (theme.warn, on_color(theme.warn)),
                  theme.err: (theme.err, on_color(theme.err)),
                  theme.header1: (theme.header1, on_color(theme.header1)),
                  theme.header2: (theme.header2, on_color(theme.header2))}
        if bg in strong:
            use_bg, use_fg = strong[bg]
            # 强色：hover 提亮、press 压暗（色相不变，仅亮度变化）
            self._c_hover = _lerp(use_bg, "#ffffff", 0.12)
            self._c_press = _lerp(use_bg, "#000000", 0.18)
            self._fg_hover = use_fg
            self._fg_press = use_fg
            kw["activebackground"] = ab or self._c_press
            kw["activeforeground"] = af or use_fg
            kw["disabledforeground"] = theme.muted
            self._is_strong = True
        else:
            use_bg = theme.panel
            use_fg = fg or theme.fg
            # ghost：hover 淡淡高亮，press 更深
            self._c_hover = _lerp(theme.panel, theme.fg, 0.08)
            self._c_press = _lerp(theme.panel, theme.fg, 0.16)
            self._fg_hover = theme.fg
            self._fg_press = theme.fg
            kw["highlightbackground"] = theme.line
            kw["highlightthickness"] = 1
            kw["activebackground"] = ab or self._c_press
            kw["activeforeground"] = af or theme.fg
            kw["disabledforeground"] = theme.muted
            self._is_strong = False
        kw["bg"] = use_bg
        kw["fg"] = use_fg
        self._c_normal = use_bg
        self._fg_normal = use_fg
        kw.setdefault("relief", tk.FLAT)
        kw.setdefault("cursor", "hand2")
        kw.setdefault("font", FONT)
        super().__init__(master, **kw)
        # 交互反馈绑定（disabled 时忽略）
        self.bind("<Enter>", lambda e: self._feedback(self._c_hover, self._fg_hover))
        self.bind("<Leave>", lambda e: self._feedback(self._c_normal, self._fg_normal))
        self.bind("<ButtonPress-1>", lambda e: self._feedback(self._c_press, self._fg_press))
        self.bind("<ButtonRelease-1>",
                  lambda e: self._feedback(self._c_hover, self._fg_hover))

    def _feedback(self, bg: str, fg: str):
        if str(self.cget("state")) == "disabled":
            return
        self.config(bg=bg, fg=fg)

    def set_loading(self, loading: bool, loading_text: str = tr("处理中…")):
        """提交 loading 态：切换文字并禁用，完成后用 set_loading(False) 恢复。"""
        if loading:
            self._text_before = self.cget("text")
            self.config(text=loading_text, state=tk.DISABLED)
        else:
            self.config(text=getattr(self, "_text_before", tr("确定")), state=tk.NORMAL)




# ══════════════════════════════════════════════════════════════════════
# 云控制台规范组件（Tag / Skeleton / Toast / Drawer / ScrollFrame）
# ══════════════════════════════════════════════════════════════════════

class Tag(tk.Label):
    """状态标签：soft 底 + 强色字 + 文字标签（不只靠颜色区分）。"""

    KINDS = {
        "ok": ("success_soft", "success", tr("✓ 正常")),
        "success": ("success_soft", "success", tr("✓ 成功")),
        "warn": ("warn_soft", "warn", tr("▲ 待复核")),
        "error": ("err_soft", "err", tr("✖ 失败")),
        "info": ("accent_soft", "accent", tr("ℹ 信息")),
        "new": ("warn_soft", "warn", tr("★ 新增")),
        "known": ("success_soft", "success", tr("✓ 已知")),
        "online": ("success_soft", "success", tr("● 在线")),
        "offline": ("neutral_soft", "muted", tr("○ 离线")),
    }

    def __init__(self, master, text: str = "", kind: str = "info", **kw):
        soft = getattr(theme, f"{self.KINDS.get(kind, ('accent_soft',))[0]}",
                       theme.accent_soft)
        strong = getattr(theme, self.KINDS.get(kind, ("", "accent"))[1], theme.accent)
        default_text = self.KINDS.get(kind, ("", "", text))[2]
        super().__init__(master, text=text or default_text, bg=soft, fg=strong,
                         padx=8, pady=2, font=FONT_SMALL, **kw)

    def set_kind(self, text: str, kind: str):
        soft = getattr(theme, f"{self.KINDS.get(kind, ('accent_soft',))[0]}",
                       theme.accent_soft)
        strong = getattr(theme, self.KINDS.get(kind, ("", "accent"))[1], theme.accent)
        self.config(text=text, bg=soft, fg=strong)


class Skeleton(tk.Frame):
    """加载骨架屏：若干灰色占位条，模拟内容块。"""

    def __init__(self, master, rows: int = 4, width: int = 0):
        super().__init__(master, bg=theme.panel)
        self._bars: list[tk.Frame] = []
        for i in range(rows):
            bar = tk.Frame(self, bg=theme.panel_alt, height=14)
            if width:
                bar.configure(width=width)
                bar.pack(anchor="w", padx=16, pady=8)
            else:
                bar.pack(anchor="w", padx=16, pady=8, fill=tk.X)
            self._bars.append(bar)

    @staticmethod
    def attach(parent, rows: int = 4) -> Skeleton:
        sk = Skeleton(parent, rows=rows)
        sk.pack(fill=tk.X, padx=10, pady=10)
        return sk

    def destroy(self):  # noqa: D102
        super().destroy()


class Toast(tk.Toplevel):
    """应用内通知（右下角，自动消失）——替代成功/提示类 messagebox。"""

    KIND_BG = {"ok": "success", "err": "danger", "warn": "warn", "info": "accent"}
    KIND_ICON = {"ok": "✓", "err": "✖", "warn": "▲", "info": "ℹ"}

    def __init__(self, app, text: str, kind: str = "info", ms: int = 2600):
        super().__init__(app)
        self.overrideredirect(True)
        bg = getattr(theme, self.KIND_BG.get(kind, "accent"))
        fg = on_color(bg)
        tk.Label(self, text=f" {self.KIND_ICON.get(kind, '')} {text} ",
                 bg=bg, fg=fg, font=FONT, padx=16, pady=10).pack()
        self.update_idletasks()
        x = app.winfo_x() + app.winfo_width() - self.winfo_width() - 24
        y = app.winfo_y() + app.winfo_height() - self.winfo_height() - 44
        self.geometry(f"+{x}+{y}")
        self.after(ms, self.destroy)


def toast(app, text: str, kind: str = "info", ms: int = 2600) -> None:
    try:
        Toast(app, text, kind, ms)
    except tk.TclError:
        pass


class Drawer(tk.Toplevel):
    """右侧抽屉（480/560px）：编辑表单/详情首选容器。

    用法：Drawer(parent, title, width)；内容放 self.body；close() 关闭。
    """

    def __init__(self, parent, title: str, width: int = 480):
        super().__init__(parent)
        self.title(title)
        self.configure(bg=theme.panel)
        self.transient(parent)
        parent_x = parent.winfo_x()
        parent_w = parent.winfo_width()
        parent_h = parent.winfo_height()
        w = width if width in (480, 560) else 480
        h = max(480, int(parent_h * 0.92))
        x = parent_x + parent_w - w - 12
        y = parent.winfo_y() + 30
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.body = tk.Frame(self, bg=theme.panel)
        self.body.pack(fill=tk.BOTH, expand=True, padx=16, pady=12)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: self.close())

    def close(self):
        self.destroy()


class ScrollFrame(tk.Frame):
    """纵向滚动容器：内容放 self.inner（业务控件包一层即可内部滚动）。"""

    def __init__(self, master, **kw):
        super().__init__(master, bg=theme.bg, **kw)
        self.canvas = tk.Canvas(self, bg=theme.bg, highlightthickness=0)
        self.vsb = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.vsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.inner = tk.Frame(self.canvas, bg=theme.bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", self._on_canvas)
        # 滚轮：内容超出一屏时要能滚。Windows 是 <MouseWheel>（delta 是 120 的倍数），
        # X11 是 Button-4/5，两种都绑上。
        for widget in (self.canvas, self.inner):
            widget.bind("<MouseWheel>", self._on_wheel)
            widget.bind("<Button-4>", lambda e: self._scroll(-1))
            widget.bind("<Button-5>", lambda e: self._scroll(1))

    def _on_wheel(self, event):
        delta = int(getattr(event, "delta", 0))
        self._scroll(-1 if delta > 0 else 1)

    def _scroll(self, steps: int):
        self.canvas.yview_scroll(steps, "units")

    def _on_inner(self, _e):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas(self, e):
        self.canvas.itemconfigure(self._win, width=e.width)



def stat_card(parent, title: str, desc: str, command=None) -> tk.Label:
    """总览统计卡：顶部强调条 + 大数字（返回数字 Label 供刷新）+ 打开按钮。"""
    card = tk.Frame(parent, bg=theme.panel,
                    highlightbackground=theme.line, highlightthickness=1)
    tk.Frame(card, bg=theme.accent, height=3).pack(fill=tk.X)
    tk.Label(card, text=title, bg=theme.panel, fg=theme.muted,
             font=FONT_SMALL).pack(anchor="w", padx=16, pady=(12, 0))
    stat = tk.Label(card, text="—", bg=theme.panel, fg=theme.accent,
                    font=("Microsoft YaHei UI", 20, "bold"))
    stat.pack(anchor="w", padx=16)
    tk.Label(card, text=desc, bg=theme.panel, fg=theme.muted,
             font=FONT_SMALL).pack(anchor="w", padx=16)
    tk.Button(card, text=tr("打开 →"), bg=theme.accent_soft, fg=theme.fg, relief=tk.FLAT,
              activebackground=theme.accent, activeforeground="white", cursor="hand2",
              font=FONT_SMALL, command=command).pack(anchor="w", padx=16, pady=(4, 12))
    return stat


StatCard = stat_card  # 类名别名（历史接口）


_wall_cache: dict[tuple, tk.PhotoImage] = {}
_WALL_CACHE_MAX = 3      # resize 时只保留最近几个尺寸的壁纸


def draw_wallpaper(path: str, w: int, h: int):
    """把用户图片裁剪铺满 (w,h) 并转 PhotoImage；PIL 缺失/文件无效返回 None。

    结果按 (路径, 宽, 高) 缓存，避免窗口拖动时反复缩放。
    """
    if not path or w < 10 or h < 10:
        return None
    try:
        from PIL import Image, ImageOps, ImageTk
    except ImportError:
        return None
    if not os.path.isfile(path):
        return None
    key = (os.path.abspath(path), w, h)
    if key in _wall_cache:
        return _wall_cache[key]
    try:
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            fitted = ImageOps.fit(im, (w, h))
            photo = ImageTk.PhotoImage(fitted)
    except Exception:
        return None
    _wall_cache[key] = photo
    while len(_wall_cache) > _WALL_CACHE_MAX:      # 防止 resize 时缓存无限膨胀
        _wall_cache.pop(next(iter(_wall_cache)))
    return photo


def pill_text(text: str, kind: str) -> str:
    """状态列的文本徽章（表格里用 tag 上色）。"""
    marks = {"ok": "● ", "warn": "▲ ", "err": "✖ ", "info": "ℹ "}
    return marks.get(kind, "") + text


def make_table(parent, columns: list[str], headings: dict[str, str],
               widths: dict[str, int], height: int = 15,
               selectmode: str = "browse") -> tuple[tk.Frame, ttk.Treeview]:
    """标准数据表：外框 + 表头 + 斑马纹 tag。返回 (容器, treeview)。"""
    wrap = tk.Frame(parent, bg=theme.line,
                    highlightbackground=theme.line, highlightthickness=1)
    tree = ttk.Treeview(wrap, columns=columns, show="headings", height=height,
                        selectmode=selectmode)
    for c in columns:
        tree.heading(c, text=headings[c])
        tree.column(c, width=widths[c], anchor="center" if c in ("port", "state",
                    "status", "alive", "delay", "critical", "warn", "cost", "sev")
                    else "w", stretch=True)
    vsb = ttk.Scrollbar(wrap, orient=tk.VERTICAL, command=tree.yview)
    tree.configure(yscrollcommand=vsb.set)
    tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    vsb.pack(side=tk.RIGHT, fill=tk.Y)
    tree.tag_configure("even", background=theme.panel)
    tree.tag_configure("odd", background=theme.panel_alt)
    return wrap, tree


def zebra(tree: ttk.Treeview, iid: str, index: int):
    """插入行后调用：按奇偶行打斑马纹 tag。"""
    tags = list(tree.item(iid, "tags"))
    tags.append("even" if index % 2 == 0 else "odd")
    tree.item(iid, tags=tags)


# 列名 → 居中锚定（与 make_table 同一套规则，视觉不漂移）
_CENTER_COLS = ("port", "state", "status", "alive", "delay", "critical",
                "warn", "cost", "sev")


class _CompatTreeview(ttk.Treeview):
    """Treeview 的跨版本兼容层。

    Python 3.14 起 ``cget("show")`` / ``tree["show"]`` 返回元组
    （Tk 把选项按列表解析，元素是惰性字符串对象），旧版本返回
    空格分隔的字符串。这里统一归一回字符串形态，让
    ``tree.cget("show") == "headings"`` 这类判断在所有版本一致。
    """

    @staticmethod
    def _normalize(item, value):
        if str(item) == "show" and isinstance(value, tuple):
            return " ".join(str(part) for part in value)
        return value

    def cget(self, key):
        return self._normalize(key, super().cget(key))

    def __getitem__(self, item):
        return self._normalize(item, super().__getitem__(item))


class DataTable(tk.Frame):
    """列表页统一组件（R1）：外框 + 表头 + 斑马纹 + 选中保持。

    页面只管 ``set_rows(rows)``，不再各写一套 insert + zebra 循环；
    刷新前后用 ``preserve_selection()`` 包住即可保住用户勾选。
    行 iid 固定为字符串行号（"0"、"1"、…），页面可按 iid 反查数据下标。
    ``table.tree`` 暴露底层 Treeview，习惯直接操作树的旧代码仍然可用。
    """

    def __init__(self, master, columns, headings, widths,
                 height: int = 15, selectmode: str = "browse"):
        super().__init__(master, bg=theme.line,
                         highlightbackground=theme.line, highlightthickness=1)
        self._columns = list(columns)
        self._tree = _CompatTreeview(self, columns=self._columns, show="headings",
                                     height=height, selectmode=selectmode)
        for c in self._columns:
            self._tree.heading(c, text=headings[c])
            self._tree.column(c, width=widths[c],
                              anchor="center" if c in _CENTER_COLS else "w",
                              stretch=True)
        vsb = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self._tree.yview)
        self._tree.configure(yscrollcommand=vsb.set)
        self._tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        self._retint()

    def _retint(self):
        """按当前主题重配斑马纹色（页面重建时自然拿到新主题）。"""
        self._tree.tag_configure("even", background=theme.panel)
        self._tree.tag_configure("odd", background=theme.panel_alt)

    @property
    def tree(self) -> ttk.Treeview:
        """底层 Treeview（表头点击排序、tag_configure 等高级用法走这里）。"""
        return self._tree

    def set_rows(self, rows, tags_by_row=None) -> None:
        """整表重建：rows 为值元组列表；tags_by_row 给每行附加 tag（如状态着色）。

        传入 tag 不会覆盖斑马纹——zebra 在后，前景/背景各取所需。
        """
        children = self._tree.get_children()
        if children:
            self._tree.delete(*children)
        for i, row in enumerate(rows):
            tags = ["even" if i % 2 == 0 else "odd"]
            if tags_by_row is not None and i < len(tags_by_row) and tags_by_row[i]:
                tags.extend(tags_by_row[i])
            self._tree.insert("", "end", iid=str(i), values=tuple(row), tags=tags)

    def selected_indices(self) -> list[int]:
        """当前选中行的下标（升序）。未知 iid 忽略。"""
        position = {iid: i for i, iid in enumerate(self._tree.get_children())}
        return sorted(position[iid] for iid in self._tree.selection()
                      if iid in position)

    @contextlib.contextmanager
    def preserve_selection(self):
        """刷新前后保持选中：按行下标记忆，行数变少时越界下标自动丢弃。"""
        keep = self.selected_indices()
        try:
            yield
        finally:
            children = self._tree.get_children()
            self._tree.selection_set(
                [children[i] for i in keep if 0 <= i < len(children)])


def empty_state(parent, text: str) -> tk.Label:
    return tk.Label(parent, text=text, bg=theme.bg, fg=theme.faint,
                    font=FONT_SMALL, pady=30)


def draw_line_chart(canvas: tk.Canvas, series: list[tuple[str, float]],
                    color: str | None = None, title: str = "",
                    empty_text: str = tr("暂无历史数据")) -> None:
    """在 Canvas 上绘制简易折线趋势图（坐标轴/网格/末值标注，纯 Token 配色）。"""
    canvas.delete("all")
    fg, muted, line = theme.fg, theme.muted, theme.line
    color = color or theme.accent
    w = max(canvas.winfo_width(), 400)
    h = max(canvas.winfo_height(), 240)
    pad_l, pad_r, pad_t, pad_b = 48, 20, 34, 34
    if not series:
        canvas.create_text(w / 2, h / 2, text=empty_text, fill=muted, font=FONT_SMALL)
        return
    values = [v for _l, v in series]
    vmin, vmax = min(values), max(values)
    if vmax == vmin:
        vmax = vmin + 1
    span = vmax - vmin
    x0, y0, x1, y1 = pad_l, pad_t, w - pad_r, h - pad_b
    canvas.create_line(x0, y0 - 6, x0, y1, fill=line)
    canvas.create_line(x0, y1, x1 + 6, y1, fill=line)
    for frac in (0, 0.5, 1.0):
        gy = y0 + (y1 - y0) * frac
        canvas.create_line(x0, gy, x1, gy, fill=line, dash=(2, 3))
        canvas.create_text(x0 - 6, gy, text=f"{vmax - span * frac:.0f}",
                           fill=muted, font=FONT_SMALL, anchor="e")
    n = len(series)
    def px(i):
        return x0 + (x1 - x0) * (i / max(1, n - 1))

    def py(v):
        return y1 - (y1 - y0) * ((v - vmin) / span)
    pts = []
    for i, (_label, v) in enumerate(series):
        pts += [px(i), py(v)]
    if n > 1:
        canvas.create_line(pts, fill=color, width=2, smooth=True)
    for i, (_label, v) in enumerate(series):
        r = 3
        canvas.create_oval(px(i) - r, py(v) - r, px(i) + r, py(v) + r,
                           fill=color, outline="")
    _lx, lv = series[-1]
    canvas.create_text(px(n - 1), py(lv) - 12, text=f"{lv:.0f}", fill=color,
                       font=FONT_SMALL)
    stride = max(1, math.ceil(n / 8))
    for i, (label, _v) in enumerate(series):
        if i % stride == 0 or i == n - 1:
            canvas.create_text(px(i), y1 + 12, text=label, fill=muted,
                               font=FONT_SMALL, angle=-30)
    if title:
        canvas.create_text(w / 2, 12, text=title, fill=fg, font=FONT_BOLD)


# ══════════════════════════════════════════════════════════════════════
# DLUX 控制台组件（SectionCard / StatTile / StatusDot / KeyValue）
# ══════════════════════════════════════════════════════════════════════

class SectionCard(tk.Frame):
    """白卡片：可选标题行（标题 + 说明 + 右侧动作槽）+ 内容区 ``body``。"""

    def __init__(self, master, title: str = "", desc: str = "", padding: int = 16, **kw):
        super().__init__(master, bg=theme.panel, highlightbackground=theme.line,
                         highlightthickness=1, **kw)
        self.header = tk.Frame(self, bg=theme.panel)
        self.body = tk.Frame(self, bg=theme.panel)
        self.actions = tk.Frame(self.header, bg=theme.panel)
        if title:
            self.header.pack(fill=tk.X, padx=padding, pady=(padding, 0))
            text = tk.Frame(self.header, bg=theme.panel)
            text.pack(side=tk.LEFT, fill=tk.X, expand=True)
            tk.Label(text, text=title, bg=theme.panel, fg=theme.fg,
                     font=FONT_BOLD).pack(anchor="w")
            if desc:
                tk.Label(text, text=desc, bg=theme.panel, fg=theme.muted,
                         font=FONT_SMALL).pack(anchor="w", pady=(2, 0))
            self.actions.pack(side=tk.RIGHT, anchor="ne")
            self.body.pack(fill=tk.BOTH, expand=True, padx=padding,
                           pady=(10, padding))
        else:
            self.body.pack(fill=tk.BOTH, expand=True, padx=padding, pady=padding)


class StatTile(tk.Frame):
    """KPI 磁贴：小标签 + 大数字 + 说明，左侧语义色竖条。"""

    def __init__(self, master, label: str, value: str = "—", hint: str = "",
                 tone: str = "accent", **kw):
        super().__init__(master, bg=theme.panel, highlightbackground=theme.line,
                         highlightthickness=1, **kw)
        self.stripe = tk.Frame(self, bg=getattr(theme, tone, theme.accent), width=3)
        self.stripe.pack(side=tk.LEFT, fill=tk.Y)
        inner = tk.Frame(self, bg=theme.panel)
        inner.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=14, pady=12)
        tk.Label(inner, text=label, bg=theme.panel, fg=theme.muted,
                 font=FONT_SMALL).pack(anchor="w")
        self.value_lbl = tk.Label(inner, text=value, bg=theme.panel, fg=theme.fg,
                                  font=("Microsoft YaHei UI", 20, "bold"))
        self.value_lbl.pack(anchor="w")
        self.hint_lbl = tk.Label(inner, text=hint, bg=theme.panel, fg=theme.faint,
                                 font=FONT_SMALL)
        self.hint_lbl.pack(anchor="w")

    def set(self, value=None, hint=None, tone=None):
        if value is not None:
            self.value_lbl.config(text=str(value))
        if hint is not None:
            self.hint_lbl.config(text=hint)
        if tone is not None:
            self.stripe.config(bg=getattr(theme, tone, theme.accent))


class StatusDot(tk.Frame):
    """状态点 + 文字（控制器在线/离线这类常驻状态）。"""

    TONES = {"ok": "ok", "warn": "warn", "err": "err", "info": "accent", "idle": "faint"}

    def __init__(self, master, text: str = "", tone: str = "ok", bg: str | None = None, **kw):
        bg = bg or theme.panel
        super().__init__(master, bg=bg, **kw)
        self.dot = tk.Canvas(self, width=10, height=10, bg=bg, highlightthickness=0)
        self.dot.pack(side=tk.LEFT, padx=(0, 6))
        self.label = tk.Label(self, text=text, bg=bg, fg=theme.muted, font=FONT_SMALL)
        self.label.pack(side=tk.LEFT)
        self.set(text, tone)

    def set(self, text: str, tone: str = "ok"):
        color = getattr(theme, self.TONES.get(tone, "accent"), theme.accent)
        self.dot.delete("all")
        self.dot.create_oval(1, 1, 9, 9, fill=color, outline="")
        self.label.config(text=text, fg=color)


class KeyValue(tk.Frame):
    """详情面板里的键值行：左灰标签 + 右值。"""

    def __init__(self, master, key: str, value: str = "", width: int = 9, **kw):
        super().__init__(master, bg=theme.panel, **kw)
        tk.Label(self, text=key, width=width, anchor="w", bg=theme.panel,
                 fg=theme.muted, font=FONT_SMALL).pack(side=tk.LEFT)
        self.value = tk.Label(self, text=value, anchor="w", bg=theme.panel,
                              fg=theme.fg, font=FONT_SMALL, justify=tk.LEFT)
        self.value.pack(side=tk.LEFT, fill=tk.X, expand=True)

    def set(self, value):
        self.value.config(text=str(value))


def empty_state_hint(parent, text: str, icon: str = "◌") -> tk.Frame:
    """带图标的空状态块（卡片正文里用）。"""
    box = tk.Frame(parent, bg=theme.panel)
    tk.Label(box, text=icon, bg=theme.panel, fg=theme.faint,
             font=("Microsoft YaHei UI", 24)).pack(pady=(18, 4))
    tk.Label(box, text=text, bg=theme.panel, fg=theme.muted,
             font=FONT_SMALL).pack(pady=(0, 18))
    return box
