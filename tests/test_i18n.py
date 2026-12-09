"""test_i18n.py — 界面多语言（v4.9.0）。

多语言最容易烂尾的地方是"新加了文案，忘了译"——界面出现半中半英。
这组用例把"不许漏译"变成硬门禁：

  * en / ms 两份译表必须覆盖**全部**界面文案键；
  * 译文不许为空；
  * 占位符（{0}、{lang}）必须与原文一一对应，翻错了立刻红；
  * 缺翻译时退回原文并记录——界面宁可中文，也不能是空白；
  * 未知语言直接抛 ValueError，不猜、不静默回退。
"""
from __future__ import annotations

import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
TOOLS = os.path.join(ROOT, "tools")
for _p in (SRC, TOOLS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from jalur.i18n import (  # noqa: E402
    DEFAULT_LANGUAGE,
    FALLBACK_LANGUAGES,
    LANGUAGES,
    I18n,
    get_language,
    missing_keys,
    set_language,
    tr,
    trf,
)

LANGS = ("en", "ms")
PH = re.compile(r"\{(\d+)\}|\{lang\}")


@pytest.fixture(autouse=True)
def _restore_language():
    """每个用例结束后把全局语言放回中文，避免用例之间互相污染。"""
    before = get_language()
    yield
    set_language(before)


def _catalog(lang: str) -> dict:
    from importlib import import_module
    module = import_module(f"jalur.i18n.{lang}")
    return dict(getattr(module, "CATALOG", {}))


def _ui_keys() -> set:
    from i18n_keys import collect_keys
    return collect_keys()


# ── 语言状态 ────────────────────────────────────────────────────────
def test_default_language_is_chinese():
    assert DEFAULT_LANGUAGE == "zh"
    assert LANGUAGES["zh"] == "简体中文"
    assert set(LANGUAGES) == {"zh", "en", "ms"}


def test_switch_language_roundtrip():
    for code in ("en", "ms", "zh"):
        assert set_language(code) == code
        assert get_language() == code


def test_unknown_language_raises_valueerror():
    with pytest.raises(ValueError):
        set_language("fr")
    with pytest.raises(ValueError):
        set_language("")


def test_unknown_language_in_constructor_raises():
    with pytest.raises(ValueError):
        I18n("xx")


def test_fallback_chain_declares_english_then_chinese():
    assert FALLBACK_LANGUAGES == ("en", "zh")


# ── 翻译行为 ────────────────────────────────────────────────────────
def test_translate_returns_catalogue_value():
    set_language("en")
    assert tr("概览") == "Overview"
    set_language("ms")
    assert tr("概览") == "Gambaran keseluruhan"
    set_language("zh")
    assert tr("概览") == "概览"


def test_missing_key_falls_back_to_original_and_is_recorded():
    i18n = I18n("en")
    i18n.clear_missing()
    assert i18n.tr("这是一句没有翻译的文案") == "这是一句没有翻译的文案"
    assert "这是一句没有翻译的文案" in i18n.missing("en")


def test_missing_keys_helper_is_exposed():
    set_language("en")
    assert isinstance(missing_keys("en"), set)


def test_trf_fills_placeholders_in_order():
    set_language("zh")
    assert trf("已保存：{0}", "R1") == "已保存：R1"
    set_language("en")
    assert "R1" in trf("已保存：{0}", "R1")


def test_catalogue_never_returns_empty_text():
    i18n = I18n("en")
    for key in ("概览", "保存", "取消"):
        assert i18n.tr(key).strip()


# ── 覆盖门禁 ────────────────────────────────────────────────────────
@pytest.mark.parametrize("lang", LANGS)
def test_catalogue_covers_every_ui_key(lang):
    catalog = _catalog(lang)
    keys = _ui_keys()
    missing = sorted(k for k in keys if k not in catalog)
    assert not missing, "未翻译的键（前 10 条）：%r" % (missing[:10],)


@pytest.mark.parametrize("lang", LANGS)
def test_catalogue_has_no_empty_translation(lang):
    catalog = _catalog(lang)
    empty = sorted(k for k, v in catalog.items() if not str(v).strip())
    assert not empty, "空译文（前 10 条）：%r" % (empty[:10],)


@pytest.mark.parametrize("lang", LANGS)
def test_catalogue_has_no_stale_entries(lang):
    catalog = _catalog(lang)
    keys = _ui_keys()
    stale = sorted(k for k in catalog if k not in keys)
    assert not stale, "译表里已用不上的键（前 10 条）：%r" % (stale[:10],)


@pytest.mark.parametrize("lang", LANGS)
def test_placeholders_are_preserved(lang):
    """翻译不能吃掉占位符——{0} 少一个，界面就会少一个数字。"""
    catalog = _catalog(lang)
    bad = []
    for key, value in catalog.items():
        want = sorted(PH.findall(key))
        if not want:
            continue
        got = sorted(PH.findall(value))
        if want != got:
            bad.append((key, want, got))
    assert not bad, "占位符不匹配（前 5 条）：%r" % (bad[:5],)


# ── 运行时切换（GUI 冒烟）─────────────────────────────────────────
def test_runtime_language_switch_rebuilds_shell(app):
    """切换语言会重建外壳与当前页——这里只盯"别炸"与"设置记下来了"。"""
    from jalur.i18n import get_language
    for code, label in (("en", "English"), ("ms", "Bahasa"), ("zh", "简体中文")):
        app.apply_language(code)
        assert get_language() == code
        assert app.settings.get("ui_language") == code
        assert label in app.mb_lang.cget("text")
