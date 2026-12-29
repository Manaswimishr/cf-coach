#include <bits/stdc++.h>
using namespace std;

// Input: how many numbers, the sorted numbers, and the number to find.
// Example: 8  1 3 4 7 9 11 15 20  11
int main() {
    int n, target;
    cin >> n;
    vector<int> a(n);
    for (int& x : a) cin >> x;
    cin >> target;

    int low = 0, high = n - 1;
    while (low < high) {
        int mid = (low + high) / 2;
        if (a[mid] < target) {
            low = mid + 1;
        } else {
            high = mid;
        }
    }
    cout << "Position " << low;
}
