import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "skills/codex-background-jobs/scripts/background_job.py"
spec = importlib.util.spec_from_file_location("background_job", SCRIPT)
job_runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(job_runner)


class BackgroundJobTests(unittest.TestCase):
    def test_detached_command_finishes_after_launcher_exits_and_cannot_be_duplicated(self):
        with tempfile.TemporaryDirectory() as root:
            job = Path(root) / "job with spaces"
            ready = Path(root) / "ready"
            program = (
                "from pathlib import Path; import sys, time\n"
                "deadline = time.monotonic() + 10\n"
                "while not Path(sys.argv[1]).exists() and time.monotonic() < deadline:\n"
                "    time.sleep(0.02)\n"
                "assert Path(sys.argv[1]).exists()\n"
                "print('actual stdout'); raise SystemExit(7)\n"
            )
            if os.name == "nt":
                console_check = (
                    "from ctypes import windll, wintypes\n"
                    "windll.kernel32.GetConsoleWindow.restype = wintypes.HWND\n"
                    "window = windll.kernel32.GetConsoleWindow()\n"
                    "assert not window or not windll.user32.IsWindowVisible(wintypes.HWND(window)), "
                    "'Background worker opened a visible console'\n"
                )
                program = console_check + program
            command = [
                sys.executable, str(SCRIPT), "start", "--job-dir", str(job),
                "--manual", "--next", "Review", "--", sys.executable, "-c", program, str(ready),
            ]
            result = subprocess.run(command, capture_output=True, text=True, timeout=6, check=True)
            self.assertEqual(json.loads(result.stdout)["status"], "running")
            self.assertNotEqual(subprocess.run(command, capture_output=True, timeout=6).returncode, 0)
            ready.touch()
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                state = job_runner.read(job)
                if state["status"] == "finished_manual":
                    break
                time.sleep(0.05)
            self.assertEqual(state["status"], "finished_manual")
            self.assertEqual(
                state["exit_code"], 7, (job / "stderr.log").read_text(encoding="utf-8"),
            )
            self.assertEqual((job / "stdout.log").read_text().strip(), "actual stdout")
            self.assertFalse((job / "wake.stdout.log").exists())

    def test_one_completion_call_distinguishes_warning_and_timeout(self):
        cases = (
            (0, b"", False, "queued"),
            (5, b"Warning: resume failed", False, "queued_resume_unconfirmed"),
            (0, b"", True, "delivery_ambiguous"),
        )
        for exit_code, warning, timeout, expected in cases:
            with self.subTest(status=expected), tempfile.TemporaryDirectory() as root:
                job = Path(root)
                state = {"cwd": root, "thread": "origin", "codex": "codex", "exit_code": exit_code}
                (job / "stdout.log").write_text("arbitrary command output")

                def run(command, **kwargs):
                    self.assertEqual(command[1:4], ["queue", "--thread", "origin"])
                    self.assertEqual(job_runner.read(job)["status"], "sending")
                    self.assertIn(f"exit code {exit_code}", command[-2])
                    self.assertNotIn("arbitrary command output", command[-2])
                    if timeout:
                        raise subprocess.TimeoutExpired(command, 45)
                    kwargs["stderr"].write(warning)
                    return subprocess.CompletedProcess(command, 0)

                with patch.object(job_runner.subprocess, "run", side_effect=run) as fake:
                    job_runner.queue_completion(job, state, "Verify the export")
                    fake.assert_called_once()
                self.assertEqual(job_runner.read(job)["status"], expected)

    def test_missing_daemon_does_not_start_command(self):
        with tempfile.TemporaryDirectory() as root:
            job = Path(root) / "no-daemon"
            env = {**os.environ, "CODEX_THREAD_ID": "00000000-0000-4000-8000-000000000000"}
            result = subprocess.run(
                [sys.executable, str(SCRIPT), "start", "--job-dir", str(job),
                 "--codex", sys.executable, "--next", "Check it", "--", sys.executable, "-c", "pass"],
                env=env, capture_output=True, timeout=6,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(job.exists())


if __name__ == "__main__":
    unittest.main()
