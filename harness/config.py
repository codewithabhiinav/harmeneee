"""Configuration and .env loading for the AI Coding Harness."""

import os
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse

DEFAULT_COMMAND_TIMEOUT = 30.0
DEFAULT_CONTEXT_LIMIT = 100000


def load_dotenv(path: str) -> None:
    """
    Read KEY=VALUE lines from `path` into os.environ without overwriting existing variables.

    Existing OS environment variables (such as test runner overrides) always take priority.
    """
    if not path or not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[len("export "):].strip()
                if "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                if not key:
                    continue
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                    value = value[1:-1]
                os.environ.setdefault(key, value)
    except OSError:
        # Unreadable .env should not crash startup if environment variables are provided directly.
        return


def _parse_positive_float(raw: Optional[str], default: float) -> float:
    if raw is None or not raw.strip():
        return default
    try:
        val = float(raw.strip())
        return val if val > 0 else default
    except ValueError:
        return default


def _parse_positive_int(raw: Optional[str], default: int) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        val = int(raw.strip())
        return val if val > 0 else default
    except ValueError:
        return default


def infer_provider_name(base_url: str) -> str:
    """Return a friendly provider label derived from LLM_BASE_URL."""
    lower = base_url.lower()
    if "groq.com" in lower:
        return "Groq"
    if "generativelanguage.googleapis.com" in lower:
        return "Google Gemini"
    if "openrouter.ai" in lower:
        return "OpenRouter"
    if "11434" in lower or "ollama" in lower:
        return "Ollama"
    parsed = urlparse(base_url)
    return parsed.netloc or "OpenAI-Compatible"


@dataclass
class HarnessConfig:
    """Runtime settings read from environment variables."""

    base_url: str
    api_key: str
    model: str
    command_timeout: float = DEFAULT_COMMAND_TIMEOUT
    context_limit: int = DEFAULT_CONTEXT_LIMIT

    @property
    def provider_name(self) -> str:
        return infer_provider_name(self.base_url)


def load_config(harness_dir: Optional[str] = None) -> HarnessConfig:
    """Load .env files (CWD first, then repository root) and build HarnessConfig."""
    load_dotenv(os.path.join(os.getcwd(), ".env"))
    if harness_dir:
        repo_root = os.path.dirname(os.path.abspath(harness_dir))
        load_dotenv(os.path.join(repo_root, ".env"))

    return HarnessConfig(
        base_url=os.environ.get("LLM_BASE_URL", "").strip(),
        api_key=os.environ.get("LLM_API_KEY", "").strip(),
        model=os.environ.get("LLM_MODEL", "").strip(),
        command_timeout=_parse_positive_float(
            os.environ.get("LLM_COMMAND_TIMEOUT"), DEFAULT_COMMAND_TIMEOUT
        ),
        context_limit=_parse_positive_int(
            os.environ.get("LLM_CONTEXT_LIMIT"), DEFAULT_CONTEXT_LIMIT
        ),
    )
