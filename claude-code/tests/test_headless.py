import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

BRIDGE = Path(__file__).resolve().parents[1] / "scripts/claude_headless.py"
SID = "2a759b83-287d-46f9-9e3e-d4b0883b39a6"
FIXTURE = r'''
import json, os, sys, time
from pathlib import Path
sid = "2a759b83-287d-46f9-9e3e-d4b0883b39a6"
args = sys.argv[1:]
assert args[:10] == ["-p", "--output-format", "stream-json", "--verbose",
    "--permission-mode", "dontAsk", "--max-turns", "20", "--tools", "Read,Glob,Grep"]
assert args[10:] == (["--resume", sid] if os.environ["RESUME"] == "1" else [])
assert sys.stdin.read() == "Synthetic task.\n"
assert Path.cwd().name == "work"
scenario = os.environ["SCENARIO"]
def send(**obj):
    print(json.dumps(obj), flush=True)
if scenario in ("timeout", "cancel"):
    Path("started").touch()
    time.sleep(30)
send(type="system", subtype="init", session_id=sid)
send(type="assistant", message={"content":[{"type":"tool_use","name":"Read","input":{"secret":"not for progress"}}]})
if scenario == "truncated":
    sys.stdout.write('{"type":"result"')
    sys.exit(0)
if scenario == "no-result":
    sys.exit(0)
send(type="result", subtype="error_max_turns" if scenario == "turn-limit" else "success",
     is_error=scenario=="turn-limit", num_turns=0 if scenario=="blocked" else 1, result="" if scenario=="empty" else "Fixture done",
     permission_denials=[{"tool_name":"Edit"}],
     session_id="b48dbee6-ad07-4cb9-919e-97a2b6ecb6ab" if scenario=="mismatch" else sid)
if scenario in ("trailing-notification", "second-result"):
    send(type="system", subtype="task_notification", status="completed")
if scenario == "second-result":
    send(type="result", subtype="success")
if scenario == "nonzero":
    sys.exit(4)
'''


class HeadlessTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.run_dir = self.root / "run"
        self.cwd = self.root / "work"
        self.cwd.mkdir()
        self.fake = self.root / "claude"
        self.fake.write_text(f"#!{sys.executable}\n" + FIXTURE)
        self.fake.chmod(0o700)
        self.prompt = self.root / "prompt"
        self.prompt.write_text("Synthetic task.\n")

    def invocation(self, resume=None, timeout="2"):
        args = [sys.executable, str(BRIDGE), "--cwd", str(self.cwd),
                "--prompt-file", str(self.prompt), "--run-dir", str(self.run_dir),
                "--claude-bin", str(self.fake), "--timeout-seconds", timeout]
        if resume:
            args += ["--resume", resume]
        return args

    def execute(self, scenario="", resume=None):
        return subprocess.run(self.invocation(resume), capture_output=True, text=True, timeout=9,
                              env={**os.environ, "SCENARIO": scenario, "RESUME": str(int(bool(resume)))})

    def receipt(self):
        return json.loads((self.run_dir / "result.json").read_text())

    def check_failure(self, scenario, message, resume=None):
        run = self.execute(scenario, resume)
        self.assertNotEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(self.receipt()["state"], "failed")
        self.assertIn(message, self.receipt()["error"])

    def test_success_and_private_status(self):
        run = self.execute()
        self.assertEqual(run.returncode, 0, run.stderr)
        result = self.receipt()
        self.assertEqual(result["text"], "Fixture done")
        self.assertEqual(result["sessionId"], SID)
        self.assertEqual(result["deniedCount"], 1)
        self.assertIn('"event": "tool_use"', run.stdout)
        self.assertNotIn("not for progress", run.stdout)
        self.assertEqual(self.run_dir.stat().st_mode & 0o777, 0o700)

    def test_exact_resume(self):
        self.assertEqual(self.execute(resume=SID).returncode, 0)
        self.assertEqual(self.receipt()["sessionId"], SID)

    def test_name_is_not_a_resume_id(self):
        self.assertNotEqual(self.execute(resume="session name").returncode, 0)
        self.assertFalse(self.run_dir.exists())

    def test_mismatched_session(self):
        self.check_failure("mismatch", "different session", resume=SID)

    def test_blocked_hook_is_not_a_success(self):
        self.check_failure("blocked", "no model turn")
        self.assertEqual(self.receipt()["numTurns"], 0)
        self.assertEqual(self.receipt()["text"], "")

    def test_trailing_notification_does_not_replace_result(self):
        self.assertEqual(self.execute("trailing-notification").returncode, 0)
        self.assertEqual(self.receipt()["text"], "Fixture done")

    def test_empty_result(self):
        self.check_failure("empty", "no final text")

    def test_truncated_result(self):
        self.check_failure("truncated", "without a complete result")

    def test_missing_result(self):
        self.check_failure("no-result", "without a complete result")

    def test_second_result(self):
        self.check_failure("second-result", "unexpected event after result")

    def test_turn_limit(self):
        self.check_failure("turn-limit", "did not report success")
        self.assertEqual(self.receipt()["subtype"], "error_max_turns")

    def test_nonzero_exit_overrides_success_frame(self):
        self.check_failure("nonzero", "exited nonzero")

    def test_timeout(self):
        self.check_failure("timeout", "deadline exceeded")


    def test_cancelled_foreground_run(self):
        proc = subprocess.Popen(self.invocation(timeout="20"), stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True,
                                env={**os.environ, "SCENARIO": "cancel", "RESUME": "0"})
        try:
            deadline = time.monotonic() + 3
            while not (self.cwd / "started").exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue((self.cwd / "started").exists())
            proc.send_signal(signal.SIGINT)
            proc.communicate(timeout=6)
            self.assertEqual(proc.returncode, 130)
            self.assertEqual(self.receipt()["state"], "cancelled")
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.communicate(timeout=6)


if __name__ == "__main__":
    unittest.main()
