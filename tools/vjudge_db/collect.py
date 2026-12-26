#!/usr/bin/env python3
"""
Optional VJudge Contest & Problem Importer (stdlib only).
Builds/updates tools/vjudge_db/problems_database.sqlite in the exact schema
expected by query.py, cp_tracker.py, and submit_helpers.py.

Usage:
  python3 tools/vjudge_db/collect.py --contest 123456 [--password secret] [--type "Practice"] [--date 2026-01-15]
  python3 tools/vjudge_db/collect.py --csv my_contests.csv
  python3 tools/vjudge_db/collect.py --import-json saved_contest.json [--contest-id 123456] [--password secret]

Note:
  This script only fetches public HTTP pages and the public Codeforces API.
  If a contest requires login or is gated by a CAPTCHA/challenge, open it in
  your browser, export the contest's dataJson object to a .json file, and pass
  it via --import-json.
"""

import argparse
import csv
import html
import json
import os
import re
import sqlite3
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "problems_database.sqlite"

TAG_TO_CATEGORY = [
    ("dp", "Dynamic Programming"),
    ("trees", "Trees"),
    ("dfs and similar", "Graphs"),
    ("graphs", "Graphs"),
    ("shortest paths", "Graphs"),
    ("dsu", "Data Structures"),
    ("data structures", "Data Structures"),
    ("binary search", "Binary Search"),
    ("two pointers", "Two Pointers"),
    ("number theory", "Number Theory"),
    ("combinatorics", "Combinatorics"),
    ("math", "Math"),
    ("strings", "Strings"),
    ("geometry", "Geometry"),
    ("bitmasks", "Bitmasks"),
    ("greedy", "Greedy"),
    ("constructive algorithms", "Constructive"),
    ("sortings", "Sorting"),
    ("brute force", "Brute Force"),
    ("implementation", "Implementation"),
]


def enable_utf8_console() -> None:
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


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS contests (
            id INTEGER PRIMARY KEY,
            contest_id INTEGER UNIQUE,
            contest_index INTEGER,
            title TEXT,
            contest_type TEXT,
            date TEXT,
            link TEXT,
            password TEXT,
            problem_count INTEGER,
            avg_cf_rating INTEGER,
            min_cf_rating INTEGER,
            max_cf_rating INTEGER,
            difficulty_level TEXT,
            category_summary TEXT
        );
        CREATE TABLE IF NOT EXISTS problems (
            id INTEGER PRIMARY KEY,
            contest_id INTEGER,
            contest_index INTEGER,
            contest_title TEXT,
            contest_type TEXT,
            contest_date TEXT,
            problem_letter TEXT,
            problem_title TEXT,
            oj TEXT,
            oj_prob_code TEXT,
            vjudge_pid INTEGER,
            vjudge_url TEXT,
            origin_url TEXT,
            contest_url TEXT,
            cf_rating INTEGER,
            difficulty_level TEXT,
            rating_origin TEXT,
            primary_category TEXT,
            tags TEXT,
            FOREIGN KEY(contest_id) REFERENCES contests(contest_id)
        );
        CREATE INDEX IF NOT EXISTS idx_prob_date ON problems(contest_date);
        CREATE INDEX IF NOT EXISTS idx_prob_category ON problems(primary_category);
        CREATE INDEX IF NOT EXISTS idx_prob_type ON problems(contest_type);
        CREATE INDEX IF NOT EXISTS idx_contests_index ON contests(contest_index);
        CREATE INDEX IF NOT EXISTS idx_contests_type_date ON contests(contest_type, date);
        CREATE INDEX IF NOT EXISTS idx_prob_contest_letter ON problems(contest_id, problem_letter);
        CREATE INDEX IF NOT EXISTS idx_prob_oj_code ON problems(oj, oj_prob_code);
        CREATE INDEX IF NOT EXISTS idx_prob_oj_code_upper ON problems(UPPER(oj), UPPER(oj_prob_code), contest_date DESC);
        CREATE INDEX IF NOT EXISTS idx_prob_rating_date ON problems(cf_rating ASC, contest_date DESC);
        CREATE INDEX IF NOT EXISTS idx_prob_difficulty_rating ON problems(difficulty_level, cf_rating);
        """
    )
    conn.commit()


def parse_contest_id(raw: str) -> int:
    s = str(raw or "").strip()
    if s.isdigit():
        return int(s)
    m = re.search(r"vjudge\.net/contest/(\d+)", s, re.IGNORECASE)
    if m:
        return int(m.group(1))
    raise ValueError(f"Could not extract numeric VJudge contest ID from '{raw}'")


def difficulty_band(rating) -> str:
    if rating is None:
        return "Unrated"
    r = int(rating)
    if r < 1200:
        return "Easy"
    if r < 1600:
        return "Medium"
    if r < 2000:
        return "Hard"
    return "Expert"


def categorize_tags(tags: list[str]) -> str:
    low = {t.strip().lower() for t in tags if t}
    for tag, label in TAG_TO_CATEGORY:
        if tag in low:
            return label
    return "Uncategorized"


def fetch_cf_problemset_map(timeout: float = 15.0) -> dict[str, dict]:
    """Fetch public Codeforces problem ratings & tags (best-effort)."""
    url = "https://codeforces.com/api/problemset.problems"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "cp-starter-vjudge-collect/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if payload.get("status") != "OK":
            return {}
        out: dict[str, dict] = {}
        for prob in (payload.get("result") or {}).get("problems") or []:
            cid = prob.get("contestId")
            idx = prob.get("index")
            if not cid or not idx:
                continue
            code = f"{cid}{str(idx).upper()}"
            out[code] = {
                "rating": prob.get("rating"),
                "tags": prob.get("tags") or [],
                "name": prob.get("name") or "",
            }
        return out
    except Exception as exc:
        print(f"  [warn] Could not fetch Codeforces problemset metadata ({exc}); continuing without CF enrichment.")
        return {}


def fetch_vjudge_contest_json(contest_id: int, timeout: float = 15.0) -> dict:
    """Fetch public VJudge contest HTML and parse embedded dataJson."""
    url = f"https://vjudge.net/contest/{contest_id}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; cp-starter-collector/1.0)",
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            page = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(
            f"HTTP {exc.code} fetching {url}. If the contest requires login or is gated by a challenge, "
            "open it in your browser, save its dataJson to a .json file, and use --import-json."
        ) from exc
    except Exception as exc:
        raise RuntimeError(f"Network error fetching {url}: {exc}") from exc

    low = page.lower()
    if "cf-challenge" in low or "turnstile" in low or "verify you are human" in low:
        raise RuntimeError(
            f"VJudge returned a bot-verification challenge for contest {contest_id}. "
            "This script does not bypass challenges; export dataJson from your browser and use --import-json."
        )

    m = re.search(
        r'<textarea[^>]*name=["\']dataJson["\'][^>]*>(.*?)</textarea>',
        page,
        re.IGNORECASE | re.DOTALL,
    )
    if not m:
        raise RuntimeError(
            f"Could not find dataJson in {url} (the contest may be private/password-protected or require login). "
            "Save the contest dataJson from your browser and import it with --import-json."
        )

    raw_json = html.unescape(m.group(1)).strip()
    return json.loads(raw_json)


def upsert_contest(
    conn: sqlite3.Connection,
    data: dict,
    *,
    contest_id_override: int | None = None,
    password: str = "",
    contest_type: str = "Practice",
    date_str: str = "",
    cf_map: dict[str, dict] | None = None,
) -> tuple[int, int]:
    cf_map = cf_map or {}
    contest_id = int(contest_id_override or data.get("id") or data.get("contestId") or 0)
    if contest_id <= 0:
        raise ValueError("Contest JSON is missing 'id'; pass --contest-id <ID>.")

    title = str(data.get("title") or f"VJudge Contest {contest_id}").strip()
    begin_ms = data.get("begin")
    if not date_str:
        if isinstance(begin_ms, (int, float)) and begin_ms > 0:
            date_str = datetime.fromtimestamp(begin_ms / 1000.0).strftime("%Y-%m-%d")
        else:
            date_str = datetime.now().strftime("%Y-%m-%d")

    link = f"https://vjudge.net/contest/{contest_id}"
    raw_problems = data.get("problems") or []

    # Preserve existing contest_index or assign next
    existing = conn.execute(
        "SELECT contest_index, password, contest_type FROM contests WHERE contest_id = ?",
        (contest_id,),
    ).fetchone()
    if existing:
        contest_index = int(existing[0])
        if not password:
            password = str(existing[1] or "")
        if contest_type == "Practice" and existing[2]:
            contest_type = str(existing[2])
    else:
        max_idx = conn.execute("SELECT COALESCE(MAX(contest_index), 0) FROM contests").fetchone()[0]
        contest_index = int(max_idx) + 1

    ratings: list[int] = []
    cat_counts: dict[str, int] = {}
    parsed_probs = []

    for p in raw_problems:
        letter = str(p.get("num") or p.get("letter") or "").strip().upper()
        if not letter:
            continue
        oj = str(p.get("oj") or "").strip()
        code = str(p.get("probNum") or p.get("oj_prob_code") or "").strip()
        ptitle = str(p.get("title") or letter).strip()
        vjudge_pid = p.get("pid")
        vjudge_url = f"https://vjudge.net/problem/{oj}-{code}" if oj and code else ""
        contest_url = f"https://vjudge.net/contest/{contest_id}#problem/{letter}"

        origin_url = ""
        cf_rating = p.get("cf_rating")
        tags = []
        rating_origin = ""
        if oj.lower() == "codeforces" and code:
            m_cf = re.fullmatch(r"(\d+)([A-Za-z0-9]+)", code)
            if m_cf:
                origin_url = f"https://codeforces.com/problemset/problem/{m_cf.group(1)}/{m_cf.group(2).upper()}"
            info = cf_map.get(code.upper())
            if info:
                if info.get("rating") is not None:
                    cf_rating = int(info["rating"])
                    rating_origin = "codeforces_api"
                tags = list(info.get("tags") or [])
        elif oj.lower() == "cses" and code:
            origin_url = f"https://cses.fi/problemset/task/{code}"
        elif oj.lower() == "spoj" and code:
            origin_url = f"https://www.spoj.com/problems/{code}/"

        if isinstance(p.get("tags"), list) and not tags:
            tags = [str(t) for t in p["tags"]]
        elif isinstance(p.get("tags"), str) and not tags:
            tags = [t.strip() for t in p["tags"].split(",") if t.strip()]

        if cf_rating is not None:
            cf_rating = int(cf_rating)
            ratings.append(cf_rating)
        diff = difficulty_band(cf_rating)
        primary_cat = str(p.get("primary_category") or categorize_tags(tags)).strip() or "Uncategorized"
        cat_counts[primary_cat] = cat_counts.get(primary_cat, 0) + 1

        parsed_probs.append(
            (
                contest_id,
                contest_index,
                title,
                contest_type,
                date_str,
                letter,
                ptitle,
                oj,
                code,
                int(vjudge_pid) if isinstance(vjudge_pid, int) else None,
                vjudge_url,
                origin_url,
                contest_url,
                cf_rating,
                diff,
                rating_origin,
                primary_cat,
                ", ".join(tags),
            )
        )

    avg_r = round(sum(ratings) / len(ratings)) if ratings else None
    min_r = min(ratings) if ratings else None
    max_r = max(ratings) if ratings else None
    cat_summary = ", ".join(
        f"{k} ({v})" for k, v in sorted(cat_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    )

    conn.execute("DELETE FROM problems WHERE contest_id = ?", (contest_id,))
    conn.execute(
        """
        INSERT INTO contests (
            contest_id, contest_index, title, contest_type, date, link, password,
            problem_count, avg_cf_rating, min_cf_rating, max_cf_rating, difficulty_level, category_summary
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(contest_id) DO UPDATE SET
            title = excluded.title,
            contest_type = excluded.contest_type,
            date = excluded.date,
            link = excluded.link,
            password = excluded.password,
            problem_count = excluded.problem_count,
            avg_cf_rating = excluded.avg_cf_rating,
            min_cf_rating = excluded.min_cf_rating,
            max_cf_rating = excluded.max_cf_rating,
            difficulty_level = excluded.difficulty_level,
            category_summary = excluded.category_summary
        """,
        (
            contest_id,
            contest_index,
            title,
            contest_type,
            date_str,
            link,
            password,
            len(parsed_probs),
            avg_r,
            min_r,
            max_r,
            difficulty_band(avg_r),
            cat_summary,
        ),
    )
    conn.executemany(
        """
        INSERT INTO problems (
            contest_id, contest_index, contest_title, contest_type, contest_date,
            problem_letter, problem_title, oj, oj_prob_code, vjudge_pid, vjudge_url,
            origin_url, contest_url, cf_rating, difficulty_level, rating_origin,
            primary_category, tags
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        parsed_probs,
    )
    conn.commit()
    return contest_id, len(parsed_probs)


def main() -> None:
    enable_utf8_console()
    parser = argparse.ArgumentParser(description="Optional VJudge contest collector/importer.")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--contest", help="VJudge contest ID or URL")
    src.add_argument("--csv", help="CSV file with columns: contest_id_or_url,password,contest_type,date")
    src.add_argument("--import-json", help="Offline saved VJudge contest dataJson file")

    parser.add_argument("--contest-id", type=int, help="Override contest ID (useful with --import-json)")
    parser.add_argument("--password", default="", help="Optional contest password to store locally")
    parser.add_argument("--type", dest="contest_type", default="Practice", help="Contest type label")
    parser.add_argument("--date", default="", help="Override date (YYYY-MM-DD)")
    parser.add_argument("--no-cf-api", action="store_true", help="Skip fetching Codeforces problem ratings/tags")
    args = parser.parse_args()

    conn = sqlite3.connect(DB_PATH)
    try:
        init_db(conn)
        cf_map = {} if args.no_cf_api else fetch_cf_problemset_map()

        if args.import_json:
            jpath = Path(args.import_json)
            if not jpath.is_file():
                print(f"Error: JSON file not found: {jpath}", file=sys.stderr)
                sys.exit(1)
            data = json.loads(jpath.read_text(encoding="utf-8"))
            cid, count = upsert_contest(
                conn,
                data,
                contest_id_override=args.contest_id,
                password=args.password,
                contest_type=args.contest_type,
                date_str=args.date,
                cf_map=cf_map,
            )
            print(f"✅ Imported contest {cid} ({count} problems) into {DB_PATH.name}")
            return

        if args.contest:
            cid = parse_contest_id(args.contest)
            data = fetch_vjudge_contest_json(cid)
            cid, count = upsert_contest(
                conn,
                data,
                contest_id_override=cid,
                password=args.password,
                contest_type=args.contest_type,
                date_str=args.date,
                cf_map=cf_map,
            )
            print(f"✅ Collected contest {cid} ({count} problems) into {DB_PATH.name}")
            return

        csv_path = Path(args.csv)
        if not csv_path.is_file():
            print(f"Error: CSV file not found: {csv_path}", file=sys.stderr)
            sys.exit(1)
        ok_cnt = 0
        fail_cnt = 0
        with open(csv_path, "r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                raw_id = (row.get("contest_id_or_url") or "").strip()
                if not raw_id or raw_id.startswith("#"):
                    continue
                try:
                    cid = parse_contest_id(raw_id)
                    data = fetch_vjudge_contest_json(cid)
                    pw = (row.get("password") or "").strip()
                    ctype = (row.get("contest_type") or "Practice").strip()
                    dstr = (row.get("date") or "").strip()
                    cid, count = upsert_contest(
                        conn,
                        data,
                        contest_id_override=cid,
                        password=pw,
                        contest_type=ctype,
                        date_str=dstr,
                        cf_map=cf_map,
                    )
                    print(f"✅ Collected contest {cid} ({count} problems)")
                    ok_cnt += 1
                except Exception as exc:
                    print(f"⚠ Skipped '{raw_id}': {exc}")
                    fail_cnt += 1
        print(f"Done: {ok_cnt} imported, {fail_cnt} skipped.")
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
