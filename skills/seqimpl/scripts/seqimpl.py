#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from textwrap import dedent
from time import perf_counter

DEFAULT_MODEL = "gpt-5.4"
DEFAULT_REASONING_EFFORT = "high"


@dataclass
class TaskSpec:
    title: str
    prompt: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def format_timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def format_run_stamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y%m%d-%H%M%SZ")


def derive_title(prompt: str, index: int) -> str:
    first_line = next((line.strip() for line in prompt.splitlines() if line.strip()), "")
    if not first_line:
        return f"Task {index}"
    trimmed = " ".join(first_line.split())
    return trimmed[:96] + ("..." if len(trimmed) > 96 else "")


def parse_tasks_payload(raw: str) -> list[TaskSpec]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        tasks = []
        for index, line in enumerate(raw.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("- "):
                stripped = stripped[2:].strip()
            elif stripped[:2].isdigit() and stripped[2:3] == ".":
                stripped = stripped[3:].strip()
            tasks.append(TaskSpec(title=derive_title(stripped, index), prompt=stripped))
        if tasks:
            return tasks
        raise ValueError("Tasks file is neither valid JSON nor a usable line-based task list.")

    if isinstance(data, dict):
        data = data.get("tasks")

    if not isinstance(data, list) or not data:
        raise ValueError("Tasks payload must contain a non-empty list or a dict with a non-empty 'tasks' list.")

    tasks: list[TaskSpec] = []
    for index, item in enumerate(data, start=1):
        if isinstance(item, str):
            prompt = item.strip()
            if not prompt:
                raise ValueError(f"Task {index} is blank.")
            tasks.append(TaskSpec(title=derive_title(prompt, index), prompt=prompt))
            continue
        if isinstance(item, dict):
            prompt = str(item.get("prompt", "")).strip()
            if not prompt:
                raise ValueError(f"Task {index} is missing a non-empty 'prompt'.")
            title = str(item.get("title", "")).strip() or derive_title(prompt, index)
            tasks.append(TaskSpec(title=title, prompt=prompt))
            continue
        raise ValueError(f"Task {index} must be a string or an object with 'prompt'.")
    return tasks


def load_tasks(tasks_file: Path | None, inline_tasks: list[str]) -> list[TaskSpec]:
    if tasks_file and inline_tasks:
        raise ValueError("Use either --tasks-file or repeated --task, not both.")
    if tasks_file:
        return parse_tasks_payload(tasks_file.read_text(encoding="utf-8"))
    if inline_tasks:
        return [TaskSpec(title=derive_title(task, index), prompt=task) for index, task in enumerate(inline_tasks, start=1)]
    raise ValueError("Provide --tasks-file or at least one --task.")


def build_worker_prompt(task: TaskSpec, workspace: Path) -> str:
    return dedent(
        f"""
        You are a fresh non-interactive Codex worker running inside the repository at:
        {workspace}

        No user feedback will arrive after this prompt.
        If anything is ambiguous, make the best educated guess and continue.
        If blockers arise, use your best judgment to work around them instead of stopping.
        Complete the task end to end on your own, including implementation and verification when feasible.

        Requirements:
        - Inspect the relevant code before editing.
        - Make changes directly in the current workspace.
        - Run relevant verification commands when feasible.
        - Do not ask the user questions.
        - In the final response, include:
          1. what changed
          2. verification run and result
          3. assumptions or blockers, if any

        Task title: {task.title}

        Task:
        {task.prompt}
        """
    ).strip() + "\n"


def append_run_header(summary_path: Path, args: argparse.Namespace, task_count: int, started_at: datetime) -> None:
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    header = dedent(
        f"""\
        # Sequential Work Summary

        - Run started: {format_timestamp(started_at)}
        - Workspace: `{Path(args.cwd).resolve()}`
        - Task count: {task_count}
        - Model: `{args.model}`
        - Reasoning effort: `{args.reasoning_effort}`
        - Continue on error: `{args.continue_on_error}`

        ---

        """
    )
    summary_path.write_text(header, encoding="utf-8")


def parse_usage(events_path: Path) -> tuple[str | None, dict[str, int]]:
    thread_id = None
    usage = {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0}
    for line in events_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "thread.started":
            thread_id = event.get("thread_id")
        if event.get("type") == "turn.completed":
            raw_usage = event.get("usage") or {}
            for key in usage:
                usage[key] = int(raw_usage.get(key, 0) or 0)
    return thread_id, usage


def markdown_code_block(text: str) -> str:
    cleaned = text.rstrip("\n")
    if not cleaned:
        cleaned = "(empty)"
    return f"```\n{cleaned}\n```"


def append_worker_summary(
    summary_path: Path,
    index: int,
    task: TaskSpec,
    worker_prompt: str,
    started_at: datetime,
    finished_at: datetime,
    duration_seconds: float,
    exit_code: int,
    thread_id: str | None,
    model: str,
    reasoning_effort: str,
    usage: dict[str, int],
    final_response: str,
    events_path: Path,
    last_message_path: Path,
    prompt_path: Path,
    stderr_path: Path,
) -> None:
    total_tokens = usage["input_tokens"] + usage["output_tokens"]
    section = "\n".join(
        [
            f"## Worker {index}: {task.title}",
            "",
            f"- Status: `{'success' if exit_code == 0 else 'failed'}`",
            f"- Exit code: `{exit_code}`",
            f"- Started: {format_timestamp(started_at)}",
            f"- Finished: {format_timestamp(finished_at)}",
            f"- Duration seconds: `{duration_seconds:.2f}`",
            f"- Thread id: `{thread_id or 'unknown'}`",
            f"- Model: `{model}`",
            f"- Reasoning effort: `{reasoning_effort}`",
            "- Token usage:",
            f"  - input: `{usage['input_tokens']}`",
            f"  - cached input: `{usage['cached_input_tokens']}`",
            f"  - output: `{usage['output_tokens']}`",
            f"  - total input+output: `{total_tokens}`",
            f"- Prompt file: `{prompt_path}`",
            f"- Events log: `{events_path}`",
            f"- Final response file: `{last_message_path}`",
            f"- Stderr file: `{stderr_path}`",
            "",
            "### Prompt Sent",
            "",
            markdown_code_block(worker_prompt),
            "",
            "### Final Worker Response",
            "",
            markdown_code_block(final_response),
            "",
            "---",
            "",
        ],
    )
    with summary_path.open("a", encoding="utf-8") as handle:
        handle.write(section)


def run_worker(
    index: int,
    task: TaskSpec,
    args: argparse.Namespace,
    artifacts_dir: Path,
) -> int:
    started_at = utc_now()
    started_perf = perf_counter()
    worker_prompt = build_worker_prompt(task, Path(args.cwd).resolve())

    events_path = artifacts_dir / f"worker-{index:02d}-events.jsonl"
    last_message_path = artifacts_dir / f"worker-{index:02d}-last.txt"
    stderr_path = artifacts_dir / f"worker-{index:02d}-stderr.txt"
    prompt_path = artifacts_dir / f"worker-{index:02d}-prompt.txt"
    prompt_path.write_text(worker_prompt, encoding="utf-8")

    command = [
        "codex",
        "exec",
        "--json",
        "--ephemeral",
        "--dangerously-bypass-approvals-and-sandbox",
        "--model",
        args.model,
        "-c",
        f'model_reasoning_effort="{args.reasoning_effort}"',
        "-C",
        str(Path(args.cwd).resolve()),
        "--output-last-message",
        str(last_message_path),
        "-",
    ]

    result = subprocess.run(
        command,
        input=worker_prompt,
        text=True,
        capture_output=True,
        check=False,
    )

    finished_at = utc_now()
    duration_seconds = perf_counter() - started_perf

    events_path.write_text(result.stdout or "", encoding="utf-8")
    stderr_path.write_text(result.stderr or "", encoding="utf-8")
    final_response = last_message_path.read_text(encoding="utf-8") if last_message_path.exists() else ""
    thread_id, usage = parse_usage(events_path)

    append_worker_summary(
        summary_path=args.summary_path,
        index=index,
        task=task,
        worker_prompt=worker_prompt,
        started_at=started_at,
        finished_at=finished_at,
        duration_seconds=duration_seconds,
        exit_code=result.returncode,
        thread_id=thread_id,
        model=args.model,
        reasoning_effort=args.reasoning_effort,
        usage=usage,
        final_response=final_response,
        events_path=events_path,
        last_message_path=last_message_path,
        prompt_path=prompt_path,
        stderr_path=stderr_path,
    )
    return result.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="Run fresh Codex workers sequentially and append per-worker summaries.")
    parser.add_argument("--tasks-file", type=Path, help="Path to a JSON task file or a simple line-based task list.")
    parser.add_argument("--task", action="append", default=[], help="Inline task prompt. Repeatable.")
    parser.add_argument("--cwd", default=".", help="Workspace root for worker execution.")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"Worker model. Default: {DEFAULT_MODEL}.")
    parser.add_argument(
        "--reasoning-effort",
        default=DEFAULT_REASONING_EFFORT,
        help=f'Worker reasoning effort via config override. Default: {DEFAULT_REASONING_EFFORT}.',
    )
    parser.add_argument("--summary-path", type=Path, help="Optional summary markdown path.")
    parser.add_argument("--continue-on-error", action="store_true", help="Keep running later tasks after a worker failure.")
    args = parser.parse_args()

    tasks = load_tasks(args.tasks_file, args.task)
    workspace = Path(args.cwd).resolve()
    run_started_at = utc_now()

    if args.summary_path is None:
        args.summary_path = workspace / "summaries" / f"work-summary-{format_run_stamp(run_started_at)}.md"
    else:
        args.summary_path = args.summary_path.resolve()

    artifacts_dir = args.summary_path.parent / f"{args.summary_path.stem}-artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    append_run_header(args.summary_path, args, len(tasks), run_started_at)

    failures = 0
    for index, task in enumerate(tasks, start=1):
        exit_code = run_worker(index=index, task=task, args=args, artifacts_dir=artifacts_dir)
        if exit_code != 0:
            failures += 1
            if not args.continue_on_error:
                break

    print(str(args.summary_path))
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
