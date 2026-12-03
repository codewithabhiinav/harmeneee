"""Tool schemas, implementations, and safe dispatcher."""

import json
import os
import signal
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

from harness.config import HarnessConfig
from harness.permissions import PermissionManager
from harness.skills import Skill, render_skill
from harness.utils import MAX_OUTPUT_CHARS, resolve_project_path, truncate_text

ToolHandler = Callable[..., str]


def _read_file(path: str = "") -> str:
    """Read a UTF-8 text file within the project directory."""
    if not isinstance(path, str) or not path.strip():
        return "Error: read_file requires a 'path' string argument."
    try:
        target = resolve_project_path(path)
    except ValueError as exc:
        return f"Error: {exc}"

    if not os.path.exists(target):
        return f"Error: file not found: {path}"
    if os.path.isdir(target):
        return f"Error: path is a directory, not a file: {path}"

    try:
        with open(target, encoding="utf-8") as f:
            content = f.read()
    except UnicodeDecodeError:
        return f"Error: file is not valid UTF-8 text: {path}"
    except OSError as exc:
        return f"Error: could not read '{path}': {exc}"

    return truncate_text(content, MAX_OUTPUT_CHARS)


def _write_file(
    permissions: PermissionManager,
    path: str = "",
    content: Optional[str] = None,
) -> str:
    """Create or overwrite a UTF-8 file inside the project directory after permission check."""
    if not isinstance(path, str) or not path.strip():
        return "Error: write_file requires a 'path' string argument."
    if not isinstance(content, str):
        return "Error: write_file requires a 'content' string argument."

    try:
        target = resolve_project_path(path)
    except ValueError as exc:
        return f"Error: {exc}"

    if os.path.isdir(target):
        return f"Error: path is a directory, not a file: {path}"

    if not permissions.ask(f"Allow write_file to {path} ({len(content)} characters)?"):
        return f"Denied: the user did not allow writing to {path}."

    try:
        parent = os.path.dirname(target)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
    except OSError as exc:
        return f"Error: could not write '{path}': {exc}"

    return f"Wrote {len(content)} characters to {path}"


def _edit_file(
    permissions: PermissionManager,
    path: str = "",
    old_text: Optional[str] = None,
    new_text: Optional[str] = None,
) -> str:
    """Replace one exact text occurrence in a file inside the project directory."""
    if not isinstance(path, str) or not path.strip():
        return "Error: edit_file requires a 'path' string argument."
    if not isinstance(old_text, str) or not isinstance(new_text, str):
        return "Error: edit_file requires 'old_text' and 'new_text' string arguments."

    try:
        target = resolve_project_path(path)
    except ValueError as exc:
        return f"Error: {exc}"

    if not os.path.isfile(target):
        return f"Error: file not found: {path}"

    try:
        with open(target, encoding="utf-8") as f:
            existing = f.read()
    except (OSError, UnicodeDecodeError) as exc:
        return f"Error: could not read '{path}': {exc}"

    count = existing.count(old_text)
    if count == 0:
        return f"Error: old_text not found in {path}."
    if count > 1:
        return f"Error: old_text matched {count} times in {path}; provide more context so it matches once."

    if not permissions.ask(f"Allow edit_file on {path}?"):
        return f"Denied: the user did not allow editing {path}."

    updated = existing.replace(old_text, new_text, 1)
    try:
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            f.write(updated)
    except OSError as exc:
        return f"Error: could not write '{path}': {exc}"

    return f"Edited {path} successfully."


def _list_files(path: str = ".") -> str:
    """List files and directories under `path` within the project directory."""
    target_arg = path if isinstance(path, str) and path.strip() else "."
    try:
        target = resolve_project_path(target_arg)
    except ValueError as exc:
        return f"Error: {exc}"

    if not os.path.exists(target):
        return f"Error: directory not found: {target_arg}"
    if not os.path.isdir(target):
        return f"Error: not a directory: {target_arg}"

    entries: List[str] = []
    skip = {".git", "__pycache__", "node_modules", ".venv", "venv"}
    try:
        for root, dirs, files in os.walk(target):
            dirs[:] = sorted(d for d in dirs if d not in skip)
            rel_root = os.path.relpath(root, os.getcwd())
            for d in dirs:
                rel = d if rel_root == "." else os.path.join(rel_root, d)
                entries.append(rel.replace("\\", "/") + "/")
            for fname in sorted(files):
                rel = fname if rel_root == "." else os.path.join(rel_root, fname)
                entries.append(rel.replace("\\", "/"))
            if len(entries) >= 500:
                break
    except OSError as exc:
        return f"Error: could not list '{target_arg}': {exc}"

    if not entries:
        return "(empty directory)"
    result = "\n".join(entries[:500])
    if len(entries) >= 500:
        result += "\n[listing truncated at 500 entries]"
    return truncate_text(result, MAX_OUTPUT_CHARS)


def _kill_process_tree(proc: subprocess.Popen) -> None:
    """Terminate a timed-out process and its child processes across platforms."""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except Exception:
        pass
    try:
        proc.kill()
    except Exception:
        pass
    try:
        proc.communicate(timeout=2)
    except Exception:
        pass


def _run_command(permissions: PermissionManager, config: HarnessConfig, command: str = "") -> str:
    """Execute a shell command in the working directory after permission check."""
    if not isinstance(command, str) or not command.strip():
        return "Error: run_command requires a non-empty 'command' string argument."

    if not permissions.ask(f"Allow run_command: {command} ?"):
        return "Denied: the user did not allow this command."

    timeout = config.command_timeout
    popen_kwargs: Dict[str, Any] = {
        "shell": True,
        "cwd": os.getcwd(),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        popen_kwargs["start_new_session"] = True

    try:
        proc = subprocess.Popen(command, **popen_kwargs)
    except OSError as exc:
        return f"Error: failed to start command: {exc}"

    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_process_tree(proc)
        timeout_str = str(int(timeout)) if timeout == int(timeout) else str(timeout)
        return f"Error: command timed out after {timeout_str} seconds"
    except OSError as exc:
        _kill_process_tree(proc)
        return f"Error: command execution failed: {exc}"

    combined = stdout or ""
    if stderr:
        if combined and not combined.endswith("\n"):
            combined += "\n"
        combined += stderr

    output = f"exit code: {proc.returncode}"
    if combined:
        output += "\n" + combined.rstrip("\n")
    return truncate_text(output, MAX_OUTPUT_CHARS)


def _use_skill(skills: Dict[str, Skill], name: str = "", arguments: str = "") -> str:
    """Load full instructions and folder path for a discovered skill."""
    if not isinstance(name, str) or not name.strip():
        return "Error: use_skill requires a 'name' string argument."
    skill_name = name.strip()
    if skill_name not in skills:
        available = ", ".join(sorted(skills.keys())) if skills else "(none)"
        return f"Error: unknown skill '{skill_name}'. Available skills: {available}"
    return render_skill(skills[skill_name], arguments if isinstance(arguments, str) else "")


def build_toolset(
    permissions: PermissionManager,
    config: HarnessConfig,
    skills: Dict[str, Skill],
    subagent_callback: Optional[Callable[[str], str]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, ToolHandler]]:
    """Create the OpenAI-format tool schemas and execution registry."""
    schemas: List[Dict[str, Any]] = [
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": "Read a UTF-8 text file from the current working project.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Path to the file, relative to the project folder.",
                        }
                    },
                    "required": ["path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "write_file",
                "description": (
                    "Create or overwrite a file in the current working project. "
                    "Creates missing parent directories automatically."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Path to the file, relative to the project folder.",
                        },
                        "content": {
                            "type": "string",
                            "description": "Complete UTF-8 content to write to the file.",
                        },
                    },
                    "required": ["path", "content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "edit_file",
                "description": (
                    "Replace one exact occurrence of old_text with new_text in an existing project file."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Path to the file to edit.",
                        },
                        "old_text": {
                            "type": "string",
                            "description": "Exact existing text to replace (must match once).",
                        },
                        "new_text": {
                            "type": "string",
                            "description": "Replacement text.",
                        },
                    },
                    "required": ["path", "old_text", "new_text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_files",
                "description": "List files and folders inside the current working project.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Optional directory path relative to the project root (defaults to '.').",
                        }
                    },
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "run_command",
                "description": (
                    "Execute a terminal command inside the current working project directory "
                    "and return its exit code, stdout, and stderr."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {
                            "type": "string",
                            "description": "Shell command to execute.",
                        }
                    },
                    "required": ["command"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "use_skill",
                "description": (
                    "Load the full instructions and folder path for an available skill listed in the system prompt."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Exact name of the skill to load.",
                        },
                        "arguments": {
                            "type": "string",
                            "description": "Optional arguments for the skill.",
                        },
                    },
                    "required": ["name"],
                },
            },
        },
    ]

    registry: Dict[str, ToolHandler] = {
        "read_file": lambda path="": _read_file(path=path),
        "write_file": lambda path="", content=None: _write_file(permissions, path=path, content=content),
        "edit_file": lambda path="", old_text=None, new_text=None: _edit_file(
            permissions, path=path, old_text=old_text, new_text=new_text
        ),
        "list_files": lambda path=".": _list_files(path=path),
        "run_command": lambda command="": _run_command(permissions, config, command=command),
        "use_skill": lambda name="", arguments="": _use_skill(skills, name=name, arguments=arguments),
    }

    if subagent_callback is not None:
        schemas.append(
            {
                "type": "function",
                "function": {
                    "name": "run_subagent",
                    "description": (
                        "Delegate a large independent research, code exploration, or analysis task "
                        "to a separate subagent with its own fresh context. Returns only the final summary."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "task": {
                                "type": "string",
                                "description": "Clear, complete description of the task for the subagent.",
                            }
                        },
                        "required": ["task"],
                    },
                },
            }
        )
        registry["run_subagent"] = lambda task="": subagent_callback(task)

    return schemas, registry


def execute_tool(name: str, arguments_json: Any, registry: Dict[str, ToolHandler]) -> str:
    """Parse JSON arguments, dispatch to the registered tool, and never raise exceptions."""
    preview = str(arguments_json)
    if len(preview) > 200:
        preview = preview[:200] + "..."
    print(f"  -> {name}({preview})", file=sys.stderr)

    if arguments_json is None or arguments_json == "":
        args: Dict[str, Any] = {}
    elif isinstance(arguments_json, dict):
        args = arguments_json
    elif isinstance(arguments_json, str):
        try:
            parsed = json.loads(arguments_json)
        except json.JSONDecodeError as exc:
            return f"Error: invalid JSON arguments for {name}: {exc}"
        if not isinstance(parsed, dict):
            return f"Error: tool arguments for {name} must decode to a JSON object."
        args = parsed
    else:
        return f"Error: invalid arguments type for {name}."

    handler = registry.get(name)
    if handler is None:
        return f"Error: unknown tool '{name}'."

    try:
        result = handler(**args)
        return result if isinstance(result, str) else str(result)
    except TypeError as exc:
        return f"Error: invalid arguments for {name}: {exc}"
    except Exception as exc:
        return f"Error: tool '{name}' failed: {exc}"
