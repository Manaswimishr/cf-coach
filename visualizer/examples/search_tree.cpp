#include <bits/stdc++.h>
using namespace std;

struct Node {
    int key;
    Node *left, *right;
};

Node *insert(Node *node, int key) {
    if (node == nullptr) {
        return new Node{key, nullptr, nullptr};
    }
    if (key < node->key) {
        node->left = insert(node->left, key);
    } else {
        node->right = insert(node->right, key);
    }
    return node;
}

void print(Node *node) {
    if (node == nullptr) return;
    print(node->left);
    cout << node->key << " ";
    print(node->right);
}

int main() {
    Node *root = nullptr;
    for (int key : {5, 3, 8, 4, 9}) {
        root = insert(root, key);
    }
    print(root);
}
