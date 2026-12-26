#include <bits/stdc++.h>
using namespace std;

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

long long powermod(long long a, long long b, long long M) // Returns a^b mod M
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

int main()
{
    return 0;
}
