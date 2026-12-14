#!/usr/bin/env python3
"""Run one bounded Claude Code print-mode turn and verify its JSONL receipt."""
import argparse
import json
import os
from pathlib import Path
import select
import shutil
import signal
import subprocess
import time
from uuid import UUID


def session_id(value):
    if not isinstance(value, str) or str(UUID(value)) != value.lower():
        raise ValueError("expected an exact session UUID")
    return value.lower()


def collect(child, deadline, expected, receipt):
    pending = b""
    completed = False
    fd = child.stdout.fileno()
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
            raise TimeoutError("Claude Code deadline exceeded")
        data = os.read(fd, 65536)
        if not data:
            break
        lines = (pending + data).split(b"\n")
        pending = lines.pop()
        if len(pending) > 8 * 1024 * 1024:
            raise ValueError("oversized JSONL frame")
        for line in lines:
            if not line.strip():
                continue
            if len(line) > 8 * 1024 * 1024:
                raise ValueError("oversized JSONL frame")
            event = json.loads(line)
            if not isinstance(event, dict):
                raise ValueError("expected a JSONL object")
            kind = event.get("type")
            if completed:
                if kind == "system" and event.get("subtype") == "task_notification":
                    continue
                raise ValueError("unexpected event after result")
            if kind == "system" and event.get("subtype") == "init":
                actual = session_id(event.get("session_id"))
                if expected and actual != expected:
                    raise ValueError("init reported a different session")
                expected = receipt["sessionId"] = actual
            if kind == "assistant":
                for block in event.get("message", {}).get("content", []):
                    if block.get("type") == "tool_use":
                        print(json.dumps({"event": "tool_use", "name": block.get("name")}), flush=True)
            if kind != "result":
                continue
            actual = session_id(event.get("session_id"))
            if expected and actual != expected:
                raise ValueError("result reported a different session")
            receipt["sessionId"] = actual
            receipt["subtype"] = event.get("subtype")
            receipt["deniedCount"] = len(event.get("permission_denials") or [])
            turns = event.get("num_turns")
            receipt["numTurns"] = turns
            text = event.get("result")
            if receipt["subtype"] != "success" or event.get("is_error") is not False:
                raise ValueError("Claude Code did not report success")
            if type(turns) is not int or turns < 1:
                raise ValueError("Claude Code reported no model turn; inspect local hooks and stderr")
            if not isinstance(text, str) or not text.strip():
                raise ValueError("Claude Code returned no final text")
            completed = True
            receipt["text"] = text
    if pending.strip() or not completed:
        raise ValueError("stdout ended without a complete result")


def stop(child):
    try:
        os.killpg(child.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        child.wait(timeout=2)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        child.wait(timeout=2)


def interrupt(_signum, _frame):
    raise KeyboardInterrupt


def main():
    signal.signal(signal.SIGTERM, interrupt)
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cwd", required=True, type=Path)
    parser.add_argument("--prompt-file", required=True, type=Path)
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--resume", type=session_id)
    parser.add_argument("--max-turns", type=int, default=20)
    parser.add_argument("--timeout-seconds", type=int, default=900)
    parser.add_argument("--tools", default="Read,Glob,Grep", help="builtin tool names for this run")
    parser.add_argument("--claude-bin", default="claude")
    args = parser.parse_args()
    exe = shutil.which(args.claude_bin)
    if not exe or not args.cwd.is_dir() or min(args.max_turns, args.timeout_seconds) < 1:
        parser.error("require Claude Code, an existing cwd, and positive limits")
    if any(not t.isidentifier() for t in args.tools.split(",")):
        parser.error("--tools must be a comma-separated list of builtin tool names")
    if not (0 < args.prompt_file.stat().st_size <= 1_000_000):
        parser.error("require a nonempty prompt file of up to 1 MB")
    if not args.prompt_file.read_text(encoding="utf-8").strip():
        parser.error("prompt file is empty")
    args.run_dir.mkdir(mode=0o700)
    command = [str(Path(exe).resolve()), "-p", "--output-format", "stream-json", "--verbose",
               "--permission-mode", "dontAsk", "--max-turns", str(args.max_turns),
               "--tools", args.tools]
    if args.resume:
        command += ["--resume", args.resume]
    receipt = {"state": "failed", "sessionId": None, "text": "", "deniedCount": 0}
    code = 1
    child = None
    try:
        deadline = time.monotonic() + args.timeout_seconds
        with args.prompt_file.open("rb") as prompt, (args.run_dir / "stderr.log").open("xb") as err:
            child = subprocess.Popen(command, stdin=prompt, stdout=subprocess.PIPE, stderr=err,
                                     cwd=args.cwd.resolve(), start_new_session=True)
            collect(child, deadline, args.resume, receipt)
            if child.wait(timeout=max(0, deadline - time.monotonic())) != 0:
                raise ValueError("Claude Code process exited nonzero")
            receipt["state"], code = "succeeded", 0
    except KeyboardInterrupt:
        receipt.update(state="cancelled", error="cancelled by supervisor")
        code = 130
    except subprocess.TimeoutExpired:
        receipt["error"] = "Claude Code deadline exceeded"
    except (ValueError, OSError) as exc:
        receipt["error"] = str(exc)
    finally:
        if child is not None:
            if code != 0:
                stop(child)
            child.stdout.close()
        (args.run_dir / "result.json").write_text(json.dumps(receipt, ensure_ascii=False) + "\n",
                                                  encoding="utf-8")
    print(receipt["state"], flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
