# 交接文档：v4.9.0 代码评审（只读，未修改任何文件）

**日期**：2026-12-10  
**任务**：对 Jalur v4.9.0 做全面代码评审，给出优化建议  
**结论**：项目整体健康（584 passed / 2 skipped），但发现 1 个功能 bug + 若干持久化/并发缺口 + 文档陈旧点

---

## 1. 快照

| 项 | 值 |
|---|---|
| 版本 | 4.9.0（pyproject / `__init__` / CHANGELOG 一致） |
| HEAD | `e888a6f` docs: 新增交接文档约定与 v4.9.0 接手文档 |
| 工作树 | clean（评审全程未修改任何文件） |
| 测试 | `python -m pytest tests/` → **584 passed, 2 skipped** in 85.43s |
| 跳过项 | 均为 `tests/test_openflow_transport.py`（os-ken 未装 / 无 OVS 于 127.0.0.1:6653） |
| 门禁 | check_version / check_links / check_readme / i18n_check / i18n_extract 全部 exit=0 |
| ruff | 本地未装（`No module named ruff`），依赖 CI |

---

## 2. 发现的问题（按优先级）

### P0 — 目录意图的回滚命令被丢弃（真 bug）

**现象**：从「意图目录」tab 采纳的变更（vlan_add / port_desc / port_toggle / lacp / acl_allow），
运行档案一律显示 `rollback_blocked`，尽管 `catalog.build_commands()` 已经算出了安全的反向命令。

**根因链**（每一环都实读确认）：

1. `sdn/catalog.py::build_commands()` 返回 `{"commands": [...], "reverse": [...], "risk": ...}`
   —— reverse **已生成**（如 `undo vlan 321`）；
2. `pages/controller.py::_catalog_adopt`（~324 行）构造 Policy 时只取 `plan["commands"]`，
   **`plan["reverse"]` 被丢弃**；
3. `sdn/lifecycle.py::adopt()` 调 `reverse_commands(policy.intent_key, ...)`，
   key 是 `"catalog:vlan_add"`；
4. `sdn/reverse.py::reverse_commands()` 只认 5 个 INTENTS 键（vlan_deploy / port_role /
   static_route / bgp_neighbor / mgmt_baseline），`catalog:` 前缀落到末尾兜底：
   `return [], f"意图 {intent_key} 未登记回滚策略"` → `rollback_blocked`。

**测试缺口**：`tests/test_ops_page.py:132-146` 只断言 `intent_key == "catalog:vlan_add"`，
从不检查 `can_rollback` / `reverse`——所以这个缝一直没被 CI 抓到。

**建议修法**（二选一，都很小）：
- A. `_catalog_adopt` 把 `plan["reverse"]` 传给 Policy（给 Policy 加 reverse 字段），
  `lifecycle.adopt` 优先用 policy 自带的 reverse；
- B. `reverse.py` 识别 `catalog:` 前缀，委托 `catalog.build_commands()` 取 reverse。
- 补测试：断言 catalog 采纳后 `run.can_rollback is True` 且 reverse 非空。

### P1 — 运行档案（PolicyRun）不持久化 + policies 只写不读

- `sdn/lifecycle.py::IntentLifecycle.runs` 是纯内存 dict；`PolicyRun.to_dict()` 存在但
  **从未被序列化**——重启后所有运行档案（含已部署、待回滚状态）全部丢失；
- `sdn/store.py::save()` 写入 `"policies": [p.to_dict() ...]`，但 `load()` **从不读回**
  （实读 load 函数体确认：只恢复 topology / tenants / cloud）——死写入；
- `Policy` 类没有 `from_dict()`。

**影响**：用户下午部署、晚上重启，回滚入口就没了。对"意图→预演→下发→校验→回滚"主链路是最伤的一处。

**建议修法**：save/load 补 runs（和 policies）的序列化；用现成 to_dict + 迁移机制
（`lib/migrations.py` 只迁 settings，controller store 需要自己的版本分支——save 已写
`"version": 2` 但 load 不检查）。

### P2 — REST 下发串行 + TaskManager 死线

- `sdn/nbapi.py::_intent_action` deploy 在 **HTTP handler 线程里逐台串行 SSH**
  （`for run_id in run_ids:` → `lifecycle.deploy(run)`），20 台 × 15s 超时最坏阻塞 5 分钟；
- `lib/controller/deploy.py::apply()` 同样串行（`for entry in plan["plan"]:`）；
- `sdn/tasks.py::TaskManager` 在 store 实例化、`/tasks` 端点只读存在，但 `.submit()`
  **全仓库只在测试里出现**——纯死线；`sdn/schedule.py::IntervalJob` 同样只有测试引用；
- 对照：`lib/inspector.py::run_batch` 早有 `ThreadPoolExecutor(workers=20)` + 取消探针的成熟写法。

**建议修法**：apply/deploy 镜像 inspector 并发模式；长任务走 TaskManager.submit，
REST 立即返回 task_id。这也是 S1 `jalur serve` 的前置。

### P3 — 文档陈旧点（纯文本，低风险）

| 位置 | 问题 | 实据 |
|---|---|---|
| `README.md:154` / `README.zh-CN.md:153` | "TCP 通道/握手未实装" 已过时 | `sdn/southbound/openflow_transport.py` 已实现 HELLO 握手 + flow_mod + barrier（os-ken 闸门）；ARCHITECTURE.md:138 写法正确 |
| README 正文 3 处 "396 pytest cases" | 与徽章 584 自相矛盾 | `--collect-only` 实跑 = 586 collected（584 passed + 2 skipped） |
| `docs/API_V4.md` | 缺 6 组已实装端点 | nbapi 30 条路由 vs 文档 24 条；缺 /tenants、/tenants/plan、/conflicts、/fabric*、/cloud/endpoints、/cloud/pull、/cloud/remove |
| `SECURITY.md` | 支持版本表还写 "3.8.x ✅" | 项目已 4.9.0 |
| `CHANGELOG.md` | 4.9.0 日期写 2026-12-10，提交是 12-09 | git log 确认（小问题） |

### P4 — i18n 工具盲区：f-string 不被扫描

`tools/i18n_extract.py` 的 `visit_JoinedStr` 只标记跳过、`tools/i18n_keys.py` 无
JoinedStr 处理——**两个门禁工具都看不见 f-string 里的中文**。pages 里实存 6 处未包 tr()：

- `controller.py:614-615`（toast + 状态栏）、`ops.py:244`、`settings.py:210`（"未命名"）、
  `inventory.py:483`（报告行）、`inspection.py:258`（文件名，可接受）

CI 全绿也抓不到。S2 Web 复用译表前应补上 JoinedStr → trf() 的抽取逻辑。

### P5 — 小问题清单

- `app.py:171` 启动即发 "REST v2 就绪于 127.0.0.1:8899"，但服务要等控制器页手动开启才 listen——文案与事实不符；
- `_on_close` 不调 `store.stop_listeners()`（syslog/snmp UDP 端口靠 daemon 线程随进程死）；
- `_on_close` 的 `controller_store.save` 失败被裸 except 吞掉，用户无感知丢数据；
- 审计/历史 JSONL 只增不减 + `readlines()` 整文件读（事件页每 10s 全量读一次）；
- v2 `/intentions/deploy` 无 confirm 门（v1 `/api/apply` 强制 `"confirm": true`）——安全语义不对称；
- 两套意图系统并存：`lib/controller/intents.py`（7 键，走 reverse.py）vs `sdn/catalog.py`（5 键，reverse 被丢）——P0 的架构根因，中期应收敛；
- 重复代码：snmp/syslog 监听器 ~16 个 8 行块、cloud/registry vs store 6 块、pages/cloud vs tenants 4 块。

---

## 3. 做得好的地方（保持）

- 事件总线 deque(maxlen=500) 有界；备份 DEFAULT_KEEP=30 有轮转；
- 页面刷新有签名短路（inventory/events 没变化不重建表格）；
- toast 全部经 post_ui 回主线程，无跨线程 Tk 调用；
- export_csv 默认不含密码；demo 数据用 RFC 5737 文档网段；
- 明文凭据降级有 UI 警告（inventory._warn_plaintext）；
- CI 门禁齐全（双平台 × 双 Python + ruff + i18n 双门禁 + 版本一致性）。

---

## 4. 与既有交接文档的关系

`HANDOVER-v4.9.0-i18n.md` 的下一步清单（push、母语审校、截图、服务端 i18n 决策、
M4 真机验证、S1 serve、本地 ruff）方向合理，与本评审**互补不冲突**：
它管"往外走"，本评审管"往里补缝"。若只挑一件事先做，建议 **P0 目录回滚**——
用户看得见摸得着的功能缺陷，改动最小、测试最好补。

---

## 5. 验证命令（可复现）

```powershell
cd E:/orca_workspace/jalur
python -m pytest tests/                      # 584 passed, 2 skipped (~85s)
python tools/check_version.py               # exit 0
python tools/check_links.py                 # exit 0（26 个 md 无死链）
python tools/i18n_check.py                  # exit 0（en/ms 各 865 键 100%）
python tools/i18n_extract.py                # exit 0（但 f-string 盲区，见 P4）
git status --short                          # clean
```

注意：pyproject addopts 已带 `-q`，不要再传 `-q`（会变 `-qq` 吞掉汇总行）。