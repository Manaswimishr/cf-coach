import type { Call, Recording, Step } from "./api";

/** Pure functions about the function calls of a recording. A call is known by its number. */

/** "fib(4)" */
export function callLabel(call: Call): string {
  return `${call.function}(${call.arguments.join(", ")})`;
}

/** The calls that have not ended at this step: the running one first, main last. */
export function openCalls(recording: Recording, index: number): number[] {
  const open: number[] = [];
  let call: number | null = recording.steps[index].call;
  while (call !== null) {
    open.push(call);
    call = recording.calls[call].caller;
  }
  return open;
}

/** The last step up to `index` at which this call was running, or -1. */
export function lastStepOf(steps: Step[], call: number, index: number): number {
  return steps.findLastIndex((step, i) => i <= index && step.call === call);
}

// --- The tree of all calls ---

export const MAX_DRAWN_CALLS = 60;

export type TreeNode = { call: number; column: number; level: number };

/**
 * A place for every call: the caller is one level higher, in the middle of its first and last call.
 * It is computed once for the whole run, so that nothing moves during the replay.
 */
export function placeCalls(calls: Call[]): TreeNode[] {
  const children: number[][] = calls.map(() => []);
  calls.forEach((call, number) => {
    if (call.caller !== null) children[call.caller].push(number);
  });

  const nodes: TreeNode[] = [];
  let freeColumn = 0;
  function place(call: number, level: number): number {
    const columns = children[call].map((child) => place(child, level + 1));
    // A call without inner calls gets the next free column.
    const column = columns.length === 0 ? freeColumn++ : (columns[0] + columns[columns.length - 1]) / 2;
    nodes[call] = { call, column, level };
    return column;
  }
  if (calls.length > 0) place(0, 0);
  return nodes;
}
