#!/usr/bin/env python3
"""Run trigger evaluation for a skill description.

The default backend targets Claude Code, but the command invocation and
trigger-detection strategy can be configured for other assistant environments.

Commands run without a shell: templates are split into arguments and the
placeholders are filled in per argument (see scripts.utils.render_command).
"""

import argparse
import json
import os
import select
import subprocess
import sys
import time
import uuid
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from scripts.utils import parse_skill_md, render_command

DEFAULT_CLAUDE_COMMAND = (
    "claude -p {query} --output-format stream-json "
    "--verbose --include-partial-messages {model_arg}"
)
# {trust_arg} expands to --trust only with --trust-workspace. Headless
# cursor-agent refuses to run in a workspace that has not been trusted yet.
DEFAULT_CURSOR_COMMAND = (
    "cursor-agent -p --output-format stream-json --stream-partial-output "
    "{trust_arg} --workspace {project_root} {model_arg} {query}"
)
TRUST_WORKSPACE_HELP = (
    "Pass --trust to cursor-agent so headless runs work in a workspace you have not "
    "trusted in Cursor yet. Only use it for a workspace whose contents you trust: "
    "headless cursor-agent has full tool access, including shell and file writes."
)


def find_project_root(root_marker: str | None = ".claude", explicit_root: str | None = None) -> Path:
    """Resolve the project root for skill injection.

    If `explicit_root` is provided, use it directly. Otherwise walk upward from
    the current working directory looking for `root_marker`. If no marker is
    found, fall back to the current working directory.
    """
    if explicit_root:
        return Path(explicit_root).resolve()

    current = Path.cwd()
    if not root_marker:
        return current

    for parent in [current, *current.parents]:
        if (parent / root_marker).exists():
            return parent
    return current


def resolve_backend_config(
    backend: str = "claude",
    *,
    root_marker: str | None = None,
    skills_dir: str | None = None,
    eval_command: str | None = None,
    trigger_detection: str | None = None,
    trigger_substring: str | None = None,
    unset_env_vars: list[str] | None = None,
    trust_workspace: bool = False,
) -> dict:
    """Return a normalized backend configuration dictionary."""
    backend = backend.lower()
    unset_env_vars = unset_env_vars or ["CLAUDECODE"]

    if backend == "claude":
        return {
            "backend": "claude",
            "root_marker": root_marker if root_marker is not None else ".claude",
            "skills_dir": skills_dir or ".claude/commands",
            "eval_command": eval_command or DEFAULT_CLAUDE_COMMAND,
            "trigger_detection": "claude-stream",
            "trigger_substring": None,
            "unset_env_vars": unset_env_vars,
            "trust_workspace": trust_workspace,
        }

    if backend == "cursor":
        return {
            "backend": "cursor",
            "root_marker": root_marker if root_marker is not None else ".cursor",
            "skills_dir": skills_dir or ".cursor/skills",
            "eval_command": eval_command or DEFAULT_CURSOR_COMMAND,
            "trigger_detection": "cursor-stream",
            "trigger_substring": None,
            "unset_env_vars": unset_env_vars if unset_env_vars else [],
            "trust_workspace": trust_workspace,
        }

    if backend == "generic":
        if not skills_dir:
            raise ValueError("--skills-dir is required for the generic backend")
        if not eval_command:
            raise ValueError("--eval-command is required for the generic backend")

        detection = trigger_detection or "substring"
        if detection == "substring" and not trigger_substring:
            raise ValueError("--trigger-substring is required when using substring detection")

        return {
            "backend": "generic",
            "root_marker": root_marker,
            "skills_dir": skills_dir,
            "eval_command": eval_command,
            "trigger_detection": detection,
            "trigger_substring": trigger_substring,
            "unset_env_vars": unset_env_vars,
            "trust_workspace": trust_workspace,
        }

    raise ValueError(f"Unsupported backend: {backend}")


def _template_values(
    *,
    query: str,
    model: str | None,
    skill_name: str,
    skill_file_path: Path,
    project_root: Path,
) -> dict[str, str]:
    values = {
        "query": query,
        "model": model or "",
        "skill_name": skill_name,
        "skill_file_path": str(skill_file_path),
        "skill_file_name": skill_file_path.name,
        "project_root": str(project_root),
    }
    # *_quoted names are kept so existing templates still render. Without a
    # shell there is nothing to quote, so they carry the raw value.
    values.update({f"{key}_quoted": value for key, value in list(values.items())})
    return values


def _template_list_values(model: str | None, trust_workspace: bool) -> dict[str, list[str]]:
    return {
        "model_arg": ["--model", model] if model else [],
        "trust_arg": ["--trust"] if trust_workspace else [],
    }


def _prompt_argument(query: str) -> str:
    # A prompt starting with "-" would be parsed as a CLI option.
    return " " + query if query.startswith("-") else query


def _sanitized_env(unset_env_vars: list[str]) -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in unset_env_vars}


def _detect_via_claude_stream(process: subprocess.Popen, clean_name: str, timeout: int) -> bool:
    triggered = False
    start_time = time.time()
    buffer = ""
    pending_tool_name = None
    accumulated_json = ""

    while time.time() - start_time < timeout:
        if process.poll() is not None:
            remaining = process.stdout.read()
            if remaining:
                buffer += remaining.decode("utf-8", errors="replace")
            break

        ready, _, _ = select.select([process.stdout], [], [], 1.0)
        if not ready:
            continue

        chunk = os.read(process.stdout.fileno(), 8192)
        if not chunk:
            break
        buffer += chunk.decode("utf-8", errors="replace")

        while "\n" in buffer:
            line, buffer = buffer.split("\n", 1)
            line = line.strip()
            if not line:
                continue

            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue

            if event.get("type") == "stream_event":
                stream_event = event.get("event", {})
                stream_type = stream_event.get("type", "")

                if stream_type == "content_block_start":
                    block = stream_event.get("content_block", {})
                    if block.get("type") == "tool_use":
                        tool_name = block.get("name", "")
                        if tool_name in ("Skill", "Read"):
                            pending_tool_name = tool_name
                            accumulated_json = ""
                        else:
                            return False

                elif stream_type == "content_block_delta" and pending_tool_name:
                    delta = stream_event.get("delta", {})
                    if delta.get("type") == "input_json_delta":
                        accumulated_json += delta.get("partial_json", "")
                        if clean_name in accumulated_json:
                            return True

                elif stream_type in ("content_block_stop", "message_stop"):
                    if pending_tool_name:
                        return clean_name in accumulated_json
                    if stream_type == "message_stop":
                        return False

            elif event.get("type") == "assistant":
                message = event.get("message", {})
                for content_item in message.get("content", []):
                    if content_item.get("type") != "tool_use":
                        continue
                    tool_name = content_item.get("name", "")
                    tool_input = content_item.get("input", {})
                    if tool_name == "Skill" and clean_name in tool_input.get("skill", ""):
                        triggered = True
                    elif tool_name == "Read" and clean_name in tool_input.get("file_path", ""):
                        triggered = True
                    return triggered

            elif event.get("type") == "result":
                return triggered

    return triggered


def _detect_via_cursor_stream(process: subprocess.Popen, *, skill_file: Path, timeout: int) -> bool:
    start_time = time.time()
    buffer = ""
    skill_path_str = str(skill_file)

    while time.time() - start_time < timeout:
        if process.poll() is not None:
            remaining = process.stdout.read()
            if remaining:
                buffer += remaining.decode("utf-8", errors="replace")
            break

        ready, _, _ = select.select([process.stdout], [], [], 1.0)
        if not ready:
            continue

        chunk = os.read(process.stdout.fileno(), 8192)
        if not chunk:
            break
        buffer += chunk.decode("utf-8", errors="replace")

        while "\n" in buffer:
            line, buffer = buffer.split("\n", 1)
            line = line.strip()
            if not line:
                continue

            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue

            if event.get("type") != "tool_call":
                continue

            tool_call = event.get("tool_call", {})
            read_call = tool_call.get("readToolCall")
            if not read_call:
                continue

            args = read_call.get("args", {})
            result = read_call.get("result", {})
            candidate_paths = []
            if "path" in args:
                candidate_paths.append(args["path"])

            success = result.get("success", {})
            if "path" in success:
                candidate_paths.append(success["path"])

            if any(path == skill_path_str for path in candidate_paths):
                return True

    return skill_path_str in buffer


def _detect_via_substring(
    process: subprocess.Popen,
    *,
    trigger_substring: str,
    timeout: int,
) -> bool:
    start_time = time.time()
    buffer = ""

    while time.time() - start_time < timeout:
        if process.poll() is not None:
            remaining = process.stdout.read()
            if remaining:
                buffer += remaining.decode("utf-8", errors="replace")
            break

        ready, _, _ = select.select([process.stdout], [], [], 1.0)
        if not ready:
            continue

        chunk = os.read(process.stdout.fileno(), 8192)
        if not chunk:
            break
        buffer += chunk.decode("utf-8", errors="replace")
        if trigger_substring in buffer:
            return True

    return trigger_substring in buffer


def run_single_query(
    query: str,
    skill_name: str,
    skill_description: str,
    timeout: int,
    project_root: str,
    backend_config: dict,
    model: str | None = None,
) -> bool:
    """Run a single query and return whether the skill was triggered."""
    unique_id = uuid.uuid4().hex[:8]
    clean_name = f"{skill_name}-skill-{unique_id}"
    skills_dir = Path(project_root) / backend_config["skills_dir"]
    if backend_config["backend"] == "cursor":
        skill_dir = skills_dir / clean_name
        skill_file = skill_dir / "SKILL.md"
    else:
        skill_dir = None
        skill_file = skills_dir / f"{clean_name}.md"

    try:
        if skill_dir is not None:
            skill_dir.mkdir(parents=True, exist_ok=True)
        else:
            skills_dir.mkdir(parents=True, exist_ok=True)
        indented_desc = "\n  ".join(skill_description.split("\n"))
        skill_file.write_text(
            "---\n"
            "description: |\n"
            f"  {indented_desc}\n"
            "---\n\n"
            f"# {skill_name}\n\n"
            f"This skill handles: {skill_description}\n"
        )

        values = _template_values(
            query=query,
            model=model,
            skill_name=skill_name,
            skill_file_path=skill_file,
            project_root=Path(project_root),
        )
        argv = render_command(
            backend_config["eval_command"],
            {**values, "query": _prompt_argument(query), "query_quoted": _prompt_argument(query)},
            _template_list_values(model, backend_config.get("trust_workspace", False)),
        )
        env = _sanitized_env(backend_config["unset_env_vars"])
        process = subprocess.Popen(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=project_root,
            env=env,
        )

        try:
            if backend_config["trigger_detection"] == "claude-stream":
                return _detect_via_claude_stream(process, clean_name, timeout)

            if backend_config["trigger_detection"] == "cursor-stream":
                return _detect_via_cursor_stream(
                    process,
                    skill_file=skill_file,
                    timeout=timeout,
                )

            if backend_config["trigger_detection"] == "substring":
                trigger_substring = backend_config["trigger_substring"].format(
                    **values,
                    **{k: " ".join(v) for k, v in _template_list_values(model, False).items()},
                ).strip()
                return _detect_via_substring(
                    process,
                    trigger_substring=trigger_substring,
                    timeout=timeout,
                )

            raise ValueError(
                f"Unsupported trigger detection mode: {backend_config['trigger_detection']}"
            )
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    finally:
        if skill_file.exists():
            skill_file.unlink()
        if skill_dir is not None and skill_dir.exists():
            skill_dir.rmdir()


def run_eval(
    eval_set: list[dict],
    skill_name: str,
    description: str,
    num_workers: int,
    timeout: int,
    project_root: Path,
    backend_config: dict,
    runs_per_query: int = 1,
    trigger_threshold: float = 0.5,
    model: str | None = None,
) -> dict:
    """Run the full eval set and return results."""
    results = []

    with ProcessPoolExecutor(max_workers=num_workers) as executor:
        future_to_info = {}
        for item in eval_set:
            for run_idx in range(runs_per_query):
                future = executor.submit(
                    run_single_query,
                    item["query"],
                    skill_name,
                    description,
                    timeout,
                    str(project_root),
                    backend_config,
                    model,
                )
                future_to_info[future] = (item, run_idx)

        query_triggers: dict[str, list[bool]] = {}
        query_items: dict[str, dict] = {}
        for future in as_completed(future_to_info):
            item, _ = future_to_info[future]
            query = item["query"]
            query_items[query] = item
            if query not in query_triggers:
                query_triggers[query] = []
            try:
                query_triggers[query].append(future.result())
            except Exception as exc:
                print(f"Warning: query failed: {exc}", file=sys.stderr)
                query_triggers[query].append(False)

    for query, triggers in query_triggers.items():
        item = query_items[query]
        trigger_rate = sum(triggers) / len(triggers)
        should_trigger = item["should_trigger"]
        did_pass = trigger_rate >= trigger_threshold if should_trigger else trigger_rate < trigger_threshold
        results.append(
            {
                "query": query,
                "should_trigger": should_trigger,
                "trigger_rate": trigger_rate,
                "triggers": sum(triggers),
                "runs": len(triggers),
                "pass": did_pass,
            }
        )

    passed = sum(1 for result in results if result["pass"])
    total = len(results)

    return {
        "skill_name": skill_name,
        "description": description,
        "results": results,
        "summary": {
            "total": total,
            "passed": passed,
            "failed": total - passed,
        },
    }


def main():
    parser = argparse.ArgumentParser(description="Run trigger evaluation for a skill description")
    parser.add_argument("--eval-set", required=True, help="Path to eval set JSON file")
    parser.add_argument("--skill-path", required=True, help="Path to skill directory")
    parser.add_argument("--description", default=None, help="Override description to test")
    parser.add_argument("--num-workers", type=int, default=10, help="Number of parallel workers")
    parser.add_argument("--timeout", type=int, default=30, help="Timeout per query in seconds")
    parser.add_argument("--runs-per-query", type=int, default=3, help="Number of runs per query")
    parser.add_argument("--trigger-threshold", type=float, default=0.5, help="Trigger rate threshold")
    parser.add_argument("--model", default=None, help="Optional model identifier for the eval command")
    parser.add_argument(
        "--backend",
        choices=["claude", "cursor", "generic"],
        default="claude",
        help="Trigger-eval backend. 'claude' and 'cursor' use real built-in defaults; 'generic' uses a custom command",
    )
    parser.add_argument("--project-root", default=None, help="Explicit project root for skill injection")
    parser.add_argument(
        "--root-marker",
        default=None,
        help="Directory marker used to locate the project root when --project-root is not set",
    )
    parser.add_argument(
        "--skills-dir",
        default=None,
        help="Skill directory relative to the project root. Default: '.claude/commands' for the Claude backend",
    )
    parser.add_argument(
        "--eval-command",
        default=None,
        help=(
            "Command template used to execute the query. It is split into arguments and "
            "run without a shell. Supported placeholders: {query}, {model}, {model_arg}, "
            "{trust_arg}, {skill_name}, {skill_file_path}, {skill_file_name}, {project_root}"
        ),
    )
    parser.add_argument("--trust-workspace", action="store_true", help=TRUST_WORKSPACE_HELP)
    parser.add_argument(
        "--trigger-detection",
        choices=["claude-stream", "cursor-stream", "substring"],
        default=None,
        help="How to detect that the skill triggered. Default is backend-specific",
    )
    parser.add_argument(
        "--trigger-substring",
        default=None,
        help=(
            "Substring template used by substring detection. Supports the same placeholders "
            "as --eval-command"
        ),
    )
    parser.add_argument(
        "--unset-env-var",
        action="append",
        default=[],
        help="Environment variable to remove before launching the eval command. Repeat as needed",
    )
    parser.add_argument("--verbose", action="store_true", help="Print progress to stderr")
    args = parser.parse_args()

    eval_set = json.loads(Path(args.eval_set).read_text())
    skill_path = Path(args.skill_path)

    if not (skill_path / "SKILL.md").exists():
        print(f"Error: No SKILL.md found at {skill_path}", file=sys.stderr)
        sys.exit(1)

    try:
        backend_config = resolve_backend_config(
            args.backend,
            root_marker=args.root_marker,
            skills_dir=args.skills_dir,
            eval_command=args.eval_command,
            trigger_detection=args.trigger_detection,
            trigger_substring=args.trigger_substring,
            unset_env_vars=args.unset_env_var,
            trust_workspace=args.trust_workspace,
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    name, original_description, _ = parse_skill_md(skill_path)
    description = args.description or original_description
    project_root = find_project_root(
        root_marker=backend_config["root_marker"],
        explicit_root=args.project_root,
    )

    if args.verbose:
        print(f"Evaluating: {description}", file=sys.stderr)
        print(f"Backend: {backend_config['backend']}", file=sys.stderr)

    output = run_eval(
        eval_set=eval_set,
        skill_name=name,
        description=description,
        num_workers=args.num_workers,
        timeout=args.timeout,
        project_root=project_root,
        backend_config=backend_config,
        runs_per_query=args.runs_per_query,
        trigger_threshold=args.trigger_threshold,
        model=args.model,
    )

    if args.verbose:
        summary = output["summary"]
        print(f"Results: {summary['passed']}/{summary['total']} passed", file=sys.stderr)
        for result in output["results"]:
            status = "PASS" if result["pass"] else "FAIL"
            rate_str = f"{result['triggers']}/{result['runs']}"
            print(
                f"  [{status}] rate={rate_str} expected={result['should_trigger']}: {result['query'][:70]}",
                file=sys.stderr,
            )

    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
