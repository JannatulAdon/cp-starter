# CP Submitter v7 (Multi-Platform CLI)

Native CLI submitter for **8 major OJs** — **Codeforces** (contests, problemset, gym), **AtCoder**, **LightOJ** (direct API), **CSES**, **Toph**, **VJudge** (problems and contests), **DMOJ**, and **SPOJ** — plus a **Universal CPH Fallback** covering every other OJ supported by CPH / Competitive Companion (Kattis, CodeChef, USACO, QOJ, Timus, UVa, LeetCode, Luogu, EOlymp, HackerRank, and more).

## How It Works (v7 / Daemon Protocol 4)

1. **Problem Discovery**: Invoked directly via VS Code (`Ctrl+Alt+S`) or CLI (`python3 tools/submit/cp_submit.py <file>`), the CLI reads the matching `.cph/*.prob` metadata to identify the platform, URL, and limits.
2. **Pre-Submit Checks**: Inspects `data/submissions.json`, `data/cf_cache.json`, and `tools/vjudge_db/problems_database.sqlite` (if created) to warn before submitting empty files, identical code already submitted, unguarded `freopen(...)` calls (outside `#ifdef LOCAL` / `#ifndef ONLINE_JUDGE`), or unstubbed local debug macros.
3. **Local Daemon (`127.0.0.1:12346`, Protocol 4)**: Auto-starts a detached HTTP + WebSocket daemon (auto-shuts down after 30 min idle). The browser extension (`cp_submit_extension` v7.4) maintains a WebSocket connection so jobs open silently in a background tab, falling back to the OS browser launcher if disconnected.
4. **Login Auto-Resume**: If a platform redirects to its login page (or prompts for login/captcha), the extension focuses the tab, keeps it open, notifies the terminal, and automatically resumes submission once you log in (same tab or another tab on the same host).
5. **Deferred Logging & Live Streaming**: `data/submissions.json` is written only after the OJ confirms submission (cancelling with `Ctrl+C`, closing the tab early, or failing login never pollutes the log). The CLI streams live judging updates (progress-aware 5 min stall / 10 min hard timeout), closes the background tab on verdict, reveals post-AC metadata, and auto-archives `AC` files from workspace root or `solve/` into `archive/<year>/`.
6. **Universal CPH Fallback**: For any other valid `http(s)` OJ URL not in the 8 native platforms, `cp_submit.py` copies your code to the clipboard, opens the problem/submit URL in your browser (with smart submit URL rewrite for CodeChef), prompts for the verdict (`AC`/`WA`/`TLE`/`RE`/`CE` or Enter to skip), logs it if entered, and auto-archives `AC` files.

## CLI Usage

```bash
python3 tools/submit/cp_submit.py solve/A_Problem.cpp [options]
```

| Flag | Description |
| --- | --- |
| `-f`, `--force` | Skip duplicate-code and unguarded `freopen()` warnings |
| `--no-wait` | Return immediately after browser handoff without live verdict streaming |
| `--wait-timeout <sec>` | Max inactivity seconds before timing out (default: `300`, hard cap `600`) |
| `--verdict-port <port>` | Override local daemon port (default: `12346`) |
| `--log-file <path>` | Override `data/submissions.json` path |
| `--verdict-daemon` | Run the local HTTP/WS daemon directly (used internally) |
| `--idle-timeout <sec>` | Daemon idle shutdown timeout in seconds (default: `1800`) |

Manual log helper:

```bash
python3 tools/submit/update_log.py --list
python3 tools/submit/update_log.py --verdict "AC" --notes "Prefix sums" [--file A.cpp] [--mistake edge-case]
```

## Configuration (`tools/submit/config.json`)

Default compilers and auto-archive toggle:
- **Codeforces**: `91` (GNU G++23)
- **CSES**: `C++`
- **Toph**: `65e951edbf7f4496a585711b` (C++23 GCC 13.2)
- **VJudge**: `auto` (auto-picks the newest available C++ compiler for the problem/contest)
- **LightOJ**: `cpp20` (`.cpp`), `c` (`.c`), `python3` (`.py`), `java` (`.java`), `rust` (`.rs`)
- **AtCoder / DMOJ / SPOJ**: `auto` for `.cpp`, `.c`, `.py`, `.java`, `.rs`
- **`auto_archive`**: `true` (moves `AC` files from workspace root or `solve/` into `archive/<year>/`)

## Installing / Reloading the Browser Extension (Brave / Chrome)

1. Open `brave://extensions` or `chrome://extensions`.
2. Enable **Developer mode** (top right).
3. First install: click **Load unpacked** and select `tools/submit/cp_submit_extension/`.
4. After updates: click the **Reload (↻)** icon on **CP Submit Bridge (CF, AtCoder, LightOJ, CSES, Toph, VJudge, DMOJ, SPOJ)** and confirm it shows version **7.4**.
5. Restarting an older daemon (if needed): `curl -X POST http://127.0.0.1:12346/shutdown` (the next submit auto-starts protocol 4).

## Troubleshooting

- **Stuck on "Waiting on browser extension"**: Ensure your browser is open and the extension is reloaded at v7.4.
- **Cloudflare / Captcha / Login**: Complete the prompt in the focused browser tab; submission resumes automatically once cleared.
- **Platform DOM changes**: Open DevTools (`F12` → Console) on the platform tab and inspect `CLI Bridge Error` logs; update the platform handler in `cp_submit_extension/content.js`.
