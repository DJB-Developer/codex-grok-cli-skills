# Direct CLI fallback

Use when a requested CLI feature cannot be expressed through the bundled ACP bridge, or a diagnosed ACP incompatibility requires the direct transport. Verify flags using this run's `grok --help` and `grok agent --help`; preserve the user's model, reasoning, tools, schema, plugin, permission, and session choices. Report why this run uses the fallback.

Use the same handoff, private directory, foreground managed session, scope, maximum-capability policy, and verification gate as `SKILL.md`. Direct investigation/review defaults to `--max-turns 25`; implementation defaults to `50`, unless the user requests otherwise. `--max-turns`, `--tools`, and `--disallowed-tools` apply to this headless transport only. ACP limits must not be assumed to inherit direct-mode flags.

Official pages ([headless](https://docs.grok.com/build/cli/headless-scripting), [CLI reference](https://docs.grok.com/build/cli/reference), [sessions](https://docs.grok.com/build/features/sessions), [permissions](https://docs.grok.com/build/features/permissions), [sandbox](https://docs.grok.com/build/features/sandbox), [enterprise](https://docs.grok.com/build/enterprise)) can disagree with the binary and with each other. Help text and argument rejection win. The official headless and sessions pages agree that `-s/--session-id` starts a new session with a caller-supplied UUID. To continue an existing session, use `--resume`; do not use `--session-id` as a fallback. The public headless output list omits `streaming-messages-json`; confirm support in the installed CLI before selecting it.

The [Grok Build 2.0.30 release notes](https://grok.com/product/build/changelog) describe model-specific effort and mode combinations. The published CLI reference still describes a single effort level. Verify the installed command and its accepted values before using a combination; do not assume that the ACP `reasoning_effort` selector represents the additional model mode. If a requested combination cannot be represented, preserve the request through a verified direct option or report it as unsupported.

## Output

`-p/--single`, `--prompt-file`, and `--prompt-json` each start headless mode. Piped stdin is not the prompt. `--no-auto-update` still belongs on automated runs.

For progress visibility, prefer `--output-format streaming-json`. It is one native event per NDJSON line, not a single final JSON object. Keep stdout and stderr separate. Read incrementally by a retained cursor. The terminal `streaming-json` line has `type` `end` and a snake_case `stopReason`. The terminal `streaming-messages-json` line has `type` `result`. A changed output format also requires changed result parsing.

The [Grok Build 2.0 release notes](https://grok.com/product/build/changelog) also document `--output-format stream-json`. Its name differs from the `streaming-json` spelling in the headless reference above. Check the installed CLI's help before selecting a format. Do not substitute `stream-json` while relying on the legacy terminal event, field names, or success gate above. If the installed CLI only offers a format with an unverified event schema, use the ACP bridge when compatible, or use a supported non-streaming format with a verified result schema and disclose the loss of live progress.

`streaming-messages-json` is Anthropic Messages API NDJSON, not ACP updates. `--include-partial-messages` affects only that format. `plain` is human-readable text with no structured receipt.

`--json-schema` asks for a final object matching the schema. With `--output-format json`, stdout is that one object and intermediate progress is unavailable. State that limitation. On the daemon route, `--json-schema` also skips the follow-up that would build a kept plan. The non-streaming receipt pattern remains:

```bash
grok \
  --no-auto-update \
  --cwd "<project-path>" \
  --always-approve \
  --max-turns 25 \
  --output-format json \
  --prompt-file "$TASK_HOME/handoff.md" \
  > "$TASK_HOME/result.json" 2> "$TASK_HOME/stderr.log"
TASK_STATUS=$?
printf '%s\n' "$TASK_STATUS" > "$TASK_HOME/exit-status"
cat "$TASK_HOME/result.json"
exit "$TASK_STATUS"
```

After the managed process exits, inspect the recorded code, stderr, and final result's `text`, `sessionId`, and `stopReason`. Success requires exit `0`, parseable JSON, `stopReason=end_turn`, and substantive text. An unrecognized stop reason is not success. The [Grok Build 2.0.21 release notes](https://grok.com/product/build/changelog) say the headless exit code can reflect the final turn after an earlier failed prompt. Do not infer that all earlier work succeeded from exit 0; inspect available events and stderr, and independently verify the handoff before accepting it or retrying a write. Keep failed artifacts. A normal process exit or zero-byte output while running is not task acceptance.

Apply the exact-continuation rule in `SKILL.md`: `--resume "<uuid-from-result.json>"`, the original cwd, and a new handoff directory. `--continue` is only for an unambiguous latest session in the directory. Sessions are stored under `~/.grok/sessions/`. `--add-dir` cannot be combined with `--resume` or `--continue`; a resumed session keeps the directories it was created with. `--worktree` on a resume cannot be combined with `--fork-session`. A `strict` sandbox rejects worktree creation before the session starts.

`--permission-mode` values come from this run's `grok --help`. Keep `SKILL.md`'s `--always-approve` policy unless the user requested another mode. `dontAsk` denies tool calls that lack an allow rule; `acceptEdits` auto-approves file edits. `plan` on `grok -p` holds edits to the plan file. Without always-approve, a tool call that needs approval is refused: stderr names it once (`permission required:`), and the exit code can stay 0. That refusal is a failed tool, not acceptance. Built-in sandbox profiles are `off` (the default), `workspace`, `devbox`, `read-only`, and `strict`, plus custom names from `sandbox.toml`. Pass `--sandbox <profile>` only when the user requested a profile. The managed always-approve lock is handled in `SKILL.md`.

A headless run waits up to 10 minutes after the latest turn for background work it started. `--background-wait-timeout` changes that limit, and a timeout exits 1. `--no-wait-for-background` exits after the first turn and stops leftover work without changing the exit code. `--background-shell-timeout` applies to daemon-route background shells, replaces the overall wait, and cannot be combined with `--background-wait-timeout`. These flags can be absent from `--help`. Probe before relying on one. For an explicitly requested new worktree, confirm `--worktree` / `--worktree-ref` (`--ref` remains an alias). `--minimal` and `--fullscreen` affect TUI rendering, not the headless protocol.

Direct output streaming is not a bidirectional interaction channel; use the ACP bridge when answering an in-flight request is required.
