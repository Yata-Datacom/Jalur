"""jalur_web 服务层与 API 的冒烟测试（B2/B3/M1/M5 回归）。

不连真实设备：JalurService 用临时数据目录初始化，API 走 TestClient + JWT。
"""
import os
import tempfile

import pytest

# JWT / secret 必须在 import jalur_web.auth 之前就位
os.environ.setdefault("JALUR_SECRET_KEY", "test-secret-for-unit-tests-only!")  # ≥32 字节（HS256 要求）
os.environ.setdefault("JALUR_ADMIN_TOKEN", "test-admin-token")

from fastapi.testclient import TestClient  # noqa: E402

from jalur.lib.inventory import Device, Inventory  # noqa: E402
from jalur.sdn.model import NetworkGraph  # noqa: E402
from jalur_web.services.jalur_service import JalurService  # noqa: E402


@pytest.fixture()
def service(tmp_path):
    """每个测试独立的服务实例（绕过单例：重置 _instance 后重新初始化）。"""
    JalurService.reset_instance()
    svc = JalurService.get_instance()
    svc.initialize(data_dir=str(tmp_path))
    yield svc
    JalurService.reset_instance()


@pytest.fixture()
def client(tmp_path):
    """API 客户端：lifespan 会用 ./data 初始化服务单例——先重置再让 lifespan 接管，
    数据目录指到 tmp_path（JALUR_DATA_DIR），避免污染仓库。"""
    JalurService.reset_instance()
    os.environ["JALUR_DATA_DIR"] = str(tmp_path / "web_data")
    from jalur_web.main import app
    with TestClient(app) as c:
        yield c
    JalurService.reset_instance()
    os.environ.pop("JALUR_DATA_DIR", None)


def _token(client):
    r = client.post("/api/v2/auth/token",
                    json={"username": "ut", "admin_token": os.environ["JALUR_ADMIN_TOKEN"]})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


# ── 服务层 ─────────────────────────────────────────────────────────

def test_get_topology_with_edges(service):
    """B2 回归：图里有边时 get_topology 不得抛 AttributeError（Edge 字段是 a/b）。"""
    graph = NetworkGraph()
    graph.add_node("sw1", "huawei")
    graph.add_node("sw2", "huawei")
    graph.add_edge("sw1", "sw2", "GE0/0/1", "GE0/0/2")
    service.store.graph.merge(graph)

    topo = service.get_topology()
    assert len(topo["nodes"]) == 2
    assert len(topo["edges"]) == 1
    edge = topo["edges"][0]
    assert edge["source"] == "sw1" and edge["target"] == "sw2"
    assert edge["interface"] == "GE0/0/1"


def test_list_devices_no_blocking_ping(service):
    """M5 回归：列表不做逐台 ping，status 为 unknown。"""
    service.inventory.add(Device(host="192.0.2.1", vendor="huawei", hostname="SW1"))
    devices = service.list_devices()
    assert len(devices) == 1
    assert devices[0]["status"] == "unknown"


def test_delete_device_by_host(service):
    """M5 回归：delete_device(host) 按地址删（旧实现把 host 当索引传会 TypeError）。"""
    service.inventory.add(Device(host="192.0.2.2", vendor="huawei"))
    assert service.delete_device("192.0.2.2") is True
    assert service.delete_device("192.0.2.2") is False
    assert len(service.inventory.devices) == 0


def test_plan_intent_catalog_namespace(service):
    """plan_intent 支持 catalog 命名空间（vlan_add 走 build_commands）。"""
    service.inventory.add(Device(host="192.0.2.1", vendor="huawei"))
    result = service.plan_intent("vlan_add", {"vlan_id": "10"})
    assert result["plan"][0]["commands"] == ["vlan 10", "quit"]


def test_plan_intent_controller_namespace(service):
    """plan_intent 支持 controller 命名空间（vlan_deploy 走 dry_run）。"""
    service.inventory.add(Device(host="192.0.2.1", vendor="huawei"))
    result = service.plan_intent("vlan_deploy", {"vlans": "10"})
    assert any("vlan 10" in c for c in result["plan"][0]["commands"])


# ── API 鉴权（M1）──────────────────────────────────────────────────

def test_health_is_public(client):
    assert client.get("/api/v2/health").status_code == 200


def test_protected_routes_require_token(client):
    for path in ("/api/v2/devices", "/api/v2/topology", "/api/v2/intents"):
        assert client.get(path).status_code == 401, f"{path} 应要求 token"


def test_token_endpoint_requires_admin(client):
    # 无口令 → 403
    r = client.post("/api/v2/auth/token", json={"username": "x"})
    assert r.status_code == 403
    # 错口令 → 403
    r = client.post("/api/v2/auth/token",
                    json={"username": "x", "admin_token": "wrong"})
    assert r.status_code == 403


def test_full_flow_with_token(client):
    token = _token(client)
    headers = {"Authorization": f"Bearer {token}"}

    # 添加设备 → 列表可见 → 删除
    r = client.post("/api/v2/devices",
                    json={"host": "10.0.0.1", "vendor": "huawei"}, headers=headers)
    assert r.status_code == 200
    r = client.get("/api/v2/devices", headers=headers)
    assert r.json()["count"] >= 1
    r = client.delete("/api/v2/devices/10.0.0.1", headers=headers)
    assert r.status_code == 200

    # 坏 token → 401
    r = client.get("/api/v2/devices", headers={"Authorization": "Bearer garbage"})
    assert r.status_code == 401


# ── 单进程控制台（参照 netinspectd：同进程提供 SPA 外壳 + 静态资源）──

def test_root_serves_web_console(client):
    """GET / 返回 web_frontend 控制台 HTML（仓库内有前端时）。"""
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "<html" in r.text.lower()


def test_static_assets_served(client):
    """控制台静态资源（/js/*、/css/*）由同一进程提供。"""
    assert client.get("/js/api.js").status_code == 200
    assert client.get("/css/style.css").status_code == 200


def test_short_secret_key_rejected(monkeypatch):
    """HS256 要求密钥 ≥32 字节：短密钥拒绝签发/验证（修 PyJWT InsecureKeyLength 告警）。"""
    from jalur_web import auth
    monkeypatch.setenv("JALUR_SECRET_KEY", "too-short-key")  # 13 字节
    with pytest.raises(RuntimeError):
        auth._secret_key()
