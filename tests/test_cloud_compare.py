"""test_cloud_compare.py — 租户地址池 × 云侧网段的重叠比对。

这条比对是 M3 的核心价值：云侧子网和网侧租户地址悄悄重叠，
配置全对、路由却黑洞。只有把两边地址摆在一起比才看得见。

守住：
  * 重叠要报出来，不重叠不能误报；
  * 非法网段不算重叠（只跳过，不当结论）；
  * 比对是纯函数——不改任何状态。
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from netwright.sdn.cloud import CloudNetwork, compare_overlaps  # noqa: E402
from netwright.sdn.tenant import Tenant  # noqa: E402


def _tenant(name, pools):
    return Tenant(name=name, pools=tuple(pools))


def _cloud(name, cidr, kind="subnet"):
    return CloudNetwork(name=name, cidr=cidr, kind=kind)


def test_overlap_is_reported():
    result = compare_overlaps([_tenant("acme", ["10.10.0.0/24"])],
                              [_cloud("vpc/sub", "10.10.0.5/32")])
    assert result["overlaps"] == 1
    row = result["rows"][0]
    assert row["tenant"] == "acme"
    assert row["tenant_cidr"] == "10.10.0.0/24"
    assert row["cloud"] == "vpc/sub"
    assert row["cloud_cidr"] == "10.10.0.5/32"
    assert result["clean_tenants"] == []


def test_no_overlap_is_silent():
    result = compare_overlaps([_tenant("acme", ["10.10.0.0/24"])],
                              [_cloud("vpc/sub", "10.20.0.0/24")])
    assert result["overlaps"] == 0
    assert result["rows"] == []
    assert result["clean_tenants"] == ["acme"]


def test_contained_network_counts():
    """云侧 10.10.0.0/16 包含租户 10.10.5.0/24 —— 也是重叠。"""
    result = compare_overlaps([_tenant("acme", ["10.10.5.0/24"])],
                              [_cloud("vpc/sub", "10.10.0.0/16")])
    assert result["overlaps"] == 1


def test_cloud_object_without_cidr_is_ignored():
    result = compare_overlaps([_tenant("acme", ["10.10.0.0/24"])],
                              [CloudNetwork(name="ns/prod", kind="namespace")])
    assert result["overlaps"] == 0
    assert result["cloud_with_cidr"] == 0


def test_invalid_cidr_is_skipped_not_counted():
    result = compare_overlaps([_tenant("acme", ["10.10.0.0/24"])],
                              [_cloud("bad", "not-a-cidr")])
    assert result["overlaps"] == 0
    assert result["skipped_invalid"] == 1


def test_tenant_without_pools_has_no_row():
    result = compare_overlaps([_tenant("acme", [])],
                              [_cloud("vpc/sub", "10.10.0.0/24")])
    assert result["overlaps"] == 0
    assert result["comparisons"] == 0


def test_multiple_tenants_each_counted():
    result = compare_overlaps(
        [_tenant("a", ["10.10.0.0/24"]), _tenant("b", ["10.10.0.0/24"])],
        [_cloud("vpc/sub", "10.10.0.0/24")])
    assert result["overlaps"] == 2
    assert result["clean_tenants"] == []


def test_compare_does_not_mutate_inputs():
    tenant = _tenant("acme", ["10.10.0.0/24"])
    cloud = _cloud("vpc/sub", "10.10.0.0/24")
    before_tenant = tenant.to_dict()
    before_cloud = cloud.to_dict()
    compare_overlaps([tenant], [cloud])
    assert tenant.to_dict() == before_tenant
    assert cloud.to_dict() == before_cloud
