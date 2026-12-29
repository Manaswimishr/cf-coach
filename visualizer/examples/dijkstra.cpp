#include <bits/stdc++.h>
using namespace std;

// Shortest ways from node 0. The edges have one direction and a length.
// Input: 5 6  0 1 4  0 2 1  2 1 2  1 3 5  2 3 8  3 4 3
int main() {
    int n, m;
    cin >> n >> m;
    vector<vector<pair<int, int>>> adj(n);
    for (int i = 0; i < m; i++) {
        int a, b, w;
        cin >> a >> b >> w;
        adj[a].push_back({b, w});
    }

    vector<int> dist(n, INT_MAX);
    priority_queue<pair<int, int>, vector<pair<int, int>>, greater<>> todo;
    dist[0] = 0;
    todo.push({0, 0});
    while (!todo.empty()) {
        auto [d, u] = todo.top();
        todo.pop();
        if (d > dist[u]) continue;
        for (auto [v, w] : adj[u]) {
            if (d + w < dist[v]) {
                dist[v] = d + w;
                todo.push({dist[v], v});
            }
        }
    }
    for (int d : dist) cout << d << " ";
}
