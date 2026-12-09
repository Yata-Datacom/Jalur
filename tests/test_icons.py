"""test_icons.py — 侧栏图标（P0：手绘线性图标）。

三件事要守住：
  1. 导航里用到的每个图标 key 都存在（拼错 key 会画出空白）；
  2. 每个图标在**真实 Tk 画布**上都能画出东西，且不越界（不被裁掉半截）；
  3. 13 个图标互不相同——不能有两个长得一样（换句话说：看得懂）。
"""
from __future__ import annotations

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from netwright.icons import ICON_SIZE, ICON_KEYS, draw_icon, has_icon  # noqa: E402
from netwright.pages import NAV_GROUPS, PAGE_REGISTRY  # noqa: E402
from netwright.theme import theme  # noqa: E402


class _Recorder:
    """替身画布：记录绘图调用，用来比对图标是否雷同。"""

    def __init__(self):
        self.ops: list = []

    def config(self, **kw):
        pass

    def delete(self, *a):
        self.ops = []

    def create_line(self, *c, **kw):
        self.ops.append(("line", tuple(round(v, 3) for v in c)))

    def create_oval(self, *c, **kw):
        self.ops.append(("oval", tuple(round(v, 3) for v in c)))

    def create_rectangle(self, *c, **kw):
        self.ops.append(("rect", tuple(round(v, 3) for v in c)))

    def create_arc(self, *c, **kw):
        self.ops.append(("arc", tuple(round(v, 3) for v in c)))

    def create_text(self, *c, **kw):
        self.ops.append(("text", tuple(round(v, 3) for v in c)))


def _signature(key: str) -> tuple:
    rec = _Recorder()
    draw_icon(rec, key, "#FFFFFF")
    return tuple(rec.ops)


# ── 注册表一致性 ──────────────────────────────────────────────────────
def test_every_registered_icon_exists():
    for key, (_label, icon, _cls) in PAGE_REGISTRY.items():
        assert has_icon(icon), f"页面 {key} 的图标 {icon!r} 在 icons.py 里没有"
    for group, items in NAV_GROUPS:
        for key, _label, icon in items:
            assert has_icon(icon), f"分组 {group} 的 {key} 图标 {icon!r} 没有"


def test_nav_groups_match_page_registry():
    nav = {key: icon for _g, items in NAV_GROUPS for key, _l, icon in items}
    reg = {key: icon for key, (_l, icon, _c) in PAGE_REGISTRY.items()}
    assert nav == reg, "侧栏分组与页面注册表的图标不一致"


def test_icon_keyset_is_complete():
    """注册表用到全部图标——多画一个没人用的图标等于白画。"""
    used = {icon for _l, icon, _c in PAGE_REGISTRY.values()}
    assert used == set(ICON_KEYS), f"未被使用的图标：{set(ICON_KEYS) - used}"


# ── 图标本身 ──────────────────────────────────────────────────────────
def test_icons_are_mutually_distinct():
    seen: dict = {}
    for key in ICON_KEYS:
        sig = _signature(key)
        assert sig, f"图标 {key} 没有画出任何东西"
        assert sig not in seen, f"图标 {key} 与 {seen.get(sig)} 完全一样"
        seen[sig] = key


def test_icon_painting_is_repeatable():
    """重画（换色）后图形数量必须一致——选中态就是靠重画实现的。"""
    for key in ICON_KEYS:
        rec = _Recorder()
        draw_icon(rec, key, "#111111")
        first = len(rec.ops)
        draw_icon(rec, key, "#222222")
        assert len(rec.ops) == first, f"图标 {key} 重画后图形数变了"


def test_sidebar_icons_are_actually_drawn(app):
    """端到端：主窗口侧栏的每个图标都得画出东西（不是空白 canvas）。"""
    assert app._nav_items, "侧栏没有构造任何导航项"
    for key, row in app._nav_items.items():
        assert row._icon.find_all(), f"侧栏 {key} 的图标没画出来"
        assert row._icon_key == PAGE_REGISTRY[key][1]


def _icon_color(canvas, item) -> str:
    """取图元颜色：线条只有 fill，矩形/圆/弧只有 outline。"""
    import tkinter as tk
    for opt in ("outline", "fill"):
        try:
            return canvas.itemcget(item, opt)
        except tk.TclError:
            continue
    return ""


def test_selected_nav_icon_is_recolored(app):
    """选中态靠重画实现——重画后颜色必须跟着变。"""
    app.show("dashboard")
    row = app._nav_items["dashboard"]
    assert _icon_color(row._icon, row._icon.find_all()[0]) == theme.chrome_fg

    app.show("topology")
    assert _icon_color(row._icon, row._icon.find_all()[0]) == theme.chrome_muted
    active = app._nav_items["topology"]
    assert _icon_color(active._icon, active._icon.find_all()[0]) == theme.chrome_fg


def test_collapsed_rail_keeps_icons(app):
    """折叠成 64px 图标条时，图标必须还在（用户指南里承诺过的模式）。"""
    app.toggle_nav()
    try:
        assert int(app.rail.cget("width")) <= 64, "折叠后侧栏宽度没收窄"
        for key, row in app._nav_items.items():
            assert row._icon.find_all(), f"折叠后 {key} 的图标没了"
            assert row._text is None, f"折叠后 {key} 不该还显示文字"
    finally:
        app.toggle_nav()


def test_unknown_icon_is_rejected():
    rec = _Recorder()
    assert draw_icon(rec, "没有这个图标", "#FFFFFF") is False
    assert rec.ops == [], "不认识的图标不该留下半张图"


@pytest.fixture(scope="module")
def tk_root():
    """真实 Tk 画布——图标最终就画在这上面，得在真 Tk 里验。"""
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError as exc:          # 无显示环境（Linux CI 无 X server）
        pytest.skip(f"GUI 不可用: {exc}")
    root.withdraw()
    yield root
    root.destroy()


def test_icons_draw_inside_canvas(tk_root):
    """每个图标都要真的画出东西，而且不能被画布裁掉半截。

    注意判据用的是**原始坐标**，不是 canvas.bbox()：Tk 给线条的包围盒会把
    描边宽度算进去（±1px 以上），拿它判"越界"会误报。
    """
    import tkinter as tk
    for key in ICON_KEYS:
        canvas = tk.Canvas(tk_root, width=ICON_SIZE, height=ICON_SIZE)
        try:
            assert draw_icon(canvas, key, "#FFFFFF") is True
            items = canvas.find_all()
            assert items, f"图标 {key} 在真实画布上没有产生任何图元"
            for item in items:
                for coord in canvas.coords(item):
                    assert -0.5 <= coord <= ICON_SIZE + 0.5, (
                        f"图标 {key} 的坐标 {coord} 超出 {ICON_SIZE}px 画布")
            bbox = canvas.bbox("all")
            assert bbox is not None, f"图标 {key} 没有包围盒"
            # 允许描边外扩 2px：线条包围盒天然比几何大一圈
            x0, y0, x1, y1 = bbox
            assert x0 >= -2.5 and y0 >= -2.5, f"图标 {key} 越出上/左边界: {bbox}"
            assert x1 <= ICON_SIZE + 2.5 and y1 <= ICON_SIZE + 2.5, (
                f"图标 {key} 越出下/右边界（{ICON_SIZE}px 画布）: {bbox}")
        finally:
            canvas.destroy()
