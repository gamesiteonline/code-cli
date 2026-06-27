"""Terminal UI helpers for the code CLI.

All helpers gracefully degrade to plain ANSI or ASCII when `rich` is missing,
so the CLI works in any environment.

Public surface:
- Console: a singleton with `print`, `rule`, `status`, `markdown` methods.
- prompt(): multi-line input with continuation indicator.
- render_tool_call(): pretty-print a tool invocation + result.
- render_assistant(): streaming markdown render.
"""
from __future__ import annotations

import os
import shutil
import sys
import time
from typing import Iterator, Optional


# ---------- Optional rich import ----------

_UNICODE_REPLACEMENTS = [
    ("✓", "+"), ("✗", "x"), ("✘", "x"), ("…", "..."), ("⚙", "[tool]"),
    ("⚠", "(!)"), ("🔍", "[search]"), ("💻", ">>"),
    ("╭", "+"), ("╮", "+"), ("╰", "+"), ("╯", "+"),
    ("│", "|"), ("─", "-"), ("↳", "->"),
    ("🤖", "[agent]"), ("📁", "[rag]"), ("📎", "[files]"),
    ("📄", "[file]"), ("🗑", "[clear]"),   # 🗑 may be followed by a variation selector
    ("•", "*"),   # bullet (not handled by cp1252)
]


def _safe(text) -> str:
    """Replace fancy unicode with ASCII equivalents when stdout can't encode them.

    Pass-through for non-strings. If encoding works, returns the text unchanged.
    """
    if not isinstance(text, str):
        return text
    enc = sys.stdout.encoding or "utf-8"
    try:
        text.encode(enc)
        return text
    except (UnicodeEncodeError, LookupError):
        for src, dst in _UNICODE_REPLACEMENTS:
            text = text.replace(src, dst)
        return text


try:
    from rich.console import Console as _RichConsole
    from rich.markdown import Markdown as _RichMarkdown
    from rich.live import Live as _RichLive
    from rich.spinner import Spinner as _RichSpinner
    from rich.text import Text as _RichText
    from rich.panel import Panel as _RichPanel
    from rich.syntax import Syntax as _RichSyntax
    _HAS_RICH = True
except Exception:
    _HAS_RICH = False


# ---------- ANSI helpers (fallback) ----------

def _ansi(code: str) -> str:
    return f"\x1b[{code}m"

def _wrap(s: str, *codes: str) -> str:
    if not sys.stdout.isatty():
        return s
    return "".join(_ansi(c) for c in codes) + s + _ansi("0")


# ---------- Console ----------

class Console:
    """Thin wrapper that prefers Rich but falls back to plain text."""

    def __init__(self):
        if _HAS_RICH:
            self._c = _RichConsole(highlight=False, soft_wrap=True, force_terminal=None)
        else:
            self._c = None
        self._width = shutil.get_terminal_size((100, 20)).columns

    @property
    def width(self) -> int:
        return shutil.get_terminal_size((100, 20)).columns

    def print(self, *args, style: Optional[str] = None) -> None:
        # Always run strings through _safe so Windows consoles don't choke.
        safe_args = tuple(_safe(a) if isinstance(a, str) else a for a in args)
        if self._c is not None:
            try:
                self._c.print(*safe_args, style=style)
                return
            except UnicodeEncodeError:
                pass
        msg = " ".join(str(a) for a in safe_args)
        try:
            print(msg)
        except UnicodeEncodeError:
            print(msg.encode("ascii", "replace").decode("ascii"))

    def rule(self, title: str = "", style: str = "dim") -> None:
        if self._c is not None:
            self._c.rule(title, style=style)
        else:
            bar = "─" * max(2, self.width - len(title) - 4)
            print(f"── {title} {bar}" if title else f"──{bar}")

    def status(self, message: str):
        """Context manager that shows a spinner while work is happening."""
        if self._c is not None:
            return self._c.status(message, spinner="dots")
        # Plain fallback: print the message and let caller move on
        class _Plain:
            def __enter__(self_inner):
                print(f"… {message}", flush=True)
                return self_inner
            def __exit__(self_inner, *a):
                return False
        return _Plain()

    def markdown(self, text: str) -> None:
        """Render text as Markdown (with syntax highlighting)."""
        if self._c is not None:
            self._c.print(_RichMarkdown(text))
        else:
            print(text)

    def code(self, text: str, language: str = "text") -> None:
        if self._c is not None:
            self._c.print(_RichSyntax(text, language, theme="monokai", word_wrap=True))
        else:
            print(f"```{language}")
            print(text)
            print("```")


# ---------- Tool rendering ----------

def render_tool_call(console: Console, name: str, args: dict, result: str) -> None:
    """Print a tool invocation + result in a visually distinct block."""
    args_str = ", ".join(f"{k}={_short(v)}" for k, v in args.items())
    if _HAS_RICH:
        header = _RichText()
        header.append("⚙ ", style="bold yellow")
        header.append(name, style="bold cyan")
        header.append(f"({args_str})", style="dim")
        body = _RichText()
        body.append(result or "(no output)", style="dim" if result.startswith("ERROR") else None)
        console.print(_RichPanel(body, title=header, border_style="yellow", expand=False))
    else:
        print(_wrap(f"⚙ {name}({args_str})", "1;33"))
        out = result or "(no output)"
        for line in out.splitlines()[:80]:
            print("    " + line)
        if out.count("\n") > 80:
            print("    …(truncated)")


def _short(value, limit: int = 80) -> str:
    s = repr(value)
    if len(s) > limit:
        return s[: limit - 1] + "…"
    return s


# ---------- Streaming assistant render ----------

class StreamingMarkdown:
    """Incrementally renders markdown text. Falls back to plain print."""

    def __init__(self, console: Console):
        self.console = console
        self._buf = ""

    def feed(self, chunk: str) -> None:
        self._buf += chunk
        if _HAS_RICH:
            # Replace last line on each chunk (simple effect).
            sys.stdout.write("\033[F\033[K")
            self.console._c.print(_RichMarkdown(self._buf), end="")
        else:
            sys.stdout.write(chunk)
            sys.stdout.flush()

    def finish(self) -> None:
        if _HAS_RICH:
            self.console._c.print(_RichMarkdown(self._buf))
        else:
            print()


# ---------- Prompt ----------

def prompt(label: str = "you", multiline_indicator: str = "…") -> str:
    """Read a single line from stdin. For multi-line input, the user pastes
    blocks separated by blank lines (we accept them as-is). Press Ctrl-D / Ctrl-Z
    on an empty line to send."""
    try:
        print(f"\n[{label}] ", end="", flush=True)
        line = sys.stdin.readline()
        if not line:
            return ""
        # If the user pastes a block with internal newlines, accumulate until a
        # blank line is hit, then return.
        buf = [line.rstrip("\n")]
        while line and line.strip() != "":
            line = sys.stdin.readline()
            if not line:
                break
            if line.strip() == "":
                break
            buf.append(line.rstrip("\n"))
        return "\n".join(buf).strip()
    except KeyboardInterrupt:
        print()
        return ""


# ---------- Tab completion ----------

try:
    from prompt_toolkit import PromptSession
    from prompt_toolkit.completion import Completer, Completion, PathCompleter
    from prompt_toolkit.history import FileHistory
    from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
    _HAS_PROMPT_TOOLKIT = True
except Exception:
    _HAS_PROMPT_TOOLKIT = False


# The slash-command catalog used by the completer and by app.py.
# Structure: top-level commands, each with a list of known subcommand/value words.
# The completer uses this to suggest tokens; pressing Tab fills in the next one.
SLASH_COMMANDS = {
    "help": [],
    "exit": [],
    "quit": [],
    "provider": ["anthropic", "openai", "ollama"],
    "model": [],   # free text — model IDs vary
    "ollama-url": [],
    "key": [],
    "temp": [],    # 0.0–1.0
    "attach": [],  # path — handled by PathCompleter
    "paste": [],
    "paste-as": [],
    "files": [],
    "detach": [],
    "clear-files": [],
    "agent":       ["on", "off"],
    "shell":       ["on", "off"],
    "writes":      ["on", "off"],
    "root":        [],
    "rag":         ["folder", "embedder", "index", "clear", "on", "off", "k"],
    "history":     [],
    "clear":       [],
}

_RAG_EMBEDDERS = ["local-miniLM", "openai-3small", "ollama-nomic"]


class _BaseCompleter:
    """Stub used when prompt_toolkit is missing."""
    def get_completions(self, document, complete_event):  # pragma: no cover
        return iter(())


_BaseForCompletion = _BaseCompleter if not _HAS_PROMPT_TOOLKIT else Completer


class SlashCompleter(_BaseForCompletion):
    """Tab-completer for the REPL.

    Completes:
      * Slash command names when the line starts with `/`.
      * Subcommand words for /agent, /shell, /writes, /provider, /rag.
      * File paths for /attach and /root.
      * Pasted argument names for /paste-as (no completion; free text).

    When prompt_toolkit isn't installed, this is just a stub that yields nothing.
    """

    def get_completions(self, document, complete_event):
        if not _HAS_PROMPT_TOOLKIT:
            return
        text = document.text_before_cursor
        # Slash command name completion
        if text.startswith("/"):
            # First token: the command name itself
            if " " not in text:
                cmd_prefix = text[1:]
                for cmd in SLASH_COMMANDS:
                    if cmd.startswith(cmd_prefix):
                        yield Completion(f"/{cmd}", start_position=-len(text))
                return
            # Subsequent tokens
            parts = text.split(" ")
            cmd = parts[0][1:]
            current = parts[-1]
            consumed = len(text) - len(current)
            # Subcommand suggestions
            sub = SLASH_COMMANDS.get(cmd, [])
            for s in sub:
                if s.startswith(current):
                    yield Completion(s, start_position=-len(current))
            # Special-case: /rag embedder -> list of embedder IDs
            if cmd == "rag" and len(parts) >= 2 and parts[1] == "embedder":
                for e in _RAG_EMBEDDERS:
                    if e.startswith(current):
                        yield Completion(e, start_position=-len(current))
            # Special-case: /agent, /shell, /writes -> on/off (already in SLASH_COMMANDS)
            # Path completion for /attach and /root
            if cmd in ("attach", "root"):
                # Defer to prompt_toolkit's PathCompleter for the last token
                try:
                    pc = PathCompleter(only_directories=(cmd == "root"))
                    for c in pc.get_completions(document, complete_event):
                        yield c
                except Exception:
                    pass
            return
        # Non-slash input: no completion (free-form question).


def prompt_line(
    label: str = "you",
    *,
    completer: "SlashCompleter | None" = None,
    history_path: Optional[str] = None,
    multiline_indicator: str = "…",
) -> str:
    """Single-line prompt with optional tab completion and persistent history.

    Falls back to plain input() if prompt_toolkit isn't installed or if stdout
    isn't a TTY. Returns "" on Ctrl-C / Ctrl-D.
    """
    if not _HAS_PROMPT_TOOLKIT or not sys.stdin.isatty() or not sys.stdout.isatty():
        # Plain fallback (matches the multi-line `prompt()` style for consistency).
        try:
            return input(f"\n[{label}] ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return ""
    try:
        kwargs = {
            "message": [("class:label", f"[{label}] ")],
            "completer": completer,
            "auto_suggest": AutoSuggestFromHistory(),
            "multiline": False,
            "enable_history_search": True,
        }
        if history_path:
            try:
                kwargs["history"] = FileHistory(os.path.expanduser(history_path))
            except OSError:
                pass
        session = PromptSession(**kwargs)
        return session.prompt().strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return ""


# ---------- Banner ----------

BANNER = r"""
  +---------------------------------------+
  |  >> Code Assistant CLI                |
  |  type /help for commands              |
  +---------------------------------------+
"""


# ---------- Animations ----------

def animate_banner(duration: float = 1.2, console: Optional["Console"] = None) -> None:
    """Show a short ASCII rocket-launch animation.

    Each frame rewrites the same lines using \\r so it looks animated when
    stdout is a TTY. In a non-TTY (piped to a file, IDE preview, etc.) it
    just prints the final frame once.
    """
    rocket_frames = [
        # idle
        ("        ^        ", "       /=\\       ", "      /_=_\\      ", "        |        "),
        # flame
        ("        ^        ", "       /=\\       ", "      /_=_\\      ", "       /|\\       "),
        # bigger flame
        ("        ^        ", "       /=\\       ", "      /_=_\\      ", "      _/|\\\\_     "),
        # sparks
        ("       .^.       ", "       /=\\       ", "      /_=_\\      ", "      . | .      "),
    ]
    bar_frames = [
        "[          ]", "[#         ]", "[##        ]", "[###       ]",
        "[####      ]", "[#####     ]", "[######    ]", "[#######   ]",
        "[########  ]", "[######### ]", "[##########]",
    ]
    if not sys.stdout.isatty():
        # Static render for non-interactive contexts.
        print("        ^        ")
        print("       /=        ")
        print("      /_=_       ")
        print("        |        ")
        print("  [##########] READY")
        return

    end_at = time.time() + duration
    bi = 0
    try:
        while time.time() < end_at:
            rocket = rocket_frames[bi % len(rocket_frames)]
            bar = bar_frames[min(bi, len(bar_frames) - 1)]
            sys.stdout.write("\033[?25l")  # hide cursor
            for line in rocket:
                sys.stdout.write("\r" + line + "    \n")
            sys.stdout.write("\r" + bar + " loading...\n")
            sys.stdout.write("\033[F" * (len(rocket) + 1))  # move cursor back up
            sys.stdout.flush()
            time.sleep(0.10)
            bi += 1
        # Final stable frame
        sys.stdout.write("\033[?25h")  # restore cursor
        for line in rocket_frames[0]:
            sys.stdout.write("\r" + line + "\n")
        sys.stdout.write("\r[##########] READY\n\n")
        sys.stdout.flush()
    except (KeyboardInterrupt, Exception):
        sys.stdout.write("\033[?25h")  # always restore cursor


def animate_progress(steps: list[str], step_delay: float = 0.12) -> None:
    """Render a fake loading sequence. Each step gets its own animated bar.

    Designed for non-interactive use (CI logs, demos). Animation only runs
    when stdout is a TTY.
    """
    if not sys.stdout.isatty():
        for i, s in enumerate(steps, 1):
            print(f"[{i}/{len(steps)}] {s} [##########] 100%")
        return
    try:
        for i, step in enumerate(steps, 1):
            for pct in range(0, 101, 10):
                filled = "#" * (pct // 10)
                empty = " " * (10 - pct // 10)
                sys.stdout.write(f"\r[{i}/{len(steps)}] {step} [{filled}{empty}] {pct:3d}%")
                sys.stdout.flush()
                time.sleep(step_delay * 0.05)
            sys.stdout.write("\n")
        print()
    except KeyboardInterrupt:
        print()
