"""Multi-file context for the chat session.

A `ContextManager` holds a list of `ContextFile` entries (paste, upload, or RAG).
The agent loop and the simple Q&A path both pull context from here via
`format_for_prompt()`, which truncates to a budget and renders fenced blocks.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable


# ---------- Paste splitting ----------

# Marker the user can use to bundle multiple files in a single paste:
#
#     # === FILE: src/utils.py ===
#     def foo(): ...
#     # === FILE: src/main.py ===
#     def main(): ...
#
# The leading `#` comment is for Python; the matcher is language-agnostic.
FILE_MARKER_RE = re.compile(r"^\s*(?:#|//|--)\s*===\s*FILE:\s*(.+?)\s*===\s*$", re.MULTILINE)


def split_paste(text: str) -> list[tuple[str, str]]:
    """Split a paste containing `# === FILE: name ===` markers into (name, content) pairs.

    If no markers are found, returns a single ("pasted.txt", text) entry."""
    matches = list(FILE_MARKERRe_finditer(text))   # helper below
    if not matches:
        return [("pasted.txt", text.strip())]
    out: list[tuple[str, str]] = []
    for i, m in enumerate(matches):
        name = m.group(1).strip()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end].strip("\n")
        out.append((name, body))
    return out


def FILE_MARKERRe_finditer(text: str):
    return FILE_MARKER_RE.finditer(text)


# ---------- Data class ----------

@dataclass
class ContextFile:
    name: str
    content: str
    source: str = "paste"        # "paste" | "upload" | "rag"
    note: str = ""               # e.g. "similarity 0.81" for RAG hits
    line_start: int = 0          # for RAG: line in the original file
    line_end: int = 0

    @property
    def size(self) -> int:
        return len(self.content)

    def label(self) -> str:
        if self.source == "rag" and self.note:
            return f"{self.name}  •  {self.note}"
        if self.source == "upload":
            return f"{self.name}  •  uploaded"
        return f"{self.name}  •  {self.source}"


# ---------- Manager ----------

@dataclass
class ContextManager:
    files: list[ContextFile] = field(default_factory=list)

    # ---- mutations ----
    def add(self, cf: ContextFile) -> None:
        # De-dupe by (name, source): re-adding overwrites.
        self.files = [f for f in self.files if not (f.name == cf.name and f.source == cf.source)]
        self.files.append(cf)

    def add_paste(self, text: str, default_name: str = "pasted.txt") -> list[str]:
        """Split on file markers, add each piece. Returns the list of names added."""
        names = []
        for name, content in split_paste(text):
            if not name or name == "pasted.txt":
                name = default_name if not names else f"{default_name.rsplit('.', 1)[0]}_{len(names) + 1}.txt"
            self.add(ContextFile(name=name, content=content, source="paste"))
            names.append(name)
        return names

    def add_upload(self, filename: str, content: str) -> None:
        self.add(ContextFile(name=filename, content=content, source="upload"))

    def add_rag(self, hits: Iterable[ContextFile]) -> int:
        """Add RAG hits (each with its own note). Returns how many were added."""
        before = len(self.files)
        for h in hits:
            self.add(h)
        return len(self.files) - before

    def remove(self, name: str, source: str) -> None:
        self.files = [f for f in self.files if not (f.name == name and f.source == source)]

    def remove_by_index(self, idx: int) -> None:
        if 0 <= idx < len(self.files):
            del self.files[idx]

    def clear(self) -> None:
        self.files.clear()

    def clear_source(self, source: str) -> None:
        self.files = [f for f in self.files if f.source != source]

    # ---- inspection ----
    def is_empty(self) -> bool:
        return not self.files

    def total_chars(self) -> int:
        return sum(f.size for f in self.files)

    # ---- rendering ----
    def format_for_prompt(self, max_chars: int = 150_000, language_hint: str = "") -> str:
        """Render all attached files as fenced blocks with headers.

        Truncates oldest files first if the total exceeds max_chars."""
        if not self.files:
            return ""

        # Build rendered blocks with their (file, content) so we can truncate precisely.
        rendered: list[tuple[ContextFile, str]] = []
        for f in self.files:
            header = f"### `{f.name}`"
            if f.note:
                header += f" — {f.note}"
            block = f"{header}\n```{language_hint}\n{f.content}\n```"
            rendered.append((f, block))

        total = sum(len(b) for _, b in rendered)
        if total <= max_chars:
            return "\n\n".join(b for _, b in rendered)

        # Truncate: drop oldest non-RAG files first, then truncate largest.
        keep = list(rendered)
        # Drop oldest paste/upload until under budget; never drop all.
        while total > max_chars:
            drop_idx = next(
                (i for i, (f, _) in enumerate(keep) if f.source in ("paste", "upload")),
                None,
            )
            if drop_idx is None:
                break
            _, removed = keep.pop(drop_idx)
            total -= len(removed)
        # Final safety: truncate the largest block.
        if total > max_chars and keep:
            i = max(range(len(keep)), key=lambda j: len(keep[j][1]))
            f, b = keep[i]
            budget = max_chars
            truncated_body = b[:budget] + "\n... (truncated)\n```"
            keep[i] = (f, truncated_body)
            total = sum(len(b) for _, b in keep)
        return "\n\n".join(b for _, b in keep) + f"\n\n*(Context truncated to {max_chars:,} chars; {len(keep)} files kept)*"

    # ---- serialization (handy for session_state or debugging) ----
    def to_dict(self) -> list[dict]:
        return [
            {"name": f.name, "content": f.content, "source": f.source,
             "note": f.note, "line_start": f.line_start, "line_end": f.line_end}
            for f in self.files
        ]

    @classmethod
    def from_dict(cls, data: list[dict]) -> "ContextManager":
        return cls(files=[ContextFile(**d) for d in data])