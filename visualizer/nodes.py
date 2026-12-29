"""Finds the nodes of linked lists and trees, by following pointers through the memory.

A node is a struct from the user's code that can lead back to its own type, such as
struct Node { int value; Node *next; }. Every node gets a number when it is first seen, and in all
texts "#3" means a pointer to node 3.
"""

import gdb

MAX_NODES = 50  # at one step
MAX_FIELDS = 40
MAX_FIELD_TEXT = 60
SMART_POINTERS = ("std::unique_ptr<", "std::shared_ptr<")
SIMPLE = (
    gdb.TYPE_CODE_INT, gdb.TYPE_CODE_BOOL, gdb.TYPE_CODE_CHAR, gdb.TYPE_CODE_FLT, gdb.TYPE_CODE_ENUM,
)  # fmt: skip


# --- Questions about types ---


def plain(kind):
    return kind.strip_typedefs().unqualified()


def is_own_struct(kind):
    """A struct or class that the user wrote."""
    name = kind.name or ""
    foreign = name.startswith(("std::", "__", "_IO_")) or "lambda" in name
    return kind.code == gdb.TYPE_CODE_STRUCT and name != "" and not foreign


def pointed_struct(kind):
    """The user's struct that a pointer or smart pointer points to, or None."""
    kind = plain(kind)
    if (kind.name or "").startswith(SMART_POINTERS):
        target = plain(kind.template_argument(0))
    elif kind.code == gdb.TYPE_CODE_PTR:
        target = plain(kind.target())
    else:
        return None
    return target if is_own_struct(target) else None


def item_type(kind):
    """The type of the items of an array or a vector, or None."""
    kind = plain(kind)
    if kind.code == gdb.TYPE_CODE_ARRAY:
        return kind.target()
    if (kind.name or "").startswith("std::vector<"):
        return kind.template_argument(0)
    return None


def members(kind):
    """The fields of a struct, without static ones, which are not stored in the struct."""
    return [field for field in kind.fields() if hasattr(field, "bitpos")]


class NodeReader:
    def __init__(self, read_array):
        self.read_array = read_array
        self.numbers = {}  # address -> number of the node
        self.found = {}  # address -> type, for all pointers since this was last emptied
        self.node_types = {}  # name of a type -> is it a node?
        self.flat_types = {}  # name of a type -> is everything inside of the struct itself?
        self.known = {}  # address -> (bytes, fields, links), to read only what has changed
        self.written = {}  # number -> fields, as they were last recorded

    # --- Which structs are nodes? ---

    def targets(self, kind):
        """All structs that a struct points to directly."""
        for field in members(kind):
            if field.is_base_class:
                yield from self.targets(plain(field.type))
                continue
            target = pointed_struct(item_type(field.type) or field.type)
            if target is not None:
                yield target

    def is_node(self, kind):
        """Can we get from this struct to another one of the same type?"""
        if kind.name not in self.node_types:
            seen, to_do = set(), list(self.targets(kind))
            while to_do:
                target = to_do.pop()
                if target.name not in seen:
                    seen.add(target.name)
                    to_do.extend(self.targets(target))
            self.node_types[kind.name] = kind.name in seen
        return self.node_types[kind.name]

    def is_flat(self, kind):
        """If the bytes of a flat struct are the same, all of its fields are the same."""
        kind = plain(kind)
        if kind.code in SIMPLE:
            return True
        if kind.code == gdb.TYPE_CODE_PTR:
            target = pointed_struct(kind)
            return target is not None and self.is_node(target)
        if kind.code == gdb.TYPE_CODE_ARRAY:
            return self.is_flat(kind.target())
        if not is_own_struct(kind):
            return False
        if kind.name not in self.flat_types:
            self.flat_types[kind.name] = all(self.is_flat(field.type) for field in members(kind))
        return self.flat_types[kind.name]

    # --- Texts ---

    def text(self, value, inside_array=False):
        """"#3", "nullptr", or the content of a struct that has pointers to nodes. Otherwise None."""
        target = pointed_struct(value.type)
        if target is not None:
            return self.pointer_text(value, target)
        kind = plain(value.type)
        if inside_array or not is_own_struct(kind) or not any(map(self.is_node, self.targets(kind))):
            return None
        if self.is_node(kind) and value.address is not None:
            return self.link(int(value.address), kind)  # Node dummy; is a node without a pointer
        return self.struct_text(value)

    def pointer_text(self, value, target):
        if plain(value.type).code != gdb.TYPE_CODE_PTR:  # a smart pointer. GDB knows its inside
            inner = next(iter(gdb.default_visualizer(value).children()), None)
            if inner is None:
                return "nullptr"
            value = inner[1]
        if int(value) == 0:
            return "nullptr"
        if self.is_node(target):
            return self.link(int(value), target)
        try:
            return f"→ {self.struct_text(value.dereference())}"
        except gdb.error:
            return None  # the address is shown

    def link(self, address, kind):
        self.found[address] = kind
        return f"#{self.numbers.setdefault(address, len(self.numbers) + 1)}"

    def struct_text(self, value):
        return "{" + ", ".join(f"{name} = {text}" for name, text in self.fields(value)) + "}"

    def fields(self, value):
        """(name, text) of everything in a struct."""
        for field in members(plain(value.type)):
            if field.is_base_class:
                yield from self.fields(value[field])
            elif field.name and not field.name.startswith("_vptr"):
                content = value[field]
                items = item_type(field.type)
                if items is not None and pointed_struct(items) is not None:
                    yield from self.pointers_in_array(field.name, content)
                else:
                    text = self.text(content) or content.format_string(max_elements=20)
                    yield field.name, text[:MAX_FIELD_TEXT]

    def pointers_in_array(self, name, array):
        length, items = self.read_array(array)
        for position, item in zip(range(MAX_FIELDS), items):
            text = self.text(item)
            if text != "nullptr":  # a trie has 26 pointers in each node, and most are empty
                index = f"'{chr(ord('a') + position)}'" if length == 26 else position
                yield f"{name}[{index}]", text or "?"

    # --- The nodes of one step ---

    def read_nodes(self, start):
        """Follow all pointers from `start` (address -> type). Returns the new and changed nodes."""
        nodes = []
        seen = set()
        to_do = list(start.items())
        while to_do and len(seen) < MAX_NODES:
            address, kind = to_do.pop(0)
            if address in seen:
                continue
            seen.add(address)
            fields, links = self.read_node(address, kind)
            to_do.extend(links.items())
            number = self.numbers[address]
            if self.written.get(number) != fields:
                self.written[number] = fields
                nodes.append({"number": number, "type": kind.name, "fields": fields})
        return nodes

    def read_node(self, address, kind):
        """(fields, links). A wrong pointer, for example one that was never set, has no fields."""
        found_before, self.found = self.found, {}
        try:
            content = None
            if self.is_flat(kind):
                content = bytes(gdb.selected_inferior().read_memory(address, kind.sizeof))
                if address in self.known and self.known[address][0] == content:
                    return self.known[address][1:]
            value = gdb.Value(address).cast(kind.pointer()).dereference()
            fields = [{"name": name, "value": text} for name, text in self.fields(value)][:MAX_FIELDS]
            self.known[address] = content, fields, self.found
            return fields, self.found
        except Exception:  # broken data can cause any error
            return [], {}
        finally:
            self.found = found_before
