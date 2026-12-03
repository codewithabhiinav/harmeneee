# Coding Harness AI

A terminal-based autonomous AI coding assistant built from scratch using the Python standard library (zero external dependencies). It implements an OpenAI-compatible Chat Completions client, tool calling, an iterative agent loop, interactive REPL chat, explicit user permission prompts, progressive-disclosure `SKILL.md` skills, isolated subagents, `AGENTS.md` project instructions, and automatic context compaction.

---

## 1. Project Objectives

- Build an end-to-end terminal coding assistant similar in concept to Claude Code without relying on external agent frameworks (no LangChain, no OpenAI Agents SDK).
- Keep the LLM stateless on the server while managing conversation history, tool dispatch, safety checks, and context budgets locally inside the harness.
- Treat the process **current working directory** (`cwd`) as the user's target project so the harness works inside any repository or temporary folder.

---

## 2. Architecture

```text
coding-harness/
├── harness/
│   ├── __init__.py       # Package marker
│   ├── main.py           # Authoritative CLI & interactive REPL entry point
│   ├── config.py         # .env loader (non-overwriting) & HarnessConfig
│   ├── llm.py            # OpenAI-compatible HTTP POST client & 429 retry logic
│   ├── agent.py          # System prompt builder, AGENTS.md loader, agent_loop (MAX_STEPS=20)
│   ├── tools.py          # Tool schemas & safe dispatcher (read/write/edit/list/run/skill/subagent)
│   ├── permissions.py    # Interactive [y/N] approval & --yes auto-approval
│   ├── skills.py         # skills/*/SKILL.md discovery, frontmatter parser & renderer
│   ├── subagents.py      # Isolated subagent runner (excludes run_subagent)
│   ├── context.py        # Token estimation & safe conversation compaction
│   └── utils.py          # Project-root path traversal protection & 10,000-char truncation
├── skills/               # Active workspace skills (explain, write-tests, project-stats)
├── examples/             # Original playground & example skills
├── docs/                 # Original curriculum guides (phase-0.md .. phase-5.md, contract.md)
├── starter/              # Preserved Python & JavaScript starter templates
├── tests/                # Upstream mock test suite (run.py) + extended tests (test_integration.py)
├── .env.example          # Sample provider settings
├── harness.json          # Test runner command configuration
├── harness.example.json  # Template harness configuration
└── PHASE_STATUS.md       # Detailed phase audit and verification status
```

---

## 3. Technology Stack

- **Language:** Python 3.8+ (tested on Python 3.14) using **only the Python standard library** (`urllib.request`, `json`, `argparse`, `subprocess`, `os`, `dataclasses`).
- **API Protocol:** OpenAI-compatible Chat Completions (`POST <LLM_BASE_URL>/chat/completions`).
- **Alternative Starter:** JavaScript (`starter/javascript/index.js`, Node.js 18+) is preserved untouched in `starter/`.

---

## 4. Phase 0–6 Overview & Feature List

| Phase | Scope | Status | Guide |
|---|---|---|---|
| **Phase 0** | HTTP Chat Completions client, `.env` loading, error/429 handling, token reporting | Complete | [docs/phase-0.md](docs/phase-0.md) |
| **Phase 1** | Tool calling (`read_file`), OpenAI tool schemas, exact `tool_calls` + `tool` message contract | Complete | [docs/phase-1.md](docs/phase-1.md) |
| **Phase 2** | `agent_loop` (`MAX_STEPS = 20`), system prompt, REPL chat mode, `/help`, `/clear`, `/exit` | Complete | [docs/phase-2.md](docs/phase-2.md) |
| **Phase 3** | `write_file`, `run_command` (timeouts & 10k truncation), `[y/N]` permission prompts, `--yes` | Complete | [docs/phase-3.md](docs/phase-3.md) |
| **Phase 4** | `skills/*/SKILL.md` discovery, frontmatter parsing, progressive disclosure, `/<skill>`, `use_skill` | Complete | [docs/phase-4.md](docs/phase-4.md) |
| **Phase 5** | Subagents (`run_subagent`), `AGENTS.md` injection, context compaction (`LLM_CONTEXT_LIMIT`), `/tokens`, `/compact`, `/init` | Complete | [docs/phase-5.md](docs/phase-5.md) |
| **Phase 6** | Workspace-specific Phase 6 extension | **Not specified in workspace** | See [PHASE_STATUS.md](PHASE_STATUS.md) |

### Implemented Features
- **Tools:** `read_file`, `write_file`, `edit_file`, `list_files`, `run_command`, `use_skill`, `run_subagent`.
- **Slash Commands:** `/help`, `/clear`, `/exit`, `/tokens`, `/compact`, `/init`, and `/<skill-name> [arguments]`.
- **Safety:** Path containment checks (`resolve_project_path`), permission prompts for mutating/shell tools, command timeouts (`LLM_COMMAND_TIMEOUT`), output truncation (`10,000` chars), and zero-traceback error handling.

---

## 5. Installation & Environment Configuration

No third-party packages are required (`python --version` >= 3.8).

1. Copy `.env.example` to `.env` (never commit `.env`; `.gitignore` excludes it):
   ```bash
   cp .env.example .env
   ```
2. Copy `harness.example.json` to `harness.json` if not already present:
   ```bash
   cp harness.example.json harness.json
   ```

### Environment Variables

| Variable | Description | Default |
|---|---|---|
| `LLM_BASE_URL` | Base URL of the OpenAI-compatible API | *(required)* |
| `LLM_API_KEY` | Bearer API key | `""` |
| `LLM_MODEL` | Model identifier (must support tool calling for Phases 1–5) | *(required)* |
| `LLM_COMMAND_TIMEOUT` | Timeout in seconds for `run_command` | `30` |
| `LLM_CONTEXT_LIMIT` | Estimated token threshold before automatic compaction | `100000` |

> **Precedence:** Existing OS environment variables always take priority over `.env` values. `.env` is checked in the current working directory first, then in the repository root.

---

## 6. API Provider Setup

Pick a tool-calling-capable model from one of these OpenAI-compatible providers:

- **Groq:**
  ```env
  LLM_BASE_URL=https://api.groq.com/openai/v1
  LLM_API_KEY=gsk_your_key_here
  LLM_MODEL=openai/gpt-oss-120b
  ```
- **Google Gemini:**
  ```env
  LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
  LLM_API_KEY=your_gemini_key_here
  LLM_MODEL=gemini-2.5-flash
  ```
- **OpenRouter:**
  ```env
  LLM_BASE_URL=https://openrouter.ai/api/v1
  LLM_API_KEY=sk-or-your_key_here
  LLM_MODEL=openrouter/free
  ```
- **Ollama (local):**
  ```env
  LLM_BASE_URL=http://localhost:11434/v1
  LLM_API_KEY=ollama
  LLM_MODEL=qwen2.5-coder:7b
  ```

---

## 7. Usage

### One-Shot Mode
```bash
python harness/main.py -p "What is an AI coding agent?"
python harness/main.py --yes -p "Create a Python calculator with unit tests and run them"
```
Slash commands and skills also work in one-shot mode:
```bash
python harness/main.py -p "/explain calc.py"
```

### Interactive Chat Mode
Run from any target project folder:
```bash
python /path/to/coding-harness/harness/main.py
```
Interactive commands:
- `/help` — Show available commands and discovered skills
- `/clear` — Reset conversation history while preserving the system prompt
- `/tokens` — Show estimated current context tokens and session API usage
- `/compact` — Manually summarize and compact conversation history
- `/init` — Ask the assistant to inspect the project and generate `AGENTS.md`
- `/<skill> [args]` — Load a skill from `./skills/<folder>/SKILL.md`
- `/exit` — Exit cleanly (`Ctrl+D` / EOF also exits cleanly)

---

## 8. Core Subsystems

### Tool Calling
Every request sends OpenAI-compatible function schemas. When the assistant returns `tool_calls`, the harness appends the assistant message verbatim (`role`, `content`, `tool_calls` with string `arguments`), executes each tool, and appends one `role: "tool"` message per `tool_call_id`.

### Permission Management
- **Read-only (`read_file`, `list_files`, `use_skill`, `run_subagent`):** Execute without prompting.
- **Side-effecting (`write_file`, `edit_file`, `run_command`):** Prompt `[y/N]`. Only `y` or `yes` (case-insensitive) proceeds; any other answer or EOF returns a `"Denied: ..."` tool result so the model can adapt. Pass `--yes` / `-y` only in trusted practice directories.

### Skills System
Skills live in `./skills/<name>/SKILL.md` inside the target working directory. Only `name` and `description` from the `---` frontmatter are placed in the system prompt (**progressive disclosure**). Full instructions (with `$ARGUMENTS` substitution and `Skill folder:` header) are loaded only when invoked via `/<skill>` or `use_skill`.

### Subagents
`run_subagent(task)` starts an isolated `agent_loop` with a fresh `[system, user(task)]` history and all tools **except** `run_subagent` (preventing recursive subagent spawning). Only the subagent's final summary returns to the main conversation.

### AGENTS.md
At startup, if `AGENTS.md` exists in the working directory, its contents are appended to the system prompt under `Project Instructions (from AGENTS.md):`.

### Context Compaction
Token usage is estimated via `len(json.dumps(messages)) // 4`. When estimated tokens exceed `LLM_CONTEXT_LIMIT` (default `100000`), older messages are summarized via a tool-free LLM request while preserving the system prompt, the newest user message, and tool-call/tool-result pairs intact.

---

## 9. Phase 6 Functionality

No Phase 6 specification, documentation, source files, or test cases exist in this workspace (`d:\harmenes\coding-harness`). In accordance with project guidelines, no Phase 6 requirements were invented; see [PHASE_STATUS.md](PHASE_STATUS.md).

---

## 10. Testing

Run the upstream mock LLM test suite:
```bash
python tests/run.py 0
python tests/run.py 1
python tests/run.py 2
python tests/run.py 3
python tests/run.py 4
python tests/run.py 5
python tests/run.py all            # Required Phases 0-4
python tests/run.py 0 1 2 3 4 5    # Required Phases 0-4 + optional Phase 5
```

Run the extended security & integration tests:
```bash
python tests/test_integration.py
```

---

## 11. Security Limitations, Troubleshooting & Known Limitations

### Security Limitations
- **Permission prompts are NOT an OS sandbox.** Once you approve `run_command` (or run with `--yes`), commands execute with your user account's full OS privileges. Always test inside an isolated practice folder.
- File tools (`read_file`, `write_file`, `edit_file`, `list_files`) enforce project-root containment (`resolve_project_path`), rejecting paths that escape the working directory, though approved shell commands via `run_command` are not restricted by the OS.
- Keep `.env` out of version control (listed in `.gitignore`) and never share API keys.

### Troubleshooting
See [docs/troubleshooting.md](docs/troubleshooting.md) and [docs/setup.md](docs/setup.md) for common HTTP (`401`, `403`, `404`, `400`, `429`), Windows encoding, and test runner issues.

### Known Limitations
- Requires a model that supports OpenAI-style `tools` / function calling for Phases 1–5.
- Non-streaming responses only (streaming is not enabled by default).
- Live real-model API verification requires valid external network access and credentials in `.env`.
- Phase 6 is not defined in this repository.
