#!/usr/bin/env bash
# ============================================================================
#  Code Assistant CLI - one-shot installer for Linux + Termux
# ============================================================================
#
#  What it does:
#    1. Detects distro (Debian/Ubuntu/Fedora/Arch/Termux)
#    2. Installs Python 3.10+ and pip if missing
#    3. Installs system deps (git, build tools)
#    4. Installs Python requirements from requirements.txt
#    5. Asks for an API key (or sets up Ollama)
#    6. Verifies the install with a smoke test
#
#  Usage:
#    chmod +x setup.sh
#    ./setup.sh                 # full interactive install
#    ./setup.sh --no-prompt     # use defaults, skip key setup
#    ./setup.sh --ollama        # force Ollama setup, skip key
#    ./setup.sh --uninstall     # remove cached files + venv
#
# ============================================================================

set -e

# ---------- ANSI helpers ----------

if [ -t 1 ]; then
    BOLD='\033[1m'
    DIM='\033[2m'
    GREEN='\033[32m'
    YELLOW='\033[33m'
    RED='\033[31m'
    CYAN='\033[36m'
    NC='\033[0m'
else
    BOLD=''; DIM=''; GREEN=''; YELLOW=''; RED=''; CYAN=''; NC=''
fi

say()    { printf "${CYAN}==>${NC} ${BOLD}%s${NC}\n" "$*"; }
ok()     { printf "${GREEN}  ok${NC}  %s\n" "$*"; }
warn()   { printf "${YELLOW}  !!${NC}  %s\n" "$*"; }
fail()   { printf "${RED}  xx${NC}  %s\n" "$*" >&2; exit 1; }
hr()     { printf "${DIM}%s${NC}\n" "------------------------------------------------------------"; }
banner() { printf "${CYAN}${BOLD}%s${NC}\n" "$*"; }


# ---------- Banner ----------

cat <<'EOF'

        +---------------------------------------+
        |                                       |
        |    Code Assistant CLI  -  Installer   |
        |    Linux  /  Termux  /  WSL           |
        |                                       |
        +---------------------------------------+

EOF


# ---------- Argument parsing ----------

NO_PROMPT=0
FORCE_OLLAMA=0
DO_UNINSTALL=0
while [ $# -gt 0 ]; do
    case "$1" in
        --no-prompt)   NO_PROMPT=1 ;;
        --ollama)      FORCE_OLLAMA=1 ;;
        --uninstall)   DO_UNINSTALL=1 ;;
        --help|-h)
            sed -n '2,20p' "$0"
            exit 0
            ;;
        *) fail "Unknown argument: $1. Run with --help for usage." ;;
    esac
    shift
done


# ---------- Uninstall path ----------

if [ "$DO_UNINSTALL" = "1" ]; then
    say "Uninstalling..."
    cd "$(dirname "$0")"
    if [ -d "venv" ]; then
        rm -rf venv
        ok "Removed virtual env (./venv)"
    fi
    rm -rf ~/.code_assistant_index
    ok "Removed RAG cache (~/.code_assistant_index)"
    rm -f ~/.code_cli_config
    ok "Removed saved config (~/.code_cli_config)"
    echo
    ok "Done. Just delete this folder to finish:  rm -rf $(pwd)"
    exit 0
fi


# ---------- Detect environment ----------

hr
say "Detecting environment..."

if [ -n "$TERMUX_VERSION" ] || [ -d "/data/data/com.termux" ]; then
    PLATFORM="termux"
    ok "Platform: Termux (Android)"
elif [ -f /etc/os-release ]; then
    . /etc/os-release
    case "$ID" in
        ubuntu|debian|pop|linuxmint|elementary|kali|raspbian)
            PLATFORM="debian"; DISTRO="$ID $VERSION_ID" ;;
        fedora|rhel|centos|rocky|almalinux)
            PLATFORM="fedora"; DISTRO="$ID $VERSION_ID" ;;
        arch|manjaro|endeavouros)
            PLATFORM="arch"; DISTRO="$ID" ;;
        *)
            PLATFORM="unknown"; DISTRO="$ID $VERSION_ID" ;;
    esac
    ok "Platform: $DISTRO"
elif command -v uname >/dev/null 2>&1; then
    PLATFORM="unknown"
    ok "Platform: $(uname -srm)"
else
    PLATFORM="unknown"
    ok "Platform: unknown"
fi

# ---------- Python detection ----------

PYTHON=""
for cand in python3.12 python3.11 python3.10 python3 python; do
    if command -v "$cand" >/dev/null 2>&1; then
        PYTHON="$cand"
        break
    fi
done

if [ -z "$PYTHON" ]; then
    fail "No Python 3 found. Install it and re-run."
fi

PY_VERSION=$($PYTHON --version 2>&1 | awk '{print $2}')
ok "Python: $PY_VERSION  ($PYTHON)"

# Check version >= 3.10
PY_MAJOR=$(echo "$PY_VERSION" | cut -d. -f1)
PY_MINOR=$(echo "$PY_VERSION" | cut -d. -f2)
if [ "$PY_MAJOR" -lt 3 ] || { [ "$PY_MAJOR" -eq 3 ] && [ "$PY_MINOR" -lt 10 ]; }; then
    fail "Python 3.10+ required. You have $PY_VERSION."
fi


# ---------- System deps ----------

hr
say "Installing system dependencies..."

case "$PLATFORM" in
    termux)
        pkg update -y >/dev/null 2>&1 || true
        pkg install -y python git libjpeg-turbo openssl >/dev/null 2>&1
        ok "Termux packages installed"
        ;;
    debian)
        if command -v sudo >/dev/null 2>&1; then SUDO=sudo; else SUDO=""; fi
        $SUDO apt-get update -y >/dev/null 2>&1 || true
        $SUDO apt-get install -y git python3 python3-pip python3-venv build-essential >/dev/null 2>&1
        ok "Debian/Ubuntu packages installed"
        ;;
    fedora)
        if command -v sudo >/dev/null 2>&1; then SUDO=sudo; else SUDO=""; fi
        $SUDO dnf install -y git python3 python3-pip gcc make >/dev/null 2>&1
        ok "Fedora packages installed"
        ;;
    arch)
        if command -v sudo >/dev/null 2>&1; then SUDO=sudo; else SUDO=""; fi
        $SUDO pacman -Sy --noconfirm git python python-pip base-devel >/dev/null 2>&1
        ok "Arch packages installed"
        ;;
    *)
        warn "Unknown platform. Skipping system deps; assuming Python 3.10+ is installed."
        ;;
esac


# ---------- Virtual environment ----------

hr
say "Setting up virtual environment..."

cd "$(dirname "$0")"
if [ ! -d "venv" ]; then
    $PYTHON -m venv venv
    ok "Created ./venv"
else
    ok "Reusing existing ./venv"
fi

# shellcheck disable=SC1091
source venv/bin/activate
PYTHON="python"   # use the venv's python from here on
ok "Activated venv: $(which $PYTHON)"


# ---------- Python requirements ----------

hr
say "Installing Python requirements..."

# Upgrade pip quietly
$PYTHON -m pip install --quiet --upgrade pip wheel setuptools 2>&1 | grep -v '^$' || true

# Install requirements.txt
if [ -f requirements.txt ]; then
    $PYTHON -m pip install --quiet -r requirements.txt
    ok "Installed from requirements.txt"
else
    warn "No requirements.txt found; installing core deps only."
    $PYTHON -m pip install --quiet streamlit anthropic openai requests numpy rich 2>/dev/null || true
fi


# ---------- API key / Ollama ----------

hr
say "Configuring API access..."

CONFIG_FILE="$HOME/.code_cli_config"
USE_OLLAMA=0
API_KEY=""

if [ "$FORCE_OLLAMA" = "1" ]; then
    USE_OLLAMA=1
elif [ "$NO_PROMPT" = "0" ]; then
    echo
    printf "${BOLD}Choose a provider:${NC}\n"
    echo "  1) Anthropic (Claude)"
    echo "  2) OpenAI (GPT-5)"
    echo "  3) Ollama (local, no key needed)"
    echo
    read -rp "Pick [1/2/3, default 1]: " -n 1 choice
    echo
    case "$choice" in
        2) PROVIDER="openai" ;;
        3) PROVIDER="ollama"; USE_OLLAMA=1 ;;
        *) PROVIDER="anthropic" ;;
    esac

    if [ "$USE_OLLAMA" = "0" ]; then
        ENV_VAR="$(echo $PROVIDER | tr a-z A-Z)_API_KEY"
        echo
        printf "Enter your ${BOLD}${PROVIDER}${NC} API key (input hidden): "
        read -rs API_KEY
        echo
        if [ -z "$API_KEY" ]; then
            warn "No key entered. You can set $ENV_VAR later."
        else
            # Persist for future shells
            if [ -f "$HOME/.bashrc" ] && [ "$PLATFORM" != "termux" ]; then
                if ! grep -q "code_cli_config" "$HOME/.bashrc" 2>/dev/null; then
                    {
                        echo ""
                        echo "# Code Assistant CLI"
                        echo "[ -f \"$CONFIG_FILE\" ] && . \"$CONFIG_FILE\""
                    } >> "$HOME/.bashrc"
                    ok "Wired up shell autoload in ~/.bashrc"
                fi
            elif [ "$PLATFORM" = "termux" ] && [ -f "$HOME/.bashrc" ]; then
                if ! grep -q "code_cli_config" "$HOME/.bashrc" 2>/dev/null; then
                    echo "[ -f \"$CONFIG_FILE\" ] && . \"$CONFIG_FILE\"" >> "$HOME/.bashrc"
                    ok "Wired up shell autoload in Termux ~/.bashrc"
                fi
            fi
            cat > "$CONFIG_FILE" <<EOF
# Code Assistant CLI - generated by setup.sh
export ${ENV_VAR}="$API_KEY"
EOF
            chmod 600 "$CONFIG_FILE"
            ok "Saved key to $CONFIG_FILE (mode 600)"
            # Also export for the rest of this script
            export "$ENV_VAR"="$API_KEY"
        fi
    else
        ok "Will use Ollama. Install with: curl -fsSL https://ollama.com/install.sh | sh"
    fi
fi

# ---------- Optional Ollama install ----------

if [ "$USE_OLLAMA" = "1" ]; then
    if command -v ollama >/dev/null 2>&1; then
        ok "Ollama already installed: $(ollama --version 2>&1)"
    elif [ "$PLATFORM" != "termux" ]; then
        say "Installing Ollama..."
        if curl -fsSL https://ollama.com/install.sh -o /tmp/ollama_install.sh 2>/dev/null; then
            if [ "$PLATFORM" != "unknown" ] && command -v sudo >/dev/null 2>&1; then
                sh /tmp/ollama_install.sh && ok "Ollama installed" || warn "Ollama install failed; you can install manually later"
            else
                warn "Skipping Ollama install (no sudo / unknown platform). Install manually: https://ollama.com"
            fi
        else
            warn "Could not download Ollama installer. Install manually: https://ollama.com"
        fi
    else
        warn "Ollama isn't easily installable in Termux. Use proot-distro to run Linux+Ollama (see INSTALL.md)."
    fi

    # Suggest pulling a model
    if command -v ollama >/dev/null 2>&1; then
        echo
        read -rp "Pull qwen2.5-coder:7b now? (~4.7 GB) [Y/n] " -n 1 -r
        echo
        if [[ ! $REPLY =~ ^[Nn]$ ]]; then
            ollama pull qwen2.5-coder:7b && ok "Model pulled" || warn "Pull failed; you can retry later"
        fi
    fi
fi


# ---------- Smoke test ----------

hr
say "Running smoke test..."

if $PYTHON -c "import sys; sys.path.insert(0, '.'); import context, agent; print('imports ok')" 2>/dev/null; then
    ok "Modules import cleanly"
else
    warn "Module import failed - some functionality may not work"
fi

# Verify argparse / CLI help works
if $PYTHON -m code_cli --help >/dev/null 2>&1; then
    ok "CLI --help works"
else
    warn "CLI --help failed - run 'python -m code_cli --help' to investigate"
fi


# ---------- Done ----------

hr
cat <<EOF

${GREEN}${BOLD}  Install complete!${NC}

  Next steps:

    ${BOLD}cd $(pwd)${NC}
    ${BOLD}source venv/bin/activate${NC}        # activate the venv (Linux/Mac/Termux)
    ${BOLD}faliz${NC}                          # launch the CLI (vivid Codex-style)

  Or one-shot:

    ${BOLD}faliz --attach bug.py --prompt "Find the bug."${NC}

  Docs:
    - INSTALL.md    (this folder)        - install guide with ASCII art
    - README.md     (this folder)        - usage + slash commands
    - MANPAGE.md    (this folder)        - man-style reference

  Provider shortcuts:
    faliz --provider openai --model gpt-5-mini
    faliz --provider ollama --model qwen2.5-coder:7b

EOF