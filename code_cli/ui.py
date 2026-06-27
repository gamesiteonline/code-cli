"""Terminal UI helpers for **faliz** — the vivid Codex-style CLI.

Public surface:
- `Console`:          rich-backed print / rule / status / markdown helpers
                       with a vivid `THEME` and graceful ASCII fallback.
- `prompt()` / `prompt_line()`:  multi-line and tab-completed input.
- `render_tool_call()`: yellow-bordered panel around an agent tool
                       invocation + its result.
- `BANNER`:           a single quiet startup line (no animation).

The visual identity is **classic Codex**: cyan/yellow tool calls, green
confirmations, magenta highlights, box-drawing borders. When stdout
can't encode UTF-8 (legacy `cmd.exe` with cp1252), the box characters
swap for `+-+-|` so the layout still reads cleanly.
"""
from __future__ import annotations

import os
import shutil
import sys
import time
from contextlib import contextmanager
from typing import Iterator, Optional


# ---------------------------------------------------------------------------
# Encoding capability + safe text helper
# ---------------------------------------------------------------------------

#: Glyph substitutions used when stdout can't render UTF-8 box characters.
#: Single source of truth — `_ascii_glyph()` swaps these in one pass.
_ASCII_GLYPHS = {
    "╭": "+", "╮": "+", "╰": "+", "╯": "+",
    "│": "|", "─": "-", "┌": "+", "┐": "+",
    "└": "+", "┘": "+", "├": "+", "┤": "+",
    "┼": "+", "┬": "+", "┴": "+",
    "▸": ">", "▹": ">", "◂": "<", "◃": "<",
    "◆": "*", "◇": "o", "■": "#", "□": "o",
    "✓": "+", "✗": "x", "✘": "x", "↳": "->",
    "…": "...", "•": "*", "·": "-",
    "⚙": "[tool]", "⚠": "[!]", "🔍": "[search]",
    "🤖": "[agent]", "📁": "[rag]", "📎": "[files]",
    "📄": "[file]", "🗑": "[clear]",
}


def _utf8_capable() -> bool:
    """Return True if stdout can encode box-drawing characters.

    Honors `PYTHONIOENCODING` and `NO_FALIZ_UNICODE`. Probes with a real
    encode call so we catch the cp1252 default in legacy `cmd.exe`.
    """
    if os.environ.get("NO_FALIZ_UNICODE"):
        return False
    enc = sys.stdout.encoding or "utf-8"
    try:
        "╭─│╮".encode(enc)
        return True
    except (UnicodeEncodeError, LookupError):
        return False


def _ascii_glyphs(text: str) -> str:
    """Translate box characters to ASCII equivalents when needed.

    This is unconditional — callers gate it via `_utf8_capable()`. We
    keep it pure so it's safe to call from any context.
    """
    if not isinstance(text, str):
        return text
    for src, dst in _ASCII_GLYPHS.items():
        text = text.replace(src, dst)
    return text


def _g(text: str) -> str:
    """Return text with Unicode glyphs if the terminal can render them,
    otherwise return the ASCII-swapped version."""
    if not isinstance(text, str):
        return text
    if _utf8_capable():
        return text
    return _ascii_glyphs(text)


# Public alias kept for backwards-compat with anything that imported it.
def _safe(text) -> str:
    if not isinstance(text, str):
        return text
    enc = sys.stdout.encoding or "utf-8"
    try:
        text.encode(enc)
        return text
    except (UnicodeEncodeError, LookupError):
        return _ascii_glyphs(text)


# ---------------------------------------------------------------------------
# Optional rich import
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Theme — the named styles that give faliz its vivid identity.
# Names map to rich style strings; the plain-ANSI fallback ignores names
# and relies on the per-call color hint instead.
# ---------------------------------------------------------------------------

THEME: dict[str, str] = {
    "you":          "bold cyan",
    "assistant":    "bold magenta",
    "provider":     "cyan",
    "tool_call":    "bold yellow",
    "tool_result":  "green",
    "ok":           "bold green",
    "warn":         "bold yellow",
    "err":          "bold red",
    "rule":         "cyan",
    "dim":          "dim",
    "dim_cyan":     "dim cyan",
    "code":         "on grey11",
    "tool_panel":   "yellow",
}


# ---------------------------------------------------------------------------
# Plain ANSI fallback helpers
# ---------------------------------------------------------------------------

def _ansi(code: str) -> str:
    return f"\x1b[{code}m"


def _wrap(s: str, *codes: str) -> str:
    if not sys.stdout.isatty():
        return s
    return "".join(_ansi(c) for c in codes) + s + _ansi("0")


_STYLE_TO_ANSI: dict[str, tuple[str, ...]] = {
    # bold + colour combos map to the same ANSI the old code used.
    "bold cyan":     ("1;36",),
    "bold magenta":  ("1;35",),
    "bold yellow":   ("1;33",),
    "bold green":    ("1;32",),
    "bold red":      ("1;31",),
    "cyan":          ("36",),
    "yellow":        ("33",),
    "green":         ("32",),
    "red":           ("31",),
    "magenta":       ("35",),
    "dim":           ("2",),
    "dim cyan":      ("2;36",),
    "yellow":        ("33",),
}


def _style_to_ansi(style: str) -> tuple[str, ...]:
    """Look up a rich-style string in the ANSI table; default to no codes."""
    if not style:
        return ()
    return _STYLE_TO_ANSI.get(style, ())


# ---------------------------------------------------------------------------
# Console — vivid renderer with rich + plain fallback
# ---------------------------------------------------------------------------

class Console:
    """Thin wrapper that prefers Rich but falls back to ANSI / ASCII.

    All `print()` calls go through `_safe()` / `_ascii_glyphs()` so the
    output is safe even on legacy Windows consoles.
    """

    def __init__(self):
        if _HAS_RICH:
            self._c = _RichConsole(highlight=False, soft_wrap=True, force_terminal=None)
        else:
            self._c = None
        self._width = shutil.get_terminal_size((100, 20)).columns
        self._utf8 = _utf8_capable()

    @property
    def width(self) -> int:
        return shutil.get_terminal_size((100, 20)).columns

    @property
    def utf8(self) -> bool:
        return self._utf8

    # -- core print ---------------------------------------------------------

    def print(self, *args, style: Optional[str] = None) -> None:
        safe_args = tuple(_g(a) if isinstance(a, str) else a for a in args)
        if self._c is not None:
            try:
                self._c.print(*safe_args, style=style)
                return
            except UnicodeEncodeError:
                pass
        msg = " ".join(str(a) for a in safe_args)
        if style and sys.stdout.isatty():
            print(_wrap(msg, *_style_to_ansi(style)))
        else:
            try:
                print(msg)
            except UnicodeEncodeError:
                print(msg.encode("ascii", "replace").decode("ascii"))

    # -- styled helpers (semantic shortcuts) --------------------------------

    def ok(self, msg: str) -> None:
        self.print(_g(msg), style=THEME["ok"])

    def warn(self, msg: str) -> None:
        self.print(_g(msg), style=THEME["warn"])

    def err(self, msg: str) -> None:
        self.print(_g(msg), style=THEME["err"])

    def dim(self, msg: str) -> None:
        self.print(_g(msg), style=THEME["dim"])

    def tool(self, msg: str) -> None:
        self.print(_g(msg), style=THEME["tool_call"])

    # -- tag context manager: `with console.tag("you"): ...` ---------------

    @contextmanager
    def tag(self, name: str) -> Iterator[None]:
        """Print a coloured tag like `[you] ` then yield.

        Useful when the next line of input comes from a different source
        than `console.print()` (e.g. `prompt_toolkit`).
        """
        label = f"[{name}] "
        style = THEME.get(name, "")
        if self._c is not None:
            try:
                self._c.print(_g(label), style=style, end="")
            except UnicodeEncodeError:
                sys.stdout.write(_g(label))
                sys.stdout.flush()
        elif sys.stdout.isatty() and style:
            sys.stdout.write(_wrap(_g(label), *_style_to_ansi(style)))
            sys.stdout.flush()
        else:
            sys.stdout.write(_g(label))
            sys.stdout.flush()
        yield

    # -- horizontal rule with coloured title -------------------------------

    def rule(self, title: str = "", style: str = "") -> None:
        style = style or THEME["rule"]
        if self._c is not None:
            try:
                self._c.rule(_g(title), style=style)
                return
            except UnicodeEncodeError:
                pass
        # Plain fallback: title in colour, flanked by ASCII dashes.
        width = self.width
        bar = "─" if self._utf8 else "-"
        if title:
            label = f" {title} "
            n = max(2, (width - len(label)) // 2)
            line = bar * n + label + bar * n
        else:
            line = bar * width
        if sys.stdout.isatty() and style:
            print(_wrap(_g(line), *_style_to_ansi(style)))
        else:
            print(_g(line))

    # -- spinner -----------------------------------------------------------

    def status(self, message: str):
        """Context manager showing a spinner while work happens."""
        if self._c is not None:
            return self._c.status(_g(message), spinner="dots")
        # Plain fallback
        class _Plain:
            def __enter__(self_inner):
                sys.stdout.write(f"… {_g(message)}\n")
                sys.stdout.flush()
                return self_inner
            def __exit__(self_inner, *a):
                return False
        return _Plain()

    # -- markdown + syntax-highlighted code --------------------------------

    def markdown(self, text: str) -> None:
        if self._c is not None:
            try:
                self._c.print(_RichMarkdown(_g(text)))
                return
            except UnicodeEncodeError:
                pass
        print(_g(text))

    def code(self, text: str, language: str = "text") -> None:
        if self._c is not None:
            try:
                self._c.print(_RichSyntax(text, language, theme="monokai", word_wrap=True))
                return
            except UnicodeEncodeError:
                pass
        print(f"```{language}")
        print(text)
        print("```")


# ---------------------------------------------------------------------------
# Tool-call rendering — vivid yellow panel around an agent tool call
# ---------------------------------------------------------------------------

def render_tool_call(console: Console, name: str, args: dict, result: str = "",
                     *, result_inline: bool = True) -> None:
    """Print a tool invocation + (optionally) result inside a yellow panel.

    When `result_inline` is True the body of the panel contains the
    truncated result; otherwise the caller is expected to print the
    result separately (kept for compatibility with the streaming flow).
    """
    args_str = ", ".join(f"{k}={_short(v)}" for k, v in args.items())
    title = f"⚙ {name}({args_str})"
    body = result if result else "(no output yet)"

    if _HAS_RICH:
        header = _RichText()
        header.append("⚙ ", style=THEME["tool_call"])
        header.append(name, style="bold yellow")
        header.append(f"({args_str})", style="dim")
        if result_inline and result:
            body_text = _RichText(result, style=THEME["tool_result"])
            console.print(_RichPanel(
                body_text,
                title=header,
                border_style=THEME["tool_panel"],
                expand=False,
                padding=(0, 1),
            ))
        else:
            console.print(_RichPanel(
                _RichText("(running...)", style="dim"),
                title=header,
                border_style=THEME["tool_panel"],
                expand=False,
                padding=(0, 1),
            ))
        return

    # Plain fallback: ASCII box around the call.
    bar = "─" if console.utf8 else "-"
    corner_open, corner_close = ("╭", "╮") if console.utf8 else ("+", "+")
    corner_bot_l, corner_bot_r = ("╰", "╯") if console.utf8 else ("+", "+")
    pipe = "│" if console.utf8 else "|"
    width = max(40, min(console.width - 4, len(title) + 6))
    print(_wrap(_ascii_glyphs(f"{corner_open}{bar * 2} {title} {bar * (width - len(title) - 5)}{corner_close}"),
                *_style_to_ansi(THEME["tool_panel"])))
    if result_inline and result:
        for line in result.splitlines()[:60]:
            print(f"{pipe}  {_ascii_glyphs(line)}")
        if result.count("\n") > 60:
            print(f"{pipe}  ...(truncated)")
    else:
        print(f"{pipe}  (running...)")
    print(f"{corner_bot_l}{bar * (width - 1)}{corner_bot_r}")


def _short(value, limit: int = 80) -> str:
    s = repr(value)
    if len(s) > limit:
        return s[: limit - 1] + "…"
    return s


# ---------------------------------------------------------------------------
# Streaming assistant render
# ---------------------------------------------------------------------------

class StreamingMarkdown:
    """Incrementally renders markdown text. Falls back to plain print."""

    def __init__(self, console: Console):
        self.console = console
        self._buf = ""

    def feed(self, chunk: str) -> None:
        self._buf += chunk
        if _HAS_RICH:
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


# ---------------------------------------------------------------------------
# Plain multi-line prompt (used by /paste and the bare-bones fallback)
# ---------------------------------------------------------------------------

def prompt(label: str = "you", multiline_indicator: str = "…") -> str:
    """Read a single line from stdin; accumulate until a blank line."""
    try:
        sys.stdout.write(f"\n[{label}] ")
        sys.stdout.flush()
        line = sys.stdin.readline()
        if not line:
            return ""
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


# ---------------------------------------------------------------------------
# Tab completion (kept as-is from the original implementation)
# ---------------------------------------------------------------------------

try:
    from prompt_toolkit import PromptSession
    from prompt_toolkit.completion import Completer, Completion, PathCompleter
    from prompt_toolkit.history import FileHistory
    from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
    _HAS_PROMPT_TOOLKIT = True
except Exception:
    _HAS_PROMPT_TOOLKIT = False


SLASH_COMMANDS = {
    "help": [],
    "exit": [],
    "quit": [],
    "provider": ["anthropic", "openai", "ollama"],
    "model": [],
    "ollama-url": [],
    "key": [],
    "temp": [],
    "attach": [],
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
    """Tab-completer for the REPL."""

    def get_completions(self, document, complete_event):
        if not _HAS_PROMPT_TOOLKIT:
            return
        text = document.text_before_cursor
        if text.startswith("/"):
            if " " not in text:
                cmd_prefix = text[1:]
                for cmd in SLASH_COMMANDS:
                    if cmd.startswith(cmd_prefix):
                        yield Completion(f"/{cmd}", start_position=-len(text))
                return
            parts = text.split(" ")
            cmd = parts[0][1:]
            current = parts[-1]
            sub = SLASH_COMMANDS.get(cmd, [])
            for s in sub:
                if s.startswith(current):
                    yield Completion(s, start_position=-len(current))
            if cmd == "rag" and len(parts) >= 2 and parts[1] == "embedder":
                for e in _RAG_EMBEDDERS:
                    if e.startswith(current):
                        yield Completion(e, start_position=-len(current))
            if cmd in ("attach", "root"):
                try:
                    pc = PathCompleter(only_directories=(cmd == "root"))
                    for c in pc.get_completions(document, complete_event):
                        yield c
                except Exception:
                    pass
            return


def prompt_line(
    label: str = "you",
    *,
    completer: "SlashCompleter | None" = None,
    history_path: Optional[str] = None,
    multiline_indicator: str = "…",
    prompt_style: str = THEME["you"],
    arrow: str = "▸ ",
) -> str:
    """Single-line prompt with tab completion and persistent history.

    When `prompt_toolkit` is installed, the label is rendered with
    `prompt_style` (default: bold cyan) and a `▸` arrow follows. The
    plain fallback uses the same arrow when UTF-8 is available, otherwise
    `> `. Returns "" on Ctrl-C / Ctrl-D.
    """
    label_text = f"[{label}] {arrow if _utf8_capable() else '> '}"

    if not _HAS_PROMPT_TOOLKIT or not sys.stdin.isatty() or not sys.stdout.isatty():
        try:
            # Apply ANSI manually for the plain fallback so the label pops.
            if sys.stdout.isatty() and prompt_style:
                sys.stdout.write(_wrap(_g(label_text),
                                       *_style_to_ansi(prompt_style)))
            else:
                sys.stdout.write(_g(label_text))
            sys.stdout.flush()
            return input().strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return ""

    try:
        # prompt_toolkit expects rich-style strings for class styles.
        style_cls = f"class:faliz.{label}"
        kwargs = {
            "message": [
                (f"class:{style_cls}.label", f"[{label}] "),
                (f"class:{style_cls}.arrow", arrow),
            ],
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

        from prompt_toolkit.styles import Style as _PtStyle
        kwargs["style"] = _PtStyle.from_dict({
            style_cls + ".label": prompt_style,
            style_cls + ".arrow": "bold cyan",
        })
        session = PromptSession(**kwargs)
        return session.prompt().strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return ""


# ---------------------------------------------------------------------------
# Banner — a single quiet line, replaces the old ASCII rocket animation.
# ---------------------------------------------------------------------------

#: Single-line startup banner for **faliz**.  The version is filled in
#: at runtime from `code_cli.__version__` so the docs and the actual
#: binary never drift.
BANNER_TEMPLATE = "  ◆  faliz  ·  code assistant CLI  ·  v{version}\n"

#: Backwards-compat alias for anything that imported the old ASCII rocket.
BANNER = r"""
  +---------------------------------------+
  |  >> Code Assistant CLI                |
  |  type /help for commands              |
  +---------------------------------------+
"""


def render_banner(version: str = "2.1") -> None:
    """Print the quiet single-line banner once at startup.

    Called by `app.main()` rather than imported and printed directly so
    the version number can be injected.
    """
    sys.stdout.write(_g(BANNER_TEMPLATE.format(version=version)))
    sys.stdout.flush()


# ---------------------------------------------------------------------------
# Backwards-compat shims for `animate_banner` / `animate_progress`
#
# These used to do a rocket-launch animation and a fake progress bar.
# They're removed in favour of a quiet startup line, but kept as no-ops
# so any old code that imported them keeps working.
# ---------------------------------------------------------------------------

def animate_banner(duration: float = 1.2, console: Optional["Console"] = None) -> None:
    """No-op stub — the old rocket animation has been retired."""
    return None


def animate_progress(steps: list[str], step_delay: float = 0.12) -> None:
    """No-op stub — the old fake progress bar has been retired.

    For visual loading feedback inside faliz, use `console.status()`
    as a context manager instead.
    """
    return None