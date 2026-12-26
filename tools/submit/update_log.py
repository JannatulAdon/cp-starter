import json
import os
import re
import sys
import threading

CP_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
log_file_path = os.path.join(CP_ROOT, "data", "submissions.json")

_LOG_LOCK = threading.Lock()


def get_log_file_path(log_path=None):
    if log_path:
        return os.path.abspath(log_path)
    env_path = os.environ.get("CP_SUBMIT_LOG_FILE")
    if env_path:
        return os.path.abspath(env_path)
    return log_file_path


def load_logs(exit_on_empty=True, log_path=None):
    target_path = get_log_file_path(log_path)
    if not os.path.exists(target_path):
        if not exit_on_empty:
            return []
        print(f"Error: {target_path} not found.")
        sys.exit(1)
    try:
        with open(target_path, "r", encoding="utf-8") as f:
            logs = json.load(f)
    except json.JSONDecodeError:
        if not exit_on_empty:
            return []
        print(f"Error: {target_path} contains invalid JSON.")
        sys.exit(1)
    if not isinstance(logs, list):
        logs = []
    if not logs and exit_on_empty:
        print("No submissions found.")
        sys.exit(1)
    return logs


def save_logs(logs, log_path=None):
    import tempfile

    target_path = get_log_file_path(log_path)
    parent = os.path.dirname(target_path) or "."
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".submissions_", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(logs, f, indent=4)
            f.write("\n")
        os.replace(tmp_path, target_path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def append_submission_entry(entry, log_path=None):
    with _LOG_LOCK:
        logs = load_logs(exit_on_empty=False, log_path=log_path)
        logs.append(entry)
        save_logs(logs, log_path=log_path)
        return len(logs) - 1


def is_pending_verdict(verdict):
    v_up = str(verdict or "").strip().upper()
    return (not v_up) or ("PENDING" in v_up) or ("UNLOGGED" in v_up)


def is_pre_submit_failure_verdict(verdict):
    v_up = str(verdict or "").strip().upper()
    return (
        v_up.startswith("LOGIN FAILED")
        or v_up.startswith("SUBMIT FAILED")
        or v_up.startswith("CANCELLED")
        or v_up.startswith("TAB CLOSED")
    )


def is_pretest_verdict(verdict):
    low = str(verdict or "").strip().lower()
    return "pretest" in low and ("pass" in low or "ok" in low)


_AC_STRINGS = {
    "AC",
    "OK",
    "ACCEPTED",
    "ACCEPTED!",
    "PASSED",
    "HAPPY NEW YEAR",
    "HAPPY NEW YEAR!",
    "PERFECT RESULT",
    "PERFECT RESULT!",
    "FULL SOLUTION",
    "С НОВЫМ ГОДОМ",
    "С НОВЫМ ГОДОМ!",
    "ПОЛНОЕ РЕШЕНИЕ",
}


def is_ac_verdict(verdict):
    v_up = re.sub(r"\s+", " ", str(verdict or "")).strip().upper()
    return v_up in _AC_STRINGS


def normalize_verdict(raw_verdict):
    cleaned = re.sub(r"\s+", " ", str(raw_verdict or "")).strip()
    if not cleaned:
        return ""
    if cleaned.upper() in _AC_STRINGS:
        return "AC"
    low = cleaned.lower()

    if re.fullmatch(r"pretests?\s+passed!?", low):
        return "Pretests passed"

    detail = ""
    detail_match = re.search(
        r"\b(on\s+(?:(?:pre|sample|system)\s*)?tests?\s*#?\d+|test\s*#?\d+|#\d+)\s*$",
        cleaned,
        re.IGNORECASE,
    )
    head = cleaned
    if detail_match:
        detail = detail_match.group(1).strip()
        head = cleaned[: detail_match.start()].strip(" :-,()")

    head_low = head.lower()
    mapping = [
        (r"^(?:wa|wrong\s+answer)$", "WA"),
        (r"^(?:tle|time\s+limit\s+exceeded|cpu\s+limit\s+exceeded)$", "TLE"),
        (r"^(?:mle|memory\s+limit\s+exceeded)$", "MLE"),
        (r"^(?:re|rte|runtime\s+error(?:\s*\(.*\))?)$", "RE"),
        (r"^(?:ce|compil(?:ation|e)\s+error)$", "CE"),
        (r"^(?:pe|presentation\s+error)$", "PE"),
        (r"^(?:ole|output\s+limit\s+exceeded)$", "OLE"),
        (r"^(?:ile|idleness\s+limit\s+exceeded)$", "ILE"),
        (r"^login\s+failed$", "LOGIN FAILED"),
        (r"^submit\s+failed$", "SUBMIT FAILED"),
    ]
    for pattern, code in mapping:
        if re.match(pattern, head_low):
            return f"{code} ({detail})" if detail else code

    if head_low.startswith("wrong answer"):
        return f"WA ({detail})" if detail else "WA"
    if head_low.startswith("time limit exceeded") or head_low.startswith("cpu limit exceeded"):
        return f"TLE ({detail})" if detail else "TLE"
    if head_low.startswith("memory limit exceeded"):
        return f"MLE ({detail})" if detail else "MLE"
    if head_low.startswith("runtime error"):
        return f"RE ({detail})" if detail else "RE"
    if "compilation error" in head_low or "compile error" in head_low:
        return "CE"
    if head_low.startswith("login failed"):
        suffix = head[len("login failed") :].strip(" :-")
        return f"LOGIN FAILED ({suffix})" if suffix else "LOGIN FAILED"
    if head_low.startswith("submit failed"):
        suffix = head[len("submit failed") :].strip(" :-")
        return f"SUBMIT FAILED ({suffix})" if suffix else "SUBMIT FAILED"

    return cleaned


def find_target_index(
    logs,
    file_filter=None,
    explicit_idx=None,
    submission_id=None,
    timestamp=None,
    platform=None,
    prefer_pending=False,
    exit_on_error=True,
):
    if explicit_idx is not None:
        if -len(logs) <= explicit_idx < len(logs):
            return explicit_idx if explicit_idx >= 0 else len(logs) + explicit_idx
        if not exit_on_error:
            return -1
        print(f"Error: Index {explicit_idx} out of range (0..{len(logs) - 1}).")
        sys.exit(1)

    if submission_id:
        for idx in range(len(logs) - 1, -1, -1):
            if logs[idx].get("submission_id") == submission_id:
                return idx
        # Never fall through and overwrite an unrelated entry when an explicit submission_id is missing.
        return -1

    if timestamp:
        for idx in range(len(logs) - 1, -1, -1):
            if logs[idx].get("timestamp") == timestamp:
                return idx
        return -1

    if file_filter:
        target_name = os.path.basename(file_filter).lower()
        matching = []
        for idx in range(len(logs) - 1, -1, -1):
            if platform and (logs[idx].get("platform") or "").lower() != platform.lower():
                continue
            entry_file = os.path.basename(logs[idx].get("file", "")).lower()
            if entry_file == target_name or target_name in entry_file:
                matching.append(idx)
        if prefer_pending:
            for idx in matching:
                if is_pending_verdict(logs[idx].get("verdict")):
                    return idx
        if matching:
            return matching[0]
        if not exit_on_error:
            return -1
        print(f"Error: No submission matching file '{file_filter}' found in submissions.json.")
        sys.exit(1)

    if not logs:
        return -1
    return len(logs) - 1


def _apply_entry_fields(
    entry,
    *,
    verdict=None,
    notes=None,
    mistake=None,
    submission_url=None,
    remote_run_id=None,
    code_hash=None,
    compiler=None,
    detail=None,
    runtime=None,
    memory=None,
    archived_path=None,
    normalize=False,
):
    if verdict:
        entry["verdict"] = normalize_verdict(verdict) if normalize else verdict
    if mistake:
        entry["mistake"] = mistake
    if notes:
        entry["notes"] = notes
    if submission_url:
        entry["submission_url"] = submission_url
    if remote_run_id:
        entry["remote_run_id"] = str(remote_run_id)
    if code_hash:
        entry["code_hash"] = str(code_hash)
    if compiler:
        entry["compiler"] = str(compiler)
    if detail:
        entry["detail"] = str(detail)
    if runtime:
        entry["runtime"] = str(runtime)
    if memory:
        entry["memory"] = str(memory)
    if archived_path:
        entry["archived_path"] = str(archived_path)


def update_submission_entry(
    verdict=None,
    notes=None,
    mistake=None,
    file_filter=None,
    explicit_idx=None,
    submission_id=None,
    timestamp=None,
    platform=None,
    submission_url=None,
    remote_run_id=None,
    code_hash=None,
    compiler=None,
    detail=None,
    runtime=None,
    memory=None,
    archived_path=None,
    normalize=False,
    prefer_pending=False,
    log_path=None,
):
    with _LOG_LOCK:
        logs = load_logs(exit_on_empty=False, log_path=log_path)
        if not logs:
            return None
        idx = find_target_index(
            logs,
            file_filter=file_filter,
            explicit_idx=explicit_idx,
            submission_id=submission_id,
            timestamp=timestamp,
            platform=platform,
            prefer_pending=prefer_pending,
            exit_on_error=False,
        )
        if idx < 0:
            return None

        entry = logs[idx]
        _apply_entry_fields(
            entry,
            verdict=verdict,
            notes=notes,
            mistake=mistake,
            submission_url=submission_url,
            remote_run_id=remote_run_id,
            code_hash=code_hash,
            compiler=compiler,
            detail=detail,
            runtime=runtime,
            memory=memory,
            archived_path=archived_path,
            normalize=normalize,
        )
        save_logs(logs, log_path=log_path)
        return {"index": idx, "entry": entry}


def upsert_submission_entry(
    base_entry,
    *,
    verdict=None,
    notes=None,
    mistake=None,
    submission_url=None,
    remote_run_id=None,
    code_hash=None,
    compiler=None,
    detail=None,
    runtime=None,
    memory=None,
    archived_path=None,
    normalize=False,
    log_path=None,
):
    """Update an existing submission_id entry in-place or append a clean new entry atomically."""
    sid = str((base_entry or {}).get("submission_id") or "").strip()
    with _LOG_LOCK:
        logs = load_logs(exit_on_empty=False, log_path=log_path)
        idx = -1
        if sid:
            idx = find_target_index(logs, submission_id=sid, exit_on_error=False)
        if idx >= 0:
            entry = logs[idx]
        else:
            entry = dict(base_entry or {})
            if "verdict" not in entry or not entry["verdict"]:
                entry["verdict"] = "PENDING"
            logs.append(entry)
            idx = len(logs) - 1

        _apply_entry_fields(
            entry,
            verdict=verdict,
            notes=notes,
            mistake=mistake,
            submission_url=submission_url,
            remote_run_id=remote_run_id,
            code_hash=code_hash,
            compiler=compiler,
            detail=detail,
            runtime=runtime,
            memory=memory,
            archived_path=archived_path,
            normalize=normalize,
        )
        save_logs(logs, log_path=log_path)
        return {"index": idx, "entry": entry}


def main():
    import argparse

    try:
        import submit_helpers as _sh
        _sh.enable_windows_console()
    except Exception:
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                try:
                    stream.reconfigure(encoding="utf-8", errors="replace")
                except Exception:
                    pass

    parser = argparse.ArgumentParser(
        description="Update a submission log entry with verdict, mistake tag, and notes."
    )
    parser.add_argument("--verdict", type=str, help="Verdict (e.g., 'WA on test 3', 'AC', 'TLE')")
    parser.add_argument("--notes", type=str, help="Key lesson learned or implementation notes")
    parser.add_argument(
        "--mistake",
        type=str,
        help="Root-cause mistake tag (e.g., dp-state, overflow, off-by-one, missed-invariant, edge-case, tle-complexity)",
    )
    parser.add_argument("--file", type=str, help="Match most recent submission for this filename")
    parser.add_argument("--index", type=int, help="Explicit 0-based index (or negative from end) in submissions.json")
    parser.add_argument("--list", action="store_true", help="List the last 10 submission log entries")

    args = parser.parse_args()
    logs = load_logs()

    if args.list:
        start = max(0, len(logs) - 10)
        for i in range(start, len(logs)):
            e = logs[i]
            v = e.get("verdict", "PENDING")
            m = f" [{e['mistake']}]" if e.get("mistake") else ""
            print(f"[{i}] {e.get('timestamp', '')[:16]} | {e.get('file')} | {e.get('platform')} | {v}{m}")
        return

    if not args.verdict and not args.notes and not args.mistake:
        print("Please provide at least --verdict, --mistake, --notes, or --list")
        sys.exit(1)

    idx = find_target_index(logs, file_filter=args.file, explicit_idx=args.index)
    result = update_submission_entry(
        verdict=args.verdict,
        notes=args.notes,
        mistake=args.mistake,
        explicit_idx=idx,
    )
    if not result:
        print("Error: Could not update target submission entry.")
        sys.exit(1)
    entry = result["entry"]

    print(f"✅ Updated submission [{idx}] ({entry.get('file')}) in {os.path.basename(get_log_file_path())}:")
    if args.verdict:
        print(f"  - Verdict: {args.verdict}")
    if args.mistake:
        print(f"  - Mistake: {args.mistake}")
    if args.notes:
        print(f"  - Notes:   {args.notes}")


if __name__ == "__main__":
    main()
