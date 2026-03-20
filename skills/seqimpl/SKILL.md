---
name: seqimpl
description: Use this skill when the user wants a list of implementation tasks executed sequentially with fresh non-interactive Codex workers, never in parallel, while preserving the latest repo state between tasks and appending detailed per-worker summaries to summaries/work-summary-<datetime>.md.
---

# Seqimpl

## Overview

Use this skill when the user wants batch implementation through fresh worker runs instead of one long interactive context. The interactive Codex session acts as the orchestrator, launches one fresh `codex exec` worker per task, waits for it to finish, appends a summary entry, then starts the next task against the updated codebase.

## When To Use It

- The user says to use `$seqimpl`.
- The user wants several coding tasks handled sequentially with no overlap.
- The user wants each task to start with fresh worker context while still building on the latest code changes from prior tasks.
- The user wants an audit trail containing the prompt, timing, token usage, and final worker response for every task.

Do not use this skill for parallel execution. This skill guarantees exactly one worker at a time.

## Workflow

1. Parse the user's task list into discrete tasks in the order given.
2. Write those tasks to a temporary JSON file when needed.
3. Run `python skills/seqimpl/scripts/seqimpl.py --tasks-file <file> --cwd <workspace>`.
4. Wait for the script to finish. Do not start a second worker manually while it runs.
5. Review the generated summary file in `summaries/work-summary-<datetime>.md`.
6. Report the outcome and the summary path back to the user.

## Task File Format

Prefer a JSON file. The script accepts either:

```json
{
  "tasks": [
    "Task one",
    "Task two"
  ]
}
```

or:

```json
[
  {"title": "Task one", "prompt": "Implement feature X."},
  {"title": "Task two", "prompt": "Refine feature X and add tests."}
]
```

If only a string is provided, the script derives a short title from the first line.

## Default Command

```bash
python skills/seqimpl/scripts/seqimpl.py \
  --tasks-file /tmp/seqimpl-tasks.json \
  --cwd "$PWD" \
  --model "gpt-5.4" \
  --reasoning-effort "high"
```

Useful options:

- Default worker settings are explicit, not inherited:
  - `model = "gpt-5.4"`
  - `model_reasoning_effort = "high"`
- `--model <model>`: override the default worker model.
- `--reasoning-effort <effort>`: override the default worker reasoning effort.
- `--summary-path <path>`: override the default summary destination.
- `--continue-on-error`: keep going after a failed worker. Default behavior is stop on first failure.

## Worker Prompt Contract

The orchestrator script already sends each worker a strict non-interactive brief. Do not weaken it. Each worker prompt must make clear that:

- the worker is non-interactive
- no user feedback will arrive
- it must make the best educated guess when ambiguity exists
- it should work around blockers with best judgment
- it should complete implementation and verification end to end

## Outputs

For each run, the script creates:

- `summaries/work-summary-<datetime>.md`
- a sibling artifacts directory containing the exact prompt, JSONL event stream, final worker message, and stderr for each worker

The markdown summary is appended after each worker completes and includes:

- task number and title
- start time, finish time, and duration
- explicit model and reasoning effort used for the worker run
- completion status and exit code
- thread id if available
- prompt sent to the worker
- token usage from `codex exec --json`
- final verbatim worker response
- paths to raw artifacts

## Notes

- Workers are launched with `codex exec --ephemeral` so each one starts with fresh conversational context.
- Workers are launched explicitly with:
  - `model = "gpt-5.4"`
  - `model_reasoning_effort = "high"`
- Continuity comes from the updated codebase, not from reused conversation state.
- Because later tasks build on earlier edits, stop-on-error is usually the safer default.
