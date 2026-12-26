#!/usr/bin/env python3
"""
Cross-Platform Interactive Setup & Health Check for CP Starter Workspace.
Zero external dependencies (Python 3 stdlib only). Works on Windows 11, Linux, and macOS.

Usage:
  python setup.py                     # Interactive setup
  python setup.py --yes               # Non-interactive setup with detected defaults
  python setup.py --no-user-config    # Skip editing global VS Code keybindings/snippets
  python setup.py --ai antigravity    # Sync MENTOR.md to GEMINI.md (antigravity|claude|codex|all|none)
  python setup.py --doctor            # Run health check only (does not modify files)
  python setup.py --reset             # Revert generated configs & state (supports --dry-run, --wipe-practice)
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LIB_DIR = ROOT / "library"
TEMPLATE_PATH = LIB_DIR / "template.cpp"
VSCODE_DIR = ROOT / ".vscode"
DATA_DIR = ROOT / "data"
PROFILE_PATH = DATA_DIR / "profile.json"
MENTOR_PATH = ROOT / "MENTOR.md"

COMMON_WIN_COMPILERS = [
    r"C:\msys64\ucrt64\bin\g++.exe",
    r"C:\msys64\mingw64\bin\g++.exe",
    r"C:\msys64\clang64\bin\clang++.exe",
    r"C:\MinGW\bin\g++.exe",
    r"C:\TDM-GCC-64\bin\g++.exe",
]

AI_TARGET_FILES = {
    "antigravity": ["GEMINI.md"],
    "claude": ["CLAUDE.md"],
    "codex": ["AGENTS.md"],
    "all": ["GEMINI.md", "CLAUDE.md", "AGENTS.md"],
    "none": [],
}

DEBUG_SNIPPETS = {
    "Local Debug Header": {
        "prefix": ["debug", "dbgheader"],
        "body": [
            "#ifdef LOCAL",
            "#include \"debug.h\"",
            "#else",
            "#define dbg(...) ((void)0)",
            "#define dbg_guard(...) ((void)0)",
            "#endif",
        ],
        "description": "Include local library/debug.h (clean 6-line OJ-safe block)",
    },
    "Extra Debug OJ Stubs": {
        "prefix": "dbgstubs",
        "body": [
            "#define dbg_arr(...) ((void)0)",
            "#define dbg_grid(...) ((void)0)",
            "#define dbg_tree(...) ((void)0)",
            "#define dbg_bits(...) ((void)0)",
            "#define dbg_fn(...) ((void)0)",
            "#define DBG_STRUCT(...) static_assert(true, \"\")",
        ],
        "description": "Paste inside #else if you want to leave dbg_arr/dbg_grid/dbg_tree/dbg_bits/dbg_fn in an OJ submission",
    },
    "Debug Custom Struct": {
        "prefix": "dbgstruct",
        "body": ["DBG_STRUCT(${1:Node}, ${2:field1});$0"],
        "description": "Enable dbg(...) printing for a custom struct",
    },
}

USE_COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def enable_console() -> None:
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            for hid in (-11, -12):
                h = kernel32.GetStdHandle(hid)
                if h:
                    mode = ctypes.c_ulong()
                    if kernel32.GetConsoleMode(h, ctypes.byref(mode)):
                        kernel32.SetConsoleMode(h, mode.value | 0x0004)
        except Exception:
            pass
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def c(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if USE_COLOR else text


def ok(msg: str) -> None:
    print(f"  {c('[OK]', '1;32')}   {msg}")


def warn(msg: str) -> None:
    print(f"  {c('[WARN]', '1;33')} {msg}")


def fail(msg: str) -> None:
    print(f"  {c('[FAIL]', '1;31')} {msg}")


def info(msg: str) -> None:
    print(f"  {c('[INFO]', '1;36')} {msg}")


def strip_jsonc(text: str) -> str:
    """Strip // and /* */ comments and trailing commas strictly outside string literals."""
    # Pass 1: strip comments while preserving strings verbatim
    no_comments: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == '"':
            no_comments.append(ch)
            i += 1
            while i < n:
                sc = text[i]
                no_comments.append(sc)
                if sc == "\\" and i + 1 < n:
                    no_comments.append(text[i + 1])
                    i += 2
                    continue
                if sc == '"':
                    i += 1
                    break
                i += 1
            continue
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                if text[i] == "\n":
                    no_comments.append("\n")
                i += 1
            i += 2
            continue
        no_comments.append(ch)
        i += 1

    # Pass 2: drop trailing commas before } or ] strictly outside strings
    cleaned = "".join(no_comments)
    out: list[str] = []
    i = 0
    n = len(cleaned)
    while i < n:
        ch = cleaned[i]
        if ch == '"':
            out.append(ch)
            i += 1
            while i < n:
                sc = cleaned[i]
                out.append(sc)
                if sc == "\\" and i + 1 < n:
                    out.append(cleaned[i + 1])
                    i += 2
                    continue
                if sc == '"':
                    i += 1
                    break
                i += 1
            continue
        if ch == ",":
            j = i + 1
            while j < n and cleaned[j] in " \t\r\n":
                j += 1
            if j < n and cleaned[j] in "}]":
                i += 1
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def load_jsonc(path: Path, default):
    if not path.exists():
        return default
    raw = path.read_text(encoding="utf-8-sig", errors="replace").strip()
    if not raw:
        return default
    return json.loads(strip_jsonc(raw))


def backup_file(path: Path) -> Path | None:
    if not path.exists():
        return None
    bak = path.with_suffix(path.suffix + ".bak")
    shutil.copy2(path, bak)
    return bak


def vscode_user_dir() -> Path:
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "Code" / "User"
        return Path.home() / "AppData" / "Roaming" / "Code" / "User"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Code" / "User"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "Code" / "User"


def detect_python_task_cmd() -> tuple[str, list[str]]:
    """Return (command, prefix_args) for VS Code tasks on the current OS."""
    if os.name == "nt":
        if shutil.which("py"):
            try:
                r = subprocess.run(["py", "-3", "--version"], capture_output=True, text=True, timeout=3)
                if r.returncode == 0:
                    return "py", ["-3"]
            except Exception:
                pass
        if shutil.which("python"):
            return "python", []
        return sys.executable, []
    if shutil.which("python3"):
        return "python3", []
    return sys.executable, []


def detect_compiler() -> str | None:
    for name in ("g++", "clang++"):
        found = shutil.which(name)
        if found:
            return found
    if os.name == "nt":
        for cand in COMMON_WIN_COMPILERS:
            if Path(cand).is_file():
                return cand
    return None


def get_compiler_version(compiler: str) -> str:
    try:
        r = subprocess.run([compiler, "--version"], capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip().splitlines()[0]
    except Exception:
        pass
    return "unknown version"


def detect_cpp_std(compiler: str) -> str:
    for std in ("c++23", "c++20", "c++17"):
        try:
            r = subprocess.run(
                [compiler, f"-std={std}", "-fsyntax-only", "-x", "c++", "-"],
                input="int main(){}",
                capture_output=True,
                text=True,
                timeout=4,
            )
            if r.returncode == 0:
                return std
        except Exception:
            pass
    return "c++17"


def supports_glibcxx_assertions(compiler: str, cpp_std: str) -> bool:
    code = "#include <vector>\nint main(){ std::vector<int> v(1); return v[0]; }\n"
    try:
        with tempfile.TemporaryDirectory(prefix="cp_setup_probe_") as td:
            exe = Path(td) / ("probe.exe" if os.name == "nt" else "probe")
            r = subprocess.run(
                [compiler, f"-std={cpp_std}", "-O2", "-D_GLIBCXX_ASSERTIONS", "-x", "c++", "-", "-o", str(exe)],
                input=code,
                capture_output=True,
                text=True,
                timeout=15,
            )
            return r.returncode == 0
    except Exception:
        return False


def to_posix_str(p: Path) -> str:
    return p.resolve().as_posix()


def cph_include_flag(lib_dir: Path) -> str:
    p = to_posix_str(lib_dir)
    if " " in p:
        return f'-I"{p}"'
    return f"-I{p}"


def write_workspace_vscode_files(compiler: str | None, cpp_std: str, has_assertions: bool, py_cmd: str, py_prefix: list[str]) -> None:
    VSCODE_DIR.mkdir(parents=True, exist_ok=True)
    lib_posix = to_posix_str(LIB_DIR)
    tpl_posix = to_posix_str(TEMPLATE_PATH)

    cph_args_parts = [f"-std={cpp_std}", "-O2", "-Wall", "-Wextra", "-DLOCAL"]
    if has_assertions:
        cph_args_parts.append("-D_GLIBCXX_ASSERTIONS")
    cph_args_parts.append(cph_include_flag(LIB_DIR))

    settings = {
        "cph.general.defaultLanguage": "cpp",
        "cph.general.defaultLanguageTemplateFileLocation": tpl_posix,
        "cph.language.cpp.Args": " ".join(cph_args_parts),
        "files.exclude": {
            "**/.author": True,
            "**/__pycache__": True,
            "**/.stress": True,
            "**/*.exe": True,
            "**/*.out": True,
        },
    }
    (VSCODE_DIR / "settings.json").write_text(json.dumps(settings, indent=4) + "\n", encoding="utf-8")

    is_win = os.name == "nt"
    is_clang = bool(compiler and "clang" in Path(compiler).name.lower())
    if is_win:
        mode = "windows-clang-x64" if is_clang else "windows-gcc-x64"
        cfg_name = "Win32"
        comp_path = to_posix_str(Path(compiler)) if compiler else "C:/msys64/ucrt64/bin/g++.exe"
    elif sys.platform == "darwin":
        mode = "macos-clang-arm64" if os.uname().machine == "arm64" else "macos-clang-x64"
        cfg_name = "Mac"
        comp_path = compiler or "/usr/bin/clang++"
    else:
        mode = "linux-clang-x64" if is_clang else "linux-gcc-x64"
        cfg_name = "Linux"
        comp_path = compiler or "/usr/bin/g++"

    cpp_props = {
        "configurations": [
            {
                "name": cfg_name,
                "includePath": ["${workspaceFolder}/**", lib_posix],
                "defines": ["LOCAL"],
                "compilerPath": comp_path,
                "cStandard": "c17",
                "cppStandard": cpp_std,
                "intelliSenseMode": mode,
            }
        ],
        "version": 4,
    }
    (VSCODE_DIR / "c_cpp_properties.json").write_text(json.dumps(cpp_props, indent=4) + "\n", encoding="utf-8")

    # Rewrite tasks.json only if the detected Python command differs from default (py -3 / python3)
    tasks_path = VSCODE_DIR / "tasks.json"
    if tasks_path.exists():
        try:
            tasks_data = load_jsonc(tasks_path, {})
            changed = False
            if is_win and (py_cmd != "py" or py_prefix != ["-3"]):
                for task in tasks_data.get("tasks") or []:
                    win_cfg = task.get("windows")
                    if isinstance(win_cfg, dict) and isinstance(win_cfg.get("args"), list):
                        rest = [a for a in win_cfg["args"] if a != "-3"] if win_cfg.get("command") == "py" else win_cfg["args"]
                        win_cfg["command"] = py_cmd
                        win_cfg["args"] = list(py_prefix) + rest
                        changed = True
            elif not is_win and (py_cmd != "python3" or py_prefix):
                for task in tasks_data.get("tasks") or []:
                    if isinstance(task.get("args"), list):
                        task["command"] = py_cmd
                        task["args"] = list(py_prefix) + list(task["args"])
                        changed = True
            if changed:
                tasks_path.write_text(json.dumps(tasks_data, indent=4) + "\n", encoding="utf-8")
        except Exception as exc:
            warn(f"Could not adjust python command in .vscode/tasks.json: {exc}")


def prompt_yes_no(question: str, default: bool = True) -> bool:
    hint = "[Y/n]" if default else "[y/N]"
    try:
        ans = input(f"{question} {hint}: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("")
        return False
    if not ans:
        return default
    return ans in ("y", "yes")


def update_template_author(name: str) -> None:
    clean = name.strip()
    if not clean or not TEMPLATE_PATH.exists():
        return
    strip_template_author()
    text = TEMPLATE_PATH.read_text(encoding="utf-8").lstrip("\r\n")
    TEMPLATE_PATH.write_text(f"// {clean}\n\n{text}", encoding="utf-8")


def install_user_keybinding() -> bool:
    kb_path = vscode_user_dir() / "keybindings.json"
    kb_path.parent.mkdir(parents=True, exist_ok=True)
    target_binding = {
        "key": "ctrl+alt+s",
        "command": "workbench.action.tasks.runTask",
        "args": "CP Submit Active File",
    }
    try:
        existing = load_jsonc(kb_path, [])
        if not isinstance(existing, list):
            warn(f"{kb_path} is not a JSON list; skipped to avoid breaking your config.")
            return False
    except Exception as exc:
        warn(f"Could not parse {kb_path} ({exc}); skipped. Add Ctrl+Alt+S manually (see README.md).")
        return False

    already = any(
        isinstance(e, dict)
        and str(e.get("command", "")) == "workbench.action.tasks.runTask"
        and str(e.get("args", "")) == "CP Submit Active File"
        for e in existing
    )
    if already:
        ok(f"Ctrl+Alt+S keybinding already present in {kb_path}")
        return True

    conflicts = [
        e
        for e in existing
        if isinstance(e, dict)
        and str(e.get("key", "")).strip().lower() == "ctrl+alt+s"
    ]
    if conflicts:
        cmd_list = ", ".join(str(e.get("command") or "<unbound>") for e in conflicts[:3])
        warn(f"Existing shortcut already uses Ctrl+Alt+S ({cmd_list}).")
        info("Tip: Run 'Terminal -> Run Task -> CP Submit Active File' or rebind it in VS Code Keyboard Shortcuts.")

    bak = backup_file(kb_path)
    existing.append(target_binding)
    kb_path.write_text(json.dumps(existing, indent=4) + "\n", encoding="utf-8")
    bak_note = f" (backup: {bak.name})" if bak else ""
    ok(f"Added Ctrl+Alt+S -> 'CP Submit Active File' in {kb_path}{bak_note}")
    return True


def install_user_snippets() -> bool:
    sn_path = vscode_user_dir() / "snippets" / "cpp.json"
    sn_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        existing = load_jsonc(sn_path, {})
        if not isinstance(existing, dict):
            warn(f"{sn_path} is not a JSON object; skipped to avoid breaking your snippets.")
            return False
    except Exception as exc:
        warn(f"Could not parse {sn_path} ({exc}); skipped.")
        return False

    added = []
    for key, val in DEBUG_SNIPPETS.items():
        if key not in existing:
            existing[key] = val
            added.append(key)
    if not added:
        ok(f"Debug snippets already present in {sn_path}")
        return True

    bak = backup_file(sn_path)
    sn_path.write_text(json.dumps(existing, indent=4) + "\n", encoding="utf-8")
    bak_note = f" (backup: {bak.name})" if bak else ""
    ok(f"Merged {len(added)} debug snippet(s) into {sn_path}{bak_note}")
    return True


def stop_submit_daemon(port: int = 12346) -> bool:
    """Best-effort shutdown of the local cp_submit verdict daemon."""
    import urllib.request

    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{int(port)}/shutdown",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=0.5):
            return True
    except Exception:
        return False


def uninstall_user_keybinding(dry_run: bool = False) -> bool:
    """Surgically remove only the 'CP Submit Active File' keybinding."""
    kb_path = vscode_user_dir() / "keybindings.json"
    if not kb_path.exists():
        info(f"No keybindings.json at {kb_path}")
        return False
    try:
        existing = load_jsonc(kb_path, [])
        if not isinstance(existing, list):
            warn(f"{kb_path} is not a JSON list; skipped.")
            return False
    except Exception as exc:
        warn(f"Could not parse {kb_path} ({exc}); skipped.")
        return False

    filtered = [
        e
        for e in existing
        if not (
            isinstance(e, dict)
            and str(e.get("command", "")) == "workbench.action.tasks.runTask"
            and str(e.get("args", "")) == "CP Submit Active File"
        )
    ]
    removed = len(existing) - len(filtered)
    if removed == 0:
        info("Ctrl+Alt+S submit keybinding not present (nothing to remove)")
        return False
    if dry_run:
        info(f"[dry-run] Would remove {removed} 'CP Submit Active File' binding(s) from {kb_path}")
        return True
    conflicts = [
        e
        for e in existing
        if isinstance(e, dict)
        and str(e.get("key", "")).strip().lower() == "ctrl+alt+s"
    ]
    if conflicts:
        cmd_list = ", ".join(str(e.get("command") or "<unbound>") for e in conflicts[:3])
        warn(f"Existing shortcut already uses Ctrl+Alt+S ({cmd_list}).")
        info("Tip: Run 'Terminal -> Run Task -> CP Submit Active File' or rebind it in VS Code Keyboard Shortcuts.")

    bak = backup_file(kb_path)
    kb_path.write_text(json.dumps(filtered, indent=4) + "\n", encoding="utf-8")
    bak_note = f" (backup: {bak.name})" if bak else ""
    ok(f"Removed {removed} 'CP Submit Active File' binding(s) from {kb_path}{bak_note}")
    return True


def uninstall_user_snippets(dry_run: bool = False) -> bool:
    """Surgically remove only the 3 debug snippets added by setup.py."""
    sn_path = vscode_user_dir() / "snippets" / "cpp.json"
    if not sn_path.exists():
        info(f"No cpp.json snippets at {sn_path}")
        return False
    try:
        existing = load_jsonc(sn_path, {})
        if not isinstance(existing, dict):
            warn(f"{sn_path} is not a JSON object; skipped.")
            return False
    except Exception as exc:
        warn(f"Could not parse {sn_path} ({exc}); skipped.")
        return False

    to_remove = [k for k in DEBUG_SNIPPETS if k in existing]
    if not to_remove:
        info("Setup debug snippets not present (nothing to remove)")
        return False
    if dry_run:
        info(f"[dry-run] Would remove {len(to_remove)} snippet(s) ({', '.join(to_remove)}) from {sn_path}")
        return True
    bak = backup_file(sn_path)
    for k in to_remove:
        existing.pop(k, None)
    sn_path.write_text(json.dumps(existing, indent=4) + "\n", encoding="utf-8")
    bak_note = f" (backup: {bak.name})" if bak else ""
    ok(f"Removed {len(to_remove)} debug snippet(s) from {sn_path}{bak_note}")
    return True


def strip_template_author() -> bool:
    """Strip any personal '// ...' top header line from library/template.cpp."""
    if not TEMPLATE_PATH.exists():
        return False
    text = TEMPLATE_PATH.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    if not lines or not lines[0].lstrip().startswith("//"):
        return False
    idx = 0
    while idx < len(lines) and (lines[idx].lstrip().startswith("//") or lines[idx].strip() == ""):
        if lines[idx].strip().startswith("#"):
            break
        idx += 1
    if idx < len(lines) and lines[idx].lstrip().startswith("#include"):
        TEMPLATE_PATH.write_text("".join(lines[idx:]), encoding="utf-8")
        return True
    return False


def _remove_path_readonly(func, path, _exc_info) -> None:
    import stat

    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        func(path)
    except OSError:
        pass


def run_reset(yes: bool, dry_run: bool, wipe_practice: bool, no_user_config: bool) -> int:
    print(c("\n=== CP Workspace Reset ===", "1;36"))
    targets_rm: list[Path] = [
        VSCODE_DIR / "settings.json",
        VSCODE_DIR / "c_cpp_properties.json",
        ROOT / ".stress",
        ROOT / ".cph",
        DATA_DIR / "cf_cache.json",
        ROOT / "GEMINI.md",
        ROOT / "CLAUDE.md",
        ROOT / "AGENTS.md",
        ROOT / "input.txt",
    ]
    data_resets: list[tuple[Path, str]] = [
        (DATA_DIR / "profile.json", "{}\n"),
        (DATA_DIR / "submissions.json", "[]\n"),
        (DATA_DIR / "review_queue.json", "[]\n"),
    ]
    practice_rm: list[Path] = []
    if wipe_practice:
        for folder in (ROOT / "solve", ROOT / "archive"):
            if folder.is_dir():
                for child in sorted(folder.iterdir()):
                    if child.name != ".gitkeep":
                        practice_rm.append(child)

    existing_rm = [p for p in targets_rm if p.exists()]
    print(f"  Workspace: {ROOT}")
    if existing_rm:
        print("  Will remove:")
        for p in existing_rm:
            print(f"    - {p.relative_to(ROOT).as_posix()}")
    else:
        info("No generated workspace files to remove.")

    print("  Will reset data files: data/profile.json, data/submissions.json, data/review_queue.json")
    if TEMPLATE_PATH.exists() and TEMPLATE_PATH.read_text(encoding="utf-8").lstrip().startswith("//"):
        print("  Will strip author comment header from library/template.cpp")
    if practice_rm:
        print(f"  Will delete {len(practice_rm)} practice item(s) inside solve/ and archive/")
    if not no_user_config:
        print("  Will remove 'CP Submit Active File' keybinding & 3 setup debug snippets from VS Code user config")
    print("  Will stop local submit daemon on 127.0.0.1:12346 if running")

    if dry_run:
        print(c("\n[dry-run] No files were modified.", "1;33"))
        return 0

    if not yes and sys.stdin.isatty():
        if not prompt_yes_no("\nProceed with reset?", default=False):
            info("Reset cancelled.")
            return 0

    if stop_submit_daemon():
        ok("Stopped running submit daemon (port 12346)")
    else:
        info("Submit daemon was not running")

    for p in existing_rm + practice_rm:
        try:
            if p.is_dir():
                shutil.rmtree(p, onerror=_remove_path_readonly)
            else:
                p.unlink(missing_ok=True)
            ok(f"Removed {p.relative_to(ROOT).as_posix()}")
        except Exception as exc:
            warn(f"Could not remove {p}: {exc}")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for dpath, content in data_resets:
        dpath.write_text(content, encoding="utf-8")
    ok("Reset data/profile.json, data/submissions.json, data/review_queue.json")

    if strip_template_author():
        ok("Restored clean header in library/template.cpp")

    # Restore canonical Python commands inside .vscode/tasks.json so git stays clean
    tasks_path = VSCODE_DIR / "tasks.json"
    if tasks_path.exists():
        try:
            tdata = load_jsonc(tasks_path, {})
            tchanged = False
            for task in tdata.get("tasks") or []:
                if task.get("command") != "python3":
                    task["command"] = "python3"
                    tchanged = True
                if isinstance(task.get("args"), list):
                    idx = next((i for i, a in enumerate(task["args"]) if str(a).startswith("${workspaceFolder}")), 0)
                    if idx > 0:
                        task["args"] = task["args"][idx:]
                        tchanged = True
                wcfg = task.get("windows")
                if isinstance(wcfg, dict) and isinstance(wcfg.get("args"), list):
                    wargs = wcfg["args"]
                    widx = next((i for i, a in enumerate(wargs) if str(a).startswith("${workspaceFolder}")), 0)
                    canon_wargs = ["-3"] + wargs[widx:]
                    if wcfg.get("command") != "py" or wargs != canon_wargs:
                        wcfg["command"] = "py"
                        wcfg["args"] = canon_wargs
                        tchanged = True
            if tchanged:
                tasks_path.write_text(json.dumps(tdata, indent=4) + "\n", encoding="utf-8")
                ok("Restored canonical commands in .vscode/tasks.json")
        except Exception:
            pass

    if not no_user_config:
        uninstall_user_keybinding(dry_run=False)
        uninstall_user_snippets(dry_run=False)

    print(c("\nReset complete.", "1;32"))
    info("Note: To also show Load Unpacked fresh, remove 'CP Submit Bridge' in chrome://extensions (or brave://extensions).")
    return 0


def sync_ai_mentor_files(mode: str) -> None:
    targets = AI_TARGET_FILES.get(mode, [])
    if not targets:
        return
    if not MENTOR_PATH.exists():
        warn("MENTOR.md not found; skipped AI mentor file sync.")
        return
    content = MENTOR_PATH.read_text(encoding="utf-8")
    for fname in targets:
        dst = ROOT / fname
        dst.write_text(content, encoding="utf-8")
        ok(f"Synced MENTOR.md -> {fname}")


def run_compile_check(compiler: str, cpp_std: str, local_mode: bool) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="cp_doctor_") as td:
        exe = Path(td) / ("tpl.exe" if os.name == "nt" else "tpl")
        cmd = [compiler, f"-std={cpp_std}", "-O2", "-Wall", "-Wextra"]
        if local_mode:
            cmd.extend(["-DLOCAL", f"-I{LIB_DIR}"])
        cmd.extend([str(TEMPLATE_PATH), "-o", str(exe)])
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=25)
            if r.returncode != 0:
                return False, (r.stderr or r.stdout).strip()
            # Execute probe binary to catch missing/conflicting MinGW runtime DLLs (0xC0000135 / 0xC0000139)
            run_r = subprocess.run([str(exe)], input="", capture_output=True, text=True, errors="replace", timeout=5)
            if run_r.returncode != 0:
                return False, f"Compiled OK, but running probe binary failed (exit code {run_r.returncode}). Check MinGW DLLs in PATH."
            return True, ""
        except Exception as exc:
            return False, str(exc)


def run_doctor() -> int:
    print(c("\n=== CP Workspace Doctor ===", "1;36"))
    fails = 0
    warns = 0

    # 1. Python
    pv = sys.version_info
    if pv >= (3, 8):
        ok(f"Python {pv.major}.{pv.minor}.{pv.micro} ({sys.executable})")
    else:
        fail(f"Python {pv.major}.{pv.minor} is too old (need 3.8+)")
        fails += 1

    # 2. C++ compiler, PATH check & template compile+run test
    in_path = shutil.which("g++") or shutil.which("clang++")
    compiler = detect_compiler()
    if not compiler:
        fail("No C++ compiler (g++ or clang++) found!")
        if os.name == "nt":
            print("         Fix (Windows): Install MSYS2, open the 'MSYS2 UCRT64' app (not PowerShell),")
            print("                        run `pacman -S mingw-w64-ucrt-x86_64-gcc`, then add")
            print("                        C:\\msys64\\ucrt64\\bin via 'Edit the system environment variables' -> Path,")
            print("                        and reopen VS Code.")
        else:
            print("         Fix (Linux):   sudo apt install g++   OR   sudo dnf install gcc-c++")
        fails += 1
    else:
        if not in_path:
            fail(f"Found {compiler}, but g++/clang++ is NOT in your PATH! CPH, stress.py, and local_judge.py will fail.")
            if os.name == "nt":
                comp_dir = str(Path(compiler).parent)
                print(f"         Fix (Windows): Search 'Edit the system environment variables' -> Environment Variables ->")
                print(f"                        Path -> add '{comp_dir}', then reopen VS Code.")
            fails += 1
        ver = get_compiler_version(compiler)
        cpp_std = detect_cpp_std(compiler)
        ok(f"Compiler: {compiler} ({cpp_std}) — {ver}")

        if TEMPLATE_PATH.exists():
            loc_ok, loc_err = run_compile_check(compiler, cpp_std, local_mode=True)
            if loc_ok:
                ok("Template compile (LOCAL mode with debug.h)")
            else:
                fail(f"Template compile failed in LOCAL mode:\n{loc_err[:400]}")
                fails += 1

            oj_ok, oj_err = run_compile_check(compiler, cpp_std, local_mode=False)
            if oj_ok:
                ok("Template compile (OJ mode without -DLOCAL)")
            else:
                fail(f"Template compile failed in OJ mode:\n{oj_err[:400]}")
                fails += 1
        else:
            fail(f"Missing {TEMPLATE_PATH}")
            fails += 1

    # 3. Workspace .vscode files
    settings_path = VSCODE_DIR / "settings.json"
    tasks_path = VSCODE_DIR / "tasks.json"
    if settings_path.exists():
        try:
            s = load_jsonc(settings_path, {})
            tpl_cfg = Path(str(s.get("cph.general.defaultLanguageTemplateFileLocation", "")))
            if tpl_cfg.exists():
                ok(f".vscode/settings.json valid (CPH template -> {tpl_cfg.name})")
            else:
                warn(f".vscode/settings.json template path missing ({tpl_cfg}) — re-run setup.py")
                warns += 1
        except Exception as exc:
            warn(f"Could not parse .vscode/settings.json: {exc}")
            warns += 1
    else:
        warn(".vscode/settings.json not found — run setup.py first")
        warns += 1

    if tasks_path.exists():
        ok(".vscode/tasks.json present")
    else:
        warn(".vscode/tasks.json missing")
        warns += 1

    # 4. Ctrl+Alt+S keybinding check
    kb_path = vscode_user_dir() / "keybindings.json"
    try:
        kbs = load_jsonc(kb_path, [])
        bound = isinstance(kbs, list) and any(
            isinstance(e, dict)
            and str(e.get("command", "")) == "workbench.action.tasks.runTask"
            and str(e.get("args", "")) == "CP Submit Active File"
            for e in kbs
        )
        if bound:
            ok("Ctrl+Alt+S keybinding configured in VS Code")
        else:
            warn(f"Ctrl+Alt+S not bound in {kb_path} — re-run setup.py to add it")
            warns += 1
    except Exception:
        warn(f"Could not inspect {kb_path}")
        warns += 1

    # 5. Browser submit daemon status (optional / informational)
    import urllib.request

    try:
        with urllib.request.urlopen("http://127.0.0.1:12346/health", timeout=0.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            ws_cnt = data.get("ws_clients", 0)
            ok(f"Submit daemon running (protocol {data.get('protocol')}, {ws_cnt} browser WS client(s))")
    except Exception:
        info("Submit daemon not running yet (auto-starts on first Ctrl+Alt+S)")

    print()
    if fails:
        print(c(f"Result: {fails} failure(s), {warns} warning(s).", "1;31"))
        return 1
    if warns:
        print(c(f"Result: Ready with {warns} warning(s).", "1;33"))
        return 0
    print(c("Result: Everything looks great! Ready to solve.", "1;32"))
    return 0


def main() -> None:
    enable_console()
    parser = argparse.ArgumentParser(description="Cross-platform setup & doctor for CP Starter Workspace.")
    parser.add_argument("--doctor", action="store_true", help="Run health check only")
    parser.add_argument("--reset", action="store_true", help="Revert generated configs, state, and VS Code setup entries")
    parser.add_argument("--wipe-practice", action="store_true", help="With --reset, also delete files inside solve/ and archive/ (keeps .gitkeep)")
    parser.add_argument("--dry-run", action="store_true", help="With --reset, preview actions without modifying files")
    parser.add_argument("--yes", "--defaults", dest="yes", action="store_true", help="Non-interactive defaults")
    parser.add_argument("--no-user-config", action="store_true", help="Do not modify global VS Code keybindings/snippets")
    parser.add_argument(
        "--ai",
        choices=("none", "antigravity", "claude", "codex", "all"),
        default=None,
        help="Optional Stage 2 AI mentor file sync (copies MENTOR.md)",
    )
    args = parser.parse_args()

    if args.doctor:
        sys.exit(run_doctor())

    if args.reset:
        sys.exit(
            run_reset(
                yes=args.yes,
                dry_run=args.dry_run,
                wipe_practice=args.wipe_practice,
                no_user_config=args.no_user_config,
            )
        )

    print(c("\n=== CP Starter Workspace Setup ===", "1;36"))
    py_cmd, py_prefix = detect_python_task_cmd()
    info(f"Workspace: {ROOT}")
    info(f"Python task command: {py_cmd} {' '.join(py_prefix)}".strip())

    compiler = detect_compiler()
    if compiler:
        cpp_std = detect_cpp_std(compiler)
        has_assert = supports_glibcxx_assertions(compiler, cpp_std)
        ok(f"Detected compiler: {compiler} ({cpp_std})")
        if not has_assert:
            info("-D_GLIBCXX_ASSERTIONS probe failed; omitting from CPH flags.")
    else:
        cpp_std = "c++20"
        has_assert = False
        warn("No g++/clang++ found in PATH yet. Generating default VS Code configs anyway.")

    write_workspace_vscode_files(compiler, cpp_std, has_assert, py_cmd, py_prefix)
    ok("Generated .vscode/settings.json and .vscode/c_cpp_properties.json")

    if not args.yes and sys.stdin.isatty():
        print()
        author = input("Optional name/handle for library/template.cpp header (Enter to skip): ").strip()
        if author:
            update_template_author(author)
            ok(f"Updated library/template.cpp header for '{author}'")

        cf_handle = input("Optional Codeforces handle for data/profile.json (Enter to skip): ").strip()
        if cf_handle:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            PROFILE_PATH.write_text(json.dumps({"cf_handle": cf_handle}, indent=4) + "\n", encoding="utf-8")
            ok(f"Saved CF handle '{cf_handle}' to data/profile.json")
            if prompt_yes_no("Sync your Codeforces history now?", default=False):
                subprocess.run([sys.executable, str(ROOT / "tools" / "cp_tracker.py"), "sync-cf", "--handle", cf_handle])

        if not args.no_user_config:
            print()
            if prompt_yes_no("Add Ctrl+Alt+S submit shortcut to your VS Code keybindings.json (creates .bak)?", default=True):
                install_user_keybinding()
            if prompt_yes_no("Add dbgheader/dbgstubs/dbgstruct snippets to your VS Code cpp.json (creates .bak)?", default=True):
                install_user_snippets()

        ai_choice = args.ai
        if ai_choice is None:
            print("\nStage 2 (Optional) — AI Mentor instruction file:")
            print("  [0] Browser AI / None (default — paste MENTOR.md into Gemini/ChatGPT/Claude)")
            print("  [1] Antigravity (create GEMINI.md)")
            print("  [2] Claude Code (create CLAUDE.md)")
            print("  [3] Codex / Cursor (create AGENTS.md)")
            print("  [4] All three")
            sel = input("Choose [0-4] (default 0): ").strip()
            ai_choice = {"1": "antigravity", "2": "claude", "3": "codex", "4": "all"}.get(sel, "none")
        sync_ai_mentor_files(ai_choice)
    else:
        if not args.no_user_config:
            install_user_keybinding()
            install_user_snippets()
        if args.ai:
            sync_ai_mentor_files(args.ai)

    print(c("\nNext Steps:", "1;36"))
    print(f"  1. In VS Code, click File -> Open Folder and choose '{ROOT}' (NOT solve/).")
    print("  2. Open Chrome / Brave / Edge -> extensions -> Developer mode -> Load unpacked:")
    print(f"     {ROOT / 'tools' / 'submit' / 'cp_submit_extension'}")
    print("  3. Install VS Code extensions: CPH (divyanshuagrawal.competitive-programming-helper) & C/C++.")
    print("  4. Run health check anytime:")
    run_cmd = "py -3 setup.py --doctor" if os.name == "nt" else "python3 setup.py --doctor"
    print(f"     {run_cmd}\n")


if __name__ == "__main__":
    main()
