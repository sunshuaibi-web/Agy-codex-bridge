<h1 align="center">Antigravity ↔ Codex Bridge</h1>

<p align="center">Two agents. One thread. Review requests, replies and retries in one live sidebar.</p>
<p align="center">
  <img alt="bridge 2.1.0" src="https://img.shields.io/badge/bridge-2.1.0-35636A?style=flat-square&amp;labelColor=34363B">
  <img alt="platform Windows" src="https://img.shields.io/badge/platform-Windows-5B606A?style=flat-square&amp;labelColor=34363B">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-5B606A?style=flat-square&amp;labelColor=34363B">
  <img alt="license MIT" src="https://img.shields.io/badge/license-MIT-5B606A?style=flat-square&amp;labelColor=34363B">
</p>
<p align="center"><a href="README.zh-CN.md">简体中文</a> &nbsp; · &nbsp; <a href="#start">Quick start</a> &nbsp; · &nbsp; <a href="#install">Installation</a> &nbsp; · &nbsp; <a href="docs/architecture.md">Architecture</a> &nbsp; · &nbsp; <a href="SECURITY.md">Security</a></p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/images/hero-light.png">
    <img src="docs/images/hero-light.png" width="100%" alt="Local MCP bridge connecting Antigravity and Codex">
  </picture>
</p>

<p align="center">
  <a href="https://sunshuaibi-web.github.io/Agy-codex-bridge/"><strong>Try the interactive demo</strong></a>
  <br><sub>Available once GitHub Pages is enabled. You can also open docs/index.html offline.</sub>
</p>

<a id="start"></a>

## Quick start

On Windows, sign in to both clients and open PowerShell at the checkout root. Use Python 3.11+, a native `codex.exe` with app-server, `agy.exe` and an Antigravity host supporting plugins and MCP Apps.

```powershell
.\install.ps1 -DryRun
.\install.ps1
python doctor.py
```

Restart both hosts. Ask Antigravity to **open the live bridge panel** and try this prompt in a non-sensitive project.

> Ask Codex in read-only mode to review the retry logic in this project. Use topic retry-review and the current project directory. Show the most serious failure case and one test. No edits.

In Codex, try “Ask Antigravity to read the test plan and identify one missing acceptance criterion. Use read-only access.” Real requests can consume quota.

## Change models mid-thread

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/sidebar-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/images/sidebar-light.png">
    <img src="docs/images/sidebar-light.png" width="44%" alt="Live sidebar with illustrative review data">
  </picture>
  <img src="docs/images/demo-interaction.gif" width="46%" alt="Switch effort, save and copy a streaming reply">
</p>

Search topics and models with the keyboard. Select a supported effort and press ✓ to pin it for the next turn. Previous replies keep their original labels.

<p align="center"><img src="docs/images/popovers-dark.png" width="100%" alt="Topic search, model catalog and six effort levels"></p>


The native panel uses Simplified Chinese. The example shows a fictional review. Both agents default to read-only.

## What stays with a topic

| Capability | Manual copy/paste | One-shot CLI without session IDs | This bridge |
|---|---|---|---|
| Follow-up context | User chooses excerpts | Resend context | Native session per direction |
| Visible progress | Switch windows | Terminal output | Collapsible live panel |
| Permission selection | Per client | Per invocation | Read-only default in both directions |
| Long jobs | Watch manually | Depends on wrapper | Background status, cancellation, partial text |
| Quota recovery | Manual | External scheduler | Optional guarded retry |

Thread reuse can help provider caching. No cache hit rate or cost reduction is guaranteed.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/architecture-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/images/architecture-light.png">
    <img src="docs/images/architecture-light.png" width="100%" alt="Separate sessions and local storage">
  </picture>
</p>

## What happens after two minutes

The timeline assumes immediate dispatch. For queued jobs, the 120-second caller wait can begin before the worker starts its idle and wall clocks.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/lifecycle-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/images/lifecycle-light.png">
    <img src="docs/images/lifecycle-light.png" width="100%" alt="Handoff, idle timeout and optional recovery">
  </picture>
</p>

- **Persistent sessions.** The forward path keeps `codex app-server` alive with the Windows unelevated sandbox. The reverse path uses `agy` with a native conversation ID. A topic and project directory identify follow-ups. An optional window ID protects against topic drift.
- **Live review.** Both sides start collapsed. The active reply streams open until you collapse it. Inspect Markdown, copy code, rename a topic and see quota windows, duration and activity.
- **Per-turn choices.** Pin the next Codex model and effort without sending a prompt. The catalog filters `low / medium / high / xhigh / max / ultra` by model. Recorded labels stay with their turn. Switching models may increase uncached input.
- **Long tasks.** A 120-second handoff returns a job ID. Progress renews the 300-second idle timer. A silent model can time out, and the default one-hour safety limit still applies. Public partial text survives interruption.
- **Opt-in recovery.** Inspect 5h and 7d windows. Enable automatic detection separately for eligible 5h interruptions. Unknown history or permission changes can prevent resumption.
- **Independent judgment.** The included rules ask reviewers to explain disagreements, separate evidence from conjecture and propose a discriminating check.

> The bridge runs locally without telemetry. The signed-in clients still send inference requests to their providers.

<a id="install"></a>

## Installation

<details>
<summary><strong>PowerShell · recommended</strong></summary>

Run the three commands above. The installer uses the included offline HTML. To rebuild, install Node 22+ and npm and use `.\install.ps1 -RebuildUI`. A rebuild may download locked dependencies.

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
