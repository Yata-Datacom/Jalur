"""test_cloud_registry.py — 云侧端点配置与持久化。

守住：
  * 端点参数不合法就报错（缺名字、未知类型、缺地址）；
  * 凭据加密后落盘，**不进**控制器状态文件；
  * 落盘 / 读回是往返一致的。
"""
from __future__ import annotations

import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from netwright.lib.secrets import unprotect  # noqa: E402
from netwright.sdn.cloud import CloudEndpoint, CloudRegistry  # noqa: E402
from netwright.sdn.cloud.registry import FILENAME, protect_secret  # noqa: E402


def _endpoint(**kw):
    base = {"name": "k8s-prod", "kind": "k8s", "url": "https://k8s.example"}
    base.update(kw)
    return CloudEndpoint(**base)


def test_upsert_requires_name():
    registry = CloudRegistry()
    with pytest.raises(ValueError):
        registry.upsert(_endpoint(name=""))


def test_upsert_rejects_unknown_kind():
    registry = CloudRegistry()
    with pytest.raises(ValueError):
        registry.upsert(_endpoint(kind="aws"))


def test_upsert_requires_url_except_incluster_k8s():
    registry = CloudRegistry()
    with pytest.raises(ValueError):
        registry.upsert(_endpoint(url=""))
    ok = registry.upsert(_endpoint(url="", incluster=True))
    assert ok.name == "k8s-prod"


def test_upsert_replaces_same_name():
    registry = CloudRegistry()
    registry.upsert(_endpoint(url="https://a"))
    registry.upsert(_endpoint(url="https://b"))
    assert len(registry.all()) == 1
    assert registry.get("k8s-prod").url == "https://b"


def test_remove_endpoint():
    registry = CloudRegistry()
    registry.upsert(_endpoint())
    assert registry.remove("k8s-prod") is True
    assert registry.remove("k8s-prod") is False
    assert registry.all() == []


def test_save_and_load_roundtrip(tmp_path):
    registry = CloudRegistry()
    registry.upsert(_endpoint(secret="dpapi:abc"))
    assert registry.save(str(tmp_path)) is True

    path = os.path.join(str(tmp_path), FILENAME)
    assert os.path.exists(path)
    with open(path, encoding="utf-8") as f:
        payload = json.load(f)
    assert payload["endpoints"][0]["name"] == "k8s-prod"

    other = CloudRegistry()
    assert other.load(str(tmp_path)) is True
    assert other.get("k8s-prod").url == "https://k8s.example"


def test_load_missing_file_is_not_fatal(tmp_path):
    registry = CloudRegistry()
    assert registry.load(str(tmp_path)) is False
    assert registry.all() == []


def test_save_without_endpoints_removes_stale_file(tmp_path):
    """端点全删了，旧文件也不该留着继续生效。"""
    registry = CloudRegistry()
    registry.upsert(_endpoint(secret="dpapi:abc"))
    assert registry.save(str(tmp_path)) is True
    path = os.path.join(str(tmp_path), FILENAME)
    assert os.path.exists(path)
    registry.remove("k8s-prod")
    assert registry.save(str(tmp_path)) is True
    assert not os.path.exists(path)


def test_protect_secret_roundtrip():
    token, downgrade = protect_secret("s3cret-token")
    assert token
    assert unprotect(token) == "s3cret-token"
    # 降级时也必须如实说明（明文存储要让人知道）
    assert downgrade == "" or token.startswith("plain:")


def test_public_dict_hides_secret():
    public = _endpoint(secret="dpapi:abc").public_dict()
    assert "secret" not in public
    assert public["has_secret"] is True


def test_controller_state_file_has_no_cloud_secret(tmp_path):
    """云侧凭据不能混进控制器状态文件。"""
    from netwright.sdn.store import ControllerStore
    from netwright.lib.inventory import Inventory

    store = ControllerStore(Inventory())
    store.cloud.upsert(_endpoint(secret="dpapi:abc"))
    assert store.save(str(tmp_path)) is True

    with open(os.path.join(str(tmp_path), "netwright_controller.json"),
              encoding="utf-8") as f:
        raw = f.read()
    assert "dpapi:abc" not in raw
    assert "cloud" not in raw
