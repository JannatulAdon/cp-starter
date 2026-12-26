#pragma once

// ============================================================================
// Local Competitive Programming Debug Toolkit (library/debug.h)
// Included ONLY under #ifdef LOCAL — zero bytes submitted to Online Judges.
//
// Core Macros:
//   dbg(...)            - Print any value(s): scalars, __int128, bitset,
//                         strings, pairs, tuples, optional, vector/set/map,
//                         stack/queue/priority_queue, custom DBG_STRUCTs.
//   dbg_guard(cond, ...)- Loud assert: silent if true; on failure prints line,
//                         condition, and variable values, then aborts.
//   dbg_arr(a, n)       - Print a[0..n-1] (raw C array, pointer, or vector).
//   dbg_arr(a, l, r)    - Print inclusive slice a[l..r].
//   dbg_grid(g)         - Aligned 2D table for vector<vector<T>> / vector<string>.
//   dbg_grid(g, r, c)   - Aligned 2D table for raw 2D C array g[r][c].
//   dbg_tree(adj[, rt]) - ASCII tree visualizer for unweighted/weighted adj list.
//   dbg_bits(x[, w])    - Binary view + popcount + set bit indices.
//   dbg_fn(...)         - Auto-indented call-tree tracer for DFS / recursion.
//   DBG_STRUCT(T, ...)  - Enable dbg(...) printing for a custom struct.
//
// Optional knobs (define before #include "debug.h"):
//   DBG_MAX_ELEMS       - Max elements printed per container (default: 40)
//   DBG_MAX_PRINTS      - Anti-freeze cap on dbg/grid/tree/bits calls (default: 200)
//   DBG_NO_STATS        - Disable [Local] Time & Memory footer at exit
// ============================================================================

#include <algorithm>
#include <array>
#include <bitset>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <iomanip>
#include <iostream>
#include <iterator>
#include <list>
#include <map>
#include <optional>
#include <queue>
#include <set>
#include <sstream>
#include <stack>
#include <string>
#include <string_view>
#include <tuple>
#include <type_traits>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

#if defined(__unix__) || defined(__APPLE__)
#include <sys/resource.h>
#include <unistd.h>
#elif defined(_WIN32)
#include <io.h>
#endif

#ifndef DBG_MAX_ELEMS
#define DBG_MAX_ELEMS 40
#endif

#ifndef DBG_MAX_PRINTS
#define DBG_MAX_PRINTS 200
#endif

namespace _dbg {

// ---- Auto-TTY ANSI colors (plain text in CPH/pipes, color in terminal) ----
inline bool use_color() {
    static const bool enabled = []() -> bool {
        if (const char* fc = std::getenv("DBG_FORCE_COLOR"); fc && fc[0] != '\0' && fc[0] != '0') {
            return true;
        }
        if (const char* nc = std::getenv("NO_COLOR"); nc && nc[0] != '\0') {
            return false;
        }
#if defined(__unix__) || defined(__APPLE__)
        return ::isatty(STDERR_FILENO) != 0;
#elif defined(_WIN32)
        return ::_isatty(::_fileno(stderr)) != 0;
#else
        return false;
#endif
    }();
    return enabled;
}

inline const char* c_reset()   { return use_color() ? "\033[0m" : ""; }
inline const char* c_dim()     { return use_color() ? "\033[2m" : ""; }
inline const char* c_cyan()    { return use_color() ? "\033[36m" : ""; }
inline const char* c_yellow()  { return use_color() ? "\033[33m" : ""; }
inline const char* c_green()   { return use_color() ? "\033[32m" : ""; }
inline const char* c_red()     { return use_color() ? "\033[1;31m" : ""; }
inline const char* c_magenta() { return use_color() ? "\033[35m" : ""; }

// ---- Global recursion depth & anti-freeze print counter ----
inline int& depth_ref() {
    static int d = 0;
    return d;
}

inline int& print_count_ref() {
    static int cnt = 0;
    return cnt;
}

inline bool check_print_budget() {
    int& cnt = print_count_ref();
    if (cnt >= DBG_MAX_PRINTS) {
        if (cnt == DBG_MAX_PRINTS) {
            ++cnt;
            std::cerr << c_red()
                      << "[dbg] Output limit (" << DBG_MAX_PRINTS
                      << ") reached — suppressing further dbg prints "
                         "(define DBG_MAX_PRINTS to raise)."
                      << c_reset() << '\n';
        }
        return false;
    }
    ++cnt;
    return true;
}

inline std::string indent_str() {
    int d = depth_ref();
    std::string out;
    out.reserve(static_cast<size_t>(std::max(0, d)) * 2);
    for (int i = 0; i < d; ++i) out += "| ";
    return out;
}

// ---- Type trait detectors ----
template <typename T, typename = void>
struct is_iterable : std::false_type {};
template <typename T>
struct is_iterable<T, std::void_t<decltype(std::begin(std::declval<const T&>())),
                                  decltype(std::end(std::declval<const T&>()))>> : std::true_type {};

template <typename T, typename = void>
struct has_mapped_type : std::false_type {};
template <typename T>
struct has_mapped_type<T, std::void_t<typename T::mapped_type>> : std::true_type {};

template <typename T, typename = void>
struct has_key_type : std::false_type {};
template <typename T>
struct has_key_type<T, std::void_t<typename T::key_type>> : std::true_type {};

template <typename T, typename = void>
struct has_custom_dbg : std::false_type {};
template <typename T>
struct has_custom_dbg<T, std::void_t<decltype(_dbg_to_str(std::declval<const T&>()))>> : std::true_type {};

template <typename T, typename = void>
struct is_ostreamable : std::false_type {};
template <typename T>
struct is_ostreamable<T, std::void_t<decltype(std::declval<std::ostream&>() << std::declval<const T&>())>> : std::true_type {};

template <typename T> struct is_pair : std::false_type {};
template <typename A, typename B> struct is_pair<std::pair<A, B>> : std::true_type {};

template <typename T> struct is_tuple : std::false_type {};
template <typename... Ts> struct is_tuple<std::tuple<Ts...>> : std::true_type {};

template <typename T> struct is_optional : std::false_type {};
template <typename T> struct is_optional<std::optional<T>> : std::true_type {};

template <typename T> struct is_bitset : std::false_type {};
template <size_t N> struct is_bitset<std::bitset<N>> : std::true_type {};

template <typename T> struct is_stack : std::false_type {};
template <typename T, typename C> struct is_stack<std::stack<T, C>> : std::true_type {};

template <typename T> struct is_queue : std::false_type {};
template <typename T, typename C> struct is_queue<std::queue<T, C>> : std::true_type {};

template <typename T> struct is_priority_queue : std::false_type {};
template <typename T, typename C, typename Comp>
struct is_priority_queue<std::priority_queue<T, C, Comp>> : std::true_type {};

template <typename T> struct is_char_array : std::false_type {};
template <size_t N> struct is_char_array<char[N]> : std::true_type {};
template <size_t N> struct is_char_array<const char[N]> : std::true_type {};

// ---- Forward declaration of universal formatter ----
template <typename T>
std::string fmt(const T& x);

inline std::string fmt_char_inner(char ch) {
    switch (ch) {
        case '\n': return "\\n";
        case '\r': return "\\r";
        case '\t': return "\\t";
        case '\0': return "\\0";
        default:   return std::string(1, ch);
    }
}

template <typename Tuple, size_t... Is>
std::string fmt_tuple_helper(const Tuple& t, std::index_sequence<Is...>) {
    std::string out = "(";
    ((out += (Is == 0 ? "" : ", ") + fmt(std::get<Is>(t))), ...);
    out += ")";
    return out;
}

#ifdef __SIZEOF_INT128__
inline std::string fmt_i128(__int128 x) {
    if (x == 0) return "0";
    bool neg = (x < 0);
    unsigned __int128 u = neg
        ? static_cast<unsigned __int128>(-(x + 1)) + 1
        : static_cast<unsigned __int128>(x);
    std::string s;
    while (u > 0) {
        s.push_back(static_cast<char>('0' + (u % 10)));
        u /= 10;
    }
    if (neg) s.push_back('-');
    std::reverse(s.begin(), s.end());
    return s;
}

inline std::string fmt_u128(unsigned __int128 u) {
    if (u == 0) return "0";
    std::string s;
    while (u > 0) {
        s.push_back(static_cast<char>('0' + (u % 10)));
        u /= 10;
    }
    std::reverse(s.begin(), s.end());
    return s;
}
#endif

// ---- Universal zero-ambiguity formatter (if constexpr dispatch) ----
template <typename T>
std::string fmt(const T& x) {
    using Raw = std::remove_cv_t<std::remove_reference_t<T>>;

    if constexpr (has_custom_dbg<Raw>::value) {
        return _dbg_to_str(x);
    } else if constexpr (std::is_same_v<Raw, bool>) {
        return x ? "true" : "false";
    } else if constexpr (std::is_same_v<Raw, std::vector<bool>::reference>) {
        return static_cast<bool>(x) ? "true" : "false";
    } else if constexpr (std::is_same_v<Raw, char>) {
        return "'" + fmt_char_inner(x) + "'";
    } else if constexpr (std::is_same_v<Raw, std::nullptr_t>) {
        return "null";
    } else if constexpr (std::is_same_v<Raw, std::string>) {
        return "\"" + x + "\"";
    } else if constexpr (std::is_same_v<Raw, std::string_view>) {
        return "\"" + std::string(x) + "\"";
    } else if constexpr (std::is_same_v<Raw, const char*> || std::is_same_v<Raw, char*>) {
        return x ? (std::string("\"") + x + "\"") : "null";
    } else if constexpr (is_char_array<Raw>::value) {
        return std::string("\"") + x + "\"";
    } else if constexpr (is_bitset<Raw>::value) {
        return x.to_string();
    } else if constexpr (std::is_same_v<Raw, std::vector<bool>>) {
        const size_t n = x.size();
        const size_t lim = static_cast<size_t>(DBG_MAX_ELEMS);
        std::string out = "[";
        if (n <= lim) {
            for (size_t i = 0; i < n; ++i) {
                if (i) out += ", ";
                out += (x[i] ? '1' : '0');
            }
        } else {
            const size_t head = lim * 3 / 4;
            const size_t tail = lim - head;
            for (size_t i = 0; i < head; ++i) {
                if (i) out += ", ";
                out += (x[i] ? '1' : '0');
            }
            out += ", ... (+" + std::to_string(n - head - tail) + " more) ...";
            for (size_t i = n - tail; i < n; ++i) {
                out += ", ";
                out += (x[i] ? '1' : '0');
            }
        }
        out += "]";
        return out;
#ifdef __SIZEOF_INT128__
    } else if constexpr (std::is_same_v<Raw, __int128>) {
        return fmt_i128(x);
    } else if constexpr (std::is_same_v<Raw, unsigned __int128>) {
        return fmt_u128(x);
#endif
    } else if constexpr (std::is_floating_point_v<Raw>) {
        std::ostringstream oss;
        oss << std::setprecision(9) << x;
        return oss.str();
    } else if constexpr (std::is_integral_v<Raw>) {
        return std::to_string(x);
    } else if constexpr (std::is_enum_v<Raw>) {
        return std::to_string(static_cast<std::underlying_type_t<Raw>>(x));
    } else if constexpr (is_pair<Raw>::value) {
        return "(" + fmt(x.first) + ", " + fmt(x.second) + ")";
    } else if constexpr (is_tuple<Raw>::value) {
        return fmt_tuple_helper(x, std::make_index_sequence<std::tuple_size_v<Raw>>{});
    } else if constexpr (is_optional<Raw>::value) {
        return x.has_value() ? ("Some(" + fmt(*x) + ")") : "nullopt";
    } else if constexpr (is_stack<Raw>::value) {
        auto st = x;
        std::vector<typename Raw::value_type> elems;
        while (!st.empty()) {
            elems.push_back(st.top());
            st.pop();
        }
        std::reverse(elems.begin(), elems.end());
        std::string s = fmt(elems);
        if (!elems.empty() && s.back() == ']') {
            s.pop_back();
            s += " <-top]";
        }
        return "stack" + s;
    } else if constexpr (is_queue<Raw>::value) {
        auto q = x;
        std::vector<typename Raw::value_type> elems;
        while (!q.empty()) {
            elems.push_back(q.front());
            q.pop();
        }
        std::string s = fmt(elems);
        if (!elems.empty() && s.front() == '[') {
            s.insert(1, "front-> ");
        }
        return "queue" + s;
    } else if constexpr (is_priority_queue<Raw>::value) {
        auto pq = x;
        std::vector<typename Raw::value_type> elems;
        while (!pq.empty()) {
            elems.push_back(pq.top());
            pq.pop();
        }
        std::string s = fmt(elems);
        if (!elems.empty() && s.front() == '[') {
            s.insert(1, "top-> ");
        }
        return "pq" + s;
    } else if constexpr (is_iterable<Raw>::value && has_mapped_type<Raw>::value) {
        std::string out = "{";
        size_t idx = 0;
        const size_t lim = static_cast<size_t>(DBG_MAX_ELEMS);
        for (const auto& kv : x) {
            if (idx >= lim) {
                out += ", ... (+" + std::to_string(x.size() - idx) + " more)";
                break;
            }
            if (idx++) out += ", ";
            out += fmt(kv.first) + ": " + fmt(kv.second);
        }
        out += "}";
        return out;
    } else if constexpr (is_iterable<Raw>::value) {
        constexpr bool is_set_like = has_key_type<Raw>::value;
        const char open_ch = is_set_like ? '{' : '[';
        const char close_ch = is_set_like ? '}' : ']';

        auto it = std::begin(x);
        auto en = std::end(x);
        std::string out(1, open_ch);

        using Cat = typename std::iterator_traits<decltype(it)>::iterator_category;
        const size_t lim = static_cast<size_t>(DBG_MAX_ELEMS);
        if constexpr (std::is_base_of_v<std::random_access_iterator_tag, Cat>) {
            const size_t n = static_cast<size_t>(en - it);
            if (n <= lim) {
                for (size_t i = 0; i < n; ++i) {
                    if (i) out += ", ";
                    out += fmt(*(it + static_cast<std::ptrdiff_t>(i)));
                }
            } else {
                const size_t head = lim * 3 / 4;
                const size_t tail = lim - head;
                for (size_t i = 0; i < head; ++i) {
                    if (i) out += ", ";
                    out += fmt(*(it + static_cast<std::ptrdiff_t>(i)));
                }
                out += ", ... (+" + std::to_string(n - head - tail) + " more) ...";
                for (size_t i = n - tail; i < n; ++i) {
                    out += ", ";
                    out += fmt(*(it + static_cast<std::ptrdiff_t>(i)));
                }
            }
        } else {
            size_t idx = 0;
            for (; it != en; ++it) {
                if (idx >= lim) {
                    size_t rem = 0;
                    for (auto jt = it; jt != en; ++jt) ++rem;
                    out += ", ... (+" + std::to_string(rem) + " more)";
                    break;
                }
                if (idx++) out += ", ";
                out += fmt(*it);
            }
        }
        out.push_back(close_ch);
        return out;
    } else if constexpr (std::is_pointer_v<Raw>) {
        if (!x) return "null";
        std::ostringstream oss;
        oss << "ptr(" << static_cast<const void*>(x) << ")";
        return oss.str();
    } else if constexpr (is_ostreamable<Raw>::value) {
        std::ostringstream oss;
        oss << x;
        return oss.str();
    } else {
        return "<unprintable>";
    }
}

// ---- Smart argument name splitter (handles (), [], {}, "...", '...', and <>) ----
inline std::string trim_str(const std::string& s) {
    size_t l = 0, r = s.size();
    while (l < r && (s[l] == ' ' || s[l] == '\t' || s[l] == '\n' || s[l] == '\r')) ++l;
    while (r > l && (s[r - 1] == ' ' || s[r - 1] == '\t' || s[r - 1] == '\n' || s[r - 1] == '\r')) --r;
    return s.substr(l, r - l);
}

inline std::vector<std::string> split_names_pass(const char* raw, bool track_angles) {
    std::vector<std::string> parts;
    std::string cur;
    int par = 0, brk = 0, brc = 0, ang = 0;
    bool in_str = false, in_chr = false, esc = false;

    for (const char* p = raw; *p; ++p) {
        char ch = *p;
        if (esc) {
            cur.push_back(ch);
            esc = false;
            continue;
        }
        if (in_str) {
            cur.push_back(ch);
            if (ch == '\\') esc = true;
            else if (ch == '"') in_str = false;
            continue;
        }
        if (in_chr) {
            cur.push_back(ch);
            if (ch == '\\') esc = true;
            else if (ch == '\'') in_chr = false;
            continue;
        }
        if (ch == '"') { in_str = true; cur.push_back(ch); continue; }
        if (ch == '\'') { in_chr = true; cur.push_back(ch); continue; }
        if (ch == '(') ++par;
        else if (ch == ')' && par > 0) --par;
        else if (ch == '[') ++brk;
        else if (ch == ']' && brk > 0) --brk;
        else if (ch == '{') ++brc;
        else if (ch == '}' && brc > 0) --brc;
        else if (track_angles && ch == '<') ++ang;
        else if (track_angles && ch == '>' && ang > 0) --ang;

        if (ch == ',' && par == 0 && brk == 0 && brc == 0 && (!track_angles || ang == 0)) {
            parts.push_back(trim_str(cur));
            cur.clear();
        } else {
            cur.push_back(ch);
        }
    }
    std::string tail = trim_str(cur);
    if (!tail.empty()) parts.push_back(tail);
    return parts;
}

inline std::vector<std::string> split_names(const char* raw, size_t expected) {
    auto p1 = split_names_pass(raw, false);
    if (p1.size() == expected) return p1;
    auto p2 = split_names_pass(raw, true);
    if (p2.size() == expected) return p2;
    return p1;
}

inline bool is_string_literal_expr(const std::string& expr) {
    return expr.size() >= 2 && expr.front() == '"' && expr.back() == '"';
}

// ---- Core dbg(...) print ----
inline void print_line_args(int line, const char*) {
    if (!check_print_budget()) return;
    std::cerr << indent_str()
              << c_dim() << "[L" << line << "] " << c_reset()
              << c_magenta() << "--- checkpoint ---" << c_reset() << '\n';
}

template <typename... Ts>
void print_line_args(int line, const char* names_raw, const Ts&... args) {
    if (!check_print_budget()) return;
    auto names = split_names(names_raw, sizeof...(Ts));
    std::vector<std::string> vals = {fmt(args)...};

    std::cerr << indent_str() << c_dim() << "[L" << line << "] " << c_reset();
    for (size_t i = 0; i < vals.size(); ++i) {
        if (i) std::cerr << c_dim() << " | " << c_reset();
        const std::string& nm = (i < names.size() ? names[i] : ("arg" + std::to_string(i)));
        if (is_string_literal_expr(nm)) {
            std::string unq = vals[i];
            if (unq.size() >= 2 && unq.front() == '"' && unq.back() == '"') {
                unq = unq.substr(1, unq.size() - 2);
            }
            std::cerr << c_green() << unq << c_reset();
        } else {
            std::cerr << c_cyan() << nm << c_reset()
                      << c_dim() << " = " << c_reset()
                      << c_yellow() << vals[i] << c_reset();
        }
    }
    std::cerr << '\n';
}

// ---- Loud assertion: dbg_guard(cond[, vars...]) ----
inline void fail_check(int line, const char* cond_str, const char*) {
    std::cerr << indent_str()
              << c_red() << "[L" << line << "] CHECK FAILED: " << cond_str << c_reset() << '\n';
    std::cerr.flush();
    std::abort();
}

template <typename... Ts>
void fail_check(int line, const char* cond_str, const char* names_raw, const Ts&... args) {
    auto names = split_names(names_raw, sizeof...(Ts));
    std::vector<std::string> vals = {fmt(args)...};

    std::cerr << indent_str()
              << c_red() << "[L" << line << "] CHECK FAILED: " << cond_str << c_reset()
              << c_dim() << " | " << c_reset();
    for (size_t i = 0; i < vals.size(); ++i) {
        if (i) std::cerr << c_dim() << ", " << c_reset();
        const std::string& nm = (i < names.size() ? names[i] : ("arg" + std::to_string(i)));
        std::cerr << c_cyan() << nm << c_reset()
                  << c_dim() << " = " << c_reset()
                  << c_yellow() << vals[i] << c_reset();
    }
    std::cerr << '\n';
    std::cerr.flush();
    std::abort();
}

// ---- Array & slice printer: dbg_arr(a, n) and dbg_arr(a, l, r) ----
template <typename Container>
void print_arr_slice(int line, const char* name, const Container& a, long long l, long long r) {
    if (!check_print_budget()) return;
    std::cerr << indent_str() << c_dim() << "[L" << line << "] " << c_reset()
              << c_cyan() << name << "[" << l << ".." << r << "]" << c_reset()
              << c_dim() << " = " << c_reset() << c_yellow() << "[";
    if (l <= r) {
        const long long total = r - l + 1;
        const long long lim = DBG_MAX_ELEMS;
        if (total <= lim) {
            for (long long i = l; i <= r; ++i) {
                if (i > l) std::cerr << ", ";
                std::cerr << fmt(a[i]);
            }
        } else {
            const long long head = lim * 3 / 4;
            const long long tail = lim - head;
            for (long long i = l; i < l + head; ++i) {
                if (i > l) std::cerr << ", ";
                std::cerr << fmt(a[i]);
            }
            std::cerr << ", ... (+" << (total - head - tail) << " more) ...";
            for (long long i = r - tail + 1; i <= r; ++i) {
                std::cerr << ", " << fmt(a[i]);
            }
        }
    }
    std::cerr << "]" << c_reset() << '\n';
}

template <typename Container>
void print_arr_n(int line, const char* name, const Container& a, long long n) {
    if (n <= 0) {
        if (!check_print_budget()) return;
        std::cerr << indent_str() << c_dim() << "[L" << line << "] " << c_reset()
                  << c_cyan() << name << "[0..0)" << c_reset()
                  << c_dim() << " = " << c_reset() << c_yellow() << "[]" << c_reset() << '\n';
        return;
    }
    print_arr_slice(line, name, a, 0, n - 1);
}

// ---- 2D Grid / DP Table visualizer: dbg_grid(g) & dbg_grid(g, rows, cols) ----
inline void render_grid_cells(int line, const char* name, const std::vector<std::vector<std::string>>& cells,
                              size_t total_r, size_t total_c) {
    if (!check_print_budget()) return;
    const std::string ind = indent_str();
    std::cerr << ind << c_dim() << "[L" << line << "] " << c_reset()
              << c_cyan() << name << c_reset()
              << c_dim() << " (" << total_r << "x" << total_c << "):" << c_reset() << '\n';
    if (cells.empty() || total_c == 0) {
        std::cerr << ind << c_dim() << "  <empty>" << c_reset() << '\n';
        return;
    }

    const size_t show_r = cells.size();
    size_t show_c = 0;
    for (const auto& row : cells) show_c = std::max(show_c, row.size());

    std::vector<size_t> col_w(show_c, 1);
    for (size_t j = 0; j < show_c; ++j) col_w[j] = std::max(col_w[j], std::to_string(j).size());
    for (size_t i = 0; i < show_r; ++i) {
        for (size_t j = 0; j < cells[i].size(); ++j) {
            col_w[j] = std::max(col_w[j], cells[i][j].size());
        }
    }
    const size_t row_w = std::max<size_t>(1, std::to_string(show_r - 1).size());

    std::cerr << ind << std::string(row_w + 3, ' ') << c_dim();
    for (size_t j = 0; j < show_c; ++j) {
        if (j) std::cerr << ' ';
        std::cerr << std::setw(static_cast<int>(col_w[j])) << j;
    }
    if (total_c > show_c) std::cerr << " ... (+" << (total_c - show_c) << " cols)";
    std::cerr << c_reset() << '\n';

    std::cerr << ind << std::string(row_w + 1, ' ') << c_dim() << "+-";
    for (size_t j = 0; j < show_c; ++j) {
        if (j) std::cerr << '-';
        std::cerr << std::string(col_w[j], '-');
    }
    std::cerr << c_reset() << '\n';

    for (size_t i = 0; i < show_r; ++i) {
        std::cerr << ind << c_dim() << std::setw(static_cast<int>(row_w)) << i << " | " << c_reset();
        for (size_t j = 0; j < cells[i].size(); ++j) {
            if (j) std::cerr << ' ';
            std::cerr << c_yellow() << std::setw(static_cast<int>(col_w[j])) << cells[i][j] << c_reset();
        }
        if (total_c > show_c) std::cerr << c_dim() << " ..." << c_reset();
        std::cerr << '\n';
    }
    if (total_r > show_r) {
        std::cerr << ind << c_dim() << "  ... (+" << (total_r - show_r) << " more rows)" << c_reset() << '\n';
    }
}

template <typename T>
void print_grid_vec(int line, const char* name, const std::vector<std::vector<T>>& g) {
    constexpr size_t MAX_DIM = 25;
    const size_t total_r = g.size();
    size_t total_c = 0;
    for (const auto& row : g) total_c = std::max(total_c, row.size());
    const size_t show_r = std::min(total_r, MAX_DIM);
    std::vector<std::vector<std::string>> cells(show_r);
    for (size_t i = 0; i < show_r; ++i) {
        const size_t show_c = std::min(g[i].size(), MAX_DIM);
        cells[i].resize(show_c);
        for (size_t j = 0; j < show_c; ++j) cells[i][j] = fmt(g[i][j]);
    }
    render_grid_cells(line, name, cells, total_r, total_c);
}

inline void print_grid_vec(int line, const char* name, const std::vector<std::string>& g) {
    constexpr size_t MAX_DIM = 25;
    const size_t total_r = g.size();
    size_t total_c = 0;
    for (const auto& row : g) total_c = std::max(total_c, row.size());
    const size_t show_r = std::min(total_r, MAX_DIM);
    std::vector<std::vector<std::string>> cells(show_r);
    for (size_t i = 0; i < show_r; ++i) {
        const size_t show_c = std::min(g[i].size(), MAX_DIM);
        cells[i].resize(show_c);
        for (size_t j = 0; j < show_c; ++j) cells[i][j] = fmt_char_inner(g[i][j]);
    }
    render_grid_cells(line, name, cells, total_r, total_c);
}

template <typename Grid2D>
void print_grid_rc(int line, const char* name, const Grid2D& g, long long rows, long long cols) {
    constexpr size_t MAX_DIM = 25;
    const size_t total_r = static_cast<size_t>(std::max(0LL, rows));
    const size_t total_c = static_cast<size_t>(std::max(0LL, cols));
    const size_t show_r = std::min(total_r, MAX_DIM);
    const size_t show_c = std::min(total_c, MAX_DIM);
    std::vector<std::vector<std::string>> cells(show_r, std::vector<std::string>(show_c));
    for (size_t i = 0; i < show_r; ++i) {
        for (size_t j = 0; j < show_c; ++j) {
            cells[i][j] = fmt(g[i][j]);
        }
    }
    render_grid_cells(line, name, cells, total_r, total_c);
}

// ---- Tree / Graph adjacency list visualizer: dbg_tree(adj[, root]) ----
template <typename Edge>
inline int edge_to(const Edge& e) {
    if constexpr (std::is_integral_v<Edge>) {
        return static_cast<int>(e);
    } else {
        return static_cast<int>(e.first);
    }
}

template <typename Edge>
inline std::string edge_weight_label(const Edge& e) {
    if constexpr (std::is_integral_v<Edge>) {
        return "";
    } else {
        return " (w=" + fmt(e.second) + ")";
    }
}

template <typename Adj>
void print_tree_impl(int line, const char* name, const Adj& adj, int root) {
    if (!check_print_budget()) return;
    const int n = static_cast<int>(std::size(adj));
    const std::string ind = indent_str();
    std::cerr << ind << c_dim() << "[L" << line << "] " << c_reset()
              << c_cyan() << name << c_reset()
              << c_dim() << " (tree root=" << root << "):" << c_reset() << '\n';
    if (root < 0 || root >= n) {
        std::cerr << ind << c_red() << "  <invalid root " << root << " for size " << n << ">" << c_reset() << '\n';
        return;
    }

    std::vector<int> vis(static_cast<size_t>(n), 0);
    int printed_nodes = 0;
    constexpr int MAX_NODES = 80;

    auto dfs = [&](auto&& self, int u, int par, const std::string& prefix, bool is_last, const std::string& wlbl, bool is_root) -> void {
        if (printed_nodes >= MAX_NODES) return;
        ++printed_nodes;

        std::cerr << ind << "  ";
        if (!is_root) {
            std::cerr << c_dim() << prefix << (is_last ? "`-- " : "|-- ") << c_reset();
        }
        std::cerr << c_yellow() << u << c_reset() << c_green() << wlbl << c_reset();

        if (vis[u]) {
            std::cerr << c_red() << " [cycle/back-edge]" << c_reset() << '\n';
            return;
        }
        vis[u] = 1;
        std::cerr << '\n';

        std::vector<std::pair<int, std::string>> children;
        bool skipped_par = false;
        for (const auto& e : adj[u]) {
            int v = edge_to(e);
            if (v == par && !skipped_par) {
                skipped_par = true;
                continue;
            }
            if (v >= 0 && v < n) {
                children.emplace_back(v, edge_weight_label(e));
            }
        }
        const std::string next_pref = is_root ? "" : (prefix + (is_last ? "    " : "|   "));
        for (size_t i = 0; i < children.size(); ++i) {
            if (printed_nodes >= MAX_NODES) {
                std::cerr << ind << "  " << c_dim() << next_pref << "... (tree truncated)" << c_reset() << '\n';
                break;
            }
            self(self, children[i].first, u, next_pref, i + 1 == children.size(), children[i].second, false);
        }
    };

    dfs(dfs, root, -1, "", true, "", true);

    std::vector<int> unvisited;
    int start_idx = (root >= 1 && adj[0].empty()) ? 1 : 0;
    bool large_raw = (n > 200);
    for (int i = start_idx; i < n; ++i) {
        if (!vis[i] && (!large_raw || !adj[i].empty())) unvisited.push_back(i);
    }
    if (!unvisited.empty()) {
        std::cerr << ind << c_dim() << "  (unvisited nodes: " << fmt(unvisited) << ")" << c_reset() << '\n';
    }
}

template <typename Adj>
void print_tree_auto(int line, const char* name, const Adj& adj) {
    int root = (std::size(adj) > 1 && adj[0].empty()) ? 1 : 0;
    print_tree_impl(line, name, adj, root);
}

// ---- Bit visualizer: dbg_bits(x[, width]) ----
template <typename T>
void print_bits_impl(int line, const char* name, T x, int width) {
    if (!check_print_budget()) return;
    unsigned long long ux = static_cast<unsigned long long>(x);
    if (width <= 0) {
        int highest = 0;
        for (int b = 63; b >= 0; --b) {
            if ((ux >> b) & 1ULL) { highest = b; break; }
        }
        if (highest < 8) width = 8;
        else if (highest < 16) width = 16;
        else if (highest < 32) width = 32;
        else width = 64;
    }
    if (width > 64) width = 64;

    std::string bits;
    std::vector<int> set_bits;
    for (int b = width - 1; b >= 0; --b) {
        bool on = ((ux >> b) & 1ULL) != 0;
        bits.push_back(on ? '1' : '0');
        if (b > 0 && b % 4 == 0) bits.push_back('_');
    }
    for (int b = 0; b < width; ++b) {
        if ((ux >> b) & 1ULL) set_bits.push_back(b);
    }

    std::cerr << indent_str()
              << c_dim() << "[L" << line << "] " << c_reset()
              << c_cyan() << name << c_reset()
              << c_dim() << " = " << c_reset()
              << c_yellow() << fmt(x) << c_reset()
              << c_dim() << " | " << c_reset()
              << c_green() << "0b" << bits << c_reset()
              << c_dim() << " (pop=" << set_bits.size() << ", bits=" << fmt(set_bits) << ")" << c_reset()
              << '\n';
}

// ---- RAII recursion / function call-tree tracer: dbg_fn(...) ----
struct ScopeGuard {
    const char* fn_name;
    bool active;

    template <typename... Ts>
    ScopeGuard(int line, const char* fn, const char* names_raw, const Ts&... args)
        : fn_name(fn), active(check_print_budget()) {
        (void)names_raw;
        if (active) {
            std::cerr << indent_str()
                      << c_dim() << "[L" << line << "] " << c_reset()
                      << c_magenta() << "-> " << fn_name << "(" << c_reset();
            if constexpr (sizeof...(Ts) > 0) {
                auto names = split_names(names_raw, sizeof...(Ts));
                std::vector<std::string> vals = {fmt(args)...};
                for (size_t i = 0; i < vals.size(); ++i) {
                    if (i) std::cerr << c_dim() << ", " << c_reset();
                    const std::string& nm = (i < names.size() ? names[i] : ("arg" + std::to_string(i)));
                    std::cerr << c_cyan() << nm << c_reset()
                              << c_dim() << "=" << c_reset()
                              << c_yellow() << vals[i] << c_reset();
                }
            }
            std::cerr << c_magenta() << ")" << c_reset() << '\n';
        }
        ++depth_ref();
    }

    ~ScopeGuard() {
        --depth_ref();
        if (active && print_count_ref() < DBG_MAX_PRINTS) {
            std::cerr << indent_str()
                      << c_magenta() << "<- " << fn_name << c_reset() << '\n';
        }
    }

    ScopeGuard(const ScopeGuard&) = delete;
    ScopeGuard& operator=(const ScopeGuard&) = delete;
};

// ---- Helper for DBG_STRUCT ----
template <typename... Ts>
std::string fmt_struct(const char* type_name, const char* field_names_raw, const Ts&... vals) {
    auto names = split_names(field_names_raw, sizeof...(Ts));
    std::vector<std::string> str_vals = {fmt(vals)...};
    std::string out = std::string(type_name) + "{";
    for (size_t i = 0; i < str_vals.size(); ++i) {
        if (i) out += ", ";
        if (i < names.size()) out += names[i] + "=";
        out += str_vals[i];
    }
    out += "}";
    return out;
}

// ---- Automatic runtime & peak memory summary at program exit ----
#ifndef DBG_NO_STATS
struct AutoStats {
    std::chrono::steady_clock::time_point t0;
    AutoStats() : t0(std::chrono::steady_clock::now()) {}
    ~AutoStats() {
        auto t1 = std::chrono::steady_clock::now();
        double ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
        std::ostringstream oss;
        oss << std::fixed << std::setprecision(2) << ms << " ms";
#if defined(__unix__) || defined(__APPLE__)
        struct rusage ru {};
        if (::getrusage(RUSAGE_SELF, &ru) == 0) {
#if defined(__APPLE__)
            double mb = static_cast<double>(ru.ru_maxrss) / (1024.0 * 1024.0);
#else
            double mb = static_cast<double>(ru.ru_maxrss) / 1024.0;
#endif
            oss << " | Mem: " << std::fixed << std::setprecision(1) << mb << " MB";
        }
#endif
        std::cerr << c_dim() << "[Local] Time: " << oss.str() << c_reset() << '\n';
    }
};
inline AutoStats _auto_stats_instance{};
#endif

}  // namespace _dbg

// ============================================================================
// Public Macros
// ============================================================================

#define _DBG_CAT_IMPL(a, b) a##b
#define _DBG_CAT(a, b) _DBG_CAT_IMPL(a, b)

// 1. dbg(...) — universal printer (0 or more args, safe inside braceless if/else)
#define dbg(...) \
    do { ::_dbg::print_line_args(__LINE__, #__VA_ARGS__ __VA_OPT__(,) __VA_ARGS__); } while (0)

// 2. dbg_guard(cond[, vars...]) — loud assertion
#define dbg_guard(cond, ...) \
    do { if (!(cond)) { ::_dbg::fail_check(__LINE__, #cond, #__VA_ARGS__ __VA_OPT__(,) __VA_ARGS__); } } while (0)

// 7. dbg_fn(...) — RAII call-tree tracer for DFS / recursive DP
#define dbg_fn(...) \
    ::_dbg::ScopeGuard _DBG_CAT(_dbg_scope_, __LINE__)(__LINE__, __func__, #__VA_ARGS__ __VA_OPT__(,) __VA_ARGS__)

// 3. dbg_arr(a, n) or dbg_arr(a, l, r)
#define _DBG_ARR_2(a, n)    do { ::_dbg::print_arr_n(__LINE__, #a, (a), (n)); } while (0)
#define _DBG_ARR_3(a, l, r) do { ::_dbg::print_arr_slice(__LINE__, #a, (a), (l), (r)); } while (0)
#define _DBG_GET_3(_1, _2, _3, NAME, ...) NAME
#define dbg_arr(...) _DBG_GET_3(__VA_ARGS__, _DBG_ARR_3, _DBG_ARR_2)(__VA_ARGS__)

// 4. dbg_grid(g) or dbg_grid(g, rows, cols)
#define _DBG_GRID_1(g)       do { ::_dbg::print_grid_vec(__LINE__, #g, (g)); } while (0)
#define _DBG_GRID_3(g, r, c) do { ::_dbg::print_grid_rc(__LINE__, #g, (g), (r), (c)); } while (0)
#define _DBG_GET_GRID(_1, _2, _3, NAME, ...) NAME
#define dbg_grid(...) _DBG_GET_GRID(__VA_ARGS__, _DBG_GRID_3, _DBG_GRID_UNUSED, _DBG_GRID_1)(__VA_ARGS__)

// 5. dbg_tree(adj) or dbg_tree(adj, root)
#define _DBG_TREE_1(adj)       do { ::_dbg::print_tree_auto(__LINE__, #adj, (adj)); } while (0)
#define _DBG_TREE_2(adj, root) do { ::_dbg::print_tree_impl(__LINE__, #adj, (adj), (root)); } while (0)
#define _DBG_GET_2(_1, _2, NAME, ...) NAME
#define dbg_tree(...) _DBG_GET_2(__VA_ARGS__, _DBG_TREE_2, _DBG_TREE_1)(__VA_ARGS__)

// 6. dbg_bits(x) or dbg_bits(x, width)
#define _DBG_BITS_1(x)    do { ::_dbg::print_bits_impl(__LINE__, #x, (x), 0); } while (0)
#define _DBG_BITS_2(x, w) do { ::_dbg::print_bits_impl(__LINE__, #x, (x), (w)); } while (0)
#define dbg_bits(...) _DBG_GET_2(__VA_ARGS__, _DBG_BITS_2, _DBG_BITS_1)(__VA_ARGS__)

// 8. DBG_STRUCT(Type, field1, field2, ...) — enable dbg() on custom structs
//    Place directly inside your struct definition (supports up to 8 fields).
#define _DBG_F1(s, a) s.a
#define _DBG_F2(s, a, b) s.a, s.b
#define _DBG_F3(s, a, b, c) s.a, s.b, s.c
#define _DBG_F4(s, a, b, c, d) s.a, s.b, s.c, s.d
#define _DBG_F5(s, a, b, c, d, e) s.a, s.b, s.c, s.d, s.e
#define _DBG_F6(s, a, b, c, d, e, f) s.a, s.b, s.c, s.d, s.e, s.f
#define _DBG_F7(s, a, b, c, d, e, f, g) s.a, s.b, s.c, s.d, s.e, s.f, s.g
#define _DBG_F8(s, a, b, c, d, e, f, g, h) s.a, s.b, s.c, s.d, s.e, s.f, s.g, s.h
#define _DBG_GET_8(_1, _2, _3, _4, _5, _6, _7, _8, NAME, ...) NAME
#define _DBG_FIELDS(s, ...) \
    _DBG_GET_8(__VA_ARGS__, _DBG_F8, _DBG_F7, _DBG_F6, _DBG_F5, _DBG_F4, _DBG_F3, _DBG_F2, _DBG_F1)(s, __VA_ARGS__)

#define DBG_STRUCT(Type, ...)                                                      \
    friend std::string _dbg_to_str(const Type& _s) {                               \
        return ::_dbg::fmt_struct(#Type, #__VA_ARGS__, _DBG_FIELDS(_s, __VA_ARGS__)); \
    }
