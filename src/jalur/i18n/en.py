"""en.py — English 翻译表。

键 = 中文原文，值 = 英文译文。
缺失的键会退回中文原文（界面不空），并由 tools/i18n_check.py 报出来。
"""

CATALOG: dict = {}
