"""What a recording of a C++ program looks like.

It is made in a container in which foreign code ran, and that code can write anything it likes.
So nothing is used before it has been compared with these classes: a wrong name, a wrong type or
too many items, and the whole recording is refused.
"""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Checked(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)  # strict: "5" is not a number


Count = Annotated[int, Field(ge=0)]


class Row(Checked):
    """An array inside of an array."""

    length: Count
    items: Annotated[list[str], Field(max_length=20)]


class Array(Checked):
    length: Count  # can be larger than the number of items
    items: Annotated[list[str | Row], Field(max_length=100)]


class Variable(Checked):
    name: str
    type: str
    scope: Literal["local", "global"]
    value: str | Array


class NodeField(Checked):
    name: str
    value: str  # "#3" is a pointer to node 3


class Node(Checked):
    """A node of a linked list or a tree."""

    number: Count
    type: str
    fields: Annotated[list[NodeField], Field(max_length=40)]  # empty if it could not be read


class Call(Checked):
    """One call of a function. Its number is its position in Recording.calls."""

    function: str
    arguments: Annotated[list[str], Field(max_length=10)]  # "4", or a name like "a" for an array
    caller: Count | None  # the number of the call that made this one. None for main
    result: str | None  # None if it returned nothing, or nothing that we can show


class Step(Checked):
    line: Annotated[int, Field(ge=1)]  # runs next
    call: Count  # the number of the running call
    variables: Annotated[list[Variable], Field(max_length=50)]
    nodes: Annotated[list[Node], Field(max_length=50)]  # only new and changed ones
    output_length: Count  # characters printed until now


Status = Literal[
    "finished", "compile_error", "crashed", "step_limit", "time_limit", "trace_limit",
    "output_limit", "memory_limit", "tracer_error",
]  # fmt: skip


class Recording(Checked):
    status: Status
    message: str  # for the user. After a compile_error, what the compiler said
    calls: Annotated[list[Call], Field(max_length=1000)]
    steps: Annotated[list[Step], Field(max_length=1000)]
    output: Annotated[str, Field(max_length=64 * 1024)]

    @model_validator(mode="after")
    def numbers_belong_to_calls(self) -> Self:
        # A caller always comes first. Otherwise the page could go around in circles.
        for number, call in enumerate(self.calls):
            if (call.caller is None) != (number == 0) or (call.caller or 0) > max(number - 1, 0):
                raise ValueError("wrong caller")
        if any(step.call >= len(self.calls) for step in self.steps):
            raise ValueError("a step of an unknown call")
        return self
