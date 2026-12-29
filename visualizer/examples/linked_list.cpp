#include <bits/stdc++.h>
using namespace std;

struct Node {
    int value;
    Node *next;
};

int main() {
    // Build 1 -> 2 -> 4.
    Node *head = new Node{1, nullptr};
    head->next = new Node{2, nullptr};
    head->next->next = new Node{4, nullptr};

    // Put 3 behind 2.
    Node *cur = head->next;
    Node *fresh = new Node{3, nullptr};
    fresh->next = cur->next;
    cur->next = fresh;

    // Turn the list around.
    Node *prev = nullptr;
    cur = head;
    while (cur != nullptr) {
        Node *next = cur->next;
        cur->next = prev;
        prev = cur;
        cur = next;
    }
    head = prev;

    for (cur = head; cur != nullptr; cur = cur->next) {
        cout << cur->value << " ";
    }
}
