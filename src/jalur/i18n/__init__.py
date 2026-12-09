"""i18n — 界面多语言（中文 / English / Bahasa Melayu）。

设计原则（沿用项目既有约定）：

  * **缺翻译就退回原文**，界面永远不会出现空白按钮；
  * **未知语言直接报错**，不猜；
  * **键就是中文原文**：一眼能看出漏了哪句，改中文也不会让键失效；
    键一旦消失，tools/i18n_check.py 会立刻报出来。

三种语言：

  zh —— 简体中文（原文，天然存在，不需要目录文件）
  en —— English
  ms —— Bahasa Melayu

用法：

    from jalur.i18n import tr
    tk.Label(parent, text=tr("概览"))

翻译表放在 i18n/en.py 与 i18n/ms.py 的 CATALOG 字典里，
键是中文原文，值是对应译文。
"""
from __future__ import annotations

import threading
from importlib import import_module

LANGUAGES = {"zh": "简体中文", "en": "English", "ms": "Bahasa Melayu"}
DEFAULT_LANGUAGE = "zh"
# 回退链：当前语言 → 英文 → 中文原文（键本身）
# 注意：中文本身是原文语言，不走这条链（中文界面永远显示原文，不借英文）。
FALLBACK_LANGUAGES = ("en", "zh")


class I18n:
    """语言状态 + 翻译查找。线程安全：后台线程也可以安全地取文案。"""

    def __init__(self, language: str = DEFAULT_LANGUAGE):
        self._lock = threading.RLock()
        self._lang = DEFAULT_LANGUAGE
        self._catalogs: dict = {}
        self._missing: dict = {}
        self.set_language(language)

    # ── 语言 ──────────────────────────────────────────────────────
    @property
    def language(self) -> str:
        return self._lang

    def set_language(self, lang: str) -> str:
        """切换语言。未知语言抛 ValueError（不猜、不静默回退）。"""
        code = str(lang or "").strip().lower()
        if code not in LANGUAGES:
            raise ValueError(f"未知语言：{lang!r}（支持 {', '.join(LANGUAGES)}）")
        with self._lock:
            self._lang = code
        return code

    def label(self, lang: str | None = None) -> str:
        """语言的自称（简体中文 / English / Bahasa Melayu）。"""
        return LANGUAGES.get(lang or self._lang, lang or "")

    @staticmethod
    def available() -> list:
        return [(code, name) for code, name in LANGUAGES.items()]

    # ── 目录 ──────────────────────────────────────────────────────
    def catalog(self, lang: str) -> dict:
        """取某个语言的翻译表（中文是原文，没有目录文件）。"""
        code = str(lang or "").strip().lower()
        if code not in LANGUAGES:
            raise ValueError(f"未知语言：{lang!r}")
        with self._lock:
            cached = self._catalogs.get(code)
        if cached is not None:
            return cached
        if code == "zh":
            catalog: dict = {}
        else:
            module = import_module(f".{code}", __package__)
            catalog = dict(getattr(module, "CATALOG", {}))
        with self._lock:
            self._catalogs[code] = catalog
        return catalog

    def missing(self, lang: str | None = None) -> set:
        """当前语言下没找到翻译的键（给审计工具用）。"""
        code = lang or self._lang
        with self._lock:
            return set(self._missing.get(code, ()))

    def clear_missing(self) -> None:
        with self._lock:
            self._missing.clear()

    # ── 翻译 ──────────────────────────────────────────────────────
    def tr(self, key: str, **fmt) -> str:
        """翻译。找不到就返回原文——界面宁可中文，也不能是空白。

        中文是**原文语言**：中文界面直接显示原文，绝不借英文——
        否则中文用户会在没改语言的情况下看到半中半英。
        其它语言才走回退链：当前语言 → 英文 → 原文。
        """
        text = str(key)
        catalog = self.catalog(self._lang)
        if text in catalog:
            out = catalog[text]
        elif self._lang == DEFAULT_LANGUAGE:
            out = text
        else:
            fallback = self.catalog("en")
            if text in fallback:
                out = fallback[text]
            else:
                out = text
                with self._lock:
                    self._missing.setdefault(self._lang, set()).add(text)
        if fmt:
            try:
                out = out.format(**fmt)
            except (KeyError, IndexError, ValueError):
                # 占位符对不上就退回原文——宁可难看，也别崩界面
                out = text
        return out


# 全局单例：整个应用共用一份语言状态
i18n = I18n()


def tr(key: str, **fmt) -> str:
    """翻译（全局入口）。"""
    return i18n.tr(key, **fmt)


def trf(template: str, *args, **fmt) -> str:
    """翻译带占位符的模板（{0}、{1} …）。

    f-string 不能直接当键，所以调用点写成 trf("已保存：{0}", name)：
    模板是键、参数按序填回——语序不同的语言照样正确。
    """
    out = i18n.tr(template)
    if not args and not fmt:
        return out
    try:
        return out.format(*args, **fmt)
    except (IndexError, KeyError, ValueError):
        return out


def set_language(lang: str) -> str:
    """切换全局语言。"""
    return i18n.set_language(lang)


def get_language() -> str:
    """当前语言代码。"""
    return i18n.language


def missing_keys(lang: str | None = None) -> set:
    """当前语言下缺翻译的键。"""
    return i18n.missing(lang)
