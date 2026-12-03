"""System prompt construction, AGENTS.md loading, and core agent loop."""

import os
import sys
from typing import Any, Dict, List, Optional

from harness.config import HarnessConfig
from harness.context import compact_if_needed
from harness.llm import call_llm
from harness.skills import Skill
from harness.tools import ToolHandler, execute_tool
from harness.utils import get_os_name

MAX_STEPS = 20


def load_agents_md(project_root: Optional[str] = None) -> str:
    """Read AGENTS.md from the target project root if it exists."""
    root = project_root or os.getcwd()
    path = os.path.join(root, "AGENTS.md")
    if not os.path.isfile(path):
        return ""
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except (OSError, UnicodeDecodeError):
        return ""


def build_system_prompt(
    project_root: str,
    skills: Dict[str, Skill],
    agents_md_text: str = "",
) -> str:
    """Construct a complete, non-empty system prompt with environment, tools, skills, and AGENTS.md."""
    os_name = get_os_name()
    sections: List[str] = [
        (
            "You are Coding Harness AI, an autonomous terminal coding assistant.\n"
            f"Current working directory: {project_root}\n"
            f"Operating system: {os_name}\n"
        ),
        (
            "Tool & Engineering Guidelines:\n"
            "- Always inspect existing files with read_file or list_files before guessing their contents.\n"
            "- To create or replace files, use write_file; to make targeted edits, use edit_file.\n"
            "- After writing or editing code, run tests or verification commands with run_command.\n"
            "- Use commands appropriate for the current operating system.\n"
            "- For large independent exploration or multi-file analysis tasks, delegate to run_subagent "
            "to keep the main conversation focused.\n"
            "- Safety: write_file, edit_file, and run_command require user approval unless --yes was passed. "
            "If the user denies a tool call, respect the denial and adapt your plan."
        ),
    ]

    if skills:
        skill_lines = [
            "Available Skills (call use_skill with the skill name to load full instructions when relevant):"
        ]
        for skill in skills.values():
            desc = skill.description or "No description provided."
            skill_lines.append(f"- {skill.name}: {desc}")
        sections.append("\n".join(skill_lines))

    if agents_md_text:
        sections.append(f"Project Instructions (from AGENTS.md):\n{agents_md_text}")

    return "\n\n".join(sections)


def agent_loop(
    messages: List[Dict[str, Any]],
    config: HarnessConfig,
    tools: List[Dict[str, Any]],
    registry: Dict[str, ToolHandler],
    max_steps: int = MAX_STEPS,
    session_stats: Optional[Dict[str, int]] = None,
    enable_mid_loop_compaction: bool = True,
) -> str:
    """
    Execute the LLM <-> tool-calling loop until a final text response or `max_steps`.
    """
    for _ in range(max_steps):
        data = call_llm(
            config.base_url,
            config.api_key,
            config.model,
            messages,
            tools=tools,
        )

        usage = data.get("usage") or {}
        prompt_tokens = int(usage.get("prompt_tokens", 0) or 0)
        completion_tokens = int(usage.get("completion_tokens", 0) or 0)
        if session_stats is not None:
            session_stats["prompt_tokens"] = session_stats.get("prompt_tokens", 0) + prompt_tokens
            session_stats["completion_tokens"] = session_stats.get("completion_tokens", 0) + completion_tokens
        print(f"[tokens: {prompt_tokens} in, {completion_tokens} out]", file=sys.stderr)

        raw_msg = data["choices"][0]["message"]
        assistant_msg: Dict[str, Any] = {
            "role": raw_msg.get("role", "assistant"),
            "content": raw_msg.get("content"),
        }
        if raw_msg.get("tool_calls"):
            assistant_msg["tool_calls"] = raw_msg["tool_calls"]
        messages.append(assistant_msg)

        tool_calls = assistant_msg.get("tool_calls") or []
        if not tool_calls:
            return assistant_msg.get("content") or ""

        for call in tool_calls:
            call_id = call.get("id", "")
            fn = call.get("function") or {}
            fn_name = fn.get("name", "")
            fn_args = fn.get("arguments", "{}")
            result = execute_tool(fn_name, fn_args, registry)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": result,
                }
            )

        if enable_mid_loop_compaction:
            compacted, before, after = compact_if_needed(
                messages, config, cut_before_last_user=False, force=False
            )
            if compacted:
                print(
                    f"[context compacted mid-task: ~{before} -> ~{after} tokens]",
                    file=sys.stderr,
                )

    return "Stopped: reached the step limit."
