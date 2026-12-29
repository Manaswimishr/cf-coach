"""Runs a compiled C++ program line by line and records its variables.

GDB runs this file itself: gdb --batch -x tracer.py ./program
The module `gdb` exists only inside GDB. The recording is a file with one JSON object per line, so
that everything up to the last line is still there if we are stopped in the middle.
"""

import itertools
import json
import os
import re
import sys

import gdb

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # GDB does not do this by itself

from nodes import SIMPLE, NodeReader, item_type, members  # noqa: E402

SOURCE = "main.cpp"
MAX_STEPS = 1000
MAX_TRACE_BYTES = 2_000_000
MAX_OUTPUT_BYTES = 64 * 1024
MAX_VARIABLES = 50
MAX_ITEMS = 100  # of an array
MAX_ROWS = 21  # if the items are arrays themselves. Nodes 1 to 20 of a graph need the rows 0 to 20
MAX_COLUMNS = 20
MAX_TEXT = 200
MAX_ARGUMENTS = 10


# --- One value ---


def read_value(value, depth=0):
    """A C++ value as something that JSON can store: a text, or {"length": ..., "items": [...]}."""
    if value.type.strip_typedefs().code in (gdb.TYPE_CODE_REF, gdb.TYPE_CODE_RVALUE_REF):
        value = value.referenced_value()
    node_text = NODES.text(value, inside_array=depth > 0)
    if node_text is not None:
        return node_text
    if depth < 2:  # deeper levels of a 3D array are shown as text
        array = read_numbers(value, MAX_ITEMS if depth == 0 else MAX_COLUMNS)
        if array is not None:
            return array
        array = read_array(value)
        if array is not None:
            length, items = array
            items = list(itertools.islice(items, MAX_ITEMS))
            if depth > 0:
                items = items[:MAX_COLUMNS]
            elif items and read_array(items[0]) is not None:
                items = items[:MAX_ROWS]
            return {
                "length": length,  # can be larger than the number of items we send
                "items": [read_value(item, depth + 1) for item in items],
            }
    if is_function_object(value.type.strip_typedefs()):
        return "a function"
    text = value.format_string(max_elements=MAX_ITEMS, repeat_threshold=0)
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "..."


def read_numbers(value, limit):
    """The same as read_value, but fast, for a simple array or vector of numbers or pairs.

    Most arrays do not change from one step to the next. Reading their bytes is fast, making texts of
    them is slow. So if the bytes are the same as at the last step, we use the same texts again.
    """
    kind = value.type.strip_typedefs()
    item = item_type(kind)
    if item is None or not is_plain_data(item) or is_array(item):
        return None
    if kind.code == gdb.TYPE_CODE_ARRAY:
        if item.strip_typedefs().sizeof == 1 and item.strip_typedefs().code != gdb.TYPE_CODE_BOOL:
            return None  # char name[20] is a text
        address, length = int(value.address), kind.sizeof // item.sizeof
    elif item.strip_typedefs().code == gdb.TYPE_CODE_BOOL:
        return None  # vector<bool> stores 8 values in one byte
    else:
        start, end = value["_M_impl"]["_M_start"], value["_M_impl"]["_M_finish"]
        address, length = int(start), int(end) - int(start)
        if length < 0 or length % item.sizeof != 0:
            return None  # garbage, for example because the vector does not exist yet
        length //= item.sizeof
    count = min(length, limit)
    if count == 0:
        return {"length": length, "items": []}
    content = bytes(gdb.selected_inferior().read_memory(address, count * item.sizeof))
    place = address, str(item), count
    if KNOWN_NUMBERS.get(place, (None,))[0] != content:
        items = gdb.Value(address).cast(item.array(count - 1).pointer()).dereference()
        KNOWN_NUMBERS[place] = content, [read_value(items[i], depth=2) for i in range(count)]
    return {"length": length, "items": KNOWN_NUMBERS[place][1]}


KNOWN_NUMBERS = {}  # (address, type, number of items) -> (bytes, texts)


def is_plain_data(kind):
    """A number, or a struct of numbers such as pair<int, int>. Its bytes say everything about it."""
    kind = kind.strip_typedefs()
    if kind.code == gdb.TYPE_CODE_STRUCT:
        fields = [field.type for field in kind.fields() if hasattr(field, "bitpos")]
        return all(is_plain_data(field) for field in fields)
    if kind.code == gdb.TYPE_CODE_ARRAY:
        return is_plain_data(kind.target())
    return kind.code in SIMPLE


def is_array(kind):
    kind = kind.strip_typedefs()
    return kind.code == gdb.TYPE_CODE_ARRAY or (kind.name or "").startswith("std::array<")


def is_function_object(kind):
    """A lambda or a std::function. GDB would show how they look inside, which explains nothing."""
    if kind.code != gdb.TYPE_CODE_STRUCT:
        return False
    if kind.name is None:  # a lambda: its fields are the variables it uses, as "__adj" or "this"
        return all((field.name or "").startswith("__") for field in kind.fields())
    return kind.name.startswith("std::function<")


def read_array(value):
    """(length, items) of an array, vector, deque or std::array. None for everything else."""
    kind = value.type.strip_typedefs()
    if kind.code == gdb.TYPE_CODE_ARRAY:
        item = kind.target().strip_typedefs()
        if item.sizeof == 1 and item.code != gdb.TYPE_CODE_BOOL:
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


NODES = NodeReader(read_array)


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
        if block.function is not None:
            break  # around a lambda comes the function that contains it, with its own variables
        block = block.superblock
    return symbols


def key(symbol):
    return symbol.name, symbol.line  # two loops can both have an i


def read_variables(frame, local_symbols, global_symbols, call):
    variables = []
    names = set()  # an inner variable hides an outer one with the same name

    def add(name, kind, scope, read):
        if name in names or name.startswith("__") or len(variables) == MAX_VARIABLES:
            return  # __ is made by the compiler
        names.add(name)
        try:
            value = read_value(read())
        except Exception:  # broken data can cause any error in a pretty printer
            value = "?"
        variables.append({"name": name, "type": str(kind), "scope": scope, "value": value})

    this = None
    for symbol in local_symbols:
        if symbol.name == "this" and not is_node_pointer(symbol.value(frame)):
            this = symbol.value(frame)
        else:
            add(symbol.name, symbol.type, "local", lambda s=symbol: value_of(s, frame, call))
    # In a function of a class, the code says "adj" and not "this->adj". So do we. On the first line
    # of a constructor, the fields are not filled yet.
    if this is not None and not is_start_of_constructor(frame):
        for field in members(this.type.target()):
            if not field.is_base_class:
                add(field.name, field.type, "local", lambda f=field: this.dereference()[f])
    for symbol in global_symbols:
        add(symbol.name, symbol.type, "global", lambda s=symbol: value_of(s, frame, call))
    return variables


def is_node_pointer(value):
    return (NODES.text(value) or "").startswith("#")


def value_of(symbol, frame, call):
    value = symbol.value(frame)
    if value.type.strip_typedefs().code == gdb.TYPE_CODE_ARRAY:
        call.arrays.add(place_of_array(value))
    elif symbol.is_argument and NODES.text(value) is None:
        value = array_behind(value, call.arrays) or value
    return value


# --- Arrays as arguments: in void f(int a[]), C++ passes only the address of the first item ---


def plain_type(kind):
    return str(kind.unqualified().strip_typedefs())


def place_of_array(value):
    """(type of the items, first address, address after the end)"""
    start = int(value.address)
    return plain_type(value.type.strip_typedefs().target()), start, start + value.type.sizeof


def array_behind(pointer, arrays):
    """The array that an argument points into, from there to its end. None if we do not know it."""
    kind = pointer.type.strip_typedefs()
    if kind.code != gdb.TYPE_CODE_PTR or kind.target().sizeof <= 1:  # char* is a text
        return None
    address, item = int(pointer), kind.target()
    for item_type, start, end in arrays:
        if item_type == plain_type(item) and start <= address < end:
            count = (end - address) // item.sizeof
            return pointer.cast(item.array(count - 1).pointer()).dereference()
    return None


# --- Function calls ---

SIMPLE_TYPES = (
    gdb.TYPE_CODE_INT, gdb.TYPE_CODE_BOOL, gdb.TYPE_CODE_CHAR, gdb.TYPE_CODE_FLT, gdb.TYPE_CODE_ENUM,
)  # fmt: skip


def simple_text(value):
    """The text of a number, a bool or a character. None for everything else."""
    if value.type.strip_typedefs().code in (gdb.TYPE_CODE_REF, gdb.TYPE_CODE_RVALUE_REF):
        value = value.referenced_value()
    if value.type.strip_typedefs().code not in SIMPLE_TYPES:
        return None
    return value.format_string()


def short_text(value):
    """The text of a simple value, or "#3" for a pointer to a node. None for everything else."""
    if value.type.strip_typedefs().code == gdb.TYPE_CODE_REF:
        value = value.referenced_value()
    text = simple_text(value)
    if text is None and plain_type(value.type).endswith("*"):
        text = NODES.text(value)
    return text if text is None or len(text) <= 20 else None


def describe_arguments(frame):
    """fib(4), insert(#1, 5) or merge_sort(a, 0, 3): the value of a simple argument, the name of any other."""
    block = frame.block()
    while block.function is None:
        block = block.superblock
    texts = []
    for symbol in block:
        if symbol.is_argument and symbol.name != "this" and not symbol.name.startswith("__"):
            try:
                texts.append(short_text(symbol.value(frame)) or symbol.name)
            except gdb.error:
                texts.append(symbol.name)
    return texts[:MAX_ARGUMENTS]


def function_name(frame):
    """The name as in the code: "fib" and not "fib(int)"."""
    name = re.sub(r"\[abi:\w+\]", "", frame.name() or "?")
    if not name.startswith("operator()"):
        return re.match(r"(?:.*operator\(\))|[^(]*", name)[0][:MAX_TEXT]
    # A lambda has no name. Take the one from "auto dfs = [&](int node) {".
    named = re.search(r"(\w+)\s*=\s*\[", source_line(first_line_of_function(frame)))
    return named[1][:MAX_TEXT] if named else "lambda"


def source_line(number):
    with open(SOURCE, encoding="utf-8", errors="replace") as file:
        return next(itertools.islice(file, number - 1, None), "")


def first_line_of_function(frame):
    return gdb.find_pc_line(int(frame.function().value().address)).line


def is_constructor(frame):
    """Also true for a destructor."""
    return frame.function() is not None and bool(
        re.search(r"\b(\w+)(<.*>)?::~?\1$", function_name(frame))
    )


def is_start_of_constructor(frame):
    return is_constructor(frame) and frame.find_sal().line == first_line_of_function(frame)


def is_small_constructor(frame):
    """A constructor or destructor on one line, or one that the compiler wrote.

    Nobody wants to step into "Node(int k) : key(k) {}", and it would fill the call tree.
    """
    if not is_constructor(frame):
        return False
    block = frame.block()
    while block.function is None:
        block = block.superblock
    first_line = first_line_of_function(frame)
    is_one_line = gdb.find_pc_line(block.end - 1).line == first_line
    # The compiler's own constructor belongs to the line "struct Node {".
    return is_one_line or re.search(r"\b(struct|class)\b", source_line(first_line)) is not None


class Call:
    """One call of a function that has not ended yet."""

    def __init__(self, number, frame, arrays):
        self.number = number  # its position in the list of all calls
        self.frame = frame
        self.arrays = arrays  # places of the arrays that this call and its callers know
        self.already_there = set()  # its variables at its last step
        self.pointers = {}  # the nodes that its variables pointed to at its last step
        self.pointers_of_callers = {}


class EndOfCall(gdb.FinishBreakpoint):
    """GDB calls `stop` when the function returns to its caller, and knows what it returned."""

    def __init__(self, call, recorder):
        super().__init__(call.frame, internal=True)
        self.silent = True
        self.call = call
        self.recorder = recorder

    def stop(self):
        self.recorder.call_ended(self)
        # Stop only if the caller continues with a new line, as after "dfs(child);". GDB would step
        # over that line. In the middle of a line, as in "f(1) + f(2)", there is nothing to show.
        caller = gdb.selected_frame()
        return is_our_code(caller) and is_at_start_of_line(caller)


class StartOfLambda(gdb.Breakpoint):
    """Stops in a lambda that was called through std::function.

    std::function is part of the standard library, which we step over. Without this, a recursion
    with "function<void(int)> dfs = ..." would be invisible. A lambda that is called by sort is not
    interesting, so we look at which part of the library called it.
    """

    def stop(self):
        library = None
        frame = gdb.selected_frame().older()
        while frame is not None and not is_our_code(frame):
            library, frame = frame, frame.older()
        return library is not None and (library.name() or "").startswith("std::function<")


def watch_lambdas():
    with open(SOURCE, encoding="utf-8", errors="replace") as file:
        if "function<" not in file.read():
            return
    starts = set()
    for entry in gdb.selected_frame().find_sal().symtab.linetable():
        block = gdb.block_for_pc(entry.pc)
        while block is not None and block.function is None:
            block = block.superblock
        if block is not None and block.function.name.startswith("operator()"):
            starts.add(block.start)
    for start in starts:
        after_first_line = gdb.find_pc_line(start).last + 1  # before that, there are no arguments
        StartOfLambda(f"*{after_first_line}", internal=True).silent = True


# --- The run ---


def is_our_code(frame):
    symtab = frame.find_sal().symtab
    return symtab is not None and os.path.basename(symtab.filename) == SOURCE


def is_at_start_of_line(frame):
    return frame.find_sal().pc == frame.pc()


class Recorder:
    def __init__(self, trace_path, output_path):
        self.trace = open(trace_path, "w", encoding="utf-8")
        self.output_path = output_path
        self.stopped_by = None  # name of the signal that stopped the program
        self.exit_code = None
        self.exited = False
        self.open_calls = []  # main first, the running call last
        self.number_of_calls = 0
        self.used_breakpoints = []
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

    def running_call(self, frame):
        """The call that belongs to this frame. If it is new, it is written down first."""
        for position in reversed(range(len(self.open_calls))):
            if self.open_calls[position].frame == frame:
                # An exception can end several calls at once, without EndOfCall.
                del self.open_calls[position + 1 :]
                return self.open_calls[position]

        caller = self.open_calls[-1] if self.open_calls else None
        call = Call(self.number_of_calls, frame, set(caller.arrays) if caller else set())
        self.number_of_calls += 1
        if caller:  # so that the page can show the whole tree while a function works on a part of it
            call.pointers_of_callers = caller.pointers_of_callers | caller.pointers
        self.write(
            {
                "function": function_name(frame),
                "arguments": describe_arguments(frame),
                "caller": caller.number if caller else None,
            }
        )
        if caller:  # the end of main is the end of the recording
            EndOfCall(call, self)
        self.open_calls.append(call)
        return call

    def call_ended(self, breakpoint):
        self.used_breakpoints.append(breakpoint)
        call = breakpoint.call
        if call not in self.open_calls:
            return
        del self.open_calls[self.open_calls.index(call) :]
        value = breakpoint.return_value  # None for void
        text = short_text(value) if value is not None else None
        if text is not None:
            self.write({"ended": call.number, "result": text})

    def record(self):
        """Step through the program. Returns why the recording ended."""
        global_symbols = None
        steps = 0
        while not self.exited and self.stopped_by is None:
            for used in self.used_breakpoints:
                if used.is_valid():
                    used.delete()
            self.used_breakpoints.clear()

            frame = gdb.selected_frame()
            if not is_our_code(frame):
                gdb.execute("finish", to_string=True)  # run until it returns
                continue
            if is_small_constructor(frame):
                gdb.execute("finish", to_string=True)
                if self.exited or self.stopped_by is not None:
                    continue
                frame = gdb.selected_frame()
                if is_our_code(frame) and not is_at_start_of_line(frame):
                    gdb.execute("step", to_string=True)  # the rest of the line with "new Node(5)"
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
            line = frame.find_sal().line
            call = self.running_call(frame)
            local_symbols = visible_symbols(frame, line, call.already_there)
            NODES.found = {}
            variables = read_variables(frame, local_symbols, global_symbols, call)
            call.pointers = NODES.found
            self.write(
                {
                    "line": line,  # the line that runs next
                    "call": call.number,
                    "variables": variables,
                    "nodes": NODES.read_nodes(call.pointers | call.pointers_of_callers),
                    "output_bytes": output_bytes,  # printed until now
                }
            )
            steps += 1
            call.already_there = {key(symbol) for symbol in local_symbols}
            gdb.execute("step", to_string=True)

        if self.stopped_by is not None:
            return "crashed"
        # Without an exit code, the program was killed from outside: it used too much memory.
        return "finished" if self.exit_code is not None else "memory_limit"


def main():
    trace_path, output_path = os.environ["TRACE_FILE"], os.environ["OUTPUT_FILE"]
    recorder = Recorder(trace_path, output_path)
    gdb.execute("set pagination off")
    gdb.execute("set confirm off")
    gdb.execute("set max-value-size 1000000")  # for a global char s[200005]
    gdb.execute("set print null-stop on")  # char name[20] = "bob" is shown as "bob"
    # GDB would ask Linux for fixed memory addresses. Docker forbids it, and we do not need it.
    gdb.execute("set disable-randomization off")
    # Step over the code of the standard library. "*" does not include "/", so one rule per level.
    for level in range(1, 8):
        gdb.execute("skip -gfi /usr/include" + "/*" * level, to_string=True)

    gdb.execute("tbreak -qualified main", to_string=True)
    # 2>&1: cerr and messages such as "Assertion failed" are shown as output too.
    gdb.execute(f"run < {os.environ['INPUT_FILE']} > {output_path} 2>&1", to_string=True)
    # After "throw", stop at the "catch". Without this, GDB would lose the program there.
    gdb.execute("catch catch", to_string=True)
    try:
        watch_lambdas()
        reason = recorder.record()
    except gdb.error as error:
        recorder.write({"end": "tracer_error", "detail": str(error)})
        return
    recorder.write({"end": reason, "signal": recorder.stopped_by, "exit_code": recorder.exit_code})


main()
