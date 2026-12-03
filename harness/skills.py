"""Skill discovery, frontmatter parsing, and rendering (Phase 4)."""

import os
from dataclasses import dataclass
from typing import Dict, Optional, Tuple


@dataclass
class Skill:
    """Represents a loaded SKILL.md entry."""

    name: str
    description: str
    instructions: str
    folder: str


def split_frontmatter(text: str) -> Tuple[Dict[str, str], str]:
    """
    Split optional `---` frontmatter header from Markdown instructions.

    Normalizes Windows CRLF/CR line endings and keeps any `---` inside the body intact.
    """
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    if not lines or lines[0].strip() != "---":
        return {}, normalized.strip()

    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break

    if end_idx is None:
        return {}, normalized.strip()

    header: Dict[str, str] = {}
    for line in lines[1:end_idx]:
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        k = key.strip().lower()
        v = value.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
            v = v[1:-1]
        if k:
            header[k] = v

    instructions = "\n".join(lines[end_idx + 1 :]).lstrip("\n").rstrip()
    return header, instructions


def load_skills(project_root: Optional[str] = None) -> Dict[str, Skill]:
    """
    Discover `skills/*/SKILL.md` relative to the target project directory.

    Missing `skills/` directory or malformed files are handled safely without crashing.
    """
    root = project_root or os.getcwd()
    skills_dir = os.path.join(root, "skills")
    skills: Dict[str, Skill] = {}
    if not os.path.isdir(skills_dir):
        return skills

    try:
        entries = sorted(os.listdir(skills_dir))
    except OSError:
        return skills

    for entry in entries:
        entry_dir = os.path.join(skills_dir, entry)
        skill_file = os.path.join(entry_dir, "SKILL.md")
        if not os.path.isdir(entry_dir) or not os.path.isfile(skill_file):
            continue
        try:
            with open(skill_file, encoding="utf-8") as f:
                raw_text = f.read()
        except (OSError, UnicodeDecodeError):
            continue

        header, instructions = split_frontmatter(raw_text)
        name = header.get("name") or entry
        description = header.get("description") or ""
        skills[name] = Skill(
            name=name,
            description=description,
            instructions=instructions,
            folder=f"skills/{entry}",
        )

    return skills


def render_skill(skill: Skill, arguments: str = "") -> str:
    """
    Render skill instructions with folder header and `$ARGUMENTS` substitution.
    """
    body = skill.instructions
    args = (arguments or "").strip()
    if "$ARGUMENTS" in body:
        body = body.replace("$ARGUMENTS", args)
    elif args:
        body = f"{body}\n\nARGUMENTS: {args}" if body else f"ARGUMENTS: {args}"
    return f"Skill folder: {skill.folder}\n\n{body}".strip()
