#include <bits/stdc++.h>
using namespace std;

vector<int> divisors[100002]; // N_divisors()
void N_divisors(int n)        // N = 10^5, ~0.1 sec
{
    for (int i = 1; i <= n; i++)
        for (int j = i; j <= n; j += i)
            divisors[j].push_back(i);
}

int main()
{
    return 0;
}
