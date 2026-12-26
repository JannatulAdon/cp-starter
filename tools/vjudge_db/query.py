#!/usr/bin/env python3
"""
CLI helper to query an optional local VJudge Contest & Problem Database.
Supports querying contests, problems, passwords, category searches, and statistics.
"""

import argparse
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(BASE_DIR))
DATA_DIR = os.path.join(ROOT_DIR, "data")
DB_PATH = os.path.join(BASE_DIR, "problems_database.sqlite")
SUBMISSIONS_PATH = os.path.join(DATA_DIR, "submissions.json")
CF_CACHE_PATH = os.path.join(DATA_DIR, "cf_cache.json")

_AC_VERDICTS = {"AC", "OK", "ACCEPTED"}
_IGNORED_VERDICT_PREFIXES = ("UNLOGGED", "CANCELLED", "TAB CLOSED", "LOGIN FAILED", "SUBMIT FAILED")


def _get_submit_helpers():
    submit_dir = os.path.join(os.path.dirname(BASE_DIR), "submit")
    if submit_dir not in sys.path:
        sys.path.insert(0, submit_dir)
    try:
        import submit_helpers as sh
        return sh
    except Exception:
        return None


def _is_confirmed_entry(entry):
    sh = _get_submit_helpers()
    if sh is not None and hasattr(sh, "is_confirmed_submission_entry"):
        return sh.is_confirmed_submission_entry(entry)
    v_up = str(entry.get("verdict") or "").strip().upper()
    if v_up.startswith(_IGNORED_VERDICT_PREFIXES):
        return False
    has_remote_ref = bool(
        str(entry.get("remote_run_id") or "").strip()
        or str(entry.get("submission_url") or "").strip()
    )
    if v_up == "PENDING" and entry.get("submission_id") and not has_remote_ref:
        return False
    return True


def load_status_sets():
    """Returns (ac_keys, tried_keys) using normalized keys CF:<code>, CSES:<id>, and VJ:<cid>:<letter>."""
    import json

    ac_keys = set()
    tried_keys = set()

    if os.path.exists(SUBMISSIONS_PATH):
        try:
            with open(SUBMISSIONS_PATH, "r", encoding="utf-8") as f:
                logs = json.load(f)
            for e in logs:
                if not _is_confirmed_entry(e):
                    continue
                plat = (e.get("platform") or "").lower()
                ud = e.get("url_data") or {}
                keys = []
                if plat == "codeforces" and ud.get("contest_id") and ud.get("problem_index"):
                    keys.append(f"CF:{ud['contest_id']}{str(ud['problem_index']).upper()}")
                elif plat == "cses" and ud.get("task_id"):
                    keys.append(f"CSES:{ud['task_id']}")
                elif plat == "vjudge":
                    if ud.get("type") == "contest" and ud.get("contest_id") and ud.get("problem_index"):
                        keys.append(f"VJ:{ud['contest_id']}:{str(ud['problem_index']).upper()}")
                    elif ud.get("type") == "problem" and ud.get("id"):
                        pid = str(ud["id"])
                        low_pid = pid.lower()
                        if low_pid.startswith("codeforces-") or low_pid.startswith("gym-"):
                            keys.append(f"CF:{pid.split('-', 1)[1].upper()}")
                        elif low_pid.startswith("cses-"):
                            keys.append(f"CSES:{pid.split('-', 1)[1]}")
                        keys.append(f"VJPROB:{pid}")
                verdict = str(e.get("verdict") or "").strip().upper()
                for k in keys:
                    if verdict in _AC_VERDICTS:
                        ac_keys.add(k)
                    else:
                        tried_keys.add(k)
        except Exception:
            pass

    if os.path.exists(CF_CACHE_PATH):
        try:
            with open(CF_CACHE_PATH, "r", encoding="utf-8") as f:
                cache = json.load(f)
            for code in cache.get("solved_codes", []):
                ac_keys.add(f"CF:{str(code).upper()}")
            for code in cache.get("attempted_codes", []):
                tried_keys.add(f"CF:{str(code).upper()}")
        except Exception:
            pass

    return ac_keys, tried_keys


def problem_status_badge(row, ac_keys, tried_keys):
    keys = [f"VJ:{row['contest_id']}:{str(row['problem_letter']).upper()}"]
    oj = (row["oj"] or "").lower()
    code = (row["oj_prob_code"] or "").upper()
    if code:
        if oj in ("codeforces", "gym"):
            keys.append(f"CF:{code}")
        elif oj == "cses":
            keys.append(f"CSES:{code}")
    if any(k in ac_keys for k in keys):
        return "AC"
    if any(k in tried_keys for k in keys):
        return "TRY"
    return " "


def get_db():
    import sqlite3

    if not os.path.exists(DB_PATH):
        print(f"Error: Optional VJudge database not found at {DB_PATH}", file=sys.stderr)
        print("Collect or import contests with tools/vjudge_db/collect.py (see tools/vjudge_db/README.md).", file=sys.stderr)
        sys.exit(1)
    try:
        from pathlib import Path

        uri = Path(DB_PATH).resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
    except Exception:
        conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def show_stats(args):
    conn = get_db()
    try:
        c = conn.cursor()
        c.execute("SELECT COUNT(*), MIN(date), MAX(date) FROM contests")
        total_contests, min_date, max_date = c.fetchone()
        c.execute("SELECT COUNT(*) FROM problems")
        total_problems = c.fetchone()[0]

        print("=== VJudge Contest Database Stats ===")
        print(f"Total Contests: {total_contests}")
        print(f"Total Problems: {total_problems}")
        print(f"Date Range:     {min_date} to {max_date}\n")

        print("Contests by Type:")
        c.execute("SELECT contest_type, COUNT(*), MIN(date), MAX(date) FROM contests GROUP BY contest_type ORDER BY COUNT(*) DESC")
        for r in c.fetchall():
            print(f"  - {r[0]:<20} : {r[1]:>3} contests ({r[2]} to {r[3]})")

        print("\nProblems by Category:")
        c.execute("SELECT primary_category, COUNT(*) FROM problems GROUP BY primary_category ORDER BY COUNT(*) DESC")
        for r in c.fetchall():
            print(f"  - {r[0]:<28} : {r[1]:>4} problems")

        print("\nProblems by Difficulty Band:")
        c.execute("SELECT difficulty_level, COUNT(*), MIN(cf_rating), MAX(cf_rating) FROM problems GROUP BY difficulty_level ORDER BY MIN(cf_rating)")
        for r in c.fetchall():
            print(f"  - {r[0]:<10} : {r[1]:>4} problems (CF Rating: {r[2]}-{r[3]})")
    finally:
        conn.close()


def show_contest(args):
    conn = get_db()
    try:
        c = conn.cursor()
        query = args.query.strip()

        # Try numeric contest_id or contest_index first
        if query.isdigit():
            q_int = int(query)
            c.execute("SELECT * FROM contests WHERE contest_id = ? OR contest_index = ?", (q_int, q_int))
            contests = c.fetchall()
        else:
            c.execute("SELECT * FROM contests WHERE title LIKE ? ORDER BY date DESC", (f"%{query}%",))
            contests = c.fetchall()

        if not contests:
            print(f"No contests found matching '{query}'.")
            return

        ac_keys, tried_keys = load_status_sets()

        for contest in contests:
            print("============================================================")
            print(f"Contest #{contest['contest_index']}: {contest['title']}")
            print(f"ID:       {contest['contest_id']}")
            print(f"Type:     {contest['contest_type']}")
            print(f"Date:     {contest['date']}")
            print(f"Link:     {contest['link']}")
            print(f"Password: {contest['password']}")
            print(f"Ratings:  Avg {contest['avg_cf_rating']} | Range [{contest['min_cf_rating']}, {contest['max_cf_rating']}] ({contest['difficulty_level']})")
            print(f"Category Summary: {contest['category_summary']}")
            print("------------------------------------------------------------")
            print(f"{'St':<4} {'Letter':<7} {'Rating':<7} {'Category':<22} {'OJ Origin':<16} {'Title / Code'}")
            print("------------------------------------------------------------")

            c.execute(
                """SELECT contest_id, problem_letter, cf_rating, primary_category, oj, oj_prob_code, problem_title, contest_url, vjudge_url
                   FROM problems WHERE contest_id = ? ORDER BY problem_letter""",
                (contest["contest_id"],),
            )
            for p in c.fetchall():
                oj_info = f"{p['oj']} {p['oj_prob_code']}" if p["oj"] and p["oj_prob_code"] else (p["oj"] or "Vjudge")
                title_info = p["problem_title"] if p["problem_title"] != p["problem_letter"] else ""
                badge = f"[{problem_status_badge(p, ac_keys, tried_keys)}]"
                print(f"{badge:<4} {p['problem_letter']:<7} {p['cf_rating'] or 'N/A':<7} {p['primary_category'] or 'Uncategorized':<22} {oj_info:<16} {title_info}")
            print("============================================================\n")
    finally:
        conn.close()


def show_problem(args):
    conn = get_db()
    try:
        c = conn.cursor()

        if args.contest_id and args.letter:
            c.execute(
                """SELECT p.*, c.password as contest_password, c.title as full_contest_title
                   FROM problems p JOIN contests c ON p.contest_id = c.contest_id
                   WHERE p.contest_id = ? AND p.problem_letter = UPPER(?)""",
                (args.contest_id, args.letter.strip()),
            )
            probs = c.fetchall()
        else:
            search_term = args.search.strip()
            c.execute(
                """SELECT p.*, c.password as contest_password, c.title as full_contest_title
                   FROM problems p JOIN contests c ON p.contest_id = c.contest_id
                   WHERE p.problem_title LIKE ? OR p.oj_prob_code LIKE ?
                   ORDER BY p.contest_date DESC LIMIT 10""",
                (f"%{search_term}%", f"%{search_term}%"),
            )
            probs = c.fetchall()

        if not probs:
            print("No problem found matching criteria.")
            return

        for p in probs:
            print("============================================================")
            print(f"Problem {p['problem_letter']}: {p['problem_title']}")
            print(f"Contest:       {p['full_contest_title']} (ID: {p['contest_id']}, Date: {p['contest_date']})")
            print(f"Contest Pass:  {p['contest_password']}")
            print(f"Original OJ:   {p['oj']} {p['oj_prob_code']}")
            print(f"CF Rating:     {p['cf_rating']} ({p['difficulty_level']}, origin: {p['rating_origin']})")
            print(f"Category:      {p['primary_category']}")
            print(f"Tags:          {p['tags']}")
            print(f"Vjudge URL:    {p['vjudge_url']}")
            print(f"Contest URL:   {p['contest_url']}")
            print("============================================================\n")
    finally:
        conn.close()


def search_problems(args):
    conn = get_db()
    try:
        c = conn.cursor()

        conditions = []
        params = []

        if args.query:
            q_pat = f"%{args.query.strip()}%"
            conditions.append("(p.problem_title LIKE ? OR p.tags LIKE ? OR p.primary_category LIKE ? OR p.oj_prob_code LIKE ?)")
            params.extend([q_pat, q_pat, q_pat, q_pat])
        if args.category:
            conditions.append("p.primary_category LIKE ?")
            params.append(f"%{args.category}%")
        if args.min_rating is not None:
            conditions.append("p.cf_rating >= ?")
            params.append(args.min_rating)
        if args.max_rating is not None:
            conditions.append("p.cf_rating <= ?")
            params.append(args.max_rating)
        if args.oj:
            conditions.append("p.oj LIKE ?")
            params.append(f"%{args.oj}%")
        if args.type:
            conditions.append("p.contest_type LIKE ?")
            params.append(f"%{args.type}%")
        if args.keyword:
            kw_pat = f"%{args.keyword}%"
            conditions.append("(p.problem_title LIKE ? OR p.tags LIKE ?)")
            params.extend([kw_pat, kw_pat])

        where_clause = " WHERE " + " AND ".join(conditions) if conditions else ""
        fetch_limit = args.limit * 5 if args.unsolved else args.limit
        query_sql = f"""SELECT p.contest_id, p.contest_index, p.problem_letter, p.problem_title,
                               p.oj, p.oj_prob_code, p.cf_rating, p.difficulty_level, p.primary_category,
                               c.title as contest_title, c.password, p.contest_url
                        FROM problems p JOIN contests c ON p.contest_id = c.contest_id
                        {where_clause}
                        ORDER BY p.cf_rating ASC, p.contest_date DESC
                        LIMIT ?"""
        params.append(fetch_limit)

        c.execute(query_sql, params)
        rows = c.fetchall()
    finally:
        conn.close()

    ac_keys, tried_keys = load_status_sets()

    results = []
    for r in rows:
        st = problem_status_badge(r, ac_keys, tried_keys)
        if args.unsolved and st == "AC":
            continue
        results.append((r, st))
        if len(results) >= args.limit:
            break

    if not results:
        print("No problems found matching search criteria.")
        return

    print(f"Found {len(results)} problems (showing max {args.limit}):\n")
    print(f"{'St':<4} {'Contest ID':<11} {'Prob':<5} {'Rating':<7} {'Category':<22} {'OJ Code':<16} {'Title / Contest'}")
    print("-" * 85)
    for r, st in results:
        oj_code = f"{r['oj']} {r['oj_prob_code']}" if r["oj"] and r["oj_prob_code"] else ""
        badge = f"[{st}]"
        print(f"{badge:<4} {r['contest_id']:<11} {r['problem_letter']:<5} {r['cf_rating'] or 'N/A':<7} {r['primary_category'] or 'N/A':<22} {oj_code:<16} {r['problem_title']} ({r['contest_title']})")
        print(f"   -> URL: {r['contest_url']} | Password: {r['password']}")


def main():
    sh = _get_submit_helpers()
    if sh is not None and hasattr(sh, "enable_windows_console"):
        sh.enable_windows_console()
    elif hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="Query local VJudge Contests & Problems Database")
    subparsers = parser.add_subparsers(dest="command")

    # stats
    subparsers.add_parser("stats", help="Show overview statistics")

    # contest
    contest_p = subparsers.add_parser("contest", help="Lookup a contest by ID, index, or title keyword")
    contest_p.add_argument("query", help="Contest ID (e.g., 123456), index (e.g., 1), or title keyword (e.g., 'Practice')")

    # problem
    prob_p = subparsers.add_parser("problem", help="Lookup a specific problem")
    prob_p.add_argument("--contest-id", type=int, help="Contest ID")
    prob_p.add_argument("--letter", type=str, help="Problem Letter (e.g., A, B, H)")
    prob_p.add_argument("--search", type=str, help="Search by problem title or OJ code")

    # search
    search_p = subparsers.add_parser("search", help="Search problems by query, category, rating range, etc.")
    search_p.add_argument("query", nargs="?", default=None, help="Optional free-text query matching title, tags, category, or OJ code")
    search_p.add_argument("--category", type=str, help="Category (e.g. 'Dynamic Programming', 'Trees', 'Graphs', 'Math')")
    search_p.add_argument("--min-rating", type=int, help="Minimum CF rating")
    search_p.add_argument("--max-rating", type=int, help="Maximum CF rating")
    search_p.add_argument("--oj", type=str, help="OJ name (e.g., CodeForces, AtCoder, CSES, Gym)")
    search_p.add_argument("--type", type=str, help="Contest type (e.g., 'Team Forming', 'Beginner')")
    search_p.add_argument("--keyword", type=str, help="Keyword in problem title or tags")
    search_p.add_argument("--unsolved", action="store_true", help="Exclude problems already marked AC in submissions.json / cf_cache.json")
    search_p.add_argument("--limit", type=int, default=20, help="Max results (default: 20)")

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(1)

    if args.command == "stats":
        show_stats(args)
    elif args.command == "contest":
        show_contest(args)
    elif args.command == "problem":
        if not ((args.contest_id and args.letter) or args.search):
            print("Error: Specify either (--contest-id AND --letter) OR --search", file=sys.stderr)
            sys.exit(1)
        show_problem(args)
    elif args.command == "search":
        search_problems(args)


if __name__ == "__main__":
    main()
