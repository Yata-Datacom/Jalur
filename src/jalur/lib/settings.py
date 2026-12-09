"""settings.py — 应用设置持久化（jalur_settings.json，exe/仓库根目录）。"""
from __future__ import annotations

import json
import logging
import os

FILENAME = "jalur_settings.json"
# 更名历史：netwright → jalur（v4.8.0 改名）；更早还有 netforge（3.4 之前）
LEGACY_FILENAMES = ("netwright_settings.json", "netforge_settings.json")
DEFAULTS = {
    "theme_mode": "dark",
    # 外观 = 皮肤（外壳 + 内容区 + 强调色）；theme_skin 为空 = 首次启动，
    # 用默认皮肤（theme.DEFAULT_SKIN），theme_hue 为空 = 跟随皮肤默认强调色
    "theme_skin": "",
    "theme_hue": "",
    "rest_port": 8899,
    "ui_language": "zh",        # 界面语言：zh / en / ms（v4.9.0）
    "last_page": "dashboard",
    "auto_refresh": True,
    "nav_collapsed": False,
    "log_level": "WARNING",       # R9：jalur.* 日志级别
    "backup_dir": "",             # R9：备份目录（留空 = 程序目录/exe 同级）
}

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")


def settings_path(base_dir: str) -> str:
    return os.path.join(base_dir, FILENAME)


def load_settings(base_dir: str) -> dict:
    path = settings_path(base_dir)
    if not os.path.exists(path):
        for legacy_name in LEGACY_FILENAMES:
            legacy = os.path.join(base_dir, legacy_name)
            if os.path.isfile(legacy):
                path = legacy
                break
    raw: dict = {}
    try:
        with open(path, encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            raw = loaded
    except (OSError, ValueError):
        raw = {}

    data = dict(DEFAULTS)
    # 旧版本遗留的 "theme": "深空蓝 · 暗" → 能推出明暗就迁到 theme_mode
    legacy_theme = str(raw.get("theme") or "")
    if legacy_theme and "theme_mode" not in raw:
        data["theme_mode"] = "light" if ("浅" in legacy_theme or "亮" in legacy_theme) else "dark"
    data.update({k: v for k, v in raw.items() if k != "theme"})
    return data


def save_settings(settings: dict, base_dir: str) -> bool:
    path = settings_path(base_dir)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def apply_log_level(level: str) -> str:
    """把日志级别应用到 jalur.* 命名空间（R9 设置项，改动即时生效）。

    非法值回退 WARNING；返回实际生效的级别名。
    """
    name = str(level or "").strip().upper()
    if name not in LOG_LEVELS:
        name = "WARNING"
    logging.getLogger("jalur").setLevel(getattr(logging, name))
    return name
