"""Subagent execution helper (Phase 5)."""

from typing import Any, Callable, Dict, List

from harness.config import HarnessConfig
from harness.llm import LLMError


def run_subagent_task(
    task: str,
    system_prompt_base: str,
    all_tools: List[Dict[str, Any]],
    agent_loop_fn: Callable[[List[Dict[str, Any]], List[Dict[str, Any]]], str],
    config: HarnessConfig,
) -> str:
    """
    Run `task` in a fresh isolated conversation without `run_subagent` tool access.

    Only the subagent's final answer string is returned to the caller.
    """
    if not isinstance(task, str) or not task.strip():
        return "Error: run_subagent requires a non-empty 'task' string."

    sub_system = (
        f"{system_prompt_base}\n\n"
        "You are a subagent working on an isolated delegated task. "
        "Use your available tools as needed, then return a concise, accurate final summary."
    )
    sub_messages: List[Dict[str, Any]] = [
        {"role": "system", "content": sub_system},
        {"role": "user", "content": task.strip()},
    ]
    sub_tools = [
        t for t in all_tools if ((t or {}).get("function") or {}).get("name") != "run_subagent"
    ]

    try:
        result = agent_loop_fn(sub_messages, sub_tools)
        return result if isinstance(result, str) else str(result)
    except LLMError as exc:
        return f"Error: subagent LLM failure: {exc}"
    except Exception as exc:
        return f"Error: subagent failed: {exc}"
