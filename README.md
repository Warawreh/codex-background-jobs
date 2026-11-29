# Codex Background Jobs

Start a long local command, let Codex finish its turn, and wake the same session once when the command exits. The local supervisor waits on the operating system. It makes no model calls while the job is running. The resumed turn uses normal Codex usage.

## Demo

Watch a background job finish and wake the same Codex session in 22 seconds.

https://github.com/user-attachments/assets/1ec0cf70-afdb-4469-aa3c-78c046ae3b44

[Open the demo MP4](assets/demo.mp4).

## Install

```sh
npx skills add warawreh/codex-background-jobs --skill codex-background-jobs --agent codex
```

Add `--global` for use across projects.

You can also paste this prompt into Codex to install the skill globally.

```text
Install the codex-background-jobs skill globally for Codex from https://github.com/Warawreh/codex-background-jobs. Verify the installation and show me how to invoke the skill.
```

After installation, try this in Codex.

> Use $codex-background-jobs to run the video render. Yield while it runs, then check the finished file and continue in this session.

Or use the runner directly from a clone:

```sh
python skills/codex-background-jobs/scripts/background_job.py start --job-dir .local-jobs/example --next "Inspect the output and continue." -- python -c "print('Job finished')"
```

The launcher reports the job directory and PID. The supervisor writes `state.json`, `stdout.log`, and `stderr.log` locally. When the command succeeds or fails, it calls `codex queue --resume` once with the exit code and paths. It does not put command output into the continuation prompt. Use a fresh directory per attempt and keep local job directories out of source control.

## Token savings

The supervisor makes zero model calls while a job runs. The savings depend on how often Codex would otherwise call the model to check its status.

| How Codex would wait | Model checks per minute | Estimated tokens saved per minute |
| --- | ---: | ---: |
| One blocking tool call | 0 | 0 |
| Check every 60 seconds | 1 | ~600 |
| Check every 30 seconds | 2 | ~1,200 |

Estimates use the median of 14 local status-only checks (585 uncached input and output tokens per check). They exclude cached input and the one-time launch and resume calls. Savings vary with session context and do not translate directly into Codex plan usage.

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
