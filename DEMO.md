# Class Live Demo Script (20–30 Minutes)

Designed for running the live demo on **Windows 11** while classmates follow along on **Windows 11 or Linux**.

---

## Pre-Class Checklist (5 Minutes Before Class, on Windows 11)

- [ ] Python 3, `g++` (MSYS2/MinGW in `PATH`), VS Code + CPH + C/C++ extension installed.
- [ ] Repo cloned into a simple path (e.g. `C:\CP\cp-workspace`).
- [ ] Run `py -3 setup.py` once and accept the `Ctrl+Alt+S` keybinding + snippets.
- [ ] Load `tools/submit/cp_submit_extension/` unpacked in Chrome/Brave/Edge (`v7.4`).
- [ ] Log into Codeforces (and VJudge if demoing VJudge) in that browser.
- [ ] Run `py -3 setup.py --doctor` and confirm all checks are `[OK]` (green).
- [ ] Keep **1 easy CF problem** open in a browser tab (e.g., an 800-rated problem like `CF 4A` or `CF 71A` — or a problem you haven't archived yet) and increase VS Code font size for the projector.

---

## Demo Walkthrough

### 1. Problem Setup in 2 Seconds (3 min)
- Click the **Competitive Companion `+`** icon on the Codeforces tab.
- Show VS Code opening the file in the workspace root automatically with `library/template.cpp` and sample testcases loaded in CPH.
- Briefly point out the 6-line `#ifdef LOCAL` block: zero debug code ever reaches the OJ.

### 2. Local Debugging Without Spamming `cout` (4 min)
- Write a quick solution using `dbg(n, vec)` inside `Cases()`.
- Run samples in CPH — point out the clean plain-text `stderr` output inside CPH (and colored output when run directly in a terminal!) plus the `[Local] Time` footer, while `stdout` stays untouched so CPH still passes.
- Quick bonus: show `dbgstubs` warning protection (add `dbg_bits(n);` and mention that `cp_submit.py` catches it before sending to the OJ).

### 3. Catching a Hidden Bug with Stress Testing (5 min)
- Open `tools/stress/sol.cpp`, `brute.cpp`, and `gen.cpp` (introduce a tiny deliberate bug like `a[i] > 5` skip or wrong boundary).
- Run:
  ```powershell
  py -3 tools\stress\stress.py -s tools\stress\sol.cpp -b tools\stress\brute.cpp -g tools\stress\gen.cpp --shrink
  ```
- Show the **instant minimized counterexample**, side-by-side diff, and `input.txt`.

### 4. One-Key Auto-Submit & Auto-Archive (4 min)
- Back in your clean solution in the workspace root (or inside `solve/`), press **`Ctrl+Alt+S`**.
- Show:
  1. Pre-submit checks (no duplicate / no unguarded `freopen` / no unstubbed `dbg_*`).
  2. Silent background tab + live judging spinner in VS Code.
  3. Verdict card + Post-AC metadata + tab auto-close.
  4. File automatically moved from workspace root (or `solve/`) to `archive/2026/`!

### 5. Progress Tracker (2 min)
- Run:
  ```powershell
  py -3 tools\cp_tracker.py status
  ```
- Show submission counts, recent 7-day activity, and `mistake` / `review` commands (no manual spreadsheets).

### 6. Stage 2 Preview: Optional AI CP Mentor (3 min)
- Reassure everyone: **you do NOT need AI to use Stage 1.**
- Show **Browser AI option** (easiest for everyone): open [MENTOR.md](MENTOR.md) and explain pasting it into a Gemini Gem / ChatGPT Project / Claude Project so the AI gives **Socratic hints** instead of instantly spoiling the code.
- Briefly show **Agentic AI CLI option**: `py -3 setup.py --ai antigravity` (or `claude` / `codex`) + `learn/lessons/0001-binary-search-counting-and-answer.html` in a browser.
- Mention **Optional VJudge Archive**: show `tools/vjudge_db/README.md` so anyone who wants to track their own university/club VJudge contests can collect/import them locally.

### 7. Student Hands-On Setup (5–8 min)
Have classmates follow [README.md](README.md):
1. `git clone <REPO_URL>`
2. `py -3 setup.py` (Windows) or `python3 setup.py` (Linux)
3. Load `tools/submit/cp_submit_extension/` in Chrome/Brave/Edge
4. Run `py -3 setup.py --doctor` (Windows) or `python3 setup.py --doctor` (Linux) and fix any `[WARN]`/`[FAIL]` printed.
