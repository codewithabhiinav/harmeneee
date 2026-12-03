"""Authoritative CLI entry point for Coding Harness AI (Phases 0-5)."""

import argparse
import os
import sys
from typing import Any, Dict, List, Optional

# Ensure `harness.*` imports work whether launched via `python harness/main.py` or `-m harness.main`.
HARNESS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HARNESS_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from harness.agent import agent_loop, build_system_prompt, load_agents_md  # noqa: E402
from harness.config import HarnessConfig, load_config  # noqa: E402
from harness.context import compact_if_needed, estimate_tokens  # noqa: E402
from harness.llm import LLMError  # noqa: E402
from harness.permissions import PermissionManager  # noqa: E402
from harness.skills import Skill, load_skills, render_skill  # noqa: E402
from harness.subagents import run_subagent_task  # noqa: E402
from harness.tools import ToolHandler, build_toolset  # noqa: E402

QUIT_SIGNAL = "__QUIT__"


def _print_banner(config: HarnessConfig, cwd: str) -> None:
    print("===========================================")
    print("             CODING HARNESS AI             ")
    print("===========================================")
    print(f"Provider: {config.provider_name}")
    print(f"Model: {config.model}")
    print(f"Working Directory: {cwd}")
    print("")
    print("Available commands:")
    print("/help")
    print("/clear")
    print("/exit")
    print("/tokens")
    print("/compact")
    print("/init")
    print("===========================================")


def _print_help(skills: Dict[str, Skill]) -> None:
    print("Commands: /help, /clear, /exit, /tokens, /compact, /init")
    if skills:
        print("Skills:")
        for name in sorted(skills.keys()):
            desc = skills[name].description or "(no description)"
            print(f"  /{name:<15} - {desc}")
    else:
        print("Skills: (none found in ./skills)")


def handle_input(
    raw_line: str,
    messages: List[Dict[str, Any]],
    config: HarnessConfig,
    tools: List[Dict[str, Any]],
    registry: Dict[str, ToolHandler],
    skills: Dict[str, Skill],
    session_stats: Dict[str, int],
) -> Optional[str]:
    """
    Process one user input line (slash command, skill invocation, or prompt).

    Returns `QUIT_SIGNAL` when the session should terminate.
    """
    line = raw_line.strip()
    if not line:
        return None

    user_text = line
    if line.startswith("/"):
        cmd_token, _, rest = line.partition(" ")
        cmd_name = cmd_token[1:]

        if cmd_token == "/exit":
            return QUIT_SIGNAL
        if cmd_token == "/clear":
            del messages[1:]
            print("Conversation cleared.")
            return None
        if cmd_token == "/help":
            _print_help(skills)
            return None
        if cmd_token == "/tokens":
            est = estimate_tokens(messages)
            print(
                f"Estimated context: ~{est} / {config.context_limit} tokens "
                f"(session API usage: {session_stats.get('prompt_tokens', 0)} in, "
                f"{session_stats.get('completion_tokens', 0)} out)"
            )
            return None
        if cmd_token == "/compact":
            if len(messages) <= 1:
                print("Nothing to compact.")
                return None
            compacted, before, after = compact_if_needed(
                messages, config, cut_before_last_user=False, force=True
            )
            if compacted:
                print(f"Compacted conversation: ~{before} -> ~{after} tokens.")
            else:
                print("Conversation is already minimal.")
            return None
        if cmd_token == "/init":
            user_text = (
                "Inspect this project using list_files and read_file to understand its language, "
                "structure, test commands, and conventions. Then create an AGENTS.md file in the "
                "project root using write_file summarizing key project instructions for coding assistants."
            )
        elif cmd_name in skills:
            user_text = render_skill(skills[cmd_name], rest)
        else:
            print(f"Unknown command: {cmd_token}")
            return None

    messages.append({"role": "user", "content": user_text})
    compacted, before, after = compact_if_needed(
        messages, config, cut_before_last_user=True, force=False
    )
    if compacted:
        print(f"[context compacted: ~{before} -> ~{after} tokens]", file=sys.stderr)

    reply = agent_loop(
        messages,
        config=config,
        tools=tools,
        registry=registry,
        session_stats=session_stats,
    )
    print(reply)
    return None


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Coding Harness AI - Terminal AI coding assistant."
    )
    parser.add_argument("-p", "--prompt", help="Run a single prompt (one-shot mode) and exit.")
    parser.add_argument(
        "-y", "--yes", action="store_true", help="Automatically approve write_file and run_command."
    )
    args = parser.parse_args(argv)

    config = load_config(harness_dir=HARNESS_DIR)
    if not config.base_url or not config.model:
        print(
            "Error: please set LLM_BASE_URL and LLM_MODEL (see .env.example).",
            file=sys.stderr,
        )
        return 1

    cwd = os.getcwd()
    skills = load_skills(cwd)
    agents_md = load_agents_md(cwd)
    system_prompt = build_system_prompt(cwd, skills, agents_md)

    permissions = PermissionManager(auto_approve=args.yes)
    session_stats: Dict[str, int] = {"prompt_tokens": 0, "completion_tokens": 0}

    # Build tools with a subagent runner that shares the same loop & config (minus run_subagent).
    tools_holder: List[Dict[str, Any]] = []
    registry_holder: Dict[str, ToolHandler] = {}

    def _run_subagent(task: str) -> str:
        return run_subagent_task(
            task=task,
            system_prompt_base=system_prompt,
            all_tools=tools_holder,
            agent_loop_fn=lambda sub_msgs, sub_tools: agent_loop(
                sub_msgs,
                config=config,
                tools=sub_tools,
                registry=registry_holder,
                session_stats=session_stats,
                enable_mid_loop_compaction=False,
            ),
            config=config,
        )

    tools, registry = build_toolset(
        permissions=permissions,
        config=config,
        skills=skills,
        subagent_callback=_run_subagent,
    )
    tools_holder.extend(tools)
    registry_holder.update(registry)

    messages: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]

    if args.prompt is not None:
        if not args.prompt.strip():
            print("Error: please provide a non-empty prompt with -p.", file=sys.stderr)
            return 1
        try:
            handle_input(args.prompt, messages, config, tools, registry, skills, session_stats)
            return 0
        except LLMError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    # Interactive chat mode (REPL)
    _print_banner(config, cwd)
    while True:
        try:
            line = input("> ")
        except (EOFError, KeyboardInterrupt):
            break

        if not line.strip():
            continue

        try:
            signal_out = handle_input(
                line, messages, config, tools, registry, skills, session_stats
            )
            if signal_out == QUIT_SIGNAL:
                break
        except LLMError as exc:
            print(f"Error: {exc}", file=sys.stderr)
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
