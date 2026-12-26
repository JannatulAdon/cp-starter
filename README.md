# CP Starter Workspace (Windows 11 & Linux)

A lightweight, **zero-dependency** (Python 3 stdlib only — no `pip install`) Competitive Programming workflow designed for **VS Code + Chrome/Brave/Edge**.

It is organized in **two clean stages** so you can start fast without getting overwhelmed:

- **Stage 1 — Core CP Toolkit (No AI needed):** 1-key multi-OJ submission (`Ctrl+Alt+S`) with live verdicts and auto-archiving, zero-overhead local `debug.h`, multi-threaded stress tester with testcase shrinking, and a progress tracker.
- **Stage 2 — Optional AI CP Mentor:** Drop-in mentor prompt (`MENTOR.md`) that works with **Browser AI** (Gemini Gems, ChatGPT Projects, Claude Projects) or **Agentic AI CLIs** (Antigravity, Claude Code, Codex/Cursor), plus a cross-platform local judge and sample HTML lesson/reference sheets.

---

## Stage 1: Core CP Toolkit (5-Minute Setup)

### 1. Prerequisites

**Windows 11**
- [Python 3](https://www.python.org/downloads/windows/) (check **"Add Python to PATH"** during install)
- C++ compiler (`g++`): install [MSYS2](https://www.msys2.org/) -> open the **MSYS2 UCRT64** app (not PowerShell) -> run `pacman -S mingw-w64-ucrt-x86_64-gcc` -> press Win key -> search **Edit the system environment variables** -> **Environment Variables** -> add `C:\msys64\ucrt64\bin` to `Path` -> reopen VS Code
- [VS Code](https://code.visualstudio.com/) + [CPH](https://marketplace.visualstudio.com/items?itemName=divyanshuagrawal.competitive-programming-helper) (`divyanshuagrawal.competitive-programming-helper`) + C/C++ extension
- [Competitive Companion](https://github.com/jmerle/competitive-companion) browser extension (Chrome/Brave/Edge)

**Linux (Ubuntu / Fedora / Arch)**
- `python3` and `g++` (e.g., Ubuntu: `sudo apt install python3 g++`, Fedora: `sudo dnf install python3 gcc-c++ libasan libubsan`)
- VS Code + CPH + C/C++ extension
- Competitive Companion browser extension

*(macOS note: `library/template.cpp` uses `<bits/stdc++.h>`, which requires Homebrew GCC (`brew install gcc`) rather than Apple Clang.)*

### 2. Clone & Run Setup

```bash
git clone https://github.com/JannatulAdon/cp-starter.git cp-workspace
cd cp-workspace
```
*(No `git` installed? On GitHub click **Code → Download ZIP** and extract it to a simple folder like `C:\CP\cp-workspace`.)*

Run the interactive setup script (auto-detects your compiler, C++ standard, and OS paths, writes `.vscode/settings.json` & `.vscode/c_cpp_properties.json`, and optionally adds the `Ctrl+Alt+S` keybinding + debug snippets):

- **Windows 11:** `py -3 setup.py` (or `python setup.py`)
- **Linux / macOS:** `python3 setup.py`

> **Important:** In VS Code, click **`File → Open Folder`** and choose **`cp-workspace/`** (the root folder — **NOT** `solve/`).

*(Tip: use `--yes` for non-interactive defaults, or `--no-user-config` to skip editing global VS Code settings.)*

### 3. Load the Browser Submit Extension

1. Open `chrome://extensions`, `brave://extensions`, or `edge://extensions`.
2. Turn on **Developer mode** (top right).
3. Click **Load unpacked** and select `tools/submit/cp_submit_extension/`.
4. Confirm **CP Submit Bridge** shows version **7.4**.

Supported natively: **Codeforces** (contests, problemset, gym), **AtCoder**, **LightOJ**, **CSES**, **Toph**, **VJudge**, **DMOJ**, and **SPOJ** — plus a clipboard fallback for every other OJ supported by Competitive Companion.

### 4. Verify Everything with Doctor

- **Windows 11:** `py -3 setup.py --doctor`
- **Linux / macOS:** `python3 setup.py --doctor`

This checks Python, `g++`, compiles `library/template.cpp` in both **Local** (`-DLOCAL`) and **OJ** modes, verifies `.vscode/` paths, checks `Ctrl+Alt+S`, and reports the submit daemon status.

### 5. Daily Workflow

1. Open a problem in your browser and click the **Competitive Companion `+`** icon.
2. VS Code (CPH) opens a file in your workspace root (or move it into `solve/` if you prefer) pre-filled from `library/template.cpp`.
3. Test samples in CPH. Use `dbg(x, vec)` locally — under `#ifdef LOCAL` it prints rich formatted output to `stderr`, and submits **zero** debugger code to the OJ.
   - If you temporarily use `dbg_arr`, `dbg_grid`, `dbg_tree`, `dbg_bits`, or `dbg_fn`, `cp_submit.py` warns you before submitting so you never get an accidental OJ Compile Error. Type the `dbgstubs` VS Code snippet inside `#else` if you want to keep them.
4. Press **`Ctrl+Alt+S`** to submit silently in a background tab, stream live judging progress in VS Code, auto-close the tab on verdict, and auto-archive `AC` files from the workspace root or `solve/` into `archive/<year>/`.
5. **Unexplained WA/TLE?** Write a small brute force in `tools/stress/brute.cpp` and run:
   ```bash
   python3 tools/stress/stress.py -s solve/A.cpp -b tools/stress/brute.cpp -g tools/stress/gen.cpp --shrink
   ```
6. **Track progress & mistakes:**
   ```bash
   python3 tools/cp_tracker.py status
   python3 tools/cp_tracker.py sync-cf --handle YOUR_CF_HANDLE
   python3 tools/cp_tracker.py mistake --problem "CF 251A" --cause "overflow" --lesson "Use long long for k*(k-1)/2" --review
   python3 tools/cp_tracker.py review --all   # or omit --all to show only due-today prompts
   ```

*(On Windows, replace `python3` with `py -3` if needed.)*

### Optional: Local VJudge Contest Archive

Want a searchable offline database of your university/club VJudge contests (with passwords, CF ratings, and `[AC]`/`[TRY]` badges)? It is **100% optional** and kept out of git. See [tools/vjudge_db/README.md](tools/vjudge_db/README.md).

---

## Stage 2: Optional AI CP Mentor

### For Browser AI (Gemini Gems, ChatGPT Projects, Claude Projects)
1. Fill in your goal in `MISSION.md` and run `cp_tracker.py sync-cf --handle <YOUR_HANDLE>` (optional).
2. Create a Gem / Project in your browser AI and paste [MENTOR.md](MENTOR.md) into its custom instructions (and optionally upload `MISSION.md` + `ROADMAP.md`).
3. When you get stuck for 10+ minutes on a problem, paste the statement/link and ask for **Hint 1** — the prompt enforces progressive Socratic hints instead of spoiling the answer.

### For Agentic AI CLIs (Antigravity, Claude Code, Codex, Cursor)
Sync `MENTOR.md` to your tool's instruction file:
```bash
python3 setup.py --ai antigravity   # creates GEMINI.md (gitignored)
python3 setup.py --ai claude        # creates CLAUDE.md (gitignored)
python3 setup.py --ai codex         # creates AGENTS.md (gitignored)
python3 setup.py --ai all
```

### Extra Stage 2 Tools Included
- `tools/judge/local_judge.py` — Cross-platform Codeforces-style local judge for custom / Mastery-Gate problems in `custom_problems/<topic>/<slug>/`.
- `learn/` — Sample interactive HTML mini-lesson (`learn/lessons/`) and printable dark-theme reference sheets (`learn/reference/`).
- `library/snippets/` — Clean standalone snippets (`Sieve.cpp`, `BigMod.cpp`, `nCr_mod_M.cpp`, `All_Divisors.cpp`, `All_Subsequences.cpp`, `BigInt.cpp`, `Binary_Printer.cpp`, `Fibonacci_in_O1.cpp`).

---

## Folder Map

```text
cp-workspace/
├── setup.py              # Interactive cross-platform setup + --doctor health check
├── MENTOR.md             # Canonical AI Mentor prompt (Browser AI & Agentic CLIs)
├── MISSION.md            # Your goals & constraints (optional, fill in yourself)
├── ROADMAP.md            # Phase 1–3 topic roadmap & Mistake Log
├── DEMO.md               # Optional: live workshop script (for hosts)
├── solve/                # Active problem files (auto-archived on AC)
├── archive/              # Solved files grouped by year (ignored or personal)
├── library/              # template.cpp, debug.h, snippets/
├── learn/                # NOTES.md, RESOURCES.md, sample HTML lesson & references
├── data/                 # profile.json, submissions.json, review_queue.json, session_log.md
└── tools/
    ├── cp_tracker.py     # Status dashboard, CF/CPH sync, mistakes, review, archive
    ├── submit/           # cp_submit.py, update_log.py, config.json, browser extension v7.4
    ├── stress/           # stress.py, gen.hpp, starter sol/brute/gen/checker
    ├── judge/            # Cross-platform local_judge.py
    └── vjudge_db/        # Optional query.py + collect.py importer (no DB included)
```

## Troubleshooting

- **`py -3` not recognized on Windows:** Run `python setup.py` instead (it updates `.vscode/tasks.json` automatically). If running `python` opens the Microsoft Store, turn off the `python.exe` alias in **Settings → Apps → Advanced app settings → App execution aliases**.
- **`Ctrl+Alt+S` conflicts or doesn't trigger:** Run **`Terminal → Run Task → CP Submit Active File`**, or rebind it inside VS Code Keyboard Shortcuts.
- **`debug.h: No such file or directory`:** Make sure you opened the root `cp-workspace/` folder in VS Code (not `solve/`), then run `python setup.py` (without `--doctor`) to regenerate `.vscode/settings.json` and reload VS Code.
- **Submit stuck on "Waiting on browser extension":** Keep Chrome/Brave/Edge open and confirm **CP Submit Bridge v7.4** is enabled at `chrome://extensions`.
- **Login or CAPTCHA prompt on OJ:** Complete it in the focused browser tab — submission resumes automatically afterward.
- **Need to reset or redo setup from scratch?** Preview with `python3 setup.py --reset --dry-run`, then run `python3 setup.py --reset` (add `--wipe-practice` to also clear `solve/` and `archive/`). On Windows, use `py -3`.
- **Need to customize compilers?** Edit `tools/submit/config.json` (defaults: Codeforces/LightOJ/AtCoder/DMOJ/SPOJ `.cpp/.c/.py/.java`; CSES `.cpp/.py/.java`; Toph/VJudge `.cpp` only).
