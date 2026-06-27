#!/usr/bin/env python3
"""faliz — vivid terminal interface for the Code Assistant.

Reuses the same `providers`, `context`, `agent`, and `rag` modules as the
Streamlit app. Run with:

    faliz
    faliz --provider ollama --model qwen2.5-coder:7b
    faliz --provider anthropic --attach utils.py --attach main.py
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Optional

# Local imports — relative so this works both as a package and as a script
# (the top-level app.py shim imports it as code_cli.app).
from .providers import get_provider
from .context import ContextFile, ContextManager
from .agent import ToolContext, build_tool_listing, run_agent
from .rag import RagIndex
from .ui import (
    Console, StreamingMarkdown, _safe, prompt, prompt_line,
    render_banner, render_tool_call, SlashCompleter,
)


# ---------- Helpers ----------

def _provider_status(session: "Session") -> str:
    """One-line summary of the active provider + model + agent flags."""
    bits = [f"provider={session.provider_name}", f"model={session.model}"]
    if session.agent_enabled:
        bits.append("agent=on")
        if session.allow_shell:
            bits.append("shell=on")
        if session.allow_writes:
            bits.append("writes=on")
    if session.context.files:
        bits.append(f"files={len(session.context.files)}")
    return "  " + "  ".join(bits)


# ---------- State ----------

class Session:
    def __init__(self):
        self.messages: list[dict] = []     # chat history (Anthropic shape)
        self.context = ContextManager()
        self.provider = None               # created lazily
        self.provider_name: str = "anthropic"
        self.model: str = "claude-sonnet-4-6"
        self.api_key: str = os.environ.get("ANTHROPIC_API_KEY", "") or os.environ.get("OPENAI_API_KEY", "")
        self.ollama_base_url: str = "http://localhost:11434"
        self.temperature: float = 0.2

        # Agent mode
        self.agent_enabled: bool = False
        self.allow_shell: bool = False
        self.allow_writes: bool = False
        self.agent_root: Path = Path.cwd()

        # RAG
        self.rag = RagIndex()
        self.rag_use: bool = False
        self.rag_k: int = 5
        self.rag_embedder: str = "local-miniLM"

    def build_provider(self):
        self.provider = get_provider(
            self.provider_name,
            api_key=self.api_key,
            base_url=self.ollama_base_url if self.provider_name == "ollama" else "",
        )
        return self.provider


# ---------- Slash commands ----------

HELP_TEXT = """
Commands:
  /help                          Show this help
  /exit                          Quit

  Provider & model:
  /provider <anthropic|openai|ollama>
  /model <name>                  Set the active model
  /ollama-url <url>              Set Ollama URL (default http://localhost:11434)
  /key <api-key>                 Set API key for the current provider
  /temp <0.0-1.0>                Set temperature

  Files:
  /attach <path> [path2 ...]     Attach a file (absolute or relative to cwd)
  /paste                         Paste multi-line code, end with a blank line
  /paste-as <name> <...>         Same but with a custom filename
  /files                         List attached files
  /detach <name>                 Remove an attached file (substring match)
  /clear-files                   Remove all attached files

  Agent mode:
  /agent on|off                  Toggle agent mode
  /shell on|off                  Toggle shell-command tools
  /writes on|off                 Toggle file-write tools
  /root <path>                   Set working directory for file tools

  Project RAG:
  /rag folder <path>             Set the project folder to index
  /rag embedder <name>           Set embedder: local-miniLM, openai-3small, ollama-nomic
  /rag index                     Build / reindex the folder
  /rag clear                     Delete the index
  /rag on|off                    Auto-search the project before each answer
  /rag k <n>                     Top-k chunks to attach

  Conversation:
  /history                       Show message count
  /clear                         Clear chat history (keeps attached files)
""".strip()


def cmd_help(session: Session, console: Console, args: list[str]) -> None:
    console.print(HELP_TEXT)


def cmd_provider(session: Session, console: Console, args: list[str]) -> None:
    if not args:
        console.print(f"Provider: {session.provider_name}  (model: {session.model})")
        return
    name = args[0].lower()
    if name not in ("anthropic", "openai", "ollama"):
        console.print("ERROR: provider must be anthropic | openai | ollama", style="bold red")
        return
    session.provider_name = name
    # Pick a sensible default model for the new provider.
    try:
        session.build_provider()
        defaults = {
            "anthropic": "claude-sonnet-4-6",
            "openai":    "gpt-5-mini",
            "ollama":    "qwen2.5-coder:7b",
        }
        session.model = defaults[name]
        console.ok(f"✓ provider = {name}  ·  model = {session.model}")
    except Exception as e:
        console.err(f"ERROR: {e}")


def cmd_model(session: Session, console: Console, args: list[str]) -> None:
    if not args:
        console.print(f"Model: {session.model}")
        return
    session.model = args[0]
    console.ok(f"✓ model = {session.model}")


def cmd_ollama_url(session: Session, console: Console, args: list[str]) -> None:
    if not args:
        console.print(f"Ollama URL: {session.ollama_base_url}")
        return
    session.ollama_base_url = args[0]
    if session.provider_name == "ollama":
        try:
            session.build_provider()
        except Exception as e:
            console.print(f"ERROR: {e}", style="bold red")


def cmd_key(session: Session, console: Console, args: list[str]) -> None:
    if not args:
        if session.api_key:
            console.print(f"API key set ({len(session.api_key)} chars)")
        else:
            console.print("No API key set")
        return
    session.api_key = args[0]
    try:
        session.build_provider()
        console.print("✓ API key saved (in-memory)", style="green")
    except Exception as e:
        console.print(f"ERROR: {e}", style="bold red")


def cmd_temp(session: Session, console: Console, args: list[str]) -> None:
    if not args:
        console.print(f"Temperature: {session.temperature}")
        return
    try:
        t = float(args[0])
        session.temperature = max(0.0, min(1.0, t))
        console.print(f"✓ temperature = {session.temperature}", style="green")
    except ValueError:
        console.print("ERROR: temperature must be a number", style="bold red")


def cmd_attach(session: Session, console: Console, args: list[str]) -> None:
    if not args:
        console.print("Usage: /attach <path> [path2 ...]", style="yellow")
        return
    added, failed = 0, []
    for raw in args:
        p = Path(raw).expanduser()
        if not p.is_absolute():
            p = (Path.cwd() / p).resolve()
        if not p.exists() or not p.is_file():
            failed.append(f"{raw}  (not found)")
            continue
        try:
            content = p.read_text(encoding="utf-8", errors="ignore")
        except OSError as e:
            failed.append(f"{raw}  ({e})")
            continue
        session.context.add_upload(str(p.name), content)
        added += 1
    if added:
        console.print(f"✓ attached {added} file(s)", style="green")
    for f in failed:
        console.print(f"  ✗ {f}", style="red")


def cmd_paste(session: Session, console: Console, args: list[str]) -> None:
    """Read multi-line input from stdin until a blank line."""
    console.print("Paste your code; finish with an empty line:")
    lines = []
    while True:
        try:
            line = input("  … ")
        except EOFError:
            break
        if line == "":
            break
        lines.append(line)
    if not lines:
        console.print("(nothing pasted)", style="dim")
        return
    text = "\n".join(lines)
    names = session.context.add_paste(text)
    console.print(f"✓ added {len(names)} file(s): {', '.join(names)}", style="green")


def cmd_paste_as(session: Session, console: Console, args: list[str]) -> None:
    if not args:
        console.print("Usage: /paste-as <name>  (then paste + blank line)", style="yellow")
        return
    name = args[0]
    console.print(f"Paste code for `{name}`; finish with an empty line:")
    lines = []
    while True:
        try:
            line = input("  … ")
        except EOFError:
            break
        if line == "":
            break
        lines.append(line)
    if not lines:
        return
    session.context.add(ContextFile(name=name, content="\n".join(lines), source="paste"))
    console.print(f"✓ added {name}", style="green")


def cmd_files(session: Session, console: Console, args: list[str]) -> None:
    if session.context.is_empty():
        console.print("(no files attached)", style="dim")
        return
    for i, f in enumerate(session.context.files, start=1):
        console.print(f"  {i}. {f.label()}  ({f.size:,} chars)")


def cmd_detach(session: Session, console: Console, args: list[str]) -> None:
    if not args:
        console.print("Usage: /detach <name-substring>", style="yellow")
        return
    needle = args[0].lower()
    before = len(session.context.files)
    session.context.files = [
        f for f in session.context.files if needle not in f.name.lower()
    ]
    removed = before - len(session.context.files)
    console.print(f"✓ removed {removed} file(s)" if removed else "(no match)")


def cmd_clear_files(session: Session, console: Console, args: list[str]) -> None:
    session.context.clear()
    console.print("✓ all attached files cleared", style="green")


def cmd_agent(session: Session, console: Console, args: list[str]) -> None:
    if not args:
        on = "on" if session.agent_enabled else "off"
        console.print(f"Agent mode: {on}")
        return
    val = args[0].lower()
    session.agent_enabled = val in ("on", "true", "1", "yes")
    console.print(f"✓ agent mode = {'on' if session.agent_enabled else 'off'}", style="green")


def cmd_shell(session: Session, console: Console, args: list[str]) -> None:
    if not args:
        on = "on" if session.allow_shell else "off"
        console.print(f"Shell commands: {on}")
        return
    val = args[0].lower()
    session.allow_shell = val in ("on", "true", "1", "yes")
    console.print(f"✓ shell commands = {'on' if session.allow_shell else 'off'}", style="green")


def cmd_writes(session: Session, console: Console, args: list[str]) -> None:
    if not args:
        on = "on" if session.allow_writes else "off"
        console.print(f"File writes: {on}")
        return
    val = args[0].lower()
    session.allow_writes = val in ("on", "true", "1", "yes")
    console.print(f"✓ file writes = {'on' if session.allow_writes else 'off'}", style="green")


def cmd_root(session: Session, console: Console, args: list[str]) -> None:
    if not args:
        console.print(f"Working directory: {session.agent_root}")
        return
    p = Path(args[0]).expanduser().resolve()
    if not p.exists() or not p.is_dir():
        console.print(f"ERROR: not a directory: {p}", style="bold red")
        return
    session.agent_root = p
    console.print(f"✓ working directory = {p}", style="green")


def cmd_rag(session: Session, console: Console, args: list[str]) -> None:
    if not args:
        console.print(f"RAG: {'on' if session.rag_use else 'off'}  folder={session.rag.folder or '(none)'}  k={session.rag_k}  embedder={session.rag_embedder}")
        return
    sub = args[0].lower()
    rest = args[1:]
    if sub == "folder":
        if not rest:
            console.print("Usage: /rag folder <path>", style="yellow"); return
        session.rag.folder = str(Path(rest[0]).expanduser().resolve())
        console.print(f"✓ rag folder = {session.rag.folder}", style="green")
    elif sub == "embedder":
        if not rest:
            console.print("Usage: /rag embedder <local-miniLM|openai-3small|ollama-nomic>", style="yellow"); return
        if rest[0] not in ("local-miniLM", "openai-3small", "ollama-nomic"):
            console.print("ERROR: unknown embedder", style="bold red"); return
        session.rag_embedder = rest[0]
        console.print(f"✓ rag embedder = {session.rag_embedder}", style="green")
    elif sub == "index":
        if not session.rag.folder:
            console.print("Set a folder first: /rag folder <path>", style="yellow"); return
        try:
            session.rag.configure(
                session.rag.folder, session.rag_embedder,
                openai_api_key=session.api_key if session.provider_name == "openai" else os.environ.get("OPENAI_API_KEY", ""),
                ollama_base_url=session.ollama_base_url,
            )
            with console.status(f"Indexing {session.rag.folder}…"):
                status = session.rag.rebuild()
            if status:
                console.print(f"✓ {status.summary()}", style="green")
            elif session.rag.last_error:
                console.print(f"ERROR: {session.rag.last_error}", style="bold red")
        except Exception as e:
            console.print(f"ERROR: {e}", style="bold red")
    elif sub == "clear":
        session.rag.clear()
        console.print("✓ index cleared", style="green")
    elif sub == "on":
        session.rag_use = True
        console.print("✓ rag auto-search = on", style="green")
    elif sub == "off":
        session.rag_use = False
        console.print("✓ rag auto-search = off", style="green")
    elif sub == "k":
        try:
            session.rag_k = max(1, int(rest[0]))
            console.print(f"✓ rag k = {session.rag_k}", style="green")
        except (ValueError, IndexError):
            console.print("Usage: /rag k <n>", style="yellow")
    else:
        console.print(f"Unknown subcommand: {sub}", style="yellow")


def cmd_history(session: Session, console: Console, args: list[str]) -> None:
    n_user = sum(1 for m in session.messages if m["role"] == "user")
    n_asst = sum(1 for m in session.messages if m["role"] == "assistant")
    console.print(f"Messages: {len(session.messages)}  (user={n_user}, assistant={n_asst})")


def cmd_clear(session: Session, console: Console, args: list[str]) -> None:
    session.messages = []
    console.print("✓ chat history cleared", style="green")


COMMANDS = {
    "help":       cmd_help,
    "provider":   cmd_provider,
    "model":      cmd_model,
    "ollama-url": cmd_ollama_url,
    "key":        cmd_key,
    "temp":       cmd_temp,
    "attach":     cmd_attach,
    "paste":      cmd_paste,
    "paste-as":   cmd_paste_as,
    "files":      cmd_files,
    "detach":     cmd_detach,
    "clear-files":cmd_clear_files,
    "agent":      cmd_agent,
    "shell":      cmd_shell,
    "writes":     cmd_writes,
    "root":       cmd_root,
    "rag":        cmd_rag,
    "history":    cmd_history,
    "clear":      cmd_clear,
}


# ---------- System prompt ----------

def build_system_prompt(session: Session) -> str:
    parts = [
        "You are a senior software engineer and code reviewer.",
        "Answer questions about the user's code clearly and concisely.",
        "Use markdown code fences with language tags for any code snippets.",
        "Prefer practical, idiomatic solutions over academic ones.",
        "When fixing bugs, briefly explain the root cause before showing the fix.",
        "If you don't know, say so — don't invent APIs or behavior.",
    ]
    ctx_str = session.context.format_for_prompt()
    if ctx_str:
        parts.append(f"\n## Attached code\n{ctx_str}")
    if session.agent_enabled:
        parts.append(
            "\n## Agent tools available\n"
            "You can use tools to inspect and modify the working directory at "
            f"`{session.agent_root}`. Always prefer read-only tools first. "
            "After every tool call, briefly summarize what you found.\n\n"
            + build_tool_listing()
        )
    return "\n".join(parts)


# ---------- Response loop ----------

def run_turn(session: Session, console: Console, user_input: str) -> None:
    # Optional RAG
    if session.rag_use and session.rag.folder:
        try:
            hits = session.rag.retrieve(user_input, k=session.rag_k)
            if hits:
                added = session.context.add_rag(hits)
                console.print(f"🔍 attached {added} RAG hit(s)", style="dim")
        except Exception as e:
            console.print(f"RAG warning: {e}", style="yellow")

    session.messages.append({"role": "user", "content": user_input})

    try:
        if session.provider is None:
            session.build_provider()
    except Exception as e:
        console.print(f"ERROR: {e}", style="bold red")
        return

    sys_prompt = build_system_prompt(session)
    api_messages = [{"role": m["role"], "content": m["content"]} for m in session.messages]
    tool_ctx = ToolContext(
        root=session.agent_root if session.agent_enabled else Path.cwd(),
        allow_shell=session.allow_shell,
        allow_writes=session.allow_writes,
    )

    console.rule(f"assistant ({session.provider_name} / {session.model})", style="magenta")
    full_text = ""

    try:
        if session.agent_enabled:
            # Agent loop — render each step in place.
            for step in run_agent(
                provider=session.provider,
                messages=api_messages,
                system=sys_prompt,
                model=session.model,
                temperature=session.temperature,
                max_tokens=4096,
                ctx=tool_ctx,
            ):
                if step.kind == "text_delta":
                    sys.stdout.write(step.text)
                    sys.stdout.flush()
                    full_text += step.text
                elif step.kind == "tool_call" and step.tool_call:
                    tc = step.tool_call
                    sys.stdout.write("\n")
                    render_tool_call(console, tc.name, tc.input, "")
                elif step.kind == "tool_result" and step.tool_call:
                    # Rewrite the previous placeholder with the result by re-rendering
                    # a compact one-liner (full result already printed in stream).
                    full = step.tool_result
                    one_line = full.splitlines()[0][:100] if full else "(no output)"
                    console.print(f"   ↳ {one_line}{'…' if len(full) > 100 else ''}", style="dim")
                elif step.kind == "done":
                    pass
                elif step.kind == "error":
                    console.print(f"\nERROR: {step.error}", style="bold red")
                    break
            print()
        else:
            # Plain streaming chat.
            for chunk in session.provider.stream_chat(
                messages=api_messages,
                system=sys_prompt,
                model=session.model,
                temperature=session.temperature,
                max_tokens=4096,
            ):
                sys.stdout.write(chunk)
                sys.stdout.flush()
                full_text += chunk
            print()
    except KeyboardInterrupt:
        console.print("\n(interrupted)", style="yellow")
    except Exception as e:
        console.print(f"\nERROR: {e}", style="bold red")
        return

    if full_text.strip():
        session.messages.append({"role": "assistant", "content": full_text})


# ---------- Entry point ----------

def apply_argv(session: Session, args) -> None:
    if args.provider:
        session.provider_name = args.provider
    if args.model:
        session.model = args.model
    if args.ollama_url:
        session.ollama_base_url = args.ollama_url
    if args.key:
        session.api_key = args.key
    if args.temp is not None:
        session.temperature = args.temp
    if args.attach:
        for path in args.attach:
            p = Path(path).expanduser()
            if not p.is_absolute():
                p = (Path.cwd() / p).resolve()
            if p.exists() and p.is_file():
                session.context.add_upload(
                    p.name, p.read_text(encoding="utf-8", errors="ignore")
                )
    if args.agent:
        session.agent_enabled = True
    if args.shell:
        session.allow_shell = True
    if args.writes:
        session.allow_writes = True
    if args.root:
        p = Path(args.root).expanduser().resolve()
        if p.exists() and p.is_dir():
            session.agent_root = p
    if args.rag_folder:
        session.rag.folder = str(Path(args.rag_folder).expanduser().resolve())
        session.rag_use = True
    if args.rag_embedder:
        session.rag_embedder = args.rag_embedder
    if args.rag_k:
        session.rag_k = args.rag_k

    # Try to initialize the provider early so failures show at startup.
    try:
        session.build_provider()
    except Exception:
        # Stay quiet — provider might require a key the user supplies later.
        pass


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="faliz",
        description="faliz — vivid terminal interface for the Code Assistant.",
    )
    parser.add_argument("--provider", choices=["anthropic", "openai", "ollama"])
    parser.add_argument("--model")
    parser.add_argument("--ollama-url")
    parser.add_argument("--key", help="API key for the selected provider")
    parser.add_argument("--temp", type=float)
    parser.add_argument("--attach", action="append", default=[],
                        help="Attach a file (can repeat)")
    parser.add_argument("--agent", action="store_true")
    parser.add_argument("--shell", action="store_true")
    parser.add_argument("--writes", action="store_true")
    parser.add_argument("--root", help="Working directory for agent tools")
    parser.add_argument("--rag-folder")
    parser.add_argument("--rag-embedder")
    parser.add_argument("--rag-k", type=int)
    parser.add_argument("--prompt", help="Send a single prompt and exit")
    parser.add_argument("--no-banner", action="store_true")
    args = parser.parse_args(argv)

    console = Console()
    session = Session()
    apply_argv(session, args)

    if not args.no_banner:
        # Single quiet startup line + a dim status row. No animation.
        from . import __version__
        render_banner(__version__)
        console.print(_provider_status(session), style="dim")
        console.print("  type /help for commands\n")

    # One-shot mode
    if args.prompt:
        run_turn(session, console, args.prompt)
        return 0

    # REPL
    history_path = os.path.expanduser("~/.code_cli_history")
    completer = SlashCompleter()
    while True:
        try:
            # prompt_line uses prompt_toolkit when available: tab completion on
            # slash commands, persistent history, free-form for questions.
            # For multi-line code paste, use /paste (which has its own multi-line loop).
            user_input = prompt_line("you", completer=completer, history_path=history_path)
        except (EOFError, KeyboardInterrupt):
            console.print("\nbye.", style="dim")
            return 0
        if not user_input:
            continue
        if user_input in ("/exit", "/quit", ":q"):
            console.print("bye.", style="dim")
            return 0
        if user_input.startswith("/"):
            parts = user_input[1:].split()
            if not parts:
                continue
            cmd, rest = parts[0].lower(), parts[1:]
            handler = COMMANDS.get(cmd)
            if handler is None:
                console.print(f"Unknown command: /{cmd}. Type /help.", style="yellow")
                continue
            try:
                handler(session, console, rest)
            except Exception as e:
                console.print(f"ERROR in /{cmd}: {e}", style="bold red")
            continue

        run_turn(session, console, user_input)


if __name__ == "__main__":
    sys.exit(main())