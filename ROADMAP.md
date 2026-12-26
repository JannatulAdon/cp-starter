# CP Training Roadmap & Weekly Sprint

## Current Profile
- **CF Handle**: *(Run `python3 tools/cp_tracker.py sync-cf --handle YOUR_HANDLE`)*
- **Current Rating**: *(TBD)*
- **Strengths**: *(Fill in after syncing)*
- **Gaps to Target**: *(e.g., Binary Search, Graphs, Trees, DP, Data Structures)*

## Current Weekly Sprint Target
- `1` Timed Virtual / Live Contest (Div. 2/3/4 or AtCoder ABC)
- `2` Mandatory Upsolves from that contest
- `3+` Drills inside your current topic block
- `1+` Post-mortem logged via `python3 tools/cp_tracker.py mistake` whenever stuck > 10 min or hitting WA

## Phase 1: Foundations & Core Patterns
- **Phase 1A: Warmup & STL Habits**
  - [ ] Solve 5–10 problems at your comfort rating using CPH + `debug.h` + `Ctrl+Alt+S`
  - [ ] Run `tools/stress/stress.py` at least once on a practice bug
  - *(If you are currently 800–1000 rated, spend a few extra weeks solving Codeforces Div. 4 / Div. 3 A–B problems at your own pace before starting Phase 1B.)*
- **Phase 1B: Binary Search & Two Pointers Block**
  - [ ] [CF 1133C — Balanced Team (1200)](https://codeforces.com/problemset/problem/1133/C) -> sorted window / two pointers
  - [ ] [SPOJ AGGRCOW — Aggressive Cows](https://www.spoj.com/problems/AGGRCOW/) -> discrete Binary Search on Answer
  - [ ] [LightOJ 1076 — Get the Containers](https://lightoj.com/problem/get-the-containers) -> min-max Binary Search on Answer
  - [ ] [CF 251A — Points on Line (1300)](https://codeforces.com/problemset/problem/251/A) -> `upper_bound` counting & combinatorics
  - [ ] [CF 991C — Candies (1500)](https://codeforces.com/problemset/problem/991/C) -> Binary Search on Answer + decay check
  - [ ] [LightOJ 1043 — Triangle Partitioning](https://lightoj.com/problem/triangle-partitioning) -> floating-point Binary Search
  - [ ] [CF 670D2 — Magic Powder - 2 (1500)](https://codeforces.com/problemset/problem/670/D2) -> Find Largest Valid + overflow guard
  - [ ] **Phase 1B Mastery Gate** -> 2 unseen timed blind solves (30 min each, zero hints) before unlocking Phase 1C
- **Phase 1C: Graph & Basic Tree Core**
  - [ ] [CSES 1668 — Building Teams](https://cses.fi/problemset/task/1668) -> BFS/DFS bipartite 2-coloring
  - [ ] [CSES 1193 — Labyrinth](https://cses.fi/problemset/task/1193) -> BFS path reconstruction
  - [ ] [CSES 1194 — Monsters](https://cses.fi/problemset/task/1194) -> multi-source BFS
  - [ ] [CSES 1131 — Tree Diameter](https://cses.fi/problemset/task/1131) -> two-DFS farthest node
  - [ ] [CSES 1132 — Tree Distances I](https://cses.fi/problemset/task/1132) -> tree diameter endpoints
- **Phase 1D: Dynamic Programming Core**
  - [ ] [CF 433B — Kuriyama Mirai's Stones (1200)](https://codeforces.com/problemset/problem/433/B) -> prefix sums warmup
  - [ ] [CSES 1638 — Grid Paths](https://cses.fi/problemset/task/1638) -> grid DP
  - [ ] [AtCoder Educational DP Contest A–H](https://atcoder.jp/contests/dp) -> Frog 1 & 2, Vacation, Knapsack 1 & 2, LCS, Longest Path, Grid 1
  - [ ] [CSES 1130 — Tree Matching](https://cses.fi/problemset/task/1130) & [CF 161D — Distance in Tree](https://codeforces.com/problemset/problem/161/D)
- **Phase 1E: Segment Trees & Tree Queries**
  - [ ] [CF EDU — ITMO Segment Tree Part 1, Step 1 A–C](https://codeforces.com/edu/courses) -> point update + range query
  - [ ] [CF EDU — ITMO Segment Tree Part 1, Step 2 A–D](https://codeforces.com/edu/courses) -> associative merges & walking on tree
  - [ ] [CSES 1687 — Company Queries I](https://cses.fi/problemset/task/1687) & [CSES 1688 — Company Queries II](https://cses.fi/problemset/task/1688) -> Binary Lifting / LCA
- **Phase 1F: Timed Contests & Upsolving**
  - [ ] Weekly timed virtual Div. 3 / Div. 2 contest (+1/+2 upsolves)

## Phase 2 & Phase 3 Horizon
- **Phase 2 (1600–1900)**: Div. 2 D/E upsolving, Bridges & Articulation Points, SCC (Tarjan/Kosaraju), 2-SAT, Bitmask DP, Re-rooting DP.
- **Phase 3 (1900+ / ICPC Regionals)**: HLD, Centroid Decomposition, Flows (Dinic / MCMF), FFT/NTT, Suffix Automaton/Array.

## Notable Solves (Recent)
*(Add standout solves and key insights here after AC debriefs.)*

## Mistake & Post-Mortem Log
*(Root-cause post-mortems for WAs, TLEs, and 10-minute blocks — log with `python3 tools/cp_tracker.py mistake`)*
