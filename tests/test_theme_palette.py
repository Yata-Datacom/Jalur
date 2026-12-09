"""test_theme_palette.py — 色板不变量（P0 美观一致性）。

界面里的颜色分三个系统，各有硬约束：

  * **状态色**（ok / warn / err / info）：最浓，永远带文字标签；
  * **主色**（accent）：品牌色，只出现在交互元素上；
  * **厂商色**（VENDOR_COLORS）：拓扑节点与图例用的数据可视化色，最淡。

12 个厂商色塞不进 360° 色相圈，所以三者靠**饱和度 + 明度分层**区分，
而不是硬靠色相。状态色之间、厂商色之间才比色相。

4.4 起这些不变量对**所有皮肤 × 明暗**都要成立——换肤只换气质，
不许把"状态色最浓、主色居中、厂商色最淡"这条规矩改掉。

这些不变量以前只是"看着还行"，现在写成断言——改色板时 CI 会拦。
"""
from __future__ import annotations

import colorsys
import contextlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from netwright.theme import (  # noqa: E402
    PRIMARY_HUES, SKINS, VENDOR_COLORS, on_color, theme,
)

NEUTRAL_SAT = 0.25      # 饱和度低于此值视为中性色（灰）
STATUS_SAT_FLOOR = 0.70  # 状态色至少这么浓


@contextlib.contextmanager
def mode(name: str, skin: str | None = None):
    """临时切到某个模式/皮肤，退出时还原（别把全局主题带歪）。"""
    old_mode, old_hue, old_skin = theme.mode, theme.hue, theme.skin
    theme.use_mode(name, old_hue, skin)
    try:
        yield
    finally:
        theme.use_mode(old_mode, old_hue, old_skin)


def _rgb(value: str) -> tuple:
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _hsv(value: str) -> tuple:
    return colorsys.rgb_to_hsv(*_rgb(value))


def _hue_gap(a: str, b: str) -> float:
    """色相环上的最短距离（0-180）。"""
    h1, h2 = _hsv(a)[0] * 360, _hsv(b)[0] * 360
    gap = abs(h1 - h2) % 360
    return min(gap, 360 - gap)


def _sat(value: str) -> float:
    return _hsv(value)[1]


def _lum(value: str) -> float:
    def chan(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (chan(c) for c in _rgb(value))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _lum_ratio(a: str, b: str) -> float:
    la, lb = _lum(a), _lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return hi / lo if lo > 0 else float("inf")


def _contrast(a: str, b: str) -> float:
    la, lb = _lum(a), _lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _distinguishable(a: str, b: str) -> bool:
    """两个色能不能一眼分开。

    都是中性色 → 比明度；只有一个是中性 → 比色相；都是彩色 → 比色相。
    """
    sa, sb = _sat(a), _sat(b)
    if sa < NEUTRAL_SAT and sb < NEUTRAL_SAT:
        return _lum_ratio(a, b) >= 1.30
    return _hue_gap(a, b) >= 15


def _looks(accent: str, other: str) -> bool:
    """强调色 vs 别的色：色相 / 饱和度 / 明度差里有一个够大就算分得开。"""
    return (_hue_gap(accent, other) >= 15
            or abs(_sat(accent) - _sat(other)) >= 0.08
            or _lum_ratio(accent, other) >= 1.40)


# ── 状态色 ────────────────────────────────────────────────────────────
def test_status_colors_are_mutually_distinguishable():
    for skin in SKINS:
        for m in ("light", "dark"):
            with mode(m, skin):
                colors = {"ok": theme.ok, "warn": theme.warn,
                          "err": theme.err, "info": theme.info}
                names = list(colors)
                for i, a in enumerate(names):
                    for b in names[i + 1:]:
                        gap = _hue_gap(colors[a], colors[b])
                        assert gap >= 25, (
                            f"{skin}/{m} 状态色 {a}/{b} 色相只差 {gap:.0f}°"
                            f"（{colors[a]} vs {colors[b]}）")


def test_status_colors_are_saturated():
    for skin in SKINS:
        for m in ("light", "dark"):
            with mode(m, skin):
                for name in ("ok", "warn", "err", "info"):
                    value = getattr(theme, name)
                    assert _sat(value) >= STATUS_SAT_FLOOR, (
                        f"{skin}/{m} 状态色 {name} 饱和度只有 {_sat(value):.2f}（{value}）")


# ── 主色 vs 状态色 ────────────────────────────────────────────────────
def test_accent_never_mimics_a_status_color():
    """主色切到"绿"时不能和"成功绿"撞脸——三个条件满足其一即可。"""
    for hue in PRIMARY_HUES:
        for m in ("light", "dark"):
            with mode(m):
                accent = PRIMARY_HUES[hue][m]
                for name in ("ok", "warn", "err", "info"):
                    state = getattr(theme, name)
                    assert _looks(accent, state), (
                        f"主色[{hue}/{m}] 与状态色 {name} 混脸："
                        f"色相差 {_hue_gap(accent, state):.0f}°、"
                        f"饱和度差 {abs(_sat(accent) - _sat(state)):.2f}、"
                        f"明度比 {_lum_ratio(accent, state):.2f}")


def test_skin_default_accent_never_mimics_a_status_color():
    """每套皮肤的默认强调色（换肤后的样子）也不能撞状态色。"""
    for skin, defn in SKINS.items():
        for m in ("light", "dark"):
            with mode(m, skin):
                for name in ("ok", "warn", "err", "info"):
                    assert _looks(theme.accent, getattr(theme, name)), (
                        f"皮肤 {skin}/{m} 的强调色 {theme.accent} 与状态色 {name} 混脸")


# ── 厂商色 ────────────────────────────────────────────────────────────
def test_vendor_colors_yield_to_status_colors():
    """厂商色必须明显比状态色淡：状态是"结论"，厂商是"分类"。"""
    for skin in SKINS:
        for m in ("light", "dark"):
            with mode(m, skin):
                floor = min(_sat(getattr(theme, n))
                            for n in ("ok", "warn", "err", "info"))
                for vendor, value in VENDOR_COLORS.items():
                    assert _sat(value) <= floor - 0.08, (
                        f"{skin}/{m} 厂商色 {vendor}({value}) 饱和度 {_sat(value):.2f}，"
                        f"与状态色下限 {floor:.2f} 太接近")


def test_vendor_colors_are_mutually_distinguishable():
    """同厂商的浅色变体（_ac / _wlc）允许同色相，其余必须拉开。"""
    for vendor in VENDOR_COLORS:
        for other in VENDOR_COLORS:
            if vendor >= other:
                continue
            same_family = (vendor.split("_")[0] == other.split("_")[0]
                           and (vendor.endswith(("_ac", "_wlc"))
                                or other.endswith(("_ac", "_wlc"))))
            if same_family:
                continue
            assert _distinguishable(VENDOR_COLORS[vendor], VENDOR_COLORS[other]), (
                f"厂商色 {vendor}/{other} 分不开："
                f"色相差 {_hue_gap(VENDOR_COLORS[vendor], VENDOR_COLORS[other]):.0f}°、"
                f"明度比 {_lum_ratio(VENDOR_COLORS[vendor], VENDOR_COLORS[other]):.2f}")


def test_accent_does_not_look_like_a_vendor_color():
    """主色与厂商色也要分得开（色相 ≥12° 或饱和度差 ≥0.12）。"""
    for skin, defn in SKINS.items():
        for m in ("light", "dark"):
            with mode(m, skin):
                for vendor, value in VENDOR_COLORS.items():
                    gap = _hue_gap(theme.accent, value)
                    diff = abs(_sat(theme.accent) - _sat(value))
                    assert gap >= 12 or diff >= 0.12, (
                        f"{skin}/{m} 强调色 {theme.accent} 与厂商色 {vendor}({value}) 分不开："
                        f"色相差 {gap:.0f}°、饱和度差 {diff:.2f}")


# ── 状态标签 ──────────────────────────────────────────────────────────
def test_status_chip_text_is_readable():
    """StatusChip 是"软底 + 强色字"——文字对比度必须够 AA（4.5:1）。

    改状态色时最容易踩的坑：色值本身好看，但落在自己的软底上读不清。
    """
    for skin in SKINS:
        for m in ("light", "dark"):
            with mode(m, skin):
                pairs = (("ok", theme.ok, theme.success_soft),
                         ("warn", theme.warn, theme.warn_soft),
                         ("err", theme.err, theme.err_soft),
                         ("info", theme.info, theme.accent_soft))
                for name, fg, bg in pairs:
                    ratio = _contrast(fg, bg)
                    assert ratio >= 4.5, (
                        f"{skin}/{m} {name} 状态标签对比度只有 {ratio:.2f}:1"
                        f"（字 {fg} / 底 {bg}）")


def test_status_chip_readable_for_every_hue():
    """强调色可调 → 强调色软底也跟着变，信息标签的对比度要重新验。"""
    old_hue = theme.hue
    try:
        for hue in PRIMARY_HUES:
            for m in ("light", "dark"):
                theme.use_mode(m, hue)
                ratio = _contrast(theme.info, theme.accent_soft)
                assert ratio >= 4.5, (
                    f"{hue}/{m} 信息标签对比度只有 {ratio:.2f}:1"
                    f"（字 {theme.info} / 底 {theme.accent_soft}）")
    finally:
        theme.use_mode(theme.mode, old_hue)


# ── 终端块 ────────────────────────────────────────────────────────────
def test_code_block_text_is_readable():
    for skin in SKINS:
        for m in ("light", "dark"):
            with mode(m, skin):
                ratio = _contrast(theme.code_bg, theme.code_fg)
                assert ratio >= 4.5, (
                    f"{skin}/{m} 终端块对比度只有 {ratio:.1f}:1"
                    f"（底 {theme.code_bg} / 字 {theme.code_fg}）")


def test_code_block_is_darker_than_cards_in_dark_mode():
    """暗色模式里终端块必须明显比卡片深——否则"终端感"直接消失。"""
    for skin in SKINS:
        with mode("dark", skin):
            assert _lum(theme.code_bg) * 3 <= _lum(theme.panel_alt), (
                f"{skin} 暗色终端块亮度 {_lum(theme.code_bg):.4f} 与卡片 "
                f"{_lum(theme.panel_alt):.4f} 太接近（要 3 倍差距）")


def test_code_block_has_its_own_foreground_token():
    """终端块的前景色必须来自令牌——组件里不允许硬编码色值。"""
    assert theme.code_fg
    assert _lum(theme.code_fg) > _lum(theme.code_bg)


# ── 正文可读性 ────────────────────────────────────────────────────────
def test_body_text_is_readable_on_panels():
    """正文/次要文字在卡片上要读得清（正文 AA，次要文字 ≥4.5 的一半）。"""
    for skin in SKINS:
        for m in ("light", "dark"):
            with mode(m, skin):
                assert _contrast(theme.fg, theme.panel) >= 7.0, (
                    f"{skin}/{m} 正文对比度只有 {_contrast(theme.fg, theme.panel):.1f}:1")
                assert _contrast(theme.muted, theme.panel) >= 4.5, (
                    f"{skin}/{m} 次要文字对比度只有 "
                    f"{_contrast(theme.muted, theme.panel):.1f}:1")
                assert _contrast(theme.faint, theme.bg) >= 2.5, (
                    f"{skin}/{m} 弱化文字对比度只有 "
                    f"{_contrast(theme.faint, theme.bg):.1f}:1")


def test_on_color_picks_readable_foreground():
    """强色底上的字必须自动算（白 or 近黑），不能写死。"""
    for skin in SKINS:
        for m in ("light", "dark"):
            with mode(m, skin):
                for bg in (theme.accent, theme.chrome_accent, theme.ok,
                           theme.warn, theme.err, theme.info):
                    ratio = _contrast(on_color(bg), bg)
                    assert ratio >= 4.5, (
                        f"{skin}/{m} 底色 {bg} 上的前景色对比度只有 {ratio:.1f}:1")
