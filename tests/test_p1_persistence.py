"""P1 验证：PolicyRun 持久化 roundtrip（save → load → 状态一致）+ id 计数器推进。"""
import json
import tempfile
from pathlib import Path

from jalur.sdn.store import ControllerStore
from jalur.sdn.policy import Policy, next_policy_id
from jalur.sdn.lifecycle import PolicyRun


def _make_run(run_id: str = "pol-test-001") -> PolicyRun:
    policy = Policy(
        id=run_id,
        intent_key="vlan_deploy",
        intent_title="VLAN 部署",
        params={"vlans": "100,200"},
        device="SW1",
        host="192.168.1.1",
        vendor="huawei",
        commands=("vlan batch 100 200",),
        risk="low",
    )
    run = PolicyRun(policy=policy, state="deployed")
    run.history = [("compiled", 1000.0, "生成命令"), ("deployed", 2000.0, "下发完成")]
    run.reverse = ["undo vlan batch 100 200"]
    run.reverse_reason = ""
    return run


def test_policy_run_roundtrip():
    """save 后 load，PolicyRun 的 state/history/reverse 应完整恢复。"""
    with tempfile.TemporaryDirectory() as tmp:
        store = ControllerStore(inventory=None)
        run = _make_run()
        store.lifecycle.runs[run.id] = run

        assert store.save(tmp) is True

        store2 = ControllerStore(inventory=None)
        assert store2.load(tmp) is True

        loaded_run = store2.lifecycle.get("pol-test-001")
        assert loaded_run is not None, "run 未恢复"
        assert loaded_run.state == "deployed", f"state 不对: {loaded_run.state}"
        assert len(loaded_run.history) == 2, f"history 丢失: {loaded_run.history}"
        assert loaded_run.reverse == ["undo vlan batch 100 200"], f"reverse 丢失: {loaded_run.reverse}"
        assert loaded_run.policy.id == "pol-test-001"
        assert loaded_run.policy.commands == ("vlan batch 100 200",)


def test_old_file_without_runs():
    """旧版文件（无 runs 键）load 不应报错，runs 保持空。"""
    with tempfile.TemporaryDirectory() as tmp:
        old_payload = {
            "version": 2,
            "saved_at": 1000.0,
            "topology": {},
            "tenants": {},
            "policies": [],
        }
        path = Path(tmp) / "jalur_controller.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(old_payload, f)

        store = ControllerStore(inventory=None)
        assert store.load(tmp) is True
        assert len(store.lifecycle.runs) == 0, "旧文件不应产生 runs"


def test_restore_advances_id_counter():
    """恢复档案后新生成的 id 不得与已占用的撞车（M4 回归）。"""
    with tempfile.TemporaryDirectory() as tmp:
        # 手工构造带 pol-0007 档案的持久化文件
        payload = {
            "version": 2,
            "saved_at": 1.0,
            "topology": {},
            "tenants": {},
            "policies": [],
            "runs": [_make_run("pol-0007").to_dict()],
        }
        path = Path(tmp) / "jalur_controller.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)

        store = ControllerStore(inventory=None)
        assert store.load(tmp) is True
        assert "pol-0007" in store.lifecycle.runs

        # 下一次生成的 id 必须跳过已占用的 pol-0007
        new_id = next_policy_id()
        assert new_id != "pol-0007", f"id 撞车：{new_id}"
        assert int(new_id.split("-")[1]) > 7, f"计数器未推进：{new_id}"
