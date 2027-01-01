# Jalur Web 控制台改造方案（前后端分离）

> **状态（v5.0.0，2026-12-31）**：改造已完成，桌面端退役，server+web 为唯一形态。
> 本文保留迁移过程与分层取舍记录；下文提及"桌面端保持可用"的约束已失效。

**版本**：v2.0（2026-12-30，取代 2026-12-10 草案）
**分支**：`bot/jalur-web-console`（本地模型改动只到功能分支，由云端模型 review 后合入；不推 main、不合 PR）
**参考架构**：[Network-Device-Server-Inspection-Tool-GUI-Edition](https://github.com/Yata-Datacom/Network-Device-Server-Inspection-Tool-GUI-Edition)（下称 GUI-Edition，其 `netinspect_service/` = netinspectd 守护进程）

---

## 1. 目标与约束

把 Jalur 从 tkinter 桌面应用改造为**前后端分离的 server + web 控制台**：

- 后端：常驻 HTTP 服务（REST API + 实时推送），可远程访问、可多客户端接入；
- 前端：浏览器控制台，静态资源由后端进程或反代提供；
- **硬性约束**：现有 CLI / 桌面端 / 核心功能保持可用，渐进式迁移，不做一次性重写；
- 每个阶段跑 `pytest`，新增 server/API 必须补测试；
- 不连真实设备即可测试（TestClient + 临时数据目录）。

---

## 2. 参考架构分析（GUI-Edition / netinspectd）

GUI-Edition 的 web 化做法（读其 `netinspect_service/` 源码与 README 得出）：

| 维度 | 做法 | 可借鉴性 |
|---|---|---|
| 进程模型 | **单进程守护进程** `netinspectd`：FastAPI 同时提供 `/api/*` 与静态控制台（`GET /` → `static/index.html`） | ★★★ 直接采用：部署最简单，无跨域问题 |
| 前端栈 | 原生 HTML/JS（`static/js/views/*` 视图模块），**无构建链** | ★★★ 直接采用：本地模型可维护，零 npm 依赖 |
| 通信方式 | REST + **SSE** 任务进度流（`/api/tasks/{id}/events`，从头回放 + 实时追加） | ★★☆ Jalur 已实现 WebSocket 事件桥，保留 WS，不重复造 SSE |
| 鉴权 | token（env > CLI > 自动生成），`hmac.compare_digest` 常量时间比较；默认只绑 127.0.0.1；非回环监听无 token 拒绝启动；`/?token=` 换 HttpOnly 会话 cookie | ★★★ 采用其安全红线：默认回环、常量时间比较、token 不进日志 |
| 密钥处理 | 口令**只写**：POST body 传入，落盘即 vault token，GET 一律 `******`；params/事件对外前脱敏 | ★★★ 采用：设备凭据读写红线 |
| 任务模型 | `TaskManager` 状态机 + 事件词表，报告可导出 | ★★☆ Jalur 已有 runs/tasks 概念，对齐其事件词表即可 |
| 客户端分离 | 独立 CLI（`netinspect-cli`）走 HTTP 或 `--local` 进程内执行 | ★★☆ Jalur 的 CLI/桌面端即等价物，保持现状 |

**结论**：Jalur 采用「FastAPI 单进程 = API + 静态控制台 + WS 推送」模型，前端用原生 JS（与 GUI-Edition 一致），**放弃原草案的 React + Vite + Tailwind 方案**（引入构建链对本地模型维护是负担，且当前 vanilla 实现已覆盖核心页面）。

---

## 3. Jalur 现状分析

### 3.1 入口与分层

```
main.py                      # 薄壳：sys.path → src/jalur/app.py::main()
src/jalur/
├── app.py                   # JalurApp(tk.Tk)：桌面主窗口，装配所有子系统
├── pages/*.py               # 18 个 tkinter 页面（dashboard/devices/topology/
│                            #   intents/inspection/backup/events/inventory/...）
├── sdn/                     # 核心业务：controller(store/restapi/intents/topology/
│                            #   deploy/catalog)、policy、backup、drift、webhook、
│                            #   change_window、nbapi(REST v2)、cloud/、sources/、southbound/
├── lib/                     # inventory、discovery、inspector、ssh_client、controller/
└── i18n/                    # 中 / EN / MS
```

### 3.2 UI 耦合点（拆后端的依据）

1. **pages/*.py 直接调用 sdn/lib**：tkinter 页面里内联业务编排（发现、下发、巡检循环），
   这是 GUI 与业务的主要耦合面 —— web 化时这些编排下沉到 `jalur_web/services/`；
2. **ControllerStore 是共享状态中心**：拓扑/租户/运行档案/设备清单都经它持久化
   （`jalur_controller.json`），桌面与 web 必须共用同一份 store（已实现：`JalurService.store`）；
3. **nbapi 已有进程内 REST v2**：桌面端自带的 `sdn/nbapi.py` 与新 web API 功能重叠 ——
   定位为新 web API 的**兼容层保留**，不删除；
4. **事件总线 EventBus**：桌面 UI 靠 `event_bus.publish` 驱动刷新，web 侧在 lifespan 里
   桥接到 WebSocket 广播（已实现）。

### 3.3 已完成的工作（本分支提交前的工作区状态）

前序会话已产出但**未提交**的改造（516+ 测试通过基线）：

- `src/jalur_web/`：FastAPI 应用 —— JWT 鉴权（`auth.py`）、7 个路由
  （health/devices/topology/intents/tasks/system/events）、`JalurService` 服务层
  （539 行，封装设备/拓扑/意图/运行/备份/漂移）、WebSocket 事件桥、全局异常处理；
- `web_frontend/`：原生 JS 单页控制台（dashboard/devices/topology/intents/events 五页）；
- 部署：`Dockerfile`、`docker-compose.yml`、`nginx.conf`、`serve_frontend.py`（开发用）、`requirements-web.txt`；
- 测试：`tests/test_web_smoke.py`（TestClient + JWT 全流程）、`test_web_api.py`（根目录手工集成脚本）；
- 核心侧配套：控制器状态持久化恢复、syslog/SNMP 监听退出清理、change_window/drift/webhook 新模块及其测试。

---

## 4. 目标架构

```
浏览器（web_frontend/，原生 JS SPA）
   │  REST /api/v2/*  +  WebSocket /ws/events
   ▼
FastAPI 单进程（src/jalur_web/main.py，uvicorn）
   ├── api/v2/*      路由层（薄：校验 + 调服务层）
   ├── services/     JalurService：业务编排（唯一碰核心状态的地方）
   ├── websocket/    ConnectionManager + EventBus 桥
   ├── auth.py       JWT（JALUR_SECRET_KEY / JALUR_ADMIN_TOKEN 环境变量）
   └── static        （计划项）同进程挂载 web_frontend/，免反代
   ▼
核心业务层（src/jalur/sdn、src/jalur/lib —— 不感知 web）
   ▼
ControllerStore（jalur_controller.json，桌面与 web 共享）
   ▼
设备层（SSH/SNMP/REST，southbound）
```

桌面端（`main.py` + tkinter）与 CLI 保持原样，与 web 服务并行运行，共享 store 与数据目录。

---

## 5. API 设计（/api/v2，已实现部分）

鉴权：除 `/api/v2/health`、`/api/v2/auth/token` 外全部需要 `Authorization: Bearer <jwt>`；
WS `/ws/events?token=` 同样校验。

| 方法/路径 | 说明 | 状态 |
|---|---|---|
| GET `/api/v2/health` | 健康检查（免鉴权） | ✅ |
| POST `/api/v2/auth/token` | 用户名/管理 token 换 JWT | ✅ |
| GET `/api/v2/auth/me` | 当前 token 信息 | ✅ |
| GET/POST/DELETE `/api/v2/devices` | 设备清单增删查 | ✅ |
| GET `/api/v2/topology`、POST `/api/v2/topology/sync` | 拓扑查询/发现 | ✅ |
| GET/POST `/api/v2/intents`、`/intents/plan`、`/intents/deploy` | 意图列表/预演/下发 | ✅ |
| GET `/api/v2/tasks`、`/tasks/{id}` | 下发运行任务 | ✅ |
| GET `/api/v2/system/*` | 系统信息（295 行路由，含备份/漂移等运维面） | ✅ |
| GET `/api/v2/events` | 事件历史（WS 的 REST 兜底） | ✅ |
| WS `/ws/events` | 实时事件推送 | ✅ |
| GET `/`（静态控制台） | 同进程挂载 `web_frontend/`（SPA 外壳 + /js、/css 静态兜底） | ✅ |
| 凭据只写红线 | 设备口令 POST 只进、GET 返回不含 password | ✅ 已复核 |

---

## 6. 迁移顺序（分阶段）

| 阶段 | 内容 | 状态 |
|---|---|---|
| 0 | 基线：现有 pytest 全绿（516+ passed） | ✅ 已验证 |
| 1 | 方案文档（本文档）入 docs/ | ✅ 本提交 |
| 2 | 后端：FastAPI + 服务层 + JWT + WS 桥 + 路由；核心侧持久化/监听清理 | ✅ 已有实现，本分支收编 + 补测试 |
| 3 | 前端：五页控制台收编；**新增**：同进程静态挂载（学 netinspectd `GET /`，`/` 返回 SPA 外壳 + `/js/*`、`/css/*` 兜底挂载）、凭据脱敏复核（✅ `list_devices`/`get_device` 返回不含 password，POST 只进、落盘 `secrets.protect`）、JWT 密钥长度加固（`_secret_key` 强制 ≥32 字节，修 PyJWT InsecureKeyLength 告警） | ✅ 本分支内（2026-12-30） |
| 4 | 前端页面补齐：inspection、backup、inventory（对齐 tkinter 页面优先级 P1） | 🔜 后续 PR |
| 5 | 生产化：nginx/docker-compose 复核、CI 加 web 测试、文档（部署指南） | 🔜 后续 PR |

**渐进原则**：每个阶段独立可提交；桌面端与 CLI 任何阶段不回归（`test_gui_smoke`、既有 tests/ 全量必须绿）。

---

## 7. 测试策略

- 单元/集成：`pytest tests/`（TestClient + `tmp_path` 数据目录，不连真实设备）；
- web 冒烟：`tests/test_web_smoke.py`（鉴权全流程、事件响应字段回归）；
- 新增 server/API 功能必须同提交补测试；
- 手工验证：`uvicorn jalur_web.main:app` 起服务 + `web_frontend/` 浏览器走查（部署阶段做）。

## 8. 风险

1. **双前端并存期的行为漂移**（桌面 vs web 对同一 store 的写冲突）—— 靠 store 单写入口约束，阶段 4 前不放开并发写页面；
2. **JWT 密钥长度**：已修复（阶段 3）——`_secret_key` 强制 ≥32 字节并给出明确报错；测试密钥同步加长；
3. **生产暴露面**：默认只绑 127.0.0.1（学 netinspectd），非回环必须带 token —— 阶段 5 复核。