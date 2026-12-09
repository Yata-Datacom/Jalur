"""cloud.py — 云侧适配器包（M3 云网融合）。

对外只暴露三样东西：

  * CloudEndpoint / CloudRegistry：端点配置与持久化
  * build_adapter：按类型造只读适配器
  * compare_overlaps：租户网段 × 云侧网段的重叠比对

只读是第一原则：这里没有写云侧的入口，也没有从云侧下发配置的入口。
"""
from .base import CloudAdapter, CloudError, CloudNetwork, HttpResponse, HttpTransport
from .compare import compare_overlaps
from .registry import (CloudEndpoint, CloudRegistry, KINDS, build_adapter,
                       protect_secret)

__all__ = ["CloudAdapter", "CloudError", "CloudNetwork", "HttpResponse",
           "HttpTransport", "CloudEndpoint", "CloudRegistry", "KINDS",
           "build_adapter", "protect_secret", "compare_overlaps"]
