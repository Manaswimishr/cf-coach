"""Records a C++ file and prints the steps. Only for trying the visualizer without the website.

python visualizer/try_it.py visualizer/examples/sorting.cpp --input "5  3 1 4 1 5"
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.services.sandbox import SandboxError, TooLarge, run_code  # noqa: E402


def as_text(value: str | dict) -> str:
    if isinstance(value, str):
        return value
    items = [as_text(item) for item in value["items"]]
    if value["length"] > len(items):
        items.append(f"... {value['length']} in total")
    return "[" + ", ".join(items) + "]"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="a C++ file")
    parser.add_argument("--input", default="", help="what the program reads with cin")
    parser.add_argument("--steps", type=int, default=30, help="how many steps to print")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # for old Windows terminals

    code = args.file.read_text(encoding="utf-8")
    try:
        result = run_code(code, args.input).model_dump()
    except (SandboxError, TooLarge) as error:
        raise SystemExit(str(error)) from error

    source = code.splitlines()
    before: dict[tuple[int, str], str] = {}
    seen_calls: set[int] = set()
    for number, step in enumerate(result["steps"][: args.steps], start=1):
        print(f"{number:4}  line {step['line']:<4}{source[step['line'] - 1].strip()}")
        call = result["calls"][step["call"]]
        if step["call"] not in seen_calls:
            seen_calls.add(step["call"])
            print(f"{'':6}--> {call['function']}({', '.join(call['arguments'])})")
        now = {(step["call"], v["name"]): as_text(v["value"]) for v in step["variables"]}
        for (_, name), text in ((k, t) for k, t in now.items() if before.get(k) != t):
            print(f"{'':12}{name} = {text}")
        before = now
    print(f"\n{result['status']}: {result['message']}")
    print(f"{len(result['steps'])} steps recorded, {min(args.steps, len(result['steps']))} shown.")
    if result["output"]:
        print(f"\nOutput of the program:\n{result['output']}")


if __name__ == "__main__":
    main()
