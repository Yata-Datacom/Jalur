"""compare.py — 租户地址池 × 云侧网段的重叠比对（M3 的核心动作）。

纯函数、只读：给一堆租户和一堆云侧网段，输出"谁和谁撞了"。
不写任何状态，也不碰设备。

为什么这件事值钱：云网融合最容易出的事，是云侧 VPC 子网和网侧租户
地址段悄悄重叠——配置都对，路由却黑洞。只有把两边的地址摆在一起比，
才看得见。
"""
from __future__ import annotations

from ..ipam import is_valid_cidr, overlaps


def _cloud_cidrs(cloud_networks) -> tuple:
    """挑出能参与比对（有合法 CIDR）的云侧对象。"""
    out = []
    skipped = 0
    for cloud in cloud_networks:
        cidr = str(getattr(cloud, "cidr", "") or "").strip()
        if not cidr:
            continue
        if not is_valid_cidr(cidr):
            skipped += 1
            continue
        out.append((cloud, cidr))
    return out, skipped


def compare_overlaps(tenants, cloud_networks) -> dict:
    """比对租户网段与云侧网段。

    :param tenants: 租户集合（任何带 name / pools 属性的对象都行）
    :param cloud_networks: CloudNetwork 列表
    :return: 含 rows / overlaps / comparisons / clean_tenants 等字段的字典
    """
    clouds, skipped_invalid = _cloud_cidrs(cloud_networks)
    rows = []
    comparisons = 0
    tenant_names = []
    hit_tenants = set()

    for tenant in tenants:
        name = str(getattr(tenant, "name", "") or "")
        tenant_names.append(name)
        pools = [str(p) for p in (getattr(tenant, "pools", ()) or ())]
        for cloud, cidr in clouds:
            for pool in pools:
                if not is_valid_cidr(pool):
                    skipped_invalid += 1
                    continue
                comparisons += 1
                if overlaps(pool, cidr):
                    hit_tenants.add(name)
                    rows.append({
                        "tenant": name,
                        "tenant_cidr": pool,
                        "cloud": str(getattr(cloud, "name", "") or ""),
                        "cloud_cidr": cidr,
                        "kind": str(getattr(cloud, "kind", "") or ""),
                        "source": str(getattr(cloud, "source", "") or ""),
                        "detail": str(getattr(cloud, "detail", "") or ""),
                    })

    return {
        "rows": rows,
        "overlaps": len(rows),
        "comparisons": comparisons,
        "tenants": len(tenant_names),
        "cloud_networks": len(list(cloud_networks)),
        "cloud_with_cidr": len(clouds),
        "skipped_invalid": skipped_invalid,
        "clean_tenants": [n for n in tenant_names if n not in hit_tenants],
    }
