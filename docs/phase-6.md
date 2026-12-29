# Phase 6: visualizer core

**Status:** done. Recursion, trees and graphs follow in Phase 7.

## In one paragraph

You give a C++ program and its input. We run it once, one line at a time, and write down all variables before
every line. The result is a recording. The page replays this recording like a video, forwards and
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

## The endpoint

`POST /users/{handle}/visualizer` with `{"code": "...", "input": "..."}` answers with the recording.

1. `require_owner` checks that you are signed in and own the handle. It is the same check as for all private data.
   Nobody else can start a container.
2. The backend gives its database connection back. A run takes up to 25 seconds and does not need it.
3. If another program is running, the answer is "busy" at once. Waiting requests would pile up.
4. The container runs, and its answer is compared with the classes in `recording.py`. One wrong name, type or
   number, and the whole recording is refused.

| Answer | Meaning |
|---|---|
| 200 | a recording. Also for compiler errors, crashes and time limits: `status` says which |
| 401, 403 | not signed in, not the owner |
| 413 | code or input over 64 KB, or a request over 1 MB |
| 422 | the request has the wrong form |
| 429 | another program is running |
| 503 | Docker is not running, the image is missing, or the container gave a strange answer |

The code is not stored and not written to a log, also not in error messages.

## The page

The backend sends the whole recording in one answer. After that, moving through the steps needs no server at all:
the page only changes one number, the index of the step.

| File in `frontend/src` | Job |
|---|---|
| `Visualizer.tsx` | code, input, Run button, messages. Keeps the recording and the index of the step |
| `CodeEditor.tsx` | the Monaco editor (the editor of VS Code), the highlighted line, compiler errors |
| `Replay.tsx` | Play, buttons, slider, arrow keys and output of one step |
| `VariableList.tsx` | all variables of one step, arrays first |
| `ArrayDrawing.tsx` | draws the boxes, the grid and the arrows |
| `shapes.ts` | decides what is drawn: which boxes, which changed, which arrows |
| `recording.ts` | small functions without any page code: what changed, what was printed until now, short type names |

- **"Changed":** a variable is compared with the last earlier step *of the same function*. If `main` calls `f` and
  comes back, the variables of `main` are compared with the time before the call.
- **Output:** every step only stores how many characters were printed until then. The page cuts the full output there.
- **Highlight:** the marked line runs *next*. After a crash, the last line is red.
- **Changed code:** the line numbers of a recording belong to the code that was run. If the code is edited, the
  highlight disappears and the page asks to run again.
- **Compiler errors:** g++ writes `main.cpp:5:3: error: ...`. The page reads line and column from that text and
  underlines the place in the editor.
- **Play:** a timer goes one step further. The new step starts the next timer, until the last step. Any step that
  the user chooses stops it.
- **Loading:** the editor is large (about 1 MB compressed), so the browser loads it only when the Visualizer
  is opened.
- **Access:** the page uses the verified handle of the signed-in account, not the handle that is being viewed.

## The drawings

| In the code | Drawing |
|---|---|
| `vector`, array, `deque`, `array` | a row of boxes with their positions |
| `stack`, `queue`, `priority_queue` | a row of boxes without positions, because there is no `a[i]` |
| two dimensions | a grid. The row and the column of the arrows are light blue |
| `string` with `s[i]`, `vector<string>` with `maze[r][c]` | one box per character |
| everything else | a small card with the value as text |

A box is dark blue if its value differs from the last earlier step of the same function.

**How does the page know that `i` is an index of `a`?** The recording does not say it: for GDB, `i` is just a
number. So `findIndexUses` searches the code for the text `a[i]`:

1. Remove comments and texts in quotes, so that nothing in them counts.
2. Find a name followed by brackets. If there is only a name in the brackets, it is an index. `a[i + 1]` is not,
   because an arrow at `i` would point to the wrong box.
3. Skip declarations: in `int a[n]`, `n` is the size.
4. Binary search is special, because the code only contains `a[mid]`. If `mid` is computed with `/ 2` from two other
   names, these are the two ends and get arrows too.

If the number is outside of the array, there is no box to point at. Then a line says "Not at a box: j = 4". This
is normal after a loop, and a hint if the program crashes.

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

- The arrows come from searching the text, not from really understanding C++. If two functions use the same names for
  different things, an arrow can be wrong. The values are always the real ones.
- In `void f(int a[])`, C++ passes only an address, without the length. It is shown as an address. A
  `vector<int>&` is drawn.
- Large arrays show the first 100 items, and grids the first 20 rows and columns.
- A `priority_queue` is drawn in the order of its heap: only the first box is sure to be the top.

- A loop that stays on one line, such as `for (...) x++;`, is slow, because GDB then runs machine instruction by
  machine instruction. The time limit stops it, and the message says what to change.
- The code is gone after a reload of the page, because it is not saved anywhere.
- Monaco does not officially support phones. Showing and stepping work on a small screen, but typing code there
  can be awkward.
- Programs with several large grids can reach 2 MB before 1,000 steps.
- Functions that the library calls, such as a comparison function for `sort`, are stepped over.
- "One run at a time" is a lock inside the backend process. With several backend processes, each has its own. One
  user can also keep the visualizer busy for the others. Both are open for Phase 8.
- Containers share the Linux kernel with the computer. A bug in the kernel could let code escape. See Phase 8.

## Interview questions

**1. Why record everything first, and not debug live?**
A live debugger needs one running container per user, for as long as they look at it. It also cannot easily go
back. A recording is a list: going back is `index - 1`, the container lives a few seconds, and it can be limited
strictly. The price is a limit on the number of steps.

**2. How do you run code from strangers safely?**
In a Docker container without network, with a read-only disk, limits for memory, CPU, processes and time, and
without root rights. The limits are set from outside, because the code could change anything inside. The answer of the
container is checked like user input. Only verified owners can run code. What remains is a bug in the Linux
kernel, which containers share with the host. A virtual machine around it would help against that.

**3. How does GDB know the variables?**
We compile with `-g`, so g++ writes down where each variable lives and which line belongs to which instruction. GDB
stops the program with `ptrace`, a function of Linux, and reads its memory. Our Python script steps line by
line and stores every value. Containers such as `vector` are read with the pretty printers of GDB, because in
memory a vector is only three pointers.

**4. How does the page know what changed and where the arrows go?**
Changed: compare the value with the last earlier step of the same function. Comparing with the step directly before
would be wrong after a call, because the called function has other variables. Arrows: a search for `a[i]` in the
code, as described above. It is a rule of thumb, and I can name the cases where it fails.

**5. What was difficult?**
Variables that do not have a value yet: GDB shows random old memory for them. We show a variable only after its line
has run. But in a `for` loop, `i` is declared on the same line that runs again and again, so we also remember
which variables were already there.
