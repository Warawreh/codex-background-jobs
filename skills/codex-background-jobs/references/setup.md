# Local setup and recovery

Use a signed-in Codex CLI that supports `codex queue --help` with `--resume`. Check `codex app-server daemon version`. If it is unreachable, the supported command on compatible packages is `codex app-server daemon start`. Some desktop-bundled executables lack the full daemon package. Use the official standalone [Codex CLI installation](https://github.com/openai/codex#quickstart) in that case. The runner defaults to `codex` from PATH. Use `--codex` to point at a compatible executable. On Windows, point to the actual `codex.exe` rather than an npm `.cmd` shim.

Keep the desktop app open for the first test. Launch a harmless short job, finish the originating turn, and verify that the same session starts a new turn with that exact job's completion message. A busy desktop session may own the thread writer. In that case the CLI can queue a message and warn that it couldn't resume the thread itself. The app can consume the message separately. A receipt alone cannot confirm whether this happened. Verify on the actual client and host before relying on unattended operation.

Run one status check when requested:

```text
python <skill-dir>/scripts/background_job.py status <job-dir>
```

- `running` gives the worker PID. `starting` or `launching` means the supervisor has not yet recorded the worker.
- `queued` means the CLI accepted the completion message without a warning. `queued_resume_unconfirmed` means the CLI accepted it and reported a resume warning. The exact new turn is the evidence of a resume.
- `sending` or `delivery_ambiguous` can indicate an interruption around delivery. Inspect the chat and `wake.stderr.log` before taking any action to avoid a duplicate.
- `finished_manual` means the job ran without automatic delivery. Inspect the exit code and the worker logs.

Local jobs need the host and its execution environment to stay available. This skill does not arrange startup recovery after a reboot, attach to an unrelated running PID, or install a background service on its own. A host that disallows detached jobs requires a supported native background mechanism or a manual continuation.
