#include <bits/stdc++.h>
using namespace std;

// Binet's formula in O(1): exact integer up to n = 89 in 80-bit long double, approximate beyond
long double fibonacci_binet(unsigned int n)
{
    static const long double sqrt5 = sqrtl(5.0L);
    static const long double phi = (1.0L + sqrt5) * 0.5L;
    long double fib = (powl(phi, (long double)n) - powl(1.0L - phi, (long double)n)) / sqrt5;
    return roundl(fib);
}

int main()
{
    cout << fixed << setprecision(0) << fibonacci_binet(89) << '\n';
    return 0;
}
