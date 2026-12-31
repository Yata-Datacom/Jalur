# -*- mode: python ; coding: utf-8 -*-
"""Jalur.exe（onefile）打包配置：server+web 启动器。

双击 exe = 起 FastAPI 服务（API + 控制台 + WS）并自动打开浏览器控制台。
- console=True：保留控制台窗口显示日志（服务进程，关窗即停服）；
- datas：web_frontend（控制台静态资源）与 templates（配置模板）打进包内；
- hiddenimports：uvicorn 的 loop/protocol 模块按字符串动态导入，需显式收集。
"""
from PyInstaller.utils.hooks import collect_submodules

block_cipher = None

a = Analysis(
    ['src/jalur_web/launcher.py'],
    pathex=['src'],
    binaries=[],
    datas=[
        ('web_frontend', 'web_frontend'),
        ('templates', 'templates'),
        ('assets', 'assets'),
    ],
    hiddenimports=collect_submodules('uvicorn') + ['websockets'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'pytest'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='Jalur',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/icon.ico',
)