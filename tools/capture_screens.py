"""capture_screens.py — 批量刷新文档截图（docs/screenshots/）。

为什么要重写这个工具：旧版用 `ImageGrab` 抓**整屏**，于是
  * 别的窗口一挡，截到的就是桌面 / 别的程序（甚至把无关的私人窗口拍进仓库）；
  * 必须有已解锁的交互式桌面，远程会话或锁屏就废；
  * 还要往仓库的 `netwright_settings.json` 里写 `last_page` 来控制落地页。

新版走 `PrintWindow`（见 tools/capture_shot.py）：直接问窗口要自己的位图，
不看屏幕——黑屏、无桌面、窗口被遮挡都能抓到正确的窗口像素。

用法：
    python tools/capture_screens.py                 # 全部页面 × 深/浅 两套
    python tools/capture_screens.py --dark          # 只出深色
    python tools/capture_screens.py --page tenants  # 只出某一页
    python tools/capture_screens.py --out docs/screenshots

产出：docs/screenshots/<页面>-<模式>.png（1280x820，真实窗口像素）+ onboarding.png。

演示数据、租户、设置全部落在临时目录——不碰仓库里的数据文件。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
for _p in (SRC, os.path.join(ROOT, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from capture_shot import grab_hwnd  # noqa: E402
from netwright.pages import PAGE_REGISTRY  # noqa: E402

MODES = ("dark", "light")


def seed_demo(app) -> None:
    """灌演示数据：设备 + 链路 + fabric 角色 + 一个演示租户。

    没有角色标注，租户页的 fabric 卡片只会显示"未标注"——截图就白拍了。
    """
    from netwright import demo as demo_mod
    demo_mod.seed(app.inventory)
    app.inventory.save()
    app.controller_store.sync_inventory()

    deg: dict = {}
    for edge in app.controller_store.graph.edges:
        deg[edge.a] = deg.get(edge.a, 0) + 1
        deg[edge.b] = deg.get(edge.b, 0) + 1
    spines = {n for n, _ in sorted(deg.items(), key=lambda kv: -kv[1])[:2]}
    for dev in app.inventory.devices:
        dev.role = "spine" if dev.display_name in spines else "leaf"
    app.inventory.save()

    try:
        # LazyPages.get 不会触发构建——要用 [] 才会走 __missing__ 把页面建出来
        page = app.pages["tenants"]
        if page is not None:
            page.var_name.set("acme-corp")
            page.var_pools.set("10.10.0.0/24")
            page.var_vlan.set("110")
            page.add_tenant()
            page.refresh()
    except Exception as exc:      # noqa: BLE001 造数失败不该让整批截图挂掉
        print("演示租户准备失败（继续）：%s" % exc)

    try:
        seed_cloud_demo(app)
    except Exception as exc:      # noqa: BLE001
        print("演示云侧数据准备失败（继续）：%s" % exc)


def seed_cloud_demo(app) -> None:
    """演示云侧：一个端点 + 几条云侧网段（其中一条和演示租户网段重叠）。

    页面会随 show() 重建，所以这个函数要在每次切到云侧页之后再调一次。
    """
    from netwright.sdn.cloud import CloudEndpoint, CloudNetwork
    from netwright.sdn.cloud.registry import protect_secret
    token, _downgrade = protect_secret("demo-token")
    app.controller_store.cloud.upsert(CloudEndpoint(
        name="k8s-prod", kind="k8s", url="https://k8s.demo.internal",
        secret=token))
    page = app.pages["cloud"]
    clouds = [
        CloudNetwork(name="prod/web", cidr="10.10.0.10/32", kind="service",
                     source="k8s-prod", detail="ClusterIP · prod"),
        CloudNetwork(name="prod/api", cidr="10.10.0.11/32", kind="service",
                     source="k8s-prod", detail="ClusterIP · prod"),
        CloudNetwork(name="prod", kind="namespace", source="k8s-prod",
                     detail="命名空间（无地址段）"),
    ]
    page.refresh()
    page._pull_done(app.controller_store.cloud.get("k8s-prod"), clouds, [], "", True)


def _shot(app, out: str, target=None) -> bool:
    target = target or app
    img = grab_hwnd(target.winfo_id())
    if img is None:
        raise RuntimeError("PrintWindow 没拿到内容")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    img.save(out)
    return True


def main(argv: list) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    flags = {a for a in argv[1:] if a.startswith("--")}
    out_dir = os.path.join(ROOT, "docs", "screenshots")
    page_filter = None
    for i, a in enumerate(argv):
        if a == "--out" and i + 1 < len(argv):
            out_dir = os.path.abspath(argv[i + 1])
        elif a == "--page" and i + 1 < len(argv):
            page_filter = argv[i + 1]
    # 只有 --dark / --light 才是模式开关；--page / --out 不该把模式清空
    mode_flags = {a for a in flags if a in ("--dark", "--light")}
    modes = [m for m in MODES if not mode_flags or ("--" + m) in mode_flags]
    pages = [k for k in PAGE_REGISTRY if not page_filter or k == page_filter]
    if not pages:
        print("没有匹配的页面：%s" % page_filter)
        return 1

    import netwright.lib.inventory as inv_mod
    import netwright.lib.controller.deploy as deploy_mod
    import netwright.app as app_mod

    tmp = tempfile.mkdtemp(prefix="netwright_screens_")
    inv_mod._base_dir = lambda: tmp
    deploy_mod._base_dir = lambda: tmp
    app_mod.BASE_DIR = tmp

    app = app_mod.NetWrightApp()
    ok, failed = [], []
    try:
        app.geometry("1280x820")
        seed_demo(app)
        app.lift()
        app.attributes("-topmost", True)
        app.update_idletasks()
        app.update()
        for mode in modes:
            app.apply_theme(mode)
            for _ in range(10):
                time.sleep(0.05)
                app.update()
            for key in pages:
                out = os.path.join(out_dir, "%s-%s.png" % (key, mode))
                try:
                    app.show(key)
                    if key == "cloud":
                        seed_cloud_demo(app)   # 页面随 show() 重建，得重新灌演示数据
                    for _ in range(26):        # 力导向拓扑要几帧才稳
                        time.sleep(0.05)
                        app.update()
                    _shot(app, out)
                    ok.append(out)
                    print("已保存 %s" % os.path.relpath(out, ROOT))
                except Exception as exc:      # noqa: BLE001 一页失败不影响其它页
                    failed.append((key, mode, str(exc)))
                    print("失败 %s-%s：%s" % (key, mode, exc))

        # 引导弹窗（Toplevel）单独抓
        if not page_filter:
            try:
                app.open_help()
                for _ in range(12):
                    time.sleep(0.05)
                    app.update()
                dlg = getattr(app, "_help_dialog", None)
                if dlg is not None:
                    out = os.path.join(out_dir, "onboarding.png")
                    _shot(app, out, target=dlg)
                    ok.append(out)
                    print("已保存 %s" % os.path.relpath(out, ROOT))
            except Exception as exc:      # noqa: BLE001
                print("引导弹窗截图失败：%s" % exc)
    finally:
        app.destroy()

    print("\n完成：%d 张成功，%d 张失败" % (len(ok), len(failed)))
    if failed:
        print("失败清单：" + "、".join("%s-%s" % (k, m) for k, m, _ in failed))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
