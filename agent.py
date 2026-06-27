"""Tool use and the agent loop.

Tools available to the model:
  read_file, list_dir, search_files    — always allowed when agent mode is on
  run_shell                            — only when allow_shell is True
  write_file, apply_diff               — only when allow_writes is True

The agent loop (run_agent) works with both Anthropic and OpenAI providers
because `providers.py` normalizes the wire formats into StreamEvents.

The UI is in `app.py`: tool execution is rendered in `st.status` blocks.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator, Optional

from providers import StreamEvent, ToolCall


# ---------- Tool context ----------

@dataclass
class ToolContext:
    """Holds shared settings passed to every tool call."""
    root: Path                              # all file ops are confined here
    allow_shell: bool = False
    allow_writes: bool = False
    shell_timeout: int = 30
    max_file_bytes: int = 1_000_000         # read cap per file (1 MB)
    max_output_bytes: int = 50_000          # truncate tool output to keep prompts sane

    def resolve_safe(self, path: str) -> Optional[Path]:
        """Resolve `path` against `root` and ensure it doesn't escape. Returns None on violation."""
        try:
            p = (self.root / path).resolve() if not os.path.isabs(path) else Path(path).resolve()
            root = self.root.resolve()
            # Allow the path itself or any descendant of root.
            if p == root or root in p.parents:
                return p
            return None
        except OSError:
            return None


# ---------- Tool schemas (JSON-Schema / OpenAI function format) ----------

# A single normalized shape: {name, description, parameters (JSON Schema)}.
# `providers.py` converts these into the wire format each provider expects.

TOOL_SCHEMAS: list[dict] = [
    {
        "name": "read_file",
        "description": (
            "Read the contents of a file relative to the working directory. "
            "Returns up to 1 MB of text. Use this to inspect code before editing."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to the file, relative to the working directory."},
                "max_lines": {"type": "integer", "description": "Optional cap on number of lines returned."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "list_dir",
        "description": (
            "List files and directories inside a path. Hidden files and common "
            "build dirs (.git, node_modules, __pycache__, etc.) are excluded."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Directory path, relative to the working directory. Use '.' for the root."},
                "max_entries": {"type": "integer", "description": "Cap on entries returned (default 200)."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "search_files",
        "description": (
            "Search for a text pattern (regex or literal substring) across files "
            "under a directory. Returns matching lines with file paths and line numbers."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Regex or substring to search for."},
                "path": {"type": "string", "description": "Directory to search under. Defaults to working directory."},
                "glob": {"type": "string", "description": "Optional file glob, e.g. '*.py'."},
                "max_results": {"type": "integer", "description": "Cap on results (default 50)."},
            },
            "required": ["pattern"],
        },
    },
    {
        "name": "run_shell",
        "description": (
            "Execute a shell command. Output is captured and returned. "
            "Use sparingly — prefer the read-only tools when possible."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "Shell command to execute."},
                "timeout": {"type": "integer", "description": "Optional per-command timeout in seconds."},
            },
            "required": ["command"],
        },
    },
    {
        "name": "write_file",
        "description": (
            "Create or overwrite a file with the given content. Will refuse to "
            "write outside the working directory."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path relative to the working directory."},
                "content": {"type": "string", "description": "Full file content to write."},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "apply_diff",
        "description": (
            "Apply a unified diff to a file. Useful for editing existing files "
            "without rewriting them entirely. The diff must be in unified format "
            "with @@ hunk headers."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path relative to the working directory."},
                "diff": {"type": "string", "description": "Unified diff text."},
            },
            "required": ["path", "diff"],
        },
    },
]


# ---------- Tool implementations ----------

def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... (truncated, {len(text) - limit:,} more chars)"


def tool_read_file(ctx: ToolContext, path: str, max_lines: Optional[int] = None) -> str:
    p = ctx.resolve_safe(path)
    if p is None:
        return f"ERROR: '{path}' is outside the working directory."
    if not p.exists() or not p.is_file():
        return f"ERROR: file not found: {path}"
    try:
        if p.stat().st_size > ctx.max_file_bytes:
            return f"ERROR: file too large ({p.stat().st_size:,} bytes; cap {ctx.max_file_bytes:,})."
        text = p.read_text(encoding="utf-8", errors="ignore")
    except OSError as e:
        return f"ERROR reading file: {e}"
    if max_lines:
        lines = text.splitlines()
        text = "\n".join(lines[:max_lines])
        if len(lines) > max_lines:
            text += f"\n... ({len(lines) - max_lines:,} more lines)"
    return _truncate(text, ctx.max_output_bytes)


def tool_list_dir(ctx: ToolContext, path: str = ".", max_entries: int = 200) -> str:
    p = ctx.resolve_safe(path)
    if p is None:
        return f"ERROR: '{path}' is outside the working directory."
    if not p.exists() or not p.is_dir():
        return f"ERROR: not a directory: {path}"
    ignore = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}
    entries = []
    try:
        for entry in sorted(p.iterdir(), key=lambda x: (x.is_file(), x.name.lower())):
            if entry.name in ignore:
                continue
            if entry.name.startswith(".") and entry.name not in (".env.example", ".gitignore"):
                continue
            tag = "/" if entry.is_dir() else ""
            entries.append(f"{entry.name}{tag}")
            if len(entries) >= max_entries:
                entries.append(f"... (capped at {max_entries:,} entries)")
                break
    except OSError as e:
        return f"ERROR listing directory: {e}"
    return "\n".join(entries) if entries else "(empty directory)"


def tool_search_files(ctx: ToolContext, pattern: str, path: str = ".",
                      glob: Optional[str] = None, max_results: int = 50) -> str:
    p = ctx.resolve_safe(path)
    if p is None:
        return f"ERROR: '{path}' is outside the working directory."
    if not p.exists() or not p.is_dir():
        return f"ERROR: not a directory: {path}"
    try:
        regex = re.compile(pattern)
    except re.error as e:
        return f"ERROR: invalid regex: {e}"

    matches: list[str] = []
    for root, dirs, files in os.walk(p):
        dirs[:] = [d for d in dirs if d not in {".git", "node_modules", "__pycache__", ".venv", "venv"}]
        for fn in files:
            if glob and not _glob_match(fn, glob):
                continue
            fpath = Path(root) / fn
            try:
                if fpath.stat().st_size > ctx.max_file_bytes:
                    continue
                text = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for i, line in enumerate(text.splitlines(), start=1):
                if regex.search(line):
                    rel = fpath.relative_to(ctx.root)
                    matches.append(f"{rel}:{i}: {line.rstrip()}")
                    if len(matches) >= max_results:
                        matches.append(f"... (capped at {max_results:,} results)")
                        return _truncate("\n".join(matches), ctx.max_output_bytes)
    return _truncate("\n".join(matches) if matches else "(no matches)", ctx.max_output_bytes)


def _glob_match(name: str, pattern: str) -> bool:
    import fnmatch
    return fnmatch.fnmatch(name, pattern)


def tool_run_shell(ctx: ToolContext, command: str, timeout: Optional[int] = None) -> str:
    if not ctx.allow_shell:
        return "ERROR: shell commands are disabled. Enable 'Allow shell commands' in the sidebar."
    timeout = timeout or ctx.shell_timeout
    try:
        result = subprocess.run(
            command, shell=True, capture_output=True, text=True,
            timeout=timeout, cwd=str(ctx.root),
        )
    except subprocess.TimeoutExpired:
        return f"ERROR: command timed out after {timeout}s"
    except Exception as e:
        return f"ERROR: {e}"
    out = (result.stdout or "") + (("\n" + result.stderr) if result.stderr else "")
    summary = f"\n[exit {result.returncode}, {len(out):,} chars]"
    return _truncate((out or "(no output)") + summary, ctx.max_output_bytes)


def tool_write_file(ctx: ToolContext, path: str, content: str) -> str:
    if not ctx.allow_writes:
        return "ERROR: file writes are disabled. Enable 'Allow file edits' in the sidebar."
    p = ctx.resolve_safe(path)
    if p is None:
        return f"ERROR: '{path}' is outside the working directory."
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"Wrote {len(content):,} bytes to {p}"
    except OSError as e:
        return f"ERROR writing file: {e}"


def tool_apply_diff(ctx: ToolContext, path: str, diff: str) -> str:
    if not ctx.allow_writes:
        return "ERROR: file edits are disabled. Enable 'Allow file edits' in the sidebar."
    p = ctx.resolve_safe(path)
    if p is None:
        return f"ERROR: '{path}' is outside the working directory."
    if not p.exists():
        return f"ERROR: file does not exist (use write_file to create it): {path}"
    try:
        original = p.read_text(encoding="utf-8")
    except OSError as e:
        return f"ERROR reading file: {e}"
    patched, n_hunks = _apply_unified_diff(original, diff)
    if patched is None:
        return f"ERROR: could not apply diff cleanly ({n_hunks} hunks attempted)."
    try:
        p.write_text(patched, encoding="utf-8")
        return f"Applied {n_hunks} hunks to {p}"
    except OSError as e:
        return f"ERROR writing file: {e}"


def _apply_unified_diff(original: str, diff: str) -> tuple[Optional[str], int]:
    """Tiny unified-diff applier.

    Supports the subset of unified diff that LLMs usually emit:
      - Lines starting with '-' (remove), ' ' (context), '+' (add)
      - Hunks delimited by '@@ -a,b +c,d @@' (we don't strictly validate counts)
    Returns (patched_text, n_hunks) on success; (None, n_hunks_attempted) on failure.
    """
    original_lines = original.splitlines(keepends=True)
    out: list[str] = []
    orig_idx = 0
    diff_lines = diff.splitlines(keepends=True)
    i = 0
    n_hunks = 0
    while i < len(diff_lines):
        line = diff_lines[i]
        if line.startswith("@@"):
            n_hunks += 1
            i += 1
            continue
        if line.startswith("---") or line.startswith("+++"):
            i += 1
            continue
        prefix = line[:1]
        body = line[1:]
        if prefix == " ":
            if orig_idx >= len(original_lines) or original_lines[orig_idx].rstrip("\n") != body.rstrip("\n"):
                return None, n_hunks
            out.append(original_lines[orig_idx])
            orig_idx += 1
        elif prefix == "-":
            if orig_idx >= len(original_lines) or original_lines[orig_idx].rstrip("\n") != body.rstrip("\n"):
                return None, n_hunks
            orig_idx += 1
        elif prefix == "+":
            out.append(body if body.endswith("\n") else body + "\n")
        elif prefix == "\\":   # "\ No newline at end of file" — ignore
            pass
        else:
            # Unknown line — skip silently
            pass
        i += 1
    # Append any remaining original lines
    out.extend(original_lines[orig_idx:])
    return "".join(out), n_hunks


# ---------- Tool dispatch ----------

TOOL_DISPATCH = {
    "read_file":    tool_read_file,
    "list_dir":     tool_list_dir,
    "search_files": tool_search_files,
    "run_shell":    tool_run_shell,
    "write_file":   tool_write_file,
    "apply_diff":   tool_apply_diff,
}


def execute_tool(name: str, args: dict, ctx: ToolContext) -> str:
    fn = TOOL_DISPATCH.get(name)
    if fn is None:
        return f"ERROR: unknown tool '{name}'"
    try:
        return fn(ctx, **args)
    except TypeError as e:
        return f"ERROR: bad arguments for {name}: {e}"
    except Exception as e:
        return f"ERROR in {name}: {e}"


# ---------- Agent loop ----------

@dataclass
class AgentStep:
    """One yielded item from run_agent — drives both UI rendering and message-building."""
    kind: str                     # "text_delta" | "tool_call" | "tool_result" | "done" | "error"
    text: str = ""
    tool_call: Optional[ToolCall] = None
    tool_result: str = ""
    error: str = ""


def build_tool_listing() -> str:
    """Plain-text listing of available tools for the system prompt."""
    lines = []
    for t in TOOL_SCHEMAS:
        lines.append(f"- {t['name']}: {t['description'].split('.')[0]}.")
    return "\n".join(lines)


def run_agent(
    *, provider, messages: list[dict], system: str, model: str,
    temperature: float, max_tokens: int, ctx: ToolContext,
    max_steps: int = 10,
) -> Iterator[AgentStep]:
    """Drive the model in a tool-use loop.

    `messages` is a list of {"role": ..., "content": ...} dicts in the Anthropic
    shape — including tool_result blocks appended during the loop.

    Yields AgentSteps; the caller is responsible for keeping the displayed UI
    in sync with the assistant's text and showing tool execution as it happens.
    """
    # Filter the available tool set based on what's enabled in ctx.
    available = []
    for t in TOOL_SCHEMAS:
        if t["name"] in ("run_shell",) and not ctx.allow_shell:
            continue
        if t["name"] in ("write_file", "apply_diff") and not ctx.allow_writes:
            continue
        available.append(t)

    # If no tools are actually enabled, fall back to plain chat.
    if not available:
        yield AgentStep(kind="error", error="No tools enabled (check agent-mode checkboxes).")
        return

    consecutive_errors = 0
    for step in range(max_steps):
        # Re-stream from the provider; collect text and any tool calls.
        text_buf = ""
        tool_calls: list[ToolCall] = []
        stop_reason = ""
        try:
            for ev in provider.stream_with_tools(
                messages=messages, system=system, model=model,
                temperature=temperature, max_tokens=max_tokens, tools=available,
            ):
                if ev.kind == "text":
                    text_buf += ev.text
                    yield AgentStep(kind="text_delta", text=ev.text)
                elif ev.kind == "tool_use" and ev.tool_call is not None:
                    tool_calls.append(ev.tool_call)
                elif ev.kind == "stop":
                    stop_reason = ev.stop_reason
                elif ev.kind == "error":
                    yield AgentStep(kind="error", error=ev.error)
                    return
        except Exception as e:
            yield AgentStep(kind="error", error=f"Provider error: {e}")
            return

        # If no tool calls, we're done with this turn.
        if not tool_calls:
            yield AgentStep(kind="done")
            return

        # Append the assistant turn to message history. Provider-specific shaping.
        if provider.name == "anthropic":
            assistant_content = []
            if text_buf:
                assistant_content.append({"type": "text", "text": text_buf})
            for tc in tool_calls:
                assistant_content.append({
                    "type": "tool_use",
                    "id": tc.id, "name": tc.name, "input": tc.input,
                })
            messages.append({"role": "assistant", "content": assistant_content})
        elif provider.name == "openai":
            # OpenAI stores tool calls as a single assistant message.
            oa_tool_calls = [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.name, "arguments": _safe_json(tc.input)}}
                for tc in tool_calls
            ]
            messages.append({
                "role": "assistant",
                "content": text_buf or "",
                "tool_calls": oa_tool_calls,
            })
        else:
            # Unknown provider: bail.
            yield AgentStep(kind="error", error=f"Agent mode not supported for provider '{provider.name}'.")
            return

        # Execute each tool call, append results, yield them.
        tool_results = []
        for tc in tool_calls:
            yield AgentStep(kind="tool_call", tool_call=tc)
            result = execute_tool(tc.name, tc.input, ctx)
            consecutive_errors = 0 if not result.startswith("ERROR:") else consecutive_errors + 1
            yield AgentStep(kind="tool_result", tool_result=result)
            tool_results.append((tc.id, result))

        # Append results to messages in the right shape per provider.
        if provider.name == "anthropic":
            messages.append({
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": tid, "content": res}
                    for tid, res in tool_results
                ],
            })
        elif provider.name == "openai":
            for tid, res in tool_results:
                messages.append({"role": "tool", "tool_call_id": tid, "content": res})

        if consecutive_errors >= 3:
            yield AgentStep(kind="error", error="Aborting after 3 consecutive tool errors.")
            return

    yield AgentStep(kind="done")


def _safe_json(obj) -> str:
    import json
    return json.dumps(obj, ensure_ascii=False)