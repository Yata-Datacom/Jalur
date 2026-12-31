# 交接文档：v4.9.0 界面多语言（中 / English / Bahasa Melayu）

> 写于 2026-12-09，HEAD `0f06c70`。读这一份就能接着干，不用翻聊天记录。

## 1. 快照

| 项 | 状态 |
|---|---|
| 版本 | **4.9.0**（`src/jalur/__init__.py` + `pyproject.toml`，CI 会比对两者） |
| 分支 / HEAD | `main` / `0f06c70` |
| 与远端 | **领先 `origin/main` 2 个提交，落后 0** —— 等用户推送 |
| 工作树 | 干净（0 改动） |
| 构建产物 | `dist/Jalur/Jalur.exe`，6,853,751 字节，2026-12-09 12:47 构建；窗口标题实测 `Jalur SDN Console v4.9.0` |
| 测试 | **584 passed, 2 skipped** |
| 文档截图 | `docs/screenshots/` 共 32 个 PNG（30 张页面深/浅 + `onboarding.png` + `icons.png`），**只有中文界面** |

## 2. 本轮做了什么

界面从"只有中文"变成三语言，且带**硬门禁**，以后不会悄悄退回去。

**运行时**（`src/jalur/i18n/`）
- `LANGUAGES = {zh, en, ms}`、`DEFAULT_LANGUAGE = "zh"`、`FALLBACK_LANGUAGES = ("en", "zh")`
- `I18n` 类 + 模块级 `tr(key, **fmt)` / `trf(template, *args, **fmt)` / `set_language` / `get_language` / `missing_keys`
- **键 = 中文原文**：改中文不会让键失效，漏了哪句一眼可辨
- 缺译文 → 退回原文并记缺失键（界面永不空白）；未知语言 → 抛 `ValueError`（不猜）
- **中文不参与回退链**（本轮修的 bug）：原先中文界面会回退到英文，现在中文永远显示中文

**译表**：`en.py` / `ms.py` **各 865 条，100% 覆盖全部界面文案键**（含引导说明、报错解释等长段落）。

**界面接线**（`src/jalur/app.py`）：顶栏 🌐 菜单（`mb_lang`）+ `apply_language()` 重建顶栏/主区/当前页 + 写 `jalur_settings.json` 的 `ui_language`（`lib/settings.py` DEFAULTS 已加）。

**工具链**（`tools/`）
- `i18n_keys.py`：收集界面真正会出现的文案键（含模块级数据）
- `i18n_extract.py`：AST 扫描漏包 `tr()` 的中文文案，`--fix` 自动包
- `i18n_check.py`：逐语言覆盖率，缺译/空译 → 退出码 1

**CI**（`.github/workflows/ci.yml`）新增两道门禁：en/ms 覆盖率必须 100%；新加中文文案忘了包 `tr()` 直接红。

**顺带修的漏译**：`pages/help.py` 的 `SHORTCUTS` 改为渲染时 `tr(what)`，F5 / Ctrl+H / Ctrl+1…9 / Esc 等补齐 en + ms。

**文档与版本**：CHANGELOG 新增 `[4.9.0]`；README / README.zh-CN 徽章 565 → **584**、新增三语言说明；USER_GUIDE（双语）新增「11.1 界面语言」；ARCHITECTURE 模块表加 `i18n/` 行；ROADMAP 第 4 节写明 S2 Web 控制面复用同一套译表。

## 3. 怎么验证的（都是实跑）

- 全量 `python -m pytest tests/ -v -p no:cacheprovider` → **584 passed, 2 skipped**，无 warnings summary
- `tools/check_version.py` → 版本一致 4.9.0
- `tools/check_links.py` → OK（**26** 个 Markdown，含本次新增的 2 份交接文档，无死链）
- `tools/check_readme.py` → README OK（17508 字符，最长行 274）
- `tools/i18n_check.py` → en 865/865、ms 865/865，「多语言门禁通过。」
- `tools/i18n_extract.py` → 「所有中文文案都已包。」
- `tools/capture_screens.py` → 31 张成功、0 失败（`PrintWindow`，不抓整屏）
- `python -m PyInstaller Jalur-onedir.spec --noconfirm --clean` → exe 产出并实测标题

## 4. 没验证 / 已知缺口

- **ruff 本机仍装不上**（PyPI 下载受阻），本次**未本地运行 ruff**，按 E4/E7/E9/F 人工核对，依赖 CI
- **多语言只覆盖界面层**：`i18n_keys.py` 的 `UI_FILES` 只有 `app.py` / `widgets.py` / `theme.py` / `pages/*`。`lib/`、`sdn/`、REST 返回消息、CLI 输出、日志**仍是中文**
- **截图只有中文**：`capture_screens.py` 目前没有 `--lang`
- **译文未经母语者审校**：en/ms 由 Agent 撰写，马来语术语（VRF / VNI / 巡检 / 预演等）可能与当地习惯不一致
- 路线图既有缺口（不是本轮引入）：M2 生成的命令**未在真机验证**；云侧适配器**未在真集群验证**；OpenFlow 真实下发需 `os-ken`

## 5. 下一步建议（按优先级）

1. **推送**（用户侧）：`git push origin main`。两个提交 `87efab4`（i18n 核心）+ `0f06c70`（译表与门禁）。
2. **译文母语审校**（低成本、高收益，尤其 ms）：把 `en.py` / `ms.py` 导出成 CSV 给同事改，改完导回；`i18n_check.py` 会守住覆盖率。
3. **截图多语言**：给 `tools/capture_screens.py` 加 `--lang`，至少补一套英文截图，README 英文段落才有图可用。
4. **决定服务端文案的语言**（S2 Web 控制面的前置决策）：REST 错误消息 / CLI 输出要不要进 i18n。界面已翻译而服务端报错仍是中文，Web 端会半中半英。
5. **M4 遥测闭环**（路线图写明的验收标准）：拿真实 VNI 表 / 路由表验证"租户 A 到云 VPC 可达"——**配置对 ≠ 可达**，这一步不做，云侧可达性永远只能靠人验。
6. **S1 `jalur serve`**（headless 入口）→ **S2 Web 单页**：内核（`ControllerStore` / `EventBus` / `PolicyCompiler` / `IntentLifecycle`）已能脱离 Tk 独立跑；Web 端直接复用 `src/jalur/i18n/` 译表。
7. **本地 ruff**：换镜像源或 vendor 一份，别长期只靠 CI 兜底。

## 6. 常用命令（PowerShell 5.1，没有 `&&`）

```powershell
cd E:/minimax_workspace/jalur
python -m pytest tests/ -v -p no:cacheprovider 2>&1 | Select-Object -Last 4
python tools/check_version.py; python tools/check_links.py; python tools/check_readme.py
python tools/i18n_check.py          # 覆盖率门禁（缺译文退出码 1）
python tools/i18n_extract.py        # 报告漏包 tr()（当前 0）
python tools/i18n_extract.py --fix  # 自动包 tr()/trf()
python tools/capture_screens.py     # 重刷文档截图
python -m PyInstaller Jalur-onedir.spec --noconfirm --clean   # 约 60 秒
git -C E:/minimax_workspace/jalur status --short
```

## 7. 踩过的坑（省时间）

- `ast` 的 `col_offset` / `end_col_offset` 是 **UTF-8 字节偏移**；批量替换必须**从后往前**
- 键里可能含**真实换行**；按行 dump 会打乱顺序，必须用 `repr()` 落盘再配对
- 模块级数据可能是 `AnnAssign`（`SKINS: dict = {...}`），只扫 `ast.Assign` 会整批漏收
- `tools.write` 传空内容会**清空文件**；追加内容用 `tools.edit` 锚定已有唯一文本
- 并行对同一文件发多个 `tools.edit`，后面的可能因文件已变而失败，需重试
- 长命令（PyInstaller、截图、全量 pytest）用 `run_in_background` 或 `timeout_ms`
- 读中文源码用 `tools.read`（UTF-8），**不要**用 `Get-Content`（控制台 GBK 乱码）
- 截图一律走 `PrintWindow`，**禁止** `ImageGrab` 抓整屏（会拍进别的窗口）
- `pyproject.toml` 的 `addopts` 已经带 `-q`：**再传一次 `-q` 会变成 `-qq`，汇总行（`584 passed`）直接消失**，别以为没跑完；用 `python -m pytest tests/` 就够
- 读 pytest 输出别用 `Select-String 'passed'` 过滤（缓冲后可能一行都匹配不到），用 `Select-Object -Last 3`

## 8. 文件地图

| 路径 | 作用 |
|---|---|
| `src/jalur/i18n/__init__.py` | 运行时：语言注册表、`tr` / `trf`、回退与缺失记录 |
| `src/jalur/i18n/en.py`、`ms.py` | 译表（各 865 条，键 = 中文原文） |
| `src/jalur/app.py` | 顶栏 🌐 菜单、`apply_language()`（约 460 行）、启动读 `ui_language`（约 120 行） |
| `src/jalur/pages/help.py` | `STEPS` / `SHORTCUTS`（渲染时翻译） |
| `tools/i18n_keys.py`、`i18n_extract.py`、`i18n_check.py` | 键收集 / 漏包扫描 / 覆盖率门禁 |
| `tests/test_i18n.py` | 19 项（含 1 项 GUI 冒烟：运行时切语言重建外壳） |
| `.github/workflows/ci.yml` | 两道多语言门禁 |
| `CHANGELOG.md`、`README*.md`、`docs/USER_GUIDE*.md`、`docs/ARCHITECTURE.md`、`docs/ROADMAP_CLOUD_SDN.md` | 本轮同步更新的文档 |

## 9. 关键决策（沿用，别推翻）

- **键 = 中文原文**，不是语义 ID
- **切换语言 = 重建外壳与当前页**，不逐 widget 换文案
- **模块级文案不包 `tr()`**（import 时求值会冻结语言），改在渲染处翻译
- **中文不参与回退链**：中文是原文语言
- **覆盖率做成硬门禁**：en/ms 必须 100%
- **提交方式**：Agent 本地提交，用户用另一个 agent 推送
