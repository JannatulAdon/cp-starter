#include <bits/stdc++.h>
using namespace std;

const int MAXN = 10000000;
bitset<MAXN + 5> mark; // ~1.2 MB (safe for 256 MB OJ limits)
vector<int> prime;

void sieve(int n)
{
    n = min(n, MAXN);
    prime.clear();
    mark.reset();
    mark[0] = mark[1] = 1;
    for (int i = 4; i <= n; i += 2)
        mark[i] = 1;
    if (n >= 2)
        prime.push_back(2);
    for (int i = 3; i <= n; i += 2)
    {
        if (!mark[i])
        {
            prime.push_back(i);
            for (long long j = 1LL * i * i; j <= n; j += 2LL * i)
                mark[(size_t)j] = 1;
        }
    }
}

int main()
{
    return 0;
}
