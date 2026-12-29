import type { ArrayValue, Recording, Step, Value, Variable } from "./api";

/** Pure functions that turn a recording into what the page shows at one step. */

/** `before` is missing if the variable is new. */
export type ShownVariable = Variable & { changed: boolean; before?: Value };

/**
 * The variables of a step. `changed` compares them with the last earlier step of the same function,
 * because a function that was called in between has other variables.
 */
export function variablesAt(steps: Step[], index: number): ShownVariable[] {
  const step = steps[index];
  const before = steps.findLast((earlier, i) => i < index && earlier.function === step.function);
  const old = new Map(before?.variables.map((v) => [v.name, v.value]));
  return step.variables.map((variable) => ({
    ...variable,
    before: old.get(variable.name),
    changed:
      before !== undefined &&
      JSON.stringify(old.get(variable.name)) !== JSON.stringify(variable.value),
  }));
}

/** What the program had printed before the line of this step. At the last step: everything. */
export function outputAt(recording: Recording, index: number): string {
  if (index === recording.steps.length - 1) return recording.output;
  // Array.from splits into characters like Python does. slice alone would cut some emojis in half.
  return Array.from(recording.output).slice(0, recording.steps[index].output_length).join("");
}

export function valueText(value: Value): string {
  if (typeof value === "string") return value;
  return `[${value.items.map(valueText).join(", ")}${missingItems(value)}]`;
}

function missingItems(array: ArrayValue): string {
  return array.length > array.items.length ? `, … ${array.length} in total` : "";
}

// Parts that C++ fills in by itself. Nobody writes them.
const DEFAULTS = ["allocator", "less", "hash", "equal_to", "char_traits"];

/** "std::vector<int, std::allocator<int> >" becomes "vector<int>". */
export function shortType(type: string): string {
  let short = type.replaceAll("std::__cxx11::", "").replaceAll("std::", "").replaceAll(" >", ">");
  for (const name of DEFAULTS) {
    let start = short.indexOf(`, ${name}<`);
    while (start !== -1) {
      short = short.slice(0, start) + short.slice(closingBracket(short, start) + 1);
      start = short.indexOf(`, ${name}<`);
    }
  }
  return short
    .replaceAll("basic_string<char>", "string")
    .replace(/\b(stack|queue)<(.+), deque<\2>>/g, "$1<$2>") // the default container
    .replace(/\bpriority_queue<(.+), vector<\1>>/g, "priority_queue<$1>");
}

/** The position of the > that belongs to the first < after `start`. */
function closingBracket(text: string, start: number): number {
  let open = 0;
  for (let i = start; i < text.length; i++) {
    if (text[i] === "<") open++;
    if (text[i] === ">" && --open === 0) return i;
  }
  return text.length;
}

export type CompilerError = { line: number; column: number; message: string };

/** Finds lines like "main.cpp:5:3: error: ..." in the messages of the compiler. */
export function compilerErrors(text: string): CompilerError[] {
  const pattern = /^main\.cpp:(\d+):(\d+): (?:fatal )?error: (.*)$/gm;
  return [...text.matchAll(pattern)].map((match) => ({
    line: Number(match[1]),
    column: Number(match[2]),
    message: match[3],
  }));
}
