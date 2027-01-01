"""共享测试夹具：数据目录隔离（不污染仓库）。

v5.0.0 起桌面 GUI 退役，夹具只保留数据目录隔离；
Web 服务的夹具见各 test_web_* / test_auth_* 模块自建。
"""
from __future__ import annotations

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)


@pytest.fixture(autouse=True)
def isolated_data(tmp_path, monkeypatch):
    """把清单/审计等数据目录重定向到 tmp，保证用例互不影响、不写仓库。"""
    monkeypatch.setattr("jalur.lib.inventory._base_dir", lambda: str(tmp_path))
    monkeypatch.setattr("jalur.lib.controller.deploy._base_dir", lambda: str(tmp_path))