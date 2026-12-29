#include <bits/stdc++.h>
using namespace std;

void merge_sort(int a[], int left, int right) {
    if (left == right) return;
    int mid = (left + right) / 2;
    merge_sort(a, left, mid);
    merge_sort(a, mid + 1, right);

    vector<int> sorted;
    int i = left, j = mid + 1;
    while (i <= mid || j <= right) {
        if (j > right || (i <= mid && a[i] <= a[j])) {
            sorted.push_back(a[i]);
            i++;
        } else {
            sorted.push_back(a[j]);
            j++;
        }
    }
    for (int k = left; k <= right; k++) {
        a[k] = sorted[k - left];
    }
}

int main() {
    int a[6] = {5, 2, 6, 1, 4, 3};
    merge_sort(a, 0, 5);
    for (int x : a) {
        cout << x << " ";
    }
}
