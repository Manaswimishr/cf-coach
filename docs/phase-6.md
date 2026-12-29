# Phase 6: visualizer core

**Status:** step 1 of 4 is done: the container image and the GDB script. Nothing is on the website yet.

## In one paragraph

You give a C++ program and its input. We run it once, one line at a time, and write down all variables before
every line. The result is a recording. Later, the page will replay this recording like a video, forwards and
backwards, without running the program again.

## What happens in a run

1. `sandbox.py` starts a new Docker container and sends in the code and the input.
2. `runner.py`, the first program in the container, saves the code and compiles it with g++. `-g` keeps the
   names and line numbers. `-O0` switches off optimizations, which would mix up the lines.
3. `runner.py` starts GDB, the debugger, and GDB runs our script `tracer.py`.
4. The script stops the program at `main`. Then it repeats: write down the line and the variables, tell GDB
   `step` (run one line), and so on until the program ends or a limit is reached.
5. `runner.py` prints the recording as JSON. `sandbox.py` reads it, and the container is deleted.

GDB can do this because Linux has `ptrace`: one program may stop another one, read its memory and let it
continue. GDB started the program itself, so it needs no special rights for that.

One step looks like this:

```json
{"line": 11, "function": "main", "output_length": 0, "variables": [
  {"name": "i", "type": "int", "scope": "local", "value": "1"},
  {"name": "a", "type": "std::vector<int>", "scope": "local", "value": {"length": 3, "items": ["3", "0", "0"]}}
]}
```

## Details that matter

- **Garbage:** GDB can see a variable before its line has run. Then it contains random old memory. We show a
  variable only after its line. `int n;` without a value still shows whatever is in memory, because that is
  what your program would really read.
- **Library code:** nobody wants to walk through the inside of `sort`. GDB steps over everything in
  `/usr/include`, and shows a vector as a list with its "pretty printers".
- **Output:** C++ normally collects output and writes it later. `setup.cpp` switches that off, so we know which
  line printed what.
- **Partial recordings:** every step is written to the file at once. If the time is over, the steps until then
  are still there.

## Limits

| Limit | Value |
|---|---|
| compiling, tracing, whole run | 10 s, 10 s, 25 s |
| memory, CPU, processes | 512 MB without swap, 1 core, 64 |
| network | none |
| disk | read-only, and two folders of 64 MB in memory |
| recording | 1,000 steps, 2 MB, 50 variables per step |
| values | 100 items per array, 20 x 20 for grids, 200 characters per text |
| code, input, output | 64 KB each |

There are two layers. The limits inside the container give good messages. The limits outside, in `sandbox.py`,
protect the computer. The user's program could attack everything inside the container, also our own scripts,
so only the outer layer counts for security. For the same reason, the answer is never trusted and its size is
limited while it is read.

## Known limits

- A loop that stays on one line, such as `for (...) x++;`, is slow, because GDB then runs machine instruction by
  machine instruction. The time limit stops it, and the message says what to change.
- Programs with several large grids can reach 2 MB before 1,000 steps.
- Functions that the library calls, such as a comparison function for `sort`, are stepped over.
- Containers share the Linux kernel with the computer. A bug in the kernel could let code escape. See Phase 8.
