"""i18n_check.py — 多语言覆盖率门禁（CI 用）。

界面多语言最容易烂尾的地方是"新加了文案，忘了译"。这个工具把这件事变成硬门禁：
  * 扫描源码里所有 tr()/trf() 的键 + 模块级渲染数据；
  * 逐语言核对 en / ms 译表；
  * 有缺失就退出码 1 —— CI 直接红。

用法：
    python tools/i18n_check.py
    python tools/i18n_check.py --lang en      # 只查某一种语言
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "src"))

from i18n_keys import collect_keys  # noqa: E402

LANGUAGES = ("en", "ms")


def load_catalog(lang: str) -> dict:
    from importlib import import_module
    module = import_module(f"jalur.i18n.{lang}")
    return dict(getattr(module, "CATALOG", {}))


def main(argv: list) -> int:
    langs = LANGUAGES
    for i, arg in enumerate(argv):
        if arg == "--lang" and i + 1 < len(argv):
            langs = (argv[i + 1],)

    keys = collect_keys()
    print("界面文案键：%d 条" % len(keys))
    failed = False
    for lang in langs:
        catalog = load_catalog(lang)
        missing = sorted(k for k in keys if k not in catalog)
        extra = sorted(k for k in catalog if k not in keys)
        empty = sorted(k for k, v in catalog.items() if not str(v).strip())
        print("\n[%s] 已译 %d / %d（%.1f%%）" % (
            lang, len(keys) - len(missing), len(keys),
            100.0 * (len(keys) - len(missing)) / max(1, len(keys))))
        if missing:
            failed = True
            print("  缺 %d 条，前 10 条：" % len(missing))
            for key in missing[:10]:
                print("    - %r" % key)
        if empty:
            failed = True
            print("  空译文 %d 条，前 5 条：%s" % (
                len(empty), [repr(k) for k in empty[:5]]))
        if extra:
            print("  提示：%d 条译文已用不上（源码里找不到对应键）" % len(extra))
    if failed:
        print("\n多语言门禁未过：把缺的键补进 src/jalur/i18n/<语言>.py。")
        return 1
    print("\n多语言门禁通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
