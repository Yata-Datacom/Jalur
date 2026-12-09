"""test_skins.py — 皮肤（skin）机制的行为约束。

皮肤 = 外壳色 + 内容区底色 + 默认强调色，换肤只换气质、不改语义。
这里守住三件事：
  * 切换皮肤真的换了气质（外壳色变、强调色跟到该皮肤的默认色）；
  * 每套皮肤在明暗两种模式下都把令牌凑齐、且外壳永远压得住内容区；
  * 皮肤表本身自洽（名字唯一、强调色存在、默认值合法）。
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from netwright.lib.settings import DEFAULTS  # noqa: E402
from netwright.theme import (  # noqa: E402
    DEFAULT_SKIN, PRIMARY_HUES, SKINS, on_color, theme,
)

REQUIRED_TOKENS = (
    "bg", "panel", "panel_alt", "line", "fg", "muted", "faint",
    "accent", "accent_soft", "accent_deep", "primary",
    "chrome", "chrome_alt", "chrome_line", "chrome_fg", "chrome_muted",
    "chrome_faint", "chrome_accent",
    "ok", "warn", "err", "info",
    "success_soft", "warn_soft", "err_soft", "neutral_soft",
    "code_bg", "code_fg", "topo_bg", "topo_grid",
    "nav1", "nav2", "header1", "header2", "grad1", "grad2", "zebra",
    "success", "warning", "danger", "border", "surface", "text_secondary",
)


def _lum(value: str) -> float:
    def chan(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    raw = value.lstrip("#")
    r, g, b = (chan(int(raw[i:i + 2], 16) / 255) for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def test_skin_registry_is_self_consistent():
    labels, shorts = [], []
    for key, defn in SKINS.items():
        assert defn["label"] and defn["short"], f"皮肤 {key} 缺名字"
        assert defn["desc"], f"皮肤 {key} 缺说明"
        assert defn["hue"] in PRIMARY_HUES, (
            f"皮肤 {key} 的默认强调色 {defn['hue']} 不在色板里")
        assert len(defn["short"]) <= 4, (
            f"皮肤 {key} 的简称 {defn['short']} 太长（顶栏放不下）")
        labels.append(defn["label"])
        shorts.append(defn["short"])
    assert len(set(labels)) == len(labels), "皮肤全名有重复"
    assert len(set(shorts)) == len(shorts), "皮肤简称有重复"


def test_default_skin_is_valid():
    assert DEFAULT_SKIN in SKINS
    assert theme.skin in SKINS


def test_unknown_skin_raises_valueerror():
    try:
        theme.use_mode("dark", None, "no-such-skin")
    except ValueError:
        pass
    else:
        raise AssertionError("未知皮肤应当抛 ValueError（不猜、不静默回退）")
    try:
        theme.use_mode("no-such-mode")
    except ValueError:
        pass
    else:
        raise AssertionError("未知模式应当抛 ValueError")


def test_switching_skin_changes_chrome_and_resets_hue():
    old = (theme.mode, theme.hue, theme.skin)
    try:
        for key, defn in SKINS.items():
            other = next(k for k in SKINS if k != key)   # 从别的皮肤切过来
            theme.use_mode("dark", "橙", other)
            theme.use_mode("dark", None, key)
            assert theme.skin == key
            assert theme.hue == defn["hue"], (
                f"换到 {key} 后强调色应跟到 {defn['hue']}，实际 {theme.hue}")
            if "chrome" in defn:
                assert theme.chrome == defn["chrome"]["chrome"]
                assert theme.chrome_alt == defn["chrome"]["chrome_alt"]
    finally:
        theme.use_mode(*old)


def test_explicit_hue_wins_over_skin_default():
    """换皮肤时强调色跟到该皮肤默认；同一次调用里显式给了 hue 就以它为准。"""
    old = (theme.mode, theme.hue, theme.skin)
    try:
        theme.use_mode("dark", "紫", "glacier")
        assert theme.hue == "紫"
        theme.use_mode("dark", None, "sea")
        assert theme.hue == SKINS["sea"]["hue"], "换皮肤后强调色应跟到该皮肤默认"
        theme.use_mode("dark", "紫", "snowline")
        assert theme.hue == "紫", "同一次调用显式给的 hue 优先"
    finally:
        theme.use_mode(*old)


def test_toggle_mode_keeps_skin():
    old = (theme.mode, theme.hue, theme.skin)
    try:
        theme.use_mode("dark", None, "snowline")
        theme.toggle_mode()
        assert theme.mode == "light"
        assert theme.skin == "snowline"
        assert theme.hue == SKINS["snowline"]["hue"]
    finally:
        theme.use_mode(*old)


def test_every_skin_provides_all_tokens():
    old = (theme.mode, theme.hue, theme.skin)
    try:
        for key in SKINS:
            for m in ("light", "dark"):
                theme.use_mode(m, None, key)
                for token in REQUIRED_TOKENS:
                    value = getattr(theme, token)
                    assert isinstance(value, str) and value.startswith("#"), (
                        f"{key}/{m} 的令牌 {token} 不是合法色值：{value!r}")
    finally:
        theme.use_mode(*old)


def test_shell_stays_dark_in_both_modes():
    """外壳（顶栏 + 侧栏）两种模式都保持深色，内容区才是亮的。"""
    old = (theme.mode, theme.hue, theme.skin)
    try:
        for key in SKINS:
            for m in ("light", "dark"):
                theme.use_mode(m, None, key)
                assert _lum(theme.chrome) < 0.12, (
                    f"{key}/{m} 外壳 {theme.chrome} 太亮")
                assert _lum(theme.panel) > _lum(theme.chrome), (
                    f"{key}/{m} 卡片比外壳还暗")
    finally:
        theme.use_mode(*old)


def test_light_mode_cards_are_snow_white():
    """浅色模式的卡片是"雪白"——内容区要干净，别糊成一片灰。"""
    old = (theme.mode, theme.hue, theme.skin)
    try:
        for key in SKINS:
            theme.use_mode("light", None, key)
            assert theme.panel.upper() == "#FFFFFF", (
                f"{key} 浅色模式的卡片底色不是纯白：{theme.panel}")
    finally:
        theme.use_mode(*old)


def test_classic_skin_keeps_legacy_palette():
    """classic 必须还是 4.3 之前那套藏青（回退路径要真的能用）。"""
    old = (theme.mode, theme.hue, theme.skin)
    try:
        theme.use_mode("light", None, "classic")
        assert theme.chrome == "#0E1B2A"
        assert theme.bg == "#F5F7FA"
        assert theme.accent == PRIMARY_HUES["蓝"]["light"]
        theme.use_mode("dark", None, "classic")
        assert theme.chrome == "#080F18"
        assert theme.bg == "#0F1216"
    finally:
        theme.use_mode(*old)


def test_theme_on_helper_matches_module_function():
    assert theme.on(theme.accent) == on_color(theme.accent)
    assert theme.on(theme.accent) in ("#FFFFFF", "#0B1220")


def test_settings_defaults_include_skin():
    """设置里要留得住皮肤；空串 = 首次启动 → 用默认皮肤。"""
    assert "theme_skin" in DEFAULTS
    assert "theme_hue" in DEFAULTS
