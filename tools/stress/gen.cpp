/*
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
    cout << a << "\n";                    // Automatically prints space-separated!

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
    for (auto [u, v] : edges) cout << u << " " << v << "\n";

 📌 5. GRAPHS, BIPARTITE & DAGs (n vertices, m edges):
    auto g = rnd.graph(n, m, false, true); // Undirected connected simple graph
    auto dg = rnd.graph(n, m, true, true); // Directed connected simple graph
    auto bip = rnd.bipartite(n1, n2, m);   // Bipartite graph with m edges
    auto dag = rnd.dag(n, m);              // Directed Acyclic Graph (DAG)
    // Weighted edges:
    auto w_edges = rnd.weighted_edges(edges, 1, 100); // (u, v, weight)
    for (auto [u, v, w] : w_edges) cout << u << " " << v << " " << w << "\n";

 📌 6. MULTIPLE TEST CASES (T):
    int t = rnd.next(1, 5);
    cout << t << "\n";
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
    cout << n << "\n";

    // Example: generate random array of n integers between 1 and 20
    auto a = rnd.array(n, 1, 20);
    cout << a << "\n";

    return 0;
}
