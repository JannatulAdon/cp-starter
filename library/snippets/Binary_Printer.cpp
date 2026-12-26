#include <iomanip>
#include <iostream>
using namespace std;

void binary(long long input)
{
    unsigned long long u;
    if (input < 0)
    {
        cout << "-";
        // Safe for LLONG_MIN (avoids signed overflow on -input)
        u = 0ULL - static_cast<unsigned long long>(input);
    }
    else
    {
        u = static_cast<unsigned long long>(input);
    }
    int bits[64];
    int count = 0;
    do
    {
        bits[count++] = (int)(u & 1ULL);
        u >>= 1;
    } while (u > 0);

    int width = max(16, ((count + 3) / 4) * 4);
    for (int i = width - 1; i >= 0; i--)
    {
        if (i % 4 == 3)
            cout << ' ';
        cout << (i >= count ? 0 : bits[i]);
    }
}

void output(long long in1)
{
    cout << setw(3) << in1 << " => ";
    binary(in1);
    cout << '\n';
}

int main()
{
    int start = 1, end = 100;
    // cin >> start >> end;
    for (int i = start; i <= end; i++)
        output(i);
    return 0;
}
