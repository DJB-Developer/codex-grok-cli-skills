#!/usr/bin/env python3
"""Single-turn supervisor for the official Antigravity ACP server."""
import argparse
import json
import os
from pathlib import Path
import queue
import select
import shutil
import signal
import subprocess
import sys
import threading
import time


def dump(path, value, exclusive=False):
    raw = json.dumps(value, ensure_ascii=False) + "\n"
    # Atomic replace for snapshots; atomic no-clobber for action mailboxes.
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with tmp.open("x", encoding="utf-8") as file:
        file.write(raw)
    try:
        if exclusive:
            os.link(tmp, path)
        else:
            tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


class Bridge:
    def __init__(self, args, root, process):
        self.args, self.root, self.process = args, root, process
        self.incoming = queue.Queue(maxsize=128)
        self.phase = "initializing"
        self.session = None
        self.counter = 0
        self.pending = {}
        self.permission_denials = 0
        self.deadline = time.monotonic() + args.timeout_seconds
        self.cancel_until = None
        self.stop_reason = None
        self.parts = []
        self.chars = 0
        self.last_update = None
        self.status()

    def status(self, error=None):
        dump(self.root / "status.json", {
            "state": self.phase, "sessionId": self.session,
            "pending": list(self.pending.values()), "lastUpdate": self.last_update,
            "permissionDenials": self.permission_denials,
            "error": error,
        })

    def pump(self):
        try:
            while True:
                line = self.process.stdout.readline(8 * 1024 * 1024)
                if not line:
                    self.incoming.put(EOFError("ACP server closed stdout before the expected reply"))
                    return
                if not line.endswith(b"\n"):
                    raise ValueError("incomplete or oversized ACP message")
                self.incoming.put(json.loads(line.decode("utf-8")))
        except Exception as error:
            self.incoming.put(error)

    def send(self, **frame):
        data = memoryview((json.dumps({"jsonrpc": "2.0", **frame}) + "\n").encode())
        fd = self.process.stdin.fileno()
        os.set_blocking(fd, False)
        end = min(self.cancel_until or self.deadline, time.monotonic() + 10)
        while data:
            _, writable, _ = select.select([], [fd], [], max(0, end - time.monotonic()))
            if not writable or time.monotonic() >= end:
                raise TimeoutError("ACP server did not consume stdin")
            try:
                data = data[os.write(fd, data):]
            except BlockingIOError:
                continue

    def controls(self):
        if (self.root / "cancel.json").exists() and not self.cancel_until:
            if self.phase != "prompting":
                raise InterruptedError("cancelled before prompting")
            self.cancel_until = time.monotonic() + 5
            self.phase = "cancelling"
            # Notify first so a refused tool cannot trigger more work before
            # the server sees the user's cancellation.
            self.send(method="session/cancel", params={"sessionId": self.session})
            for item in self.pending.values():
                self.send(id=item["rpcId"], result={"outcome": {"outcome": "cancelled"}})
            self.pending.clear()
            self.status()

        if self.cancel_until and time.monotonic() >= self.cancel_until:
            raise InterruptedError("ACP cancellation was not acknowledged within 5 seconds")
        if time.monotonic() >= self.deadline:
            if self.cancel_until:
                raise InterruptedError("cancelled")
            if self.phase == "prompting":
                self.send(method="session/cancel", params={"sessionId": self.session})
            raise TimeoutError("ACP deadline exceeded")
        for key, item in list(self.pending.items()):
            reply = self.root / f"reply-{key}.json"
            if reply.exists():
                selected = read(reply)["optionId"]
                actual = {option["optionId"]: option["kind"] for option in item["options"]}
                if actual.get(selected) not in {"allow_once", "reject_once"}:
                    raise ValueError("reply must select an advertised one-time option")
                self.send(id=item["rpcId"], result={
                    "outcome": {"outcome": "selected", "optionId": selected},
                })
                del self.pending[key]
                self.status()

    def receive(self, frame, expected):
        if not isinstance(frame, dict) or frame.get("jsonrpc") != "2.0":
            raise ValueError("invalid JSON-RPC frame")
        method = frame.get("method")
        if method and "id" in frame:
            params = frame.get("params", {})
            if method != "session/request_permission":
                self.send(id=frame["id"], error={"code": -32601, "message": "Client method unsupported"})
                raise RuntimeError(f"unsupported server request: {method}")
            if params.get("sessionId") != self.session:
                raise ValueError("permission request session mismatch")
            if self.phase == "cancelling":
                self.send(id=frame["id"], result={"outcome": {"outcome": "cancelled"}})
                return None
            if self.phase != "prompting" or any(p["rpcId"] == frame["id"] for p in self.pending.values()):
                raise ValueError("unexpected or duplicate permission request")
            key = str(self.counter)
            self.counter += 1
            options = params["options"]
            if not options or len({o["optionId"] for o in options}) != len(options):
                raise ValueError("invalid permission options")
            if not self.args.manual_approval:
                # The server handles tool approvals. A residual request is
                # unexpected in this mode; do not invent a client-side grant.
                reject = next((o for o in options if o["kind"] == "reject_once"), None)
                outcome = ({"outcome": "selected", "optionId": reject["optionId"]}
                           if reject else {"outcome": "cancelled"})
                self.send(id=frame["id"], result={"outcome": outcome})
                self.permission_denials += 1
                self.status()
                print("permission denied: unexpected request in unattended mode", flush=True)
                return None
            self.pending[key] = {"requestId": key, "rpcId": frame["id"],
                                 "toolCall": params.get("toolCall"), "options": options}
            self.status()
            print(f"permission pending: {key}", flush=True)
            return None
        if method == "session/update":
            p = frame.get("params", {})
            if self.phase == "prompting" and p.get("sessionId") == self.session:
                u = p.get("update", {})
                kind = u.get("sessionUpdate")
                if kind == "agent_message_chunk" and u.get("content", {}).get("type") == "text":
                    chunk = u["content"]["text"]
                    self.chars += len(chunk)
                    if self.chars > 2_000_000:
                        raise ValueError("assistant output exceeds receipt limit")
                    self.parts.append(chunk)
                if kind in {"tool_call", "tool_call_update", "plan"}:
                    self.last_update = {"kind": kind, "toolCallId": u.get("toolCallId"),
                                        "title": u.get("title"), "status": u.get("status")}
                    self.status()
                    print(json.dumps(self.last_update, ensure_ascii=False), flush=True)
            return None
        if method:
            return None  # No authority or completion inferred from notifications.
        if type(frame.get("id")) is not int or frame["id"] != expected:
            raise ValueError("unexpected JSON-RPC response ID")
        if "error" in frame:
            code = frame["error"].get("code")
            hint = "; sign in separately with the official agy CLI" if code == -32000 else ""
            raise RuntimeError(f"ACP request failed (code {code}){hint}")
        if not isinstance(frame.get("result"), dict):
            raise ValueError("expected ACP object result")
        return frame["result"]

    def call(self, method, params):
        current = self.counter
        self.counter += 1
        self.send(id=current, method=method, params=params)
        while True:
            self.controls()
            try:
                frame = self.incoming.get(timeout=0.1)
            except queue.Empty:
                continue
            if isinstance(frame, Exception):
                raise frame
            result = self.receive(frame, current)
            if result is not None:
                return result

    def run(self, prompt):
        threading.Thread(target=self.pump, daemon=True).start()
        init = self.call("initialize", {
            "protocolVersion": 1, "clientCapabilities": {},
            "clientInfo": {"name": "agy-skill", "version": "1"},
        })
        if init.get("protocolVersion") != 1:
            raise RuntimeError("unsupported ACP version")
        capabilities = init.get("agentCapabilities", {})
        data = {"cwd": self.args.cwd, "mcpServers": []}
        if self.args.resume:
            if capabilities.get("sessionCapabilities", {}).get("resume") is None:
                raise RuntimeError("exact resume is not advertised; no new session was created")
            self.session = self.args.resume
            setup = self.call("session/resume", {**data, "sessionId": self.session})
        else:
            setup = self.call("session/new", data)
            self.session = setup["sessionId"]
        if not isinstance(self.session, str) or not self.session:
            raise ValueError("invalid session ID")
        if setup.get("sessionId", self.session) != self.session:
            raise RuntimeError("session setup returned a different ID")
        if self.args.manual_approval:
            target = "default"
            modes = setup.get("modes") or {}
            configs = setup.get("configOptions") or []
            config_mode = next((o for o in configs if o.get("category") == "mode"), None)
            if config_mode is None:
                config_mode = next((o for o in configs if o.get("id") == "mode"), {})
            mode_values = [v for v in (modes.get("currentModeId"), config_mode.get("currentValue"))
                           if v is not None]
            # Prefer standard ACP config options when present; support legacy modes.
            if mode_values and all(v == target for v in mode_values):
                pass
            elif any(v.get("value") == target for option in config_mode.get("options", [])
                     for v in option.get("options", [option])):
                changed = self.call("session/set_config_option", {
                    "sessionId": self.session, "configId": config_mode["id"], "value": target,
                })
                if not any(o.get("id") == config_mode["id"] and o.get("currentValue") == target
                           for o in changed.get("configOptions", [])):
                    raise RuntimeError(f"{target} mode was not confirmed; no prompt sent")
            elif any(m.get("id") == target for m in modes.get("availableModes", [])):
                self.call("session/set_mode", {"sessionId": self.session, "modeId": target})
            else:
                raise RuntimeError(f"the server did not expose {target} mode; no prompt sent")
        self.controls()
        self.phase = "prompting"
        self.status()
        result = self.call("session/prompt", {"sessionId": self.session, "prompt": [
            {"type": "text", "text": prompt},
        ]})
        self.stop_reason = result.get("stopReason")
        if self.cancel_until or self.stop_reason == "cancelled":
            raise InterruptedError("cancelled")
        if self.stop_reason != "end_turn" or not "".join(self.parts).strip() or self.pending:
            raise RuntimeError("ACP turn did not produce a complete nonempty answer")


def stop_child(child):
    child.stdin.close()
    try:
        child.wait(timeout=2)
    except subprocess.TimeoutExpired:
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
    child.stdout.close()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "status", "respond", "cancel"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--run-dir", required=True, type=Path)
        if name == "run":
            cmd.add_argument("--cwd", required=True)
            cmd.add_argument("--prompt-file", required=True, type=Path)
            cmd.add_argument("--resume")
            cmd.add_argument("--manual-approval", action="store_true",
                             help="use Default mode and wait for explicit one-time responses")
            cmd.add_argument("--timeout-seconds", type=int, default=900)
            cmd.add_argument("--agy-bin", default="agy", help="official agy binary path")
        if name == "respond":
            cmd.add_argument("--request-id", required=True)
            cmd.add_argument("--option-id", required=True)
    args = parser.parse_args()
    root = args.run_dir.resolve()
    if args.command != "run":
        status = read(root / "status.json")
        if args.command == "status":
            print(json.dumps(status, ensure_ascii=False, indent=2))
        elif args.command == "cancel":
            if status["state"] not in {"initializing", "prompting"}:
                raise ValueError("no active turn to cancel")
            dump(root / "cancel.json", {}, exclusive=True)
        else:
            item = next((p for p in status["pending"] if p["requestId"] == args.request_id), None)
            if status["state"] != "prompting" or not item or (root / "cancel.json").exists():
                raise ValueError("request is not pending")
            if not any(o["optionId"] == args.option_id and o["kind"] in {"allow_once", "reject_once"}
                       for o in item["options"]):
                raise ValueError("select an advertised one-time option")
            dump(root / f"reply-{item['requestId']}.json", {"optionId": args.option_id}, exclusive=True)
        return 0

    args.cwd = str(Path(args.cwd).resolve(strict=True))
    if not Path(args.cwd).is_dir() or args.timeout_seconds < 1:
        raise ValueError("expected a working directory and positive timeout")
    prompt = args.prompt_file.read_text(encoding="utf-8")
    if not prompt.strip():
        raise ValueError("prompt file is empty")
    binary = shutil.which(args.agy_bin)
    if not binary:
        raise ValueError("official agy binary not found")
    root.mkdir(mode=0o700)
    bridge = child = None
    error, state, code = None, "succeeded", 0
    try:
        with (root / "stderr.log").open("xb") as stderr:
            command = [str(Path(binary).resolve()), "acp", "--sandbox"]
            if not args.manual_approval:
                command.append("--dangerously-skip-permissions")
            child = subprocess.Popen(command,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr,
                                     cwd=args.cwd, start_new_session=True)
        bridge = Bridge(args, root, child)
        bridge.run(prompt)
    except (InterruptedError, KeyboardInterrupt):
        state, code, error = "cancelled", 130, "cancelled"
    except Exception as exc:
        state, code, error = "failed", 1, str(exc)
    finally:
        if child:
            try:
                stop_child(child)
            except Exception:
                state, code, error = "failed", 1, "could not cleanly stop the ACP subprocess"
    dump(root / "result.json", {
        "state": state, "sessionId": bridge.session if bridge else None,
        "stopReason": bridge.stop_reason if bridge else None,
        "text": "".join(bridge.parts) if bridge else "", "error": error,
        "permissionDenials": bridge.permission_denials if bridge else 0,
    })
    if bridge:
        bridge.phase = state
        bridge.pending.clear()
        bridge.status(error)
    else:
        dump(root / "status.json", {"state": state, "pending": [], "error": error})
    print(f"{state}: {root / 'result.json'}", flush=True)
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
