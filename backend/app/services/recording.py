"""What a recording of a C++ program looks like.

It is made in a container in which foreign code ran, and that code can write anything it likes.
So nothing is used before it has been compared with these classes: a wrong name, a wrong type or
too many items, and the whole recording is refused.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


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


class Step(Checked):
    line: Annotated[int, Field(ge=1)]  # runs next
    function: str | None
    variables: Annotated[list[Variable], Field(max_length=50)]
    output_length: Count  # characters printed until now


Status = Literal[
    "finished", "compile_error", "crashed", "step_limit", "time_limit", "trace_limit",
    "output_limit", "memory_limit", "tracer_error",
]  # fmt: skip


class Recording(Checked):
    status: Status
    message: str  # for the user. After a compile_error, what the compiler said
    steps: Annotated[list[Step], Field(max_length=1000)]
    output: Annotated[str, Field(max_length=64 * 1024)]
