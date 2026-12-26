#include <bits/stdc++.h>
using namespace std;

long long fact[10000009];
void precal(int n, int M)
{
    fact[0] = 1 % M;
    for (int i = 1; i <= n; i++)
        fact[i] = (fact[i - 1] * i) % M;
}

// Note: M must be prime for Fermat modular inverse (M - 2).
long long mul_mod(long long a, long long b, long long M)
{
#ifdef __SIZEOF_INT128__
    return (long long)((__int128)a * b % M);
#else
    long long res = 0;
    a %= M;
    while (b > 0)
    {
        if (b & 1) res = (res + a) % M;
        a = (a * 2) % M;
        b >>= 1;
    }
    return res;
#endif
}

long long powermod(long long a, long long b, long long M)
{
    if (M == 1)
        return 0;
    a = ((a % M) + M) % M;
    long long ans = 1;
    while (b > 0)
    {
        if (b & 1)
            ans = mul_mod(ans, a, M);
        a = mul_mod(a, a, M);
        b >>= 1;
    }
    return ans;
}

long long NCR(int n, int r, int M)
{
    if (r < 0 || r > n)
        return 0;
    return mul_mod(fact[n], powermod(mul_mod(fact[r], fact[n - r], M), M - 2, M), M);
}

int main()
{
    precal(10000000, 1000000007);
    return 0;
}
