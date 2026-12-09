"""页面注册表与导航分组。

新增工作区：写一个继承 ``widgets.Page`` 的类，在 ``PAGE_REGISTRY`` 登记，
再到 ``NAV_GROUPS`` 里挂上分组即可——外壳与快捷键无需改动。
"""
from .cheatsheet import CheatPage
from .cloud import CloudPage
from .controller import ControllerPage
from .dashboard import DashboardPage
from .discovery import DiscoveryPage
from .events import EventsPage
from .generation import GeneratePage
from .inspection import InspectPage
from .inventory import InventoryPage
from .ops import OpsPage
from .settings import SettingsPage
from .tenants import TenantsPage
from .timeline import TimelinePage
from .topology import TopologyPage
from .toolbox import ToolboxPage

# 第二个字段是**图标 key**（netwright.icons 里的手绘线性图标），
# 不是 Unicode 字符——字符字形随系统字体回退而变，跨机器不一致。
PAGE_REGISTRY = {
    "dashboard": ("概览", "dashboard", DashboardPage),
    "topology": ("拓扑", "topology", TopologyPage),
    "controller": ("意图与策略", "controller", ControllerPage),
    "events": ("事件", "events", EventsPage),
    "inventory": ("设备清单", "inventory", InventoryPage),
    "discovery": ("资产盘点", "discovery", DiscoveryPage),
    "inspect": ("批量巡检", "inspect", InspectPage),
    "generate": ("配置生成", "generate", GeneratePage),
    "toolbox": ("工具箱", "toolbox", ToolboxPage),
    "cheat": ("命令速查", "cheat", CheatPage),
    "timeline": ("时间线", "timeline", TimelinePage),
    "ops": ("运维中心", "ops", OpsPage),
    "settings": ("设置", "settings", SettingsPage),
    "tenants": ("租户与隔离域", "tenant", TenantsPage),
    "cloud": ("云侧接入", "cloud", CloudPage),
}

# 侧栏分组（key, 显示名, 图标 key）；顺序即导航顺序
NAV_GROUPS = [
    ("控制器", [
        ("dashboard", "概览", "dashboard"),
        ("topology", "拓扑", "topology"),
        ("controller", "意图与策略", "controller"),
        ("events", "事件", "events"),
    ]),
    ("云网融合", [
        ("tenants", "租户与隔离域", "tenant"),
        ("cloud", "云侧接入", "cloud"),
    ]),
    ("资源", [
        ("inventory", "设备清单", "inventory"),
        ("discovery", "资产盘点", "discovery"),
    ]),
    ("运维", [
        ("inspect", "批量巡检", "inspect"),
        ("generate", "配置生成", "generate"),
        ("toolbox", "工具箱", "toolbox"),
        ("cheat", "命令速查", "cheat"),
    ]),
    ("系统", [
        ("timeline", "时间线", "timeline"),
        ("ops", "运维中心", "ops"),
        ("settings", "设置", "settings"),
    ]),
]
