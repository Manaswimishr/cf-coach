#include <bits/stdc++.h>
using namespace std;

// In how many ways can you walk from the top left to the bottom right corner?
int main() {
    int rows = 3, columns = 4;
    vector<vector<int>> ways(rows, vector<int>(columns, 1));
    for (int r = 1; r < rows; r++) {
        for (int c = 1; c < columns; c++) {
            ways[r][c] = ways[r - 1][c] + ways[r][c - 1];
        }
    }
    cout << ways[rows - 1][columns - 1] << endl;
}
