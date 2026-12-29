#include <bits/stdc++.h>
using namespace std;

// Depth-first search. Node 6 has no edges.
// Input: 6 5  1 2  1 3  2 4  3 4  4 5
vector<int> adj[200005];
bool visited[200005];
int depth[200005];

void dfs(int u) {
    visited[u] = true;
    for (int v : adj[u]) {
        if (!visited[v]) {
            depth[v] = depth[u] + 1;
            dfs(v);
        }
    }
}

int main() {
    int n, m;
    cin >> n >> m;
    for (int i = 0; i < m; i++) {
        int u, v;
        cin >> u >> v;
        adj[u].push_back(v);
        adj[v].push_back(u);
    }
    int parts = 0;
    for (int i = 1; i <= n; i++) {
        if (!visited[i]) {
            dfs(i);
            parts++;
        }
    }
    cout << parts;
}
