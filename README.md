<div align="center">

![CI](https://github.com/Yata-Datacom/Jalur/actions/workflows/ci.yml/badge.svg)

<img src="assets/logo.png" width="96" alt="Jalur" />

# Jalur

**A lightweight SDN controller you run as a server — browser console, no desktop install**<br/>
Device inventory · topology discovery · intent → policy · event stream · REST v2 — one process serves API + console + WebSocket

<sub>[**English**](README.md) · [**简体中文**](README.zh-CN.md) · [**Deployment**](DEPLOYMENT_GUIDE.md) · [**API**](docs/API_V4.md)</sub>

<a href="https://github.com/Yata-Datacom/Jalur/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/Yata-Datacom/Jalur/ci?style=for-the-badge&label=CI&color=5E81AC&logo=githubactions&logoColor=white" alt="CI" /></a>
<a href="https://github.com/Yata-Datacom/Jalur/actions/workflows/build.yml"><img src="https://img.shields.io/github/actions/workflow/status/Yata-Datacom/Jalur/build?style=for-the-badge&label=Build%20EXE&color=5E81AC&logo=githubactions&logoColor=white" alt="Build EXE" /></a>
<img src="https://img.shields.io/badge/python-3.10%2B-81A1C1?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+" />
<img src="https://img.shields.io/badge/tests-451%20passed-8FBCBB?style=for-the-badge" alt="451 tests" />
<img src="https://img.shields.io/badge/License-MIT-8FBCBB?style=for-the-badge" alt="License: MIT" />

</div>

> **Renamed to Jalur (v4.8.0).** The project was *NetWright* before (and *NetForge* before that).
> The Python package is `jalur` and the data files are `jalur_*.json` —
> **old files are still read automatically**, so your device ledger and controller state carry over.

> **v5.0.0: the desktop exe is retired.** Jalur now runs as one server process — FastAPI serves the
> REST v2 API, the WebSocket event feed and the browser console. Open a URL on any machine on the
> network; no desktop install, no per-machine setup.

<p align="center">
  <img src="docs/screenshots/web-topology.png" width="920" alt="Jalur web console topology" />
</p>

---

## 🚀 Deploy

```bash
# option 1 — docker compose (api :8000 + nginx console :80)
export JALUR_SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")
export JALUR_ADMIN_TOKEN=$(python -c "import secrets; print(secrets.token_hex(8))")
docker compose up -d
```

```bash
# option 2 — from source (single process: API + console + WS on :8000)
pip install -r requirements-web.txt
jalur                      # or: python -m jalur_web.main
```

> Linux production: systemd unit template in `deploy/` (`jalur serve / check / version` CLI);
> quick verify any Linux box with `bash tools/linux_smoke.sh`.

> Windows convenience: `Jalur.exe` (onefile) — double-click starts the server and opens the
> browser console; build with `tools/build_exe.ps1` or grab the artifact from a tagged release.

**v5.0.0** · [CHANGELOG](CHANGELOG.md) · [Deployment guide](DEPLOYMENT_GUIDE.md) · [Development & Tests](#-development)

---

## 🎯 What it solves

| You want to… | Jalur gives you |
|---|---|
| see what the network actually looks like | **Topology** — LLDP-measured links (solid) + ledger links (dashed), so you can see who connects to whom at a glance |
| change configuration in bulk | **Intent & Policy** — declare "I want VLAN 10/20", the controller translates it into per-vendor commands; Dry-Run first, deploy after |
| know whether devices are still alive | **Batch inspection** — severity grading + HTML report + trend charts |
| generate config from templates | **Config generation** — 116 built-in templates; a missing variable is a hard error, never a bad config |

---

## ⏱️ First five minutes

| Step | Do this | Why |
|---|---|---|
| ① | Open `http://<server>:8000` and sign in with `JALUR_ADMIN_TOKEN` | the console is token-gated; the JWT lives in the browser |
| ② | **Devices (设备管理)** → add your switches (host / vendor / role) | the ledger is the source for topology and deploys |
| ③ | **Topology (拓扑)** → sync (同步拓扑) | LLDP discovery fills the graph; nodes are clickable |
| ④ | **Intents (意图下发)** → plan a VLAN deploy → deploy | planning never touches devices; deploying writes per-vendor commands |
| ⑤ | **Events (事件日志)** | WebSocket live stream: deploys, alarms, topology changes |

> Everything is also reachable over REST v2 (`/api/v2/*`, `Authorization: Bearer <jwt>`) and the
> OpenAPI docs at `/docs`. Runtime data lives in `JALUR_DATA_DIR` (default `./data`).

<p align="center">
  <img src="docs/screenshots/web-dashboard.png" width="920" alt="Jalur web console dashboard" />
</p>

<p align="center">
  <img src="docs/screenshots/web-devices.png" width="920" alt="Jalur web console device management" />
</p>

<p align="center">
  <img src="docs/screenshots/web-intents.png" width="920" alt="Jalur web console intent deploy" />
</p>

<p align="center">
  <img src="docs/screenshots/dashboard-theme-layers.png" width="920" alt="Jalur web console with the layers theme applied" />
</p>

<p align="center">
  <img src="docs/screenshots/dashboard-theme-constructivist.png" width="920" alt="Jalur web console with the constructivist theme applied" />
</p>

<p align="center">
  <img src="docs/screenshots/dashboard-theme-cyanotype.png" width="920" alt="Jalur web console with the cyanotype theme applied" />
</p>

<p align="center">
  <img src="docs/screenshots/dashboard-theme-sacredheart-voxel.png" width="920" alt="Jalur web console with the sacredheart-voxel theme applied" />
</p>

---

## 🗺️ Feature map

| Console page | Capabilities |
|---|---|
| **Dashboard (总览)** | KPIs (devices / online / topology / runs), recent devices & runs, vendor mix, quick actions |
| **Devices (设备管理)** | ledger CRUD, liveness probe, config backup & drift check, vendor / role tagging |
| **Topology (拓扑)** | LLDP discovery sync, force-graph view, zoom & pan, per-node vendor / role |
| **Intents (意图下发)** | parameterised intent → per-device runs, deploy, run history |
| **Events (事件日志)** | WebSocket live stream with level filter; southbound + controller events |
| **REST v2 / OpenAPI** | every console action is also an HTTP endpoint (`/api/v2/*`, `/docs`) — for scripts and external systems |

---

## 🧠 Controller kernel (`jalur.sdn`)

```
            ┌─────────── Northbound ───────┐
            │  Web console   REST v1/v2    │
            └───────────────┬──────────────┘
                            │
              ┌─────────────▼─────────────┐
              │  ControllerStore (state)  │  graph / policies / stats / snapshots
              │  EventBus                 │  subscribe + ring history
              │  PolicyCompiler           │  intent → per-device commands + risk
              └─────────────┬─────────────┘
                            │
        ┌───────────────────▼───────────────────┐
        │       SouthboundAdapter registry       │
        │  CLI(SSH/Telnet)  NETCONF  OpenFlow  RESTCONF │
        └───────────────────────────────────────┘
```

| Southbound channel | Status | Notes |
|---|---|---|
| **CLI (SSH/Telnet)** | ✅ fully implemented | reuses `lib/ssh_client`: paging disabled, Telnet IAC stripped, echo trimmed |
| **RESTCONF** | ✅ fully implemented | GET/PATCH/POST/DELETE + Basic Auth, configurable TLS, aimed at SONiC / cloud-network gear |
| **NETCONF** | ✅ implemented (needs `ncclient`) | get-config / edit-config / commit / discard; sessions are injectable for offline tests |
| **OpenFlow 1.3** | 🟡 partial | flow validation + `flow_mod` byte encoding (dry-run shows hex); optional TCP channel (install `os-ken` for real push) |

> Hard rule of the skeleton: **when it cannot do something it raises `UnsupportedOperation` on the spot** —
> it never returns an empty result and lets the caller believe the deploy succeeded.

### Intent lifecycle (borrowed from ONOS)

```
compiled → planned → approved → deploying → deployed → verified
                                    │                      │
                                    └── failed             └── rolled_back / rollback_blocked
```

- **Planning never touches a device**: `plan()` is static only (commands, risk, rollback feasibility)
- **Rollback must be honest**: VLAN deploy / port shutdown produce deterministically safe inverse commands;
  port-mode conversion, BGP neighbours and management-plane baselines return "not rollback-able + manual advice"
- **Verify after deploy**: read back `display vlan` / `show vlan brief` to confirm the intent took effect

### Event sources (not just an operation log)

| Source | Port | Capabilities |
|---|---|---|
| Syslog | UDP 5140 | RFC3164/5424 parsing; classifies link down/up, BGP/OSPF, config change, login failure, hardware alarms |
| SNMPv2c Trap | UDP 1162 | hand-written BER decoder (no pysnmp), linkDown/linkUp/coldStart/authFailure |
| Controller itself | — | topology changes, policy compilation, deploy, verify, rollback, token rotation |

Nodes hit by an event get an **amber pulsing ring** on the topology page (90 s), fading out on the next auto-refresh.

### Northbound REST v2 (token based)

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

Full endpoint list: [docs/API_V4.md](docs/API_V4.md) and the live OpenAPI at `/docs`;
layering and trade-offs: [docs/ARCHITECTURE_WEB.md](docs/ARCHITECTURE_WEB.md).

---

## 🔐 Data & security

| File | Contents | Security posture |
|---|---|---|
| `jalur_devices.json` | device inventory | passwords encrypted where the platform allows (DPAPI on Windows), else plaintext — mind file permissions |
| `jalur_settings.json` | theme / ports / preferences | no secrets |
| `jalur_audit.log` | deploy audit trail | parameters containing `password` are never logged |
| `jalur_controller.json` | topology and policy snapshots | device names / ports / links only |
| CSV export | ledger | **never includes passwords** (use the inventory file to back up credentials) |
| `backups/<device>/*.cfg` | config snapshots (for diffs) | **contains real configs, possibly confidential**: mind directory permissions, never commit |

- REST binds `127.0.0.1` by default (`JALUR_HOST`); docker compose exposes `:8000` / `:80` — set `JALUR_ADMIN_TOKEN` before exposing; `/api/apply` still requires `"confirm": true`
- SSH uses `AutoAddPolicy` by default (this is an intranet tool); tighten it in `lib/ssh_client.py`
- Inspection / scanning / deploying is **for authorised networks only** — see [SECURITY.md](SECURITY.md)

---

## 📁 Project layout

```
Jalur/
├─ src/jalur_web/               # FastAPI app: REST v2 + WS + static console mount + lifespan persistence
├─ web_frontend/                # browser console (vanilla JS + CSS, cathedral theme)
├─ src/jalur/
│  ├─ sdn/                      # controller kernel (events / graph / policy / store / southbound / REST v2)
│  ├─ lib/                      # pure logic: inventory, inspection, generation, math, intent, topology parsing
│  └─ paths.py                  # data-dir resolution (JALUR_DATA_DIR)
├─ templates/                   # 116 config templates + library.json
├─ tests/                       # 451 pytest cases
├─ docs/                        # API / web architecture / handover / screenshots / legacy/
└─ tools/                       # capture_web_screens, check_version, check_links, diagnose …
```

---

## 🛠️ Development

```bash
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]" -r requirements-web.txt   # Windows; .venv/bin/pip on Linux/macOS

pytest tests/ -q                       # 451 cases
ruff check src tests tools              # core lint rules
python tools/capture_web_screens.py    # re-shoot console screenshots (needs a running server)
```

Coding conventions live in [CONTRIBUTING.md](CONTRIBUTING.md): business logic in `lib/` (unit-testable),
HTTP / WebSocket layering in `src/jalur_web/` (routers thin, services hold orchestration).

---

## 🧪 Repo engineering

| Concern | Approach |
|---|---|
| Tests | `pytest` (451 cases); CI runs two OSes × two Pythons |
| Lint | `ruff check src tests tools` |
| Version consistency | `tools/check_version.py` (`__init__` / `pyproject` / top of `CHANGELOG`) |
| Doc health | `tools/check_links.py` (no dead relative links) + README size guard |
| Self-check | `tools/diagnose.py` (8 checks) or `GET /api/v2/health` |
| Screenshots | `tools/capture_web_screens.py` (system Edge, no browser download) |
| Data safety | runtime data / credentials / backups are all `.gitignore`d — none of it can enter the repo |

CI: `.github/workflows/ci.yml` (test matrix + doc-consistency jobs).

## 🗺️ Roadmap

- 云网融合方向与里程碑 → **[docs/ROADMAP_CLOUD_SDN.md](docs/ROADMAP_CLOUD_SDN.md)**

- [x] v3.9 console shell + topology canvas + event bus + policy compilation + southbound skeleton + REST v2
- [x] v3.17 troubleshooting timeline; v3.18 OpenFlow 1.3 flow_mod encoding + event sources / drift / audit
- [x] v3.19–3.29 (2026-11-02): unified list widget + lazy page construction (cold start −87%),
  timeline cross-linking, **config rollback** (auto-backup before restore, no retry on failure),
  template → policy loop, intent → OpenFlow flow plan, template engine conditionals/loops,
  **multi-token** (read-only scope + rotation + source audit), cancellable inspection,
  backup governance (zip / per-device retention / directory migration), settings expansion,
  OpenFlow TCP channel (os-ken optional), reverse-template from a live config (forced sanitisation)
- [x] v4.0.x (2026-11-05): config schema migration + frozen REST v4 contract + upgrade/API docs,
  repo engineering (CI on two OSes × two Pythons, version/link/README guards), first public release
- [x] v4.1–4.3 (2026-12-08): cloud-network convergence **M1 tenant resource model** +
  **M2 fabric orchestration** (role detection, cross-device plan, consistency checks),
  plus a unified visual baseline (hand-drawn sidebar icons, three-tier colour system)
- [x] v4.9 (2026-12-30): web console (FastAPI + vanilla JS) — REST v2 / WS / static mount / persistence
- [x] v5.0.0 (2026-12-31): **desktop exe retired** — server+web only; docs & screenshots refreshed
- [ ] RESTCONF write path + NETCONF `edit-config` (SONiC / cloud-network gear first)
- [ ] OpenFlow packet-in events (R5 already ships the transport; install os-ken to use flow push)

---

## 📄 License

[MIT](LICENSE) · by Yata-Datacom
