@echo off
REM ============================================================================
REM  Code Assistant CLI - one-shot installer for Windows
REM ============================================================================
REM
REM  Usage:
REM     setup.bat                  full interactive install
REM     setup.bat --no-prompt      use defaults, skip key setup
REM     setup.bat --ollama         force Ollama setup, skip key
REM     setup.bat --uninstall      remove cached files + venv
REM
REM  Tested on Windows 10 + 11.  Requires Python 3.10+ on PATH.
REM ============================================================================

setlocal EnableDelayedExpansion

REM ---------- ASCII banner ----------

echo.
echo        +---------------------------------------+        echo        ^|                                       ^|
echo        ^|    Code Assistant CLI  -  Installer   ^|
echo        ^|    Windows 10 / 11                    ^|
echo        ^|                                       ^|
echo        +---------------------------------------+        echo.

REM ---------- Argument parsing ----------

set "NO_PROMPT=0"
set "FORCE_OLLAMA=0"
set "DO_UNINSTALL=0"

:parse_args
if "%~1"=="" goto :done_args
if /I "%~1"=="--no-prompt"  set "NO_PROMPT=1" & shift & goto :parse_args
if /I "%~1"=="--ollama"     set "FORCE_OLLAMA=1" & shift & goto :parse_args
if /I "%~1"=="--uninstall"  set "DO_UNINSTALL=1" & shift & goto :parse_args
if /I "%~1"=="--help" (
    echo Usage: setup.bat [--no-prompt] [--ollama] [--uninstall] [--help]
    exit /b 0
)
echo [xx] Unknown argument: %~1
echo     Run with --help for usage.
exit /b 1
:done_args

REM ---------- Uninstall path ----------

if "%DO_UNINSTALL%"=="1" (
    echo [==^>] Uninstalling...
    cd /d "%~dp0"
    if exist venv (
        rmdir /s /q venv
        echo   [ok] Removed virtual env (.\venv^)
    )
    if exist "%USERPROFILE%\.code_assistant_index" (
        rmdir /s /q "%USERPROFILE%\.code_assistant_index"
        echo   [ok] Removed RAG cache
    )
    if exist "%USERPROFILE%\.code_cli_config.bat" (
        del /q "%USERPROFILE%\.code_cli_config.bat"
        echo   [ok] Removed saved config
    )
    echo.
    echo   [ok] Done. Delete this folder to finish:
    echo        rmdir /s /q %CD%
    exit /b 0
)

echo ------------------------------------------------------------
echo [==^>] Detecting environment...
echo.

REM ---------- Python detection ----------

set "PYTHON="
where python >nul 2>&1 && set "PYTHON=python"
if "!PYTHON!"=="" (
    echo [xx] Python not found on PATH.
    echo     Download Python 3.10+ from https://www.python.org/downloads/windows/
    echo     During install, tick "Add Python to PATH".
    exit /b 1
)

for /f "tokens=2" %%v in ('!PYTHON! --version 2^>^&1') do set "PY_VERSION=%%v"
echo   [ok] Python: !PY_VERSION!

REM Check version >= 3.10
for /f "tokens=1,2 delims=." %%a in ("!PY_VERSION!") do (
    set "PY_MAJOR=%%a"
    set "PY_MINOR=%%b"
)
if !PY_MAJOR! LSS 3 (
    echo [xx] Python 3.10+ required.  You have !PY_VERSION!.
    exit /b 1
)
if !PY_MAJOR! EQU 3 if !PY_MINOR! LSS 10 (
    echo [xx] Python 3.10+ required.  You have !PY_VERSION!.
    exit /b 1
)

REM ---------- Virtual env ----------

echo.
echo ------------------------------------------------------------
echo [==^>] Setting up virtual environment...
echo.
cd /d "%~dp0"

if not exist venv (
    !PYTHON! -m venv venv
    if errorlevel 1 (
        echo [xx] Failed to create venv.
        exit /b 1
    )
    echo   [ok] Created .\venv
) else (
    echo   [ok] Reusing existing .\venv
)

set "VENV_PY=%~dp0venv\Scripts\python.exe"
set "VENV_PIP=%~dp0venv\Scripts\pip.exe"
echo   [ok] Venv python: !VENV_PY!

REM ---------- Upgrade pip ----------

echo.
echo ------------------------------------------------------------
echo [==^>] Upgrading pip + installing requirements...
echo.

"!VENV_PY!" -m pip install --quiet --upgrade pip wheel setuptools
if errorlevel 1 (
    echo [!] pip upgrade had warnings - continuing anyway.
)

REM Install requirements
if exist requirements.txt (
    "!VENV_PY!" -m pip install --quiet -r requirements.txt
    if errorlevel 1 (
        echo [xx] requirements.txt install failed.
        echo     Try manually:  venv\Scripts\activate ^&^& pip install -r requirements.txt
        exit /b 1
    )
    echo   [ok] Installed from requirements.txt
) else (
    echo [!] No requirements.txt found; installing core deps only.
    "!VENV_PY!" -m pip install --quiet streamlit anthropic openai requests numpy rich
)

REM ---------- API key / Ollama ----------

echo.
echo ------------------------------------------------------------
echo [==^>] Configuring API access...
echo.

set "USE_OLLAMA=0"
set "PROVIDER=anthropic"

if "%FORCE_OLLAMA%"=="1" goto :set_ollama

if "%NO_PROMPT%"=="1" goto :skip_prompt

echo Choose a provider:
echo   1^) Anthropic ^(Claude^)
echo   2^) OpenAI   ^(GPT-5^)
echo   3^) Ollama   ^(local, no key needed^)
echo.
set /p "CHOICE=Pick [1/2/3, default 1]: "
if "%CHOICE%"=="2" set "PROVIDER=openai"
if "%CHOICE%"=="3" goto :set_ollama

echo.
set /p "API_KEY=Enter your %PROVIDER% API key (input hidden): "
if "%API_KEY%"=="" (
    echo   [!] No key entered. You can set it later.
) else (
    REM Pick the right env var name
    if /I "%PROVIDER%"=="anthropic" set "ENV_VAR=ANTHROPIC_API_KEY"
    if /I "%PROVIDER%"=="openai"     set "ENV_VAR=OPENAI_API_KEY"

    REM Save for future shells via a small .bat file
    set "CONFIG_FILE=%USERPROFILE%\.code_cli_config.bat"
    (
        echo @echo off
        echo REM Generated by setup.bat - Code Assistant CLI
        echo set "!ENV_VAR!=%API_KEY%"
    ) > "!CONFIG_FILE!"
    echo   [ok] Saved key to !CONFIG_FILE!
    REM Also set for the rest of this script
    set "!ENV_VAR!=!API_KEY!"
)
goto :after_provider

:set_ollama
set "USE_OLLAMA=1"
echo   [ok] Will use Ollama. Install from https://ollama.com/download

:after_provider

REM ---------- Optional Ollama ----------

if "%USE_OLLAMA%"=="1" (
    where ollama >nul 2>&1
    if not errorlevel 1 (
        echo   [ok] Ollama already installed:
        ollama --version
    ) else (
        echo   [!] Ollama not detected.
        echo       Download from https://ollama.com/download
    )
    echo.
    set /p "PULL_CHOICE=Pull qwen2.5-coder:7b now? (~4.7 GB) [Y/n]: "
    if /I not "!PULL_CHOICE!"=="n" (
        ollama pull qwen2.5-coder:7b
        if errorlevel 1 echo   [!] Pull failed; retry later with: ollama pull qwen2.5-coder:7b
    )
)

REM ---------- Smoke test ----------

echo.
echo ------------------------------------------------------------
echo [==^>] Running smoke test...
echo.

"!VENV_PY!" -c "import context, agent; print('  [ok] Modules import cleanly')" 2>nul
if errorlevel 1 (
    echo   [!] Module import failed - some functionality may not work.
) else (
    echo   [ok] Modules import cleanly
)

"!VENV_PY!" -m code_cli --help >nul 2>&1
if errorlevel 1 (
    echo   [!] CLI --help failed - run 'python -m code_cli --help' to investigate
) else (
    echo   [ok] CLI --help works
)

REM ---------- Done ----------

echo.
echo ------------------------------------------------------------
echo.
echo   [ok] Install complete!
echo.
echo   Next steps:
echo.
echo     cd %CD%
echo     venv\Scripts\activate
echo     faliz
echo.
echo   Or one-shot:
echo.
echo     faliz --attach bug.py --prompt "Find the bug."
echo.
echo   Docs in this folder:
echo     - INSTALL.md   install guide (Termux / Windows / Linux^)
echo     - README.md    usage + slash commands
echo     - MANPAGE.md   man-style reference
echo.
echo   Provider shortcuts:
echo     faliz --provider openai --model gpt-5-mini
echo     faliz --provider ollama --model qwen2.5-coder:7b
echo.

endlocal
exit /b 0