"""图标对照表生成器：把侧栏图标渲染成一张 PNG（人工验收 / 文档配图用）。

用法：python tools/render_icons.py [输出路径]
默认输出 docs/screenshots/icons.png。
依赖 Pillow（dev extra）；没装会提示安装方式。

实现说明：Tk 画布本身只能导出 PostScript（没法直接转 PNG），所以这里用
"替身画布"记录图标函数发出的绘图调用，再用 PIL 重放——重放的是**同一份
坐标**，画出来就是 Tk 要画的东西。
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

try:
    from PIL import Image, ImageDraw
except ImportError:
    print("需要 Pillow：pip install pillow（dev extra 里就有）")
    raise SystemExit(1)

from netwright.icons import ICON_KEYS, ICON_SIZE, STROKE, draw_icon  # noqa: E402
from netwright.theme import theme  # noqa: E402


class Recorder:
    """替身画布：只记录绘图调用。"""

    def __init__(self):
        self.ops: list = []

    def config(self, **kw):
        pass

    def delete(self, *a):
        self.ops = []

    def create_line(self, *c, **kw):
        self.ops.append(("line", c, kw))

    def create_oval(self, *c, **kw):
        self.ops.append(("oval", c, kw))

    def create_rectangle(self, *c, **kw):
        self.ops.append(("rect", c, kw))

    def create_arc(self, *c, **kw):
        self.ops.append(("arc", c, kw))


def _hex(value: str) -> tuple:
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def render(key: str, size: int, bg: str, fg: str) -> "Image.Image":
    rec = Recorder()
    draw_icon(rec, key, fg, size=size, width=STROKE * size / ICON_SIZE)
    img = Image.new("RGB", (size, size), _hex(bg))
    d = ImageDraw.Draw(img)
    for kind, coords, kw in rec.ops:
        color = kw.get("fill") or kw.get("outline") or fg
        width = max(1, int(round(kw.get("width", 1))))
        if kind == "line":
            pts = [(coords[i], coords[i + 1]) for i in range(0, len(coords), 2)]
            d.line(pts, fill=color, width=width, joint="curve")
        elif kind == "oval":
            d.ellipse(coords, outline=color, width=width)
        elif kind == "rect":
            d.rectangle(coords, outline=color, width=width)
        elif kind == "arc":
            # Tk 的角度从 3 点起逆时针为正；PIL 是顺时针 → 取负换算
            start = kw.get("start", 0)
            extent = kw.get("extent", 90)
            d.arc(coords, -(start + extent), -start, fill=color, width=width)
    return img


def main() -> int:
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        ROOT, "docs", "screenshots", "icons.png")
    size = ICON_SIZE          # 真实像素——Tk 画布不抗锯齿，出图必须按真实尺寸
    zoom = 4                 # 放大倍数（NEAREST，放大的是真实像素）
    cols = 7
    cell = size + 8
    rows = (len(ICON_KEYS) + cols - 1) // cols
    bg = theme.chrome_alt
    fg = theme.chrome_fg
    sheet = Image.new("RGB", (cols * cell + 16, rows * cell + 16), _hex(bg))
    for i, key in enumerate(ICON_KEYS):
        r, c = divmod(i, cols)
        sheet.paste(render(key, size, bg, fg), (8 + c * cell, 8 + r * cell))
    big = sheet.resize((sheet.width * zoom, sheet.height * zoom), Image.NEAREST)
    d = ImageDraw.Draw(big)
    for i, key in enumerate(ICON_KEYS):
        r, c = divmod(i, cols)
        d.text(((8 + c * cell) * zoom + 2, (8 + r * cell + size) * zoom + 2),
               key, fill=_hex(theme.chrome_muted))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    big.save(out)
    print(f"已生成 {out}（{len(ICON_KEYS)} 个图标，实际 {size}px，{zoom} 倍放大）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
