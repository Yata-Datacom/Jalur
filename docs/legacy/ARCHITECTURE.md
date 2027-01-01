# 架构与取舍（Jalur 控制器内核）

> 这份文档回答两个问题：**我们借鉴了谁**、**我们刻意不做什么**。
> 目标不是"再造一个 OpenDaylight"，而是把控制器里真正有用的那几层，
> 做成一个单机、可读、能跑在工程师笔记本上的工具。

---

> 方向判断、四条边界（不引数据库 / 不做集群 / 核心零依赖 / 不绑云厂商）与 M1-M4 里程碑：
> **[docs/ROADMAP_CLOUD_SDN.md](../ROADMAP_CLOUD_SDN.md)**

---

## 1. 借鉴矩阵

| 来源 | 借了什么 | 没借 / 改造了什么 |
|---|---|---|
| **OpenDaylight** | 意图 → 策略的分层；南向插件化（我们做 `SouthboundAdapter` 注册表）；北向 REST 语义化 | 不引入 OSGi/Java 运行时；不做集群与 MD-SAL 数据树 |
| **ONOS** | 意图**状态机**（我们：compiled → planned → approved → deploying → deployed → verified → rolled_back）；"意图可撤销"的思路 | 不做分布式一致性；不做 intent 编译器多级（我们只有一层） |
| **OpenStack Neutron** | 资源模型带 **revision / 状态** 的意识；`dry-run` 先于 `apply` 的操作习惯 | 不做配额与计费（多租户隔离域模型见 `sdn/tenant.py`） |
| **NetBox** | **设备清单即唯一事实来源（SoT）**；台账链路入图 | 不做 IPAM/DCIM 全量建模 |
| **Cisco DNA Center** | **Assurance（保障）** 视角：巡检 + 事件 + 健康分，而不是只做配置下发 | 不接云端；健康分只用本地规则 |
| **Oxidized / RANCID** | 配置快照与差异（`sdn/backup.py`：去重 / diff / 剪枝 / zip 导出） | 不做 Git 式版本库 |
| **Ansible / NAPALM** | 多厂商命令映射 + 幂等下发 | 不引入 YAML playbook 体系 |

一句话：**ODL 的分层 + ONOS 的状态机 + NetBox 的 SoT + DNA 的 assurance**，
装进一个 Python 单文件程序里。

---

## 2. 分层

```
┌──────────────────────────── 北向 ────────────────────────────┐
│  Tkinter 页面（13 个工作区）      REST v1（兼容） + v2（带 token）│
└───────────────────────────────┬──────────────────────────────┘
                                │
┌───────────────────────────────▼──────────────────────────────┐
│ ControllerStore   状态唯一来源：图 / 策略 / 运行档案 / 事件     │
│ TenantRegistry    租户隔离域：地址池 + VRF + VNI + 冲突检测   │
│ FabricPlanner     fabric 编排：角色识别 + 跨设备计划 + 校验   │
│ EventBus          订阅 + 环形历史 + 严重度                     │
│ IntentLifecycle   编译→预演→下发→校验→回滚（状态机）           │
│ PolicyCompiler + reverse  意图→命令；命令→反向命令             │
└───────────────────────────────┬──────────────────────────────┘
                                │
┌───────────────────────────────▼──────────────────────────────┐
│ SouthboundAdapter 注册表                                     │
│   CLI(SSH/Telnet) ✅   RESTCONF ✅   NETCONF ✅(需 ncclient)   │
│   OpenFlow 1.3 ⚠️（flow_mod 编码已实装；真实下发需 os-ken）    │
└───────────────────────────────┬──────────────────────────────┘
                                │
┌───────────────────────────────▼──────────────────────────────┐
│ 事件源：syslog(UDP 5140) / SNMPv2c trap(UDP 1162)             │
│   → EventBus → 拓扑增量高亮 + 事件页 + REST /events           │
└──────────────────────────────────────────────────────────────┘
```

---

### 2.1 线程模型（红线：后台线程不碰 Tk）

后台线程（巡检、发现、下发、扫描…）只做两件事：**改数据**、**投递回调**。

```
worker 线程                        主线程
──────────                        ────────
改数据                            _drain_ui_queue() 定时取队列
app.post_ui(cb)  ── queue.put ──▶  执行 cb（碰 Tk 的唯一时机）
```

统一入口是 `app.post_ui(...)`（`app.py`）：worker 侧只做 `queue.put`，不碰任何 Tk 对象；
主线程侧由 `_drain_ui_queue` 取出来执行，窗口关闭后遇到 `TclError` 即停止。
页面层不再直接 `app.after(0, ...)`——那是跨线程调 Tk，既不是线程安全，也会在关窗瞬间抛异常。

### 2.2 视觉基线（色板分层与图标）

界面里的颜色分三层，各有硬约束（`tests/test_theme_palette.py` 守住）：

| 层 | 用途 | 约束 |
|---|---|---|
| 状态色 ok / warn / err / info | 结论：成功 / 降级 / 阻断 | 饱和度最高，**永远带文字标签** |
| 主色 accent（蓝 / 绿 / 紫 / 橙 / 青 / 靛） | 品牌：按钮 / 选中 / 焦点 | 只出现在交互元素上；不与状态色、厂商色撞脸 |
| 厂商色 `VENDOR_COLORS` | 分类：拓扑节点 / 图例 | 饱和度显著低于状态色，彼此按色相拉开 |

12 个厂商色塞不进 360° 色相圈，所以靠**饱和度与明度分层**，不靠色相硬分。

侧栏图标是 `icons.py` 里 Canvas 手绘的 14 个线性图标，不是 Unicode 字符——
字符字形随系统字体回退而变，跨机器不一致。

**皮肤（skin）= 外壳色 + 内容区底色 + 默认强调色**，打包成一套预设（`theme.SKINS`）：
换肤只换气质，状态色语义与厂商色板纹丝不动。

| 皮肤 | 气质 | 外壳 | 内容区 | 强调色（亮 / 暗） |
|---|---|---|---|---|
| 海雪高原 · 松石（默认） | 大海 / 雪山 / 高原 | 深青 | 雪白偏青 | `#0F766E` / `#2DD4BF` |
| 深海海域 · 蔚蓝 | 深海 | 藏蓝 | 冷雪 | `#2563EB` / `#5B8DEF` |
| 雪山暮色 · 靛紫 | 雪山暮色 | 靛紫 | 冷雪 | `#5B4BD6` / `#9B95F0` |
| 经典 · 藏青 | 4.3 之前的配色 | 藏青 | 冷灰 | `#2563EB` / `#5B8DEF` |

强调色可单独调（蓝 / 绿 / 紫 / 橙 / 青 / 靛），换皮肤时强调色跟到该皮肤默认色；
强色底上的文字颜色由 `theme.on_color()` 按底色算，不再写死白色。

---

## 3. 意图生命周期

```
compiled ──plan──▶ planned ──approve──▶ approved ──▶ deploying
                                                   │
                                      ┌────────────┴────────────┐
                                      ▼                         ▼
                                  deployed ──verify──▶ verified  failed
                                      │                         │
                                      ├──rollback──▶ rolled_back │
                                      └──无反向命令──▶ rollback_blocked
```

**两个刻意的设计**：

1. **预演不连设备**：`plan()` 只做静态检查（命令非空、风险、能否回滚）。
   为了"预演"去连生产设备，是把风险当仪式。
2. **回滚要诚实**：反向命令由 `reverse.py` 按意图生成；生成不了就返回
   `rollback_blocked` + 人工处置建议，**绝不猜一条命令**。
   - VLAN 部署 → `undo vlan X`（确定安全）
   - 端口 shutdown → `undo shutdown`（确定安全）
   - 端口 access/trunk 互转、BGP 邻居、管理面基线 → **不可回滚**（原状态未知/影响收敛/可能失联）

---

## 4. 南向矩阵

| 通道 | 状态 | 能做什么 | 依赖 |
|---|---|---|---|
| CLI (SSH/Telnet) | ✅ | 命令下发、配置回读、巡检、发现 | paramiko（Telnet 用标准库） |
| RESTCONF | ✅ | GET/PATCH/POST/DELETE，OpenConfig 接口表 | 标准库 urllib |
| NETCONF | ✅ | get-config / edit-config / commit / discard | `ncclient`（可注入会话，故可离线测试） |
| OpenFlow 1.3 | ⚠️ 部分 | flow_mod 字节编码 + 可选 TCP 通道（装 os-ken 才真实下发）；未装时抛 `UnsupportedOperation` | os-ken（可选） |

**约定**：能力没实装就抛 `UnsupportedOperation`，不返回空结果。
控制器最危险的 bug 不是"报错"，而是"以为发下去了"。

---

## 5. 事件源

| 来源 | 端口 | 解析 | 归类 |
|---|---|---|---|
| Syslog | UDP 5140（可改） | RFC3164 / RFC5424 / 裸消息 | link down/up、BGP/OSPF 邻居、配置变更、登录失败、硬件告警 |
| SNMPv2c Trap | UDP 1162（可改） | 自实现 BER（不依赖 pysnmp） | linkDown/linkUp、coldStart/warmStart、认证失败 |

事件 → `EventBus` → 三个消费方：
1. **拓扑页**：节点画琥珀色脉冲圈（最近 90 秒），自动刷新时自然消退；
2. **事件页**：分级着色 + 过滤；
3. **REST `/api/v2/events`**：给外部告警平台拉取。

---

## 6. 安全边界

| 面 | 措施 | 边界（坦白说） |
|---|---|---|
| 凭据 | Windows DPAPI 加密落盘 | 非 Windows 退化为 `plain:` 标记 |
| REST | 仅 127.0.0.1 + Bearer token（`/health` 公开） | 不是公网防护；token 存本地设置文件 |
| 下发 | 必须显式 confirm / approve + 审计 | 不做 RBAC（单机工具定位） |
| SSH hostkey | 默认 AutoAddPolicy | 内网取舍，严格校验请改 `ssh_client.py` |
| 回滚 | 只生成确定安全的反向命令 | 不确定就 blocked，人工接管 |

---

## 7. 明确不做的事

- **不做分布式控制器**（无集群、无一致性协议）——单机工具的价值是"随手可用"；
- **不做完整 YANG 建模**——RESTCONF 走路径透传，够用即可；
- **不做配额/计费/租户自助**——多租户**隔离域模型**已有（`sdn/tenant.py`，M1），
  但不做配额、计费与租户自助开通（面向一个运维团队）；
- **不做 OpenFlow 全栈**——等有白盒设备需求再做，避免半成品误导。

---

## 8. 代码地图

| 路径 | 职责 |
|---|---|
| `sdn/events.py` | 事件总线（环形历史/订阅/严重度） |
| `sdn/tenant.py` | 租户隔离域模型（M1）：地址池 + VRF + VNI + 冲突检测 + 预演 |
| `sdn/fabric.py` | fabric 角色识别 + 租户编排（M2）：spine/leaf 划分、跨设备计划、一致性校验 |
| `sdn/ipam.py` | 轻量 IPAM：VNI 号段分配 + CIDR 重叠检测（纯函数） |
| `sdn/model.py` | 图模型（节点/端口/链路/统计） |
| `sdn/policy.py` | 意图 → 策略（命令 + 风险 + 流表计划；全局 id 计数器） |
| `sdn/openflow_plan.py` | 意图 → OpenFlow flow 计划（R4；缺端口事实参数返回空） |
| `sdn/reverse.py` | 策略 → 反向命令（能/不能回滚都返回理由） |
| `sdn/lifecycle.py` | 状态机 + 下发/校验/回滚 + adopt（R13 外部策略入轨） |
| `sdn/store.py` | 状态仓库 + 备份/恢复（R3 restore_backup）+ 目录迁移（R8） |
| `sdn/backup.py` | 配置快照（去重/diff/prune/导出 zip/按设备保留/R8） |
| `sdn/timeline.py` | 事件 + 快照 + 意图聚合（条目带 payload 供联动，R2） |
| `sdn/auth.py` | 多 token 鉴权（read/write scope + 轮换记录，R6） |
| `sdn/nbapi.py` | REST v2 路由（401/403 区分 + 来源审计，R6） |
| `sdn/southbound/` | CLI / RESTCONF / NETCONF / OpenFlow 适配器 |
| `sdn/southbound/openflow_transport.py` | OF1.3 TCP 通道（os-ken 可选闸门，R5） |
| `sdn/sources/` | syslog / SNMP trap 解析与监听 |
| `sdn/catalog.py` | 意图目录（参数化意图 → 每厂商命令 + 风险 + 可否回滚） |
| `sdn/schedule.py` | 定时任务（漂移巡检周期；可注入时钟，失败不中断） |
| `sdn/tasks.py` | 异步任务表（最近 200 条，不持久化；审计另有日志） |
| `sdn/pathtrace.py` | 路径追踪（BFS 最短路 + 排除节点 + 人话描述） |
| `sdn/cloud/` | 云侧 on-ramp（M3）：K8s / OpenStack **只读**适配器 + 租户网段重叠比对；凭据 DPAPI 保护 |
| `lib/generator.py` | 模板引擎（{{var}} + {{#if}}/{{#each}}，R14）+ to_policies（R13） |
| `lib/compliance.py` | 配置合规规则（8 条出厂规则，可在 `templates/compliance.json` 增删改） |
| `lib/health.py` | SNMPv2c 主动采集（CPU / 内存 / uptime），单点失败不影响其他项 |
| `lib/selfcheck.py` | 部署环境自检（8 项，每项带"怎么修"的提示） |
| `lib/migrations.py` | 配置 schema 迁移（v3 → v4；迁移前备份 .bak，失败不阻止启动） |
| `lib/errors.py` | 技术异常 → 人话 + 下一步（认证 / 超时 / 权限 / 南向 / 生命周期） |
| `lib/reverse_template.py` | 现网配置 → 脱敏候选模板（R15） |
| `lib/inspector.py` | 批量巡检（run_batch 可取消，R7） |
| `widgets.py` | PageHeader/SectionCard/StatTile/…/DataTable（R1 列表页统一组件） |
| `icons.py` | 侧栏线性图标（Canvas 手绘 15 个，跨机器一致）；对照表 `docs/screenshots/icons.png` |
| `pages/tenants.py` | 租户与隔离域工作区（M1/M2 图形入口：清单 / 登记 / fabric 角色 / 编排预演） |
| `pages/cloud.py` | 云侧接入工作区（M3 图形入口：端点配置 / 只读拉取 / 与租户地址池重叠比对） |
| `theme.py` | 设计令牌 + 皮肤表（`SKINS`：外壳 / 内容区 / 强调色）+ `on_color()` 前景色计算 |
| `i18n/` | 界面多语言（中 / English / Bahasa Melayu）：`tr()` / `trf()`；**键 = 中文原文**，缺译退回原文；译表 `en.py` / `ms.py` |
| `app.py` | 外壳 + 主题 + **页面惰性构建（R11 LazyPages）** + pending_focus（R2） |
