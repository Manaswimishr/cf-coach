#include <bits/stdc++.h>
using namespace std;

struct Node {
    int key;
    Node *left = nullptr, *right = nullptr;
};

class Graph {
    vector<vector<int>> adj;
    vector<bool> seen;

  public:
    Graph(int n) : adj(n), seen(n) {
    }
    void add(int a, int b) {
        adj[a].push_back(b);
        adj[b].push_back(a);
    }
    int count(int u) {
        seen[u] = true;
        int sum = 1;
        for (int v : adj[u]) {
            if (!seen[v]) sum += count(v);
        }
        return sum;
    }
};

int main() {
    Node *root = new Node{5};
    root->left = new Node{3};
    root->right = new Node{8};
    Graph graph(4);
    graph.add(1, 2);
    graph.add(2, 3);
    cout << graph.count(1);
}
