"""
Local workspace context, pre-submit mistake guards, archive/CF enrichment,
and balanced terminal rendering helpers for cp_submit.
"""

import hashlib
import json
import os
import re
import sys
from datetime import datetime


LABEL_WIDTH = 9
LOCAL_MACRO_NAMES = {"LOCAL", "_LOCAL", "DEBUG", "_DEBUG", "CP_LOCAL"}
SCRATCH_FILENAMES = {
    "template.cpp",
    "brute.cpp",
    "gen.cpp",
    "sol.cpp",
    "checker.cpp",
    "interactor.cpp",
    "test.cpp",
    "test.c",
    "exp.c",
}


def enable_windows_console():
    """Enable ANSI VT colors and UTF-8 stdio on Windows terminals."""
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            for handle_id in (-11, -12):  # STD_OUTPUT_HANDLE, STD_ERROR_HANDLE
                handle = kernel32.GetStdHandle(handle_id)
                if handle:
                    mode = ctypes.c_ulong()
                    if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                        kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        except Exception:
            pass
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def copy_to_clipboard(text):
    """Copy text to the system clipboard using available OS utilities."""
    if os.environ.get("CP_SUBMIT_NO_CLIPBOARD") == "1":
        return True, "skipped"

    import shutil
    import subprocess

    data = str(text or "").encode("utf-8")
    if os.name == "nt":
        candidates = []
        if shutil.which("powershell"):
            candidates.append(
                (
                    "powershell",
                    [
                        "powershell",
                        "-NoProfile",
                        "-Command",
                        "[Console]::InputEncoding=[System.Text.Encoding]::UTF8; Set-Clipboard -Value ([Console]::In.ReadToEnd())",
                    ],
                )
            )
        candidates.append(("clip", ["clip"]))
    else:
        candidates = []
        if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy"):
            candidates.append(("wl-copy", ["wl-copy"]))
        if shutil.which("xclip"):
            candidates.append(("xclip", ["xclip", "-selection", "clipboard"]))
        if shutil.which("xsel"):
            candidates.append(("xsel", ["xsel", "--clipboard", "--input"]))
        if shutil.which("pbcopy"):
            candidates.append(("pbcopy", ["pbcopy"]))
        if not os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy"):
            candidates.append(("wl-copy", ["wl-copy"]))

    for tool_name, cmd in candidates:
        try:
            proc = subprocess.run(
                cmd,
                input=data,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
                check=False,
            )
            if proc.returncode == 0:
                return True, tool_name
        except Exception:
            continue
    return False, ""


def source_sha256(code):
    """Return a normalized SHA-256 hex digest ignoring CRLF and trailing whitespace."""
    normalized = str(code or "").replace("\r\n", "\n").rstrip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def strip_cpp_comments_and_strings(code):
    """Blank C/C++ comments and string/char literals while preserving newlines."""
    out = []
    i = 0
    n = len(code)
    while i < n:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""

        if ch == "/" and nxt == "/":
            i += 2
            while i < n and code[i] != "\n":
                i += 1
            continue

        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (code[i] == "*" and code[i + 1] == "/"):
                if code[i] == "\n":
                    out.append("\n")
                i += 1
            i += 2
            continue

        if ch == "R" and nxt == '"':
            j = i + 2
            delim_chars = []
            while j < n and code[j] not in ("(", "\n") and len(delim_chars) <= 16:
                delim_chars.append(code[j])
                j += 1
            if j < n and code[j] == "(":
                end_marker = ")" + "".join(delim_chars) + '"'
                close_idx = code.find(end_marker, j + 1)
                if close_idx != -1:
                    for k in range(i, close_idx + len(end_marker)):
                        if code[k] == "\n":
                            out.append("\n")
                    out.append('""')
                    i = close_idx + len(end_marker)
                    continue

        if ch in ('"', "'"):
            # C++14 digit separator inside numeric literals (e.g. 1'000'000) is not a char literal
            if (
                ch == "'"
                and i > 0
                and code[i - 1].isdigit()
                and not (i >= 2 and code[i - 2 : i] == "u8")
                and nxt.isalnum()
            ):
                out.append(ch)
                i += 1
                continue
            quote = ch
            out.append(quote)
            i += 1
            while i < n:
                c = code[i]
                if c == "\\":
                    if i + 1 < n and code[i + 1] == "\n":
                        out.append("\n")
                    i += 2
                    continue
                if c == quote:
                    out.append(quote)
                    i += 1
                    break
                if c == "\n":
                    out.append("\n")
                    i += 1
                    break
                i += 1
            continue

        out.append(ch)
        i += 1
    return "".join(out)


def _eval_local_condition(directive, expr):
    """Classify whether a #if/#ifdef/#ifndef/#elif condition implies local-only code."""
    cleaned = re.sub(r"\s+", " ", expr or "").strip()
    if directive == "ifdef":
        token = cleaned.split()[0] if cleaned else ""
        if token in LOCAL_MACRO_NAMES:
            return "local"
        if token == "ONLINE_JUDGE":
            return "online_judge"
        return "other"

    if directive == "ifndef":
        token = cleaned.split()[0] if cleaned else ""
        if token == "ONLINE_JUDGE":
            return "local"
        return "other"

    if re.search(r"!\s*defined\s*(?:\(\s*ONLINE_JUDGE\s*\)|\bONLINE_JUDGE\b)", cleaned):
        return "local"
    for macro in LOCAL_MACRO_NAMES:
        if re.search(rf"\bdefined\s*(?:\(\s*{macro}\s*\)|\b{macro}\b)", cleaned) or re.fullmatch(
            rf"(?:\(\s*)?{macro}(?:\s*\))?", cleaned
        ):
            return "local"
    if re.search(r"(?<!\S)defined\s*(?:\(\s*ONLINE_JUDGE\s*\)|\bONLINE_JUDGE\b)", cleaned):
        return "online_judge"
    return "other"


def has_unguarded_freopen(code):
    """
    Check if freopen(...) appears outside a local-only preprocessor guard
    such as #ifndef ONLINE_JUDGE, #ifdef LOCAL, or #else of #ifdef ONLINE_JUDGE.
    Returns (True, line_number) or (False, None).
    """
    sanitized = strip_cpp_comments_and_strings(code)
    stack = []

    for lineno, raw_line in enumerate(sanitized.splitlines(), start=1):
        stripped = raw_line.strip()
        if stripped.startswith("#"):
            m = re.match(r"^#\s*(ifdef|ifndef|if|elif|else|endif)\b(.*)$", stripped)
            if m:
                directive = m.group(1)
                rest = m.group(2).strip()
                if directive in ("if", "ifdef", "ifndef"):
                    kind = _eval_local_condition(directive, rest)
                    stack.append({"kind": kind, "local": kind == "local"})
                elif directive == "elif" and stack:
                    top = stack[-1]
                    kind = _eval_local_condition("elif", rest)
                    top["local"] = kind == "local" or (top["kind"] == "online_judge" and kind == "other")
                elif directive == "else" and stack:
                    top = stack[-1]
                    top["local"] = top["kind"] == "online_judge"
                elif directive == "endif" and stack:
                    stack.pop()
            continue

        if re.search(r"\bfreopen\s*\(", raw_line):
            if not any(frame["local"] for frame in stack):
                return True, lineno

    return False, None


LOCAL_DEBUG_MACROS = (
    "dbg",
    "dbg_guard",
    "dbg_arr",
    "dbg_grid",
    "dbg_tree",
    "dbg_bits",
    "dbg_fn",
    "DBG_STRUCT",
)


def find_unstubbed_debug_macros(code):
    """
    When a file includes local "debug.h", check if any local debug macro
    (e.g. dbg_grid, dbg_tree, dbg_fn, dbg_guard) is called outside a local-only
    #ifdef guard without a matching non-local #define stub (which would CE on OJ).
    Returns a list of (macro_name, first_line_number) tuples.
    """
    if not re.search(r'#\s*include\s*[<"]debug\.h[>"]', code or ""):
        return []

    sanitized = strip_cpp_comments_and_strings(code)
    stack = []
    oj_defined = set()
    used_non_local = {}
    macro_re = re.compile(r"\b(" + "|".join(LOCAL_DEBUG_MACROS) + r")\s*\(")

    for lineno, raw_line in enumerate(sanitized.splitlines(), start=1):
        stripped = raw_line.strip()
        in_local = any(frame["local"] for frame in stack)
        if stripped.startswith("#"):
            m = re.match(r"^#\s*(ifdef|ifndef|if|elif|else|endif)\b(.*)$", stripped)
            if m:
                directive = m.group(1)
                rest = m.group(2).strip()
                if directive in ("if", "ifdef", "ifndef"):
                    kind = _eval_local_condition(directive, rest)
                    stack.append({"kind": kind, "local": kind == "local"})
                elif directive == "elif" and stack:
                    top = stack[-1]
                    kind = _eval_local_condition("elif", rest)
                    top["local"] = kind == "local" or (top["kind"] == "online_judge" and kind == "other")
                elif directive == "else" and stack:
                    top = stack[-1]
                    top["local"] = top["kind"] == "online_judge"
                elif directive == "endif" and stack:
                    stack.pop()
                continue

            dm = re.match(r"^#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)\b", stripped)
            if dm and not in_local:
                oj_defined.add(dm.group(1))
            continue

        if not in_local:
            for match in macro_re.finditer(raw_line):
                name = match.group(1)
                if name not in used_non_local:
                    used_non_local[name] = lineno

    return [(name, ln) for name, ln in used_non_local.items() if name not in oj_defined]


def find_workspace_root(target_file_path):
    """Walk upwards from target file to locate workspace root cleanly."""
    cur = os.path.dirname(os.path.abspath(target_file_path))
    while True:
        if (
            os.path.exists(os.path.join(cur, "data", "submissions.json"))
            or os.path.exists(os.path.join(cur, "tools", "vjudge_db", "problems_database.sqlite"))
            or os.path.exists(os.path.join(cur, "data", "cf_cache.json"))
            or os.path.exists(os.path.join(cur, "MISSION.md"))
        ):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def format_limits(time_limit_ms, memory_limit_mb, interactive=False):
    """Format problem time/memory constraints cleanly."""
    parts = []
    if isinstance(time_limit_ms, (int, float)) and time_limit_ms > 0:
        sec = time_limit_ms / 1000.0
        sec_str = f"{int(sec)}s" if sec == int(sec) else f"{sec:.1f}s"
        parts.append(sec_str)
    if isinstance(memory_limit_mb, (int, float)) and memory_limit_mb > 0:
        mem_val = int(memory_limit_mb) if memory_limit_mb == int(memory_limit_mb) else memory_limit_mb
        parts.append(f"{mem_val} MB")
    if interactive:
        parts.append("Interactive")
    return "  |  ".join(parts)


def format_relative_age(seconds):
    """Format seconds elapsed into compact natural age (e.g., 42s, 14m, 2h, 3d)."""
    sec = max(0, int(seconds))
    if sec < 60:
        return f"{sec}s"
    if sec < 3600:
        return f"{sec // 60}m"
    if sec < 86400:
        h = sec // 3600
        m = (sec % 3600) // 60
        return f"{h}h {m}m" if m and h < 6 else f"{h}h"
    return f"{sec // 86400}d"


def _parse_iso_epoch(ts_str):
    if not ts_str:
        return None
    try:
        return datetime.fromisoformat(str(ts_str)).timestamp()
    except Exception:
        return None


def _normalize_oj_code(oj_name, prob_code):
    oj_clean = re.sub(r"[^A-Z0-9]", "", str(oj_name or "").upper())
    code_clean = str(prob_code or "").strip().upper()
    if oj_clean and code_clean:
        return f"OJ:{oj_clean}:{code_clean}"
    return ""


def build_canonical_keys(platform, url_data, db_row=None):
    """Return normalized problem identifiers across OJs and VJudge mappings."""
    keys = set()
    plat = str(platform or "").lower()
    ud = url_data if isinstance(url_data, dict) else {}

    if plat == "codeforces":
        cid = str(ud.get("contest_id") or "").strip()
        idx = str(ud.get("problem_index") or "").strip().upper()
        if cid and idx:
            code = f"{cid}{idx}"
            if ud.get("is_gym"):
                keys.add(f"GYM:{code}")
            else:
                keys.add(f"CF:{code}")
                keys.add(f"OJ:CODEFORCES:{code}")
                keys.add(f"VJP:CODEFORCES-{code}")
    elif plat == "cses":
        tid = str(ud.get("task_id") or "").strip()
        if tid:
            keys.add(f"CSES:{tid}")
            keys.add(f"OJ:CSES:{tid}")
            keys.add(f"VJP:CSES-{tid}")
    elif plat == "toph":
        slug = str(ud.get("problem_slug") or "").strip().lower()
        if slug:
            keys.add(f"TOPH:{slug}")
    elif plat == "lightoj":
        slug = str(ud.get("problem_slug") or "").strip().lower()
        if slug:
            keys.add(f"LIGHTOJ:{slug.upper()}")
            keys.add(f"OJ:LIGHTOJ:{slug.upper()}")
            m_num = re.fullmatch(r"(?:loj-)?(\d+)", slug)
            if m_num:
                keys.add(f"OJ:LIGHTOJ:{m_num.group(1)}")
    elif plat == "atcoder":
        tid = str(ud.get("task_id") or "").strip().upper()
        if tid:
            keys.add(f"ATCODER:{tid}")
            keys.add(f"OJ:ATCODER:{tid}")
            keys.add(f"VJP:ATCODER-{tid}")
    elif plat == "dmoj":
        code = str(ud.get("problem_code") or "").strip().upper()
        if code:
            keys.add(f"DMOJ:{code}")
            keys.add(f"OJ:DMOJ:{code}")
    elif plat == "spoj":
        code = str(ud.get("problem_code") or "").strip().upper()
        if code:
            keys.add(f"SPOJ:{code}")
            keys.add(f"OJ:SPOJ:{code}")
            keys.add(f"VJP:SPOJ-{code}")
    elif plat == "generic":
        host = str(ud.get("host") or "").strip().lower()
        pid = str(ud.get("problem_id") or ud.get("url") or "").strip()
        if host and pid:
            keys.add(f"GENERIC:{host}:{pid}")
    elif plat == "vjudge":
        if ud.get("type") == "contest":
            cid = str(ud.get("contest_id") or "").strip()
            letter = str(ud.get("problem_index") or "").strip().upper()
            if cid and letter:
                keys.add(f"VJ:{cid}:{letter}")
        else:
            pid = str(ud.get("id") or "").strip()
            if pid:
                keys.add(f"VJP:{pid.upper()}")
                if "-" in pid:
                    oj_part, code_part = pid.split("-", 1)
                    oj_norm = _normalize_oj_code(oj_part, code_part)
                    if oj_norm:
                        keys.add(oj_norm)
                    oj_low = oj_part.lower()
                    code_up = code_part.upper()
                    if oj_low == "codeforces":
                        keys.add(f"CF:{code_up}")
                    elif oj_low == "cses":
                        keys.add(f"CSES:{code_part}")
                    elif oj_low == "lightoj":
                        keys.add(f"LIGHTOJ:{code_up}")
                    elif oj_low == "atcoder":
                        keys.add(f"ATCODER:{code_up}")
                    elif oj_low == "spoj":
                        keys.add(f"SPOJ:{code_up}")
                    elif oj_low == "dmoj":
                        keys.add(f"DMOJ:{code_up}")

    if db_row:
        oj = str(db_row.get("oj") or "").strip()
        code = str(db_row.get("oj_prob_code") or "").strip()
        oj_norm = _normalize_oj_code(oj, code)
        if oj_norm:
            keys.add(oj_norm)
        oj_low = oj.lower()
        code_up = code.upper()
        if oj_low == "codeforces" and code:
            keys.add(f"CF:{code_up}")
            keys.add(f"VJP:CODEFORCES-{code_up}")
        elif oj_low == "cses" and code:
            keys.add(f"CSES:{code}")
            keys.add(f"VJP:CSES-{code}")
        elif oj_low == "lightoj" and code:
            keys.add(f"LIGHTOJ:{code_up}")
            keys.add(f"VJP:LIGHTOJ-{code_up}")
        elif oj_low == "atcoder" and code:
            keys.add(f"ATCODER:{code_up}")
            keys.add(f"VJP:ATCODER-{code_up}")
        elif oj_low == "spoj" and code:
            keys.add(f"SPOJ:{code_up}")
            keys.add(f"VJP:SPOJ-{code_up}")
        elif oj_low == "dmoj" and code:
            keys.add(f"DMOJ:{code_up}")
            keys.add(f"VJP:DMOJ-{code_up}")
        elif oj and code:
            keys.add(f"VJP:{oj.upper()}-{code_up}")

    return keys


def _open_archive_db_readonly(workspace_root):
    db_path = os.path.join(workspace_root, "tools", "vjudge_db", "problems_database.sqlite")
    if not os.path.exists(db_path):
        return None
    try:
        import sqlite3
        from pathlib import Path

        uri = Path(db_path).resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=1.5)
        conn.row_factory = sqlite3.Row
        return conn
    except Exception:
        return None


def _lookup_problem_with_conn(conn, platform, url_data):
    cur = conn.cursor()
    plat = str(platform or "").lower()
    ud = url_data if isinstance(url_data, dict) else {}
    row = None

    cols = (
        "contest_id, problem_letter, problem_title, contest_title, contest_type, "
        "contest_date, oj, oj_prob_code, cf_rating, difficulty_level, "
        "primary_category, tags, vjudge_url"
    )

    if plat == "vjudge" and ud.get("type") == "contest":
        cid = str(ud.get("contest_id") or "").strip()
        letter = str(ud.get("problem_index") or "").strip().upper()
        if cid and letter:
            cur.execute(
                f"SELECT {cols} FROM problems WHERE CAST(contest_id AS TEXT) = ? AND UPPER(problem_letter) = ? LIMIT 1",
                (cid, letter),
            )
            row = cur.fetchone()
    elif plat == "vjudge" and ud.get("id"):
        pid = str(ud["id"]).strip()
        cur.execute(
            f"SELECT {cols} FROM problems WHERE vjudge_url LIKE ? ORDER BY contest_date DESC LIMIT 1",
            (f"%/{pid}",),
        )
        row = cur.fetchone()
        if not row and "-" in pid:
            oj_part, code_part = pid.split("-", 1)
            cur.execute(
                f"SELECT {cols} FROM problems WHERE UPPER(oj) = UPPER(?) AND UPPER(oj_prob_code) = UPPER(?) ORDER BY contest_date DESC LIMIT 1",
                (oj_part, code_part),
            )
            row = cur.fetchone()
    elif plat == "codeforces" and not ud.get("is_gym"):
        code = f"{ud.get('contest_id', '')}{str(ud.get('problem_index', '')).upper()}"
        if code:
            cur.execute(
                f"SELECT {cols} FROM problems WHERE UPPER(oj) = 'CODEFORCES' AND UPPER(oj_prob_code) = ? ORDER BY contest_date DESC LIMIT 1",
                (code,),
            )
            row = cur.fetchone()
    elif plat == "cses" and ud.get("task_id"):
        cur.execute(
            f"SELECT {cols} FROM problems WHERE UPPER(oj) = 'CSES' AND oj_prob_code = ? ORDER BY contest_date DESC LIMIT 1",
            (str(ud["task_id"]),),
        )
        row = cur.fetchone()
    elif plat == "atcoder" and ud.get("task_id"):
        cur.execute(
            f"SELECT {cols} FROM problems WHERE UPPER(oj) = 'ATCODER' AND UPPER(oj_prob_code) = UPPER(?) ORDER BY contest_date DESC LIMIT 1",
            (str(ud["task_id"]),),
        )
        row = cur.fetchone()
    elif plat == "spoj" and ud.get("problem_code"):
        cur.execute(
            f"SELECT {cols} FROM problems WHERE UPPER(oj) = 'SPOJ' AND UPPER(oj_prob_code) = UPPER(?) ORDER BY contest_date DESC LIMIT 1",
            (str(ud["problem_code"]),),
        )
        row = cur.fetchone()
    elif plat == "lightoj" and ud.get("problem_slug"):
        slug = str(ud["problem_slug"]).strip().lower()
        m_num = re.fullmatch(r"(?:loj-)?(\d+)", slug)
        if m_num:
            cur.execute(
                f"SELECT {cols} FROM problems WHERE UPPER(oj) = 'LIGHTOJ' AND oj_prob_code = ? ORDER BY contest_date DESC LIMIT 1",
                (m_num.group(1),),
            )
            row = cur.fetchone()
        if not row:
            title_guess = slug.replace("-", " ").replace("_", " ").strip()
            cur.execute(
                f"SELECT {cols} FROM problems WHERE UPPER(oj) = 'LIGHTOJ' AND LOWER(problem_title) = LOWER(?) ORDER BY contest_date DESC LIMIT 1",
                (title_guess,),
            )
            row = cur.fetchone()

    return dict(row) if row else None


def _load_vj_contest_to_oj_map_with_conn(conn):
    mapping = {}
    rows = conn.execute(
        "SELECT contest_id, problem_letter, oj, oj_prob_code FROM problems WHERE oj IS NOT NULL AND oj_prob_code IS NOT NULL"
    ).fetchall()
    for r in rows:
        vj_key = f"VJ:{r['contest_id']}:{str(r['problem_letter'] or '').upper()}"
        extra = set()
        oj_norm = _normalize_oj_code(r["oj"], r["oj_prob_code"])
        if oj_norm:
            extra.add(oj_norm)
        if str(r["oj"] or "").lower() == "codeforces":
            extra.add(f"CF:{str(r['oj_prob_code']).upper()}")
        elif str(r["oj"] or "").lower() == "cses":
            extra.add(f"CSES:{r['oj_prob_code']}")
        if extra:
            mapping[vj_key] = extra
    return mapping


def _load_cf_cache(workspace_root):
    path = os.path.join(workspace_root, "data", "cf_cache.json")
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def is_confirmed_submission_entry(entry):
    """
    Return True only if an entry in submissions.json represents an actual OJ submission
    (not a cancelled, pre-submit failure, unlogged import, or unsubmitted ghost PENDING).
    """
    verdict_raw = str(entry.get("verdict") or "").strip()
    v_up = verdict_raw.upper()

    if v_up.startswith(("UNLOGGED", "CANCELLED", "TAB CLOSED")):
        return False

    has_remote_ref = bool(
        str(entry.get("remote_run_id") or "").strip()
        or str(entry.get("submission_url") or "").strip()
    )

    if v_up.startswith(("LOGIN FAILED", "SUBMIT FAILED")):
        return False

    # Entries explicitly marked PENDING with a submission_id but no remote_run_id/url
    # were never confirmed by the OJ (e.g. aborted before login).
    if v_up == "PENDING" and entry.get("submission_id") and not has_remote_ref:
        return False

    return True


def inspect_history_and_archive(
    *,
    platform,
    url_data,
    file_base,
    code_hash,
    prob_meta,
    logs,
    workspace_root,
):
    """
    Inspect archive DB, submissions.json, and cf_cache.json to build:
      - Attempt count, previous verdict + age, duplicate code hash match, saved note
      - CF cache prior AC/attempt status
      - Post-AC reveal metadata (rating delta, topics, DU contest origin, solve start)
    """
    db_row = None
    vj_map = {}
    conn = _open_archive_db_readonly(workspace_root)
    if conn is not None:
        try:
            db_row = _lookup_problem_with_conn(conn, platform, url_data)
            has_vj_contest_logs = bool(
                logs
                and any(
                    (e.get("platform") or "").lower() == "vjudge"
                    and isinstance(e.get("url_data"), dict)
                    and e["url_data"].get("type") == "contest"
                    for e in logs
                )
            )
            if has_vj_contest_logs:
                vj_map = _load_vj_contest_to_oj_map_with_conn(conn)
        except Exception:
            pass
        finally:
            try:
                conn.close()
            except Exception:
                pass

    target_keys = build_canonical_keys(platform, url_data, db_row=db_row)

    matching_logs = []
    hash_match_info = None
    now_epoch = datetime.now().timestamp()

    for entry in logs or []:
        if not is_confirmed_submission_entry(entry):
            continue

        e_keys = build_canonical_keys(entry.get("platform"), entry.get("url_data"))
        for k in list(e_keys):
            if k in vj_map:
                e_keys.update(vj_map[k])

        matched_by_problem = bool(target_keys and (target_keys & e_keys))
        matched_by_file = (
            not e_keys and os.path.basename(str(entry.get("file") or "")).lower() == file_base.lower()
        )
        if not (matched_by_problem or matched_by_file):
            continue

        attempt_num = len(matching_logs) + 1
        matching_logs.append((attempt_num, entry))

        verdict_raw = str(entry.get("verdict") or "").strip()
        if code_hash and entry.get("code_hash") == code_hash:
            v_disp = verdict_raw or "PENDING"
            hash_match_info = f"Attempt #{attempt_num} ({v_disp})"

    attempt_number = len(matching_logs) + 1
    prev_summary = ""
    prev_note = ""
    already_ac_local = False

    if matching_logs:
        _, last_entry = matching_logs[-1]
        last_v = str(last_entry.get("verdict") or "PENDING").strip()
        ts_ep = _parse_iso_epoch(last_entry.get("timestamp"))
        age_str = f", {format_relative_age(now_epoch - ts_ep)} ago" if ts_ep else ""
        prev_summary = f"prev: {last_v}{age_str}"

        for _, ent in reversed(matching_logs):
            ent_v = str(ent.get("verdict") or "").strip()
            if ent_v.upper() in {"AC", "OK", "ACCEPTED"}:
                already_ac_local = True
                continue
            mistake = str(ent.get("mistake") or "").strip()
            notes = str(ent.get("notes") or "").strip()
            if mistake and notes:
                prev_note = f"[{mistake}] {notes}"
                break
            if notes or mistake:
                prev_note = notes or mistake
                break

    if len(prev_note) > 100:
        prev_note = prev_note[:97].rstrip() + "..."

    cf_cache = _load_cf_cache(workspace_root)
    cf_prior_status = ""
    if not already_ac_local and cf_cache:
        solved_set = {str(x).upper() for x in (cf_cache.get("solved_codes") or [])}
        attempted_set = {str(x).upper() for x in (cf_cache.get("attempted_codes") or [])}
        cf_codes = {k[3:] for k in target_keys if k.startswith("CF:")}
        if cf_codes & solved_set:
            cf_prior_status = "already AC on CF"
        elif (cf_codes & attempted_set) and not matching_logs:
            cf_prior_status = "attempted earlier on CF"

    session_candidates = []
    prob_ctime = prob_meta.get("prob_ctime_epoch") if prob_meta else None
    if prob_ctime and (now_epoch - prob_ctime) <= 12 * 3600:
        session_candidates.append(prob_ctime)
    for _, ent in matching_logs:
        ep = _parse_iso_epoch(ent.get("timestamp"))
        if ep and (now_epoch - ep) <= 12 * 3600:
            session_candidates.append(ep)
    solve_start_epoch = min(session_candidates) if session_candidates else None
    if solve_start_epoch is None and matching_logs:
        solve_start_epoch = _parse_iso_epoch(matching_logs[0][1].get("timestamp"))

    return {
        "db_row": db_row,
        "attempt_number": attempt_number,
        "prev_summary": prev_summary,
        "prev_note": prev_note,
        "hash_match_info": hash_match_info,
        "cf_prior_status": cf_prior_status,
        "already_ac_local": already_ac_local,
        "solve_start_epoch": solve_start_epoch,
        "user_cf_rating": cf_cache.get("rating"),
        "user_cf_handle": cf_cache.get("handle"),
    }


def fetch_cf_post_ac_metadata(contest_id, problem_index, timeout=1.6):
    """Best-effort fetch of CF problem rating/tags strictly after AC verdict."""
    if not contest_id or not problem_index:
        return None
    import urllib.parse
    import urllib.request

    url = f"https://codeforces.com/api/contest.standings?contestId={urllib.parse.quote(str(contest_id))}&from=1&count=1"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "cp-submit-cli/6.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            payload = json.loads(resp.read().decode("utf-8"))
        if payload.get("status") != "OK":
            return None
        problems = (payload.get("result") or {}).get("problems") or []
        target = str(problem_index).upper()
        for prob in problems:
            if str(prob.get("index") or "").upper() == target:
                return {
                    "cf_rating": prob.get("rating"),
                    "tags": ", ".join(prob.get("tags") or []),
                    "problem_title": prob.get("name"),
                }
    except Exception:
        return None
    return None


def parse_runtime_ms(runtime_str):
    """Parse runtime strings like '62ms', '15 ms', '1.2s' into milliseconds."""
    s = str(runtime_str or "").strip().lower()
    if not s:
        return None
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(ms|s)\b", s)
    if not m:
        return None
    val = float(m.group(1))
    return val * 1000.0 if m.group(2) == "s" else val


def parse_memory_mb(memory_str):
    """Parse memory strings like '1024kB', '4200 KB', '32 MB' into megabytes."""
    s = str(memory_str or "").strip().lower()
    if not s:
        return None
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(kb|mb|gb|b)\b", s)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2)
    if unit == "kb":
        return val / 1024.0
    if unit == "mb":
        return val
    if unit == "gb":
        return val * 1024.0
    return val / (1024.0 * 1024.0)


def _format_metric_unit(val_str):
    s = str(val_str or "").strip()
    return re.sub(r"^(\d+(?:\.\d+)?)\s*(ms|s|kB|KB|MB|GB|B)$", r"\1 \2", s)


def format_verdict_metrics(
    runtime_str,
    memory_str,
    wait_seconds,
    *,
    time_limit_ms=None,
    memory_limit_mb=None,
    warn_limits=False,
):
    """Build balanced metrics line with optional near-limit AC warning."""
    parts = []
    if runtime_str:
        rt_disp = _format_metric_unit(runtime_str)
        if warn_limits and time_limit_ms and time_limit_ms > 0:
            rt_ms = parse_runtime_ms(runtime_str)
            if rt_ms is not None and (rt_ms / time_limit_ms) >= 0.80:
                pct = int(round(100.0 * rt_ms / time_limit_ms))
                rt_disp += f" (⚠ {pct}% TL)"
        parts.append(rt_disp)

    if memory_str:
        mem_disp = _format_metric_unit(memory_str)
        if warn_limits and memory_limit_mb and memory_limit_mb > 0:
            mem_mb = parse_memory_mb(memory_str)
            if mem_mb is not None and (mem_mb / memory_limit_mb) >= 0.80:
                pct = int(round(100.0 * mem_mb / memory_limit_mb))
                mem_disp += f" (⚠ {pct}% ML)"
        parts.append(mem_disp)

    parts.append(f"{wait_seconds:.1f}s wait")
    return "  |  ".join(parts)


def is_real_submission_url(url, clean_problem_url=""):
    """Ensure Sub Link only renders an actual submission/result URL, not the problem page."""
    if not url:
        return False
    low = str(url).lower().strip()
    if clean_problem_url and low.rstrip("/") == clean_problem_url.lower().rstrip("/"):
        return False
    return bool(
        re.search(r"/submission/\d+", low)
        or re.search(r"/solution/\d+", low)
        or re.search(r"/problemset/result/\d+", low)
        or re.search(r"/s/[a-z0-9]+", low)
        or re.search(r"/contests/[^/]+/submissions/\d+", low)
        or re.search(r"spoj\.com/(?:status|files/src)/\d+", low)
        or re.search(r"spoj\.com/status/.*#\d+", low)
    )


_VERDICT_LABELS = {
    "AC": "Accepted (AC)",
    "OK": "Accepted (AC)",
    "WA": "Wrong Answer (WA)",
    "TLE": "Time Limit Exceeded (TLE)",
    "MLE": "Memory Limit Exceeded (MLE)",
    "RE": "Runtime Error (RE)",
    "CE": "Compilation Error (CE)",
    "PE": "Presentation Error (PE)",
    "OLE": "Output Limit Exceeded (OLE)",
    "ILE": "Idleness Limit Exceeded (ILE)",
    "SUBMIT FAILED": "Submit Failed",
    "LOGIN FAILED": "Login Failed",
    "TAB CLOSED": "Tab Closed",
    "CANCELLED": "Cancelled",
}


def format_verdict_display(raw_verdict, raw_detail=""):
    """Return clean (verdict_label, detail_label) expanding codes and promoting test info."""
    v = str(raw_verdict or "").strip()
    d = str(raw_detail or "").strip()
    if not v:
        return "", d

    m = re.match(r"^([A-Z][A-Z ]+[A-Z]|[A-Z]+)\s*(?:\(([^)]+)\)|:\s*(.+))$", v)
    if m and m.group(1).strip() in _VERDICT_LABELS:
        code = m.group(1).strip()
        extra = (m.group(2) or m.group(3) or "").strip()
        if not d and extra:
            if re.match(r"^on\s+(?:(?:pre|sample|system)\s*)?tests?\s*#?\d+$", extra, re.IGNORECASE):
                d = f"Failed {extra}"
            elif re.match(r"^test\s*#?\d+$", extra, re.IGNORECASE):
                d = f"Failed on {extra}"
            else:
                d = extra
        return _VERDICT_LABELS[code], d

    up = v.upper()
    if up in _VERDICT_LABELS:
        return _VERDICT_LABELS[up], d

    return v, d


def format_problem_header(target_label, problem_name=""):
    """Build single clean title line, e.g. 'Codeforces • 251A — Points on Line'."""
    label = str(target_label or "").strip()
    name = re.sub(r"\s+", " ", str(problem_name or "")).strip()
    if label.startswith("CF Gym "):
        label = "Codeforces Gym • " + label[len("CF Gym ") :]
    elif label.startswith("CF "):
        label = "Codeforces • " + label[len("CF ") :]
    elif label.startswith("CSES "):
        label = "CSES • " + label[len("CSES ") :]
    elif label.startswith("Toph "):
        label = "Toph • " + label[len("Toph ") :]
    elif label.startswith("VJudge "):
        label = "VJudge • " + label[len("VJudge ") :]
    elif label.startswith("LightOJ "):
        label = "LightOJ • " + label[len("LightOJ ") :]
    elif label.startswith("AtCoder "):
        label = "AtCoder • " + label[len("AtCoder ") :]
    elif label.startswith("DMOJ "):
        label = "DMOJ • " + label[len("DMOJ ") :]
    elif label.startswith("SPOJ "):
        label = "SPOJ • " + label[len("SPOJ ") :]
    elif " " in label and "•" not in label:
        head, tail = label.split(" ", 1)
        label = f"{head} • {tail}"

    if name and name.lower() not in label.lower():
        return f"{label} — {name}"
    return label


def format_post_ac_lines(context, platform, url_data):
    """Build clean key/value rows for the Post-AC section only."""
    db_row = dict(context.get("db_row") or {})

    if str(platform or "").lower() == "codeforces" and not (url_data or {}).get("is_gym"):
        if not db_row.get("cf_rating") or not db_row.get("tags"):
            fetched = fetch_cf_post_ac_metadata(
                (url_data or {}).get("contest_id"),
                (url_data or {}).get("problem_index"),
            )
            if fetched:
                for k, v in fetched.items():
                    if v and not db_row.get(k):
                        db_row[k] = v

    rows = []

    rating = db_row.get("cf_rating")
    if rating:
        user_rating = context.get("user_cf_rating")
        try:
            r_int = int(rating)
            if isinstance(user_rating, (int, float)) and user_rating > 0:
                u_int = int(user_rating)
                diff = r_int - u_int
                if diff > 0:
                    delta_txt = f" (+{diff} vs CF {u_int})"
                elif diff < 0:
                    delta_txt = f" ({diff} vs CF {u_int})"
                else:
                    delta_txt = f" (at CF {u_int} level)"
                rows.append(("Rating", f"{r_int}{delta_txt}"))
            else:
                rows.append(("Rating", str(r_int)))
        except (TypeError, ValueError):
            pass

    cat = str(db_row.get("primary_category") or "").strip()
    tags = str(db_row.get("tags") or "").strip()
    if cat and tags and cat.lower() != tags.lower():
        rows.append(("Topics", f"{cat} ({tags})"))
    elif cat or tags:
        rows.append(("Topics", cat or tags))

    attempts = int(context.get("attempt_number") or 1)
    att_word = "1st-try" if attempts == 1 else f"{attempts} attempts"
    start_ep = context.get("solve_start_epoch")
    if start_ep:
        elapsed_solve = max(1, int(datetime.now().timestamp() - start_ep))
        rows.append(("Solved", f"{format_relative_age(elapsed_solve)} ({att_word})"))
    elif attempts > 1:
        rows.append(("Solved", att_word))

    ctitle = str(db_row.get("contest_title") or "").strip()
    cid = db_row.get("contest_id")
    letter = db_row.get("problem_letter")
    if ctitle and cid and letter:
        rows.append(("Contest", f"{ctitle} ({cid}#{letter})"))
    elif ctitle:
        rows.append(("Contest", ctitle))

    return rows


class TerminalEchoGuard:
    """Temporarily disable stdin echo on POSIX TTYs so stray Enter presses don't break the spinner."""

    def __init__(self, enabled=True):
        self._enabled = bool(enabled)
        self._fd = None
        self._orig = None
        self._termios = None

    def __enter__(self):
        if not self._enabled:
            return self
        try:
            import termios as _termios
        except ImportError:
            return self
        try:
            if sys.stdin.isatty():
                self._fd = sys.stdin.fileno()
                self._orig = _termios.tcgetattr(self._fd)
                self._termios = _termios
                new_attrs = list(self._orig)
                new_attrs[3] = new_attrs[3] & ~_termios.ECHO
                _termios.tcsetattr(self._fd, _termios.TCSANOW, new_attrs)
        except Exception:
            self._fd = None
            self._orig = None
            self._termios = None
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._fd is not None and self._orig is not None and self._termios is not None:
            try:
                self._termios.tcflush(self._fd, self._termios.TCIFLUSH)
            except Exception:
                pass
            try:
                self._termios.tcsetattr(self._fd, self._termios.TCSANOW, self._orig)
            except Exception:
                pass
        return False


class TerminalSubmissionView:
    """Renders balanced, non-corrupting terminal status and verdict output."""

    def __init__(self, is_tty, label_width=LABEL_WIDTH):
        self.is_tty = bool(is_tty)
        self.label_width = label_width
        self._spinner_active = False
        self._printed_compiler = False
        self._printed_sub_link = False
        self._last_non_tty_status = ""

    def color(self, text, ansi_code):
        if not self.is_tty:
            return text
        return f"\033[{ansi_code}m{text}\033[0m"

    def _kv_line(self, label, value, value_ansi=None):
        key = f"{label:<{self.label_width}}"
        key_part = self.color(f"  {key} : ", "2") if self.is_tty else f"  {key} : "
        val_part = self.color(value, value_ansi) if value_ansi else value
        return f"{key_part}{val_part}"

    def _clear_spinner(self):
        if self.is_tty and self._spinner_active:
            sys.stdout.write("\r\033[2K")
            sys.stdout.flush()
            self._spinner_active = False

    def print_header(self, title, file_base, limits_str, attempt_text, problem_url, prev_note=""):
        if self.is_tty:
            print(self.color(title, "1"), flush=True)
        else:
            print(title, flush=True)
        print("", flush=True)
        print(self._kv_line("File", file_base), flush=True)
        if limits_str:
            print(self._kv_line("Limits", limits_str), flush=True)
        print(self._kv_line("Attempt", attempt_text), flush=True)
        if prev_note:
            print(self._kv_line("Prev Note", prev_note, "33"), flush=True)
        print(self._kv_line("Problem", problem_url), flush=True)
        print("", flush=True)

    def print_detail_row(self, label, value, value_ansi=None):
        self._clear_spinner()
        print(self._kv_line(label, value, value_ansi), flush=True)

    def promote_dynamic_fields(self, *, compiler_label="", sub_url="", clean_problem_url=""):
        if compiler_label and not self._printed_compiler:
            self.print_detail_row("Compiler", compiler_label)
            self._printed_compiler = True
        if sub_url and not self._printed_sub_link and is_real_submission_url(sub_url, clean_problem_url):
            self.print_detail_row("Sub Link", sub_url)
            self._printed_sub_link = True

    def update_spinner(self, spinner_char, status_text, elapsed_s, *, warning=False):
        if self.is_tty:
            import shutil

            key = f"{'Status':<{self.label_width}}"
            key_part = self.color(f"  {key} : ", "2")
            suffix_plain = f"  ({elapsed_s:.1f}s)"
            term_cols = shutil.get_terminal_size((100, 24)).columns
            max_msg = max(16, term_cols - (2 + self.label_width + 3) - 2 - len(suffix_plain) - 1)
            msg = status_text if len(status_text) <= max_msg else status_text[: max_msg - 3].rstrip() + "..."
            if warning:
                body = self.color(f"⚠ {msg}{suffix_plain}", "1;33")
            else:
                body = f"{spinner_char} {msg}" + self.color(suffix_plain, "2")
            sys.stdout.write(f"\r\033[2K{key_part}{body}")
            sys.stdout.flush()
            self._spinner_active = True
        else:
            rendered = f"⚠ {status_text}" if warning else status_text
            if rendered != self._last_non_tty_status:
                print(self._kv_line("Status", rendered), flush=True)
                self._last_non_tty_status = rendered

    def finish_verdict(
        self,
        *,
        verdict,
        is_ac,
        is_pretest,
        metrics_str="",
        detail_str="",
        fallback_link="",
        post_ac_rows=None,
    ):
        self._clear_spinner()
        if fallback_link and not self._printed_sub_link:
            print(self._kv_line("Sub Link", fallback_link), flush=True)
            self._printed_sub_link = True

        if is_ac:
            badge = f"✓ {verdict}"
            v_ansi = "1;32"
        elif is_pretest:
            badge = f"✓ {verdict}"
            v_ansi = "1;36"
        else:
            badge = f"✗ {verdict}"
            v_ansi = "1;31"

        print(self._kv_line("Verdict", badge, v_ansi), flush=True)
        if metrics_str:
            print(self._kv_line("Metrics", metrics_str), flush=True)
        if detail_str:
            print(self._kv_line("Detail", detail_str, "33" if not is_ac else None), flush=True)

        if is_ac and post_ac_rows:
            print("", flush=True)
            for label, val in post_ac_rows:
                print(self._kv_line(label, val), flush=True)

    def finish_timeout_or_interrupt(self, message, fallback_link=""):
        self._clear_spinner()
        if fallback_link and not self._printed_sub_link:
            print(self._kv_line("Sub Link", fallback_link), flush=True)
            self._printed_sub_link = True
        print(self._kv_line("Status", message, "1;33"), flush=True)


def archive_solved_file(target_file_path, workspace_root, log_path=None, submission_id=None):
    """Move a solved source file from CP/ or CP/solve/ into archive/<year>/ idempotently."""
    if not target_file_path or not workspace_root:
        return None
    import shutil

    abs_src = os.path.abspath(target_file_path)
    if not os.path.isfile(abs_src):
        return None

    abs_root = os.path.abspath(workspace_root)
    src_parent = os.path.abspath(os.path.dirname(abs_src))
    allowed_parents = {abs_root, os.path.join(abs_root, "solve")}
    if src_parent not in allowed_parents:
        return None

    basename = os.path.basename(abs_src)
    low_name = basename.lower()
    if low_name in SCRATCH_FILENAMES or low_name.startswith("tempcoderunnerfile"):
        return None

    year_str = str(datetime.now().year)
    dest_dir = os.path.join(abs_root, "archive", year_str)
    os.makedirs(dest_dir, exist_ok=True)

    stem, ext = os.path.splitext(basename)
    dest_path = os.path.join(dest_dir, basename)

    try:
        with open(abs_src, "rb") as f:
            src_hash = hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None

    if os.path.exists(dest_path):
        try:
            with open(dest_path, "rb") as f:
                dst_hash = hashlib.sha256(f.read()).hexdigest()
        except OSError:
            dst_hash = None

        if dst_hash == src_hash:
            os.remove(abs_src)
        else:
            suffix = 2
            while os.path.exists(os.path.join(dest_dir, f"{stem}_{suffix}{ext}")):
                suffix += 1
            dest_path = os.path.join(dest_dir, f"{stem}_{suffix}{ext}")
            shutil.move(abs_src, dest_path)
    else:
        shutil.move(abs_src, dest_path)

    rel_path = os.path.relpath(dest_path, abs_root).replace(os.sep, "/")

    try:
        import update_log as _update_log
    except ImportError:
        try:
            from submit import update_log as _update_log
        except ImportError:
            _update_log = None

    if _update_log is not None:
        try:
            _update_log.update_submission_entry(
                file_filter=basename if not submission_id else None,
                submission_id=submission_id,
                archived_path=rel_path,
                log_path=log_path,
            )
        except Exception:
            pass

    return rel_path
