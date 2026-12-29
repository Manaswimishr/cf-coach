# Phase 7: recursion, trees and graphs

**Status:** done. The visualizer draws recursion, linked lists, trees and graphs.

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

## Step 3: graphs

An adjacency list such as `vector<int> adj[200005]` or `vector<vector<pair<int, int>>> adj(n)` is drawn as circles and lines.
Try `visualizer/examples/graph_dfs.cpp` and `visualizer/examples/dijkstra.cpp`. Their input is in the comment at the top.

- **`adj[u]` in the code:** `u` is written above its node, with a thick border. The edge to `v` in `for (int v : adj[u])` is blue.
- **`visited[u]`** colors the node green. **`dist[u]`** and other arrays with the same index are written beside it.
- **A dashed border** is the node of a call that waits. In a depth-first search, these nodes are the way back to the start.
- **Lines and arrows:** a plain line if both directions exist, an arrow if only one does. If both exist with different weights,
  there are two curved arrows.

The recording did not need a new format: it is the same table of rows as before. Only the drawing is new.

### Graph or grid?

`vector<vector<int>>` can be a graph or a table. First, every number must be a possible node: not negative, and smaller
than the number of rows. Then the name decides: `adj`, `graph`, `g`, `tree`, `children` and similar names start as a
graph, all others as a grid. A button switches, and the choice is kept until the page is reloaded.

### Which nodes are drawn?

- `adj(n)`: all of them. The size says how many there are.
- `adj[200005]`: only nodes that have an edge, or whose list the program looks at. So `dfs(6)` shows node 6, even if it has no
  edges. Lines that only fill the list do not count, because before `cin >> u`, `u` contains garbage.
- Node 0 only if it has an edge, because most graphs here count from 1.

### Places

The page looks at the edges of the whole run and computes the places once. So the nodes never move, only the edges
appear. Every connected part is found with a depth-first search. If it has one edge less than nodes, it is a tree and gets levels.
Otherwise its nodes are put on a circle, in the order of the search.

### Speed

With large global arrays, the recorder made the same 100 numbers into texts at every step. Now it compares the bytes
in memory with those of the last time, and uses the old texts again if they are the same. A run of 476 steps went from 4.6 to
1.2 seconds inside GDB.

### Three bugs that we found on the way

- `bool visited[200005]` was shown as "?", because one byte per item looked like a text.
- Inside a lambda, variables of `main` that it does not use were shown with garbage.
- Lambdas and `std::function` variables showed their inside. Now they are "a function".

## Step 4: tests

| Tests | What they check | Run with |
|---|---|---|
| `visualizer/tests` | real C++ programs in the real container, all examples | `python -m pytest visualizer/tests` |
| `frontend/tests` | the rules: what is drawn where | `npm test --prefix frontend` |
| `backend/tests` | the endpoint, who may use it, wrong recordings | `pytest` in `backend` |

Most frontend tests use small recordings that we wrote by hand. They would still pass if the recorder changed its format. So
`frontend/tests/real` has one program and its real recording. The visualizer tests check that the recorder still
makes exactly this recording, and the frontend tests draw it. So both sides are held to the same file. This is called a contract
test. After a wanted change, make the file again with `python visualizer/tests/test_visualizer.py`.

We also ran 11 typical contest programs. They showed two gaps, which are closed now:

- **Classes:** inside a function of a class, its fields (`adj`, `parent`) are now variables like all others. Before,
  they were hidden in the text of `this`, and nothing was drawn.
- **`#define pb push_back`:** a line such as `adj[a].pb(b)` was not recognised as one that fills the list.

## Limits

**Recursion**

- More than 60 calls: no tree, only the stack. `fib(5)` has 15 calls, `fib(10)` has 177.
- Hundreds of open calls are slow to record, because GDB walks through all of them at every step. 500 calls inside each other took
  6 seconds in our test.
- A deep stack shows the newest nine calls and `main`.
- Results are shown for numbers, `bool`, characters and enums, and as a number for nodes. For all others, we show nothing and
  do not guess.
- Arrays from `new int[n]`: C++ does not store the length where we could read it, so the address is shown.
- An inner call that runs on one line with other calls has fewer steps.
- Constructors on one line are stepped over, because they only fill in the fields.

**Linked lists and trees**

- At most 50 nodes per step. The page says so if there are more.
- A pointer that was never set, or whose node was deleted, can show a node with nonsense values. If the
  memory cannot be read, the node shows "?". C++ does not tell us which pointers are valid.
- Trees that are stored in arrays (`tree[2 * i]`, `parent[v]`) are still shown as arrays.

**Graphs**

- At most 20 nodes, with numbers up to 20. The page says so if there are more.
- An adjacency matrix (`int adj[5][5]`), `map` and `set` as lists, and lists of edges stay as they are, without a graph.
- In pairs, the first number is the node and the second one the weight. `{weight, node}` gives a wrong or no graph.
- In a graph that counts from 0, node 0 is missing if it has no edges.
- Many steps with several global arrays of 200005 can reach the 2 MB limit of the recording. Smaller arrays help.

## Interview questions

**1. How do you know when a recursive call starts and ends?**
Start: GDB stops in a frame (the place of a call on the stack) that we have not seen yet. End: for each call we set a
`FinishBreakpoint` at the address where its caller continues. GDB stops there and tells us the returned value.
Comparing only the depth of the stack is not enough: in `fib(1) + fib(0)`, both calls have the same depth and can even use
the same memory. Each call is stored with the number of its caller, and that is all we need to draw the call tree.

**2. How do you draw a linked structure without going around in circles?**
It is a breadth-first search through the memory of the program. We start at the pointer variables, read the struct there, and
follow its pointers. A set of addresses that we have seen ends every circle, and there is a limit of 50 nodes.
Every address gets a small number, so the page never needs addresses. To save space, a step stores only nodes that
are new or have changed, and the page puts them together.

**3. How does the page decide between a list, a tree and a graph?**
For pointers: if every node has at most one pointer forward, it is a list. Everything else is drawn as a tree, and a
second way to a node becomes a dashed line. `prev` and `parent` are recognised by their names, because their type is the
same as that of `next`. For adjacency lists: every number must be a possible node, and then the name decides,
such as `adj` or `g`. That is a guess, so there is a button to change it.

**4. How do you place the nodes, and why no library?**
Tree: each leaf gets the next free column, and every parent is in the middle above its children. That takes O(n).
Graph: depth-first search finds the connected parts. A part with n nodes and n - 1 edges is a tree, any other goes on a circle.
On a circle, no three nodes are on one line, so no edge runs through another node. The places are computed once from the
edges of the whole run, so nothing moves during the replay. For at most 20 nodes this is enough, and I can explain every line.
A library would be better for large graphs.

**5. What made the recorder slow, and how did you find it?**
A graph program with global arrays needed 4.6 seconds, close to our limit of 10. I did not guess but ran Python's
profiler, `cProfile`, inside GDB. Nearly all of the time was spent turning the same numbers into texts at every step. Now we compare
the bytes in memory with those of the last time and use the old texts if they are equal. That took 1.2 seconds. It is only
allowed for plain numbers: a `string` contains an address, so its bytes can stay the same while its text changes.
