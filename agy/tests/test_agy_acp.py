import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest


BRIDGE = Path(__file__).resolve().parents[1] / "scripts" / "agy_acp.py"
FAKE = r'''
import json, os, sys
assert sys.argv[1:] == ["acp", "--sandbox"]
scenario = os.environ["AGY_FIXTURE"]
def send(**frame):
    print(json.dumps({"jsonrpc": "2.0", **frame}), flush=True)
def reply(frame, **result):
    send(id=frame["id"], result=result)
def update(sid, kind, text):
    send(method="session/update", params={"sessionId": sid, "update": {
        "sessionUpdate": kind, "content": {"type": "text", "text": text}
    }})
for line in sys.stdin:
    f = json.loads(line)
    method = f["method"]
    if method == "initialize":
        caps = {} if scenario == "no-resume" else {"sessionCapabilities": {"resume": {}}}
        reply(f, protocolVersion=1, agentCapabilities=caps)
    elif method in ("session/new", "session/resume"):
        assert f["params"]["cwd"] == os.getcwd() and f["params"]["mcpServers"] == []
        if scenario == "auth":
            send(id=f["id"], error={"code": -32000, "message": "do not log token"})
            continue
        sid = f["params"].get("sessionId", "new-id")
        update(sid, "agent_message_chunk", "old history ")
        available = [] if scenario == "no-default" else [{"id": "default"}]
        reply(f, sessionId=sid, modes={"currentModeId": "auto", "availableModes": available})
    elif method == "session/set_mode":
        assert f["params"]["modeId"] == "default"
        reply(f)
    elif method == "session/prompt":
        if scenario == "eof":
            sys.exit(0)
        if scenario == "unknown":
            send(id="form", method="session/elicitation", params={"sessionId": sid})
            assert json.loads(sys.stdin.readline())["error"]["code"] == -32601
            continue
        if scenario in ("permission", "cancel"):
            send(id="permission", method="session/request_permission", params={
                "sessionId": sid, "toolCall": {"title": "synthetic"}, "options": [
                    {"optionId": "once", "kind": "allow_once"},
                    {"optionId": "never", "kind": "reject_once"},
                    {"optionId": "persist", "kind": "allow_always"},
                ]})
            response = json.loads(sys.stdin.readline())
            if scenario == "cancel":
                assert response["method"] == "session/cancel"
                response = json.loads(sys.stdin.readline())
                assert response["result"]["outcome"]["outcome"] == "cancelled"
                reply(f, stopReason="cancelled")
                continue
            assert response["id"] == "permission"
            assert response["result"]["outcome"] == {"outcome": "selected", "optionId": "once"}
        update("different-session", "agent_message_chunk", "wrong session ")
        update(sid, "agent_thought_chunk", "private thought ")
        if scenario != "empty":
            update(sid, "agent_message_chunk", "Fixture answer")
        reply(f, stopReason="max_tokens" if scenario == "truncated" else "end_turn")
    else:
        raise AssertionError(method)
'''


class BridgeTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.run_dir = self.root / "run"
        self.fake = self.root / "agy"
        self.fake.write_text(f"#!{sys.executable}\n" + FAKE)
        self.fake.chmod(0o700)
        (self.root / "prompt").write_text("test task")

    def start(self, scenario="", *more):
        cmd = [sys.executable, str(BRIDGE), "run", "--run-dir", str(self.run_dir),
               "--cwd", str(self.root), "--prompt-file", str(self.root / "prompt"),
               "--agy-bin", str(self.fake), "--timeout-seconds", "8", *more]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env={**os.environ, "AGY_FIXTURE": scenario}, text=True)

        def clean():
            if proc.poll() is None:
                proc.terminate()
            proc.communicate(timeout=10)
        self.addCleanup(clean)
        return proc

    def finish(self, proc, code):
        out, err = proc.communicate(timeout=12)
        self.assertEqual(proc.returncode, code, out + err)
        return json.loads((self.run_dir / "result.json").read_text())

    def control(self, command, *extra):
        return subprocess.run([sys.executable, str(BRIDGE), command,
                               "--run-dir", str(self.run_dir), *extra],
                              capture_output=True, text=True, timeout=5)

    def wait_pending(self, proc):
        stop = time.monotonic() + 4
        while time.monotonic() < stop and proc.poll() is None:
            r = self.control("status")
            if r.returncode == 0 and json.loads(r.stdout)["pending"]:
                return json.loads(r.stdout)["pending"][0]["requestId"]
            time.sleep(0.02)
        self.fail("no pending request")

    def test_new_session_uses_sandbox_default_and_only_current_answer(self):
        result = self.finish(self.start(), 0)
        self.assertEqual(result["text"], "Fixture answer")
        self.assertEqual(result["stopReason"], "end_turn")
        self.assertEqual(result["sessionId"], "new-id")
        self.assertEqual(self.run_dir.stat().st_mode & 0o777, 0o700)

    def test_exact_resume(self):
        self.assertEqual(self.finish(self.start("", "--resume", "existing-id"), 0)["sessionId"],
                         "existing-id")

    def test_unadvertised_resume_fails(self):
        self.assertIn("not advertised", self.finish(self.start("no-resume", "--resume", "id"), 1)["error"])

    def test_default_mode_required(self):
        self.assertIn("no prompt sent", self.finish(self.start("no-default"), 1)["error"])

    def test_does_not_log_auth_error_body(self):
        r = self.finish(self.start("auth"), 1)
        self.assertIn("-32000", r["error"])
        self.assertNotIn("do not log token", r["error"])

    def test_only_advertised_one_time_selection(self):
        proc = self.start("permission")
        key = self.wait_pending(proc)
        for option in ("missing", "persist"):
            self.assertNotEqual(self.control("respond", "--request-id", key, "--option-id", option).returncode, 0)
        self.assertEqual(self.control("respond", "--request-id", key, "--option-id", "once").returncode, 0)
        self.finish(proc, 0)
        self.assertNotEqual(self.control("respond", "--request-id", key, "--option-id", "once").returncode, 0)

    def test_cancel_abandons_permission(self):
        proc = self.start("cancel")
        self.wait_pending(proc)
        self.assertEqual(self.control("cancel").returncode, 0)
        self.assertEqual(self.finish(proc, 130)["state"], "cancelled")

    def test_eof_not_success(self):
        self.assertIn("closed stdout", self.finish(self.start("eof"), 1)["error"])

    def test_empty_not_success(self):
        self.assertIn("nonempty", self.finish(self.start("empty"), 1)["error"])

    def test_truncated_not_success(self):
        self.assertEqual(self.finish(self.start("truncated"), 1)["stopReason"], "max_tokens")

    def test_unsupported_reverse_request_fails(self):
        self.assertIn("unsupported server request", self.finish(self.start("unknown"), 1)["error"])


if __name__ == "__main__":
    unittest.main()
