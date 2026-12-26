#!/usr/bin/env python3
"""
CP Journey Tracker & Sync CLI.
Bridges .cph problem files, data/submissions.json, Codeforces API, ROADMAP.md,
data/review_queue.json, and an optional local VJudge problem database.
"""

import argparse
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
SOLVE_DIR = ROOT_DIR / "solve"
ARCHIVE_DIR = ROOT_DIR / "archive"
ROADMAP_MD = ROOT_DIR / "ROADMAP.md"
SUBMISSIONS_JSON = DATA_DIR / "submissions.json"
CPH_DIR = ROOT_DIR / ".cph"
CPH_CACHE_DIR = Path.home() / ".cache" / "cph"
PROFILE_JSON = DATA_DIR / "profile.json"
CF_CACHE_JSON = DATA_DIR / "cf_cache.json"
REVIEW_QUEUE_JSON = DATA_DIR / "review_queue.json"

TOOLS_DIR = Path(__file__).resolve().parent
SUBMIT_DIR = TOOLS_DIR / "submit"

_AC_VERDICTS = {"AC", "OK", "ACCEPTED"}

WEAKNESS_TOPICS = [
    "Dynamic Programming",
    "Trees",
    "Graphs",
    "Data Structures",
    "Math & Number Theory",
]


def _ensure_tool_paths() -> None:
    if str(TOOLS_DIR) not in sys.path:
        sys.path.insert(0, str(TOOLS_DIR))
    if str(SUBMIT_DIR) not in sys.path:
        sys.path.insert(0, str(SUBMIT_DIR))


def _get_submit_helpers():
    _ensure_tool_paths()
    from submit import submit_helpers

    return submit_helpers


def _get_platform_handler(url: str):
    _ensure_tool_paths()
    from submit.cp_submit import get_platform_handler

    return get_platform_handler(url)


def load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")
    os.replace(tmp_path, path)


def submission_identity(platform: str, url_data: dict) -> str:
    plat = (platform or "").lower()
    if plat == "codeforces":
        return f"cf:{url_data.get('contest_id')}:{str(url_data.get('problem_index', '')).upper()}"
    if plat == "vjudge":
        if url_data.get("type") == "contest":
            return f"vj:{url_data.get('contest_id')}:{str(url_data.get('problem_index', '')).upper()}"
        return f"vjprob:{url_data.get('id')}"
    if plat == "cses":
        return f"cses:{url_data.get('task_id')}"
    if plat == "toph":
        return f"toph:{url_data.get('problem_slug')}"
    if plat == "lightoj":
        return f"lightoj:{url_data.get('problem_slug')}"
    if plat == "atcoder":
        return f"atcoder:{url_data.get('contest_id')}:{url_data.get('task_id')}"
    if plat == "dmoj":
        return f"dmoj:{url_data.get('problem_code')}"
    if plat == "spoj":
        return f"spoj:{str(url_data.get('problem_code', '')).upper()}"
    if plat == "generic":
        return f"generic:{url_data.get('host')}:{url_data.get('problem_id') or url_data.get('url')}"
    return f"{plat}:{json.dumps(url_data, sort_keys=True)}"


_PROB_NAME_RE = re.compile(r"^\.(.+)_[0-9a-fA-F]{32}\.prob$")


def extract_source_from_prob_name(prob_name: str) -> str:
    # CPH format: .<filename>_<32-hex-md5>.prob
    m = _PROB_NAME_RE.match(prob_name)
    return m.group(1) if m else prob_name


def _build_archive_index() -> dict[str, Path]:
    """Walk archive/ once and map exact filename -> first matching Path."""
    index: dict[str, Path] = {}
    if not ARCHIVE_DIR.is_dir():
        return index
    for dirpath, dirnames, filenames in os.walk(ARCHIVE_DIR):
        dirnames.sort()
        for fname in sorted(filenames):
            if fname not in index:
                index[fname] = Path(dirpath) / fname
    return index


def _find_existing_source(
    src_name: str, raw_src: str = "", archive_index: dict[str, Path] | None = None
) -> Path | None:
    if raw_src and Path(raw_src).is_absolute():
        p = Path(raw_src)
        if p.is_file():
            return p
    for base in (SOLVE_DIR, ROOT_DIR):
        cand = base / src_name
        if cand.is_file():
            return cand
    if archive_index is not None:
        return archive_index.get(src_name)
    if ARCHIVE_DIR.is_dir():
        for cand in sorted(ARCHIVE_DIR.rglob(src_name)):
            if cand.is_file():
                return cand
    return None


def _collect_prob_records(
    archive_index: dict[str, Path] | None = None,
) -> list[tuple[Path, dict, float]]:
    """Gather (path, parsed_json, mtime) for .prob metadata files in workspace .cph and ~/.cache/cph."""
    records: list[tuple[Path, dict, float]] = []
    root_resolved = ROOT_DIR.resolve()
    solve_resolved = SOLVE_DIR.resolve()
    archive_resolved = ARCHIVE_DIR.resolve()
    old_problems_resolved = (ROOT_DIR / "problems").resolve()
    allowed_parents = {root_resolved, solve_resolved, old_problems_resolved}

    for directory in (CPH_DIR, CPH_CACHE_DIR):
        if not directory.is_dir():
            continue
        try:
            entries = list(os.scandir(directory))
        except OSError:
            continue
        for entry in entries:
            if not entry.name.endswith(".prob") or not entry.is_file():
                continue
            pf = Path(entry.path)
            data = load_json(pf, {})
            if not isinstance(data, dict):
                data = {}
            if directory == CPH_CACHE_DIR:
                raw_src = str(data.get("srcPath") or "")
                if raw_src and Path(raw_src).is_absolute():
                    parent = Path(raw_src).resolve().parent
                    if (
                        parent not in allowed_parents
                        and parent != archive_resolved
                        and archive_resolved not in parent.parents
                    ):
                        continue
                else:
                    if archive_index is None:
                        archive_index = _build_archive_index()
                    if not _find_existing_source(
                        extract_source_from_prob_name(entry.name), "", archive_index
                    ):
                        continue
            try:
                mtime = entry.stat().st_mtime
            except OSError:
                mtime = 0.0
            records.append((pf, data, mtime))

    records.sort(key=lambda rec: rec[2], reverse=True)
    return records


def scan_untracked_cph(logs: list | None = None) -> list:
    archive_index = _build_archive_index()
    prob_records = _collect_prob_records(archive_index=archive_index)
    if not prob_records:
        return []
    if logs is None:
        logs = load_json(SUBMISSIONS_JSON, [])
    logged_ids = {
        submission_identity(e.get("platform", ""), e.get("url_data") or {})
        for e in logs
    }
    logged_files = {os.path.basename(str(e.get("file") or "")) for e in logs}
    scratch_names = _get_submit_helpers().SCRATCH_FILENAMES

    untracked = []
    seen_ids = set()
    for pf, data, mtime in prob_records:
        src_name = extract_source_from_prob_name(pf.name)
        if src_name.lower() in scratch_names or src_name in logged_files:
            continue
        url = data.get("url", "")
        if not url:
            continue
        handler = _get_platform_handler(url)
        if not handler:
            continue
        url_data = handler.parse_url(url)
        if not url_data:
            continue
        ident = submission_identity(handler.name, url_data)
        if ident in logged_ids or ident in seen_ids:
            continue
        seen_ids.add(ident)
        src_path = _find_existing_source(src_name, str(data.get("srcPath") or ""), archive_index)
        mtime_str = datetime.fromtimestamp(mtime).isoformat(timespec="seconds")
        untracked.append({
            "timestamp": mtime_str,
            "file": src_name,
            "exists": src_path is not None,
            "size": src_path.stat().st_size if src_path else 0,
            "platform": handler.name,
            "url_data": url_data,
            "name": data.get("name", src_name),
            "group": data.get("group", ""),
            "url": url,
        })
    return untracked


def parse_phase1_checklist() -> tuple:
    if not ROADMAP_MD.exists():
        return 0, 0, []
    lines = ROADMAP_MD.read_text(encoding="utf-8").splitlines()
    done = 0
    total = 0
    unchecked = []
    current_subphase = "Phase 1"
    for line in lines:
        sub_m = re.match(r"^\s*-\s+\*\*(Phase 1[A-F]:[^*]+)\*\*", line)
        if sub_m:
            current_subphase = sub_m.group(1).strip()
        chk_m = re.match(r"^\s*-\s+\[([ xX])\]\s+(.+)$", line)
        if chk_m:
            total += 1
            if chk_m.group(1).lower() == "x":
                done += 1
            else:
                unchecked.append((current_subphase, chk_m.group(2).strip()))
    return done, total, unchecked


def _list_active_cpp_files() -> list[Path]:
    scratch_names = _get_submit_helpers().SCRATCH_FILENAMES
    files = []
    for base in (SOLVE_DIR, ROOT_DIR):
        if not base.is_dir():
            continue
        for p in sorted(base.iterdir()):
            if not p.is_file() or p.suffix.lower() not in {".cpp", ".cc", ".c"}:
                continue
            low = p.name.lower()
            if low in scratch_names or low.startswith("tempcoderunnerfile"):
                continue
            files.append(p)
    return files


def _load_due_reviews(items: list | None = None) -> tuple[list[dict], list[dict]]:
    if items is None:
        items = load_json(REVIEW_QUEUE_JSON, [])
    if not isinstance(items, list):
        return [], []
    today = datetime.now().strftime("%Y-%m-%d")
    active = [x for x in items if x.get("status", "active") == "active"]
    due = [x for x in active if str(x.get("due") or "") <= today]
    return due, active


def cmd_status(_args) -> None:
    submit_helpers = _get_submit_helpers()
    logs = load_json(SUBMISSIONS_JSON, [])
    done, total, unchecked = parse_phase1_checklist()
    untracked = scan_untracked_cph(logs=logs)
    cf_cache = load_json(CF_CACHE_JSON, {})
    profile = load_json(PROFILE_JSON, {})
    active_files = _list_active_cpp_files()
    due_reviews, _ = _load_due_reviews()

    now = datetime.now()
    week_ago = now - timedelta(days=7)
    recent_7d = 0
    ac_count = 0
    pending_count = 0
    fail_count = 0
    unconfirmed_count = 0
    mistakes = Counter()

    for e in logs:
        if e.get("mistake"):
            mistakes[e["mistake"]] += 1
        if not submit_helpers.is_confirmed_submission_entry(e):
            unconfirmed_count += 1
            continue
        verdict = str(e.get("verdict") or "").strip()
        v_up = verdict.upper()
        if v_up in _AC_VERDICTS:
            ac_count += 1
        elif not verdict or "PENDING" in v_up:
            pending_count += 1
        else:
            fail_count += 1
        try:
            ts = datetime.fromisoformat(e.get("timestamp", ""))
            if ts >= week_ago:
                recent_7d += 1
        except Exception:
            pass

    confirmed_total = ac_count + fail_count + pending_count

    print("=== CP Journey & System Dashboard ===")
    if profile.get("cf_handle"):
        rating = cf_cache.get("rating", "N/A")
        max_rating = cf_cache.get("max_rating", "N/A")
        rank = cf_cache.get("rank", "unrated")
        print(f"CF Handle:      {profile['cf_handle']} ({rank}, rating: {rating}, max: {max_rating})")
    else:
        print("CF Handle:      Not linked (run: python3 tools/cp_tracker.py sync-cf --handle <YOUR_HANDLE>)")

    pct = (100 * done // total) if total else 0
    print(f"Phase 1 Goal:   {done}/{total} milestones completed ({pct}%)")
    if unchecked:
        print(f"Next Roadmap:   [{unchecked[0][0]}] {unchecked[0][1]}")

    sub_line = f"Submissions:    {confirmed_total} confirmed ({ac_count} AC | {fail_count} non-AC | {pending_count} pending/unverified)"
    if unconfirmed_count:
        sub_line += f" | {unconfirmed_count} unconfirmed/aborted"
    print(sub_line)
    print(f"Last 7 Days:    {recent_7d} confirmed submissions")
    print(f"Active Solve:   {len(active_files)} file(s) in workspace root or solve/")
    if due_reviews:
        print(f"Reviews Due:    {len(due_reviews)} spaced-retrieval prompt(s) -> run: python3 tools/cp_tracker.py review")
    if mistakes:
        top_m = ", ".join(f"{k}({v})" for k, v in mistakes.most_common(5))
        print(f"Top Mistakes:   {top_m}")

    if untracked:
        print(f"\nUntracked .cph Activity ({len(untracked)} problems not in submissions.json):")
        for item in untracked[:10]:
            flag = "empty" if item["size"] == 0 else f"{item['size']}B"
            print(f"  - {item['timestamp'][:10]} | {item['file']} ({flag}) | {item['group']} -> {item['name']}")
        if len(untracked) > 10:
            print(f"  ... and {len(untracked) - 10} more.")
        print("  Tip: Run 'python3 tools/cp_tracker.py sync-cph' to log these attempts cleanly.")


def cmd_sync_cph(args) -> None:
    logs = load_json(SUBMISSIONS_JSON, [])
    untracked = scan_untracked_cph(logs=logs)
    if not untracked:
        print("All .cph problems are already tracked in submissions.json.")
        return

    added = 0
    for item in reversed(untracked):
        entry = {
            "timestamp": item["timestamp"],
            "file": item["file"],
            "platform": item["platform"],
            "url_data": item["url_data"],
            "verdict": "UNLOGGED (from .cph)",
            "notes": f"{item['group']} - {item['name']}".strip(" -"),
        }
        if args.dry_run:
            print(f"[DRY-RUN] Would add: {entry['timestamp'][:10]} | {entry['file']} | {entry['notes']}")
        else:
            logs.append(entry)
        added += 1

    if not args.dry_run:
        save_json(SUBMISSIONS_JSON, logs)
        print(f"✅ Synced {added} untracked .cph attempts into submissions.json (marked UNLOGGED until verdicts are verified).")


def fetch_json(url: str) -> dict:
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "cp-tracker/1.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def cmd_sync_cf(args) -> None:
    import urllib.error
    import urllib.parse

    profile = load_json(PROFILE_JSON, {})
    handle = args.handle or profile.get("cf_handle")
    if not handle:
        print("Error: Provide --handle <CF_HANDLE> on first run.")
        sys.exit(1)

    try:
        info = fetch_json(f"https://codeforces.com/api/user.info?handles={urllib.parse.quote(handle)}")
        status = fetch_json(
            f"https://codeforces.com/api/user.status?handle={urllib.parse.quote(handle)}&from=1&count={args.count}"
        )
    except (urllib.error.URLError, TimeoutError) as e:
        print(f"Error fetching Codeforces API: {e}")
        sys.exit(1)

    if info.get("status") != "OK" or status.get("status") != "OK":
        print("Error: Codeforces API returned non-OK status.")
        sys.exit(1)

    user = info["result"][0]
    subs = status["result"]

    solved = set()
    attempted = set()
    latest_verdict_by_code = {}
    rating_buckets = Counter()

    for s in subs:
        prob = s.get("problem") or {}
        cid = prob.get("contestId")
        idx = prob.get("index")
        if not cid or not idx:
            continue
        code = f"{cid}{str(idx).upper()}"
        verdict = str(s.get("verdict") or "").strip().upper()
        if verdict in ("TESTING", "SUBMITTED", ""):
            continue
        attempted.add(code)
        if code not in latest_verdict_by_code:
            if verdict == "OK":
                latest_verdict_by_code[code] = "AC"
            else:
                try:
                    _ensure_tool_paths()
                    from submit import update_log as _ul
                    latest_verdict_by_code[code] = _ul.normalize_verdict(verdict.replace("_", " "))
                except Exception:
                    latest_verdict_by_code[code] = verdict
        if verdict == "OK":
            if code not in solved:
                solved.add(code)
                pr = prob.get("rating")
                band = f"{(pr // 200) * 200}" if pr else "Unrated"
                rating_buckets[band] += 1

    profile["cf_handle"] = handle
    save_json(PROFILE_JSON, profile)

    cache = {
        "handle": handle,
        "synced_at": datetime.now().isoformat(timespec="seconds"),
        "rating": user.get("rating"),
        "max_rating": user.get("maxRating"),
        "rank": user.get("rank"),
        "solved_codes": sorted(solved),
        "attempted_codes": sorted(attempted),
    }
    save_json(CF_CACHE_JSON, cache)

    logs = load_json(SUBMISSIONS_JSON, [])
    updated = 0
    for e in logs:
        if (e.get("platform") or "").lower() != "codeforces":
            continue
        ud = e.get("url_data") or {}
        cid = ud.get("contest_id")
        pidx = ud.get("problem_index")
        if not cid or not pidx:
            continue
        code = f"{cid}{str(pidx).upper()}"
        cur_v = str(e.get("verdict") or "").strip().upper()
        if cur_v.startswith(("CANCELLED", "TAB CLOSED", "LOGIN FAILED", "SUBMIT FAILED")):
            continue
        if code in latest_verdict_by_code and (not cur_v or "PENDING" in cur_v or "UNLOGGED" in cur_v):
            e["verdict"] = "AC" if code in solved else latest_verdict_by_code[code]
            updated += 1
    if updated:
        save_json(SUBMISSIONS_JSON, logs)

    print(f"✅ Synced Codeforces handle '{handle}' (rating: {user.get('rating')}, max: {user.get('maxRating')})")
    print(f"   Fetched {len(subs)} submissions: {len(solved)} solved problems cached, {updated} log entries updated.")
    if rating_buckets:
        dist = ", ".join(f"{k}: {v}" for k, v in sorted(rating_buckets.items()))
        print(f"   Solved rating bands (recent {args.count} subs): {dist}")


def _enqueue_review(problem: str, prompt: str, days: int = 3) -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    items = load_json(REVIEW_QUEUE_JSON, [])
    if not isinstance(items, list):
        items = []
    next_id = max((int(x.get("id", 0)) for x in items), default=0) + 1
    due_str = (datetime.now() + timedelta(days=max(1, int(days)))).strftime("%Y-%m-%d")
    entry = {
        "id": next_id,
        "problem": problem.strip(),
        "prompt": prompt.strip(),
        "interval_days": max(1, int(days)),
        "due": due_str,
        "status": "active",
        "reps": 0,
    }
    items.append(entry)
    save_json(REVIEW_QUEUE_JSON, items)
    return entry


def cmd_mistake(args) -> None:
    if not ROADMAP_MD.exists():
        print(f"Error: {ROADMAP_MD} not found.")
        sys.exit(1)

    date_str = datetime.now().strftime("%Y-%m-%d")
    url_part = f" ([link]({args.url}))" if args.url else ""
    entry_line = f"- **[{date_str}] {args.problem}**{url_part} — `{args.cause}`: {args.lesson}"

    text = ROADMAP_MD.read_text(encoding="utf-8")
    header = "## Mistake & Post-Mortem Log"
    if header in text:
        idx = text.index(header)
        next_sec = text.find("\n## ", idx + len(header))
        if next_sec == -1:
            new_text = text.rstrip() + "\n" + entry_line + "\n"
        else:
            before = text[:next_sec].rstrip()
            after = text[next_sec:]
            new_text = before + "\n" + entry_line + "\n" + after
    else:
        section = f"{header}\n*(Root-cause post-mortems for WAs, TLEs, and 10-minute blocks)*\n{entry_line}\n"
        new_text = text.rstrip() + "\n\n" + section

    ROADMAP_MD.write_text(new_text, encoding="utf-8")
    print(f"✅ Logged post-mortem to {ROADMAP_MD.name}:\n  {entry_line}")
    if getattr(args, "review", False):
        prompt = args.review_prompt or f"Recall the bug ({args.cause}) and key fix: {args.lesson}"
        rev = _enqueue_review(args.problem, prompt, days=3)
        print(f"✅ Enqueued spaced review #{rev['id']} (due {rev['due']}).")


def _build_ac_lookup(logs: list, cf_cache: dict) -> tuple[set[str], set[str], set[str]]:
    ac_files = set()
    ac_idents = set()
    for e in logs:
        v = str(e.get("verdict") or "").strip().upper()
        if v not in _AC_VERDICTS:
            continue
        fname = os.path.basename(str(e.get("file") or "")).lower()
        if fname:
            ac_files.add(fname)
        ac_idents.add(submission_identity(e.get("platform", ""), e.get("url_data") or {}))
    cf_solved = {f"cf:{str(c).upper()}" for c in (cf_cache.get("solved_codes") or [])}
    return ac_files, ac_idents, cf_solved


def _is_file_ac(
    path: Path,
    ac_files: set[str],
    ac_idents: set[str],
    cf_solved: set[str],
    prob_records: list[tuple[Path, dict, float]],
) -> bool:
    name_low = path.name.lower()
    if name_low in ac_files:
        return True

    for pf, data, _ in prob_records:
        if extract_source_from_prob_name(pf.name).lower() != name_low:
            continue
        url = data.get("url", "")
        if not url:
            continue
        handler = _get_platform_handler(url)
        if not handler:
            continue
        url_data = handler.parse_url(url)
        if not url_data:
            continue
        ident = submission_identity(handler.name, url_data)
        if ident in ac_idents:
            return True
        if handler.name == "codeforces":
            cf_key = f"cf:{url_data.get('contest_id')}{str(url_data.get('problem_index', '')).upper()}"
            if cf_key in cf_solved:
                return True
    return False


def cmd_archive(args) -> None:
    active_files = _list_active_cpp_files()
    if not active_files:
        print("No active problem files in workspace root or solve/ to archive.")
        return

    submit_helpers = _get_submit_helpers()
    if args.all:
        candidates = active_files
    else:
        logs = load_json(SUBMISSIONS_JSON, [])
        cf_cache = load_json(CF_CACHE_JSON, {})
        ac_files, ac_idents, cf_solved = _build_ac_lookup(logs, cf_cache)
        prob_records = _collect_prob_records()
        candidates = [
            p for p in active_files if _is_file_ac(p, ac_files, ac_idents, cf_solved, prob_records)
        ]

    if not candidates:
        print("No solved (AC) files found in workspace root or solve/. (Use --all to archive unsolved files too.)")
        return

    moved = 0
    for p in candidates:
        rel_src = p.relative_to(ROOT_DIR).as_posix()
        if args.dry_run:
            print(f"[DRY-RUN] Would archive: {rel_src} -> archive/{datetime.now().year}/{p.name}")
            moved += 1
        else:
            dst_rel = submit_helpers.archive_solved_file(str(p), str(ROOT_DIR), log_path=str(SUBMISSIONS_JSON))
            if dst_rel:
                print(f"✅ Archived: {rel_src} -> {dst_rel}")
                moved += 1

    if args.dry_run:
        print(f"Dry-run complete: {moved} file(s) would be archived.")
    else:
        print(f"Archived {moved} file(s).")


def cmd_review(args) -> None:
    if args.add:
        if not args.problem or not args.prompt:
            print("Error: --add requires --problem and --prompt.")
            sys.exit(1)
        entry = _enqueue_review(args.problem, args.prompt, days=args.days)
        print(f"✅ Added review #{entry['id']} for {entry['problem']} (due {entry['due']}).")
        return

    items = load_json(REVIEW_QUEUE_JSON, [])
    if not isinstance(items, list):
        items = []

    if args.done is not None:
        target = next((x for x in items if int(x.get("id", -1)) == args.done), None)
        if not target:
            print(f"Error: Review #{args.done} not found.")
            sys.exit(1)
        if args.hard:
            target["interval_days"] = 3
            target["due"] = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d")
            target["status"] = "active"
            save_json(REVIEW_QUEUE_JSON, items)
            print(f"↻ Reset review #{args.done} ({target['problem']}) to 3 days (due {target['due']}).")
            return

        cur_int = int(target.get("interval_days", 3))
        target["reps"] = int(target.get("reps", 0)) + 1
        if cur_int < 10:
            next_int = 10
        elif cur_int < 30:
            next_int = 30
        else:
            target["status"] = "mastered"
            save_json(REVIEW_QUEUE_JSON, items)
            print(f"✅ Mastered review #{args.done} ({target['problem']})!")
            return
        target["interval_days"] = next_int
        target["due"] = (datetime.now() + timedelta(days=next_int)).strftime("%Y-%m-%d")
        save_json(REVIEW_QUEUE_JSON, items)
        print(f"✅ Advanced review #{args.done} ({target['problem']}) -> next due {target['due']} ({next_int}d).")
        return

    due, active = _load_due_reviews(items=items)
    to_show = active if args.all else due
    if not to_show:
        print("No reviews due today." if not args.all else "Review queue is empty.")
        return

    title = "All Active Spaced Reviews" if args.all else "Due Spaced Reviews"
    print(f"=== {title} ({len(to_show)}) ===")
    for item in to_show:
        print(f"- [#{item['id']}] {item['problem']} (due {item['due']}, {item['interval_days']}d)")
        print(f"  Prompt: {item['prompt']}")
    print("  Tip: Mark recalled with 'python3 tools/cp_tracker.py review --done <ID>' (or add --hard to reset).")


def cmd_recommend(args) -> None:
    _ensure_tool_paths()
    from vjudge_db.query import DB_PATH, get_db, load_status_sets, problem_status_badge

    if not os.path.exists(DB_PATH):
        print("Optional VJudge problem database not found.")
        print(f"Expected: {DB_PATH}")
        print("See tools/vjudge_db/README.md to collect or import your own VJudge contests.")
        return

    ac_keys, tried_keys = load_status_sets()

    topics = [args.topic] if args.topic else WEAKNESS_TOPICS
    conditions = ["p.cf_rating >= ?", "p.cf_rating <= ?"]
    params: list = [args.min_rating, args.max_rating]
    topic_clauses = " OR ".join("p.primary_category LIKE ?" for _ in topics)
    conditions.append(f"({topic_clauses})")
    params.extend(f"%{t}%" for t in topics)

    sql = f"""SELECT p.contest_id, p.problem_letter, p.problem_title, p.oj, p.oj_prob_code,
                     p.cf_rating, p.primary_category, c.title as contest_title, c.password, p.contest_url
              FROM problems p JOIN contests c ON p.contest_id = c.contest_id
              WHERE {' AND '.join(conditions)}
              ORDER BY p.cf_rating ASC, p.contest_date DESC
              LIMIT ?"""
    params.append(args.limit * 5)

    conn = get_db()
    try:
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()

    results = []
    for r in rows:
        st = problem_status_badge(r, ac_keys, tried_keys)
        if st == "AC":
            continue
        results.append((r, st))
        if len(results) >= args.limit:
            break

    if not results:
        print("No unsolved problems found in that range.")
        return

    print(f"=== Recommended Unsolved Weakness Drills ({args.min_rating}-{args.max_rating}) ===")
    for r, st in results:
        oj = f"{r['oj'] or ''} {r['oj_prob_code'] or ''}".strip()
        print(f"- [{st}] CF {r['cf_rating']} | {r['primary_category']} | {r['problem_title']} ({oj})")
        print(f"  Contest: {r['contest_title']} (#{r['contest_id']}{r['problem_letter']}, pass: {r['password']})")
        print(f"  URL: {r['contest_url']}")


def main() -> None:
    try:
        _get_submit_helpers().enable_windows_console()
    except Exception:
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                try:
                    stream.reconfigure(encoding="utf-8", errors="replace")
                except Exception:
                    pass

    parser = argparse.ArgumentParser(description="CP Journey Tracker & Sync CLI")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("status", help="Show Phase 1 progress, submission stats, and untracked .cph activity")

    p_cph = sub.add_parser("sync-cph", help="Import unlogged .cph problem attempts into submissions.json")
    p_cph.add_argument("--dry-run", action="store_true", help="Preview changes without modifying submissions.json")

    p_cf = sub.add_parser("sync-cf", help="Sync submissions and rating from public Codeforces API")
    p_cf.add_argument("--handle", type=str, help="Codeforces handle (remembered after first sync)")
    p_cf.add_argument("--count", type=int, default=1000, help="Number of recent CF submissions to inspect")

    p_mis = sub.add_parser("mistake", help="Record a WA/TLE/10-min-block post-mortem into ROADMAP.md")
    p_mis.add_argument("--problem", required=True, help="Problem name or code")
    p_mis.add_argument("--cause", required=True, help="Short root-cause tag (e.g., dp-state, missed-invariant, overflow)")
    p_mis.add_argument("--lesson", required=True, help="Concrete takeaway to prevent repeating the mistake")
    p_mis.add_argument("--url", default="", help="Optional problem URL")
    p_mis.add_argument("--review", action="store_true", help="Also enqueue a 3-day spaced-retrieval prompt")
    p_mis.add_argument("--review-prompt", default="", help="Custom prompt text when --review is passed")

    p_arc = sub.add_parser("archive", help="Move solved (AC) files from workspace root or solve/ into archive/<year>/")
    p_arc.add_argument("--all", action="store_true", help="Archive all active non-scratch files, even if not yet AC")
    p_arc.add_argument("--dry-run", action="store_true", help="Preview moves without touching files")

    p_rev = sub.add_parser("review", help="Manage spaced-retrieval review prompts in data/review_queue.json")
    p_rev.add_argument("--all", action="store_true", help="Show all active prompts instead of only due ones")
    p_rev.add_argument("--add", action="store_true", help="Add a new spaced-retrieval prompt")
    p_rev.add_argument("--problem", type=str, help="Problem name for --add")
    p_rev.add_argument("--prompt", type=str, help="Recall prompt for --add")
    p_rev.add_argument("--days", type=int, default=3, help="Initial interval in days (default: 3)")
    p_rev.add_argument("--done", type=int, help="Mark review ID recalled and schedule next interval")
    p_rev.add_argument("--hard", action="store_true", help="With --done, reset interval back to 3 days")

    p_rec = sub.add_parser("recommend", help="Recommend unsolved weakness problems from local VJudge archive")
    p_rec.add_argument("--topic", type=str, help="Filter category (e.g., Trees, Graphs, Dynamic Programming)")
    p_rec.add_argument("--min-rating", type=int, default=1200)
    p_rec.add_argument("--max-rating", type=int, default=1600)
    p_rec.add_argument("--limit", type=int, default=10)

    args = parser.parse_args()
    if args.cmd == "status" or not args.cmd:
        cmd_status(args)
    elif args.cmd == "sync-cph":
        cmd_sync_cph(args)
    elif args.cmd == "sync-cf":
        cmd_sync_cf(args)
    elif args.cmd == "mistake":
        cmd_mistake(args)
    elif args.cmd == "archive":
        cmd_archive(args)
    elif args.cmd == "review":
        cmd_review(args)
    elif args.cmd == "recommend":
        cmd_recommend(args)


if __name__ == "__main__":
    main()
