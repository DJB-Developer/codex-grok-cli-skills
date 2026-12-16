---
name: agy
description: Delegate a bounded task to Google Antigravity CLI through the official agy acp server. Use for explicit $agy, agy ACP, or local Antigravity CLI delegation, with live tool status, unattended approval in the terminal sandbox, cancellation, and exact-session continuation.
---

# Antigravity ACP delegation

Use the official, unmodified local Antigravity CLI. The supervisor owns the task scope, user communication, approvals, and independent acceptance. Never use this skill as an implicit alternative to another agent.

1. Verify `command -v agy`, `agy --version`, and `agy acp --help`. This bridge needs Python 3.10+ and the documented `--sandbox` flag and, for unattended runs, `--dangerously-skip-permissions`. Use existing authorized local sign-in; stop on authentication failure. Do not launch login, pass credentials, change global permissions, or remove the sandbox flag to make a run work.
2. Resolve the intended checkout, active AGENTS.md, worktree state, and user-approved access. If source is private, verify that Antigravity is an authorized destination before sharing it. ACP inherits Antigravity's settings and may load local rules, hooks, and tools. The terminal sandbox is not whole-agent isolation: local configuration, hooks and MCP tools may apply. Run unattended only in a trusted, dedicated checkout with no secrets or unnecessary access; use supervised mode if that boundary is not appropriate.
3. Create a private task directory outside the checkout with `mktemp -d`. Write a handoff file with the objective, checkout, existing changes to preserve, read/write scope and prohibited actions, and acceptance criteria. Tell AGY to stop before acting on an unresolved user decision and put the question and choices in its final text, not an interactive form. Tell the user what is delegated before starting.

Resolve `BRIDGE` to `scripts/agy_acp.py` beside this skill. Keep the command in a managed foreground session; `--run-dir` must be a new path:

```sh
python3 "$BRIDGE" run --cwd "<checkout>" \
  --prompt-file "$TASK_HOME/handoff.md" --run-dir "$TASK_HOME/run"
```

By default the bridge launches `agy acp --sandbox --dangerously-skip-permissions`. Antigravity skips tool approval prompts inside that run; this does not remove the terminal sandbox or grant OS permissions. The bridge does not require the separate Auto mode, change global settings, or silently fall back. If it still receives a permission request, it declines it and records `permissionDenials`.

Poll the same process using `python3 "$BRIDGE" status --run-dir "$TASK_HOME/run"`. For a supervised run, add `--manual-approval` when starting the bridge. In that mode only, inspect the pending request and reply with an advertised one-time option after establishing authority. See [ACP evidence and controls](references/acp.md). Unsupported interactive requests stop the bridge; do not invent answers or automatically retry through headless mode.

Cancel with `python3 "$BRIDGE" cancel --run-dir "$TASK_HOME/run"` and poll for the terminal exit. Continue only with the exact receipt session ID, original authorized checkout and a new run directory: add `--resume "<sessionId>"`. The bridge refuses resume if the server does not advertise it. Do not silently start over. If AGY asks in its final text, post the question and any choices as one ordinary message in the current host conversation. Mark the task as awaiting an answer, not done, and resume only after the user replies.

A successful handoff needs process exit 0, a succeeded receipt, `stopReason=end_turn`, and substantive final text. Check source changes and run proportionate tests yourself; for a read-only review verify no edits occurred. Distinguish rejected/failed tool actions and unverified outcomes from a successful transport. Keep logs private; they may contain project data.
