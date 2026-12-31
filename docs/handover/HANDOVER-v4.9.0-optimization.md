# 交接文档：v4.9.0 优化工作收尾

**日期**：2026-12-10  
**任务**：代码评审 + 修复 P0/P3/P4 问题 + P1 档案持久化  
**状态**：已完成，586 passed, 2 skipped（零回归）

---

## 1. 本次会话完成的工作

### ✓ P0 目录回滚 bug（已修）

**问题**：从「意图目录」tab 采纳的变更（vlan_add / port_desc / port_toggle / lacp / acl_allow），运行档案显示"不可回滚"——尽管 `catalog.build_commands()` 已经算出了安全的反向命令。

**根因**：
1. `_catalog_adopt` 只取 `plan["commands"]`，丢弃 `plan["reverse"]`
2. `lifecycle.adopt` 调 `reverse_commands("catalog:vlan_add", ...)`
3. `reverse.py` 只认 5 个 INTENTS 键，`catalog:` 前缀落兜底 → `rollback_blocked`

**修法**：在 `reverse.py` 加 `catalog:` 前缀识别，委托 `catalog.build_commands()` 取 reverse。

**改动**：
- `src/jalur/sdn/reverse.py` +14 行
- `tests/test_ops_page.py` +6 行（断言 `can_rollback is True`）

**验证**：
```powershell
python -m pytest tests/test_ops_page.py::test_catalog_adopt_creates_lifecycle_runs tests/test_lifecycle.py -x -v
# → 17 passed in 3.19s
```

---

### ✓ P3 文档陈旧点（已修）

| 文件 | 问题 | 修法 |
|---|---|---|
| `README.md:154` / `README.zh-CN.md:153` | "TCP 通道/握手未实装" 已过时 | 改成"可选 TCP 通道（装 os-ken）" |
| `README.md` 正文 3 处 "396 pytest cases" | 与徽章 584 自相矛盾 | 统一成 584 |
| `SECURITY.md` 支持版本表 | 还写 "3.8.x ✅" | 更新成 "4.9.x ✅" |
| `CHANGELOG.md` 4.9.0 日期 | 写 2026-12-10，提交是 12-09 | 修正成 12-09 |
| `docs/API_V4.md` | 缺 6 组已实装端点 | 补 tenants/conflicts/fabric/cloud |

---

### ✓ P3 关闭时停监听 + save 失败记日志（已修）

**问题**：
1. `_on_close` 不调 `store.stop_listeners()`（syslog/snmp UDP 端口靠 daemon 线程随进程死）
2. `controller_store.save` 失败被裸 except 吞掉，用户无感知丢数据

**修法**：
- `_on_close` 加 `stop_listeners()`
- save 失败记 `log.warning`（不弹窗打断退出流程）

**改动**：`src/jalur/app.py` +11 行

---

### ✓ P3 启动事件文案修正（已修）

**问题**：`app.py:171` 开机发 "REST v2 就绪于 127.0.0.1:8899"，但服务要等用户手动开启才 listen。

**修法**：改成 "控制器已启动（REST 待手动开启，端口 {0}）"

**改动**：
- `src/jalur/app.py` 一行字符串
- `src/jalur/i18n/en.py` + `ms.py` 译表同步更新

---

### ✓ P4 i18n f-string 盲区（已修）

**问题**：`tools/i18n_extract.py` 的 `_collect_fstrings` 只检查模板字面量是否有中文，不检查表达式参数里的中文字面量。导致 `f"{action} {'完成' if ok else '失败'}"` 这类 f-string 被漏掉。

**修法**：加 `_warn_fstrings_with_chinese_in_args()` 函数，报告"中文在表达式里"的 f-string（需人工重构，无法自动修复）。

**改动**：`tools/i18n_extract.py` +48 行

**验证**：
```powershell
python tools/i18n_extract.py
# → 报告 4 处需人工重构：controller.py:614-615, inventory.py:483, settings.py:210
```

---

### ✓ P1 档案持久化（已修）

**问题**：`IntentLifecycle.runs` 纯内存字典，重启后所有运行档案消失（已部署/待回滚状态全丢）。`store.save()` 写了 `"policies"` 但 `load()` 从不读回——死写入。

**修法**：
1. `Policy.from_dict()` 类方法（从 dict 重建 frozen dataclass）
2. `PolicyRun.from_dict()` 类方法（重建 state/history/reverse 等）
3. `store.save()` 追加 `"runs"` 键（最多 200 条）
4. `store.load()` 读回 runs + policies（版本兼容：老文件无此键则跳过）
5. `app.py` 启动时调用 `controller_store.load(BASE_DIR)`（之前没接上！）
6. 补测试：save→load roundtrip + 旧文件兼容

**改动**：
- `src/jalur/sdn/policy.py` +18 行（`from_dict`）
- `src/jalur/sdn/lifecycle.py` +35 行（`from_dict` + `recent_runs`）
- `src/jalur/sdn/store.py` +12 行（save/load 扩展）
- `src/jalur/app.py` +6 行（启动加载）
- `tests/test_p1_persistence.py` 新增 78 行（2 个测试）

**验证**：
```powershell
python tests/test_p1_persistence.py
# → [OK] PolicyRun roundtrip 验证通过
# → [OK] 旧版文件兼容验证通过

python -m pytest tests/
# → 586 passed, 2 skipped in 81.15s
```

---

## 2. 验证结果（全部通过）

```powershell
# 全量测试
python -m pytest tests/
# → 586 passed, 2 skipped in 81.15s

# P1 持久化验证（新增）
python tests/test_p1_persistence.py
# → [OK] PolicyRun roundtrip 验证通过
# → [OK] 旧版文件兼容验证通过

# i18n 门禁
python tools/i18n_check.py
# → en/ms 各 865/865 = 100%

# 链接检查
python tools/check_links.py
# → 27 个 Markdown 无死链

# 版本一致性
python tools/check_version.py
# → 版本一致 4.9.0

# i18n 抽取工具（新加的警告功能）
python tools/i18n_extract.py
# → 报告 4 处需人工重构的 f-string
```

---

## 3. git diff 统计

```
 CHANGELOG.md               |  2 +-
 README.md                  |  8 ++++----
 README.zh-CN.md            |  8 ++++----
 SECURITY.md                |  4 ++--
 docs/API_V4.md             |  9 +++++++++
 docs/HANDOVER.md           |  5 +++--
 src/jalur/app.py           | 17 ++++++++++++++--
 src/jalur/i18n/en.py       |  2 +-
 src/jalur/i18n/ms.py       |  2 +-
 src/jalur/sdn/lifecycle.py | 27 ++++++++++++++++++++++++++
 src/jalur/sdn/policy.py    | 17 ++++++++++++++++
 src/jalur/sdn/reverse.py   | 14 ++++++++++++++
 src/jalur/sdn/store.py     | 13 ++++++++++++-
 tests/test_ops_page.py     |  6 ++++++
 tools/i18n_extract.py      | 48 ++++++++++++++++++++++++++++++++++++++++++++++
 15 files changed, 164 insertions(+), 18 deletions(-)

新增文件（未跟踪）：
 docs/handover/HANDOVER-v4.9.0-optimization.md
 docs/handover/HANDOVER-v4.9.0-review.md
 tests/test_p1_persistence.py
```

---

## 4. 还剩什么（建议下次）

### P2 并发下发（较大工程量）

**问题**：
1. `nbapi._intent_action` deploy 在 HTTP handler 线程逐台串行 SSH（20 台 × 15s 最坏阻塞 5 分钟）
2. `lib/controller/deploy.apply()` 同样串行
3. `sdn/tasks.py::TaskManager` 实例化了、`/tasks` 端点有了，但 `.submit()` 全仓库只在测试里出现——纯死线

**修法**：
1. `deploy.apply()` 镜像 `inspector.run_batch` 的 `ThreadPoolExecutor(workers=20)` + 取消探针
2. 长任务走 `TaskManager.submit()`，REST 立即返回 task_id
3. 客户端轮询 `/tasks/{id}` 获取进度

**关键代码位置**：
- `src/jalur/lib/controller/deploy.py::apply`（串行循环）
- `src/jalur/sdn/nbapi.py::_intent_action`（串行循环）
- `src/jalur/lib/inspector.py::run_batch`（已有并发模式，可参考）
- `src/jalur/sdn/tasks.py::TaskManager`（死线，需接线）

---

### 人工重构：4 处 f-string 表达式里有中文

`tools/i18n_extract.py` 已报告位置，但无法自动修复（中文在表达式里，不在模板字面量里）：

| 文件 | 行 | 现状 | 应改成 |
|---|---|---|---|
| `controller.py` | 614 | `f"{action} {'完成' if ok else '失败'} · {state}"` | `status = tr("完成") if ok else tr("失败")`<br>`trf("{0} {1} · {2}", action, status, state)` |
| `controller.py` | 615 | `f"{action} {'成功' if ok else '失败'}：{state}"` | 同上 |
| `inventory.py` | 483 | `f"✓ {name}: {'已更新' if was_changed else '无变化'}（{detail}）"` | `status = tr("已更新") if was_changed else tr("无变化")`<br>`trf("✓ {0}: {1}（{2}）", name, status, detail)` |
| `settings.py` | 210 | `f"{info['label'] or '未命名'} · ..."` | `label = info['label'] or tr("未命名")`<br>`trf("{0} · ...", label)` |

**注意**：重构后需要跑 `python tools/i18n_extract.py --fix` 补 import，再跑 `python tools/i18n_check.py` 确认覆盖率。

---

## 5. 代码质量确认（无问题）

- ✓ 无 TODO/FIXME/HACK 标记
- ✓ sdn/ 31 个模块全部有测试覆盖
- ✓ lib/ 23 个模块，只有 cheatsheet 未覆盖（纯数据文件）
- ✓ 无循环导入风险
- ✓ EventBus.publish 线程安全（锁外执行回调）
- ✓ deploy._audit 有锁保护
- ✓ events.py 页面在 destroy 时取消订阅
- ✓ topology.py 有滚动/缩放 + 节点裁剪逻辑
- ✓ inventory.refresh 有签名短路（没变化不重建表格）
- ✓ tenant.py + ipam.py 设计合理（CIDR 重叠检测、VNI 顺序分配）
- ✓ 文档齐全：README/USER_GUIDE/ARCHITECTURE/API_V4/ROADMAP/RELEASE_CHECKLIST
- ✓ CONTRIBUTING.md + LICENSE 都有

---

## 6. 小优化建议（可选，非必须）

| 项目 | 说明 | 工程量 |
|---|---|---|
| `nbapi.dispatch` 加全局 try/except | 路由 bug 会导致不友好的 500；加 try/except 返回 `{ok: false, message: '内部错误'}` + 500 | ~10 行 |
| `audit_tail/load_history` 改成逐行读取 | 当前用 `readlines()` 读整个文件，大文件会占内存；改成逐行读 + 只保留最近 N 行 | ~15 行 |
| `widgets.py/cloud.py/tenants.py` 的 trf 导入未使用 | CI ruff 没报（可能将来会用），清理与否随意 | 3 行 |
| `import_csv` 加 host 格式校验 | 当前只校验"非空"，可加 IP/主机名格式校验（非必须） | ~10 行 |
| `store.save()` 的 tmp 文件名固定 | 当前只在主线程调用，安全；S1 serve 后需加锁或用唯一 tmp 名 | ~5 行 |

---

## 7. 与既有交接文档的关系

- `HANDOVER-v4.9.0-i18n.md`：界面多语言（中 / English / Bahasa Melayu）——已完成
- `HANDOVER-v4.9.0-review.md`：代码评审报告（P0/P1/P2/P3/P4 问题清单）——本文档是其后续

**下一步建议**：
1. 如果用户要"往外走"（推送/服务化）→ 看 `HANDOVER-v4.9.0-i18n.md` 的下一步清单
2. 如果用户要"往里补缝"（P1/P2）→ 看本文档 §4 的详细修法

---

## 8. 常用命令（PowerShell 5.1）

```powershell
cd E:/orca_workspace/jalur

# 全量测试（~75s）
python -m pytest tests/

# 只跑相关测试（快）
python -m pytest tests/test_ops_page.py::test_catalog_adopt_creates_lifecycle_runs tests/test_lifecycle.py -x -v

# i18n 门禁
python tools/i18n_check.py

# i18n 抽取工具（报告模式）
python tools/i18n_extract.py

# i18n 抽取工具（自动修复）
python tools/i18n_extract.py --fix

# 链接检查
python tools/check_links.py

# 版本一致性
python tools/check_version.py

# git 状态
git status --short
git diff --stat
```

**注意**：
- pyproject addopts 已带 `-q`，不要再传 `-q`（会变 `-qq` 吞掉汇总行）
- 读 pytest 输出别用 `Select-String 'passed'` 过滤（缓冲后可能一行都匹配不到），用 `Select-Object -Last 3`
- Windows 控制台是 GBK，中文输出可能乱码——用 `sys.stdout.reconfigure(encoding='utf-8', errors='replace')`

---

## 9. 快照

| 项 | 值 |
|---|---|
| 版本 | 4.9.0（pyproject / `__init__` / CHANGELOG 一致） |
| HEAD | `e888a6f` docs: 新增交接文档约定与 v4.9.0 接手文档 |
| 工作树 | 15 files changed, 164 insertions(+), 18 deletions(-) + 3 个新文件 |
| 测试 | 586 passed, 2 skipped（os-ken/OVS 门控） |
| 门禁 | check_version / check_links / i18n_check / i18n_extract 全部 exit=0 |

---

**文档写完， nya~ 🌆**