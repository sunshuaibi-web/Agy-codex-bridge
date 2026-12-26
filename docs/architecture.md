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

## Native Codex modes

The bridge opts into the experimental app-server API. It checks `effort="persistent"` against the selected model’s advertised reasoning efforts. The slider stores a separate previous effort for switching back. Persistent reasoning still observes the same watchdog and wall limit.

`collaboration_mode="plan"` applies to one turn. Set `access="read-only"` explicitly for planning. A normal follow-up resumes in default mode. Plan deltas and completed items share an item ID, so completed text replaces the streamed draft. A separate final answer can follow the plan.

For mid-turn bidirectional feedback without interrupting the active mode or breaking recursion isolation, the bridge handles three native input channels without blocking the app-server reader thread: `item/tool/requestUserInput` (`isBlocking` aware, cleared on `serverRequest/resolved`), the registered read-only dynamic tool `consult_antigravity` (`item/tool/call`), and `agentMessage` items carrying `delivery="async"` with `questions`. Blocking prompts pause the idle watchdog (while preserving cancel and `max_wall_sec`), transition the job to `waiting_for_input`, return immediately from `ask_codex`, and surface a reply card in the sidebar. `reply_codex_input` (or panel `reply_input`) responds on the control channel to resume the same turn.

For long-horizon multi-turn tasks, passing `goal` (and optional `goal_budget`) synchronizes authorized sandbox/model/effort settings via `thread/settings/update` and activates `thread/goal/set` (`origin="user"`). The bridge tracks server-driven continuation turns (`turn/started`, `turn/completed`, `thread/goal/updated`) until a terminal goal status (`complete`, `paused`, `blocked`, `usageLimited`, `budgetLimited`), while keeping `steer_codex`, `reply_codex_input`, and `manage_codex_goal` available mid-goal.

The control pool handles `steer_codex(job_id, message)`, `reply_codex_input`, `manage_codex_goal`, and panel actions without acquiring another work lease. The original process must still own the running turn.

If app-server startup fails, Plan, persistent, and Goal requests fail without falling back to ordinary CLI execution. During quota recovery, the original bridge can restore Plan or Goal. If only desktop queueing or CLI recovery remains, a bridge Plan or Goal reservation requires manual review (`needs_check`).

## Time and accounting

After 120 seconds poll `get_codex_task_status` or `get_antigravity_task_status` with the returned job ID and cursor. Use the corresponding cancel tool to stop work. Idle check intervals default to 300s (`low`/`medium`), 600s (`high`/`xhigh`), or 900s (`max`/`ultra`/`persistent`/`goal`), with wall time defaulting to 3600s (120–7200). Before interrupting a quiet Codex app-server turn on idle, the bridge performs a zero-token `thread/read` liveness probe: if `thread.status.type` is still `active`, ongoing deep reasoning is never interrupted and the quiet window resets; only unresponsive or non-active threads abort or transition to `needs_check`. Legacy `timeout_sec` sets a wall limit of at least 600 seconds when the new limit is absent. Progress must be observable. A disconnected client may leave delivery uncertain.

Jobs record duration, activity, selection, access and available usage. Codex totals use differences of thread counters, starting with the latest step when no prior snapshot is available. Step-only reports are accumulated. Missing data can leave partial counts. These figures are diagnostic, not invoices. Verify `needs_check` in the native client before retrying.

## Optional recovery

The daemon reads compatible local Codex history and checks the quota window, intervening turns and original authority. Automatic discovery can cover eligible native threads outside the bridge. Desktop queueing uses the native session with no promise of a model override. Recovery can fail closed after client schema changes. The standalone recovery CLI has its own execution limit. A normal bridge job does not require the daemon.

Quota readers share a short SQLite lease and retry after 15, 30, 60 or 120 seconds plus jitter. A manual refresh has a five-second cooldown. The last successful sample stays timestamped. Recovery rejects failed, expired or exhausted readings and requires both windows within 90 seconds. A read-only preview cannot claim a job or guarantee delivery.

## Maintainers

Keep runtime state in a separate per-user directory. Never export a live installation wholesale. Review each source change and use synthetic fixtures. From `ui/` run `npm ci --ignore-scripts --no-audit --no-fund` then `node build.mjs` with Node 22+. Refresh dependency notices when the lock changes. Run `python -m unittest discover -s tests -v` at the repository root. Check both themes and review the staged diff, image metadata, dependency URLs, commit author and ignored files before publishing.
