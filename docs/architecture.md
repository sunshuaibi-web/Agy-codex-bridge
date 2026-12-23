# Architecture and maintenance

```text
Antigravity plugin -> MCP stdio --mode codex       -> persistent codex app-server
Codex MCP          -> MCP stdio --mode antigravity -> agy stream-json
                         |                   |
                 SQLite jobs/events   optional wake daemon
                         |
            Antigravity MCP App (embedded HTML)
```

## Turn lifecycle

1. A client calls `ask_codex` or `ask_antigravity` with an absolute project path, topic and prompt. A new request ID identifies a logical turn. Repeating the same request ID and arguments returns the original job. Do not reuse it for a new prompt.
2. The store serializes per-topic work. A forward window ID may restore the binding even if topic wording changes. Each direction keeps its own session. A new Codex thread is bound as soon as its ID is known.
3. At dispatch Codex chooses each field in order: explicit `override_scope="turn"`, pinned topic value, ordinary argument, thread baseline, then catalog defaults. The next turn can restore the baseline. The catalog refreshes asynchronously on a five-minute TTL. Model availability depends on the account.
4. Codex receives the model, effort, cwd and sandbox on each turn. The client unsubscribes on exit. The reverse adapter serializes CLI sessions and persists public response text. It requires the read-only agent for default reviews.
5. The visible panel polls active jobs every 1.2 seconds and backs off to 12 seconds while idle. A hidden panel resumes from the last rendered cursor. The server coalesces text by job and item. Markdown is built with DOM nodes. The host provides theme variables.

## Time and accounting

After 120 seconds poll `get_codex_task_status` or `get_antigravity_task_status` with the returned job ID and cursor. Use the corresponding cancel tool to stop work. Idle defaults to 300 seconds (60–1800), wall time to 3600 (120–7200). Legacy `timeout_sec` sets a wall limit of at least 600 seconds when the new limit is absent. Progress must be observable. A disconnected client may leave delivery uncertain.

Jobs record duration, activity, selection, access and available usage. Codex totals use differences of thread counters, starting with the latest step when no prior snapshot is available. Step-only reports are accumulated. Missing data can leave partial counts. These figures are diagnostic, not invoices. Verify `needs_check` in the native client before retrying.

## Optional recovery

The daemon reads compatible local Codex history and checks the quota window, intervening turns and original authority. Automatic discovery can cover eligible native threads outside the bridge. Desktop queueing uses the native session with no promise of a model override. Recovery can fail closed after client schema changes. The standalone recovery CLI has its own execution limit. A normal bridge job does not require the daemon.

Quota readers share a short SQLite lease and retry after 15, 30, 60 or 120 seconds plus jitter. A manual refresh has a five-second cooldown. The last successful sample stays timestamped. Recovery rejects failed, expired or exhausted readings and requires both windows within 90 seconds. A read-only preview cannot claim a job or guarantee delivery.

## Maintainers

Keep runtime state in a separate per-user directory. Never export a live installation wholesale. Review each source change and use synthetic fixtures. From `ui/` run `npm ci --ignore-scripts --no-audit --no-fund` then `node build.mjs` with Node 22+. Refresh dependency notices when the lock changes. Run `python -m unittest discover -s tests -v` at the repository root. Check both themes and review the staged diff, image metadata, dependency URLs, commit author and ignored files before publishing.
