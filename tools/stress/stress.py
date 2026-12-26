#!/usr/bin/env python3
"""
Ultimate Competitive Programming Stress Testing Framework
Cross-platform (Linux / Windows / macOS), multi-threaded, self-minimizing test runner.
"""

import sys
import os
import time
import argparse
import threading
from pathlib import Path
from typing import Optional, Tuple, List, Set, Any

SCRIPT_DIR = Path(__file__).resolve().parent


def enable_windows_console() -> None:
    """Enable ANSI VT colors (preserving existing mode bits) and UTF-8 stdio on Windows."""
    if os.name == 'nt':
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            for hid in (-11, -12):  # STD_OUTPUT_HANDLE, STD_ERROR_HANDLE
                handle = kernel32.GetStdHandle(hid)
                if handle:
                    mode = ctypes.c_ulong()
                    if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                        # ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
                        kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        except Exception:
            pass
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


enable_windows_console()

# ANSI Color codes
class Colors:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN = "\033[96m"
    WHITE = "\033[97m"
    BG_RED = "\033[41m"
    BG_GREEN = "\033[42m"

USE_COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")

def color(text: str, col: str) -> str:
    if not USE_COLOR:
        return text
    return f"{col}{text}{Colors.RESET}"

_EXIT_CODES_UNIX: Optional[dict] = None

EXIT_CODES_WIN = {
    0xC0000005: "Access Violation (Segmentation Fault / Out-of-bounds memory access)",
    0xC00000FD: "Stack Overflow (Infinite or deep recursion)",
    0xC0000094: "Integer Division by Zero",
    0xC0000409: "Stack Buffer Overrun / Security Check Failure",
    0xC0000025: "Noncontinuable Exception",
    0xC0000374: "Heap Corruption",
}


def _get_exit_codes_unix() -> dict:
    global _EXIT_CODES_UNIX
    if _EXIT_CODES_UNIX is None:
        import signal
        _EXIT_CODES_UNIX = {
            -signal.SIGSEGV: "Segmentation Fault (SIGSEGV - invalid memory access / out-of-bounds)",
            -signal.SIGABRT: "Aborted (SIGABRT - failed assert() or std::abort)",
            -signal.SIGFPE: "Floating Point Exception (SIGFPE - division or modulo by zero)",
            -signal.SIGILL: "Illegal Instruction (SIGILL - UB / missing return in non-void function)",
            -signal.SIGBUS: "Bus Error (SIGBUS - unaligned memory access)",
        }
    return _EXIT_CODES_UNIX


def format_exit_code(code: int) -> str:
    if os.name == 'nt':
        unsigned_code = code & 0xFFFFFFFF
        if unsigned_code in EXIT_CODES_WIN:
            return f"{EXIT_CODES_WIN[unsigned_code]} (code: 0x{unsigned_code:08X})"
        return f"Exit code {code} (0x{unsigned_code:08X})"
    else:
        unix_codes = _get_exit_codes_unix()
        if code in unix_codes:
            return unix_codes[code]
        if code < 0:
            return f"Terminated by signal {-code}"
        return f"Exit code {code}"


# Thread-safe active child process tracker for instant teardown on failure / Ctrl+C
_ACTIVE_PROCS: Set[Any] = set()
_PROCS_LOCK = threading.Lock()
_STOP_EVENT = threading.Event()


class CompilationError(RuntimeError):
    """Raised when compiling a solution/brute/generator/checker/interactor fails."""


def register_proc(proc: Any) -> None:
    with _PROCS_LOCK:
        _ACTIVE_PROCS.add(proc)


def unregister_proc(proc: Any) -> None:
    with _PROCS_LOCK:
        _ACTIVE_PROCS.discard(proc)


def kill_all_active_procs() -> None:
    _STOP_EVENT.set()
    with _PROCS_LOCK:
        procs = list(_ACTIVE_PROCS)
    for p in procs:
        try:
            p.kill()
        except Exception:
            pass


# Detect best supported C++ standard once (C++23 -> C++20 -> C++17)
_CPP_STD: Optional[str] = None
_CPP_STD_LOCK = threading.Lock()


def get_best_cpp_std(compiler: str) -> str:
    global _CPP_STD
    with _CPP_STD_LOCK:
        if _CPP_STD is not None:
            return _CPP_STD
        import subprocess
        for std in ["-std=c++23", "-std=c++20", "-std=c++17"]:
            try:
                res = subprocess.run(
                    [compiler, std, "-fsyntax-only", "-x", "c++", "-"],
                    input="int main(){}", text=True, capture_output=True, timeout=2.0
                )
                if res.returncode == 0:
                    _CPP_STD = std
                    return _CPP_STD
            except Exception:
                pass
        _CPP_STD = "-std=c++17"
        return _CPP_STD


def _workspace_temp_bin(root_dir: Path) -> Path:
    import hashlib
    import tempfile
    ws_hash = hashlib.md5(str(root_dir.resolve()).encode("utf-8")).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / "cp_stress_bin" / ws_hash


def resolve_build_dir(root_dir: Path) -> Path:
    """
    Returns an executable-capable build directory.
    Falls back to the OS temp directory when the workspace filesystem
    (e.g., NTFS/fuseblk or noexec mounts) strips +x permissions on POSIX.
    """
    local_bin = root_dir / ".stress" / "bin"
    if os.name == "nt":
        local_bin.mkdir(parents=True, exist_ok=True)
        return local_bin

    try:
        local_bin.mkdir(parents=True, exist_ok=True)
        probe = local_bin / ".exec_probe"
        probe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        os.chmod(probe, 0o755)
        can_exec = os.access(probe, os.X_OK) and (probe.stat().st_mode & 0o111) != 0
        probe.unlink(missing_ok=True)
        if can_exec:
            return local_bin
    except Exception:
        pass

    temp_bin = _workspace_temp_bin(root_dir)
    temp_bin.mkdir(parents=True, exist_ok=True)
    return temp_bin


class Program:
    """Represents a compiled or interpreted program (sol, brute, gen, checker, interactor)."""
    def __init__(self, path: Path, build_dir: Path, sanitize: bool = False):
        self.src_path = path.resolve()
        self.build_dir = build_dir
        self.sanitize = sanitize
        self.ext = self.src_path.suffix.lower()
        self.bin_path: Optional[Path] = None
        self.is_interpreted = False
        self.run_cmd: List[str] = []

    def needs_compile(self) -> bool:
        if self.ext not in [".cpp", ".cc", ".cxx"]:
            return False
        import hashlib
        exe_ext = ".exe" if os.name == 'nt' else ""
        san_suffix = "_san" if self.sanitize else ""
        path_hash = hashlib.md5(str(self.src_path).encode("utf-8")).hexdigest()[:8]
        target_name = f"{self.src_path.stem}_{path_hash}{san_suffix}{exe_ext}"
        self.bin_path = self.build_dir / target_name
        if self.bin_path.exists() and (os.name == "nt" or os.access(self.bin_path, os.X_OK)):
            src_mtime = self.src_path.stat().st_mtime
            bin_mtime = self.bin_path.stat().st_mtime
            header_dirs = {self.src_path.parent, SCRIPT_DIR}
            header_mtime = max(
                (h.stat().st_mtime for d in header_dirs for pat in ("*.h", "*.hpp") for h in d.glob(pat)),
                default=0.0
            )
            if bin_mtime >= max(src_mtime, header_mtime):
                self.run_cmd = [str(self.bin_path)]
                return False
        return True

    def compile(self) -> None:
        import shutil
        import subprocess

        self.build_dir.mkdir(parents=True, exist_ok=True)

        if self.ext in [".cpp", ".cc", ".cxx"]:
            if not self.needs_compile():
                return

            compiler = shutil.which("g++") or shutil.which("clang++")
            if not compiler:
                raise CompilationError("No C++ compiler (g++ or clang++) found in PATH.")

            cpp_std = get_best_cpp_std(compiler)
            cmd = [compiler, cpp_std]

            if self.sanitize:
                cmd.extend(["-O1", "-g", "-fsanitize=address,undefined", "-fno-omit-frame-pointer"])
                if os.name != 'nt':
                    cmd.append("-fsanitize=leak")
            else:
                cmd.append("-O3")
                if os.name != 'nt':
                    cmd.append("-march=native")

            # On Windows MinGW g++, increase default stack size to 256 MB so deep recursion doesn't crash
            if os.name == 'nt' and "g++" in Path(compiler).name.lower():
                cmd.append("-Wl,--stack,268435456")

            # Include source dir, root dir, and stress suite dir so gen.hpp / testlib.h are always found
            root_dir = Path.cwd().resolve()
            include_dirs = []
            for d in [self.src_path.parent, root_dir, SCRIPT_DIR]:
                if str(d) not in include_dirs:
                    include_dirs.append(str(d))
            cmd.extend([f"-I{d}" for d in include_dirs])
            cmd.extend([str(self.src_path), "-o", str(self.bin_path)])

            print(color(f"  [Compiling {cpp_std}] {self.src_path.name} -> {self.bin_path.name} ...", Colors.CYAN))
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace")
            if res.returncode != 0:
                msg = f"Compilation failed for {self.src_path.name}:\n{res.stderr.strip()}"
                if self.sanitize and ("libasan" in res.stderr or "libubsan" in res.stderr):
                    msg += "\n\nHint: To use --sanitize on Fedora, install the sanitizer libraries:\n  sudo dnf install libasan libubsan"
                raise CompilationError(msg)
            if os.name != "nt":
                try:
                    os.chmod(self.bin_path, 0o755)
                except Exception:
                    pass
            self.run_cmd = [str(self.bin_path)]

        elif self.ext == ".py":
            self.is_interpreted = True
            py_bin = sys.executable
            self.run_cmd = [py_bin, str(self.src_path)]

        elif self.ext == ".java":
            javac = shutil.which("javac")
            if not javac:
                raise CompilationError("javac not found in PATH.")
            cmd = [javac, "-d", str(self.build_dir), str(self.src_path)]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace")
            if res.returncode != 0:
                raise CompilationError(f"Java compilation failed:\n{res.stderr}")
            self.run_cmd = ["java", "-cp", str(self.build_dir), self.src_path.stem]

        elif self.ext in ["", ".exe"]:
            self.bin_path = self.src_path
            self.run_cmd = [str(self.bin_path)]
        else:
            raise CompilationError(f"Unsupported file format: {self.ext}")

    def run(self, stdin_text: str = "", args: Optional[List[str]] = None, timeout: float = 2.0) -> Tuple[int, str, str, float, bool]:
        """
        Runs the program with stdin_text and optional CLI arguments.
        Tracks process in _ACTIVE_PROCS so multi-threaded runs can abort instantaneously.
        Returns (returncode, stdout, stderr, execution_time, timed_out).
        """
        import subprocess

        cmd = list(self.run_cmd)
        if args:
            cmd.extend(args)

        start = time.perf_counter()
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace"
        )
        register_proc(proc)
        try:
            stdout, stderr = proc.communicate(input=stdin_text, timeout=timeout)
            elapsed = time.perf_counter() - start
            return proc.returncode, stdout, stderr, elapsed, False
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except Exception:
                pass
            try:
                stdout, stderr = proc.communicate(timeout=1.0)
            except Exception:
                stdout, stderr = "", ""
            elapsed = time.perf_counter() - start
            return -1, stdout or "", stderr or "", elapsed, True
        finally:
            unregister_proc(proc)


class TestResult:
    AC = "AC"
    WA = "WA"
    TLE = "TLE"
    RTE = "RTE"
    ABORTED = "ABORTED"

    def __init__(self, status: str, seed: int, test_input: str,
                 sol_out: str = "", brute_out: str = "",
                 sol_err: str = "", brute_err: str = "",
                 sol_time: float = 0.0, brute_time: float = 0.0,
                 error_msg: str = ""):
        self.status = status
        self.seed = seed
        self.test_input = test_input
        self.sol_out = sol_out
        self.brute_out = brute_out
        self.sol_err = sol_err
        self.brute_err = brute_err
        self.sol_time = sol_time
        self.brute_time = brute_time
        self.error_msg = error_msg


def compare_outputs(sol: str, brute: str, float_eps: Optional[float] = None, exact: bool = False) -> Tuple[bool, str]:
    """
    Compares two outputs.
    - If exact=True: strict character comparison.
    - If float_eps is set: token comparison with float tolerance (handles inf & nan properly).
    - Otherwise: token-based comparison (ignores whitespace differences).
    Returns (is_match, reason).
    """
    if exact:
        if sol == brute:
            return True, ""
        return False, "Exact output mismatch (whitespace/newlines differ)"

    sol_tokens = sol.split()
    brute_tokens = brute.split()

    if len(sol_tokens) != len(brute_tokens):
        return False, f"Token count mismatch: solution printed {len(sol_tokens)} tokens, brute printed {len(brute_tokens)} tokens."

    for idx, (s_tok, b_tok) in enumerate(zip(sol_tokens, brute_tokens), 1):
        if s_tok == b_tok:
            continue

        if float_eps is not None:
            import math
            try:
                sf = float(s_tok)
                bf = float(b_tok)

                # Handle IEEE 754 infinity and NaN
                if math.isinf(sf) and math.isinf(bf):
                    if (sf > 0 and bf > 0) or (sf < 0 and bf < 0):
                        continue
                    return False, f"Float infinity sign mismatch at token #{idx}: sol={s_tok}, brute={b_tok}"
                if math.isnan(sf) and math.isnan(bf):
                    continue
                if math.isnan(sf) or math.isnan(bf) or math.isinf(sf) or math.isinf(bf):
                    return False, f"Float mismatch at token #{idx}: sol={s_tok}, brute={b_tok}"

                diff = abs(sf - bf)
                rel_diff = diff / max(1.0, abs(bf))
                if diff <= float_eps or rel_diff <= float_eps:
                    continue
                return False, f"Float mismatch at token #{idx}: sol={s_tok}, brute={b_tok} (|diff|={diff:.2e} > eps={float_eps})"
            except ValueError:
                pass

        return False, f"Mismatch at token #{idx}: sol='{s_tok}', brute='{b_tok}'"

    return True, ""


def format_side_by_side(sol_out: str, brute_out: str, max_lines: int = 25,
                        float_eps: Optional[float] = None, exact: bool = False) -> str:
    """Creates a clean side-by-side line diff view using the active comparison rules."""
    s_lines = sol_out.strip().splitlines()
    b_lines = brute_out.strip().splitlines()

    lines = []
    lines.append(f"{'Line':<6} {'Your Output':<36} {'Brute Output':<36} {'Status'}")
    lines.append("-" * 88)

    max_idx = max(len(s_lines), len(b_lines))

    for i in range(min(max_idx, max_lines)):
        has_s = i < len(s_lines)
        has_b = i < len(b_lines)
        s_line = s_lines[i].expandtabs(4) if has_s else "<EOF>"
        b_line = b_lines[i].expandtabs(4) if has_b else "<EOF>"

        if has_s and has_b:
            match, _ = compare_outputs(s_lines[i], b_lines[i], float_eps=float_eps, exact=exact)
        else:
            match = False

        status_str = color("MATCH", Colors.GREEN) if match else color("DIFF", Colors.RED + Colors.BOLD)

        s_display = (s_line[:33] + '...') if len(s_line) > 36 else s_line
        b_display = (b_line[:33] + '...') if len(b_line) > 36 else b_line
        lines.append(f"{i+1:<6} {s_display:<36} {b_display:<36} {status_str}")

    if max_idx > max_lines:
        lines.append(f"... ({max_idx - max_lines} more lines omitted)")

    return "\n".join(lines)


def auto_detect_file(candidates: List[str]) -> Optional[Path]:
    """Finds the first existing candidate file in CWD, falling back to SCRIPT_DIR."""
    for c in candidates:
        p = Path(c)
        if p.exists():
            return p
    for c in candidates:
        p = SCRIPT_DIR / c
        if p.exists():
            return p
    return None


class StressRunner:
    def __init__(self, sol_path: Path, brute_path: Optional[Path], gen_path: Optional[Path],
                 checker_path: Optional[Path] = None, interactor_path: Optional[Path] = None,
                 timeout: float = 2.0, float_eps: Optional[float] = None, exact: bool = False,
                 sanitize: bool = False, hunt_mode: bool = False):
        self.sol_path = sol_path
        self.brute_path = brute_path
        self.gen_path = gen_path
        self.checker_path = checker_path
        self.interactor_path = interactor_path
        self.timeout = timeout
        self.float_eps = float_eps
        self.exact = exact
        self.sanitize = sanitize
        self.hunt_mode = hunt_mode

        self.root_dir = Path.cwd().resolve()
        self.stress_dir = self.root_dir / ".stress"
        self.stress_dir.mkdir(parents=True, exist_ok=True)
        self.build_dir = resolve_build_dir(self.root_dir)

        self.prog_sol: Optional[Program] = None
        self.prog_brute: Optional[Program] = None
        self.prog_gen: Optional[Program] = None
        self.prog_checker: Optional[Program] = None
        self.prog_interactor: Optional[Program] = None

    def compile_all(self) -> None:
        print(color("\n=== Compiling Programs ===", Colors.BOLD + Colors.BLUE))
        programs: List[Program] = []

        if self.gen_path:
            self.prog_gen = Program(self.gen_path, self.build_dir, sanitize=False)
            programs.append(self.prog_gen)

        self.prog_sol = Program(self.sol_path, self.build_dir, sanitize=self.sanitize)
        programs.append(self.prog_sol)

        if self.interactor_path:
            self.prog_interactor = Program(self.interactor_path, self.build_dir, sanitize=False)
            programs.append(self.prog_interactor)
        else:
            if not self.hunt_mode and self.brute_path:
                self.prog_brute = Program(self.brute_path, self.build_dir, sanitize=False)
                programs.append(self.prog_brute)

            if self.checker_path:
                self.prog_checker = Program(self.checker_path, self.build_dir, sanitize=False)
                programs.append(self.prog_checker)

        to_build = [p for p in programs if p.needs_compile() or p.ext not in [".cpp", ".cc", ".cxx"]]
        try:
            if len(to_build) > 1:
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(to_build), os.cpu_count() or 4)) as pool:
                    futs = [pool.submit(p.compile) for p in to_build]
                    for fut in futs:
                        fut.result()
            else:
                for p in to_build:
                    p.compile()
        except CompilationError as e:
            print(color(f"\n{e}", Colors.RED + Colors.BOLD))
            sys.exit(1)

        print(color("=== All Programs Ready ===\n", Colors.GREEN + Colors.BOLD))

    def run_interactive_test(self, seed: int, test_input: str, timeout_val: float, ignore_stop: bool = False) -> TestResult:
        """Runs sol and interactor connected via bidirectional pipes, recording the full transcript."""
        import subprocess
        tid = threading.get_ident()
        in_file = self.stress_dir / f"int_{seed}_{tid}_in.txt"
        out_file = self.stress_dir / f"int_{seed}_{tid}_out.txt"
        in_file.write_text(test_input, encoding="utf-8", errors="replace")

        transcript: List[str] = []
        transcript_lock = threading.Lock()

        start = time.perf_counter()
        p_int = subprocess.Popen(
            self.prog_interactor.run_cmd + [str(in_file), str(out_file)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", bufsize=1
        )
        p_sol = subprocess.Popen(
            self.prog_sol.run_cmd,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", bufsize=1
        )
        register_proc(p_int)
        register_proc(p_sol)

        def pump_int_to_sol() -> None:
            try:
                for line in p_int.stdout:
                    with transcript_lock:
                        transcript.append(f"[Judge -> Sol] {line.rstrip()}")
                    try:
                        p_sol.stdin.write(line)
                        p_sol.stdin.flush()
                    except Exception:
                        break
            except Exception:
                pass
            finally:
                try:
                    p_sol.stdin.close()
                except Exception:
                    pass

        def pump_sol_to_int() -> None:
            try:
                for line in p_sol.stdout:
                    with transcript_lock:
                        transcript.append(f"[Sol -> Judge] {line.rstrip()}")
                    try:
                        p_int.stdin.write(line)
                        p_int.stdin.flush()
                    except Exception:
                        break
            except Exception:
                pass
            finally:
                try:
                    p_int.stdin.close()
                except Exception:
                    pass

        t1 = threading.Thread(target=pump_int_to_sol, daemon=True)
        t2 = threading.Thread(target=pump_sol_to_int, daemon=True)
        t1.start()
        t2.start()

        timed_out = False
        try:
            p_sol.wait(timeout=timeout_val)
            p_int.wait(timeout=max(2.0, timeout_val))
        except subprocess.TimeoutExpired:
            timed_out = True
            for p in (p_sol, p_int):
                try:
                    p.kill()
                except Exception:
                    pass
            for p in (p_sol, p_int):
                try:
                    p.wait(timeout=1.0)
                except Exception:
                    pass
        finally:
            t1.join(timeout=0.5)
            t2.join(timeout=0.5)
            unregister_proc(p_sol)
            unregister_proc(p_int)
            for f in (in_file, out_file):
                if f.exists():
                    try:
                        f.unlink()
                    except Exception:
                        pass

        if not ignore_stop and _STOP_EVENT.is_set():
            return TestResult(TestResult.ABORTED, seed, test_input)

        elapsed = time.perf_counter() - start
        log_text = "\n".join(transcript)
        sol_err = p_sol.stderr.read() if p_sol.stderr else ""
        int_err = p_int.stderr.read() if p_int.stderr else ""

        if timed_out:
            return TestResult(TestResult.TLE, seed, test_input, sol_out=log_text, sol_time=elapsed,
                              error_msg=f"Interactive test timed out (> {timeout_val:.1f}s) - did you forget cout.flush() or endl?")

        int_code = p_int.returncode
        sol_code = p_sol.returncode

        if int_code < 0 or int_code >= 3:
            return TestResult(TestResult.RTE, seed, test_input, sol_out=log_text,
                              error_msg=f"INTERACTOR CRASHED with {format_exit_code(int_code)}:\n{int_err.strip()}")
        if int_code != 0:
            msg = f"Interactor rejected solution (exit code {int_code})"
            if int_err.strip():
                msg += f": {int_err.strip()}"
            return TestResult(TestResult.WA, seed, test_input, sol_out=log_text, sol_time=elapsed, error_msg=msg)

        if sol_code != 0:
            err_msg = f"Solution crashed with {format_exit_code(sol_code)}"
            if sol_err.strip():
                err_msg += f"\nStderr:\n{sol_err.strip()}"
            return TestResult(TestResult.RTE, seed, test_input, sol_out=log_text, sol_err=sol_err,
                              sol_time=elapsed, error_msg=err_msg)

        return TestResult(TestResult.AC, seed, test_input, sol_out=log_text, sol_time=elapsed)

    def run_single_test(self, seed: int, test_input: Optional[str] = None,
                        custom_timeout: Optional[float] = None, ignore_stop: bool = False) -> TestResult:
        """Runs a single test case for a given seed or input."""
        if not ignore_stop and _STOP_EVENT.is_set():
            return TestResult(TestResult.ABORTED, seed, "")

        timeout_val = custom_timeout if custom_timeout is not None else self.timeout

        # 1. Generate test case if not provided
        if test_input is None:
            if not self.prog_gen:
                return TestResult(TestResult.RTE, seed, "", error_msg="No generator configured to produce input for seed.")
            gen_timeout = max(5.0, timeout_val * 2)
            ret, gen_out, gen_err, _, gen_tle = self.prog_gen.run(
                args=[str(seed)], timeout=gen_timeout
            )
            if not ignore_stop and _STOP_EVENT.is_set():
                return TestResult(TestResult.ABORTED, seed, "")
            if gen_tle:
                return TestResult(TestResult.RTE, seed, "", error_msg=f"Generator timed out (> {gen_timeout:.1f}s)")
            if ret != 0:
                return TestResult(TestResult.RTE, seed, "", error_msg=f"Generator crashed: {format_exit_code(ret)}\n{gen_err}")
            test_input = gen_out

        # Interactive Mode
        if self.prog_interactor:
            return self.run_interactive_test(seed, test_input, timeout_val, ignore_stop=ignore_stop)

        # 2. Run Solution
        sol_code, sol_out, sol_err, sol_time, sol_tle = self.prog_sol.run(
            stdin_text=test_input, timeout=timeout_val
        )
        if not ignore_stop and _STOP_EVENT.is_set():
            return TestResult(TestResult.ABORTED, seed, test_input)
        if sol_tle:
            return TestResult(TestResult.TLE, seed, test_input, sol_time=sol_time,
                              error_msg=f"Solution timed out (> {timeout_val:.1f}s)")
        if sol_code != 0:
            err_msg = f"Solution crashed with {format_exit_code(sol_code)}"
            if sol_err.strip():
                err_msg += f"\nStderr:\n{sol_err.strip()}"
            return TestResult(TestResult.RTE, seed, test_input, sol_out=sol_out, sol_err=sol_err,
                              sol_time=sol_time, error_msg=err_msg)

        # 3. Custom Checker validation (Special Judge)
        if self.prog_checker:
            brute_out = ""
            brute_time = 0.0
            if self.prog_brute:
                brute_timeout = max(10.0, timeout_val * 4)
                b_code, b_out, b_err, b_time, b_tle = self.prog_brute.run(
                    stdin_text=test_input, timeout=brute_timeout
                )
                if not ignore_stop and _STOP_EVENT.is_set():
                    return TestResult(TestResult.ABORTED, seed, test_input)
                if b_tle:
                    return TestResult(TestResult.RTE, seed, test_input,
                                      error_msg=f"Brute-force timed out (> {brute_timeout:.1f}s). Make constraints smaller in generator!")
                if b_code != 0:
                    err_msg = f"Brute force crashed with {format_exit_code(b_code)}"
                    if b_err.strip():
                        err_msg += f"\nStderr:\n{b_err.strip()}"
                    return TestResult(TestResult.RTE, seed, test_input, sol_out=sol_out,
                                      error_msg=err_msg)
                brute_out = b_out
                brute_time = b_time

            tid = threading.get_ident()
            in_file = self.stress_dir / f"chk_{seed}_{tid}_in.txt"
            sol_file = self.stress_dir / f"chk_{seed}_{tid}_sol.out"
            brute_file = self.stress_dir / f"chk_{seed}_{tid}_brute.out"
            in_file.write_text(test_input, encoding="utf-8", errors="replace")
            sol_file.write_text(sol_out, encoding="utf-8", errors="replace")
            brute_file.write_text(brute_out, encoding="utf-8", errors="replace")

            chk_timeout = max(5.0, timeout_val * 2)
            try:
                chk_code, chk_out, chk_err, _, chk_tle = self.prog_checker.run(
                    args=[str(in_file), str(sol_file), str(brute_file)],
                    stdin_text=f"{test_input}\n{sol_out}",
                    timeout=chk_timeout
                )
            finally:
                for f in (in_file, sol_file, brute_file):
                    if f.exists():
                        try:
                            f.unlink()
                        except Exception:
                            pass

            if not ignore_stop and _STOP_EVENT.is_set():
                return TestResult(TestResult.ABORTED, seed, test_input)
            if chk_tle:
                return TestResult(TestResult.RTE, seed, test_input, error_msg=f"Checker timed out (> {chk_timeout:.1f}s)")
            if chk_code < 0 or chk_code >= 3:
                err_text = chk_err.strip() or chk_out.strip()
                return TestResult(TestResult.RTE, seed, test_input, sol_out=sol_out, brute_out=brute_out,
                                  error_msg=f"CHECKER CRASHED with {format_exit_code(chk_code)}:\n{err_text}")
            if chk_code != 0:
                msg = f"Checker rejected solution (exit code {chk_code})"
                if chk_err.strip():
                    msg += f": {chk_err.strip()}"
                elif chk_out.strip():
                    msg += f": {chk_out.strip()}"
                return TestResult(TestResult.WA, seed, test_input, sol_out=sol_out, brute_out=brute_out,
                                  sol_time=sol_time, brute_time=brute_time, error_msg=msg)

            return TestResult(TestResult.AC, seed, test_input, sol_out=sol_out, brute_out=brute_out,
                              sol_time=sol_time, brute_time=brute_time)

        # 4. If in Hunt Mode (no brute and no checker), clean exit is AC
        if self.hunt_mode or not self.prog_brute:
            return TestResult(TestResult.AC, seed, test_input, sol_out=sol_out, sol_time=sol_time)

        # 5. Run Brute Force for standard comparison
        brute_timeout = max(10.0, timeout_val * 4)
        brute_code, brute_out, brute_err, brute_time, brute_tle = self.prog_brute.run(
            stdin_text=test_input, timeout=brute_timeout
        )
        if not ignore_stop and _STOP_EVENT.is_set():
            return TestResult(TestResult.ABORTED, seed, test_input)
        if brute_tle:
            return TestResult(TestResult.RTE, seed, test_input,
                              error_msg=f"Brute-force timed out (> {brute_timeout:.1f}s). Make constraints smaller in generator!")
        if brute_code != 0:
            err_msg = f"Brute force crashed with {format_exit_code(brute_code)}"
            if brute_err.strip():
                err_msg += f"\nStderr:\n{brute_err.strip()}"
            return TestResult(TestResult.RTE, seed, test_input, sol_out=sol_out, brute_out=brute_out,
                              error_msg=err_msg)

        # 6. Standard diff (token-based or float or exact)
        match, reason = compare_outputs(sol_out, brute_out, float_eps=self.float_eps, exact=self.exact)
        if not match:
            return TestResult(TestResult.WA, seed, test_input, sol_out=sol_out, brute_out=brute_out,
                              sol_time=sol_time, brute_time=brute_time, error_msg=reason)

        return TestResult(TestResult.AC, seed, test_input, sol_out=sol_out, brute_out=brute_out,
                          sol_time=sol_time, brute_time=brute_time)

    def save_failure(self, result: TestResult) -> None:
        """Saves failure files to input.txt and .stress/ artifacts."""
        root_input = self.root_dir / "input.txt"
        root_input.write_text(result.test_input, encoding="utf-8", errors="replace")

        (self.stress_dir / "failed_input.txt").write_text(result.test_input, encoding="utf-8", errors="replace")
        (self.stress_dir / "sol.out").write_text(result.sol_out, encoding="utf-8", errors="replace")
        (self.stress_dir / "brute.out").write_text(result.brute_out, encoding="utf-8", errors="replace")

    def print_failure(self, result: TestResult, test_num: int) -> None:
        self.save_failure(result)

        badge = {
            TestResult.WA: color(" WRONG ANSWER ", Colors.BG_RED + Colors.WHITE + Colors.BOLD),
            TestResult.TLE: color(" TIME LIMIT EXCEEDED ", Colors.BG_RED + Colors.WHITE + Colors.BOLD),
            TestResult.RTE: color(" RUNTIME ERROR ", Colors.BG_RED + Colors.WHITE + Colors.BOLD),
        }.get(result.status, color(" FAILED ", Colors.BG_RED + Colors.WHITE + Colors.BOLD))

        print(f"\n{badge} on Test #{test_num} (Seed: {result.seed})\n")
        print(color(f"Reason: {result.error_msg}", Colors.YELLOW + Colors.BOLD))

        if self.prog_interactor and result.sol_out.strip():
            print("\n" + color("--- Interactive Protocol Transcript ---", Colors.BOLD))
            t_lines = result.sol_out.strip().splitlines()
            for l in t_lines[:30]:
                print(l)
            if len(t_lines) > 30:
                print(color(f"... ({len(t_lines) - 30} more interaction lines saved to .stress/sol.out)", Colors.DIM))
        elif result.status == TestResult.WA and not self.prog_checker:
            print("\n" + color("--- Output Comparison ---", Colors.BOLD))
            print(format_side_by_side(result.sol_out, result.brute_out, float_eps=self.float_eps, exact=self.exact))
        elif result.status == TestResult.WA and self.prog_checker:
            print("\n" + color("--- Solution Output ---", Colors.BOLD))
            s_lines = result.sol_out.strip().splitlines()
            for l in s_lines[:20]:
                print(l)

        print("\n" + color("--- Input Preview ---", Colors.BOLD))
        lines = result.test_input.strip().splitlines()
        if len(lines) <= 25:
            print(result.test_input.strip())
        else:
            for l in lines[:20]:
                print(l)
            print(color(f"... ({len(lines) - 20} more lines saved to input.txt)", Colors.DIM))

        print(color("\n=> Saved failing test case to: input.txt", Colors.GREEN + Colors.BOLD))
        print(color(f"=> To re-run this exact test: python3 tools/stress/stress.py run {result.seed}", Colors.CYAN))

    def minimize_input(self, result: TestResult) -> str:
        """
        High-Performance Hierarchical Delta-Debugger (ddmin):
        1. Multi-testcase isolation: Isolates a single failing testcase out of T (fixed or variable lines).
        2. Multi-line block chunk-halving: Shrinks trees (N-1 lines), graphs (M lines), or queries (N lines).
        3. Array & String binary chunk-halving: Reduces N and elements in O(N log N) steps.
        4. Binary search on token magnitudes: Shrinks large integers down to the smallest failing value.
        5. Refreshes sol.out and brute.out to match the final minimized testcase.
        """
        print(color("\n[Minimizing testcase...]", Colors.MAGENTA + Colors.BOLD))
        current_input = result.test_input.strip()
        lines = [l.strip() for l in current_input.splitlines() if l.strip()]
        if not lines:
            return result.test_input

        initial_token_count = len(current_input.split())
        cand_timeout = min(0.8, max(0.25, self.timeout / 2))

        def test_candidate(cand_str: str) -> bool:
            cand_res = self.run_single_test(result.seed, test_input=cand_str,
                                            custom_timeout=cand_timeout, ignore_stop=True)
            if cand_res.status != result.status:
                return False
            if result.status == TestResult.WA and not self.prog_checker and not self.prog_interactor:
                if not cand_res.sol_out.strip() or not cand_res.brute_out.strip():
                    return False
            return True

        # Stage 1: Isolate single testcase if T > 1
        first_tokens = lines[0].split()
        if len(first_tokens) == 1 and first_tokens[0].isdigit():
            t_val = int(first_tokens[0])
            total_body_lines = len(lines) - 1
            if t_val > 1 and total_body_lines >= t_val:
                isolated = False
                # Case 1a: Equal lines per testcase
                if total_body_lines % t_val == 0:
                    lines_per_case = total_body_lines // t_val
                    for c_idx in range(t_val):
                        c_lines = lines[1 + c_idx * lines_per_case : 1 + (c_idx + 1) * lines_per_case]
                        cand = "1\n" + "\n".join(c_lines) + "\n"
                        if test_candidate(cand):
                            print(color(f"  ✓ Isolated 1 failing testcase out of {t_val}!", Colors.GREEN))
                            lines = ["1"] + c_lines
                            isolated = True
                            break
                # Case 1b: Variable lines per testcase - try shrinking T by removing prefix/suffix lines
                if not isolated:
                    for idx_start in range(1, len(lines)):
                        for length in range(1, min(15, len(lines) - idx_start + 1)):
                            c_lines = lines[idx_start : idx_start + length]
                            cand = "1\n" + "\n".join(c_lines) + "\n"
                            if test_candidate(cand):
                                print(color(f"  ✓ Isolated 1 failing variable-length testcase out of {t_val}!", Colors.GREEN))
                                lines = ["1"] + c_lines
                                isolated = True
                                break
                        if isolated:
                            break

        # Stage 2: Multi-line Block Chunk-Halving (e.g. N followed by N lines, or N M followed by M lines)
        if len(lines) >= 3:
            hdr_toks = lines[0].split()
            body = lines[1:]
            if all(t.lstrip('-').isdigit() for t in hdr_toks):
                # Check if body length matches hdr_toks[0] (e.g. N queries) or hdr_toks[1] (e.g. N M graph)
                count_tok_idx = -1
                if len(hdr_toks) >= 1 and int(hdr_toks[0]) == len(body) and len(body) > 1:
                    count_tok_idx = 0
                elif len(hdr_toks) >= 2 and int(hdr_toks[1]) == len(body) and len(body) > 1:
                    count_tok_idx = 1

                if count_tok_idx != -1:
                    chunk_size = len(body) // 2
                    while chunk_size >= 1:
                        improved = False
                        num_chunks = (len(body) + chunk_size - 1) // chunk_size
                        for c_i in range(num_chunks - 1, -1, -1):
                            start_idx = c_i * chunk_size
                            end_idx = min(len(body), start_idx + chunk_size)
                            if end_idx - start_idx == len(body):
                                continue
                            new_body = body[:start_idx] + body[end_idx:]
                            new_hdr = list(hdr_toks)
                            new_hdr[count_tok_idx] = str(len(new_body))
                            cand = " ".join(new_hdr) + "\n" + "\n".join(new_body) + "\n"
                            if test_candidate(cand):
                                body = new_body
                                hdr_toks = new_hdr
                                lines = [" ".join(hdr_toks)] + body
                                improved = True
                                print(color(f"  ✓ Binary chunk reduced line count to {len(body)}", Colors.GREEN))
                                break
                        if not improved:
                            chunk_size //= 2

        # Stage 3: Binary Chunk-Halving for Arrays & Strings (O(N log N))
        for i in range(len(lines)):
            i_toks = lines[i].split()
            # Standalone single-token string on line i (when not a number)
            if len(i_toks) == 1 and not i_toks[0].lstrip('-').isdigit() and len(i_toks[0]) > 1:
                # Check if previous line is length header
                has_len_hdr = (i > 0 and len(lines[i-1].split()) == 1 and
                               lines[i-1].split()[0].isdigit() and int(lines[i-1].split()[0]) == len(i_toks[0]))
                s_val = i_toks[0]
                chunk_size = len(s_val) // 2
                while chunk_size >= 1:
                    improved = False
                    num_chunks = (len(s_val) + chunk_size - 1) // chunk_size
                    for c_i in range(num_chunks - 1, -1, -1):
                        start_idx = c_i * chunk_size
                        end_idx = min(len(s_val), start_idx + chunk_size)
                        if end_idx - start_idx == len(s_val):
                            continue
                        new_s = s_val[:start_idx] + s_val[end_idx:]
                        new_lines = list(lines)
                        if has_len_hdr:
                            new_lines[i-1] = str(len(new_s))
                        new_lines[i] = new_s
                        cand = "\n".join(new_lines) + "\n"
                        if test_candidate(cand):
                            s_val = new_s
                            lines = new_lines
                            improved = True
                            print(color(f"  ✓ Binary chunk reduced string length to {len(s_val)}", Colors.GREEN))
                            break
                    if not improved:
                        chunk_size //= 2

            # Header line (N or N K) followed by array of N tokens on line i+1
            if i + 1 < len(lines) and len(i_toks) >= 1 and i_toks[0].isdigit():
                n_val = int(i_toks[0])
                arr_toks = lines[i+1].split()
                if n_val > 1 and len(arr_toks) == n_val:
                    chunk_size = len(arr_toks) // 2
                    while chunk_size >= 1:
                        improved = False
                        num_chunks = (len(arr_toks) + chunk_size - 1) // chunk_size
                        for c_i in range(num_chunks - 1, -1, -1):
                            start_idx = c_i * chunk_size
                            end_idx = min(len(arr_toks), start_idx + chunk_size)
                            if end_idx - start_idx == len(arr_toks):
                                continue
                            new_toks = arr_toks[:start_idx] + arr_toks[end_idx:]
                            new_lines = list(lines)
                            hdr_copy = list(new_lines[i].split())
                            hdr_copy[0] = str(len(new_toks))
                            new_lines[i] = " ".join(hdr_copy)
                            new_lines[i+1] = " ".join(new_toks)
                            cand = "\n".join(new_lines) + "\n"
                            if test_candidate(cand):
                                arr_toks = new_toks
                                lines = new_lines
                                improved = True
                                print(color(f"  ✓ Binary chunk reduced array size to {len(arr_toks)}", Colors.GREEN))
                                break
                        if not improved:
                            chunk_size //= 2

        # Stage 4: Binary Search on Token Magnitudes (shrinks large integers to smallest failing value)
        tok_changed = False
        for line_idx in range(len(lines)):
            toks = lines[line_idx].split()
            for t_i in range(len(toks)):
                t_str = toks[t_i]
                try:
                    val = int(t_str)
                    if abs(val) > 1:
                        # First try small base constants
                        settled = False
                        for target in [0, 1, -1]:
                            if target == val:
                                continue
                            test_toks = list(toks)
                            test_toks[t_i] = str(target)
                            new_lines = list(lines)
                            new_lines[line_idx] = " ".join(test_toks)
                            if test_candidate("\n".join(new_lines) + "\n"):
                                toks[t_i] = str(target)
                                lines = new_lines
                                val = target
                                tok_changed = True
                                settled = True
                                break
                        # If 0/1/-1 didn't work, binary search magnitude between 2 and |val|
                        if not settled and abs(val) > 2:
                            sign = 1 if val > 0 else -1
                            low, high = 2, abs(val) - 1
                            best_mag = abs(val)
                            steps = 0
                            while low <= high and steps < 12:
                                steps += 1
                                mid = (low + high) // 2
                                target = sign * mid
                                test_toks = list(toks)
                                test_toks[t_i] = str(target)
                                new_lines = list(lines)
                                new_lines[line_idx] = " ".join(test_toks)
                                if test_candidate("\n".join(new_lines) + "\n"):
                                    best_mag = mid
                                    toks[t_i] = str(target)
                                    lines = new_lines
                                    tok_changed = True
                                    high = mid - 1
                                else:
                                    low = mid + 1
                except ValueError:
                    pass
        if tok_changed:
            print(color("  ✓ Minimized integer magnitudes", Colors.GREEN))

        final_input = "\n".join(lines) + "\n"
        final_token_count = len(final_input.split())
        if final_token_count < initial_token_count or final_input.strip() != current_input.strip():
            print(color(f"  ✓ Successfully minimized input (tokens: {initial_token_count} -> {final_token_count})!", Colors.GREEN + Colors.BOLD))
            # Re-run on final minimized input so sol.out and brute.out reflect the shrunk testcase!
            final_res = self.run_single_test(result.seed, test_input=final_input, ignore_stop=True)
            result.test_input = final_input
            if final_res.status == result.status:
                result.sol_out = final_res.sol_out
                result.brute_out = final_res.brute_out
                result.error_msg = final_res.error_msg
            self.save_failure(result)
            print("\n" + color("--- Minimized Input ---", Colors.BOLD))
            print(final_input.strip())
            if result.status == TestResult.WA and not self.prog_checker and not self.prog_interactor:
                print("\n" + color("--- Minimized Output Comparison ---", Colors.BOLD))
                print(format_side_by_side(result.sol_out, result.brute_out, float_eps=self.float_eps, exact=self.exact))
        else:
            print(color("  Input is already minimal.", Colors.DIM))

        return final_input


def create_starter_templates(force: bool = False) -> None:
    """Generates modern starter templates for a fresh problem."""
    files = {
        "sol.cpp": """#include <bits/stdc++.h>
using namespace std;

void solve() {
    int n;
    if (!(cin >> n)) return;
    vector<int> a(n);
    for (int i = 0; i < n; ++i) cin >> a[i];

    // TODO: Write your optimized solution here
    long long ans = 0;
    for (int x : a) ans += x;
    cout << ans << "\\n";
}

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);

    int t = 1;
    // cin >> t;
    while (t--) {
        solve();
    }
    return 0;
}
""",
        "brute.cpp": """#include <bits/stdc++.h>
using namespace std;

void solve() {
    int n;
    if (!(cin >> n)) return;
    vector<int> a(n);
    for (int i = 0; i < n; ++i) cin >> a[i];

    // TODO: Write your simple brute-force / naive solution here
    long long ans = 0;
    for (int i = 0; i < n; ++i) {
        ans += a[i];
    }
    cout << ans << "\\n";
}

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);

    int t = 1;
    // cin >> t;
    while (t--) {
        solve();
    }
    return 0;
}
""",
        "gen.cpp": """/*
 ==============================================================================
 🚀 STRESS TESTER QUICK-GUIDE & CLI COMMANDS
 ==============================================================================
 Run on Linux/Windows: python3 tools/stress/stress.py [arguments]

 ⚡ COMMON RUN COMMANDS:
   python3 tools/stress/stress.py                     # Run continuously until you stop with Ctrl+C (or find a bug!)
   python3 tools/stress/stress.py --time 10s          # Run for 10 seconds (or e.g. 5s, 30s, 1m)
   python3 tools/stress/stress.py -n 500              # Run exactly 500 tests
   python3 tools/stress/stress.py -j auto             # Blazing fast multi-threading across all CPU cores
   python3 tools/stress/stress.py --shrink            # Auto-minimize failing testcase on WA / TLE / RTE
   python3 tools/stress/stress.py --hunt              # Hunt for crashes (SIGSEGV/assert) or TLE (no brute needed)
   python3 tools/stress/stress.py --sanitize          # Compile sol.cpp with ASan + UBSan (catches out-of-bounds/UB)
   python3 tools/stress/stress.py --float 1e-6        # Compare float answers within epsilon tolerance
   python3 tools/stress/stress.py -c checker.cpp      # Special judge validator for multiple valid answers
   python3 tools/stress/stress.py -i interactor.cpp   # Test interactive problems (bidirectional pipes + transcript)
   python3 tools/stress/stress.py run <seed/file>     # Re-run a specific seed (e.g. 42) or input.txt
   python3 tools/stress/stress.py new                 # Reset templates for a new problem
   python3 tools/stress/stress.py clean               # Clean build cache

 ==============================================================================
 🎲 GENERATOR SHORTCUTS (Copy or uncomment whatever you need!)
 ==============================================================================

 📌 1. NUMBERS, INTERVALS & POINTS:
    int n = rnd.next(1, 100);              // Random integer in [1, 100]
    long long x = rnd.next(1LL, 1e18);     // Random 64-bit integer
    double d = rnd.real(0.0, 1.0);         // Random double in [0.0, 1.0]
    bool b = rnd.prob(0.5);                // True with 50% probability
    int val = rnd.choice({0, 1, -1, INT_MAX, INT_MIN}); // Test edge cases!
    auto [L, R] = rnd.interval(1, n);      // Random interval [L, R] with 1 <= L <= R <= n
    auto segs = rnd.intervals(q, 1, n);    // Vector of q random intervals [L_i, R_i]
    auto pts = rnd.points(n, -10, 10, -10, 10); // n unique 2D points (x, y)

 📌 2. ARRAYS, PARTITIONS & PERMUTATIONS:
    auto a = rnd.array(n, 1, 100);         // Array of n numbers in [1, 100]
    auto p = rnd.perm(n, 1);               // 1-indexed permutation of 1..n
    auto d = rnd.distinct(n, 1, 100);      // n distinct numbers in [1, 100]
    auto s = rnd.partition(sum, n, 1);     // Uniform Stars-and-Bars partition summing to sum
    cout << a << "\\n";                    // Automatically prints space-separated!

 📌 3. STRINGS & BRACKETS:
    string s = rnd.string(n, "()[]");      // Random string containing only '(', ')', '[', ']'
    string s = rnd.string(n, 'a', 'z');    // Random lowercase string
    string s = rnd.string(n, "01");        // Binary string
    string b = rnd.rbs(n);                 // Uniform balanced bracket sequence of length 2*n
    string p = rnd.palindrome(n, "01");    // Palindrome string from charset or 'a'..'z'

 📌 4. TREES (n vertices, 1-indexed edges):
    auto edges = rnd.tree(n);              // Random tree
    // Test ALL tree shapes automatically across runs (Prufer, Bamboo, Star, Binary, Caterpillar):
    // auto edges = rnd.tree(n, 1, cputil::TreeType::Any);
    // Specific edge case tree types:
    // auto edges = rnd.tree(n, 1, cputil::TreeType::Prufer);      // Uniform Cayley tree O(N)
    // auto edges = rnd.tree(n, 1, cputil::TreeType::Bamboo);      // Line 1-2-3-...-n
    // auto edges = rnd.tree(n, 1, cputil::TreeType::Star);        // Star (node 1 to all)
    // auto edges = rnd.tree(n, 1, cputil::TreeType::Binary);      // Binary tree
    // auto edges = rnd.tree(n, 1, cputil::TreeType::Caterpillar); // Spine + leaves
    for (auto [u, v] : edges) cout << u << " " << v << "\\n";

 📌 5. GRAPHS, BIPARTITE & DAGs (n vertices, m edges):
    auto g = rnd.graph(n, m, false, true); // Undirected connected simple graph
    auto dg = rnd.graph(n, m, true, true); // Directed connected simple graph
    auto bip = rnd.bipartite(n1, n2, m);   // Bipartite graph with m edges
    auto dag = rnd.dag(n, m);              // Directed Acyclic Graph (DAG)
    // Weighted edges:
    auto w_edges = rnd.weighted_edges(edges, 1, 100); // (u, v, weight)
    for (auto [u, v, w] : w_edges) cout << u << " " << v << " " << w << "\\n";

 📌 6. MULTIPLE TEST CASES (T):
    int t = rnd.next(1, 5);
    cout << t << "\\n";
    while (t--) {
        // Generate each test case here
    }

 📌 7. CLASSIC SIMPLE SHORTCUTS:
    rand(1, 10);                           // Same as rnd.next(1, 10)
    num(1, 20, n);                         // Prints n random numbers in [1, 20]
    tree(n);                               // Prints a random tree of n nodes
 ==============================================================================
*/

#include "gen.hpp"
#include <iostream>
using namespace std;

int main(int argc, char* argv[]) {
    // Automatically seeds using steady clock, or seed passed by stress runner
    rnd.init(argc, argv);

    // Tip: Keep constraints small at first (n = 2..8) to catch simple edge cases!
    int n = rnd.next(2, 8);
    cout << n << "\\n";

    // Example: generate random array of n integers between 1 and 20
    auto a = rnd.array(n, 1, 20);
    cout << a << "\\n";

    return 0;
}
""",
        "checker.cpp": """#include <bits/stdc++.h>
using namespace std;

// Custom validator for problems with multiple valid answers or special constraints.
// Exit codes: 0 = AC, 1 or 2 = WA. (Exit code >= 3 or crashes indicate checker error).
int main(int argc, char* argv[]) {
    // argv[1]: input_file
    // argv[2]: sol_output_file
    // argv[3]: brute_output_file (if available)
    if (argc < 3) return 0;

    ifstream fin(argv[1]);
    ifstream fsol(argv[2]);

    int n;
    fin >> n;
    // Read solution output and validate constraints
    int user_ans;
    if (!(fsol >> user_ans)) {
        cerr << "Checker WA: Solution produced no output\\n";
        return 1;
    }

    // Return 0 if AC, 1 if WA
    return 0;
}
"""
    }

    # When invoked from workspace root (e.g. `python3 tools/stress/stress.py new`),
    # keep starter templates inside tools/stress/ instead of cluttering repo root.
    cwd = Path.cwd().resolve()
    target_dir = SCRIPT_DIR if (cwd / "tools" / "stress").resolve() == SCRIPT_DIR else cwd
    for name, content in files.items():
        p = target_dir / name
        if not p.exists() or force:
            p.write_text(content, encoding="utf-8", errors="replace")
            print(color(f"  ✓ Created {p.relative_to(cwd) if cwd in p.parents else name}", Colors.GREEN))
        else:
            print(color(f"  - {name} already exists (skipping)", Colors.DIM))


def parse_duration(d_str: Optional[str]) -> Optional[float]:
    if not d_str:
        return None
    d_str = d_str.strip().lower()
    try:
        if d_str.endswith('s'):
            return float(d_str[:-1])
        if d_str.endswith('m'):
            return float(d_str[:-1]) * 60.0
        if d_str.endswith('h'):
            return float(d_str[:-1]) * 3600.0
        return float(d_str)
    except ValueError:
        print(color(f"Error: Invalid duration format '{d_str}'. Use e.g. '10s', '30', '1m'.", Colors.RED))
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ultimate Cross-Platform CP Stress Tester",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  python3 tools/stress/stress.py                        # Run indefinitely until failure or Ctrl+C
  python3 tools/stress/stress.py -n 5000 -j auto        # Run 5,000 tests in parallel across all CPU cores
  python3 tools/stress/stress.py --time 10s             # Run for 10 seconds
  python3 tools/stress/stress.py --hunt                 # Hunt for RTE / TLE without brute force
  python3 tools/stress/stress.py --shrink               # Auto-minimize failing testcase on WA / RTE / TLE
  python3 tools/stress/stress.py -i interactor.cpp      # Test interactive problem with transcript logging
  python3 tools/stress/stress.py run 42                 # Reproduce test with seed 42
  python3 tools/stress/stress.py run input.txt          # Run current sol.cpp and brute.cpp on input.txt
  python3 tools/stress/stress.py new                    # Create starter templates for a new problem
  python3 tools/stress/stress.py clean                  # Clean build artifacts
"""
    )

    parser.add_argument("command", nargs="?", default="test",
                        choices=["test", "run", "new", "clean"],
                        help="Action to perform: 'test' (default), 'run', 'new', 'clean'")
    parser.add_argument("target", nargs="?", default=None,
                        help="Seed integer or input file for 'run' command")

    parser.add_argument("-n", "--tests", type=int, default=0,
                        help="Number of tests to run (default: 0 = infinite until failure or Ctrl+C)")
    parser.add_argument("-d", "-D", "--time", "--duration", dest="duration", type=str, default=None,
                        help="Run for a specific duration (e.g. '10s', '30', '1m') then stop")
    parser.add_argument("-t", "--timeout", type=float, default=2.0,
                        help="Per-test timeout in seconds for solution (default: 2.0s)")
    parser.add_argument("-j", "--threads", default="1",
                        help="Number of threads: 1 (default) or 'auto' or integer N")
    parser.add_argument("-s", "--sol", type=str, default=None,
                        help="Solution file (default: auto-detect sol.cpp or code.cpp)")
    parser.add_argument("-b", "--brute", type=str, default=None,
                        help="Brute force file (default: auto-detect brute.cpp)")
    parser.add_argument("-g", "--gen", type=str, default=None,
                        help="Generator file (default: auto-detect gen.cpp or CaseGen.cpp)")
    parser.add_argument("-c", "--checker", type=str, default=None,
                        help="Custom checker file (optional, for multiple valid answers)")
    parser.add_argument("-i", "--interactor", type=str, default=None,
                        help="Interactor program for interactive problems")
    parser.add_argument("--hunt", "--crash", dest="hunt", action="store_true",
                        help="Hunt mode: test sol against generator for TLE/RTE only (no brute)")
    parser.add_argument("--float", dest="float_eps", type=float, default=None,
                        help="Compare floats with given epsilon tolerance (e.g. 1e-6)")
    parser.add_argument("--exact", action="store_true",
                        help="Strict exact string comparison (including whitespace/newlines)")
    parser.add_argument("--sanitize", action="store_true",
                        help="Compile C++ solution with AddressSanitizer & UndefinedBehaviorSanitizer")
    parser.add_argument("--shrink", "--minimize", dest="shrink", action="store_true",
                        help="Automatically shrink failing testcase using delta-debugging")
    parser.add_argument("--seed", type=int, default=1,
                        help="Starting seed value (default: 1)")
    parser.add_argument("-f", "--force", action="store_true",
                        help="Overwrite existing starter files when running 'new'")

    args = parser.parse_args()

    # Subcommand: new
    if args.command == "new":
        print(color("\n=== Initializing New Problem Templates ===", Colors.BOLD + Colors.BLUE))
        create_starter_templates(force=args.force)
        print(color("Done! Edit sol.cpp, brute.cpp, and gen.cpp, then run 'python3 stress.py'\n", Colors.GREEN))
        return

    # Subcommand: clean
    if args.command == "clean":
        import shutil
        cleaned = False
        stress_dir = Path(".stress")
        if stress_dir.exists():
            shutil.rmtree(stress_dir)
            cleaned = True
        temp_bin = _workspace_temp_bin(Path.cwd())
        if temp_bin.exists():
            shutil.rmtree(temp_bin)
            cleaned = True
        if cleaned:
            print(color("Cleaned .stress/ and temporary build binaries.", Colors.GREEN))
        else:
            print("Already clean.")
        return

    # Resolve & validate files
    def _require_exists(path_str: str, label: str) -> Path:
        p = Path(path_str)
        if not p.is_file():
            print(color(f"Error: {label} file not found: {path_str}", Colors.RED + Colors.BOLD))
            sys.exit(1)
        return p

    sol_file = _require_exists(args.sol, "Solution") if args.sol else auto_detect_file(["sol.cpp", "code.cpp", "sol.py", "sol.java"])
    if not sol_file:
        print(color("Error: Solution file not found! Provide --sol or create sol.cpp / code.cpp", Colors.RED + Colors.BOLD))
        sys.exit(1)

    gen_file = _require_exists(args.gen, "Generator") if args.gen else auto_detect_file(["gen.cpp", "CaseGen.cpp", "gen.py"])
    if not gen_file and args.command != "run":
        print(color("Error: Generator file not found! Provide --gen or create gen.cpp / CaseGen.cpp", Colors.RED + Colors.BOLD))
        sys.exit(1)

    interactor_file = _require_exists(args.interactor, "Interactor") if args.interactor else None
    checker_file = None
    brute_file = None

    if not interactor_file:
        if args.checker:
            checker_file = _require_exists(args.checker, "Checker")
            if args.brute:
                brute_file = _require_exists(args.brute, "Brute force")
        else:
            if not args.hunt:
                brute_file = _require_exists(args.brute, "Brute force") if args.brute else auto_detect_file(["brute.cpp", "brute.py", "brute.java"])
                if not brute_file:
                    checker_file = auto_detect_file(["checker.cpp"])
                    if not checker_file and args.command != "run":
                        print(color("Note: No brute.cpp or checker.cpp found. Enabling --hunt mode (checking for crashes & TLE).", Colors.YELLOW))
                        args.hunt = True

    # For 'run <file>', avoid compiling gen.cpp when running directly on an existing input file
    run_target = (args.target or "input.txt") if args.command == "run" else None
    run_uses_file = bool(run_target and Path(run_target).is_file())
    if args.command == "run" and not run_uses_file and not gen_file:
        try:
            int(run_target)
        except (TypeError, ValueError):
            print(color(f"Error: Target '{run_target}' is neither an existing file nor an integer seed.", Colors.RED))
            sys.exit(1)
        print(color("Error: Generator file not found! Provide --gen or create gen.cpp to reproduce by seed.", Colors.RED + Colors.BOLD))
        sys.exit(1)

    runner = StressRunner(
        sol_path=sol_file,
        brute_path=brute_file,
        gen_path=None if run_uses_file else gen_file,
        checker_path=checker_file,
        interactor_path=interactor_file,
        timeout=args.timeout,
        float_eps=args.float_eps,
        exact=args.exact,
        sanitize=args.sanitize,
        hunt_mode=args.hunt
    )

    runner.compile_all()

    # Subcommand: run (single test execution)
    if args.command == "run":
        target = args.target or "input.txt"
        print(color(f"=== Running Single Test: {target} ===", Colors.BOLD + Colors.BLUE))
        if Path(target).is_file():
            test_content = Path(target).read_text(encoding="utf-8", errors="replace")
            res = runner.run_single_test(seed=0, test_input=test_content, ignore_stop=True)
        else:
            try:
                seed = int(target)
                res = runner.run_single_test(seed=seed, ignore_stop=True)
            except ValueError:
                print(color(f"Error: Target '{target}' is neither an existing file nor an integer seed.", Colors.RED))
                sys.exit(1)

        if res.status == TestResult.AC:
            print(color("✓ Test Passed! Outputs match.", Colors.GREEN + Colors.BOLD))
            print(f"Solution time: {res.sol_time * 1000:.1f}ms")
            if res.brute_out:
                print(f"Brute time:    {res.brute_time * 1000:.1f}ms")
            print("\n" + color("--- Output ---", Colors.BOLD))
            print(res.sol_out.strip())
        else:
            runner.print_failure(res, 1)
            sys.exit(1)
        return

    # Thread count resolution
    if str(args.threads).lower() == "auto":
        thread_count = os.cpu_count() or 4
    else:
        try:
            thread_count = max(1, int(args.threads))
        except ValueError:
            thread_count = 1

    max_duration = parse_duration(args.duration)

    if interactor_file:
        mode_desc = f"Interactive Mode ({sol_file.name} <-> {interactor_file.name})"
    elif args.hunt:
        mode_desc = "Hunt Mode (crashes & TLE)"
    elif checker_file:
        mode_desc = f"Checker Mode ({checker_file.name})"
    else:
        mode_desc = f"Compare Mode ({sol_file.name} vs {brute_file.name})"

    print(color(f"Testing Mode: {mode_desc}", Colors.BOLD))
    print(color(f"Generator:    {gen_file.name}", Colors.BOLD))
    limit_info = []
    if args.tests > 0:
        limit_info.append(f"Tests: {args.tests}")
    else:
        limit_info.append("Tests: Infinite (Ctrl+C to stop)")
    if max_duration:
        limit_info.append(f"Duration: {max_duration:.1f}s")

    print(color(f"Timeout:      {args.timeout:.1f}s | Threads: {thread_count} | {' | '.join(limit_info)}\n", Colors.DIM))

    total_tests = args.tests if args.tests > 0 else 10**9
    start_time = time.perf_counter()
    passed_count = 0
    start_seed = args.seed
    interrupted = False
    duration_reached = False

    # Runtime telemetry tracking
    max_sol_time = 0.0
    max_sol_seed = start_seed
    total_sol_time = 0.0

    def record_telemetry(r: TestResult) -> None:
        nonlocal max_sol_time, max_sol_seed, total_sol_time
        total_sol_time += r.sol_time
        if r.sol_time > max_sol_time:
            max_sol_time = r.sol_time
            max_sol_seed = r.seed

    try:
        if thread_count == 1:
            # Sequential execution with live progress counter
            for i in range(1, total_tests + 1):
                if max_duration and (time.perf_counter() - start_time) >= max_duration:
                    duration_reached = True
                    break

                cur_seed = start_seed + i - 1
                res = runner.run_single_test(cur_seed)

                if res.status == TestResult.ABORTED:
                    break
                if res.status != TestResult.AC:
                    runner.print_failure(res, i)
                    if args.shrink:
                        runner.minimize_input(res)
                    sys.exit(1)

                passed_count += 1
                record_telemetry(res)
                if passed_count % 10 == 0 or passed_count <= 20:
                    timing_info = f"sol: {res.sol_time * 1000:.1f}ms | max: {max_sol_time * 1000:.1f}ms"
                    if res.brute_time > 0:
                        timing_info += f" | brute: {res.brute_time * 1000:.1f}ms"
                    sys.stdout.write(f"\r{color('✓', Colors.GREEN)} Passed {passed_count} tests ({timing_info})    ")
                    sys.stdout.flush()

        else:
            # Continuous sliding-window multi-threaded execution
            import concurrent.futures
            print(color(f"Running multi-threaded on {thread_count} cores...", Colors.CYAN))
            executor = concurrent.futures.ThreadPoolExecutor(max_workers=thread_count)
            try:
                futures = {}
                next_idx = 1
                pool_cap = thread_count * 2

                # Prime worker queue
                while next_idx <= min(total_tests, pool_cap):
                    cur_seed = start_seed + next_idx - 1
                    fut = executor.submit(runner.run_single_test, cur_seed)
                    futures[fut] = (next_idx, cur_seed)
                    next_idx += 1

                while futures:
                    if max_duration and (time.perf_counter() - start_time) >= max_duration:
                        duration_reached = True
                        kill_all_active_procs()
                        break

                    done, _ = concurrent.futures.wait(futures.keys(), timeout=0.2,
                                                      return_when=concurrent.futures.FIRST_COMPLETED)
                    if not done:
                        continue

                    for fut in done:
                        idx, cur_seed = futures.pop(fut)
                        res = fut.result()
                        if res.status == TestResult.ABORTED:
                            continue
                        if res.status != TestResult.AC:
                            kill_all_active_procs()
                            executor.shutdown(wait=False, cancel_futures=True)
                            runner.print_failure(res, idx)
                            if args.shrink:
                                runner.minimize_input(res)
                            sys.exit(1)

                        passed_count += 1
                        record_telemetry(res)
                        # Replenish queue immediately
                        if next_idx <= total_tests and not (max_duration and (time.perf_counter() - start_time) >= max_duration):
                            next_seed = start_seed + next_idx - 1
                            new_fut = executor.submit(runner.run_single_test, next_seed)
                            futures[new_fut] = (next_idx, next_seed)
                            next_idx += 1

                    elapsed = time.perf_counter() - start_time
                    rate = passed_count / max(0.001, elapsed)
                    sys.stdout.write(
                        f"\r{color('✓', Colors.GREEN)} Passed {passed_count} tests "
                        f"({rate:.0f} tests/sec | max sol: {max_sol_time * 1000:.1f}ms)    "
                    )
                    sys.stdout.flush()

            finally:
                kill_all_active_procs()
                executor.shutdown(wait=False, cancel_futures=True)

    except KeyboardInterrupt:
        interrupted = True
        kill_all_active_procs()

    elapsed = time.perf_counter() - start_time
    rate_str = f"({passed_count / max(0.001, elapsed):.0f} tests/sec)"

    if interrupted:
        print(f"\n\n{color('STOPPED BY USER (Ctrl+C)', Colors.YELLOW + Colors.BOLD)} Tested {passed_count} cases in {elapsed:.2f}s with NO failures found! {rate_str}")
    elif duration_reached:
        print(f"\n\n{color('DURATION REACHED!', Colors.GREEN + Colors.BOLD)} Tested {passed_count} cases in {elapsed:.2f}s with NO failures found! {rate_str}")
    else:
        print(f"\n\n{color('ALL TESTS PASSED!', Colors.GREEN + Colors.BOLD)} Completed all {passed_count} tests in {elapsed:.2f}s {rate_str}")

    if passed_count > 0:
        avg_ms = (total_sol_time / passed_count) * 1000
        max_ms = max_sol_time * 1000
        print(color(f"Sol Performance: avg {avg_ms:.2f}ms | slowest {max_ms:.2f}ms (on Seed: {max_sol_seed})\n", Colors.CYAN))
    else:
        print()

if __name__ == "__main__":
    main()
