"""Runs a compiled C++ program line by line and records its variables.

GDB runs this file itself: gdb --batch -x tracer.py ./program
The module `gdb` exists only inside GDB. The recording is a file with one JSON object per line, so
that everything up to the last line is still there if we are stopped in the middle.
"""

import itertools
import json
import os
import re

import gdb

SOURCE = "main.cpp"
MAX_STEPS = 1000
MAX_TRACE_BYTES = 2_000_000
MAX_OUTPUT_BYTES = 64 * 1024
MAX_VARIABLES = 50
MAX_ITEMS = 100  # of an array
MAX_GRID = 20  # rows and columns, if the items are arrays themselves
MAX_TEXT = 200


# --- One value ---


def read_value(value, depth=0):
    """A C++ value as something that JSON can store: a text, or {"length": ..., "items": [...]}."""
    if value.type.strip_typedefs().code in (gdb.TYPE_CODE_REF, gdb.TYPE_CODE_RVALUE_REF):
        value = value.referenced_value()
    if depth < 2:  # deeper levels of a 3D array are shown as text
        array = read_array(value)
        if array is not None:
            length, items = array
            items = list(itertools.islice(items, MAX_ITEMS))
            if depth > 0 or (items and read_array(items[0]) is not None):
                items = items[:MAX_GRID]
            return {
                "length": length,  # can be larger than the number of items we send
                "items": [read_value(item, depth + 1) for item in items],
            }
    text = value.format_string(max_elements=MAX_ITEMS, repeat_threshold=0)
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "..."


def read_array(value):
    """(length, items) of an array, vector, deque or std::array. None for everything else."""
    kind = value.type.strip_typedefs()
    if kind.code == gdb.TYPE_CODE_ARRAY:
        if kind.target().strip_typedefs().sizeof == 1:
            return None  # char name[20] is a text
        first, last = kind.range()
        return last - first + 1, (value[i] for i in range(first, last + 1))
    if (kind.name or "").startswith("std::array<"):
        return read_array(value["_M_elems"])
    # GDB comes with "pretty printers" that know how the containers of C++ look inside.
    printer = gdb.default_visualizer(value)
    if printer is None or getattr(printer, "display_hint", lambda: None)() != "array":
        return None
    # The printer says for example "std::vector of length 5, capacity 8".
    length = re.search(r"(?:length|with) (\d+)", str(printer.to_string()))
    # vector<bool> gives Python values, and gdb.Value makes them the same as all others.
    return int(length[1]) if length else 0, (gdb.Value(item) for _, item in printer.children())


# --- The variables of one step ---


def in_our_code(symbol):
    return symbol.symtab is not None and os.path.basename(symbol.symtab.filename) == SOURCE


def global_variables(block):
    """Variables outside of every function. They are the same during the whole run."""
    symbols = itertools.chain(block.global_block, block.static_block)
    return [s for s in symbols if s.is_variable and in_our_code(s)]


def visible_symbols(frame, line, already_there):
    """The local variables that exist now, the innermost block first.

    Before its own line has run, a variable contains garbage and is left out. On the line itself it
    counts only if it was `already_there`, like the `i` when a for loop comes round again.
    """
    symbols = []
    block = frame.block()
    while block is not None and not block.is_global and not block.is_static:
        for symbol in block:
            if symbol.is_argument or (
                symbol.is_variable
                and (symbol.line < line or (symbol.line == line and key(symbol) in already_there))
            ):
                symbols.append(symbol)
        block = block.superblock
    return symbols


def key(symbol):
    return symbol.name, symbol.line  # two loops can both have an i


def read_variables(frame, local_symbols, global_symbols):
    variables = []
    names = set()  # an inner variable hides an outer one with the same name
    for symbol in local_symbols + global_symbols:
        if symbol.name in names or symbol.name.startswith("__"):  # __ is made by the compiler
            continue
        if len(variables) == MAX_VARIABLES:
            break
        names.add(symbol.name)
        try:
            value = read_value(symbol.value(frame))
        except Exception:  # broken data can cause any error in a pretty printer
            value = "?"
        variables.append(
            {
                "name": symbol.name,
                "type": str(symbol.type),
                "scope": "global" if symbol in global_symbols else "local",
                "value": value,
            }
        )
    return variables


# --- The run ---


def last_line_of_function(frame):
    """The line with the closing bracket."""
    block = frame.block()
    while block.function is None:
        block = block.superblock
    return gdb.find_pc_line(block.end - 1).line


class Recorder:
    def __init__(self, trace_path, output_path):
        self.trace = open(trace_path, "w", encoding="utf-8")
        self.output_path = output_path
        self.stopped_by = None  # name of the signal that stopped the program
        self.exit_code = None
        self.exited = False
        gdb.events.stop.connect(self.on_stop)
        gdb.events.exited.connect(self.on_exit)

    def on_stop(self, event):
        if isinstance(event, gdb.SignalEvent):
            self.stopped_by = event.stop_signal

    def on_exit(self, event):
        self.exited = True
        self.exit_code = getattr(event, "exit_code", None)  # missing after a kill

    def write(self, data):
        self.trace.write(json.dumps(data, separators=(",", ":")) + "\n")
        self.trace.flush()

    def record(self):
        """Step through the program. Returns why the recording ended."""
        global_symbols = None
        already_there = set()
        last_depth = 0
        steps = 0
        while not self.exited and self.stopped_by is None:
            frame = gdb.selected_frame()
            place = frame.find_sal()
            if place.symtab is None or os.path.basename(place.symtab.filename) != SOURCE:
                gdb.execute("finish", to_string=True)  # not our code: run until it returns
                continue
            if steps == MAX_STEPS:
                return "step_limit"
            if self.trace.tell() > MAX_TRACE_BYTES:
                return "trace_limit"
            output_bytes = os.path.getsize(self.output_path)
            if output_bytes > MAX_OUTPUT_BYTES:
                return "output_limit"

            if global_symbols is None:
                global_symbols = global_variables(frame.block())
            depth = count_frames(frame)
            if depth > last_depth:
                already_there = set()  # a new function call
            local_symbols = visible_symbols(frame, place.line, already_there)
            self.write(
                {
                    "line": place.line,  # the line that runs next
                    "function": frame.name(),
                    "variables": read_variables(frame, local_symbols, global_symbols),
                    "output_bytes": output_bytes,  # printed until now
                }
            )
            steps += 1
            already_there = {key(symbol) for symbol in local_symbols}
            last_depth = depth
            if place.line == last_line_of_function(frame):
                last_depth = 0  # the function ends, so the next step is in another call
            gdb.execute("step", to_string=True)

        if self.stopped_by is not None:
            return "crashed"
        # Without an exit code, the program was killed from outside: it used too much memory.
        return "finished" if self.exit_code is not None else "memory_limit"


def count_frames(frame):
    count = 0
    while frame is not None:
        count += 1
        frame = frame.older()
    return count


def main():
    trace_path, output_path = os.environ["TRACE_FILE"], os.environ["OUTPUT_FILE"]
    recorder = Recorder(trace_path, output_path)
    gdb.execute("set pagination off")
    gdb.execute("set confirm off")
    gdb.execute("set print null-stop on")  # char name[20] = "bob" is shown as "bob"
    # GDB would ask Linux for fixed memory addresses. Docker forbids it, and we do not need it.
    gdb.execute("set disable-randomization off")
    # Step over the code of the standard library. "*" does not include "/", so one rule per level.
    for level in range(1, 8):
        gdb.execute("skip -gfi /usr/include" + "/*" * level, to_string=True)

    gdb.execute("tbreak -qualified main", to_string=True)
    # 2>&1: cerr and messages such as "Assertion failed" are shown as output too.
    gdb.execute(f"run < {os.environ['INPUT_FILE']} > {output_path} 2>&1", to_string=True)
    try:
        reason = recorder.record()
    except gdb.error as error:
        recorder.write({"end": "tracer_error", "detail": str(error)})
        return
    recorder.write({"end": reason, "signal": recorder.stopped_by, "exit_code": recorder.exit_code})


main()
