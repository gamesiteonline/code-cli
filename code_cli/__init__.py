"""faliz — vivid terminal interface for the Code Assistant.

The package directory is `code_cli/` for backwards compatibility with
existing wheels; the user-facing binary is `faliz` (see `pyproject.toml`).

Package layout:
    code_cli/
        providers.py   - Anthropic / OpenAI / Ollama chat clients
        context.py     - Multi-file context manager
        agent.py       - Tools + agent loop
        rag.py         - Folder indexer + retriever + embedders
        ui.py          - Terminal UI helpers (vivid Codex style + rich fallback)
        app.py         - REPL entrypoint (importable as code_cli.main)
        __main__.py    - `python -m code_cli` entrypoint
"""
from __future__ import annotations

__version__ = "2.1.0"
__all__ = [
    "providers",
    "context",
    "agent",
    "rag",
    "ui",
    "main",
]

__author__ = "Brian (built for you)"


def main() -> int:
    """Entry point for the console_script and `python -m code_cli`."""
    # Import lazily so the package metadata loads even if providers etc. fail.
    from .app import main as _main
    return _main()