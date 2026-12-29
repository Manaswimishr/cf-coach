# Phase 7: recursion, trees and graphs

**Status:** steps 1 and 2 of 4 are done: recursion, linked lists and trees. Graphs and the interview questions follow.

## Step 1: recursion

The page shows three new things if a program calls its own functions:

- **Call tree:** every call is a box below the call that started it. Dark blue is running, light blue is waiting, white has
  ended. An ended call shows what it returned.
- **Call stack:** the calls that have not ended, the running one on top. A click shows the variables of an older one.
- **Arrays as arguments:** in `void f(int a[])`, `a` is drawn as an array.

### What is recorded

Every call gets a number when it starts, and is written down once:

```json
{"function": "fib", "arguments": ["3"], "caller": 1, "result": "2"}
```

A step only stores the number of its call. From `caller`, the page can build the tree and the stack: start at the
running call and go from caller to caller until `main`.

### How GDB knows that a call has ended

Two calls in a row, as in `fib(1) + fib(0)`, can use exactly the same place in memory. So the place alone
does not tell them apart. For each call we set a `FinishBreakpoint`: a breakpoint at the address where the caller
continues. GDB tells us there that the call has ended, and what it returned.

If the caller continues with a new line, we also stop there. Otherwise GDB would skip this line, and the way back up a
recursion would be missing.

### Older calls can be out of date

We do not record all open calls at every step. With a recursion of depth 500, that would be 500 times as much data. The page
shows an older call as it was at its own last step. If an inner call changes one of its variables through a
reference, the page does not know that. So each older card says "may be out of date" and names the step.

### Arrays as arguments

C++ passes only the address of the first item. We remember where the arrays of the callers are in memory: from which
address to which. If the argument points into one of them and has the same type, we know how many items follow.

### Lambdas

`auto dfs = [&](auto&& self, int node)` is an ordinary call. `function<void(int)> dfs = ...` runs through the
standard library, which we step over. So we set a breakpoint in each lambda, and stop there only if
`std::function` called it. A lambda that `sort` calls is still stepped over.

### Exceptions

GDB lost the program after a `throw`, and the recording ended early. Now it stops at the `catch`. The calls in between have
ended without a result.

## Step 2: linked lists and trees

The card "Linked nodes" draws everything that a pointer variable can reach. `head`, `cur` and `root` are written above their
node, as `i` and `j` are for arrays. Blue names belong to the running call, grey ones to calls that wait for it.
Try `visualizer/examples/linked_list.cpp` and `visualizer/examples/search_tree.cpp`.

### What is a node?

A struct or class of your own code that can lead to its own type again. `struct Node { int v; Node *next; }` can. This
also works through an array (`Trie *next[26]`), a `vector<Node *>` or a `unique_ptr<Node>`. The name of the struct does not
matter.

### What is recorded

Every address gets a small number when we first see it. A pointer is then written as `#3`, and a node once with its fields:

```json
{"number": 3, "type": "Node", "fields": [{"name": "key", "value": "8"}, {"name": "left", "value": "nullptr"}]}
```

The script starts at the variables and follows the pointers level by level (breadth-first search). It remembers which nodes
it has seen, so a circle ends. A step stores only nodes that are new or have changed. The page puts them together.

### How the page decides what to draw

1. **At most one pointer forward in every node:** a list, from left to right. `prev` and `parent` do not count as forward:
   they lead back to where we came from, so they become a second arrowhead.
2. **Everything else:** a tree, from top to bottom. An empty left side keeps its space, so a right child is on the right.
3. **A second way to a node** (a shared child or a circle in a tree) is a dashed line. Every node is drawn only once.

If a list is turned around, the nodes stay where they are while every arrow leads to a neighbour. Only the arrows
change. If a node is put into the list, it moves to its place.

### Speed

1,000 steps with a tree of 48 nodes took 3 seconds in our test, 5 seconds with a text in each node. The limit is 10 seconds.
A node whose bytes are the same as before is not read again.

## Limits

- At most 50 nodes per step. The page says so if there are more.
- A pointer that was never set, or whose node was deleted, can show a node with nonsense values. If the
  memory cannot be read, the node shows "?". C++ does not tell us which pointers are valid.
- Trees that are stored in arrays (`tree[2 * i]`, `parent[v]`) are still shown as arrays.
- Constructors on one line are stepped over, because they only fill in the fields.

- More than 60 calls: no tree, only the stack. `fib(5)` has 15 calls, `fib(10)` has 177.
- A deep stack shows the newest nine calls and `main`.
- Results are shown for numbers, `bool`, characters and enums. For all others, we show nothing and do not guess.
- Arrays from `new int[n]`: C++ does not store the length where we could read it, so the address is shown.
- An inner call that runs on one line with other calls has fewer steps.
