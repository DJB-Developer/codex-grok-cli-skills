---
name: agy
description: Delegate a bounded task to Google Antigravity CLI through the official agy acp server. Use for explicit $agy, agy ACP, or local Antigravity CLI delegation, with live tool status, sandboxed automatic approval, cancellation, and exact-session continuation.
---

# Antigravity ACP delegation

Use the official, unmodified local Antigravity CLI. The supervisor owns the task scope, user communication, approvals, and independent acceptance. Never use this skill as an implicit alternative to another agent.

1. Verify `command -v agy`, `agy --version`, and `agy acp --help`. This bridge needs Python 3.10+ and the documented `--sandbox` flag. Use existing authorized local sign-in; stop on authentication failure. Do not launch login, pass credentials, bypass permissions, or remove sandbox flags to make a run work.
2. Resolve the intended checkout, active AGENTS.md, worktree state, and user-approved access. If source is private, verify that Antigravity is an authorized destination before sharing it. ACP inherits Antigravity's settings and may load local rules, hooks, and tools. An empty client MCP list, Auto mode, and a review-only handoff are not proof of isolation. Do not use an untrusted checkout or unexpected local configuration.
3. Create a private task directory outside the checkout with `mktemp -d`. Write a handoff file with the objective, checkout, existing changes to preserve, read/write scope and prohibited actions, and acceptance criteria. Tell the user what is delegated before starting.

Resolve `BRIDGE` to `scripts/agy_acp.py` beside this skill. Keep the command in a managed foreground session; `--run-dir` must be a new path:

```sh
python3 "$BRIDGE" run --cwd "<checkout>" \
  --prompt-file "$TASK_HOME/handoff.md" --run-dir "$TASK_HOME/run"
```

The bridge uses Google’s sandboxed Auto mode by default: routine edits and safe commands can proceed without a human response. It requires Auto to be available on that CLI and account; it never falls back silently. Requests that still need approval are denied without blocking, and `permissionDenials` records how many. If a denied operation is essential, report it instead of silently rerunning with broader permission.

Poll the same process using `python3 "$BRIDGE" status --run-dir "$TASK_HOME/run"`. For a supervised run, add `--manual-approval` when starting the bridge. In that mode only, inspect the pending request and reply with an advertised one-time option after establishing authority. See [ACP evidence and controls](references/acp.md). Unsupported interactive requests stop the bridge; do not invent answers or automatically retry through headless mode.

Cancel with `python3 "$BRIDGE" cancel --run-dir "$TASK_HOME/run"` and poll for the terminal exit. Continue only with the exact receipt session ID, original authorized checkout and a new run directory: add `--resume "<sessionId>"`. The bridge refuses resume if the server does not advertise it. Do not silently start over.

A successful handoff needs process exit 0, a succeeded receipt, `stopReason=end_turn`, and substantive final text. Check source changes and run proportionate tests yourself; for a read-only review verify no edits occurred. Distinguish rejected/failed tool actions and unverified outcomes from a successful transport. Keep logs private; they may contain project data.
