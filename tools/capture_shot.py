"""capture_shot.py — 抓真实窗口像素（截图自动化，不依赖桌面可见）。

为什么不用 ImageGrab：那是抓**屏幕**，而 CI / 远程会话 / 锁屏环境下
屏幕合成可能是纯黑——本机就是这样（抓回来 2560x1600 全黑）。
PrintWindow 则直接问窗口要自己的位图（WM_PRINT），不看屏幕，所以黑屏也能抓。

用法：
    python tools/capture_shot.py <输出.png> [--app] [--page dashboard] [--w 1280] [--h 820]

    --app   抓 NetWright 主窗口（灌演示数据，可指定页面）
    不带 --app 时抓当前 Python 进程的 Tk 主窗口（需在本进程里建窗口）

依赖：Pillow（dev extra）。
"""
from __future__ import annotations

import ctypes
import os
import sys
import time
from ctypes import wintypes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

# 64 位下句柄是 8 字节，不显式声明会被截断——这一步不做就是随机崩溃
user32.GetWindowDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
user32.PrintWindow.restype = wintypes.BOOL
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
                             ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
gdi32.GetDIBits.restype = ctypes.c_int
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]

GA_ROOT = 2


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


def grab_hwnd(hwnd, flags=(2, 0)):
    """抓取窗口位图，返回 PIL Image；失败返回 None。"""
    from PIL import Image
    hwnd = user32.GetAncestor(hwnd, GA_ROOT) or hwnd
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    if w <= 0 or h <= 0:
        return None
    hdc = user32.GetWindowDC(hwnd)
    memdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    old = gdi32.SelectObject(memdc, bmp)
    ok = False
    for flag in flags:                 # 2 = PW_RENDERFULLCONTENT，0 = 整窗
        if user32.PrintWindow(hwnd, memdc, flag):
            ok = True
            break
    if not ok:
        gdi32.SelectObject(memdc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(memdc)
        user32.ReleaseDC(hwnd, hdc)
        return None
    bi = BITMAPINFO()
    bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.bmiHeader.biWidth = w
    bi.bmiHeader.biHeight = -h          # 负数 = 自上而下
    bi.bmiHeader.biPlanes = 1
    bi.bmiHeader.biBitCount = 32
    bi.bmiHeader.biCompression = 0
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(memdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    img = Image.frombuffer("RGB", (w, h), buf, "raw", "BGRX", 0, 1)
    gdi32.SelectObject(memdc, old)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(memdc)
    user32.ReleaseDC(hwnd, hdc)
    return img


def capture_app(out: str, page: str = "dashboard", width: int = 1280, height: int = 820):
    """抓 NetWright 主窗口（临时目录 + 演示数据，不污染仓库）。"""
    import tempfile
    tmp = tempfile.mkdtemp(prefix="netwright_shot_")
    import netwright.lib.inventory as inv_mod
    import netwright.lib.controller.deploy as deploy_mod
    import netwright.app as app_mod
    inv_mod._base_dir = lambda: tmp
    deploy_mod._base_dir = lambda: tmp
    app_mod.BASE_DIR = tmp
    from netwright import demo as demo_mod

    app = app_mod.NetWrightApp()
    try:
        app.geometry(f"{width}x{height}")
        demo_mod.seed(app.inventory)
        app.inventory.save()
        app.lift()
        app.attributes("-topmost", True)
        app.update_idletasks()
        app.update()
        app.show(page)
        for _ in range(24):           # 等页面画完（拓扑布局是力导向，要几帧）
            time.sleep(0.05)
            app.update()
        img = grab_hwnd(app.winfo_id())
        if img is None:
            print("抓取失败：PrintWindow 没拿到内容")
            return 1
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        img.save(out)
        print(f"已保存 {out}（{page}，{img.width}x{img.height}）")
        return 0
    finally:
        app.destroy()


def main(argv: list) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    flags = {a for a in argv[1:] if a.startswith("--")}
    out = args[0] if args else os.path.join(ROOT, "docs", "screenshots", "app.png")
    page = "dashboard"
    for i, a in enumerate(argv):
        if a == "--page" and i + 1 < len(argv):
            page = argv[i + 1]
    if "--app" in flags:
        return capture_app(out, page=page)
    print("只支持 --app 模式（抓 NetWright 主窗口）")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
