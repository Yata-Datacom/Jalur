#!/usr/bin/env python3
"""
测试 Web API 与服务层的集成。
"""
import sys
from pathlib import Path

# 添加 src 到路径
SRC_PATH = Path(__file__).parent / "src"
sys.path.insert(0, str(SRC_PATH))

from jalur_web.services.jalur_service import JalurService


def test_service():
    """测试服务层功能。"""
    print("=" * 60)
    print("测试 JalurService")
    print("=" * 60)
    print()
    
    # 清理测试数据
    import shutil
    import os
    if os.path.exists("./test_data"):
        shutil.rmtree("./test_data")
    
    # 初始化服务
    print("1. 初始化服务...")
    service = JalurService.get_instance()
    service.initialize(data_dir="./test_data")
    print("   ✓ 服务初始化成功")
    print()
    
    # 测试设备管理
    print("2. 测试设备管理...")
    
    # 添加设备
    device_data = {
        "host": "192.168.1.1",
        "vendor": "huawei",
        "hostname": "test-switch-01",
        "role": "leaf"
    }
    device = service.add_device(device_data)
    print(f"   ✓ 添加设备：{device['host']}")
    
    # 获取设备列表
    devices = service.list_devices()
    print(f"   ✓ 设备列表：{len(devices)} 台设备")
    
    # 获取单个设备
    device = service.get_device("192.168.1.1")
    print(f"   ✓ 获取设备详情：{device['hostname']}")
    
    # 设备统计
    stats = service.get_device_stats()
    print(f"   ✓ 设备统计：总数 {stats['total']}，在线 {stats['online']}")
    print()
    
    # 测试拓扑
    print("3. 测试拓扑...")
    topology = service.get_topology()
    print(f"   ✓ 拓扑节点数：{len(topology['nodes'])}")
    print(f"   ✓ 拓扑链路数：{len(topology['edges'])}")
    
    topo_stats = service.get_topology_stats()
    print(f"   ✓ 拓扑统计：{topo_stats}")
    print()
    
    # 测试意图
    print("4. 测试意图...")
    intents = service.list_intents()
    print(f"   ✓ 可用意图数：{len(intents)}")
    
    if intents:
        # 使用已知的有效意图
        intent_key = "vlan_deploy"
        print(f"   ✓ 测试意图：{intent_key}")
        
        # 预演意图
        plan_result = service.plan_intent(intent_key, {"vlans": "10"})
        print(f"   ✓ 预演结果：{len(plan_result.get('plan', []))} 个设备")
    print()
    
    print("=" * 60)
    print("所有测试通过！")
    print("=" * 60)


if __name__ == "__main__":
    try:
        test_service()
    except Exception as e:
        print(f"\n✗ 测试失败：{e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)