<h1 align="center">Antigravity ↔ Codex Bridge</h1>

<p align="center">两位 Agent，一条任务线。在同一个侧栏查看请求、回复和续跑进度。</p>
<p align="center">
  <img alt="bridge 2.1.0" src="https://img.shields.io/badge/bridge-2.1.0-35636A?style=flat-square&amp;labelColor=34363B">
  <img alt="platform Windows" src="https://img.shields.io/badge/platform-Windows-5B606A?style=flat-square&amp;labelColor=34363B">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-5B606A?style=flat-square&amp;labelColor=34363B">
  <img alt="license MIT" src="https://img.shields.io/badge/license-MIT-5B606A?style=flat-square&amp;labelColor=34363B">
</p>
<p align="center"><a href="README.md">English</a> &nbsp; · &nbsp; <a href="#start">快速开始</a> &nbsp; · &nbsp; <a href="#install">安装方式</a> &nbsp; · &nbsp; <a href="docs/architecture.md">架构</a> &nbsp; · &nbsp; <a href="SECURITY.md">安全</a></p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/images/hero-light.png">
    <img src="docs/images/hero-light.png" width="100%" alt="Antigravity 与 Codex 双向本地桥接">
  </picture>
</p>

<p align="center">
  <a href="https://sunshuaibi-web.github.io/Agy-codex-bridge/"><strong>打开交互演示</strong></a>
  <br><sub>启用 GitHub Pages 后可访问，也可直接在本机打开 docs/index.html。</sub>
</p>

<a id="start"></a>

## 快速开始

在 Windows 上登录两端客户端，从仓库根目录打开普通 PowerShell。需要 Python 3.11+、支持 app-server 的原生 `codex.exe`、`agy.exe` 和支持插件与 MCP Apps 的 Antigravity。

```powershell
.\install.ps1 -DryRun
.\install.ps1
python doctor.py
```

重启两端客户端，让 Antigravity **打开双 Agent 实时对话面板**。在不含敏感信息的项目里试一轮。

> 请让 Codex 只读审阅当前项目的重试逻辑。使用当前项目目录和主题 retry-review，给出影响最大的失败场景及一个验证测试，不改文件。

也可以从 Codex 发起反向任务，例如“请让 Antigravity 只读检查测试计划，指出一条遗漏的验收条件”。真实请求可能消耗额度。

## 在同一主题里切换模型

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/sidebar-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/images/sidebar-light.png">
    <img src="docs/images/sidebar-light.png" width="44%" alt="实时侧栏与虚构审阅示例">
  </picture>
  <img src="docs/images/demo-interaction.gif" width="46%" alt="切换档位、保存、流式输出和复制代码">
</p>

展开主题或模型搜索框，按方向键选择，按 Esc 返回。点亮信号柱后用 ✓ 保存，下一轮生效。已完成的回复保留原模型和档位。

<p align="center"><img src="docs/images/popovers-dark.png" width="100%" alt="主题、模型与六档思考强度"></p>


图中为虚构审阅示例。双方默认只读，点击时间线上的消息可展开正文。

## 一个主题保留哪些信息

| 能力 | 手工复制粘贴 | 每次新启 CLI 且不保存会话 ID | 本桥接 |
|---|---|---|---|
| 续聊上下文 | 手动选择片段 | 重新传入 | 双向各自保留原生会话 |
| 查看进度 | 切换窗口 | 终端输出 | 可折叠实时面板 |
| 权限选择 | 分别设置 | 每次调用设置 | 双向默认只读 |
| 长任务 | 手动跟进 | 取决于包装脚本 | 后台状态、取消与部分正文 |
| 限额恢复 | 手动 | 另配调度 | 可选、带校验的续跑 |

线程复用有利于保留上下文。提示缓存由服务端决定，不承诺命中比例或费用降幅。

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/architecture-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/images/architecture-light.png">
    <img src="docs/images/architecture-light.png" width="100%" alt="双向独立会话与本地存储">
  </picture>
</p>

## 长任务如何接续

前台等待与任务执行可以重叠。图示为立即派发的默认情形。排队时，120 秒按调用等待计算，空闲和墙钟限制从实际执行开始计时。

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/lifecycle-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/images/lifecycle-light.png">
    <img src="docs/images/lifecycle-light.png" width="100%" alt="后台交接、空闲超时与可选续跑">
  </picture>
</p>

- **持久线程与免提权运行**。正向常驻 `codex app-server`，Windows 使用 unelevated 沙箱，正常运行无需 UAC 提权。反向通过 `agy` 续接原生会话。相同工作目录和主题延续上下文，传入窗口 ID 可防止主题措辞漂移导致误开线程。
- **可折叠实时侧栏**。双方历史消息默认折叠，正在输出的回复自动展开，手动收起后保持。支持 Markdown、复制代码、内联改名、耗时与活跃心跳。
- **按主题切换模型和思考强度**。面板保存偏好不发起模型调用，下轮生效。按目标模型能力过滤 `low / medium / high / xhigh / max / ultra` 六档。历史标签随轮次固定。切换模型可能增加未缓存输入。
- **活跃空闲看门狗**。120 秒交接后可用任务 ID 查询。持续收到思考状态、工具或正文事件就刷新 300 秒空闲计时。完全静默仍可能超时，默认安全上限为一小时。中断后保留已收到的公开正文。
- **自选额度恢复**。查看 5h 和 7d 窗口。打开自动检测后，可尝试续跑符合条件的 5h 中断任务。历史或权限无法核实时可能拒绝投递。
- **科研与工程透明协作**。允许双方提出竞争假说、质疑证据、说明分歧并提出关键验证。执行任务围绕验收条件收敛。

> 桥接本身在本机运行，不收集遥测。已登录的客户端仍会向模型服务商发送推理请求。

<a id="install"></a>

## 安装方式

<details>
<summary><strong>PowerShell 一键安装（推荐）</strong></summary>

执行开头三条命令。默认直接使用仓库内离线 HTML。若需重建，安装 Node 22+ 和 npm 后执行 `.\install.ps1 -RebuildUI`，可能下载锁定版本的依赖。

</details>

<details>
<summary><strong>委托本机 Agent 安装</strong></summary>

复制[安装提示词](docs/INSTALL_FOR_AGENTS.md)，让本机 Agent 核对环境、预览变更、安装并报告诊断结果。

</details>

<details>
<summary><strong>手动安装插件与配置 MCP</strong></summary>

先备份两端配置。将 `plugin/` 下的 `plugin.json`、`agents/`、`rules/`、`skills/` 放入 `%USERPROFILE%\.gemini\config\plugins\codex-bridge\`。把 `plugin/mcp_config.template.json` 内的服务器项合并到该目录的 `mcp_config.json`，将 `<PYTHON>` 和 `<BRIDGE_MCP>` 替换为 Python 与仓库内 `bridge_mcp.py` 的绝对路径，注意 JSON 反斜杠转义。再将下段合并到 `%USERPROFILE%\.codex\config.toml` 或 `CODEX_HOME` 下的同名文件，替换同样的占位符。避免重复注册。运行体检并重启。

```toml
[mcp_servers.antigravity_bridge]
command = '<PYTHON>'
args = ['-B', '-X', 'utf8', '-u', '<BRIDGE_MCP>', '--mode', 'antigravity']
startup_timeout_sec = 30
tool_timeout_sec = 180
```

</details>

安装器直接引用当前仓库。修改前在本机数据目录备份原文件，遇到同名未托管配置会停止。移动仓库前执行 `.\uninstall.ps1 -DryRun` 预览，再执行 `.\uninstall.ps1`。历史数据和备份保留。手动安装时请仅移除自己添加的配置和插件文件。

## 配置与体检

[config.example.json](config.example.json) 列出可选**环境变量**，供两端客户端启动前设置。程序不会自动读取这个示例文件。

| 环境变量 | 默认值或用途 |
|---|---|
| `AGY_CODEX_BRIDGE_DATA_DIR` | `%LOCALAPPDATA%\agy-codex-bridge`，下含私有 `runtime/` |
| `AGY_CODEX_BRIDGE_DEFAULT_CWD` | 上述目录下的 `workspace/` |
| `CODEX_CLI_PATH`、`AGY_CLI_PATH` | 可指定可执行文件绝对路径，默认查找 PATH 和支持的 Codex Desktop 安装位置 |
| `AGY_CODEX_BRIDGE_AGY_MODEL` | 反向默认模型，可用 `list_antigravity_models` 核对可用性 |
| `AGY_CODEX_BRIDGE_PROXY` | 默认不指定代理。仅使用可信且地址中不含凭据的代理 |

可选执行 `.\install.ps1 -InstallWakeupTask` 注册当前用户登录任务。自动检测、每日预热和接电防休眠均默认关闭，在额度与唤醒页分别开启。预热会真实调用模型。也可以前台运行 `python wakeup_daemon.py run`。

体检只读检查文件与基础访问权限，不启动模型客户端。首次使用时 SQLite 尚未初始化的警告属正常现象。遇到线程写锁，请释放其他客户端的占用，再沿用原主题重试。授权写入前请阅读[安全边界](SECURITY.md)。

```powershell
python -m unittest discover -s tests -v
```

测试使用模拟后端，包含实际等待 120 秒的后台交接用例。[MIT 许可](LICENSE) · [面板依赖声明](ui/THIRD_PARTY_NOTICES.txt)

<details>
<summary>构建与浏览器回归</summary>

在 ui 目录运行。浏览器测试另需本机 Playwright 与 Chromium，也可设置 CHROME_PATH 指向 Chrome。测试通过模拟 MCP 宿主提供虚构数据。

```powershell
npm ci --ignore-scripts
node build.mjs --site
node regression.mjs
node site/check.mjs
```

</details>
