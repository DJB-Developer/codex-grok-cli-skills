---
name: claude-code
description: Delegate a bounded task to the installed Claude Code CLI using its official print-mode JSONL stream. Use for explicit $claude-code, Claude Code CLI delegation, or continuing an exact Claude Code session.
---

# Claude Code CLI delegation

Use the local Claude Code CLI as a separate worker. Before launch, verify `command -v claude`, `claude --version`, and `claude --help`. The runner needs Python 3.10+ on macOS/Linux. Use existing authorized authentication; stop rather than automating login or passing credentials. Resolve the intended checkout, active project instructions and changes to preserve. Verify Claude is an authorized destination before sharing private source. It can discover local instructions, hooks, plugins and MCP configuration beyond the handoff.

Tell the user what work is being delegated. In a private task directory outside the checkout, write a handoff with objective, scope, allowed and forbidden effects, and acceptance criteria. Tell Claude to stop before acting on an unresolved user decision and put the question and choices in its final text. Resolve `BRIDGE` to `scripts/claude_headless.py` beside this skill. Keep the invocation in a managed foreground session and poll that same process:

```sh
python3 "$BRIDGE" --cwd "<checkout>" --prompt-file "$TASK_HOME/handoff.md" \
  --run-dir "$TASK_HOME/run"
```

The new run directory holds a private receipt and stderr. The default built-in tool set is `Read,Glob,Grep`; use `--tools` to name only the built-in tools the task needs. `dontAsk` declines normal approval prompts rather than approving them, but existing configuration still applies. Neither restriction is a substitute for a trusted environment or proof of isolation. Do not switch to permission bypass to recover a denied action. Limit work with `--max-turns` and `--timeout-seconds`; use Ctrl-C on the foreground invocation to cancel.

This transport streams tool-use starts, not interactive permissions, question RPCs, or a TUI. If Claude asks in its final text, post the question and any choices as one ordinary message in the current host conversation. Mark the task as awaiting an answer, not done. After the user replies, continue with the exact UUID from the receipt using `--resume`, the original checkout, and a new run directory. Don't use the latest session implicitly. See [headless contract](references/headless.md).

Accept the transport only after exit 0 and a succeeded receipt with substantive final text. A started tool is not a successful tool. Check denied operations and independently verify the diff and task outcome. Keep logs private.
