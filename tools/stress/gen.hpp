#pragma once
#ifndef GEN_HPP
#define GEN_HPP

#include <iostream>
#include <vector>
#include <string>
#include <random>
#include <chrono>
#include <algorithm>
#include <numeric>
#include <set>
#include <map>
#include <tuple>
#include <limits>
#include <cassert>
#include <cstdint>

namespace cputil {

enum class TreeType {
    Random,      // Random recursive tree (logarithmic depth)
    Prufer,      // Uniformly random labeled Cayley tree via O(N) Prufer decoding (sqrt(N) depth)
    Bamboo,      // Line graph: 1 - 2 - 3 - ... - N (worst-case for recursion depth)
    Star,        // Node 1 connected to all other nodes (worst-case for max degree)
    Binary,      // Complete/random binary tree
    Caterpillar, // Central spine with attached leaves
    Any          // Randomly selects one of the above topologies to stress all edge cases!
};

class RandomGenerator {
private:
    std::mt19937_64 rng;

public:
    RandomGenerator() {
        auto time_seed = static_cast<uint64_t>(std::chrono::high_resolution_clock::now().time_since_epoch().count());
        std::random_device rd;
        uint64_t rd_seed = (static_cast<uint64_t>(rd()) << 32) ^ rd();
        seed(time_seed ^ rd_seed);
    }

    void seed(uint64_t s) {
        rng.seed(s);
    }

    void init(int argc, char* argv[]) {
        if (argc > 1) {
            try {
                uint64_t s = std::stoull(argv[1]);
                seed(s);
                return;
            } catch (...) {
                // Ignore parse errors, fallback to default seed
            }
        }
        auto time_seed = static_cast<uint64_t>(std::chrono::high_resolution_clock::now().time_since_epoch().count());
        std::random_device rd;
        uint64_t rd_seed = (static_cast<uint64_t>(rd()) << 32) ^ rd();
        seed(time_seed ^ rd_seed);
    }

    // Uniform random integer in [l, r]
    long long next(long long l, long long r) {
        assert(l <= r && "rnd.next(l, r): l must be <= r");
        std::uniform_int_distribution<long long> dist(l, r);
        return dist(rng);
    }

    // Uniform random integer in [0, n - 1]
    long long next(long long n) {
        assert(n > 0 && "rnd.next(n): n must be > 0");
        return next(0, n - 1);
    }

    // Uniform random real number in [l, r]
    double real(double l, double r) {
        assert(l <= r && "rnd.real(l, r): l must be <= r");
        std::uniform_real_distribution<double> dist(l, r);
        return dist(rng);
    }

    // Returns true with probability p (0.0 <= p <= 1.0)
    bool prob(double p) {
        if (p <= 0.0) return false;
        if (p >= 1.0) return true;
        return real(0.0, 1.0) < p;
    }

    // Choose random element from vector
    template <typename T>
    const T& choice(const std::vector<T>& v) {
        assert(!v.empty() && "rnd.choice(v): vector must not be empty");
        return v[next(v.size())];
    }

    // Choose random element from initializer list
    template <typename T>
    T choice(std::initializer_list<T> list) {
        assert(list.size() > 0 && "rnd.choice(list): list must not be empty");
        auto it = list.begin();
        std::advance(it, next(list.size()));
        return *it;
    }

    // Shuffle a container in-place
    template <typename Container>
    void shuffle(Container& c) {
        std::shuffle(std::begin(c), std::end(c), rng);
    }

    // Random permutation of numbers from start to start + n - 1
    std::vector<int> perm(int n, int start = 1) {
        assert(n >= 0 && "rnd.perm(n): n must be >= 0");
        std::vector<int> p(n);
        std::iota(p.begin(), p.end(), start);
        shuffle(p);
        return p;
    }

    // Random array of length n with elements in [l, r]
    std::vector<long long> array(int n, long long l, long long r) {
        assert(n >= 0 && "rnd.array(n): n must be >= 0");
        std::vector<long long> res(n);
        for (int i = 0; i < n; ++i) {
            res[i] = next(l, r);
        }
        return res;
    }

    // Random array of n distinct elements in [l, r] (overflow-safe across full 64-bit range)
    std::vector<long long> distinct(int n, long long l, long long r) {
        assert(n >= 0 && "rnd.distinct(n, l, r): n must be >= 0");
        assert(l <= r && "rnd.distinct(n, l, r): l must be <= r");
        if (n == 0) return {};

        unsigned long long range_m1 = static_cast<unsigned long long>(r) - static_cast<unsigned long long>(l);
        assert((range_m1 == std::numeric_limits<unsigned long long>::max() ||
                static_cast<unsigned long long>(n) <= range_m1 + 1ULL) &&
               "rnd.distinct(n, l, r): range must be >= n");

        std::vector<long long> res;
        res.reserve(n);

        if (range_m1 < static_cast<unsigned long long>(std::numeric_limits<long long>::max())) {
            // Floyd's sampling algorithm (O(n) time and space, zero rejection stalls)
            long long range = static_cast<long long>(range_m1) + 1;
            std::set<long long> chosen;
            for (long long j = range - n; j < range; ++j) {
                long long t = next(0, j);
                if (chosen.find(t) != chosen.end()) {
                    chosen.insert(j);
                } else {
                    chosen.insert(t);
                }
            }
            for (auto val : chosen) {
                long long actual = static_cast<long long>(static_cast<unsigned long long>(l) + static_cast<unsigned long long>(val));
                res.push_back(actual);
            }
        } else {
            // Range exceeds 9.22e18: direct sampling into set has near-zero collision rate
            std::set<long long> chosen;
            while (static_cast<int>(chosen.size()) < n) {
                chosen.insert(next(l, r));
            }
            for (auto val : chosen) {
                res.push_back(val);
            }
        }
        shuffle(res);
        return res;
    }

    // Uniformly random partition (composition) of a sum into n integers, each >= min_val
    // Uses exact Stars-and-Bars combinatorics so every valid partition is equally likely
    std::vector<long long> partition(long long sum, int n, long long min_val = 1) {
        assert(n > 0 && "rnd.partition(sum, n): n must be > 0");
        assert(sum >= 1LL * n * min_val && "rnd.partition: sum must be >= n * min_val");
        if (n == 1) return {sum};

        long long remaining = sum - 1LL * n * min_val;
        if (remaining == 0) {
            return std::vector<long long>(n, min_val);
        }

        // Choose n - 1 distinct bar positions in [0, remaining + n - 2]
        auto bars = distinct(n - 1, 0, remaining + n - 2);
        std::sort(bars.begin(), bars.end());

        std::vector<long long> res(n);
        res[0] = min_val + bars[0];
        for (int i = 1; i < n - 1; ++i) {
            res[i] = min_val + (bars[i] - bars[i - 1] - 1);
        }
        res[n - 1] = min_val + ((remaining + n - 2) - bars[n - 2]);
        return res;
    }

    // Random interval [L, R] within [l, r] such that R - L >= min_len
    std::pair<long long, long long> interval(long long l, long long r, long long min_len = 0) {
        assert(min_len >= 0 && "rnd.interval: min_len must be >= 0");
        assert(l + min_len <= r && "rnd.interval: l + min_len must be <= r");
        if (min_len == 0) {
            long long a = next(l, r);
            long long b = next(l, r);
            if (a > b) std::swap(a, b);
            return {a, b};
        }
        long long L = next(l, r - min_len);
        long long R = next(L + min_len, r);
        return {L, R};
    }

    // Vector of n random intervals [L_i, R_i] within [l, r]
    std::vector<std::pair<long long, long long>> intervals(int n, long long l, long long r, long long min_len = 0) {
        assert(n >= 0 && "rnd.intervals(n): n must be >= 0");
        std::vector<std::pair<long long, long long>> res;
        res.reserve(n);
        for (int i = 0; i < n; ++i) {
            res.push_back(interval(l, r, min_len));
        }
        return res;
    }

    // Generate n 2D points (x, y) in [lx, rx] x [ly, ry]
    std::vector<std::pair<long long, long long>> points(int n, long long lx, long long rx, long long ly, long long ry, bool unique_points = true) {
        assert(n >= 0 && "rnd.points(n): n must be >= 0");
        assert(lx <= rx && ly <= ry && "rnd.points: invalid coordinate bounds");
        if (n == 0) return {};

        if (!unique_points) {
            std::vector<std::pair<long long, long long>> res(n);
            for (int i = 0; i < n; ++i) {
                res[i] = {next(lx, rx), next(ly, ry)};
            }
            return res;
        }

        unsigned long long span_x = static_cast<unsigned long long>(rx) - static_cast<unsigned long long>(lx);
        unsigned long long span_y = static_cast<unsigned long long>(ry) - static_cast<unsigned long long>(ly);
        // Check if total grid size fits in a 1D index for Floyd sampling (avoiding uint64 overflow)
        if (span_x < 1000000000ULL && span_y < 1000000000ULL) {
            unsigned long long dx = span_x + 1ULL;
            unsigned long long dy = span_y + 1ULL;
            if (dx * dy <= static_cast<unsigned long long>(std::numeric_limits<long long>::max())) {
                long long total = static_cast<long long>(dx * dy);
                assert(n <= total && "rnd.points: requested more unique points than grid capacity");
                auto idx_list = distinct(n, 0, total - 1);
                std::vector<std::pair<long long, long long>> res;
                res.reserve(n);
                long long w = static_cast<long long>(dy);
                for (long long idx : idx_list) {
                    res.emplace_back(lx + (idx / w), ly + (idx % w));
                }
                return res;
            }
        }

        std::set<std::pair<long long, long long>> chosen;
        while (static_cast<int>(chosen.size()) < n) {
            chosen.emplace(next(lx, rx), next(ly, ry));
        }
        std::vector<std::pair<long long, long long>> res(chosen.begin(), chosen.end());
        shuffle(res);
        return res;
    }

    // Random string of given length with characters from [from, to]
    std::string string(int len, char from = 'a', char to = 'z') {
        assert(len >= 0 && "rnd.string(len): len must be >= 0");
        assert(from <= to && "rnd.string: from must be <= to");
        std::string s(len, ' ');
        for (int i = 0; i < len; ++i) {
            s[i] = static_cast<char>(next(from, to));
        }
        return s;
    }

    // Random string chosen from given charset
    std::string string(int len, const std::string& charset) {
        assert(len >= 0 && "rnd.string(len, charset): len must be >= 0");
        assert(!charset.empty() && "rnd.string: charset must not be empty");
        std::string s(len, ' ');
        for (int i = 0; i < len; ++i) {
            s[i] = charset[next(charset.size())];
        }
        return s;
    }

    // Random binary string
    std::string binary_string(int len) {
        return string(len, "01");
    }

    // Random palindrome string with range
    std::string palindrome(int len, char from = 'a', char to = 'z') {
        assert(len >= 0 && "rnd.palindrome(len): len must be >= 0");
        std::string half = string((len + 1) / 2, from, to);
        std::string s = half;
        for (int i = len / 2 - 1; i >= 0; --i) {
            s += half[i];
        }
        return s;
    }

    // Random palindrome string from charset
    std::string palindrome(int len, const std::string& charset) {
        assert(len >= 0 && "rnd.palindrome(len, charset): len must be >= 0");
        assert(!charset.empty() && "rnd.palindrome: charset must not be empty");
        std::string half = string((len + 1) / 2, charset);
        std::string s = half;
        for (int i = len / 2 - 1; i >= 0; --i) {
            s += half[i];
        }
        return s;
    }

    // Uniformly random regular (balanced) bracket sequence of length 2 * n (exact Catalan distribution)
    std::string rbs(int n, char open_ch = '(', char close_ch = ')') {
        assert(n >= 0 && "rnd.rbs: n must be >= 0");
        std::string s;
        s.reserve(2 * n);
        int o = n, c = n;
        while (o > 0 || c > 0) {
            if (o == 0) {
                s += close_ch;
                c--;
            } else {
                // Exact ballot transition probability: P(open) = o * (c - o + 2) / ((o + c) * (c - o + 1))
                double p_open = static_cast<double>(1LL * o * (c - o + 2)) / static_cast<double>(1LL * (o + c) * (c - o + 1));
                if (prob(p_open)) {
                    s += open_ch;
                    o--;
                } else {
                    s += close_ch;
                    c--;
                }
            }
        }
        return s;
    }

    // ========================================================
    // Tree Generators
    // ========================================================
    std::vector<std::pair<int, int>> tree(int n, int start = 1, TreeType type = TreeType::Random, bool shuffle_labels = true) {
        assert(n >= 1 && "rnd.tree(n): n must be >= 1");
        if (n == 1) return {};

        if (type == TreeType::Any) {
            static const std::vector<TreeType> all_types = {
                TreeType::Random, TreeType::Prufer, TreeType::Bamboo,
                TreeType::Star, TreeType::Binary, TreeType::Caterpillar
            };
            type = choice(all_types);
        }

        std::vector<std::pair<int, int>> edges;
        edges.reserve(n - 1);

        if (type == TreeType::Bamboo) {
            for (int i = 0; i < n - 1; ++i) {
                edges.emplace_back(i, i + 1);
            }
        } else if (type == TreeType::Star) {
            for (int i = 1; i < n; ++i) {
                edges.emplace_back(0, i);
            }
        } else if (type == TreeType::Binary) {
            for (int i = 1; i < n; ++i) {
                edges.emplace_back((i - 1) / 2, i);
            }
        } else if (type == TreeType::Caterpillar) {
            int spine_len = std::max(2, static_cast<int>(next(2, std::max(2, n / 2))));
            for (int i = 0; i < spine_len - 1; ++i) {
                edges.emplace_back(i, i + 1);
            }
            for (int i = spine_len; i < n; ++i) {
                edges.emplace_back(next(0, spine_len - 1), i);
            }
        } else if (type == TreeType::Prufer) {
            if (n == 2) {
                edges.emplace_back(0, 1);
            } else {
                // O(N) linear-time Prufer code decoding (uniform over all N^(N-2) labeled trees)
                std::vector<int> prufer(n - 2);
                std::vector<int> deg(n, 0);
                for (int i = 0; i < n - 2; ++i) {
                    prufer[i] = static_cast<int>(next(0, n - 1));
                    deg[prufer[i]]++;
                }
                int ptr = 0;
                while (deg[ptr] != 0) ptr++;
                int leaf = ptr;
                for (int v : prufer) {
                    edges.emplace_back(leaf, v);
                    if (--deg[v] == 0 && v < ptr) {
                        leaf = v;
                    } else {
                        ptr++;
                        while (ptr < n && deg[ptr] != 0) ptr++;
                        leaf = ptr;
                    }
                }
                edges.emplace_back(leaf, n - 1);
            }
        } else {
            // Random recursive tree (random parent attachment)
            for (int i = 1; i < n; ++i) {
                int parent = static_cast<int>(next(0, i - 1));
                edges.emplace_back(parent, i);
            }
        }

        if (shuffle_labels) {
            auto p = perm(n, 0);
            for (auto& [u, v] : edges) {
                u = p[u];
                v = p[v];
                if (prob(0.5)) std::swap(u, v);
            }
            shuffle(edges);
        }

        // Adjust 1-based or specified start
        if (start != 0) {
            for (auto& [u, v] : edges) {
                u += start;
                v += start;
            }
        }

        return edges;
    }

    // 1D Index <-> 2D Edge helpers for O(M) collision-free generation
    static std::pair<int, int> idx_to_uv(long long idx, int n) {
        long long low = 0, high = n - 2, u = 0;
        while (low <= high) {
            long long mid = (low + high) / 2;
            long long edges_before = mid * n - mid * (mid + 1) / 2;
            if (edges_before <= idx) {
                u = mid;
                low = mid + 1;
            } else {
                high = mid - 1;
            }
        }
        long long edges_before = u * n - u * (u + 1) / 2;
        long long v = u + 1 + (idx - edges_before);
        return {static_cast<int>(u), static_cast<int>(v)};
    }

    static long long uv_to_idx(int u, int v, int n) {
        if (u > v) std::swap(u, v);
        return 1LL * u * n - 1LL * u * (u + 1) / 2 + (v - u - 1);
    }

    static std::pair<int, int> dir_idx_to_uv(long long idx, int n) {
        int u = static_cast<int>(idx / (n - 1));
        int offset = static_cast<int>(idx % (n - 1));
        int v = (offset < u) ? offset : offset + 1;
        return {u, v};
    }

    static long long dir_uv_to_idx(int u, int v, int n) {
        return 1LL * u * (n - 1) + (v < u ? v : v - 1);
    }

    // Binary search for the k-th available index skipping sorted excluded elements in O(log |T|)
    static long long get_kth_available(long long k, const std::vector<long long>& T) {
        long long low = 0, high = static_cast<long long>(T.size()) - 1;
        long long excluded_before = 0;
        while (low <= high) {
            long long mid = (low + high) / 2;
            if (T[mid] - mid <= k) {
                excluded_before = mid + 1;
                low = mid + 1;
            } else {
                high = mid - 1;
            }
        }
        return k + excluded_before;
    }

    // ========================================================
    // Graph Generators
    // ========================================================
    // Generates a simple undirected/directed graph in O(M log N) time without rejection stalls
    std::vector<std::pair<int, int>> graph(int n, int m, bool directed = false, bool connected = true, int start = 1) {
        assert(n >= 1 && "rnd.graph(n, m): n must be >= 1");
        assert(m >= 0 && "rnd.graph(n, m): m must be >= 0");
        long long max_m = directed ? 1LL * n * (n - 1) : 1LL * n * (n - 1) / 2;
        assert(m <= max_m && "rnd.graph(n, m): m exceeds max possible simple edges");
        if (connected && n > 1) {
            assert(m >= n - 1 && "rnd.graph: connected graph must have m >= n - 1");
        }
        if (n <= 1 || m <= 0) return {};

        std::vector<std::pair<int, int>> edges;
        edges.reserve(m);

        if (!directed) {
            if (connected && n > 1) {
                auto st = tree(n, 0, TreeType::Random, false);
                std::vector<long long> T;
                T.reserve(n - 1);
                for (auto [u, v] : st) {
                    T.push_back(uv_to_idx(u, v, n));
                }
                std::sort(T.begin(), T.end());

                for (long long t_idx : T) {
                    edges.push_back(idx_to_uv(t_idx, n));
                }

                long long need = m - (n - 1);
                if (need > 0) {
                    long long avail_range = max_m - (n - 1);
                    auto extra_k = distinct(static_cast<int>(need), 0, avail_range - 1);
                    for (long long k : extra_k) {
                        edges.push_back(idx_to_uv(get_kth_available(k, T), n));
                    }
                }
            } else {
                auto chosen_idx = distinct(m, 0, max_m - 1);
                for (long long idx : chosen_idx) {
                    edges.push_back(idx_to_uv(idx, n));
                }
            }
        } else {
            // Directed graph
            if (connected && n > 1) {
                auto st = tree(n, 0, TreeType::Random, false);
                std::vector<long long> T;
                T.reserve(n - 1);
                for (auto [u, v] : st) {
                    if (prob(0.5)) std::swap(u, v);
                    T.push_back(dir_uv_to_idx(u, v, n));
                }
                std::sort(T.begin(), T.end());

                for (long long t_idx : T) {
                    edges.push_back(dir_idx_to_uv(t_idx, n));
                }

                long long need = m - (n - 1);
                if (need > 0) {
                    long long avail_range = max_m - (n - 1);
                    auto extra_k = distinct(static_cast<int>(need), 0, avail_range - 1);
                    for (long long k : extra_k) {
                        edges.push_back(dir_idx_to_uv(get_kth_available(k, T), n));
                    }
                }
            } else {
                auto chosen_idx = distinct(m, 0, max_m - 1);
                for (long long idx : chosen_idx) {
                    edges.push_back(dir_idx_to_uv(idx, n));
                }
            }
        }

        // Shuffle labels and edge directions
        auto p = perm(n, 0);
        std::vector<std::pair<int, int>> result;
        result.reserve(m);
        for (auto [u, v] : edges) {
            int nu = p[u] + start;
            int nv = p[v] + start;
            if (!directed && prob(0.5)) std::swap(nu, nv);
            result.emplace_back(nu, nv);
        }
        shuffle(result);
        return result;
    }

    // Generates a simple Bipartite Graph between n1 left nodes and n2 right nodes with m edges
    std::vector<std::pair<int, int>> bipartite(int n1, int n2, int m, int start = 1) {
        assert(n1 >= 1 && n2 >= 1 && "rnd.bipartite: n1 and n2 must be >= 1");
        long long max_m = 1LL * n1 * n2;
        assert(m >= 0 && m <= max_m && "rnd.bipartite: invalid m");
        if (m == 0) return {};

        auto chosen = distinct(m, 0, max_m - 1);
        auto p1 = perm(n1, 0);
        auto p2 = perm(n2, 0);

        std::vector<std::pair<int, int>> edges;
        edges.reserve(m);
        for (long long idx : chosen) {
            int u = p1[static_cast<int>(idx / n2)] + start;
            int v = p2[static_cast<int>(idx % n2)] + start + n1;
            if (prob(0.5)) std::swap(u, v);
            edges.emplace_back(u, v);
        }
        shuffle(edges);
        return edges;
    }

    // Generates a Directed Acyclic Graph (DAG) with n nodes and m edges in O(M) time
    std::vector<std::pair<int, int>> dag(int n, int m, int start = 1) {
        assert(n >= 1 && "rnd.dag(n, m): n must be >= 1");
        assert(m >= 0 && "rnd.dag(n, m): m must be >= 0");
        long long max_m = 1LL * n * (n - 1) / 2;
        assert(m <= max_m && "rnd.dag(n, m): m exceeds max possible DAG edges");
        if (n <= 1 || m <= 0) return {};

        auto chosen_idx = distinct(m, 0, max_m - 1);
        std::vector<std::pair<int, int>> edges;
        edges.reserve(m);
        for (long long idx : chosen_idx) {
            edges.push_back(idx_to_uv(idx, n));
        }

        // Permute vertices to hide topological order
        auto p = perm(n, 0);
        std::vector<std::pair<int, int>> result;
        result.reserve(m);
        for (auto [u, v] : edges) {
            result.emplace_back(p[u] + start, p[v] + start);
        }
        shuffle(result);
        return result;
    }

    // Attach random weights to edges
    template <typename WeightType = long long>
    std::vector<std::tuple<int, int, WeightType>> weighted_edges(
        const std::vector<std::pair<int, int>>& edges, WeightType min_w, WeightType max_w) {
        std::vector<std::tuple<int, int, WeightType>> res;
        res.reserve(edges.size());
        for (const auto& [u, v] : edges) {
            res.emplace_back(u, v, static_cast<WeightType>(next(min_w, max_w)));
        }
        return res;
    }
};

} // namespace cputil

// Global random instance for quick access
inline cputil::RandomGenerator rnd;

// Output stream overloads for easy printing
template <typename T, typename U>
std::ostream& operator<<(std::ostream& os, const std::pair<T, U>& p) {
    os << p.first << " " << p.second;
    return os;
}

template <typename T, typename U, typename V>
std::ostream& operator<<(std::ostream& os, const std::tuple<T, U, V>& t) {
    os << std::get<0>(t) << " " << std::get<1>(t) << " " << std::get<2>(t);
    return os;
}

template <typename T>
std::ostream& operator<<(std::ostream& os, const std::vector<T>& v) {
    for (size_t i = 0; i < v.size(); ++i) {
        os << v[i] << (i + 1 == v.size() ? "" : " ");
    }
    return os;
}

// Backward-compatible global functions
inline long long rand(long long l, long long r) { return rnd.next(l, r); }
inline void num(long long l, long long r, long long n) {
    for (long long i = 0; i < n; ++i) std::cout << rnd.next(l, r) << (i + 1 == n ? "" : " ");
    std::cout << "\n";
}
inline void tree(int n) {
    auto edges = rnd.tree(n);
    for (auto [u, v] : edges) std::cout << u << " " << v << "\n";
}

#endif // GEN_HPP
