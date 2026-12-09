"""theme.py — 全局设计令牌（DLUX / 云控制台规范）+ 皮肤（skin）机制。

视觉基调（对齐 OpenDaylight DLUX 一类控制器控制台）：
  * 深色外壳（chrome）：顶栏 + 左侧一级导航，两种模式都保持深色；
  * 浅色内容区（canvas）：白卡片 + 细边框 + 8px 网格留白，让拓扑与表格当主角；
  * 主色只用于交互与状态，不做装饰性渐变。

皮肤（skin）= 外壳色 + 内容区底色 + 默认强调色，打包成的一套预设：
换肤只换"气质"，不改语义——状态色（绿=成功 / 黄=降级 / 红=阻断）与厂商色板
在所有皮肤里保持一致；强调色可以单独调，但换皮肤时强调色跟到该皮肤的默认色。

规范要点：
  * 色彩集中于此，组件禁止硬编码色值；
  * 间距 8px 网格：4/8/12/16/24/32/48（SPACE 常量）；
  * 字阶（px→Tk pt 近似）：12px≈9pt / 14px≈10pt / 16px≈12pt / 20px≈14pt / 24px≈16pt；
  * 状态色语义绑定：success=稳定/完成，warning=降级/待复核，danger=阻断/失败；
  * 三层色彩分工：状态色最浓（永远带文字标签）→ 主色居中（只做交互）
    → 厂商色最淡（数据可视化）；靠饱和度与明度分层，不靠色相硬分；
  * 无渐变、无玻璃拟态、无装饰插图。

兼容层：保留 pages 既有令牌名（bg/panel/fg/muted/accent/nav1/nav2/header1…），
值映射到新规范，保证业务页面零改动即可换肤。
"""
from __future__ import annotations
from jalur.i18n import tr, trf

import tkinter as tk
from tkinter import ttk

# ── 字阶（Tk pt）──────────────────────────────────────────────────────
FONT_XS = ("Microsoft YaHei UI", 9)       # 12px 辅助
FONT_SMALL = ("Microsoft YaHei UI", 9)    # 12px
FONT = ("Microsoft YaHei UI", 10)         # 14px 正文
FONT_BODY = ("Microsoft YaHei UI", 10)
FONT_MEDIUM = ("Microsoft YaHei UI", 10)
FONT_BOLD = ("Microsoft YaHei UI", 10, "bold")
FONT_H3 = ("Microsoft YaHei UI", 12)      # 16px
FONT_H2 = ("Microsoft YaHei UI", 14)      # 20px
FONT_H1 = ("Microsoft YaHei UI", 16)      # 24px
FONT_XL = ("Microsoft YaHei UI", 18)      # 32px 级
FONT_MONO = ("Consolas", 10)
FONT_MONO_SMALL = ("Consolas", 9)
FONT_NAV = ("Microsoft YaHei UI", 10)
FONT_NAV_GROUP = ("Microsoft YaHei UI", 8)

# ── 布局度量（外壳骨架）───────────────────────────────────────────────
TOPBAR_H = 52        # 顶栏高度
SIDEBAR_W = 224      # 侧栏展开宽度
SIDEBAR_COLLAPSED_W = 64
CONTENT_PAD = 20     # 内容区外边距

# ── 间距（8px 网格）──────────────────────────────────────────────────
SPACE = {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24, "xxl": 32, "xxxl": 48}

# ── 圆角/阴影 ────────────────────────────────────────────────────────
RADIUS = 6
SHADOW_SM = "0 1px 2px rgba(0,0,0,.06)"   # Tk 无法渲染，文档化令牌

# ── 主色可选（hue）───────────────────────────────────────────────────
# hue 是"皮肤里的强调色"，不决定外壳与内容区的气质（那是 skin 的事）。
PRIMARY_HUES = {
    "蓝": {"light": "#2563EB", "dark": "#5B8DEF",
           "deep": {"light": "#1A54C7", "dark": "#2563EB"},
           "soft": {"light": "#E8F0FE", "dark": "#1E3A5F"}},
    "绿": {"light": "#10B981", "dark": "#34D399",
           "deep": {"light": "#0B815A", "dark": "#0E9F6E"},
           "soft": {"light": "#D1FAE5", "dark": "#0F2E22"}},
    "紫": {"light": "#7C3AED", "dark": "#A78BFA",
           "deep": {"light": "#6025D0", "dark": "#7C5CE0"},
           "soft": {"light": "#EDE9FE", "dark": "#251A3F"}},
    "橙": {"light": "#EA580C", "dark": "#FB923C",
           "deep": {"light": "#C2410C", "dark": "#D96A1E"},
           "soft": {"light": "#FFEDD5", "dark": "#3A2415"}},
    # 高原松石：与"成功绿"靠饱和度差（0.09）分开，不靠色相
    "青": {"light": "#0F766E", "dark": "#2DD4BF",
           "deep": {"light": "#0B5B56", "dark": "#14B8A6"},
           "soft": {"light": "#CCFBF1", "dark": "#10312E"}},
    # 雪山暮靛：蓝紫之间的中间调
    "靛": {"light": "#5B4BD6", "dark": "#9B95F0",
           "deep": {"light": "#493BC4", "dark": "#827CE8"},
           "soft": {"light": "#ECEAFC", "dark": "#251A3F"}},
}

# ── 皮肤（skin）：外壳 + 内容区 + 默认强调色 ─────────────────────────
# 三种气质：
#   * 高原（glacier）：大海般的深青外壳 + 雪山般雪白的内容区 + 高原松石强调色；
#   * 深海（sea）：藏海底蓝外壳 + 冷雪内容区 + 蔚蓝强调色；
#   * 雪脊（snowline）：雪山暮靛外壳 + 冷雪内容区 + 暮靛强调色。
# classic 是 4.3 之前的藏青配色，保留作回退。
# 每个皮肤给出 chrome（两种模式共用的深色外壳）与 light/dark（内容区）。
SKINS: dict[str, dict] = {
    "glacier": {
        "label": "海雪高原 · 松石",
        "short": "高原",
        "hue": "青",
        "desc": "大海般的深青外壳 + 雪山般雪白内容区 + 高原松石强调色",
        "chrome": {"chrome": "#07202B", "chrome_alt": "#0B2C3A", "chrome_line": "#14455A",
                   "chrome_fg": "#E6FBFF", "chrome_muted": "#8CC2D6", "chrome_faint": "#547B8C"},
        "light": {"bg": "#F3FAFC", "panel": "#FFFFFF", "panel_alt": "#E7F4F8", "line": "#D6E9EF",
                  "fg": "#10262E", "muted": "#4C6B75", "faint": "#87A4AC",
                  "code_bg": "#0A2220", "code_fg": "#D6F0EC",
                  "topo_bg": "#FFFFFF", "topo_grid": "#E8F4F7"},
        "dark": {"bg": "#06161C", "panel": "#0C222A", "panel_alt": "#112A34", "line": "#1B3C48",
                 "fg": "#E3F4F8", "muted": "#92B4BE", "faint": "#5F838C",
                 "code_bg": "#04100F", "code_fg": "#CBE9E4",
                 "topo_bg": "#0A1A18", "topo_grid": "#142927"},
    },
    "sea": {
        "label": "深海海域 · 蔚蓝",
        "short": "深海",
        "hue": "蓝",
        "desc": "深海藏蓝外壳 + 冷雪内容区 + 蔚蓝强调色",
        "chrome": {"chrome": "#0A1B2E", "chrome_alt": "#10273E", "chrome_line": "#1B3A57",
                   "chrome_fg": "#E9F2FA", "chrome_muted": "#93AEC6", "chrome_faint": "#5B7893"},
        "light": {"bg": "#F4F8FC", "panel": "#FFFFFF", "panel_alt": "#EAF1F8", "line": "#DDE7F1",
                  "fg": "#16273A", "muted": "#55697D", "faint": "#8DA0B2",
                  "code_bg": "#0D1B2E", "code_fg": "#D6E4F2",
                  "topo_bg": "#FFFFFF", "topo_grid": "#EDF3FA"},
        "dark": {"bg": "#0B1522", "panel": "#111E2E", "panel_alt": "#16263A", "line": "#22374F",
                 "fg": "#E8F0F8", "muted": "#97ACBF", "faint": "#64809A",
                 "code_bg": "#050D18", "code_fg": "#C9DAEA",
                 "topo_bg": "#0F1C2C", "topo_grid": "#1A2C42"},
    },
    "snowline": {
        "label": "雪山暮色 · 靛紫",
        "short": "雪脊",
        "hue": "靛",
        "desc": "雪山暮靛外壳 + 冷雪内容区 + 暮靛强调色",
        "chrome": {"chrome": "#120D24", "chrome_alt": "#1E1738", "chrome_line": "#2F2450",
                   "chrome_fg": "#F0ECFA", "chrome_muted": "#AFA2CC", "chrome_faint": "#7E7299"},
        "light": {"bg": "#F7F6FC", "panel": "#FFFFFF", "panel_alt": "#EFEDF9", "line": "#E1DDF2",
                  "fg": "#221C36", "muted": "#5F5876", "faint": "#938CA9",
                  "code_bg": "#171333", "code_fg": "#E2DEF7",
                  "topo_bg": "#FFFFFF", "topo_grid": "#F1EFFA"},
        "dark": {"bg": "#100C1A", "panel": "#181325", "panel_alt": "#1F1930", "line": "#2E2545",
                 "fg": "#EDE9F7", "muted": "#A79FC0", "faint": "#6F6788",
                 "code_bg": "#0A0714", "code_fg": "#D8D0EE",
                 "topo_bg": "#141020", "topo_grid": "#221B33"},
    },
    "classic": {
        "label": "经典 · 藏青",
        "short": "经典",
        "hue": "蓝",
        "desc": "4.3 之前的藏青配色，稳重保守",
        "light": {},
        "dark": {},
    },
}

DEFAULT_SKIN = "glacier"      # 默认气质：海雪高原

# ── 深色外壳（classic 用；皮肤可整体覆盖）──────────────────────────
_CHROME = {
    "light": {"chrome": "#0E1B2A", "chrome_alt": "#132A40", "chrome_line": "#1E3A52",
              "chrome_fg": "#E8F1FA", "chrome_muted": "#8FA6BE", "chrome_faint": "#546A80"},
    "dark": {"chrome": "#080F18", "chrome_alt": "#0F1F30", "chrome_line": "#1B3145",
             "chrome_fg": "#E8F1FA", "chrome_muted": "#8299B1", "chrome_faint": "#546A80"},
}

# ── 明暗基底（内容区 Token）─────────────────────────────────────────
_MODE_BASE = {
    "light": {
        "bg": "#F5F7FA", "panel": "#FFFFFF", "panel_alt": "#F0F3F8",
        "line": "#E1E6EE",
        "fg": "#1B2430", "muted": "#5B6675", "faint": "#8A94A3",
        "accent": "#2570F2", "accent_soft": "#E8F0FE",
        # 状态色：亮底上取"浓"的一档（够深才压得住主色，也保证文字对比度）
        "ok": "#047857", "warn": "#A16207", "err": "#B91C1C", "info": "#0369A1",
        # 软底要够浅：状态标签是"软底 + 强色字"，对比度得够 AA（4.5:1）
        "success_soft": "#DCFCE7", "warn_soft": "#FFF8DC", "err_soft": "#FEE2E2",
        "neutral_soft": "#EDF0F5",
        "nav1": "#FFFFFF", "nav2": "#F5F7FA",
        "header1": "#FFFFFF", "header2": "#E1E6EE",
        "grad1": "#FFFFFF", "grad2": "#F5F7FA",
        "zebra": "#F7F9FC",
        "code_bg": "#0B1726", "code_fg": "#D7E2F2",
        "topo_bg": "#FFFFFF", "topo_grid": "#EDF1F7",
    },
    "dark": {
        "bg": "#0F1216", "panel": "#171B21", "panel_alt": "#1C2129",
        "line": "#2A303A",
        "fg": "#E8EAED", "muted": "#9AA3AF", "faint": "#6B7280",
        "accent": "#5B8DEF", "accent_soft": "#1E3A5F",
        # 暗底上状态色取"亮"的一档；与主色绿(#34D399)刻意错开一档
        "ok": "#10B981", "warn": "#FBBF24", "err": "#EF4444", "info": "#38BDF8",
        # 暗色模式同理：浅色字配更深的软底（浅底反而拉低对比）
        "success_soft": "#0F2E22", "warn_soft": "#3A2E10", "err_soft": "#2E1111",
        "neutral_soft": "#232833",
        "nav1": "#171B21", "nav2": "#0F1216",
        "header1": "#171B21", "header2": "#2A303A",
        "grad1": "#171B21", "grad2": "#0F1216",
        "zebra": "#1B2027",
        # 终端块要比卡片明显更深，否则暗色模式下"终端感"直接消失
        "code_bg": "#050A14", "code_fg": "#C9D6E8",
        "topo_bg": "#12161C", "topo_grid": "#1B212B",
    },
}


def _relative_luminance(color: str) -> float:
    """WCAG 相对亮度。"""
    value = color.lstrip("#")
    chan = []
    for i in (0, 2, 4):
        c = int(value[i:i + 2], 16) / 255
        chan.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * chan[0] + 0.7152 * chan[1] + 0.0722 * chan[2]


def on_color(bg: str) -> str:
    """给定底色，返回读得清的前景色（白或近黑），取对比度更高者。

    强调色/状态色在不同皮肤里明暗跨度很大（松石 #2DD4BF 到藏青 #0A1B2E），
    前景色必须跟着算，不能写死——写死就会出现"白字压浅青底"这种看不清。
    """
    lum = _relative_luminance(bg)
    white = (1.0 + 0.05) / (lum + 0.05)
    dark = (lum + 0.05) / (_relative_luminance("#0B1220") + 0.05)
    return "#FFFFFF" if white >= dark else "#0B1220"


class Theme:
    """当前主题：皮肤（skin）+ 明/暗（mode）+ 强调色（hue）。页面通过 theme.xxx 动态读取。"""

    def __init__(self, mode: str = "light", hue: str = tr("蓝"),
                 skin: str = DEFAULT_SKIN):
        self.hue = hue
        self.skin = skin
        self.tokens: dict[str, object] = {}
        self.use_mode(mode, hue, skin)

    def use_mode(self, mode: str, hue: str | None = None, skin: str | None = None):
        """切换外观：skin 给了就换皮肤（未显式给 hue 时强调色跟到该皮肤默认色）。"""
        if mode not in _MODE_BASE:
            raise ValueError(trf("未知模式: {0}", mode))
        if skin is not None:
            if skin not in SKINS:
                raise ValueError(trf("未知皮肤: {0}", skin))
            changed = skin != self.skin
            self.skin = skin
            if hue is None and changed:
                hue = SKINS[skin]["hue"]
        if hue is not None:
            self.hue = hue
        if self.skin not in SKINS:
            self.skin = DEFAULT_SKIN
        if self.hue not in PRIMARY_HUES:
            self.hue = SKINS[self.skin]["hue"]
        hue_def = PRIMARY_HUES[self.hue]
        skin_def = SKINS[self.skin]
        t = dict(_MODE_BASE[mode])
        t.update(_CHROME[mode])
        t.update(skin_def.get("chrome", {}))
        t.update(skin_def.get(mode, {}))
        t.update({
            "mode": mode,
            "skin": self.skin,
            "accent": hue_def[mode],
            "accent_soft": hue_def["soft"][mode],
            "accent_deep": hue_def["deep"][mode],
            "primary": hue_def[mode],
            # 外壳主色高亮（深色底上会更亮一点才够对比）
            "chrome_accent": hue_def["dark"],
            # 兼容旧令牌名
            "header1": t["panel"], "header2": t["line"],
            "nav1": t["panel"], "nav2": t["bg"],
            "grad1": t["panel"], "grad2": t["bg"],
            "success": t["ok"], "warning": t["warn"], "danger": t["err"],
            "border": t["line"], "surface": t["panel"],
            "text_secondary": t["muted"],
            "zebra": t["panel_alt"],
        })
        t["on_accent"] = on_color(t["accent"])
        t["chrome_accent_fg"] = on_color(t["chrome_accent"])
        self.tokens = t

    def use(self, name: str):
        """兼容旧接口：name 含 浅/亮 = light，否则 dark。"""
        self.use_mode("light" if (tr("浅") in name or tr("亮") in name or name == "light") else "dark")

    def toggle_mode(self) -> str:
        """明暗互换并返回新模式。"""
        self.use_mode("dark" if self.mode == "light" else "light", self.hue)
        return self.mode

    def on(self, bg: str) -> str:
        """在该底色上取可读前景色（组件里不写死白/黑）。"""
        return on_color(bg)

    @property
    def mode(self) -> str:
        return self.tokens["mode"]  # type: ignore[return-value]

    @property
    def skin_label(self) -> str:
        return tr(SKINS[self.skin]["label"])

    @property
    def skin_short(self) -> str:
        return tr(SKINS[self.skin]["short"])

    @property
    def skin_desc(self) -> str:
        return tr(SKINS[self.skin]["desc"])

    @property
    def hue_label(self) -> str:
        return tr(self.hue + "色")

    def __getattr__(self, key):
        try:
            return self.tokens[key]
        except KeyError as e:
            raise AttributeError(trf("未知设计令牌: {0}", key)) from e


# 拓扑图厂商节点色板（数据可视化色，非 UI 装饰）。
# 规则：**饱和度显著低于状态色**——厂商是"分类"，状态是"结论"，
# 状态色必须一眼赢过节点色；节点色彼此按色相拉开（浅色变体除外）。
VENDOR_COLORS = {
    "huawei": "#C9695A", "h3c": "#6C74D8", "cisco": "#48A06C",
    "ruijie": "#BC9450", "mikrotik": "#43849A", "vyos": "#A87ADE",
    "sonic": "#3D918B", "linux": "#5A6673", "generic": "#7E8693",
    "huawei_ac": "#E08098", "h3c_ac": "#8B84E4", "cisco_wlc": "#67BE86",
}

theme = Theme("light", "蓝", DEFAULT_SKIN)


def setup_ttk(root: tk.Tk | tk.Toplevel) -> None:
    """全局 ttk 样式：表格行高 36、标签页、复选框、输入框（六态基础）。"""
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    t = theme
    style.configure(".", font=FONT)
    style.configure("Treeview", background=t.panel, foreground=t.fg,
                    fieldbackground=t.panel, rowheight=36, borderwidth=0)
    style.configure("Treeview.Heading", background=t.panel_alt, foreground=t.muted,
                    borderwidth=0, font=FONT_SMALL, padding=(10, 8))
    style.map("Treeview.Heading", background=[("active", t.panel_alt)])
    style.map("Treeview", background=[("selected", t.accent_soft)],
              foreground=[("selected", t.fg)])
    style.configure("TCheckbutton", background=t.bg, foreground=t.fg)
    style.map("TCheckbutton",
              background=[("active", t.bg)], foreground=[("active", t.accent)])
    style.configure("TNotebook", background=t.bg, borderwidth=0)
    style.configure("TNotebook.Tab", background=t.bg, foreground=t.muted,
                    padding=(14, 7), font=FONT)
    style.map("TNotebook.Tab",
              background=[("selected", t.panel)],
              foreground=[("selected", t.accent)])
    style.configure("TCombobox", fieldbackground=t.panel, background=t.panel,
                    foreground=t.fg, arrowcolor=t.muted, bordercolor=t.line,
                    lightcolor=t.panel, darkcolor=t.panel)
    style.map("TCombobox",
              bordercolor=[("focus", t.accent)],
              lightcolor=[("focus", t.accent)],
              fieldbackground=[("readonly", t.panel)])
    style.configure("TSpinbox", fieldbackground=t.panel, foreground=t.fg,
                    arrowcolor=t.muted, bordercolor=t.line)
    style.configure("TProgressbar", background=t.accent, troughcolor=t.panel_alt,
                    bordercolor=t.bg, lightcolor=t.accent, darkcolor=t.accent)
    style.configure("TSeparator", background=t.line)
    # 卡片内滚动条：细、无箭头感
    style.configure("Vertical.TScrollbar", background=t.panel_alt, troughcolor=t.bg,
                    bordercolor=t.bg, arrowcolor=t.muted, width=10)
