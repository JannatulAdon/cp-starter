#!/usr/bin/env python3
"""
CF-Style Local Judge for Custom / Mastery-Gate Problems (tools/judge/local_judge.py)

Usage:
  python3 tools/judge/local_judge.py list
  python3 tools/judge/local_judge.py show <problem>
  python3 tools/judge/local_judge.py init <problem>
  python3 tools/judge/local_judge.py run <problem> <solution.cpp> [--samples] [--all] [--no-log] [-v]
  python3 tools/judge/local_judge.py <problem> <solution.cpp>     (shorthand for 'run')
"""

import argparse
import datetime
import hashlib
import json
import math
import os
import re
if os.name == "posix":
    import resource
else:
    resource = None
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CP_ROOT = Path(__file__).resolve().parent.parent.parent
CUSTOM_ROOT = CP_ROOT / "custom_problems"
SOLVE_DIR = CP_ROOT / "solve"
TEMPLATE_PATH = CP_ROOT / "library" / "template.cpp"
BUILD_TMP = Path(tempfile.gettempdir()) / "cp_local_judge"

sys.path.insert(0, str(CP_ROOT / "tools" / "submit"))
import submit_helpers  # noqa: E402
import update_log  # noqa: E402


# ---- Terminal Colors (auto-disabled when piped) ----
USE_COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def col(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if USE_COLOR else text


def c_green(s: str) -> str: return col(s, "1;32")
def c_red(s: str) -> str: return col(s, "1;31")
def c_yellow(s: str) -> str: return col(s, "1;33")
def c_cyan(s: str) -> str: return col(s, "1;36")
def c_dim(s: str) -> str: return col(s, "2")


def natural_key(path: Path):
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", path.name)]


def discover_problems():
    """Find all custom problem directories containing meta.json under custom_problems/."""
    if not CUSTOM_ROOT.exists():
        return []
    found = []
    for meta_path in sorted(CUSTOM_ROOT.rglob("meta.json")):
        if ".author" in meta_path.parts:
            continue
        pdir = meta_path.parent
        rel = pdir.relative_to(CUSTOM_ROOT).as_posix()
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
        found.append((rel, pdir, meta))
    return found


def resolve_problem(query: str):
    """Resolve problem by exact rel path, slug, or unique substring match."""
    problems = discover_problems()
    q = query.strip().strip("/").lower()
    exact = [p for p in problems if p[0].lower() == q or p[1].name.lower() == q or str(p[2].get("id", "")).lower() == q]
    if len(exact) == 1:
        return exact[0]
    partial = [p for p in problems if q in p[0].lower() or q in str(p[2].get("title", "")).lower()]
    if len(partial) == 1:
        return partial[0]
    if not partial:
        print(c_red(f"Error: No custom problem matching '{query}'."))
        print("Run: python3 tools/judge/local_judge.py list")
        sys.exit(1)
    print(c_yellow(f"Ambiguous problem '{query}'. Matches:"))
    for rel, _, meta in partial:
        print(f"  - {rel} ({meta.get('title', '')})")
    sys.exit(1)


def get_problem_status_map():
    """Map custom problem slug -> 'AC' | 'TRY' from data/submissions.json."""
    logs = update_log.load_logs(exit_on_empty=False)
    status = {}
    for entry in logs:
        if (entry.get("platform") or "").lower() != "local_judge":
            continue
        ud = entry.get("url_data") or {}
        slug = str(ud.get("slug") or "").strip()
        if not slug:
            continue
        verdict = entry.get("verdict", "")
        if update_log.is_ac_verdict(verdict):
            status[slug] = "AC"
        elif status.get(slug) != "AC":
            status[slug] = "TRY"
    return status


# ---- Compilation ----
_COMPILER_CACHE = None


def get_compiler_and_std():
    """Detect g++ or clang++ and the highest supported C++ standard."""
    global _COMPILER_CACHE
    if _COMPILER_CACHE is not None:
        return _COMPILER_CACHE
    compiler = shutil.which("g++") or shutil.which("clang++")
    if not compiler:
        return None, "-std=c++17"
    chosen = "-std=c++17"
    for std in ("-std=c++23", "-std=c++20", "-std=c++17"):
        try:
            r = subprocess.run(
                [compiler, std, "-fsyntax-only", "-x", "c++", "-"],
                input="int main(){}",
                capture_output=True,
                text=True,
                timeout=3.0,
            )
            if r.returncode == 0:
                chosen = std
                break
        except Exception:
            pass
    _COMPILER_CACHE = (compiler, chosen)
    return _COMPILER_CACHE


def compile_cpp(src: Path, out_bin: Path, extra_flags=None):
    BUILD_TMP.mkdir(parents=True, exist_ok=True)
    compiler, std_flag = get_compiler_and_std()
    if not compiler:
        return False, "No C++ compiler (g++ or clang++) found in PATH."
    cmd = [compiler, std_flag, "-O2", "-pipe", "-Wall", "-Wextra"]
    if os.name == "nt" and "g++" in Path(compiler).name.lower():
        cmd.append("-Wl,--stack,268435456")
    if extra_flags:
        cmd.extend(extra_flags)
    cmd.extend([str(src), "-o", str(out_bin)])
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if r.returncode == 0 and os.name == "posix":
        try:
            os.chmod(out_bin, 0o755)
        except OSError:
            pass
    return r.returncode == 0, r.stderr


# ---- Single-Test Execution with Exact Per-Process Time & Peak RSS ----
_WIN_EXIT_CODES = {
    0xC0000005: "Access Violation (segfault / out-of-bounds)",
    0xC00000FD: "Stack Overflow",
    0xC0000094: "Integer Division by Zero",
    0xC0000409: "Stack Buffer Overrun",
    0xC0000374: "Heap Corruption",
}


def _win_peak_working_set_mb(proc_handle) -> float:
    """Query PeakWorkingSetSize in MB via Win32 ctypes; returns 0.0 on failure."""
    try:
        import ctypes
        from ctypes import wintypes

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(pmc)
        fn = getattr(ctypes.windll.kernel32, "K32GetProcessMemoryInfo", None)
        if fn is None:
            fn = ctypes.windll.psapi.GetProcessMemoryInfo
        if fn(wintypes.HANDLE(int(proc_handle)), ctypes.byref(pmc), pmc.cb):
            return pmc.PeakWorkingSetSize / (1024.0 * 1024.0)
    except Exception:
        pass
    return 0.0


def _signal_name(sig_num: int) -> str:
    try:
        return signal.Signals(sig_num).name
    except Exception:
        return f"SIG{sig_num}"


def _run_single_test_windows(bin_path: Path, in_path: Path, out_path: Path, tl_ms: int, ml_mb: int):
    """Windows runner with wall-clock TL enforcement, Win32 peak RSS, and crash codes."""
    tl_sec = max(0.1, tl_ms / 1000.0)
    hard_timeout = tl_sec + 0.35
    ole_bytes = 64 * 1024 * 1024
    err_path = out_path.with_suffix(".err")

    with open(in_path, "rb") as fin, open(out_path, "wb") as fout, open(err_path, "wb") as ferr:
        t0 = time.perf_counter()
        proc = subprocess.Popen(
            [str(bin_path)],
            stdin=fin,
            stdout=fout,
            stderr=ferr,
        )
        timed_out = False
        ole_hit = False
        peak_mb = 0.0
        proc_handle = getattr(proc, "_handle", None)

        try:
            while True:
                rc = proc.poll()
                if proc_handle is not None:
                    mem_now = _win_peak_working_set_mb(proc_handle)
                    if mem_now > peak_mb:
                        peak_mb = mem_now
                if rc is not None:
                    break
                elapsed = time.perf_counter() - t0
                if elapsed > hard_timeout:
                    timed_out = True
                    try:
                        proc.kill()
                    except OSError:
                        pass
                    proc.wait(timeout=1.0)
                    break
                try:
                    if out_path.exists() and out_path.stat().st_size > ole_bytes:
                        ole_hit = True
                        proc.kill()
                        proc.wait(timeout=1.0)
                        break
                except OSError:
                    pass
                time.sleep(0.005)
        except KeyboardInterrupt:
            try:
                proc.kill()
                proc.wait(timeout=1.0)
            except Exception:
                pass
            raise

        wall_ms = (time.perf_counter() - t0) * 1000.0
        if proc_handle is not None:
            peak_mb = max(peak_mb, _win_peak_working_set_mb(proc_handle))

    stderr_text = ""
    try:
        stderr_text = err_path.read_text(encoding="utf-8", errors="replace")[:400]
        err_path.unlink(missing_ok=True)
    except OSError:
        pass

    if timed_out or wall_ms > tl_ms + 50.0:
        return {"status": "TLE", "time_ms": max(wall_ms, float(tl_ms)), "mem_mb": peak_mb, "detail": f">{tl_ms}ms", "stderr": stderr_text}
    if ole_hit:
        return {"status": "OLE", "time_ms": wall_ms, "mem_mb": peak_mb, "detail": "Output limit exceeded", "stderr": stderr_text}
    if peak_mb > 0 and peak_mb > ml_mb:
        return {"status": "MLE", "time_ms": wall_ms, "mem_mb": peak_mb, "detail": f"{peak_mb:.1f}MB > {ml_mb}MB", "stderr": stderr_text}

    rc = proc.returncode or 0
    if rc != 0:
        ucode = rc & 0xFFFFFFFF
        desc = _WIN_EXIT_CODES.get(ucode)
        detail = f"{desc} (0x{ucode:08X})" if desc else f"Exit code {rc}"
        return {"status": "RE", "time_ms": wall_ms, "mem_mb": peak_mb, "detail": detail, "stderr": stderr_text}

    return {"status": "OK", "time_ms": wall_ms, "mem_mb": peak_mb, "detail": "", "stderr": stderr_text}


def run_single_test(bin_path: Path, in_path: Path, out_path: Path, tl_ms: int, ml_mb: int):
    """
    Execute binary on one test case.
    Uses os.wait4 + rlimit on POSIX; wall-clock + Win32 memory query on Windows.
    Returns dict: {status: 'OK'|'TLE'|'MLE'|'RE'|'OLE', time_ms, mem_mb, detail, stderr}
    """
    if os.name == "nt":
        return _run_single_test_windows(bin_path, in_path, out_path, tl_ms, ml_mb)

    tl_sec = max(0.1, tl_ms / 1000.0)
    # Give a soft wall grace above TL to distinguish clean TL vs OS jitter
    hard_timeout = tl_sec + 0.35
    # Address-space safety cap (2.5x ML + 256MB headroom so stdlib virtual mapping doesn't false-MLE)
    as_cap_bytes = int((ml_mb * 2.5 + 256) * 1024 * 1024)

    def _preexec():
        try:
            resource.setrlimit(resource.RLIMIT_AS, (as_cap_bytes, as_cap_bytes))
        except Exception:
            pass
        try:
            # 64 MB output limit guard against infinite stdout spam
            ole = 64 * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_FSIZE, (ole, ole))
        except Exception:
            pass

    err_path = out_path.with_suffix(".err")
    with open(in_path, "rb") as fin, open(out_path, "wb") as fout, open(err_path, "wb") as ferr:
        t0 = time.perf_counter()
        proc = subprocess.Popen(
            [str(bin_path)],
            stdin=fin,
            stdout=fout,
            stderr=ferr,
            preexec_fn=_preexec,
        )
        timed_out = False
        rusage = None
        exit_status = 0

        try:
            while True:
                pid, status, ru = os.wait4(proc.pid, os.WNOHANG)
                if pid == proc.pid:
                    exit_status = status
                    rusage = ru
                    break
                elapsed = time.perf_counter() - t0
                if elapsed > hard_timeout:
                    timed_out = True
                    try:
                        proc.kill()
                    except OSError:
                        pass
                    _, exit_status, rusage = os.wait4(proc.pid, 0)
                    break
                time.sleep(0.004)
        except KeyboardInterrupt:
            try:
                proc.kill()
                os.wait4(proc.pid, 0)
            except Exception:
                pass
            raise

        wall_ms = (time.perf_counter() - t0) * 1000.0

    stderr_text = ""
    try:
        stderr_text = err_path.read_text(encoding="utf-8", errors="replace")[:400]
        err_path.unlink(missing_ok=True)
    except OSError:
        pass

    cpu_ms = wall_ms
    mem_mb = 0.0
    if rusage is not None:
        cpu_ms = (rusage.ru_utime + rusage.ru_stime) * 1000.0
        # On Linux ru_maxrss is in KiB; on macOS it is in bytes
        mem_mb = rusage.ru_maxrss / (1024.0 * 1024.0) if sys.platform == "darwin" else rusage.ru_maxrss / 1024.0
    # Use CPU time when normal, wall time when clearly over TL
    eff_ms = wall_ms if timed_out else max(cpu_ms, min(wall_ms, tl_ms + 50.0))

    if timed_out or cpu_ms > tl_ms:
        return {"status": "TLE", "time_ms": max(eff_ms, float(tl_ms)), "mem_mb": mem_mb, "detail": f">{tl_ms}ms", "stderr": stderr_text}

    if mem_mb > ml_mb:
        return {"status": "MLE", "time_ms": eff_ms, "mem_mb": mem_mb, "detail": f"{mem_mb:.1f}MB > {ml_mb}MB", "stderr": stderr_text}

    if os.WIFSIGNALED(exit_status):
        sig = os.WTERMSIG(exit_status)
        sname = _signal_name(sig)
        if sig == signal.SIGXFSZ:
            return {"status": "OLE", "time_ms": eff_ms, "mem_mb": mem_mb, "detail": "Output limit exceeded", "stderr": stderr_text}
        return {"status": "RE", "time_ms": eff_ms, "mem_mb": mem_mb, "detail": f"Killed by {sname}", "stderr": stderr_text}

    if os.WIFEXITED(exit_status):
        rc = os.WEXITSTATUS(exit_status)
        if rc != 0:
            return {"status": "RE", "time_ms": eff_ms, "mem_mb": mem_mb, "detail": f"Exit code {rc}", "stderr": stderr_text}

    return {"status": "OK", "time_ms": eff_ms, "mem_mb": mem_mb, "detail": "", "stderr": stderr_text}


# ---- Checkers ----
def check_tokens(user_out: Path, ans_path: Path):
    got = user_out.read_text(encoding="utf-8", errors="replace").split()
    exp = ans_path.read_text(encoding="utf-8", errors="replace").split()
    n = min(len(got), len(exp))
    for i in range(n):
        if got[i] != exp[i]:
            return False, f"token #{i + 1}: expected '{exp[i][:40]}', got '{got[i][:40]}'"
    if len(got) != len(exp):
        return False, f"expected {len(exp)} token(s), got {len(got)}"
    return True, ""


def check_float(user_out: Path, ans_path: Path, eps: float):
    got = user_out.read_text(encoding="utf-8", errors="replace").split()
    exp = ans_path.read_text(encoding="utf-8", errors="replace").split()
    if len(got) != len(exp):
        return False, f"expected {len(exp)} token(s), got {len(got)}"
    for i, (g, e) in enumerate(zip(got, exp)):
        try:
            gv = float(g)
            ev = float(e)
            if math.isnan(gv) or math.isinf(gv):
                return False, f"token #{i + 1}: non-finite output '{g}'"
            err = abs(gv - ev)
            tol = eps * max(1.0, abs(ev))
            if err > tol:
                return False, f"token #{i + 1}: expected {e}, got {g} (err={err:.2e} > {tol:.2e})"
        except ValueError:
            if g != e:
                return False, f"token #{i + 1}: expected '{e}', got '{g}'"
    return True, ""


def check_custom(checker_bin: Path, in_path: Path, user_out: Path, ans_path: Path):
    r = subprocess.run(
        [str(checker_bin), str(in_path), str(user_out), str(ans_path)],
        capture_output=True,
        text=True,
        timeout=10,
    )
    msg = (r.stderr or r.stdout or "").strip()
    return r.returncode == 0, msg[:200]


# ---- Commands ----
def cmd_list(_args):
    problems = discover_problems()
    if not problems:
        print("No custom problems yet in custom_problems/.")
        return
    status_map = get_problem_status_map()
    print(f"=== Custom & Mastery-Gate Problems ({len(problems)}) ===")
    print(f"{'St':<5} {'Slug':<36} {'Rating':<7} {'Gate':<5} {'Title'}")
    print("-" * 84)
    for rel, _, meta in problems:
        st = status_map.get(rel, "")
        badge = c_green("[AC]") if st == "AC" else (c_yellow("[TRY]") if st == "TRY" else "[ ]")
        rating = str(meta.get("rating", "-"))
        gate = "YES" if meta.get("is_gate") else "-"
        title = meta.get("title", rel)
        print(f"{badge:<5} {rel:<36} {rating:<7} {gate:<5} {title}")


def cmd_show(args):
    rel, pdir, meta = resolve_problem(args.problem)
    stmt = pdir / "problem.md"
    if not stmt.exists():
        print(c_red(f"Error: {stmt} not found."))
        sys.exit(1)
    print(c_cyan(f"=== {meta.get('title', rel)} [{rel}] ==="))
    print(c_dim(f"Rating: {meta.get('rating', '?')} | TL: {meta.get('time_limit_ms', 1000)} ms | ML: {meta.get('memory_limit_mb', 256)} MB | Checker: {meta.get('checker', 'token')}"))
    print("-" * 68)
    print(stmt.read_text(encoding="utf-8").strip())
    print("-" * 68)
    print(c_dim(f"Start coding : python3 tools/judge/local_judge.py init {pdir.name}"))
    print(c_dim(f"Judge file   : python3 tools/judge/local_judge.py {pdir.name} solve/{pdir.name}.cpp"))


def cmd_init(args):
    rel, pdir, meta = resolve_problem(args.problem)
    SOLVE_DIR.mkdir(parents=True, exist_ok=True)
    target = SOLVE_DIR / f"{pdir.name}.cpp"
    if target.exists() and not args.force:
        print(c_yellow(f"Already exists: {target} (pass --force to overwrite)"))
        return
    shutil.copy2(TEMPLATE_PATH, target)
    print(c_green(f"Created {target} from library/template.cpp"))
    print(f"Problem: {meta.get('title', rel)} ({pdir / 'problem.md'})")
    print(f"Judge  : python3 tools/judge/local_judge.py {pdir.name} {target.relative_to(CP_ROOT)}")


def cmd_run(args):
    rel, pdir, meta = resolve_problem(args.problem)
    sol_path = Path(args.solution).resolve()
    if not sol_path.exists():
        # Try resolving inside solve/
        alt = (SOLVE_DIR / args.solution).resolve()
        if alt.exists():
            sol_path = alt
        else:
            print(c_red(f"Error: Solution file not found: {args.solution}"))
            sys.exit(1)

    tests_dir = pdir / "tests"
    in_files = sorted(tests_dir.glob("*.in"), key=natural_key)
    if args.samples:
        in_files = [f for f in in_files if "sample" in f.name.lower()]
    if not in_files:
        print(c_red(f"Error: No test .in files found in {tests_dir}"))
        sys.exit(1)

    tl_ms = int(meta.get("time_limit_ms", 1000))
    ml_mb = int(meta.get("memory_limit_mb", 256))
    checker_spec = str(meta.get("checker", "token")).strip()
    title = meta.get("title", rel)

    code = sol_path.read_text(encoding="utf-8", errors="replace")
    code_hash = submit_helpers.source_sha256(code)

    print(f"  {'Problem':<10}: {c_cyan(title)} ({rel}, ~{meta.get('rating', '?')})")
    print(f"  {'File':<10}: {sol_path.name}")
    print(f"  {'Limits':<10}: {tl_ms} ms | {ml_mb} MB | {len(in_files)} test(s)")

    # Pre-submit warnings (just like cp_submit)
    ung, uln = submit_helpers.has_unguarded_freopen(code)
    if ung:
        print(f"  {'Warning':<10}: {c_yellow(f'Unguarded freopen() at line {uln}')}")
    for mname, mln in submit_helpers.find_unstubbed_debug_macros(code):
        print(f"  {'Warning':<10}: {c_yellow(f'Unstubbed {mname}() at line {mln} (will CE like on OJ)')}")

    # Compile WITHOUT -DLOCAL (exact OJ simulation!)
    exe_ext = ".exe" if os.name == "nt" else ""
    run_id = f"lj_{int(time.time() * 1000)}_{os.getpid()}"
    sol_bin = BUILD_TMP / f"{run_id}_sol{exe_ext}"
    ok, comp_err = compile_cpp(sol_path, sol_bin)

    checker_bin = None
    if ok and checker_spec == "custom":
        chk_src = pdir / "checker.cpp"
        if not chk_src.exists():
            sol_bin.unlink(missing_ok=True)
            print(c_red(f"Error: meta.json specifies custom checker, but {chk_src} is missing."))
            sys.exit(1)
        checker_bin = BUILD_TMP / f"{run_id}_checker{exe_ext}"
        cok, cerr = compile_cpp(chk_src, checker_bin)
        if not cok:
            sol_bin.unlink(missing_ok=True)
            print(c_red(f"Error: Custom checker failed to compile:\n{cerr}"))
            sys.exit(1)

    verdict = "AC"
    fail_detail = ""
    fail_input_preview = ""
    passed = 0
    max_ms = 0.0
    max_mb = 0.0

    if not ok:
        verdict = "CE"
        fail_detail = comp_err.strip()
    else:
        user_out = BUILD_TMP / f"{run_id}.out"
        try:
            for idx, in_file in enumerate(in_files, start=1):
                ans_file = in_file.with_suffix(".out")
                if not ans_file.exists() and checker_spec != "custom":
                    print(c_red(f"Error: Missing expected output file {ans_file.name}"))
                    sys.exit(1)

                if USE_COLOR and not args.verbose:
                    print(f"\r  {'Status':<10}: Running on test {idx}/{len(in_files)} ({in_file.stem})...   ", end="", flush=True)

                res = run_single_test(sol_bin, in_file, user_out, tl_ms, ml_mb)
                max_ms = max(max_ms, res["time_ms"])
                max_mb = max(max_mb, res["mem_mb"])

                t_verdict = res["status"]
                t_detail = res["detail"]

                if t_verdict == "OK":
                    if checker_spec == "token":
                        c_ok, c_msg = check_tokens(user_out, ans_file)
                    elif checker_spec.startswith("float:"):
                        eps = float(checker_spec.split(":", 1)[1])
                        c_ok, c_msg = check_float(user_out, ans_file, eps)
                    elif checker_spec == "custom":
                        c_ok, c_msg = check_custom(checker_bin, in_file, user_out, ans_file)
                    else:
                        c_ok, c_msg = check_tokens(user_out, ans_file)
                    if c_ok:
                        passed += 1
                    else:
                        t_verdict = "WA"
                        t_detail = c_msg

                if args.verbose:
                    v_str = c_green("OK") if t_verdict == "OK" else c_red(t_verdict)
                    extra = f" — {t_detail}" if t_detail else ""
                    print(f"    Test {idx:>2} ({in_file.stem:<16}): {v_str}  [{res['time_ms']:6.1f} ms | {res['mem_mb']:4.1f} MB]{extra}")

                if t_verdict != "OK":
                    if verdict == "AC":
                        verdict = f"{t_verdict} (on test {idx})"
                        fail_detail = t_detail
                        if res["stderr"]:
                            fail_detail = (fail_detail + " | stderr: " + res["stderr"].strip().splitlines()[0]).strip(" |")
                        in_bytes = in_file.read_bytes()
                        if len(in_bytes) <= 320:
                            fail_input_preview = in_bytes.decode("utf-8", errors="replace").strip()
                    if not args.all:
                        break

            if USE_COLOR and not args.verbose:
                print("\r" + " " * 76 + "\r", end="", flush=True)
        finally:
            for p in (sol_bin, checker_bin, user_out):
                if p:
                    try:
                        p.unlink(missing_ok=True)
                    except OSError:
                        pass

    # Verdict Summary Card
    is_ac = verdict == "AC"
    v_display = c_green("✓ AC") if is_ac else c_red(f"✗ {verdict}")
    print(f"  {'Verdict':<10}: {v_display}")
    if verdict != "CE":
        print(f"  {'Tests':<10}: {passed}/{len(in_files)} passed")
        print(f"  {'Time':<10}: max {max_ms:.0f} ms / {tl_ms} ms")
        print(f"  {'Memory':<10}: max {max_mb:.1f} MB / {ml_mb} MB")
    if fail_detail:
        lines = fail_detail.splitlines()
        preview = "\n              ".join(lines[:10])
        if len(lines) > 10:
            preview += f"\n              ... ({len(lines) - 10} more lines)"
        print(f"  {'Detail':<10}: {preview}")
    if fail_input_preview:
        indented = "\n              ".join(fail_input_preview.splitlines()[:8])
        print(f"  {'Input':<10}: {c_dim(indented)}")

    # Log to data/submissions.json & auto-archive on AC (matching cp_submit.py)
    if not args.no_log and not args.samples:
        _, std_flag = get_compiler_and_std()
        entry = {
            "submission_id": run_id,
            "timestamp": datetime.datetime.now().isoformat(),
            "file": sol_path.name,
            "platform": "local_judge",
            "url_data": {
                "type": "custom",
                "slug": rel,
                "title": title,
                "rating": meta.get("rating"),
            },
            "verdict": verdict,
            "code_hash": code_hash,
            "compiler": f"g++ {std_flag} -O2 (local_judge)",
            "runtime": f"{int(round(max_ms))}ms",
            "memory": f"{int(round(max_mb * 1024))}KB",
        }
        if is_ac and not args.no_archive:
            archived = submit_helpers.archive_solved_file(str(sol_path), str(CP_ROOT), submission_id=run_id)
            if archived:
                entry["archived_path"] = archived
                print(f"  {'Archived':<10}: {archived}")
        update_log.append_submission_entry(entry)

    sys.exit(0 if is_ac else 1)


def main():
    submit_helpers.enable_windows_console()
    # Support shorthand: local_judge.py <problem> <solution.cpp>
    known_cmds = {"list", "show", "init", "run", "-h", "--help"}
    argv = sys.argv[1:]
    if argv and argv[0] not in known_cmds and not argv[0].startswith("-"):
        argv = ["run"] + argv

    parser = argparse.ArgumentParser(description="CF-style local judge for custom & mastery-gate problems.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="List all custom problems and solve status")

    p_show = sub.add_parser("show", help="Display a custom problem statement")
    p_show.add_argument("problem", help="Problem slug or substring")

    p_init = sub.add_parser("init", help="Create solve/<slug>.cpp from library/template.cpp")
    p_init.add_argument("problem", help="Problem slug or substring")
    p_init.add_argument("--force", action="store_true", help="Overwrite if file exists")

    p_run = sub.add_parser("run", help="Compile & judge solution like Codeforces")
    p_run.add_argument("problem", help="Problem slug or substring")
    p_run.add_argument("solution", help="Path to .cpp solution file")
    p_run.add_argument("--samples", action="store_true", help="Run sample tests only (does not log)")
    p_run.add_argument("--all", action="store_true", help="Run all tests instead of stopping at first failure")
    p_run.add_argument("--no-log", action="store_true", help="Do not log to data/submissions.json")
    p_run.add_argument("--no-archive", action="store_true", help="Do not auto-archive AC file")
    p_run.add_argument("-v", "--verbose", action="store_true", help="Show per-test results")

    args = parser.parse_args(argv)
    if args.cmd == "list":
        cmd_list(args)
    elif args.cmd == "show":
        cmd_show(args)
    elif args.cmd == "init":
        cmd_init(args)
    elif args.cmd == "run":
        cmd_run(args)


if __name__ == "__main__":
    main()
