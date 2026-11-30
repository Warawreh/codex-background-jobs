"""Launch a local job and queue one completion message for an existing Codex thread."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from uuid import UUID


# A detached supervisor has no console for Windows child processes to inherit.
WINDOWLESS = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save(job, state, **fields):
    state.update(fields, updated_at=timestamp())
    pending = job / "state.tmp"
    pending.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    pending.replace(job / "state.json")


def read(job):
    return json.loads((job / "state.json").read_text(encoding="utf-8"))


def check_daemon(codex):
    result = subprocess.run(
        [codex, "app-server", "daemon", "version"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=8, **WINDOWLESS,
    )
    if result.returncode or json.loads(result.stdout).get("status") != "running":
        raise ValueError("The local Codex daemon is unavailable. See references/setup.md.")


def run_worker(command, job, state):
    with (job / "stdout.log").open("wb") as stdout, (job / "stderr.log").open("wb") as stderr:
        try:
            with subprocess.Popen(
                command, cwd=state["cwd"], stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                **WINDOWLESS,
            ) as child:
                save(job, state, status="running", worker_pid=child.pid)
                return child.wait()
        except OSError as exc:
            stderr.write((f"{exc}\n").encode("utf-8", errors="replace"))
            return 1


def queue_completion(job, state, next_action):
    exit_code = state["exit_code"]
    outcome = f"finished with exit code {exit_code}"
    if exit_code == 0:
        next_step = next_action
    else:
        next_step = "Inspect the failure and recover from existing checkpoints if appropriate."
    message = (
        f"[Local job completion] {job.name} {outcome}.\n"
        f"Working directory: {state['cwd']}\n"
        f"Job record and logs: {job}\n"
        f"{next_step}"
    )
    save(job, state, status="sending")
    with (job / "wake.stdout.log").open("wb") as stdout, (job / "wake.stderr.log").open("wb") as stderr:
        try:
            result = subprocess.run(
                [state["codex"], "queue", "--thread", state["thread"], "--message", message, "--resume"],
                cwd=state["cwd"], stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, timeout=45,
                **WINDOWLESS,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            save(job, state, status="delivery_ambiguous", wake_error=type(exc).__name__)
            return
    status = "queued"
    if result.returncode:
        status = "delivery_ambiguous"
    elif (job / "wake.stderr.log").read_bytes().strip():
        status = "queued_resume_unconfirmed"
    output = (job / "wake.stdout.log").read_text(encoding="utf-8", errors="replace")
    message_id = re.search(r"Queued message ([0-9a-f-]{36})", output, re.IGNORECASE)
    save(job, state, status=status, wake_exit_code=result.returncode,
         message_id=message_id.group(1) if message_id else None)


def start(args, job):
    state = {"status": "starting", "cwd": str(args.cwd.resolve())}
    if not Path(state["cwd"]).is_dir():
        raise ValueError("The working directory does not exist.")
    if not args.manual:
        thread = args.thread or os.environ.get("CODEX_THREAD_ID")
        if not thread:
            raise ValueError("Supply --thread or run from a session with CODEX_THREAD_ID.")
        codex = shutil.which(args.codex)
        if not codex or Path(codex).suffix.lower() in {".bat", ".cmd"}:
            raise ValueError("Point --codex at the Codex executable. See references/setup.md.")
        state.update(thread=str(UUID(thread)), codex=str(Path(codex).resolve()))
        check_daemon(state["codex"])

    job.mkdir(parents=True, exist_ok=False)
    save(job, state, started_at=timestamp())
    options = (
        {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
        if os.name == "nt" else {"start_new_session": True}
    )
    with (job / "supervisor.log").open("wb") as log:
        try:
            worker = subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve()), "_run", *sys.argv[2:]],
                stdin=subprocess.DEVNULL, stdout=log, stderr=log, **options,
            )
        except OSError:
            save(job, state, status="launch_failed")
            raise
    # A short startup handshake, never a wait for the actual job.
    for _ in range(30):
        state = read(job)
        if state["status"] not in {"starting", "launching"}:
            break
        if worker.poll() is not None:
            raise ValueError(f"Supervisor exited at startup. See {job / 'supervisor.log'}.")
        time.sleep(0.05)
    print(json.dumps({"job_dir": str(job), "supervisor_pid": worker.pid, **state}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("status").add_argument("job_dir", type=Path)
    for action in ("start", "_run"):
        command = actions.add_parser(action)
        command.add_argument("--job-dir", type=Path, required=True)
        command.add_argument("--cwd", type=Path, default=Path.cwd())
        command.add_argument("--next", required=True)
        command.add_argument("--thread")
        command.add_argument("--codex", default="codex")
        command.add_argument("--manual", action="store_true")
        command.add_argument("argv", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    job = args.job_dir.resolve()
    if args.action == "status":
        print(json.dumps(read(job), indent=2))
        return
    command = args.argv[1:] if args.argv[:1] == ["--"] else args.argv
    if not command or not args.next.strip():
        parser.error("Supply a program after -- and a continuation via --next.")
    if args.action == "start":
        start(args, job)
        return
    state = read(job)
    if state["status"] != "starting":
        raise ValueError("This job already launched. Inspect its state before retrying.")
    save(job, state, status="launching", supervisor_pid=os.getpid())
    exit_code = run_worker(command, job, state)
    save(job, state, status="finished_manual" if args.manual else "finished",
         exit_code=exit_code, finished_at=timestamp())
    if not args.manual:
        queue_completion(job, state, args.next)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
