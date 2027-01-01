<div align="center">

![CI](https://github.com/Yata-Datacom/Jalur/actions/workflows/ci.yml/badge.svg)

<img src="assets/logo.png" width="96" alt="Jalur" />

# Jalur · 网络工匠

**一台跑在服务器上的轻量 SDN 控制器 —— 浏览器控制台，免桌面安装**<br/>
设备清单 · 拓扑发现 · 意图→策略 · 事件流 · REST v2，一个进程同时提供 API + 控制台 + WebSocket

<sub>[**English**](README.md) · [**简体中文**](README.zh-CN.md) · [**部署指南**](DEPLOYMENT_GUIDE.md) · [**API**](docs/API_V4.md)</sub>

<a href="https://github.com/Yata-Datacom/Jalur/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/Yata-Datacom/Jalur/ci?style=for-the-badge&label=CI&color=5E81AC&logo=githubactions&logoColor=white" alt="CI" /></a>
<a href="https://github.com/Yata-Datacom/Jalur/actions/workflows/build.yml"><img src="https://img.shields.io/github/actions/workflow/status/Yata-Datacom/Jalur/build?style=for-the-badge&label=Build%20EXE&color=5E81AC&logo=githubactions&logoColor=white" alt="Build EXE" /></a>
<img src="https://img.shields.io/badge/python-3.10%2B-81A1C1?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+" />
<img src="https://img.shields.io/badge/tests-451%20passed-8FBCBB?style=for-the-badge" alt="451 tests" />
<img src="https://img.shields.io/badge/License-MIT-8FBCBB?style=for-the-badge" alt="License: MIT" />

</div>

> **v4.8.0 起改名 Jalur**（此前叫 NetWright，更早是 NetForge）。Python 包名为 `jalur`，
> 数据文件为 `jalur_*.json` —— **旧文件仍会被自动读取**，设备台账、控制器状态都不会丢。

> **v5.0.0：桌面 exe 退役。** Jalur 现在以单个服务进程运行 —— FastAPI 同时提供
> REST v2 API、WebSocket 事件流和浏览器控制台。内网任意机器打开 URL 即可使用，
> 免桌面安装、免逐机配置。

<p align="center">
  <img src="docs/screenshots/web-topology.png" width="920" alt="Jalur web 控制台拓扑" />
</p>

---

## 🚀 部署

```bash
# 方式一：docker compose（api :8000 + nginx 控制台 :80）
export JALUR_SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")
export JALUR_ADMIN_TOKEN=$(python -c "import secrets; print(secrets.token_hex(8))")
docker compose up -d
```

```bash
# 方式二：源码运行（单进程：API + 控制台 + WS，端口 8000）
pip install -r requirements-web.txt
jalur                      # 或：python -m jalur_web.main
```

> Linux 生产形态：`deploy/` 提供 systemd 单元模板（CLI：`jalur serve / check / version`）；
> 任意 Linux 机器快速验证：`bash tools/linux_smoke.sh`。

> Windows 便捷形态：`Jalur.exe`（单文件）——双击即起服务并自动打开浏览器控制台；
> 用 `tools/build_exe.ps1` 构建，或从打 tag 的 Release artifact 获取。

**v5.0.0** · [CHANGELOG](CHANGELOG.md) · [部署指南](DEPLOYMENT_GUIDE.md) · [开发与测试](#开发)

---

## 🎯 它解决什么问题

| 你想要的 | Jalur 给的 |
|---|---|
| 想知道网络长什么样 | **拓扑** —— LLDP 实测（实线）+ 台账（虚线），一眼看出谁连谁 |
| 想批量改配置 | **意图与策略** —— 声明"我要 VLAN 10/20"，控制器翻译成各厂商命令，先 Dry-Run 再下发 |
| 想知道设备还活着吗 | **批量巡检** —— 异常分级 + HTML 报告 + 趋势图 |
| 想套模板出配置 | **配置生成** —— 116 个内置模板，缺变量直接报错，绝不产出坏配置 |

---

## ⏱️ 5 分钟上手

| 步骤 | 做什么 | 为什么 |
|---|---|---|
| ① | 打开 `http://<服务器>:8000`，用 `JALUR_ADMIN_TOKEN` 登录 | 控制台带 token 门禁，JWT 存在浏览器里 |
| ② | **设备管理** → 添加交换机（主机 / 厂商 / 角色） | 台账是拓扑与下发的数据源 |
| ③ | **拓扑** → 同步拓扑 | LLDP 发现填充图结构，节点可点 |
| ④ | **意图下发** → 规划 VLAN 部署 → 下发 | 规划绝不碰设备；下发才写各厂商命令 |
| ⑤ | **事件日志** | WebSocket 实时流：下发、告警、拓扑变更 |

> 控制台的所有能力也都走 REST v2（`/api/v2/*`，`Authorization: Bearer <jwt>`）与 `/docs` OpenAPI。
> 运行时数据落在 `JALUR_DATA_DIR`（默认 `./data`）。

<p align="center">
  <img src="docs/screenshots/web-dashboard.png" width="920" alt="Jalur web 控制台总览" />
</p>

<p align="center">
  <img src="docs/screenshots/web-devices.png" width="920" alt="Jalur web 控制台设备管理" />
</p>

<p align="center">
  <img src="docs/screenshots/web-intents.png" width="920" alt="Jalur web 控制台意图下发" />
</p>

---

## 🗺️ 功能地图

| 控制台页面 | 能力 |
|---|---|
| **总览** | KPI（设备 / 在线 / 拓扑 / 运行）、最近设备与运行、厂商分布、快捷操作 |
| **设备管理** | 台账增删改、在线检测、配置备份与漂移检查、厂商 / 角色标注 |
| **拓扑** | LLDP 发现同步、力导向图、缩放平移、节点厂商 / 角色标注 |
| **意图下发** | 参数化意图 → 每设备运行档案、下发、运行历史 |
| **事件日志** | WebSocket 实时流（级别过滤）；南向 + 控制器事件 |
| **REST v2 / OpenAPI** | 控制台每个能力都是 HTTP 端点（`/api/v2/*`、`/docs`）—— 供脚本与外部系统调用 |

---

## 🧠 控制器内核（`jalur.sdn`）

```
            ┌──────────── 北向 ────────────┐
            │  Web 控制台    REST v1/v2     │
            └───────────────┬──────────────┘
                            │
              ┌─────────────▼─────────────┐
              │  ControllerStore（状态）   │  图 / 策略 / 统计 / 快照
              │  EventBus（事件总线）      │  订阅 + 环形历史
              │  PolicyCompiler（编译）    │  意图 → 每设备命令 + 风险
              └─────────────┬─────────────┘
                            │
        ┌───────────────────▼───────────────────┐
        │        SouthboundAdapter 注册表        │
        │  CLI(SSH/Telnet)  NETCONF  OpenFlow  RESTCONF │
        └───────────────────────────────────────┘
```

| 南向通道 | 状态 | 说明 |
|---|---|---|
| **CLI（SSH/Telnet）** | ✅ 完整实装 | 复用 `lib/ssh_client`：自动关分页、剥 Telnet IAC、裁剪回显 |
| **RESTCONF** | ✅ 完整实装 | GET/PATCH/POST/DELETE + Basic Auth，TLS 可配，面向 SONiC/云网设备 |
| **NETCONF** | ✅ 实装（需 `ncclient`） | get-config / edit-config / commit / discard；会话可注入，便于离线测试 |
| **OpenFlow 1.3** | 🟡 半实装 | 流表校验 + `flow_mod` 字节编码（可 dry-run 看 hex）；可选 TCP 通道（装 `os-ken` 才真实下发） |

> 骨架的硬约定：**做不了就当场抛 `UnsupportedOperation`**，不返回空结果让上层误判"下发成功"。

### 意图生命周期（借鉴 ONOS）

```
compiled → planned → approved → deploying → deployed → verified
                                    │                      │
                                    └── failed             └── rolled_back / rollback_blocked
```

- **预演不连设备**：`plan()` 只做静态检查（命令、风险、能否回滚）
- **回滚要诚实**：VLAN 部署 / 端口 shutdown 生成确定安全的反向命令；
  端口模式互转、BGP 邻居、管理面基线直接返回"不可回滚 + 人工处置建议"
- **下发后校验**：回读 `display vlan` / `show vlan brief`，确认意图真的生效

### 事件源（不止操作日志）

| 来源 | 端口 | 能力 |
|---|---|---|
| Syslog | UDP 5140 | RFC3164/5424 解析，归类链路 down/up、BGP/OSPF、配置变更、登录失败、硬件告警 |
| SNMPv2c Trap | UDP 1162 | 自实现 BER 解码（不依赖 pysnmp），linkDown/linkUp/coldStart/authFailure |
| 控制器自身 | — | 拓扑变更、策略编译、下发、校验、回滚、token 轮换 |

事件命中的节点会在拓扑页画**琥珀色脉冲圈**（90 秒内），自动刷新时自然消退。

### 北向 REST v2（带 token）

```bash
TOKEN=$(curl -s -X POST localhost:8000/api/v2/auth/token -H "Content-Type: application/json" \
     -d '{"username":"admin","admin_token":"'"$JALUR_ADMIN_TOKEN"'"}' | jq -r .access_token)
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8000/api/v2/topology
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
     http://127.0.0.1:8000/api/v2/intents/plan \
     -d '{"intent_key":"vlan_deploy","params":{"vlans":"10,20"}}'
curl -X POST -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8000/api/v2/intents/deploy \
     -d '{"run_ids":["pol-0001"]}'
```

完整端点见 [docs/API_V4.md](docs/API_V4.md) 与 `/docs` 的在线 OpenAPI；
分层与取舍见 [docs/ARCHITECTURE_WEB.md](docs/ARCHITECTURE_WEB.md)。

---

## 🔐 数据与安全

| 文件 | 内容 | 安全策略 |
|---|---|---|
| `jalur_devices.json` | 设备清单 | 密码在平台允许处加密（Windows 走 DPAPI），否则明文——注意文件权限 |
| `jalur_settings.json` | 主题/端口等偏好 | 无敏感信息 |
| `jalur_audit.log` | 下发审计 | 含 password 的参数不入日志 |
| `jalur_controller.json` | 拓扑与策略快照 | 只有设备名/端口/链路 |
| CSV 导出 | 台账 | **默认不含密码**（需要备份凭据请用清单文件） |
| `backups/<设备>/*.cfg` | 配置快照（diff 用） | **含配置，可能有机密**：注意目录权限，勿提交 |

- REST 默认只监听 `127.0.0.1`（`JALUR_HOST` 可改）；docker compose 暴露 `:8000` / `:80`——对外暴露前必须设 `JALUR_ADMIN_TOKEN`；`/api/apply` 仍须显式 `"confirm": true`
- SSH 默认 `AutoAddPolicy`（内网工具定位），严格校验请改 `lib/ssh_client.py`
- 巡检/扫描/下发**仅限授权网络**，见 [SECURITY.md](SECURITY.md)

---

## 📁 项目结构

```
Jalur/
├─ src/jalur_web/               # FastAPI 应用：REST v2 + WS + 静态控制台挂载 + lifespan 落盘
├─ web_frontend/                # 浏览器控制台（原生 JS + CSS，大教堂故障艺术主题）
├─ src/jalur/
│  ├─ sdn/                      # 控制器内核（事件/图/策略/仓库/南向/REST v2）
│  ├─ lib/                      # 纯逻辑：清单、巡检、生成、计算、意图、拓扑解析
│  └─ paths.py                  # 数据目录解析（JALUR_DATA_DIR）
├─ templates/                   # 116 个配置模板 + library.json
├─ tests/                       # 451 项 pytest
├─ docs/                        # API / web 架构 / handover / 截图 / legacy/
└─ tools/                       # capture_web_screens、check_version、check_links、diagnose …
```

---

## 🛠️ 开发

```bash
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]" -r requirements-web.txt   # Windows；Linux/macOS 用 .venv/bin/pip

pytest tests/ -q                       # 451 项
ruff check src tests tools              # 核心规则 lint
python tools/capture_web_screens.py    # 重出控制台截图（需服务在跑）
```

代码约定见 [CONTRIBUTING.md](CONTRIBUTING.md)：业务逻辑放 `lib/`（可单测），
HTTP / WebSocket 分层放 `src/jalur_web/`（路由薄、服务层做编排）。

---

## 🧪 仓库工程化

| 关注点 | 做法 |
|---|---|
| 测试 | `pytest`（451 项）；CI 双平台 × 双 Python |
| 静态检查 | `ruff check src tests tools` |
| 版本一致 | `tools/check_version.py`（`__init__` / `pyproject` / `CHANGELOG` 顶部） |
| 文档健康 | `tools/check_links.py`（相对链接无死链）+ README 体积守卫 |
| 环境自检 | `tools/diagnose.py`（8 项）或 `GET /api/v2/health` |
| 截图 | `tools/capture_web_screens.py`（系统 Edge，免下载浏览器） |
| 数据安全 | 运行时数据/凭据/备份一律 `.gitignore`，杜绝入库 |

CI 见 `.github/workflows/ci.yml`（测试矩阵 + 文档一致性两个 job）。

## 🗺️ 路线图

- 云网融合方向与里程碑 → **[docs/ROADMAP_CLOUD_SDN.md](docs/ROADMAP_CLOUD_SDN.md)**

- [x] v3.9 控制台外壳 + 拓扑画布 + 事件总线 + 策略编译 + 南向骨架 + REST v2
- [x] v3.17 排障时间线；v3.18 OpenFlow 1.3 flow_mod 编码 + 事件源/漂移/审计
- [x] v3.19~3.29（2026-11-02）：列表页统一组件 + 页面惰性构建（冷启动 -87%）、
  时间线联动、**配置回滚**（恢复前自动备份/失败不重试）、模板→策略闭环、
  意图→OpenFlow 流表计划、模板引擎条件/循环、**多 token**（只读 scope+轮换+来源审计）、
  巡检可取消、备份治理（zip/按设备保留/目录迁移）、设置页扩展、
  OpenFlow TCP 通道（os-ken 可选）、现网反生成模板（强制脱敏）
- [x] v4.0.x（2026-11-05）：配置 schema 迁移 + REST v4 契约冻结 + 升级/API 文档、
  仓库工程化（CI 双平台 × 双 Python、版本/死链/README 守卫）、首次公开发布
- [x] v4.1~4.3（2026-12-08）：云网融合 **M1 租户资源模型** + **M2 fabric 编排**
  （角色识别 / 跨设备计划 / 一致性校验），并统一视觉基线（侧栏手绘图标 + 三层色彩分层）
- [x] v4.9（2026-12-30）：web 控制台（FastAPI + 原生 JS）—— REST v2 / WS / 静态挂载 / 状态落盘
- [x] v5.0.0（2026-12-31）：**桌面 exe 退役** —— 仅 server+web；文档与截图同步刷新
- [ ] RESTCONF 写路径 + NETCONF `edit-config`（先 SONiC / 云网设备）
- [ ] OpenFlow packet-in 事件接入（R5 已有传输层，flow 下发装 os-ken 即可用）

---

## 📄 许可

[MIT](LICENSE) · 作者 Yata-Datacom
