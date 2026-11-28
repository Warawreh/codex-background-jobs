# Codex Background Jobs

Start a long local command, let Codex finish its turn, and wake the same session once when the command exits. The local supervisor waits on the operating system. It makes no model calls while the job is running. The resumed turn uses normal Codex usage.

## Install

```sh
npx skills add warawreh/codex-background-jobs --skill codex-background-jobs --agent codex
```

Add `--global` for use across projects. In Codex, try:

> Use $codex-background-jobs to run the video render. Yield while it runs, then check the finished file and continue in this session.

Or use the runner directly from a clone:

```sh
python skills/codex-background-jobs/scripts/background_job.py start --job-dir .local-jobs/example --next "Inspect the output and continue." -- python -c "print('Job finished')"
```

The launcher reports the job directory and PID. The supervisor writes `state.json`, `stdout.log`, and `stderr.log` locally. When the command succeeds or fails, it calls `codex queue --resume` once with the exit code and paths. It does not put command output into the continuation prompt. Use a fresh directory per attempt and keep local job directories out of source control.

## Token savings

A background job makes zero model calls while it runs. A single blocking tool call also uses zero extra tokens just from waiting. The savings come from skipping repeated Codex status checks and resuming once when the job exits.

In a local sample of 14 status-only checks, the median check used 585 uncached input plus output tokens. At that rate, checking every minute would use about 600 tokens per minute, and checking every 30 seconds would use about 1,200. These estimates exclude cached input and the one-time launch and resume calls. Actual savings vary with polling cadence and session context. These token counts do not directly measure Codex plan usage.

## Requirements

- A local Codex session and Python 3.9 or newer.
- A signed-in [Codex CLI](https://github.com/openai/codex#quickstart) with `queue --resume` and a reachable local daemon. See the [setup and recovery guide](skills/codex-background-jobs/references/setup.md), including Windows setup.
- A command that can run unattended within the current permissions. If the job has multiple steps, have it validate the expected outputs and return a nonzero exit code on failure.

The first resume should be verified with the app open. A queued message is a delivery receipt. Confirm that a new turn actually started before depending on automatic continuation. On hosts that cannot deliver a wake, `--manual` runs the job for later inspection and does not attempt to queue a message.

## Development

```sh
python -m unittest discover -s tests -v
```

The tests exercise actual local command execution and simulate Codex queue responses. To verify the client integration, use the same-session smoke test in the setup guide.

The skill follows the [Agent Skills format](https://agentskills.io/specification), distributes through the [Skills CLI](https://github.com/vercel-labs/skills), and takes inspiration from [Claude Code background commands](https://code.claude.com/docs/en/interactive-mode#background-bash-commands). It uses the installed Codex CLI and does not patch Codex.
