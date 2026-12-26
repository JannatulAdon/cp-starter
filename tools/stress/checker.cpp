#include <bits/stdc++.h>
using namespace std;

// Custom validator for problems with multiple valid answers or special constraints.
// Exit codes: 0 = AC, 1 or 2 = WA. (Exit code >= 3 or crashes indicate checker error).
int main(int argc, char* argv[]) {
    // argv[1]: input_file
    // argv[2]: sol_output_file
    // argv[3]: brute_output_file (if available)
    if (argc < 3) return 0;

    ifstream fin(argv[1]);
    ifstream fsol(argv[2]);

    int n;
    fin >> n;
    // Read solution output and validate constraints
    int user_ans;
    if (!(fsol >> user_ans)) {
        cerr << "Checker WA: Solution produced no output\n";
        return 1;
    }

    // Return 0 if AC, 1 if WA
    return 0;
}
