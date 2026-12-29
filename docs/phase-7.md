# Phase 7: recursion, trees and graphs

**Status:** step 1 of 4 is done: recursion. Linked lists and trees, graphs, and the interview questions follow.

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

## Limits

- More than 60 calls: no tree, only the stack. `fib(5)` has 15 calls, `fib(10)` has 177.
- A deep stack shows the newest nine calls and `main`.
- Results are shown for numbers, `bool`, characters and enums. For all others, we show nothing and do not guess.
- Arrays from `new int[n]`: C++ does not store the length where we could read it, so the address is shown.
- An inner call that runs on one line with other calls has fewer steps.
