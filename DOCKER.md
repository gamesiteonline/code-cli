# Code Assistant CLI — Docker

```
  +-------------------------------------------------------+
  |                                                       |
  |              *     .  *          *                    |
  |         .        *        .        .                  |
  |     ___________________________      *   .            |
  |    |                           |                      |
  |    |       faliz (CLI)         |   <- this image      |
  |    |___________________________|                      |
  |        |                       |                      |
  |        v                       v                      |
  |   Anthropic / OpenAI        Ollama sidecar            |
  |     (HTTPS API)            (local HTTP API)           |
  |                                                       |
  +-------------------------------------------------------+
```

The Code Assistant CLI ships as a multi-stage Docker image. The image is
small (~250 MB for the default `anthropic-ui` variant), runs as a
non-root user, and can carry an optional Ollama sidecar for fully-local
usage without any API key.

---

## TL;DR

```bash
# 1. Configure
cp .env.example .env
$EDITOR .env             # set PROVIDER and your API key

# 2. Build
docker compose build

# 3. Run
docker compose run --rm faliz
```

That's the whole setup. The current directory is mounted into the
container as `/work`, so any code you want the assistant to look at is
already in scope.

---

## Variants

The image is parameterised by a single build arg, `EXTRAS`, that maps
directly to the optional dependency groups in `pyproject.toml`.

| Variant            | EXTRAS               | Approx. size | What you get                            |
|--------------------|----------------------|--------------|-----------------------------------------|
| Default            | `anthropic-ui`       | ~250 MB      | Claude + rich TUI + tab completion      |
| OpenAI             | `openai-ui`          | ~250 MB      | GPT-5 family + rich TUI                 |
| Ollama             | `ollama-ui`          | ~180 MB      | Local models via Ollama HTTP            |
| Full               | `full`               | ~1.5 GB      | Everything + sentence-transformers RAG  |
| RAG-only           | `local-rag,ui`       | ~1.4 GB      | Heavy on local embeddings               |

Build a different variant:

```bash
docker compose build --build-arg EXTRAS=full
docker compose build --build-arg EXTRAS=openai-ui
docker compose build --build-arg EXTRAS=local-rag,ui
```

The wheel itself only pulls in `requests` and `numpy`; everything else
is layered on top via the build arg so you never install what you
don't use.

---

## Providers

### Anthropic (Claude)

```bash
# .env
PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...

docker compose run --rm faliz
```

Inside the REPL:

```
/model claude-sonnet-4-6
What's the difference between `asyncio.gather` and `asyncio.TaskGroup`?
```

### OpenAI (GPT-5)

```bash
# .env
PROVIDER=openai
OPENAI_API_KEY=sk-...

docker compose run --rm faliz
```

Models are passed straight through — use whatever your OpenAI account
has access to (e.g. `gpt-5`, `gpt-5-mini`, `gpt-5-nano`).

### Ollama (local, no API key)

You have two options:

**A. Bundled Ollama sidecar** (recommended, cross-platform):

```bash
docker compose --profile local up -d ollama
# Wait ~30s for the model to be pulled the first time:
docker compose exec ollama ollama pull qwen2.5-coder:7b

# Then point faliz at it:
docker compose run --rm \
    -e OLLAMA_HOST=http://ollama:11434 \
    -e OLLAMA_MODEL=qwen2.5-coder:7b \
    faliz
```

To make it permanent, set the values in `.env`:

```
OLLAMA_HOST=http://ollama:11434
OLLAMA_MODEL=qwen2.5-coder:7b
```

**B. Host-side Ollama** (Linux + Docker only):

If you already have Ollama running on your host, point the container
at it via Docker's special host name:

```bash
docker compose run --rm \
    -e OLLAMA_HOST=http://host.docker.internal:11434 \
    code-cli
```

> On Linux without Docker Desktop, `host.docker.internal` is not
> available — pass `--add-host=host.docker.internal:host-gateway`
> or use the bundled sidecar instead.

---

## One-shot commands

The CLI also accepts a single prompt and exits, which is convenient
from scripts and CI:

```bash
# Attach files and ask once
docker compose run --rm faliz --attach main.py --prompt "What does main.py import?"

# Index a folder, exit
docker compose run --rm faliz --index /work
```

Pipe a file via stdin:

```bash
cat big_script.py | docker compose run --rm faliz --provider ollama --prompt "Explain:"
```

---

## RAG (project-wide search)

The CLI indexes a folder into `~/.code_assistant_index/` — inside the
container that's a named volume, so the index survives container
restarts.

```bash
docker compose run --rm faliz
```

```
/rag folder /work
/rag embedder local-miniLM
/rag index             # ~30s for a small repo, minutes for large ones
/rag on                # auto-attach top-k chunks to each question
```

To wipe the index:

```bash
docker compose run --rm faliz --rag-clear
```

Or from the host:

```bash
docker volume rm code-cli_code-rag
```

---

## Persistent state

Three pieces of state survive container rebuilds via Docker volumes:

| Volume                  | Contents                             |
|-------------------------|--------------------------------------|
| `code-cli_code-rag`     | `~/.code_assistant_index/`           |
| `code-cli_code-history` | `~/.code_cli_history/` (prompt log)  |
| `code-cli_ollama-data`  | Ollama models (sidecar profile only) |

Back them up by running a `tar` over the volume mount point, or just
inspect them with:

```bash
docker volume inspect code-cli_code-rag
```

---

## Common recipes

### Run against the current repo without rebuilding

```bash
cd /path/to/your/project
docker run --rm -it \
    -v "$PWD":/work \
    -v code-cli-rag:/home/code/.code_assistant_index \
    -e ANTHROPIC_API_KEY \
    faliz:local
```

### Use it inside CI (no TTY)

```bash
docker compose run -T faliz --prompt "Summarise this diff" < diff.patch
```

### Drop into a debug shell

```bash
docker compose run --rm --entrypoint bash faliz
```

### Resource limits

```yaml
# docker-compose.override.yml
services:
  faliz:
    deploy:
      resources:
        limits:
          cpus: "2.0"
          memory: 4G
```

### Behind a corporate proxy

```yaml
services:
  faliz:
    environment:
      HTTP_PROXY: http://proxy.example.com:8080
      HTTPS_PROXY: http://proxy.example.com:8080
      NO_PROXY: localhost,127.0.0.1,ollama
```

---

## Troubleshooting

| Symptom                                         | Cause                                                | Fix                                                                                  |
|-------------------------------------------------|------------------------------------------------------|--------------------------------------------------------------------------------------|
| `exec format error`                             | Built for the wrong architecture                     | Re-build on the host: `docker compose build --pull`                                  |
| `ModuleNotFoundError: No module named 'anthropic'` | Built with `EXTRAS=ollama-ui` etc.                   | `docker compose build --build-arg EXTRAS=anthropic-ui`                               |
| `OSError: [Errno 36] File name too long`        | Filename exceeds 143 chars inside container          | Shorten paths in `/work`; use a bind mount closer to the filesystem root             |
| `rich` output looks broken                      | `TERM` not passed                                   | `TERM=xterm-256color docker compose run --rm faliz` or set in `.env`              |
| Ollama sidecar: `connection refused`            | Service not yet ready on first run                   | Wait ~30s and retry; the sidecar has a healthcheck                                   |
| RAG embedder: `CUDA not available`              | Trying to use GPU inside a container                 | Stick to `local-miniLM` (CPU) or skip local-rag and use `openai-3small`/`ollama-nomic` |
| `permission denied: /home/code/...`             | Files copied in as root                              | `chown -R 1000:1000 .` on the host, or run with `user: "0:0"` (not recommended)       |
| Container exits immediately, no banner          | `--prompt` with no input                            | Either provide stdin (`< file.py`) or run without `--prompt` to enter the REPL       |
| `provider anthropic not available`              | `ANTHROPIC_API_KEY` empty + wrong PROVIDER           | Set the matching env var for the provider you picked                                 |

---

## Building from scratch (CI/CD)

The image builds in two stages:

1. **builder** — Python 3.12-slim with `build` + `wheel`, compiles the
   wheel from `pyproject.toml`.
2. **runtime** — Python 3.12-slim, installs the wheel, layers provider
   SDKs based on `EXTRAS`, creates a non-root user.

Most users will not need to customise this; if you do, the entry
points are:

- `pyproject.toml` — optional dependency groups
- `Dockerfile` — the `ARG EXTRAS` line in the runtime stage
- `docker-compose.yml` — `services.faliz.build.args`

Example GitHub Actions step:

```yaml
- name: Build image
  run: docker build --build-arg EXTRAS=full -t faliz:ci .

- name: Smoke test
  run: docker run --rm faliz:ci --help
```

---

## Security notes

- The image runs as UID 1000 by default — bind-mounted files retain
  normal host ownership.
- API keys live in `.env`, which is `.gitignore`-d by the project's
  `.gitignore`. Never commit it.
- The optional Ollama sidecar binds to `127.0.0.1:11434` only by
  default. If you change it to `0.0.0.0`, anyone on your LAN can hit
  the API unauthenticated.
- Agent-mode `run_shell` and `write_file` tools are off by default.
  Inside the container, `/work` is still the host's working directory,
  so enabling those is equivalent to giving the LLM shell on your
  machine. Toggle them only in disposable environments.

---

## See also

- `INSTALL.md` — non-Docker installation (Termux, Windows, Linux)
- `MANPAGE.md` — every CLI flag and slash command
- `README.md` — top-level overview and quick start