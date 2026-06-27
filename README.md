# faliz — vivid terminal interface for Code Assistant

Terminal interface for the same engine that powers the Streamlit version.
Same providers (Anthropic, OpenAI, Ollama), same multi-file context, same
RAG, same agent mode — driven by slash commands instead of a sidebar.
Vivid classic-Codex styling: cyan/yellow tool calls, green confirmations,
magenta highlights, box-drawing borders.

## Quick start (Docker)

```bash
cp .env.example .env
$EDITOR .env                              # set PROVIDER + API key
docker compose build
docker compose run --rm faliz
```

The full Docker story — variants, Ollama sidecar, volumes, troubleshooting —
lives in **[DOCKER.md](DOCKER.md)**.

## Quick start (local install)

```bash
# One-shot installer (Termux/Linux/macOS)
./setup.sh

# Or Windows
setup.bat

# Or just pip
pip install -r requirements.txt
```

`rich` is optional — the CLI works without it (you just lose colors and markdown rendering).

The Termux/Windows/Linux install walk-through is in **[INSTALL.md](INSTALL.md)**,
and every flag and slash command is documented in **[MANPAGE.md](MANPAGE.md)**.

## Run

```bash
# Anthropic
export ANTHROPIC_API_KEY="sk-ant-..."
faliz

# OpenAI
export OPENAI_API_KEY="sk-..."
faliz --provider openai --model gpt-5-mini

# Local Ollama (no key needed; Ollama must be running)
faliz --provider ollama --model qwen2.5-coder:7b

# Pre-attach a file and ask once
faliz --attach utils.py --attach main.py --prompt "What does main.py import?"

# One-shot mode
faliz --provider ollama --prompt "Explain this code" < myfile.py
```

## Slash commands

```
/help                          Show all commands

/provider <anthropic|openai|ollama>
/model <name>
/ollama-url <url>              (default http://localhost:11434)
/key <api-key>                 Set the API key for the current provider
/temp <0.0-1.0>

/attach <path> [path2 ...]     Attach files (absolute or relative to cwd)
/paste                         Multi-line paste, blank line to finish
/paste-as <name>               Same with a chosen filename
/files                         List attached files
/detach <name-substring>       Remove a file (substring match)
/clear-files                   Remove all

/agent on|off                  Toggle agent mode
/shell on|off                  Toggle shell-command tools
/writes on|off                 Toggle file-write tools
/root <path>                   Set working directory for file tools

/rag folder <path>             Set project folder to index
/rag embedder <local-miniLM|openai-3small|ollama-nomic>
/rag index                     Build / reindex
/rag clear                     Delete the index
/rag on|off                    Auto-search before each answer
/rag k <n>                     Top-k chunks to attach

/history                       Show message count
/clear                         Clear chat history (keeps attached files)
/exit                          Quit
```

## Typical workflow

```bash
# 1. Set up
export ANTHROPIC_API_KEY="sk-ant-..."
faliz --provider anthropic --model claude-sonnet-4-6

# 2. In the REPL
attach src/auth.py src/user.py
/agent on
/shell on
/root /path/to/your/project

# Ask
What does src/auth.py export? List every place it's imported from.

# It will read files, grep, and answer with citations.

# 3. Index a project for RAG
/rag folder /path/to/big/project
/rag embedder local-miniLM
/rag index
/rag on

# Now every question auto-attaches the most relevant chunks from the project.
```

## What works the same as the Streamlit app

- All three providers (Anthropic, OpenAI, Ollama) with the same models
- Multi-file context with `# === FILE: name ===` paste markers
- All six agent tools (`read_file`, `list_dir`, `search_files`, `run_shell`, `write_file`, `apply_diff`)
- Three RAG embedders with the same on-disk cache (`~/.code_assistant_index/`)
- Path safety, shell timeout, output truncation

## What's different from the Streamlit app

- No sidebar — settings live in slash commands
- Streaming text prints directly to your terminal (no placeholder widget)
- Tool calls render as colored panels if `rich` is installed, plain blocks otherwise
- Multi-line input: type your question; for pasting blocks, use `/paste` (finish with a blank line)
- One-shot mode via `--prompt` (reads stdin if no `--prompt` is given)

## Tips

- **Pipe code in**: `faliz --provider ollama --prompt "Explain this:" < big_file.py`
- **Multiple files**: `--attach a.py --attach b.py --attach c.py`
- **No-color terminals**: `NO_COLOR=1 faliz` (or `NO_FALIZ_UNICODE=1 faliz` for ASCII-only output)
- **Ctrl-C** during a streaming response stops the model but keeps the conversation
- **Truncate noise**: if a tool returns a huge wall of text, the CLI shows the first line + a dim `…` indicator; the full result still feeds the model
- **Legacy invocation**: `python app.py` still works (legacy top-level shim); `python -m code_cli` also works

## Files

```
code-cli/                  (the project directory; binary inside is `faliz`)
├── app.py                # Legacy top-level shim: `python app.py` still works
├── ui.py                 # Terminal UI helpers (vivid Codex style + rich fallback)
├── providers.py          # Copy of the Streamlit app's provider abstraction
├── context.py            # Copy of the multi-file context manager
├── agent.py              # Copy of the tools + agent loop
├── rag.py                # Copy of the indexer + retriever
├── pyproject.toml        # PEP 621 metadata + optional deps (console_script: faliz)
├── Dockerfile            # Multi-stage build (builder + runtime, non-root user)
├── docker-compose.yml    # Reusable compose file w/ optional Ollama sidecar
├── .env.example          # Template for API keys + provider selection
├── setup.sh / setup.bat  # One-shot installers (Termux/Linux/Windows)
├── README.md             # This file
├── INSTALL.md            # Termux/Windows/Linux install walk-through
├── DOCKER.md             # Container usage + troubleshooting
└── MANPAGE.md            # Every flag and slash command
```

> **Note:** the Python package directory stays `code_cli/` (so existing
> wheels and `python -m code_cli` keep working). Only the user-facing
> binary is renamed to `faliz`.

The four `*.py` modules under `providers/`, `context/`, `agent/`, `rag/` are
identical to the Streamlit app's — same logic, same behavior. Only the UI
(`app.py` and `ui.py`) differs.

## License

Use freely. No warranty.