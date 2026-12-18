---
name: codex-collab
description: Coordinate an authorized second opinion or scoped implementation with Codex through the local MCP bridge.
---
Use ask_codex with a stable topic, absolute project cwd and explicit read-only access for discussion. If available pass the current window ID as agy_conversation_id. Send a new request_id per turn and reuse it only for retries of identical requests.

- Research example: "Check whether repeated measurements were treated as independent samples. Name the strongest competing explanation and the result that would change your conclusion."
- Engineering example: "Review the retry path for duplicate writes. Give a minimal reproduction and the acceptance checks. Do not edit."

Follow get_codex_task_status with job_id and cursor after handoff. Use open_bridge_panel for live review. Respect topic preferences. Use override_scope=turn only for an explicit one-turn request. On needs_check verify delivery before resubmission. Preserve substantive disagreements and report changes and unverified claims. Do not elevate access to bypass a failure.
