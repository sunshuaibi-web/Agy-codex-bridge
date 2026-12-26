# Agy Bridge

[简体中文](README.zh-CN.md) · [Install](#install) · [Offline demo](docs/index.html)

**Get a second opinion without pasting the whole thread.** Ask Codex to review a change from Antigravity, or send a test plan back for an independent check. Follow the reply in the sidebar and pick up the same topic tomorrow.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
  <img src="docs/images/hero-light.png" width="100%" alt="Get a second opinion without pasting the whole thread.">
</picture>

[Try the interactive demo](https://sunshuaibi-web.github.io/Agy-codex-bridge/) when Pages is enabled, or open `docs/index.html` locally. The demo runs offline with fictional data. The native panel is in Simplified Chinese.

## Did the retry enqueue a second job?

1. **Ask in read-only mode.** “The queue accepted a write, but the client timed out. Can a retry create a duplicate?” Use the current project and topic `retry-review`.
2. **Inspect the answer.** A new ID on each attempt can create two jobs. Expand the reply to see the suggested test.
3. **Challenge the fix.** Drag `high` to `ultra` if supported and press ✓. Ask for a test that drops the first acknowledgement, reuses the request ID, and checks both the job ID and the queue count. Then change the ID and expect a new job.

Saving sets the next turn’s preference without calling a model. The earlier reply still says `high`. The six slider positions depend on the live model catalog. Models that support persistent reasoning also show **∞**. Press ✓ to save it. Turn ∞ off to restore your previous level.

For native planning, call `ask_codex` with `collaboration_mode="plan"` and `access="read-only"`. Add `effort="persistent"` on supported models, or pass `goal` (and optional `goal_budget`) to activate native multi-turn `/goal` execution (`manage_codex_goal` pauses, resumes, or clears an active goal). Use `override_scope="turn"` for a one-time override of a pinned preference. The running job keeps its original permissions and time limits.

The speech bubble beside Stop sends a follow-up to the active turn without interrupting Plan, Persistent, or Goal mode (`steer_codex(job_id, message)`). When Codex asks a structured question (`requestUserInput`, `consult_antigravity`, or async questions), the bridge surfaces a `waiting_for_input` prompt immediately to Antigravity and the sidebar card—reply via `reply_codex_input` or directly in the panel to resume the exact same turn. See [mode and recovery limits](docs/architecture.md#native-codex-modes).

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/sidebar-dark.png">
  <img src="docs/images/sidebar-light.png" width="39%" alt="Review in the live panel">
</picture>
<img src="docs/images/demo-interaction.gif" width="51%" alt="Expand, change effort, save and check the previous label">
</p>

| Task | Manual handoff | Agy Bridge |
|---|---|---|
| Follow up | Select and paste context | Resume the native session for that direction |
| Verify a reply | Find the right window | Expand original messages with dates and recorded model labels |
| Return to a long task | Check each client | Track a job ID, inspect partial text and check recovery eligibility |

## What happens after two minutes?

By default the caller waits up to 120 seconds. If work continues, the bridge returns a job ID. Activity renews a 300-second idle timer. The separate 3,600-second safety limit keeps running. The example assumes immediate dispatch. A queued request can start waiting before the worker clocks start.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/lifecycle-dark.png">
  <img src="docs/images/lifecycle-light.png" width="100%" alt="Independent timeout clocks">
</picture>

<a id="install"></a>

## Installation

<details>
<summary><strong>PowerShell · recommended</strong></summary>

On Windows, sign in to both clients and open PowerShell at the checkout root. Use Python 3.11+, a native `codex.exe` with app-server, `agy.exe` and an Antigravity host supporting plugins and MCP Apps.

```powershell
.\install.ps1 -DryRun
.\install.ps1
python doctor.py
```

If PowerShell blocks scripts, keep your execution policy and use Python directly. This uses the bundled panel without rebuilding the frontend or registering a scheduled task.

```powershell
python setup_bridge.py --dry-run
python setup_bridge.py
python doctor.py
```

Restart both hosts. Ask Antigravity to **open the live bridge panel** and try this prompt in a non-sensitive project.

> Ask Codex in read-only mode to review the retry logic in this project. Use topic retry-review and the current project directory. Show the most serious failure case and one test. No edits.

In Codex, try “Ask Antigravity to read the test plan and identify one missing acceptance criterion. Use read-only access.” Real requests can consume quota.

 The installer uses the included offline HTML. To rebuild, install Node 22+ and npm and use `.\install.ps1 -RebuildUI`. A rebuild may download locked dependencies.

</details>

<details>
<summary><strong>Ask a local agent</strong></summary>

Use the [copyable instructions](docs/INSTALL_FOR_AGENTS.md). The agent can inspect the plan, run diagnostics and report conflicts.

</details>

<details>
<summary><strong>Manual plugin and MCP setup</strong></summary>

Back up both configs. Copy `plugin/plugin.json`, `agents/`, `rules/` and `skills/` from `plugin/` into `%USERPROFILE%\.gemini\config\plugins\codex-bridge\`. Merge the server from `plugin/mcp_config.template.json` into `mcp_config.json` there. Replace `<PYTHON>` and `<BRIDGE_MCP>` with absolute paths, JSON-escaping backslashes. Add the block below to `%USERPROFILE%\.codex\config.toml` (or `CODEX_HOME`). Replace placeholders with the same paths. Never duplicate a server. Run the doctor and restart.

```toml
[mcp_servers.antigravity_bridge]
command = '<PYTHON>'
args = ['-B', '-X', 'utf8', '-u', '<BRIDGE_MCP>', '--mode', 'antigravity']
startup_timeout_sec = 30
tool_timeout_sec = 180
```

</details>

The installer references this checkout in place. It backs up changed files under the private data directory and stops on unmanaged collisions. Use `.\uninstall.ps1 -DryRun` then `.\uninstall.ps1` before moving the checkout. History and backups remain. For manual installs remove only your own entries and plugin files.

<details>
<summary>Environment, diagnostics and tests</summary>


[config.example.json](config.example.json) lists optional **environment variables**. Set them for both clients before restart. The JSON is a reference, not automatically loaded.

| Variable | Default or purpose |
|---|---|
| `AGY_CODEX_BRIDGE_DATA_DIR` | `%LOCALAPPDATA%\agy-codex-bridge` including private `runtime/` |
| `AGY_CODEX_BRIDGE_DEFAULT_CWD` | `workspace/` inside that directory |
| `CODEX_CLI_PATH`, `AGY_CLI_PATH` | Absolute executable overrides. Otherwise PATH and supported Codex Desktop locations |
| `AGY_CODEX_BRIDGE_AGY_MODEL` | Default reverse model. Check `list_antigravity_models` for availability |
| `AGY_CODEX_BRIDGE_PROXY` | Inherit HTTP_PROXY, HTTPS_PROXY, ALL_PROXY and NO_PROXY by default. An explicit override retains NO_PROXY |
| `AGY_CODEX_BRIDGE_MODEL_PROVIDER` / `AGY_CODEX_BRIDGE_FORCED_LOGIN_METHOD` | Optional. Defaults to local Codex configuration. Arbitrary API keys are not forwarded |

`.\install.ps1 -InstallWakeupTask` additionally requests a current-user logon task. Automatic detection, daily warmup and AC sleep prevention start **off**. Check quota and wake settings in the panel before enabling. A warmup makes a real model call. You can run `python wakeup_daemon.py run` in the foreground instead.

Doctor checks files and access without starting clients. An uninitialized SQLite warning is normal on first use. If a thread is busy, release its other writer and retry the same topic. See [security and permission boundaries](SECURITY.md) before enabling writes.

```powershell
python -m unittest discover -s tests -v
```

The suite includes a real 120-second wait with a simulated backend. [MIT](LICENSE) · [Bundled dependency notices](ui/THIRD_PARTY_NOTICES.txt)

<details>
<summary>Build and browser checks</summary>

Run in ui/. Browser checks also require Playwright with Chromium or CHROME_PATH pointing to Chrome. A simulated MCP host supplies fictional data.

```powershell
npm ci --ignore-scripts
node build.mjs --site
node regression.mjs
node site/check.mjs
```

</details>

</details>

## Permissions and limits

- Both directions default to read-only. Grant write access only for a defined task. The persistent Codex app-server and reverse `agy` CLI retain separate sessions. Switching models may increase uncached input.
- Closing the panel leaves the backend running. Recovery preview does not send anything. For `needs_check`, inspect the original `request_id` and thread before taking action.
- Deleting a topic cancels its waiting reservations. A digest of each request ID prevents duplicate delivery for seven days.
- Optional 5h recovery requires a reset plus buffer, fresh readings for both windows, and thread and permission checks. A desktop queue uses its native settings. A quota reset alone never proves recovery.
- Windows keeps the bridge history locally. Signed-in clients still send inference requests to their providers. [Security](SECURITY.md) · [Architecture](docs/architecture.md) · [MIT](LICENSE)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/architecture-dark.png">
  <img src="docs/images/architecture-light.png" width="100%" alt="Two native sessions">
</picture>
