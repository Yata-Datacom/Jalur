"""icons.py — 侧栏图标（Canvas 手绘线性图标，跨机器一致）。

为什么不用 Unicode 几何字符（⌂ ◈ ⌘ ≡ ▤ ◎ …）：
  * 字形随系统字体回退而变，不同 Windows / macOS 上各画各的；
  * 字重粗细不统一（✓ 和 ⚒ 明显比 ▤ 更重）；
  * 个别符号语义错位——⌘ 是 macOS 的 Command 键，用在"意图与策略"上纯属误导。

所以这里用 16×16 逻辑网格 + Canvas 描边自己画：同一份代码，任何机器上都是
同一张图；想换风格改一个函数就行。

约定：图标只用**单色描边**（取当前色），不填色块——与深色外壳的克制风格一致；
相邻页面的图形不共用轮廓，避免"图标看不懂还要认形状"。
"""
from __future__ import annotations

import tkinter as tk

ICON_SIZE = 22        # 实际显示像素
GRID = 16.0           # 逻辑网格边长（所有坐标都按 0-16 写）
# 描边宽度（像素）。Tk 画布不抗锯齿：1.4px 实际渲染成 1px 发丝线，18px 下
# 拓扑/时间线那类细线图标直接糊掉；2px 配 22px 画布才立得住。
STROKE = 2.0


def _line(c: tk.Canvas, s: float, color: str, w: float, *pts) -> None:
    """按逻辑坐标画折线。"""
    flat: list = []
    for x, y in pts:
        flat.extend((x * s, y * s))
    c.create_line(*flat, fill=color, width=w)


# ── 各图标：只给描边，不填块 ─────────────────────────────────────────
def _dashboard(c, s, color, w):
    """概览：四宫格面板。"""
    for x0, y0 in ((1.8, 1.8), (8.8, 1.8), (1.8, 8.8), (8.8, 8.8)):
        c.create_rectangle(x0 * s, y0 * s, (x0 + 5.4) * s, (y0 + 5.4) * s,
                           outline=color, width=w)


def _topology(c, s, color, w):
    """拓扑：三个节点连成三角（18px 下比"中心枢纽"清楚得多）。"""
    nodes = ((8.0, 2.6), (2.8, 12.4), (13.2, 12.4))
    for i in range(3):
        ax, ay = nodes[i]
        bx, by = nodes[(i + 1) % 3]
        _line(c, s, color, w, (ax, ay), (bx, by))
    for nx, ny in nodes:
        c.create_oval((nx - 2.0) * s, (ny - 2.0) * s, (nx + 2.0) * s, (ny + 2.0) * s,
                      outline=color, width=w)


def _controller(c, s, color, w):
    """意图与策略：意图 → 策略，两个框夹一支箭头。"""
    c.create_rectangle(1.0 * s, 4.2 * s, 5.8 * s, 11.8 * s, outline=color, width=w)
    c.create_rectangle(10.2 * s, 4.2 * s, 15.0 * s, 11.8 * s, outline=color, width=w)
    _line(c, s, color, w, (6.4, 8), (9.0, 8))
    _line(c, s, color, w, (8.0, 6.6), (9.4, 8), (8.0, 9.4))


def _events(c, s, color, w):
    """事件：闪电（告警/突发）。

    原来是三条活动波形——小尺寸下三条锯齿互相糊成一团，改成单个闪电：
    一笔成形，22px 下依然一眼可辨。
    """
    _line(c, s, color, w,
          (9.6, 1.4), (4.2, 8.8), (7.4, 8.8), (6.4, 14.6),
          (11.8, 7.0), (8.6, 7.0), (9.6, 1.4))


def _inventory(c, s, color, w):
    """设备清单：机架（两层横隔 + 右侧指示点）。"""
    c.create_rectangle(2.6 * s, 1.6 * s, 13.4 * s, 14.4 * s, outline=color, width=w)
    for y in (6.4, 11.2):
        _line(c, s, color, w, (2.6, y), (13.4, y))
    for y in (4.0, 8.8, 13.0 - 0.6):
        c.create_oval(10.4 * s, (y - 0.9) * s, 11.8 * s, (y + 0.9) * s,
                      fill=color, outline="")


def _discovery(c, s, color, w):
    """资产盘点：放大镜。"""
    c.create_oval(2.4 * s, 2.4 * s, 10.4 * s, 10.4 * s, outline=color, width=w)
    _line(c, s, color, w, (9.7, 9.7), (14.0, 14.0))


def _inspect(c, s, color, w):
    """批量巡检：清单 + 对勾。"""
    c.create_rectangle(2.4 * s, 1.6 * s, 10.2 * s, 14.4 * s, outline=color, width=w)
    for y in (4.4, 6.9, 9.4):
        _line(c, s, color, w, (4.1, y), (8.5, y))
    _line(c, s, color, w, (8.2, 11.8), (9.9, 13.6))
    _line(c, s, color, w, (9.9, 13.6), (14.4, 8.2))


def _generate(c, s, color, w):
    """配置生成：带折角的文档。"""
    _line(c, s, color, w, (3.6, 1.6), (9.4, 1.6), (12.4, 4.6), (12.4, 14.4),
          (3.6, 14.4), (3.6, 1.6))
    _line(c, s, color, w, (9.4, 1.6), (9.4, 4.6), (12.4, 4.6))
    for y in (7.4, 9.9, 12.4):
        _line(c, s, color, w, (5.9, y), (10.2, y))


def _toolbox(c, s, color, w):
    """工具箱：箱体 + 提手 + 中缝。"""
    c.create_rectangle(1.6 * s, 5.6 * s, 14.4 * s, 14.2 * s, outline=color, width=w)
    _line(c, s, color, w, (5.4, 5.6), (5.4, 3.2), (10.6, 3.2), (10.6, 5.6))
    _line(c, s, color, w, (1.6, 9.2), (14.4, 9.2))


def _cheat(c, s, color, w):
    """命令速查：终端窗口 + 提示符。"""
    c.create_rectangle(1.4 * s, 2.4 * s, 14.6 * s, 13.6 * s, outline=color, width=w)
    _line(c, s, color, w, (1.4, 5.6), (14.6, 5.6))
    _line(c, s, color, w, (3.8, 8.0), (6.3, 10.0), (3.8, 12.0))
    _line(c, s, color, w, (8.2, 12.0), (12.4, 12.0))


def _timeline(c, s, color, w):
    """时间线：竖轴 + 三个实心节点 + 右侧条目线。"""
    _line(c, s, color, w, (3.6, 1.6), (3.6, 14.4))
    for y in (4.0, 8.0, 12.0):
        c.create_oval(2.2 * s, (y - 1.4) * s, 5.0 * s, (y + 1.4) * s,
                      fill=color, outline="")
        _line(c, s, color, w, (6.4, y), (14.2, y))


def _ops(c, s, color, w):
    """运维中心：盾牌 + 对勾（保障 / 合规 / 无漂移）。

    原来画的是扳手——18px 下只剩一根斜线，认不出来；盾牌轮廓在小尺寸下
    依然成立，而且语义更贴这页（合规扫描、漂移检测、备份回滚都是"保平安"）。
    """
    _line(c, s, color, w, (8, 1.6), (14.2, 4.3), (14.2, 8.0), (8, 14.4),
          (1.8, 8.0), (1.8, 4.3), (8, 1.6))
    _line(c, s, color, w, (5.2, 8.0), (7.3, 10.2), (10.9, 6.1))


def _tenant(c, s, color, w):
    """租户与隔离域：一条共享 underlay（横线）挂三个逻辑隔离域（竖线 + 圆点）。

    这页讲的是"一套物理网络承载多个隔离域"，所以画成总线挂支路，
    而不是再来一个方框（方框会和机架、文档、清单那几个撞脸）。
    """
    _line(c, s, color, w, (1.8, 3.4), (14.2, 3.4))
    for x in (4.2, 8.0, 11.8):
        _line(c, s, color, w, (x, 3.4), (x, 11.6))
        c.create_oval((x - 1.3) * s, (11.6 - 1.3) * s,
                      (x + 1.3) * s, (11.6 + 1.3) * s, fill=color, outline="")


def _cloud(c, s, color, w):
    """云侧接入：云（三段弧 + 一条底边）。

    云用弧拼而不是方框——方框会和机架、文档、清单那几个撞脸，
    而"云"这个轮廓在 22px 下依然一眼可辨。
    """
    c.create_arc(2.0 * s, 5.8 * s, 7.2 * s, 11.0 * s, start=90, extent=180,
                 style="arc", outline=color, width=w)
    c.create_arc(5.2 * s, 3.2 * s, 12.0 * s, 10.0 * s, start=40, extent=200,
                 style="arc", outline=color, width=w)
    c.create_arc(9.6 * s, 6.4 * s, 14.4 * s, 11.2 * s, start=0, extent=150,
                 style="arc", outline=color, width=w)
    _line(c, s, color, w, (2.2, 11.1), (14.2, 11.1))


def _settings(c, s, color, w):
    """设置：调节滑块。

    原来画的是齿轮——22px 下八颗齿连着内圈会糊成一坨，看不出是什么。
    滑块（Material 的 tune）只需三条线 + 三颗旋钮，小尺寸下一眼可辨。
    """
    for y, knob in ((4.0, 5.2), (8.0, 10.4), (12.0, 7.4)):
        _line(c, s, color, w, (1.8, y), (14.2, y))
        c.create_oval((knob - 1.4) * s, (y - 1.4) * s,
                      (knob + 1.4) * s, (y + 1.4) * s, fill=color, outline="")


DRAWERS = {
    "dashboard": _dashboard,
    "topology": _topology,
    "controller": _controller,
    "events": _events,
    "inventory": _inventory,
    "discovery": _discovery,
    "inspect": _inspect,
    "generate": _generate,
    "toolbox": _toolbox,
    "cheat": _cheat,
    "timeline": _timeline,
    "ops": _ops,
    "tenant": _tenant,
    "cloud": _cloud,
    "settings": _settings,
}

ICON_KEYS = tuple(DRAWERS)


def has_icon(key: str) -> bool:
    return key in DRAWERS


def draw_icon(canvas: tk.Canvas, key: str, color: str,
              size: int | None = None, width: float | None = None) -> bool:
    """在 canvas 上画图标（先清空再画，便于换色重绘）。

    :param size: 画布边长（像素）；默认 ICON_SIZE
    :return: 图标 key 不认识时返回 False（不留半张图）
    """
    drawer = DRAWERS.get(key)
    if drawer is None:
        return False
    canvas.delete("all")
    px = int(size or ICON_SIZE)
    canvas.config(width=px, height=px)
    drawer(canvas, px / GRID, color, width if width is not None else STROKE)
    return True
