"""Web 控制台页面截图：起服务后运行，产出 docs/screenshots/web-*.png。

用法：python tools/capture_web_screens.py [base_url] [admin_token]
默认 http://127.0.0.1:8768 / shot-token-123。
使用系统已装的 Edge（playwright channel=msedge），无需下载浏览器。
"""
import sys
import urllib.request
import json

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8768"
ADMIN_TOKEN = sys.argv[2] if len(sys.argv) > 2 else "shot-token-123"
OUT = "docs/screenshots"

PAGES = [
    ("dashboard", "总览"),
    ("devices", "设备管理"),
    ("topology", "拓扑"),
    ("intents", "意图下发"),
    ("events", "事件日志"),
]


def get_token() -> str:
    req = urllib.request.Request(
        BASE + "/api/v2/auth/token",
        data=json.dumps({"username": "admin", "admin_token": ADMIN_TOKEN}).encode(),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req))["access_token"]


def main() -> None:
    token = get_token()
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)

        # 登录页：不带 token 的干净上下文
        ctx_login = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx_login.new_page()
        page.goto(BASE + "/")
        page.wait_for_timeout(1000)
        page.screenshot(path=f"{OUT}/web-login.png")
        ctx_login.close()

        # 已登录页面：localStorage 预置 token
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        ctx.add_init_script(
            f"localStorage.setItem('jalur_token', {json.dumps(token)});"
            "localStorage.setItem('jalur_username', 'admin');")
        page = ctx.new_page()
        page.goto(BASE + "/")
        page.wait_for_timeout(1500)
        for name, _label in PAGES:
            page.evaluate(f"app.navigateTo('{name}')")
            page.wait_for_timeout(1500 if name == "topology" else 900)
            page.screenshot(path=f"{OUT}/web-{name}.png")
            print(f"captured web-{name}.png")
        ctx.close()
        browser.close()


if __name__ == "__main__":
    main()