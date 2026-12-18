# Antigravity ↔ Codex Bridge

[简体中文](README.zh-CN.md) · [Agent installer](docs/INSTALL_FOR_AGENTS.md) · [Architecture](docs/architecture.md) · [Security](SECURITY.md)

**Ask for a second opinion without copying the conversation.** Either agent can open a topic, challenge an assumption or hand off a scoped change. Follow progress in Antigravity, stop a turn and pick up from the last public output.

![Bidirectional local MCP architecture](docs/images/hero-architecture.png)

Windows · v2.1.0 · Python 3.11+ · MIT · Independent community project

The bridge runs locally over stdio and SQLite with no bridge telemetry. Model requests still go through your signed-in clients to their providers. The panel currently uses Simplified Chinese.

## First review in three steps

Install and sign in to Codex and Antigravity. You need a native `codex.exe` supporting app-server, `agy.exe` and an Antigravity host with native plugin and MCP Apps support. Keep this checkout in a trusted, user-writable location. Run from its root in a normal PowerShell window.

```powershell
.\install.ps1 -DryRun
.\install.ps1
python doctor.py
```

Restart both hosts. Ask Antigravity to **open the live bridge panel** and try this prompt in a non-sensitive project.

> Ask Codex in read-only mode to review the retry logic in this project. Use topic retry-review and the current project directory. Show the most serious failure case and one test. No edits.

In Codex, try “Ask Antigravity to read the test plan and identify one missing acceptance criterion. Use read-only access.” Real requests can consume quota.

## Why use the bridge?

- **Persistent sessions.** The forward path keeps `codex app-server` alive with the Windows unelevated sandbox. The reverse path uses `agy` with a native conversation ID. A topic and project directory identify follow-ups. An optional window ID protects against topic drift.
- **Live review.** Both sides start collapsed. The active reply streams open until you collapse it. Inspect Markdown, copy code, rename a topic and see quota windows, duration and activity.
- **Per-turn choices.** Pin the next Codex model and effort without sending a prompt. The catalog filters `low / medium / high / xhigh / max / ultra` by model. Recorded labels stay with their turn. Switching models may increase uncached input.
- **Long tasks.** A 120-second handoff returns a job ID. Progress renews the 300-second idle timer. A silent model can time out, and the default one-hour safety limit still applies. Public partial text survives interruption.
- **Opt-in recovery.** Inspect 5h and 7d windows. Enable automatic detection separately for eligible 5h interruptions. Unknown history or permission changes can prevent resumption.
- **Independent judgment.** The included rules ask reviewers to explain disagreements, separate evidence from conjecture and propose a discriminating check.

![Activity, panel, model controls and quota recovery](docs/images/workflow-highlights.png)

### What changes compared with common workflows?

These are workflow examples, not benchmarks of named products.

| Capability | Manual copy/paste | Fresh CLI process per request, no saved ID | This bridge |
|---|---|---|---|
| Follow-up context | User chooses excerpts | Resend context | Native session per direction |
| Visible progress | Switch windows | Terminal output | Collapsible live panel |
| Permission selection | Per client | Per invocation | Read-only default in both directions |
| Long jobs | Watch manually | Depends on wrapper | Background status, cancellation, partial text |
| Quota recovery | Manual | External scheduler | Optional guarded retry |

Thread reuse can help provider caching. No cache hit rate or cost reduction is guaranteed.

![Light and dark panel with synthetic review data](docs/images/sidebar-panel-preview.png)

## Three installation options

1. **PowerShell** uses the three commands above. The installer uses the included offline HTML. To rebuild, install Node 22+ and npm and use `.\install.ps1 -RebuildUI`. A rebuild may download locked dependencies.
2. **Ask your agent** with the [copyable instructions](docs/INSTALL_FOR_AGENTS.md). The agent can inspect the plan, run diagnostics and report conflicts.
3. **Manual**. Back up both configs. Copy `plugin/plugin.json`, `agents/`, `rules/` and `skills/` from `plugin/` into `%USERPROFILE%\.gemini\config\plugins\codex-bridge\`. Merge the server from `plugin/mcp_config.template.json` into `mcp_config.json` there. Replace `<PYTHON>` and `<BRIDGE_MCP>` with absolute paths, JSON-escaping backslashes. Add the block below to `%USERPROFILE%\.codex\config.toml` (or `CODEX_HOME`). Replace placeholders with the same paths. Never duplicate a server. Run the doctor and restart.

```toml
[mcp_servers.antigravity_bridge]
command = '<PYTHON>'
args = ['-B', '-X', 'utf8', '-u', '<BRIDGE_MCP>', '--mode', 'antigravity']
startup_timeout_sec = 30
tool_timeout_sec = 180
```

The installer references this checkout in place. It backs up changed files under the private data directory and stops on unmanaged collisions. Use `.\uninstall.ps1 -DryRun` then `.\uninstall.ps1` before moving the checkout. History and backups remain. For manual installs remove only your own entries and plugin files.

## Settings and checks

[config.example.json](config.example.json) lists optional **environment variables**. Set them for both clients before restart. The JSON is a reference, not automatically loaded.

| Variable | Default or purpose |
|---|---|
| `AGY_CODEX_BRIDGE_DATA_DIR` | `%LOCALAPPDATA%\agy-codex-bridge` including private `runtime/` |
| `AGY_CODEX_BRIDGE_DEFAULT_CWD` | `workspace/` inside that directory |
| `CODEX_CLI_PATH`, `AGY_CLI_PATH` | Absolute executable overrides. Otherwise PATH and supported Codex Desktop locations |
| `AGY_CODEX_BRIDGE_AGY_MODEL` | Default reverse model. Check `list_antigravity_models` for availability |
| `AGY_CODEX_BRIDGE_PROXY` | No proxy by default. Use a trusted proxy without embedded credentials |

`.\install.ps1 -InstallWakeupTask` additionally requests a current-user logon task. Automatic detection, daily warmup and AC sleep prevention start **off**. Check quota and wake settings in the panel before enabling. A warmup makes a real model call. You can run `python wakeup_daemon.py run` in the foreground instead.

Doctor checks files and access without starting clients. An uninitialized SQLite warning is normal on first use. If a thread is busy, release its other writer and retry the same topic. See [security and permission boundaries](SECURITY.md) before enabling writes.

```powershell
python -m unittest discover -s tests -v
```

The suite includes a real 120-second wait with a simulated backend. [MIT](LICENSE) · [Bundled dependency notices](ui/THIRD_PARTY_NOTICES.txt)
