# 路线图：轻量化云网融合 SDN

> 状态：**M1（租户资源模型）、M2（fabric 编排）、M3（云侧 on-ramp）已落地**，
> 并都有图形入口（侧栏「云网融合 → 租户与隔离域 / 云侧接入」）；M4 为规划。
> 本文记录方向判断与取舍，不替代需求文档。

## 0. 为什么是这个方向

云网融合不是"多接几个云 API"，而是三件事同时成立：

1. **共享物理网络** —— 一套 underlay 承载多个业务；
2. **逻辑隔离** —— 每个租户一个隔离域（VRF / VNI / 地址段）；
3. **端到端策略** —— 一条意图横跨网侧与云侧，编译成多设备、多域的一致配置。

Jalur 已经有第 3 条的**骨架**（意图 → 策略 → 预演 → 下发 → 校验 → 回滚），
也已经有大量**命令知识**（116 模板含 VXLAN/EVPN、SRv6、SR-MPLS、MPLS VPN、DC baseline；
巡检含「VXLAN+EVPN」「RoCEv2」「SR-MPLS」方案）。

真正缺的是第 2 条：**能表达租户的资源模型**。

> 没有租户/VRF/VNI 这一层，"融合"就退化成"又多了几份设备配置模板"——
> 而模板库早就有了。这也是为什么 M1 必须排在最前面。

## 1. 四条不可让步的边界

| 边界 | 理由 |
|---|---|
| **不引入数据库** | 租户 / VRF / VNI / IPAM 全在 JSON + 确定性分配器 |
| **不做集群** | 单进程控制器；服务化是形态问题，不是分布式问题 |
| **核心零运行时依赖** | 只 paramiko；云 SDK / gRPC 一律进 `optional-dependencies`（照 `os-ken` 的先例） |
| **不绑定云厂商** | 云侧走适配器契约；K8s / OpenStack 只是第一个实现，不是模型本身 |

另外一条继承自既有代码的原则：**能力没实装就抛 `UnsupportedOperation`**，
在云侧尤其重要——不能让人以为"已经连上云了"。

## 2. 与既有取舍的关系

`docs/ARCHITECTURE.md` 原本写着"**不做多租户与配额**"。本方向等于推翻这条取舍。

取舍本来就该随目标变，但这是 **breaking change**：`Device`、存储格式、迁移、
界面、模板变量都要跟着动。好消息是 `lib/migrations.py` 的迁移机制现成可用
（只补不改、迁移前备份、失败不阻止启动）。

## 3. 里程碑

### M1 资源模型（已落地）

**交付物**：租户 = 一个隔离域（地址段 + VRF + VNI + 标签）。

| 模块 | 职责 |
|---|---|
| `sdn/ipam.py` | VNI 号段顺序分配、CIDR 重叠/重复检测（纯函数，零依赖） |
| `sdn/tenant.py` | `Tenant` / `VRF` / `TenantRegistry`：登记、预演、冲突扫描、序列化 |
| `sdn/store.py` | 租户随控制器状态落盘（`jalur_controller.json` v1 → v2，v1 兼容） |
| `lib/inventory.py` | `Device.role`：spine / leaf / border / host（fabric 角色标注） |

**冲突检测的四类**：网段重叠、VNI 重复、同 VRF 对应不同 RD、同 RD 用在不同 VRF。

**REST**（`/api/v2/`，`/api/v4/` 同价）：

| 路由 | 作用 |
|---|---|
| `GET /api/v2/tenants` | 租户列表 + 当前冲突 + VNI 余量 |
| `GET /api/v2/conflicts` | 只看冲突 |
| `POST /api/v2/tenants/plan` | **预演**：会分到什么 VNI、会撞什么；不改状态 |
| `POST /api/v2/tenants` | 登记租户（冲突返回 409） |

`plan` 与项目既有的 dry-run 同一原则：**预演只读不写**。

### M2 fabric 编排（已落地）

从"租户要一个网段"编译出：leaf 上的 VLAN/VNI、spine 上的 EVPN 邻居，
跨 N 台设备一次性预演 + 一致性校验。依赖 M1 的租户模型 + 设备角色标注。

| 模块 | 职责 |
|---|---|
| `sdn/fabric.py` | `detect_fabric`：识别 spine / leaf / border；`plan_tenant`：编译跨设备计划 + 一致性校验 |
| `lib/controller/intents.py` | `tenant_vlan_bind`（leaf 侧 VLAN/VNI/anycast 网关）、`fabric_evpn_peer`（BGP EVPN 邻居，spine 侧带路由反射） |
| `sdn/nbapi.py` | `GET /api/v2/fabric`（当前角色与告警）、`POST /api/v2/fabric/plan`（预演） |

**角色识别三档**（优先级从高到低）：

1. 设备清单里的显式标注（`Device.role`）——唯一可信来源；
2. 拓扑推断：设备图是二分图时，两侧即 spine 与 leaf；已标注的设备**作为种子**
   决定哪一侧是 spine（2+2 对称 fabric 标一台就能推全）；
3. 推不出来就留"未标注"并给 warning——**不硬猜**。

**一致性校验查的是编译出来的命令**，不是查输入（查输入等于与构造同义反复）：
bipartite / leaf_present / leaf_binding / evpn_pairing / vendor_support / tenant_overlap。

**没做的部分**：M2 只管网侧闭环（leaf VLAN/VNI + spine EVPN）。
真正的边界 on-ramp（把云侧流量接进 fabric）**至今未做**——M3 落地的是
"云侧只读 + 重叠比对"，不是流量引入。

> 生成的命令按华为 VRP / H3C Comware / 思科 NX-OS 语法编写，**未在真机上验证**；
> 首次下发前请先看 Dry-Run 预览。

### M3 云侧 on-ramp（OpenStack / K8s）——已落地（v4.7.0）

**核心零依赖的前提下**：K8s 走 REST + JSON（in-cluster SA token + CA 文件即可读），
OpenStack 走 Keystone + Neutron（同样是 REST + JSON），不需要 SDK。
重量级 SDK 进 `optional-dependencies`。

云侧第一版只**读**：把 K8s 的 namespace / NetworkPolicy / Service，
OpenStack 的 network / subnet，与租户的地址池做**重叠比对**——这一条本身就值钱。

落地情况：

| 模块 | 职责 |
|---|---|
| `sdn/cloud/base.py` | 适配器契约 + 最小 HTTP 传输（标准库 urllib，不引第三方库） |
| `sdn/cloud/k8s.py` | K8s 只读：namespace / Service 地址（ClusterIP、ExternalIP、LB Ingress）/ NetworkPolicy |
| `sdn/cloud/openstack.py` | OpenStack 只读：Keystone v3 认证 + Neutron network / subnet |
| `sdn/cloud/compare.py` | 租户地址池 × 云侧网段的重叠比对（纯函数） |
| `sdn/cloud/registry.py` | 端点配置与持久化；凭据 DPAPI 保护，单独存 `jalur_cloud.json` |

图形入口：侧栏「云网融合 → 云侧接入」（端点配置 → 只读拉取 → 与租户重叠比对）。
北向：`/api/v2/cloud/{endpoints,remove,pull,compare}`。

**没做的部分**（有意为之，不是遗漏）：
  * 云侧只读——没有任何往云里写的入口，也没有从云侧下发配置的路径；
  * M4 的遥测闭环（拿真实 VNI 表 / 路由表验证"租户 A 到云 VPC 可达"）仍未做，
    所以"配置对"目前仍然只是"配置对"，可达性没有自动验证；
  * 云侧适配器**未在真集群上验证过**——本机没有真云环境，测试全部用预置响应。
    首次接入请先用小范围只读拉取核对。

### M4 遥测闭环（"融合"的验收标准）

拿实际 VNI 表 / 路由表验证"租户 A 到云 VPC 可达"。
**配置对 ≠ 可达**；这一步不做，云侧可达性永远只能靠人验证——
M3 把地址摆在一起比，只是把"撞车"这类错误提前暴露，
并不能替代真实的可达性验证。

## 4. 形态演进：桌面 → 常驻服务 + Web 控制面

目标形态是常驻服务 + Web 控制面。内核不用改——`ControllerStore` /
`EventBus` / `PolicyCompiler` / `IntentLifecycle` 都能脱离 Tk 独立跑。

| 阶段 | 做什么 |
|---|---|
| S1 | `jalur serve`：无 Tk 的 headless 入口，复用现有 REST server |
| S2 | `web/` 静态单页（原生 JS，零构建零依赖），由 REST server 静态托管，打进 exe |
| S3 | Web 端只读先行（拓扑 / 告警 / 租户 / 运行档案），写操作仍走受控的 REST |

前提：REST v2/v4 的 token 与审计机制已经是够用的底座（M1 的租户路由已接入）。

界面文案已在 v4.9.0 抽成 `src/jalur/i18n/`（键 = 中文原文，English / Bahasa Melayu 全量翻译），
S2 的 Web 控制面直接复用同一套译表即可，不必再推倒重来。

## 5. 风险清单

| 风险 | 应对 |
|---|---|
| 租户模型与用户真实心智不符（他说的"租户"可能是客户而不是隔离域） | M1 的 `Tenant` 只描述隔离域；业务语义放 `tags` / `desc`，不写死 |
| 设备角色标注靠手工，标错了编排就错 | 角色允许从 LLDP 邻居数自动推断建议值，人工可覆盖 |
| 服务化后多用户并发写状态 | 单进程 + 文件锁；写操作走 REST 队列，不让 Web 端直写文件 |
| 模板库膨胀到"每加一个云厂商就一套命令" | 模板按厂商参数化，不按厂商复制目录（现有 `{{#if}}` / `{{#each}}` 已支持） |
