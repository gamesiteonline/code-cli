# faliz(1) - Vivid terminal interface for Code Assistant

## NAME

**faliz** — vivid terminal REPL for asking questions about code with LLMs

## SYNOPSIS

**faliz** [**--provider** *NAME*] [**--model** *ID*] [**--attach** *PATH*]
[**--prompt** *TEXT*] [**--agent**] [**--shell**] [**--writes**]
[**--root** *DIR*] [**--rag-folder** *DIR*] [**--ollama-url** *URL*]
[**--key** *KEY*] [**--temp** *F*] [**--no-banner**]

**faliz /help**

## DESCRIPTION

**faliz** is a vivid terminal interface for the Code Assistant engine.
It exposes the same providers, multi-file context, project-wide RAG,
and agent tools as the Streamlit app, controlled through slash commands
and CLI flags. The default look is **classic Codex**: cyan/yellow tool
calls, green confirmations, magenta highlights, box-drawing borders.
Set **NO_FALIZ_UNICODE=1** for ASCII-only output on legacy consoles.

The engine supports three LLM providers out of the box:

* **Anthropic** — Claude Haiku 4.5, Sonnet 4.6, Opus 4.8
* **OpenAI** — GPT-5, GPT-5 mini, GPT-4.1, o4-mini
* **Ollama** — any locally-pulled model (qwen2.5-coder:7b recommended)

A persistent RAG index lives in `~/.code_assistant_index/`. Re-indexing
skips files that haven't changed (mtime + size check).

When launched without **--prompt**, faliz enters a REPL. With **--prompt**,
it runs once and exits.

> **Legacy invocation:** `python app.py` and `python -m code_cli` keep
> working — the legacy top-level shim and the Python package name were
> left unchanged for backwards compatibility.

## OPTIONS

### Provider selection

**--provider** *NAME*
  One of `anthropic`, `openai`, `ollama`. Default: `anthropic`.

**--model** *ID*
  Model ID for the chosen provider. Default per provider:
    anthropic -> claude-sonnet-4-6
    openai    -> gpt-5-mini
    ollama    -> qwen2.5-coder:7b

**--ollama-url** *URL*
  Ollama server URL. Default: `http://localhost:11434`.

**--key** *KEY*
  API key for the selected provider. Equivalent to setting the matching
  `*_API_KEY` environment variable.

### File handling

**--attach** *PATH*
  Attach a file as initial context. May be repeated:
    `python app.py --attach a.py --attach b.py`

**--prompt** *TEXT*
  Run a single prompt and exit. Reads stdin if no text given.

### Agent mode

**--agent**
  Enable agent mode at startup (model can call tools).

**--shell**
  Allow shell command tools. Implies **--agent**.

**--writes**
  Allow file-write tools. Implies **--agent**.

**--root** *DIR*
  Working directory for file tools. All paths resolve inside this root.
  Default: current directory.

### RAG

**--rag-folder** *DIR*
  Project folder to index for retrieval-augmented generation.

**--rag-embedder** *ID*
  Embedder backend: `local-miniLM`, `openai-3small`, `ollama-nomic`.
  Default: `local-miniLM`.

**--rag-k** *N*
  Top-k chunks to attach when auto-searching. Default: 5.

### Misc

**--temp** *F*
  Sampling temperature (0.0–1.0). Default: 0.2.

**--no-banner**
  Skip the animated startup banner.

**--help**
  Show this help message and exit.

## ENVIRONMENT

**ANTHROPIC_API_KEY**
  API key for Anthropic Claude. Required when provider is `anthropic`,
  unless **--key** is given or the key is typed at startup.

**OPENAI_API_KEY**
  API key for OpenAI. Required when provider is `openai`.

**NO_COLOR**
  If set, disables ANSI color output.

**TERMUX_VERSION**
  Detected by setup.sh to apply Termux-specific install steps.

## SLASH COMMANDS

Once inside the REPL, the following slash commands are available:

### Provider & model

  **/help**
      Show the in-REPL command reference.

  **/provider** *NAME*
      Switch providers (`anthropic` | `openai` | `ollama`).

  **/model** *ID*
      Set the active model.

  **/ollama-url** *URL*
      Set the Ollama server URL.

  **/key** *KEY*
      Set the API key for the current provider (in-memory).

  **/temp** *F*
      Set temperature (0.0–1.0).

### Files

  **/attach** *PATH* [*PATH2* ...]
      Attach one or more files. Absolute paths, or relative to cwd.

  **/paste**
      Paste multi-line code. Finish with a blank line.

  **/paste-as** *NAME*
      Same as /paste but with a custom filename.

  **/files**
      List currently attached files.

  **/detach** *SUBSTRING*
      Remove attached files whose name contains *SUBSTRING*.

  **/clear-files**
      Remove all attached files.

### Agent mode

  **/agent** **on** *|* **off**
      Toggle agent mode (master switch).

  **/shell** **on** *|* **off**
      Allow shell-command tools.

  **/writes** **on** *|* **off**
      Allow file-write tools.

  **/root** *PATH*
      Set the working directory for file tools.

### Project RAG

  **/rag** **folder** *PATH*
      Set the project folder to index.

  **/rag** **embedder** *ID*
      Set embedder (`local-miniLM` | `openai-3small` | `ollama-nomic`).

  **/rag** **index**
      Build or rebuild the index. Skips unchanged files.

  **/rag** **clear**
      Delete the index for the current folder + embedder.

  **/rag** **on** *|* **off**
      Toggle auto-search before each answer.

  **/rag** **k** *N*
      Set the top-k chunks attached per query.

### Conversation

  **/history**
      Show message count.

  **/clear**
      Clear chat history. Keeps attached files.

  **/exit**
      Quit the REPL. Aliases: `/quit`, `:q`.

## AGENT TOOLS

When agent mode is enabled, the model can call the following tools. Read-only
tools are always available; mutating tools are gated by the **/shell** and
**/writes** flags.

  **read_file** *PATH* [*MAX_LINES*]
      Read a file. Paths resolve inside the working directory; `..` traversal
      is rejected. Reads capped at 1 MB.

  **list_dir** *PATH* [*MAX_ENTRIES*]
      List a directory. Skips `.git`, `node_modules`, `__pycache__`, etc.

  **search_files** *PATTERN* [*PATH*] [*GLOB*] [*MAX_RESULTS*]
      Grep-style search. Returns matching lines with paths + line numbers.

  **run_shell** *COMMAND* [*TIMEOUT*]
      Execute a shell command. 30-second default timeout. Capped at 50 KB
      output per call. Requires **/shell on**.

  **write_file** *PATH* *CONTENT*
      Create or overwrite a file. Requires **/writes on**.

  **apply_diff** *PATH* *DIFF*
      Apply a unified diff to an existing file. Requires **/writes on**.

Tool output is truncated to keep prompts manageable. Tool calls appear in
the terminal as colored panels (with `rich` installed) or plain blocks.

## FILES

**~/.code_assistant_index/&lt;hash&gt;__&lt;embedder&gt;/**
  Cached RAG index. One directory per (folder, embedder) pair.
  Files inside:
    - chunks.sqlite    chunk text + metadata
    - vectors.npy      float32 embeddings, normalized for cosine
    - ids.json         row-id alignment
    - meta.json        embedder name, build timestamp, folder path

**~/.code_cli_config**       (Linux/Termux)
  Shell-sourced config written by setup.sh. Sets the API key env var.

**~/.code_cli_config.bat**   (Windows)
  Batch-loaded config written by setup.bat.

## EXIT STATUS

  0   normal exit (including /exit)
  1   runtime error (provider init failure, missing API key, etc.)
  130 interrupted by SIGINT (Ctrl-C)

## EXAMPLES

Ask about a single file:

    $ faliz --attach utils.py --prompt "What does this module export?"

Pipe a file into the CLI:

    $ faliz --provider ollama --prompt "Explain this:" < server.go

Use a local Ollama model with no key:

    $ faliz --provider ollama --model qwen2.5-coder:7b

Agent mode that can edit files:

    $ faliz --agent --writes --root ~/projects/myapp

Index a project for RAG (from inside the REPL):

    /rag folder ~/projects/myapp
    /rag embedder local-miniLM
    /rag index
    /rag on

Ask a question that pulls relevant chunks automatically:

    Where is the database connection pool created?

One-shot smoke test:

    $ echo 'def add(a, b): return a - b' > /tmp/bug.py
    $ faliz --attach /tmp/bug.py --prompt "Find the bug."

## SIGNALS

Ctrl-C during streaming stops the current model call but keeps the
conversation. Ctrl-D (or Ctrl-Z then Enter on Windows) on an empty line
exits cleanly.

## DIAGNOSTICS

If the CLI fails to start, the most common causes are:

  * No API key set. Either pass **--key** or export `*_API_KEY`.
  * Ollama not running. Run `ollama serve` and retry.
  * Python 3.10+ not on PATH. Reinstall Python and tick "Add to PATH".
  * Module not found errors. Activate the venv: `source venv/bin/activate`
    (Linux/Termux) or `venv\Scripts\activate` (Windows).

Set the **NO_COLOR** environment variable to disable ANSI colors if your
terminal renders them incorrectly.

## SEE ALSO

**INSTALL.md** — installation guide with ASCII art
**README.md**   — overview + workflow examples
**DOCKER.md**   — container usage, Ollama sidecar, troubleshooting
**setup.sh**    — Linux/Termux installer
**setup.bat**   — Windows installer

Streamlit variant: **../code-assistant/app.py**

## DOCKER

A multi-stage Dockerfile ships with the project. The image is small,
runs as a non-root user, and can carry an optional Ollama sidecar:

    docker compose build
    docker compose run --rm faliz

Or with the bundled local-model sidecar:

    docker compose --profile local up -d ollama
    docker compose exec ollama ollama pull qwen2.5-coder:7b
    docker compose run --rm faliz

The full Docker guide — variants, env vars, volumes, troubleshooting —
is in **DOCKER.md**.

## BUGS

Report issues at the project repository. Known limitations:

  * Ollama tool-call support is uneven across models; agent mode may not
    work well with smaller local models.
  * `apply_diff` is a minimal unified-diff parser; complex diffs may not
    apply cleanly.
  * RAG retrieval ignores the active model's context-window budget; if
    you hit token limits, lower **/rag k**.

## AUTHORS

Built for you. Modify freely. No warranty.

## VERSION

2.0