# Agy Bridge

[English](README.md) · [安装](#install) · [离线演示](docs/index.html)

**让另一个 Agent 复核，不用再搬运整段对话。** 在 Antigravity 里请 Codex 复核改动，也可以从 Codex 把测试计划交给 Antigravity 挑错。侧栏显示双方原话，明天回到原主题还能接着问。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
  <img src="docs/images/hero-light.png" width="100%" alt="让另一个 Agent 复核，不用再搬运整段对话。">
</picture>

开启 Pages 后可[在线试用](https://sunshuaibi-web.github.io/Agy-codex-bridge/)，也可直接用浏览器打开本地 `docs/index.html`。示例使用虚构数据，全程离线。官网支持中英切换，面板使用简体中文。

## 回执丢了，重试会不会重复入队？

1. **发起只读复核。** 在当前项目用主题 `retry-review` 追问“服务端已完成写入，客户端却超时，重试会不会创建两个任务？”
2. **展开原始答复。** 如果每次重试都生成新标识，队列可能多出一条记录。展开卡片查看建议的回归测试。
3. **把结论变成验收条件。** 在支持相应档位的模型上从 `high` 拖到 `ultra`，点 ✓。请它模拟第一次回执丢失，用原请求标识重试，核对任务 ID 相同且队列只有一条记录。再换新标识，确认新任务仍能入队。

保存只设置下轮偏好，不发起模型调用。旧回复仍标记 `high`。六档滑块按模型能力开放。支持持续推理的模型会额外显示 **∞**，点 ✓ 保存，关闭 ∞ 可恢复上一档。

原生规划可在 `ask_codex` 传入 `collaboration_mode="plan"` 和 `access="read-only"`。支持的模型可同时指定 `effort="persistent"`，或传入 `goal`（及可选 `goal_budget`）开启原生多轮 `/goal` 模式（可通过 `manage_codex_goal` 暂停、恢复或清除）。只想本轮覆盖已固定的偏好时，传 `override_scope="turn"`。原有权限与超时上限继续生效。

点停止按钮旁的对话图标，可在不中断 Plan / Persistent / Goal 模式的前提下向当前回合补充指令（或由原桥接进程调用 `steer_codex(job_id, message)`）。当 Codex 中途发起原生反问、动态咨询 `consult_antigravity` 或异步提问时，桥接会立刻进入 `waiting_for_input` 并同步推送到当前 Antigravity 与右侧面板，通过 `reply_codex_input` 或面板卡片回复即可原回合无缝续跑，详见[模式与恢复边界](docs/architecture.md#native-codex-modes)。

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/sidebar-dark.png">
  <img src="docs/images/sidebar-light.png" width="39%" alt="侧栏中的重试复核">
</picture>
<img src="docs/images/demo-interaction.gif" width="51%" alt="展开答复、调档、保存、核对旧标签">
</p>

| 场景 | 手动交接 | Agy Bridge |
|---|---|---|
| 追问 | 重新挑选、粘贴上下文 | 按方向续接各自的原生会话 |
| 核对回复 | 切窗口找原文 | 展开带日期、已记录模型与档位的原始消息 |
| 回到长任务 | 分别查看两端状态 | 凭任务 ID 跟踪、查看部分正文和续跑条件 |

## 两分钟后，任务还在跑吗？

默认等待 120 秒后，尚未结束的任务返回任务 ID。每次活跃事件刷新 300 秒空闲计时，独立的 3,600 秒总时限持续计时。图示假设立即派发，排队时调用方可能先开始等待。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/lifecycle-dark.png">
  <img src="docs/images/lifecycle-light.png" width="100%" alt="三个并行计时器">
</picture>

<a id="install"></a>

## 安装方式

<details>
<summary><strong>PowerShell 一键安装（推荐）</strong></summary>

在 Windows 上登录两端客户端，从仓库根目录打开普通 PowerShell。需要 Python 3.11+、支持 app-server 的原生 `codex.exe`、`agy.exe` 和支持插件与 MCP Apps 的 Antigravity。

```powershell
.\install.ps1 -DryRun
.\install.ps1
python doctor.py
```

若 PowerShell 限制运行脚本，无需更改执行策略。直接使用下列 Python 入口，复用仓库内置面板，不编译前端、不注册计划任务。

```powershell
python setup_bridge.py --dry-run
python setup_bridge.py
python doctor.py
```

重启两端客户端，让 Antigravity **打开双 Agent 实时对话面板**。在不含敏感信息的项目里试一轮。

> 请让 Codex 只读审阅当前项目的重试逻辑。使用当前项目目录和主题 retry-review，给出影响最大的失败场景及一个验证测试，不改文件。

也可以从 Codex 发起反向任务，例如“请让 Antigravity 只读检查测试计划，指出一条遗漏的验收条件”。真实请求可能消耗额度。

默认直接使用仓库内离线 HTML。若需重建，安装 Node 22+ 和 npm 后执行 `.\install.ps1 -RebuildUI`，可能下载锁定版本的依赖。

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

<details>
<summary>环境变量、体检与测试</summary>


[config.example.json](config.example.json) 列出可选**环境变量**，供两端客户端启动前设置。程序不会自动读取这个示例文件。

| 环境变量 | 默认值或用途 |
|---|---|
| `AGY_CODEX_BRIDGE_DATA_DIR` | `%LOCALAPPDATA%\agy-codex-bridge`，下含私有 `runtime/` |
| `AGY_CODEX_BRIDGE_DEFAULT_CWD` | 上述目录下的 `workspace/` |
| `CODEX_CLI_PATH`、`AGY_CLI_PATH` | 可指定可执行文件绝对路径，默认查找 PATH 和支持的 Codex Desktop 安装位置 |
| `AGY_CODEX_BRIDGE_AGY_MODEL` | 反向默认模型，可用 `list_antigravity_models` 核对可用性 |
| `AGY_CODEX_BRIDGE_PROXY` | 默认沿用进程已有的 HTTP_PROXY、HTTPS_PROXY、ALL_PROXY、NO_PROXY 环境变量。指定代理后仍保留 NO_PROXY |
| `AGY_CODEX_BRIDGE_MODEL_PROVIDER` / `AGY_CODEX_BRIDGE_FORCED_LOGIN_METHOD` | 可选，默认沿用 Codex 本机配置。桥接不会转发任意 API 密钥 |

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

</details>

## 权限与边界

- 双向默认只读，按任务显式授权写入。正向常驻 Codex app-server 和反向 `agy` CLI 分别保留原生会话。跨模型切换可能增加未缓存输入。
- 隐藏面板后后台任务照常运行。续跑预览不会发起投递。遇到 `needs_check`，先核对原 `request_id` 和原线程。
- 删除会话会取消对应的待执行预约。请求 ID 的摘要用于防止重复投递，有效期 7 天。
- 可选 5h 续跑须经过重置和缓冲、双窗口新鲜额度、线程及权限核验。桌面队列使用原生设置。倒计时归零仍需重读额度。
- 桥接历史留在本机。已登录的客户端仍会向服务商发送推理请求。[安全说明](SECURITY.md) · [架构](docs/architecture.md) · [MIT 许可](LICENSE)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/architecture-dark.png">
  <img src="docs/images/architecture-light.png" width="100%" alt="双向独立会话">
</picture>
