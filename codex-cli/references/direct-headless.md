# Direct noninteractive fallback

Use for built-in review, older CLI versions, or requested options outside the app-server bridge. Check `codex exec --help` and the relevant subcommand help first. `exec --json` emits progress but has no native bidirectional question/approval channel. Use exact-session follow-ups and disclose this limit before launch.

Preserve explicitly requested models, features, providers, images, schemas, tools, and integrations. `--output-schema <file>` asks for a final response matching that JSON Schema; `-o` still writes the final message. Use `--add-dir` only for authorized writable directories and `--skip-git-repo-check` only for an intentional non-Git directory. Project config and project MCP servers load only for a trusted project. `--trust` persists that trust for later chats, including with `--ephemeral`, so pass it only when the user authorized saving trust. `--ephemeral` writes no session files, so that run has no thread to resume. The default exec invocation uses `--dangerously-bypass-approvals-and-sandbox`, placed on `codex exec` before any subcommand. That skips command prompts and the seatbelt. A `read-only` or `workspace-write` sandbox makes Codex probe with nested `/usr/bin/sandbox-exec`, and that escalation can offer only accept or cancel.

## Direct headless transport

Ensure `/tmp/codex-grok-cli/` exists, create one private run directory with `mktemp -d /tmp/codex-grok-cli/<task-id>.XXXXXX`, retain the exact returned path, and write this invocation's handoff and logs inside it. Do not mix that absolute path with `${TMPDIR}`, which commonly resolves elsewhere on macOS.

```bash
TASK_RUN_DIR="<exact-run-directory-returned-by-mktemp>"
case "$TASK_RUN_DIR" in
  /tmp/codex-grok-cli/*) ;;
  *) echo "invalid task run directory: $TASK_RUN_DIR" >&2; exit 2 ;;
esac
HANDOFF="$TASK_RUN_DIR/handoff.md"
TASK_LOG="$TASK_RUN_DIR/events.jsonl"
LAST_MSG="$TASK_RUN_DIR/last-message.md"
TASK_ERR="$TASK_RUN_DIR/stderr.log"
TASK_EXIT="$TASK_RUN_DIR/exit-status"
test -f "$HANDOFF" || { echo "handoff missing: $HANDOFF" >&2; exit 2; }
codex exec \
  -C "<project-path>" \
  --dangerously-bypass-approvals-and-sandbox \
  --json \
  --output-last-message "$LAST_MSG" \
  - < "$HANDOFF" \
  > "$TASK_LOG" 2> "$TASK_ERR"
TASK_STATUS=$?
printf '%s\n' "$TASK_STATUS" > "$TASK_EXIT"

# Return the final worker message to the supervising process and retain files.
test ! -s "$LAST_MSG" || sed -n '1,$p' "$LAST_MSG"
test ! -s "$TASK_ERR" || sed -n '1,160p' "$TASK_ERR" >&2
exit "$TASK_STATUS"
```

Keep `--dangerously-bypass-approvals-and-sandbox` for review runs as well. A read-only review sandbox reintroduces the nested `sandbox-exec` escalation.

### Result receipt contract

1. Run Codex CLI in the foreground through the host's managed command tool, yielding for at most 30 seconds at a time.
2. If the command tool returns a live session ID, retain it and poll that same session with empty input until the process exits. Incrementally read complete new JSONL records using a saved line cursor while it runs. Report observed tool starts, updates, and completions rather than waiting until exit to discover progress. Keep the user updated at least every 60 seconds; a quiet interval is not proof of blocking.
3. Do not use `&`, `nohup`, `disown`, an untracked background shell, or “launch then end the turn.” Do not start a duplicate run after an empty poll.
4. After exit, inspect `$TASK_EXIT`, `$TASK_ERR`, `$LAST_MSG`, and relevant JSONL failure events. If tool output is truncated, read the saved files in chunks.

Treat the worker response as returned only when the managed process has exited, the recorded exit is `0`, `$LAST_MSG` is non-empty and substantive, and the JSONL has no unresolved `turn.failed` or top-level `error` event. CLI completion is evidence, not final acceptance.

[Codex 0.178.0](https://github.com/openai/codex/releases/tag/rust-v0.178.0) adds generic `tool_call` items and more hook and subagent activity to this stream. A tool start is only an attempt, and a generic item contains the tool name, not its arguments or results. An item with `type: "error"` and `severity: "warning"` is a warning, not a top-level `error` event. Retain it as a diagnostic. Older output may omit severity; inspect the message and the rest of the receipt rather than assuming those items are warnings.

In [Codex 0.180.0](https://github.com/openai/codex/releases/tag/rust-v0.180.0), MCP tasks can also emit `progress` in JSONL `item.updated` events. Treat it as intermediate status, not a result or a native interaction request. The release adds `--effort` and local exec reviewer controls; use the actual installed command/subcommand help for requested overrides. Eligible workspace-write runs can default to automatic review if no reviewer is configured; do not infer that `on-request` guarantees manual review. Where supported, explicit manual reviewer selection is `--approvals-reviewer user` for local exec prompts, resumes and forks, not built-in `exec review` or remote/cloud runs ([upstream](https://github.com/openai/codex/pull/68935)). An explicit reviewer does not create a bidirectional channel in direct mode; retain the authorized sandbox and use an interactive-capable transport if supervision is required.

### Artifact lifecycle

Keep the run directory until the managed process has exited and the result-receipt and supervisor verification gates have finished. Then remove that exact run directory when the invocation succeeded and the user did not request retained evidence. Do not use an exit trap: it can delete the handoff or diagnostics before they are inspected.

Before cleanup, verify that the recorded path is a child of `/tmp/codex-grok-cli/` and is not the shared root. Remove only that exact `mktemp` directory:

```bash
case "$TASK_RUN_DIR" in
  /tmp/codex-grok-cli/*) rm -R -- "$TASK_RUN_DIR" ;;
  *) echo "refusing unsafe cleanup: $TASK_RUN_DIR" >&2; exit 2 ;;
esac
```

Preserve it when execution, JSONL, final-message, substantive-output, or verification checks fail, or when the user requests an audit trail; report the preserved path and reason. A resumed call gets a new run directory even though it reuses the Codex session.

## Continuation

Resume an exact session only when responsibility, permissions, repository, and working directory remain unchanged. Use new task-scoped log, stderr, exit, and last-message files. Read the thread id from the prior run's `thread.started` event. `codex exec resume` reuses the saved working directory, workspace roots, and sandbox. Override them by placing `-C` and `--dangerously-bypass-approvals-and-sandbox` on `codex exec` before `resume`. The `resume` subcommand rejects those flags. `--last` selects the newest recorded session; use the exact thread id when other sessions may exist.

```bash
codex exec \
  -C "<project-path>" \
  --dangerously-bypass-approvals-and-sandbox \
  --json \
  --output-last-message "$LAST_MSG" \
  resume \
  "<thread-id>" \
  - < "<follow-up-file>" \
  > "$TASK_LOG" 2> "$TASK_ERR"
```

Use `-c` on the `resume` subcommand only for a config key that has no parent flag, and verify that key against the installed CLI. Start a new session when scope or authority changes. Run continuations through the same managed result-receipt and artifact-lifecycle loop.

## Fixed-point review

Choose one transport before launch:

- For built-in review, put `--dangerously-bypass-approvals-and-sandbox` on `codex exec` before `review`, with one target: `--uncommitted`, `--base <branch>`, or `--commit <sha>`. A prompt argument is custom review instructions and can accompany that target. The review still emits the CLI's review result.
- For a required `ACCEPT`/`REVISE` checklist, use ordinary `codex exec --dangerously-bypass-approvals-and-sandbox`; put the fixed point and comparison command in the handoff.

A parser exit is a dispatch failure, not a review attempt.

## Verification gate

The supervising agent must inspect the resulting status and diff, verify every handoff requirement and authorization boundary, run proportionate checks after the worker stops, identify unrelated changes or unsupported claims, and provide one final report that distinguishes worker output from supervisor verification.
