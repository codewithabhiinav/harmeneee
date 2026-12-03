"""Utility helpers for path safety, output truncation, and platform metadata."""

import os
import platform
from typing import Optional

MAX_OUTPUT_CHARS = 10000


def get_os_name() -> str:
    """Return a readable operating system name."""
    system = platform.system()
    if system == "Darwin":
        return "macOS"
    return system or os.name


def truncate_text(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    """Truncate text exceeding `limit` characters and append a clear truncation notice."""
    if len(text) <= limit:
        return text
    remaining = len(text) - limit
    return f"{text[:limit]}\n[output truncated: {remaining} more characters]"


def resolve_project_path(raw_path: str, project_root: Optional[str] = None) -> str:
    """
    Resolve `raw_path` relative to `project_root` (defaulting to current working directory).

    Raises ValueError if the resolved path escapes the project root directory.
    """
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError("path must be a non-empty string")

    root = os.path.realpath(project_root or os.getcwd())
    candidate = os.path.realpath(os.path.join(root, raw_path))
    try:
        common = os.path.commonpath([root, candidate])
    except ValueError as exc:
        raise ValueError(f"path '{raw_path}' is outside the project directory") from exc

    if common != root:
        raise ValueError(f"path '{raw_path}' escapes the project directory")

    return candidate
