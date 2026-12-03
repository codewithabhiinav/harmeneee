"""Context size estimation and conversation compaction (Phase 5)."""

import json
import sys
from typing import Any, Dict, List, Tuple

from harness.config import HarnessConfig
from harness.llm import call_llm


def estimate_tokens(messages: List[Dict[str, Any]]) -> int:
    """Estimate token usage as JSON character length divided by 4."""
    serialized = json.dumps(messages, ensure_ascii=False)
    return len(serialized) // 4


def _safe_mid_loop_cut_index(messages: List[Dict[str, Any]]) -> int:
    """
    Find a safe index `k > 1` so `messages[k:]` begins at a user or assistant message
    and never leaves an orphan `tool` message without its preceding assistant `tool_calls`.
    """
    # Prefer cutting right before the latest user message (keeps the current task turn intact).
    for idx in range(len(messages) - 1, 1, -1):
        if messages[idx].get("role") == "user":
            return idx

    # Otherwise keep the latest assistant+tool round intact by cutting before an earlier assistant.
    for idx in range(len(messages) - 1, 1, -1):
        if messages[idx].get("role") == "assistant":
            return idx

    return -1


def _summarize_slice(slice_msgs: List[Dict[str, Any]], config: HarnessConfig) -> str:
    """Ask the LLM (without tools) to summarize older conversation messages."""
    serialized = json.dumps(slice_msgs, ensure_ascii=False, indent=2)
    prompt = (
        "Summarize the following earlier conversation concisely. "
        "Preserve all important facts, user decisions, file names, task status, "
        "errors encountered, and implementation details so work can continue accurately.\n\n"
        f"{serialized}"
    )
    data = call_llm(
        config.base_url,
        config.api_key,
        config.model,
        [
            {
                "role": "system",
                "content": "You summarize coding assistant conversations accurately and concisely.",
            },
            {"role": "user", "content": prompt},
        ],
        tools=None,
    )
    usage = data.get("usage") or {}
    print(
        f"[tokens: {usage.get('prompt_tokens', 0)} in, {usage.get('completion_tokens', 0)} out]",
        file=sys.stderr,
    )
    msg = data["choices"][0]["message"]
    summary = (msg.get("content") or "").strip()
    return summary or "Earlier conversation summarized."


def compact_if_needed(
    messages: List[Dict[str, Any]],
    config: HarnessConfig,
    cut_before_last_user: bool = True,
    force: bool = False,
) -> Tuple[bool, int, int]:
    """
    Compact `messages` in-place when token estimate exceeds `config.context_limit` (or `force=True`).

    Preserves `messages[0]` (system prompt) and never splits `tool_calls` from `tool` results.
    Returns `(compacted, tokens_before, tokens_after)`.
    """
    tokens_before = estimate_tokens(messages)
    if not force and tokens_before <= config.context_limit:
        return False, tokens_before, tokens_before

    if len(messages) <= 1:
        return False, tokens_before, tokens_before

    if cut_before_last_user:
        # Expecting messages[-1] to be the newly appended user message.
        if len(messages) <= 2 or messages[-1].get("role") != "user":
            return False, tokens_before, tokens_before
        old_slice = messages[1:-1]
        tail = [messages[-1]]
    elif force and messages[-1].get("role") != "user":
        # Manual /compact at idle prompt (no pending user message).
        old_slice = messages[1:]
        tail = []
    else:
        cut_idx = _safe_mid_loop_cut_index(messages)
        if cut_idx <= 1:
            return False, tokens_before, tokens_before
        old_slice = messages[1:cut_idx]
        tail = messages[cut_idx:]

    if not old_slice:
        return False, tokens_before, tokens_before

    summary = _summarize_slice(old_slice, config)
    new_messages: List[Dict[str, Any]] = [
        messages[0],
        {"role": "user", "content": f"Summary of the earlier conversation:\n{summary}"},
        {"role": "assistant", "content": "Understood."},
        *tail,
    ]
    messages[:] = new_messages
    tokens_after = estimate_tokens(messages)
    return True, tokens_before, tokens_after
