/** What the visualizer shows first, so that a visitor can press Run at once. */
export const EXAMPLE_CODE = `#include <bits/stdc++.h>
using namespace std;

int main() {
    int n;
    cin >> n;
    vector<int> a(n);
    for (int i = 0; i < n; i++) {
        cin >> a[i];
    }

    // Bring the smallest number to the front, then the next one, and so on.
    for (int i = 0; i < n; i++) {
        for (int j = i + 1; j < n; j++) {
            if (a[j] < a[i]) {
                swap(a[i], a[j]);
            }
        }
    }

    for (int x : a) {
        cout << x << " ";
    }
}
`;

export const EXAMPLE_INPUT = "4\n3 1 4 2\n";
