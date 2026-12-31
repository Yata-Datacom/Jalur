# 贡献指南（Contributing to Jalur）

感谢关注 Jalur！欢迎 Issue 与 PR。

## 开发环境

```bash
git clone https://github.com/Yata-Datacom/Jalur.git
cd Jalur
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]" -r requirements-web.txt   # Windows；Linux/macOS 用 .venv/bin/pip
```

`[dev]` 附加依赖：pytest / ruff（定义在 `pyproject.toml` 的
`[project.optional-dependencies]`）；Web 运行时依赖见 `requirements-web.txt`。

## 常用命令

```bash
jalur                          # 启动 Web 服务（API + 控制台 + WS，默认 :8000）
pytest tests/ -q               # 全量测试
ruff check src tests tools     # 核心规则 lint
python tools/capture_web_screens.py   # 重出控制台截图（需服务在跑）
```

## 提交规范

- 提交信息：`feat: ...` / `fix: ...` / `docs: ...` / `perf: ...` / `refactor: ...`
- 破坏性改动加 `!`（如 `feat!:`）并在 CHANGELOG 里写清迁移方式
- 每个 PR 保持单一主题；UI 改动请附前后截图

## 代码约定

- **业务与接口分层**：业务逻辑放 `src/jalur/lib/` 与 `src/jalur/sdn/`
  （纯函数优先，可单测）；HTTP / WS 编排放 `src/jalur_web/services/`，路由只做薄壳
- **控制器内核**（`sdn/`）只通过 `SouthboundAdapter` 契约碰设备；
  新增协议 = 新增一个适配器 + 在 `southbound/__init__.py` 注册一行
- **南向骨架必须先声明能力再实现**：没实现的路径要抛 `UnsupportedOperation`，
  绝不能静默返回空结果（上层会误判"下发成功"）
- **颜色/间距/字号跟随 `web_frontend/css/style.css` 的变量**，组件内禁止散落硬编码值
- **状态色语义**：success=稳定/完成，warning=降级/待复核，danger=阻断/失败；
  状态必须同时有文字标签，不能只靠颜色
- 每个公开函数写 docstring（参数/返回/异常）；易错逻辑加行内注释说明"为什么"
- 新功能必须带测试；修复 bug 先写复现测试再修

## 测试约定

- 测试**绝不写仓库真实数据目录**（`conftest.isolated_data` 会把数据目录重定向到 tmp）
- 凭据一律使用虚构数据（192.0.2.x 文档网段 / `Demo@123`）
- Web 接口测试用 FastAPI `TestClient` + 临时 `JALUR_DATA_DIR`，别连真机

## 模板库贡献

在 `templates/cli/<场景>/<厂商>.cfg` 添加模板，并在 `templates/library.json`
登记（name/desc/vars）。要求：用占位值渲染**零残留**（CI 会校验）。

## 交接文档

每次任务完成后写一份接手文档：`docs/handover/HANDOVER-<版本号或日期>-<主题>.md`
（一次任务一份，不覆盖旧文件），并更新 `docs/HANDOVER.md` 的「最新一份」指针。
内容至少包含：做了什么、怎么验证的（实跑命令与结果）、什么没验证、下一步建议。
索引与完整约定见 [docs/HANDOVER.md](docs/HANDOVER.md)。

## 发布流程

1. 更新 `src/jalur/__init__.py` 与 `pyproject.toml` 的版本号（CI 会比对）
2. 在 `CHANGELOG.md` 顶部加与版本号一致的条目（CI 会检查）
3. 打 tag：`git tag v5.0.0 && git push origin v5.0.0`
4. CI 全绿后发布 Release（附 `docker compose` 部署说明与截图）
