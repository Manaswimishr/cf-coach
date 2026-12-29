# Visualizer

Runs a C++ program line by line in a locked container and records its variables.

| File | What it does |
|---|---|
| `Dockerfile` | the image: Ubuntu with g++, GDB and Python |
| `runner.py` | first program in the container: compile, record, print the answer |
| `tracer.py` | runs inside GDB: one line at a time, write down all variables |
| `nodes.py` | used by `tracer.py`: follow the pointers of linked lists and trees |
| `setup.cpp` | linked into every program, so that output appears at the line that prints it |
| `try_it.py` | try it in a terminal, without the website |
| `examples/` | small C++ programs |
| `tests/` | real programs in the real container, also hostile ones |

The container is started by `runner/sandbox.py`, which also holds all security limits.
How to run it: [README](../README.md), without the page: [setup guide](../docs/setup-guide.md).
Tests: `python -m pytest visualizer/tests` from the repo root.
 Why it is built this way: [docs/DECISIONS.md](../docs/DECISIONS.md).
