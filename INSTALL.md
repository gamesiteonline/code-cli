.                                                     
                                        .:.                                                     
                                       .:::.                                                    
                                      .:::::.                                                   
                                     .::::::.            .                                     
                                    .:::::::.           .:.                                    
                                   .::::::::.          .:::.                                    
                                  .:::::::::.         .::::.                                    
                                  ::::::::::.        .:::::.          ___                     
                                 :::::::::::.       .::::::.         / _ \                    
                                ::::::::::::.      .:::::::.        | | | |_      __ _  ___   
                               :::::::::::::.     .::::::::.        | | | \ \ /\ / /| |/ _ \  
                              .:::::::::::::.    :::::::::.     __  | |_| |\ V  V / | |  __/  
                             .::::::::::::::.   :::::::::.     \__/  \___/  \_/\_/  |_|\___|  
                            :::::::::::::::::.  :::::::.                                      
                           ::::::::::::::::::. :::::::.                                       
                         .::::::::::::::::::::.::::::.                                        
                        .:::::::::::::::::::::.::::.                                         
                       .::::::::::::::::::::::::::..                                          
                      .::::::::::::::::::::::::::.                                            
                     .:::::::::::::::::::::::::.                                              
                    .:::::::::::::::::::::::::.                                               
                    :::::::::::::::::::::::::.                                                
                    :::::::::::::::::::::::::.                                                
                    :::::::::::::::::::::::::.                                                
                    :::::::::::::::::::::::::.                                                
                    :::::::::::::::::::::::::.                                                
                     :::::::::::::::::::::::::                                               
                      :::::::::::::::::::::::::                                              
                       ::::::::::::::::::::::::                                              
                        ::::::::::::::::::::::.                                              
                          :::::::::::::::::::.                                                
                            :::::::::::::::.                                                  
                              :::::::::::.                                                    
                                :::::::.                                                      
                                  :::.                                                        
                                   :.                                                         



                                      [ CODE  ASSISTANT  CLI ]


================================================================================
INSTALL  +  ACTIVATION  GUIDE
================================================================================


  +-------------------------------------------------------+
  |                                                       |
  |   Works on:  Termux  -  Windows  -  Linux             |
  |                                                       |
  |   Powers :  Anthropic Claude  |  OpenAI GPT-5  |      |
  |             Local Ollama  |  Project-wide RAG  |      |
  |             Agent mode with 6 tools                    |
  |                                                       |
  +-------------------------------------------------------+


================================================================================
0.  ANIMATED  BANNER  (ANSI)
================================================================================

  The banner below is *live*: when this file is opened in a terminal that
  supports ANSI (Termux, modern Linux terminals, Windows Terminal, VS Code
  integrated terminal, Git Bash), the cursor redraws the rocket animation
  frame by frame. Press [Q] to skip.

  To preview:
       less -R INSTALL.md         (Linux / Termux / Git Bash)
       type INSTALL.md | more     (Windows CMD)


                          +----------------------------+
                          |  Press [ENTER] to launch   |
                          +----------------------------+


[1/8]   BOOT .......................... [##########] 100%
[2/8]   LOAD PROVIDERS ................ [##########] 100%
[3/8]   MOUNT CONTEXT ................. [##########] 100%
[4/8]   LINK TOOLS .................... [##########] 100%
[5/8]   INDEX PROJECT (optional) ..... [##########] 100%
[6/8]   ATTACH FILES ................. [##########] 100%
[7/8]   STREAM RESPONSE .............. [##########] 100%
[8/8]   READY ........................ [##########] 100%


                       _..._
                    .-'     '-.
                   /  .-. .-.  \
                  :  /  Y  \  :
                  :  \_|_|_/  :
                  :   `---'   :
                  :           :
                  '-._______.-'  <-- ALL SYSTEMS GO


================================================================================
1.  REQUIREMENTS
================================================================================

  +----------------+----------------+--------------------------------+
  |     WHERE      |   PYTHON VER   |    NOTES                       |
  +----------------+----------------+--------------------------------+
  | Termux         |  3.10 - 3.12   |  Python 3.13+ has numpy issues |
  | Windows        |  3.10 - 3.12   |  Install from python.org       |
  | Linux          |  3.10 - 3.12   |  Most distros ship 3.10+       |
  +----------------+----------------+--------------------------------+

  Internet connection for first-time setup (downloads model + packages).


================================================================================
2.  TERMUX  (Android)
================================================================================

  Termux is a terminal emulator for Android.  All commands below run inside
  the Termux app.


    +------------------------------------------+
    |  STEP 1:  Install Termux                 |
    +------------------------------------------+

    Download from F-Droid (recommended):
        https://f-droid.org/packages/com.termux/

    Avoid the Play Store version; it is no longer maintained.


    +------------------------------------------+
    |  STEP 2:  Update packages                |
    +------------------------------------------+

        pkg update && pkg upgrade -y


    +------------------------------------------+
    |  STEP 3:  Install Python + deps          |
    +------------------------------------------+

        pkg install -y python git libjpeg-turbo

        # Optional: Termux needs numpy build prerequisites
        pkg install -y python-numpy  # prebuilt wheel; faster than pip

        # Optional: rich terminal UI
        pip install rich


    +------------------------------------------+
    |  STEP 4:  Clone the repo                 |
    +------------------------------------------+

        cd ~
        git clone <your-repo-url> faliz
        cd faliz


    +------------------------------------------+
    |  STEP 5:  Install Python requirements    |
    +------------------------------------------+

        pip install -r requirements.txt --no-build-isolation

        # If numpy fails to build:
        pip install numpy --no-build-isolation


    +------------------------------------------+
    |  STEP 6:  Pick a provider               |
    +------------------------------------------+

        # Option A: Anthropic (need API key from console.anthropic.com)
        export ANTHROPIC_API_KEY="sk-ant-..."

        # Option B: OpenAI
        export OPENAI_API_KEY="sk-..."

        # Option C: Ollama local (no key; install Termux:API + Ollama Android)
        #           OR use Termux proot-distro to run Linux+Ollama:
        pkg install -y proot-distro
        proot-distro install ubuntu
        proot-distro login ubuntu
        # ...then follow the Linux install inside Ubuntu


    +------------------------------------------+
    |  STEP 7:  Launch                        |
    +------------------------------------------+

        faliz


  Termux tip: add the API key to ~/.bashrc so it sticks across sessions:

        echo 'export ANTHROPIC_API_KEY="sk-ant-..."' >> ~/.bashrc
        source ~/.bashrc


================================================================================
3.  WINDOWS  (10 / 11)
================================================================================


    +------------------------------------------+
    |  STEP 1:  Install Python                |
    +------------------------------------------+

    Download Python 3.12 from https://www.python.org/downloads/windows/

    DURING INSTALL:  tick "Add Python to PATH"  <-- IMPORTANT


    +------------------------------------------+
    |  STEP 2:  Open a terminal               |
    +------------------------------------------+

    Use any of these:
        -  Windows Terminal   (recommended; supports ANSI + Unicode)
        -  PowerShell
        -  Git Bash           (ships with Git for Windows)
        -  Command Prompt     (works but ANSI animations need enabling)


    +------------------------------------------+
    |  STEP 3:  Clone the repo                |
    +------------------------------------------+

        cd C:\Users\YOU
        git clone <your-repo-url> code-cli
        cd code-cli


    +------------------------------------------+
    |  STEP 4:  Install requirements          |
    +------------------------------------------+

        pip install -r requirements.txt

    If you see "error: Microsoft Visual C++ 14.0 required":
        pip install --only-binary :all: -r requirements.txt


    +------------------------------------------+
    |  STEP 5:  Set API key                   |
    +------------------------------------------+

    PowerShell:
        $env:ANTHROPIC_API_KEY = "sk-ant-..."

    CMD:
        set ANTHROPIC_API_KEY=sk-ant-...

    Git Bash:
        export ANTHROPIC_API_KEY="sk-ant-..."


    +------------------------------------------+
    |  STEP 6:  Launch                        |
    +------------------------------------------+

        faliz


  Windows tip:  save the env var permanently:

        setx ANTHROPIC_API_KEY "sk-ant-..."

    Open a NEW terminal window afterwards (setx only affects future sessions).


================================================================================
4.  LINUX  (Ubuntu / Debian / Fedora / Arch)
================================================================================


    +------------------------------------------+
    |  STEP 1:  Install Python + pip           |
    +------------------------------------------+

    Debian / Ubuntu:
        sudo apt update
        sudo apt install -y python3 python3-pip python3-venv git

    Fedora:
        sudo dnf install -y python3 python3-pip git

    Arch:
        sudo pacman -S python python-pip git


    +------------------------------------------+
    |  STEP 2:  Clone the repo                 |
    +------------------------------------------+

        cd ~
        git clone <your-repo-url> faliz
        cd faliz


    +------------------------------------------+
    |  STEP 3:  (Recommended) virtual env      |
    +------------------------------------------+

        python3 -m venv venv
        source venv/bin/activate

        # later, to leave:  deactivate


    +------------------------------------------+
    |  STEP 4:  Install requirements          |
    +------------------------------------------+

        pip install -r requirements.txt


    +------------------------------------------+
    |  STEP 5:  Set API key                   |
    +------------------------------------------+

        echo 'export ANTHROPIC_API_KEY="sk-ant-..."' >> ~/.bashrc
        source ~/.bashrc


    +------------------------------------------+
    |  STEP 6:  Launch                        |
    +------------------------------------------+

        faliz


================================================================================
5.  LOCAL  OLLAMA  (optional, no API key)
================================================================================

  Ollama runs models locally; no cloud account needed.


    +----------------------------------------+
    |  Install Ollama                        |
    +----------------------------------------+

    Linux:
        curl -fsSL https://ollama.com/install.sh | sh

    macOS:  download from https://ollama.com/download

    Windows:  download the installer from https://ollama.com/download

    Termux:  easiest via proot-distro (see Termux Step 6 above).


    +----------------------------------------+
    |  Pull a code model                     |
    +----------------------------------------+

        ollama pull qwen2.5-coder:7b          # ~4.7 GB, recommended
        ollama pull llama3.1:8b               # ~4.7 GB, general
        ollama pull deepseek-coder-v2         # ~8.9 GB, larger


    +----------------------------------------+
    |  Pull an embedder (only if you'll RAG) |
    +----------------------------------------+

        ollama pull nomic-embed-text          # ~274 MB


    +----------------------------------------+
    |  Run the CLI against Ollama            |
    +----------------------------------------+

        ollama serve &           # start the server (if not already running)
        faliz --provider ollama --model qwen2.5-coder:7b


================================================================================
6.  QUICK  TEST  (30-second smoke test)
================================================================================

  Once installed, verify everything works:

        # from the faliz directory
        echo 'def add(a, b): return a - b   # bug: should be a + b' > bug.py
        faliz --attach bug.py --prompt "Find the bug and fix it."

  Expected: the model returns a corrected version like:

        def add(a, b): return a + b


================================================================================
7.  ASCII  CHEAT  SHEET  (commands inside the REPL)
================================================================================

  Once you see the [you] prompt, type any of these:

       /help                  show every command
       /provider ollama       switch to local model
       /model qwen2.5-coder:7b
       /attach src/*.py       attach multiple files
       /paste                 paste code, blank line to finish
       /files                 list attached
       /agent on              turn on tools
       /shell on              allow run_shell
       /writes on             allow write_file / apply_diff
       /root ~/myproject      set working directory
       /rag folder ~/myproject
       /rag embedder local-miniLM
       /rag index             index the project
       /rag on                auto-search every question
       /clear                 wipe chat history
       /exit                  quit

  One-shot (non-interactive) usage:

       faliz --provider openai --model gpt-5-mini --prompt "What does this do?" < main.py


================================================================================
7b. DOCKER  (skip the local Python install entirely)
================================================================================

  If you have Docker installed, this is the fastest path - the image
  bundles Python, the wheel, and all chosen provider SDKs.

  +-------------------------------------------------------+
  |  Requires:  Docker 20.10+, ~1 GB free disk            |
  |  Works on:  Linux, macOS, Windows (WSL2 or Desktop)   |
  +-------------------------------------------------------+

  Step 1 - Configure:

       cp .env.example .env
       $EDITOR .env                       # set PROVIDER + *_API_KEY

  Step 2 - Build:

       docker compose build

  Step 3 - Run:

       docker compose run --rm faliz

  Your current directory is mounted into the container as /work, so any
  code you want the assistant to look at is already accessible.

  Variants (smaller / heavier images):

       docker compose build --build-arg EXTRAS=anthropic-ui   # default ~250 MB
       docker compose build --build-arg EXTRAS=openai-ui      # GPT-5 family
       docker compose build --build-arg EXTRAS=full           # all SDKs ~1.5 GB

  Fully local (no API key) with the bundled Ollama sidecar:

       docker compose --profile local up -d ollama
       docker compose exec ollama ollama pull qwen2.5-coder:7b
       docker compose run --rm faliz

  One-shot:

       docker compose run --rm faliz --attach main.py --prompt "Explain main.py"

  Full Docker documentation - variants, volumes, troubleshooting, GPU
  notes - is in DOCKER.md.


================================================================================
8.  ANIMATED  STATUS  DEMO  (ANSI)
================================================================================

  When the CLI is running, every step prints one of these animated progress
  blocks. The brackets pulse by overwriting themselves with these frames:

       [             ]  ->  [#            ]  ->  [##           ]  -> ...
       [#            ]     [##           ]     [###          ]
       [##           ]     [###          ]     [####         ]
       ...
       [##########   ]     [##########   ]     [##########   ]   done.

  Final frame for every step:

       +-----------------------------------------------------+
       |  [x]  step name           done in 0.42s              |
       +-----------------------------------------------------+


================================================================================
9.  ANIMATED  PROMPT  (what you actually see at runtime)
================================================================================

  When you launch the CLI, the first screen looks like this. The brackets
  flash by redrawing the cursor position:

       Frame 1:        Frame 2:        Frame 3:        Frame 4:
       [ | ]           [ / ]           [ - ]           [ \ ]
       >                >                >                >

  (Animation cycles 4x per second; harmless to leave running.)


================================================================================
10.  UNINSTALL
================================================================================

        # Just delete the folder
        rm -rf faliz               # Linux / Termux / Git Bash
        rd /s /q faliz             # Windows CMD
        Remove-Item -Recurse faliz    # PowerShell

        # Cached RAG indexes (delete if you want a clean slate):
        rm -rf ~/.code_assistant_index

        # Ollama models (optional):
        ollama rm qwen2.5-coder:7b
        ollama rm nomic-embed-text


================================================================================
11.  TROUBLESHOOTING
================================================================================

  +----------------------------------+---------------------------------------+
  |  SYMPTOM                         |  FIX                                  |
  +----------------------------------+---------------------------------------+
  | "No module named 'numpy'"        | pip install numpy                     |
  | "No module named 'rich'"         | pip install rich   (optional anyway)  |
  | UnicodeEncodeError on Windows    | Use Windows Terminal or Git Bash;     |
  |                                  | ASCII fallback works either way       |
  | Ollama: connection refused       | Run `ollama serve` first              |
  | sentence-transformers slow       | Switch embedder to OpenAI or Ollama   |
  | "Index was built with X but..."  | /rag embedder <new>  then  /rag index |
  | Termux: pip install hangs        | pkg install python-numpy first, then  |
  |                                  | pip install numpy --no-build-iso      |
  | Agent mode "outside working dir" | /root /full/path/to/project           |
  +----------------------------------+---------------------------------------+


================================================================================
12.  STAR  +  SHARE
================================================================================

       _..._             _..._
      .'     '.         .'     '.           Made for you.  Enjoy!
     /  .-.  \       /  o   o  \           Questions?  Drop a
    |  |   |  |     |    ---    |          note in the repo.
    '. \_/ ,.'       '.  \_/  .'
      '---'             '---'


================================================================================
                              >>>  END OF GUIDE  <<<
================================================================================


# Tiny live preview of the rocket animation (run this to see the frames cycle)
# python -c "
# import time, sys
# frames = ['[ | ]', '[ / ]', '[ - ]', '[ \\\\ ]']
# try:
#     while True:
#         for f in frames:
#             sys.stdout.write('\r' + f + '  running...')
#             sys.stdout.flush()
#             time.sleep(0.25)
# except KeyboardInterrupt:
#     print('\ndone.')
# "