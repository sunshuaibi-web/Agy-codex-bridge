# Ask a local agent to install the bridge

Use a trusted checkout. Open its root in either client and paste one prompt.

> Install this local Antigravity ↔ Codex Bridge checkout for my Windows account. Inspect install.ps1, setup_bridge.py and the plugin template first. Verify Python 3.11+, native Codex and agy executables, and the bundled panel. Run .\install.ps1 -DryRun and summarize destinations without printing current config contents or secrets. If the plan affects only this plugin, its managed Codex MCP entry and private backups, proceed with .\install.ps1 and python doctor.py. Stop on conflicts or missing prerequisites. Keep both directions read-only. Do not register a task, enable warmups, elevate, publish, change unrelated settings or call a model. Report diagnostics, backup location, restart steps and how to uninstall.

## 中文提示词

> 请为当前 Windows 用户安装这个本地双向桥接仓库。先读 install.ps1、setup_bridge.py 和插件模板，核对 Python 3.11+、原生 Codex 和 agy 可执行文件、离线面板。执行 .\install.ps1 -DryRun，仅概述变更位置，不打印原配置或密钥。若仅涉及本插件、托管的 Codex MCP 配置项及本机备份，继续执行 .\install.ps1 和 python doctor.py。遇到冲突或缺少前置条件时停止。双向保持只读，不注册计划任务、预热、提权、发布、修改其他设置或调用模型。报告体检结果、备份位置、重启步骤与卸载方法。

## Acceptance

- Preview must not create registration files. Never bypass an ownership conflict by deleting the previous installation.
- The doctor should find both clients, the offline panel and the two registrations. A fresh database warning is expected. It does not check login or live inference.
- Restart both clients. Confirm `open_bridge_panel` in Antigravity and `ask_antigravity` in Codex. A real test requires permission and may use quota.
- To undo a managed install from the same checkout, run `.\uninstall.ps1 -DryRun` then `.\uninstall.ps1`. Retain private backups and history unless separately authorized to remove them.
