#include <bits/stdc++.h>
using namespace std;

// Number of ways from the top left to the bottom right corner, only right and down. # is a wall.
int main() {
    vector<string> maze = {"..#.", "....", ".#.."};
    int ways[3][4] = {};
    for (int r = 0; r < 3; r++) {
        for (int c = 0; c < 4; c++) {
            if (maze[r][c] == '#') continue;
            if (r == 0 && c == 0) ways[r][c] = 1;
            if (r > 0) ways[r][c] += ways[r - 1][c];
            if (c > 0) ways[r][c] += ways[r][c - 1];
        }
    }
    cout << ways[2][3];
}
