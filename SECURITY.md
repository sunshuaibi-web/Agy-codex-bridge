# Security and privacy

The MCP servers, HTML panel and SQLite store run locally. The bridge has no telemetry endpoint, remote relay, external panel CDN or automatic transcript upload. It does not collect or upload API keys. Child model processes receive an allowlist of OS variables rather than all inherited secrets. Existing client credentials remain under the respective clients' control.

## Trust boundary

- A collaboration sends the requested prompt and context to the other local client. That client can send data to its model provider or use its own tools. Provider authentication, billing and retention apply. Do not submit secrets, identifiable records or confidential research without authorization.
- Read-only limits writes. It does not make readable files confidential. The two ask tools default to read-only. Only grant Codex `workspace-write` for scoped changes. Codex `full` removes sandbox restrictions. Reverse `write` uses agy's automatic mode with permission prompts bypassed. Treat both elevated modes as trusted code execution.
- Only register with trusted hosts. Tool arguments are supplied by those hosts. UI visibility is not an authorization boundary. Local users or processes with the same permissions can read prompts, process arguments, session titles, logs and database files. No encryption at rest is added.
- The optional daemon may inspect local Codex history and resume eligible tasks with the verified original authority. It may consume quota. Automatic discovery, daily warmup and sleep prevention are off initially.
- Keep the checkout, executable paths and private directories user-controlled. Avoid shared or synced folders. A custom proxy must be trusted. Never embed credentials in its URL.

## Private files

The default data root is `%LOCALAPPDATA%\agy-codex-bridge`. It may contain SQLite journals, job arguments, responses, local paths, logs and backups of entire configuration files. Backups may include credentials for unrelated tools. Do not commit or attach any of them. Installed plugin configuration contains absolute local paths. Uninstall preserves the private data root.

## Reporting

Use private vulnerability reporting if the repository has it enabled. Otherwise request a private channel from the maintainer without publishing sensitive details. Provide affected versions and a minimal synthetic reproduction. Never post live configuration, credentials or raw transcripts. Revoke any exposed credentials at their source.
