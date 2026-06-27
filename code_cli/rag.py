"""Project-wide RAG: folder indexing + retrieval.

Three embedding backends are supported:
- LocalEmbedder    — sentence-transformers/all-MiniLM-L6-v2 (default)
- OpenAIEmbedder   — text-embedding-3-small
- OllamaEmbedder   — nomic-embed-text via local Ollama

Indexes are cached in `~/.code_assistant_index/<hash>/` keyed by a fingerprint
of (folder, embedder). Re-indexing skips unchanged files (mtime + size check).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import struct
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

import numpy as np

from context import ContextFile


# ---------- Constants ----------

DEFAULT_IGNORE_DIRS = {
    ".git", "node_modules", "__pycache__", "venv", ".venv", "env", ".env",
    "dist", "build", "target", ".next", ".nuxt", ".cache", ".tox",
    ".idea", ".vscode", "vendor", "Pods", ".gradle", ".terraform",
}
DEFAULT_IGNORE_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".svg", ".ico",
    ".pdf", ".zip", ".tar", ".gz", ".7z", ".rar",
    ".exe", ".dll", ".so", ".dylib", ".bin",
    ".pyc", ".pyo", ".class", ".o", ".obj",
    ".mp4", ".mp3", ".wav", ".mov", ".avi",
    ".lock", ".min.js", ".min.css",
}
MAX_FILE_BYTES = 500_000        # 500 KB
CHUNK_LINES = 60
CHUNK_OVERLAP = 10
EMBED_DIM_DEFAULT = 384         # overridden once we know the embedder
INDEX_ROOT = Path.home() / ".code_assistant_index"


# ---------- Embedders ----------

class Embedder:
    """Common interface: embed a list of strings -> np.ndarray shape (n, dim)."""
    name: str = "base"
    dim: int = EMBED_DIM_DEFAULT

    def embed(self, texts: list[str]) -> np.ndarray:
        raise NotImplementedError


class LocalEmbedder(Embedder):
    """sentence-transformers/all-MiniLM-L6-v2 — runs locally, ~80 MB download."""
    name = "local-miniLM"
    dim = 384

    def __init__(self):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer("all-MiniLM-L6-v2")

    def embed(self, texts: list[str]) -> np.ndarray:
        vecs = self.model.encode(texts, show_progress_bar=False, convert_to_numpy=True)
        return vecs.astype(np.float32)


class OpenAIEmbedder(Embedder):
    """OpenAI text-embedding-3-small (1536-dim). Requires OPENAI_API_KEY."""
    name = "openai-3small"
    dim = 1536

    def __init__(self, api_key: str):
        from openai import OpenAI
        self.client = OpenAI(api_key=api_key)

    def embed(self, texts: list[str]) -> np.ndarray:
        # OpenAI allows up to ~8k inputs per request; we batch in 256s.
        out = []
        for i in range(0, len(texts), 256):
            batch = texts[i:i + 256]
            r = self.client.embeddings.create(model="text-embedding-3-small", input=batch)
            out.extend([d.embedding for d in r.data])
        return np.array(out, dtype=np.float32)


class OllamaEmbedder(Embedder):
    """nomic-embed-text via local Ollama HTTP API. Free, local, ~274 MB model."""
    name = "ollama-nomic"
    dim = 768

    def __init__(self, base_url: str = "http://localhost:11434", model: str = "nomic-embed-text"):
        self.base_url = base_url.rstrip("/")
        self.model = model

    def embed(self, texts: list[str]) -> np.ndarray:
        import requests
        out = []
        for t in texts:
            r = requests.post(
                f"{self.base_url}/api/embeddings",
                json={"model": self.model, "prompt": t},
                timeout=60,
            )
            r.raise_for_status()
            out.append(r.json()["embedding"])
        return np.array(out, dtype=np.float32)


def get_embedder(name: str, *, api_key: str = "", base_url: str = "") -> Embedder:
    name = name.lower()
    if name in ("local", "local-minilm", "sentence-transformers"):
        return LocalEmbedder()
    if name in ("openai",):
        if not api_key:
            raise ValueError("OpenAI embedder needs an OPENAI_API_KEY.")
        return OpenAIEmbedder(api_key=api_key)
    if name in ("ollama",):
        return OllamaEmbedder(base_url=base_url or "http://localhost:11434")
    raise ValueError(f"Unknown embedder: {name}")


# ---------- File walking & chunking ----------

def _parse_gitignore(root: Path) -> list[re.Pattern]:
    """Best-effort: returns regex patterns for lines in .gitignore (top-level only)."""
    gi = root / ".gitignore"
    if not gi.exists():
        return []
    patterns = []
    for line in gi.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        # Translate glob to regex (very rough — covers common cases)
        regex = re.escape(s).replace(r"\*\*", ".*").replace(r"\*", "[^/]*").replace(r"\?", ".")
        if s.endswith("/"):
            regex = regex[:-2] + "(/.*)?"
        patterns.append(re.compile(f"^{regex}$"))
    return patterns


def _should_skip(path: Path, root: Path, ignore_patterns: list[re.Pattern]) -> bool:
    rel = path.relative_to(root)
    parts = rel.parts
    if any(p in DEFAULT_IGNORE_DIRS for p in parts):
        return True
    if path.suffix.lower() in DEFAULT_IGNORE_EXTS:
        return True
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return True
    except OSError:
        return True
    rel_str = str(rel).replace("\\", "/")
    for pat in ignore_patterns:
        if pat.match(rel_str) or pat.match(rel_str + "/"):
            return True
    return False


def iter_files(root: Path) -> Iterable[Path]:
    """Yield text-like files under `root`, skipping junk directories and huge files."""
    ignore_patterns = _parse_gitignore(root)
    for dirpath, dirnames, filenames in os.walk(root):
        # Prune in-place so os.walk skips them
        dirnames[:] = [d for d in dirnames if d not in DEFAULT_IGNORE_DIRS]
        for fn in filenames:
            p = Path(dirpath) / fn
            if not _should_skip(p, root, ignore_patterns):
                yield p


def read_text(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None


def chunk_text(text: str, chunk_lines: int = CHUNK_LINES, overlap: int = CHUNK_OVERLAP) -> list[tuple[int, int, str]]:
    """Return (line_start, line_end, text) chunks. Tries to split on blank lines."""
    lines = text.splitlines()
    if not lines:
        return []
    chunks = []
    start = 0
    while start < len(lines):
        end = min(start + chunk_lines, len(lines))
        # Try to extend `end` to the next blank line within a small window.
        window_end = min(end + 10, len(lines))
        while end < window_end and end < len(lines) and lines[end].strip():
            end += 1
        body = "\n".join(lines[start:end])
        chunks.append((start + 1, end, body))   # 1-indexed lines for human display
        if end >= len(lines):
            break
        start = max(end - overlap, start + 1)
    return chunks


# ---------- Index storage ----------

def _index_dir(folder: str, embedder_name: str) -> Path:
    """One folder per (folder_hash, embedder_name)."""
    folder_hash = hashlib.sha1(str(Path(folder).resolve()).encode()).hexdigest()[:12]
    d = INDEX_ROOT / f"{folder_hash}__{embedder_name}"
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass
class IndexStatus:
    folder: str
    embedder: str
    n_files: int
    n_chunks: int
    dim: int
    built_at: float

    def summary(self) -> str:
        return (f"Indexed {self.n_chunks:,} chunks from {self.n_files:,} files "
                f"(embedder: {self.embedder}, {self.dim}d)")


# ---------- Indexer ----------

class Indexer:
    """Builds and persists an index for one folder + one embedder."""

    def __init__(self, folder: str, embedder: Embedder):
        self.folder = str(Path(folder).resolve())
        self.embedder = embedder
        self.dir = _index_dir(self.folder, embedder.name)
        self.db_path = self.dir / "chunks.sqlite"
        self.vec_path = self.dir / "vectors.npy"
        self.meta_path = self.dir / "meta.json"

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path)
        con.execute("""
            CREATE TABLE IF NOT EXISTS chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT NOT NULL,
                mtime REAL NOT NULL,
                size INTEGER NOT NULL,
                line_start INTEGER NOT NULL,
                line_end INTEGER NOT NULL,
                content TEXT NOT NULL
            )
        """)
        con.execute("CREATE INDEX IF NOT EXISTS idx_chunks_path ON chunks(path)")
        return con

    def _load_meta(self) -> dict:
        if self.meta_path.exists():
            try:
                return json.loads(self.meta_path.read_text())
            except Exception:
                pass
        return {}

    def _save_meta(self, meta: dict) -> None:
        self.meta_path.write_text(json.dumps(meta, indent=2))

    def _fingerprint(self, path: Path) -> tuple[float, int]:
        st = path.stat()
        return (st.st_mtime, st.st_size)

    def status(self) -> Optional[IndexStatus]:
        if not self.meta_path.exists() or not self.vec_path.exists() or not self.db_path.exists():
            return None
        meta = self._load_meta()
        con = self._connect()
        n_chunks = con.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        n_files = con.execute("SELECT COUNT(DISTINCT path) FROM chunks").fetchone()[0]
        con.close()
        return IndexStatus(
            folder=self.folder, embedder=self.embedder.name,
            n_files=n_files, n_chunks=n_chunks,
            dim=self.embedder.dim, built_at=meta.get("built_at", 0),
        )

    def build(self, progress_cb=None) -> IndexStatus:
        """Walk the folder, embed new/changed chunks, persist."""
        root = Path(self.folder)
        if not root.exists():
            raise FileNotFoundError(f"Folder does not exist: {root}")

        con = self._connect()
        # Existing fingerprints (path -> (mtime, size)) so we can skip unchanged chunks.
        existing = {}
        for row in con.execute("SELECT path, mtime, size FROM chunks GROUP BY path"):
            existing[row[0]] = (row[1], row[2])

        files = list(iter_files(root))
        if progress_cb:
            progress_cb(f"Found {len(files):,} text files...", 0.0)

        new_chunks: list[tuple[str, float, int, int, int, str]] = []
        kept_paths: set[str] = set()
        for i, fpath in enumerate(files):
            path_str = str(fpath)
            kept_paths.add(path_str)
            try:
                fp = self._fingerprint(fpath)
            except OSError:
                continue
            if existing.get(path_str) == fp:
                continue
            text = read_text(fpath)
            if text is None:
                continue
            for line_start, line_end, body in chunk_text(text):
                new_chunks.append((path_str, fp[0], fp[1], line_start, line_end, body))
            if progress_cb and i % 25 == 0:
                progress_cb(f"Reading files... {i+1:,}/{len(files):,}", i / max(len(files), 1))

        # Drop chunks for paths that no longer exist
        stale = [p for p in existing if p not in kept_paths]
        if stale:
            qmarks = ",".join("?" for _ in stale)
            con.execute(f"DELETE FROM chunks WHERE path IN ({qmarks})", stale)

        # Delete old chunks for paths that have changed (they'll be re-added)
        changed = {c[0] for c in new_chunks}
        if changed:
            qmarks = ",".join("?" for _ in changed)
            con.execute(f"DELETE FROM chunks WHERE path IN ({qmarks})", list(changed))

        # Insert new chunks first (so IDs exist), then embed.
        if new_chunks:
            con.executemany(
                "INSERT INTO chunks (path, mtime, size, line_start, line_end, content) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                new_chunks,
            )
            con.commit()

        # Pull all chunk contents + ids for embedding. For huge repos this could
        # be slow; we chunk the embedding pass too.
        all_rows = con.execute("SELECT id, content FROM chunks ORDER BY id").fetchall()
        if progress_cb:
            progress_cb(f"Embedding {len(all_rows):,} chunks...", 0.9)

        if all_rows:
            ids = [r[0] for r in all_rows]
            texts = [r[1] for r in all_rows]
            vecs = self.embedder.embed(texts)
            # Normalize for cosine similarity
            norms = np.linalg.norm(vecs, axis=1, keepdims=True)
            norms[norms == 0] = 1.0
            vecs = vecs / norms
            np.save(self.vec_path, vecs.astype(np.float32))
            # Save id alignment
            (self.dir / "ids.json").write_text(json.dumps(ids))
        else:
            # Empty index
            np.save(self.vec_path, np.zeros((0, self.embedder.dim), dtype=np.float32))
            (self.dir / "ids.json").write_text(json.dumps([]))

        self._save_meta({
            "folder": self.folder,
            "embedder": self.embedder.name,
            "dim": self.embedder.dim,
            "built_at": time.time(),
        })
        con.close()
        if progress_cb:
            progress_cb("Indexing complete.", 1.0)
        return self.status()


# ---------- Retriever ----------

class Retriever:
    """Loads the persisted index and answers queries."""

    def __init__(self, index_dir: Path, embedder: Embedder):
        self.dir = index_dir
        self.embedder = embedder
        self.db_path = index_dir / "chunks.sqlite"
        self.vec_path = index_dir / "vectors.npy"
        self.ids_path = index_dir / "ids.json"
        self.meta_path = index_dir / "meta.json"

        if not all(p.exists() for p in (self.db_path, self.vec_path, self.ids_path, self.meta_path)):
            raise FileNotFoundError(f"No index found at {index_dir}")
        meta = json.loads(self.meta_path.read_text())
        if meta.get("embedder") != embedder.name:
            raise ValueError(
                f"Index was built with '{meta.get('embedder')}' but embedder is "
                f"'{embedder.name}'. Re-index the folder."
            )

        self.vecs = np.load(self.vec_path)
        self.ids = json.loads(self.ids_path.read_text())
        self.con = sqlite3.connect(self.db_path)
        self.con.row_factory = sqlite3.Row
        self.dim = self.vecs.shape[1] if self.vecs.size else embedder.dim

    def retrieve(self, query: str, k: int = 5) -> list[ContextFile]:
        if not self.ids:
            return []
        q = self.embedder.embed([query])[0]
        n = np.linalg.norm(q)
        if n > 0:
            q = q / n
        scores = self.vecs @ q
        # Top-k indices
        k = min(k, len(scores))
        if k == 0:
            return []
        top = np.argpartition(-scores, k - 1)[:k]
        top = top[np.argsort(-scores[top])]
        results = []
        for idx in top:
            row = self.con.execute(
                "SELECT path, line_start, line_end, content FROM chunks WHERE id = ?",
                (self.ids[int(idx)],),
            ).fetchone()
            if not row:
                continue
            score = float(scores[idx])
            rel = Path(row["path"]).name
            note = f"similarity {score:.2f}"
            results.append(ContextFile(
                name=f"{rel}:L{row['line_start']}-{row['line_end']}",
                content=row["content"],
                source="rag",
                note=note,
                line_start=row["line_start"],
                line_end=row["line_end"],
            ))
        return results

    def close(self):
        try:
            self.con.close()
        except Exception:
            pass


# ---------- Convenience top-level wrapper ----------

class RagIndex:
    """High-level facade used by the UI.

    Holds a folder path + an embedder name; lazily loads the retriever once an
    index exists. Re-indexing is done via `rebuild()`.
    """

    def __init__(self):
        self.folder: Optional[str] = None
        self.embedder_name: Optional[str] = None
        self.embedder: Optional[Embedder] = None
        self._retriever: Optional[Retriever] = None
        self._indexer: Optional[Indexer] = None
        self.last_status: Optional[IndexStatus] = None
        self.last_error: str = ""

    def configure(self, folder: str, embedder_name: str, *,
                  openai_api_key: str = "", ollama_base_url: str = "") -> None:
        """Set or change the target folder/embedder. Lazy-loads the embedder."""
        same = (self.folder == folder and self.embedder_name == embedder_name)
        self.folder = folder
        self.embedder_name = embedder_name
        if not same or self.embedder is None:
            self.embedder = get_embedder(
                embedder_name, api_key=openai_api_key, base_url=ollama_base_url,
            )
            self._retriever = None
            self._indexer = None

    def _indexer_or_create(self) -> Indexer:
        if self._indexer is None:
            self._indexer = Indexer(self.folder, self.embedder)
        return self._indexer

    def status(self) -> Optional[IndexStatus]:
        if not self.folder or not self.embedder:
            return None
        try:
            return self._indexer_or_create().status()
        except Exception as e:
            self.last_error = str(e)
            return None

    def rebuild(self, progress_cb=None) -> Optional[IndexStatus]:
        self.last_error = ""
        try:
            self._indexer = Indexer(self.folder, self.embedder)   # fresh indexer
            self.last_status = self._indexer.build(progress_cb=progress_cb)
            self._retriever = None
            return self.last_status
        except Exception as e:
            self.last_error = str(e)
            return None

    def clear(self) -> None:
        if not self.folder or not self.embedder_name:
            return
        d = _index_dir(self.folder, self.embedder_name)
        for p in d.iterdir():
            try:
                p.unlink()
            except OSError:
                pass
        try:
            d.rmdir()
        except OSError:
            pass
        self._retriever = None
        self._indexer = None
        self.last_status = None

    def retrieve(self, query: str, k: int = 5) -> list[ContextFile]:
        if not self.folder or not self.embedder:
            return []
        if self._retriever is None:
            try:
                d = _index_dir(self.folder, self.embedder.name)
                self._retriever = Retriever(d, self.embedder)
            except (FileNotFoundError, ValueError) as e:
                self.last_error = str(e)
                return []
        try:
            return self._retriever.retrieve(query, k=k)
        except Exception as e:
            self.last_error = str(e)
            return []