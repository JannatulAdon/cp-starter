# 🚀 Cross-Platform CP Stress Tester

A multi-threaded, cross-platform (Windows 11 & Linux/macOS) stress-testing suite with automatic C++23/20/17 detection, hierarchical testcase minimization (`--shrink`), interactive problem support, crash/TLE hunting (`--hunt`), float tolerance, ASan/UBSan sanitizers (`--sanitize`), and a header-only generator library (`gen.hpp`).

## Quick Start

### Linux / macOS
```bash
python3 tools/stress/stress.py -s solve/sol.cpp -b tools/stress/brute.cpp -g tools/stress/gen.cpp --shrink
```

### Windows 11 (PowerShell / CMD)
```cmd
py -3 tools\stress\stress.py -s solve\sol.cpp -b tools\stress\brute.cpp -g tools\stress\gen.cpp --shrink
```

*(Binaries automatically compile into a temp directory if your workspace filesystem does not allow executing binaries directly, e.g. NTFS mounts on Linux.)*

## Files

| File | Purpose |
| --- | --- |
| `stress.py` | Main cross-platform stress-testing runner |
| `sol.cpp` | Starter optimized solution |
| `brute.cpp` | Starter brute-force solution |
| `gen.cpp` | Starter generator (with quick-reference cheat sheet at the top) |
| `gen.hpp` | Header-only generator library (arrays, trees, graphs, DAGs, strings, points) |
| `checker.cpp` | Optional special judge for problems with multiple valid answers |

## Common Commands

```bash
# Run continuously across all CPU cores and minimize the first counterexample
python3 tools/stress/stress.py -s solve/A.cpp -b tools/stress/brute.cpp -g tools/stress/gen.cpp -j auto --shrink

# Run 1000 tests or stop after 10 seconds
python3 tools/stress/stress.py -n 1000 -j auto
python3 tools/stress/stress.py --time 10s -j auto

# Hunt crashes / TLE without writing a brute force
python3 tools/stress/stress.py -s solve/A.cpp -g tools/stress/gen.cpp --hunt --sanitize -d 5s

# Test floating-point output within epsilon
python3 tools/stress/stress.py --float 1e-6

# Test interactive problem with an interactor
python3 tools/stress/stress.py -i interactor.cpp

# Test with a custom checker (multiple valid answers)
python3 tools/stress/stress.py -c checker.cpp

# Reproduce a specific seed or failing input.txt
python3 tools/stress/stress.py run 42
python3 tools/stress/stress.py run input.txt

# Reset starter templates or clean build cache
python3 tools/stress/stress.py new --force
python3 tools/stress/stress.py clean
```

## Notes

- On Linux, `--sanitize` needs `libasan` / `libubsan` (Fedora: `sudo dnf install libasan libubsan`; Ubuntu: included with `gcc`).
- On Windows, `stress.py` automatically passes `-Wl,--stack,268435456` so deep recursion does not hit MinGW's 2 MB default stack limit.
- When a failure is found, the minimized failing input is saved to `input.txt` in your current working directory.
