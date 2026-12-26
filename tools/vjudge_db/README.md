# Optional Local VJudge Database

The core CP toolkit works **100% without this database**. Keep it empty if you only solve on Codeforces, CSES, AtCoder, or live contests.

If you want a searchable offline archive of your own university/club VJudge contests (with passwords, CF ratings, tags, and `[AC]`/`[TRY]` badges), build your own local `problems_database.sqlite` using `collect.py`. It is listed in `.gitignore` so your private contest passwords are never pushed to GitHub.

## 1. Collect a Public Contest
```bash
python3 tools/vjudge_db/collect.py --contest 123456 --password mypass --type "Team Forming"
```

## 2. Import Multiple Contests from CSV
Copy `contests.example.csv` to `my_contests.csv`, fill in your own contest IDs/URLs, and run:
```bash
python3 tools/vjudge_db/collect.py --csv my_contests.csv
```

## 3. Offline Import (If a Contest Needs Login / Challenge)
If VJudge asks for login or a bot-verification check, `collect.py` will stop cleanly instead of trying to bypass it. You can still import the contest manually:
1. Open the contest in your browser while logged in.
2. Save the JSON inside `<textarea name="dataJson">...</textarea>` to a local file (e.g. `contest.json`).
3. Run:
   ```bash
   python3 tools/vjudge_db/collect.py --import-json contest.json --contest-id 123456 --password mypass
   ```

## 4. Query Your Archive
```bash
python3 tools/vjudge_db/query.py stats
python3 tools/vjudge_db/query.py contest 123456
python3 tools/vjudge_db/query.py search --category "Dynamic Programming" --min-rating 1200 --max-rating 1600 --unsolved
python3 tools/cp_tracker.py recommend --topic Graphs --min-rating 1200 --max-rating 1500
```
