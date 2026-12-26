// Prints all non-empty subsequences of a string
#include <bits/stdc++.h>
using namespace std;

void subsequences(string &prefix, const string &s, size_t idx)
{
    if (!prefix.empty())
        cout << prefix << '\n';

    for (size_t i = idx; i < s.size(); ++i)
    {
        prefix.push_back(s[i]);
        subsequences(prefix, s, i + 1);
        prefix.pop_back();
    }
}

int main()
{
    ios_base::sync_with_stdio(false);
    cin.tie(nullptr);
    string inputString = "ABC";
    string prefix;
    prefix.reserve(inputString.size());
    subsequences(prefix, inputString, 0);
    return 0;
}
