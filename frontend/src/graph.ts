import type { Recording, Step, Value, Variable } from "./api";
import { lastStepOf, openCalls } from "./calls.ts"; // the ending is needed by "npm test"
import { findIndexUses, type IndexUse, loopOf } from "./shapes.ts";
import { placeTree } from "./trees.ts";

/** Pure functions that find adjacency lists, such as vector<int> adj[200005], and draw them as graphs. */

export const MAX_GRAPH_NODES = 20;
const MAX_NODE_ARRAYS = 4;

/** `values`: on which side of node u dist[u] is written. */
export type Place = { x: number; y: number; values: "left" | "right" | "above" | "below" };

/** What stays the same during the whole replay. */
export type GraphPlan = {
  name: string; // of the adjacency list
  looksLikeGraph: boolean; // from its name. Otherwise it is first shown as a grid
  nodes: number[];
  places: Map<number, Place>;
  width: number;
  height: number;
  hasHiddenNodes: boolean;
  lookups: string[]; // u in adj[u]
  neighbors: string[]; // v in "for (int v : adj[u])"
  nodeNames: string[]; // these and all others that are the number of a node
  code: string;
  marker: string | null; // the array that colors the nodes, for example visited
  nodeArrays: string[]; // arrays whose values are written at the nodes, for example dist
};

type Target = { to: number; weight: string };

// --- Reading an adjacency list ---

/** The neighbors of every node, or null if this variable is not an adjacency list. */
export function neighborsIn({ value, type }: Variable): Target[][] | null {
  if (typeof value === "string") return null;
  // int a[5][5] and a list of edges, vector<array<int, 3>>, have rows of a fixed length.
  if (/\]\s*\[|<\s*(std::)?array</.test(type)) return null;
  const rows: Target[][] = [];
  for (const row of value.items) {
    if (typeof row === "string") return null;
    const targets = row.items.map(targetIn);
    if (!targets.every((target) => target !== null && target.to < value.length)) return null;
    rows.push(targets as Target[]);
  }
  return rows;
}

/** "3", or the first two numbers of "{first = 3, second = 7}" or "{to = 3, w = 7}". */
function targetIn(item: Value): Target | null {
  if (typeof item !== "string") return null;
  if (/^\d+$/.test(item)) return { to: Number(item), weight: "" };
  const numbers = [...item.matchAll(/(?:= |\{|, )(-?\d+(?:\.\d+)?)(?=[,}])/g)].map((match) => match[1]);
  if (!/^\d+$/.test(numbers[0] ?? "")) return null;
  return { to: Number(numbers[0]), weight: numbers[1] === undefined ? "" : String(Number(numbers[1])) };
}

const find = (step: Step | undefined, name: string) => step?.variables.find((v) => v.name === name);

/** Lists of numbers can also be a table. The name usually tells which one is meant. */
const looksLikeGraph = (name: string) =>
  /adj|graph|neigh|child/i.test(name) || /^(r?g|gr|gt|e|to|tree|nbrs?)\d*$/i.test(name);

// --- The plan for the whole run ---

export function planGraphs(recording: Recording, code: string): GraphPlan[] {
  const names = new Set(recording.steps.flatMap((step) => step.variables.map((v) => v.name)));
  return [...names].flatMap((name) => planGraph(recording, code, name) ?? []);
}

function planGraph({ steps }: Recording, code: string, name: string): GraphPlan | null {
  const edges = new Map<number, Set<number>>(); // of the whole run, in both directions
  const nodes = new Set<number>();
  let recorded = 0; // number of rows that we got
  let hasHiddenNodes = false;
  for (const step of steps) {
    const variable = find(step, name);
    if (variable === undefined || typeof variable.value === "string") continue;
    const rows = neighborsIn(variable);
    if (rows === null) return null;
    const { length } = variable.value;
    recorded = Math.max(recorded, rows.length);
    rows.forEach((targets, from) => {
      for (const { to } of targets) {
        if (to >= rows.length) {
          hasHiddenNodes = true;
          continue;
        }
        edges.set(from, (edges.get(from) ?? new Set()).add(to));
        edges.set(to, (edges.get(to) ?? new Set()).add(from));
      }
    });
    // vector<vector<int>> adj(n) has as many rows as nodes. adj[200005] is only large enough.
    if (!/\[\d+\]/.test(variable.type) && length <= MAX_GRAPH_NODES + 1) {
      for (let node = 0; node < length; node++) nodes.add(node);
    }
  }
  if (edges.size === 0) return null;

  const uses = findIndexUses(code);
  const allLookups = uses.filter((use) => use.array === name && use.dimension === 0);
  const ownNames = (text: string) =>
    namesIn(findIndexUses(text).filter((use) => use.array === name && use.dimension === 0));
  const linesThatLook = code.split("\n").map((line) => (FILLS_A_LIST.test(line) ? "" : line));
  const lookups = ownNames(linesThatLook.join("\n"));
  const visited = visitedNodes(steps, linesThatLook.map(ownNames)).filter(
    (node) => node < recorded,
  );
  for (const node of [...edges.keys(), ...visited]) nodes.add(node);
  if (!edges.has(0)) nodes.delete(0); // most graphs of this kind count from 1
  const sorted = [...nodes].sort((a, b) => a - b);
  const shown = sorted.slice(0, MAX_GRAPH_NODES);

  const neighbors = neighborNames(code, name);
  const arrays = arraysOfNodes(steps, uses, new Set([...namesIn(allLookups), ...neighbors]));
  const marker = arrays.find((v) => /^(std::vector<)?bool\b/.test(v.type) || isMarkerName(v.name));
  const nodeArrays = arrays.filter((v) => v !== marker).map((v) => v.name).slice(0, MAX_NODE_ARRAYS);
  return {
    name,
    looksLikeGraph: looksLikeGraph(name),
    nodes: shown,
    ...placeNodes(shown, edges, visited, nodeArrays),
    hasHiddenNodes: hasHiddenNodes || sorted.length > shown.length,
    lookups,
    neighbors,
    nodeNames: [
      ...new Set([
        ...namesIn(allLookups),
        ...neighbors,
        ...namesIn(uses.filter((use) => arrays.some((array) => array.name === use.array))),
      ]),
    ],
    code,
    marker: marker?.name ?? null,
    nodeArrays,
  };
}

const isMarkerName = (name: string) => /vis|seen|used|done|mark/i.test(name);

const namesIn = (uses: IndexUse[]) => [...new Set(uses.map((use) => use.index))];

/**
 * "adj[u].push_back(v)", also with "#define pb push_back": every function that does not only read.
 * And before "cin >> u >> v" has run, u is garbage.
 */
const FILLS_A_LIST = />>|\]\s*\.\s*(?!(?:size|empty|r?begin|r?end|front|back|at)\b)\w+\s*\(/;

/** The nodes whose list the program looks at, in this order. `lookupsOfLine`: u for a line with adj[u]. */
function visitedNodes(steps: Step[], lookupsOfLine: string[][]): number[] {
  return steps.flatMap((step) =>
    (lookupsOfLine[step.line - 1] ?? []).flatMap((index) => numberIn(step, index) ?? []),
  );
}

function numberIn(step: Step, name: string): number | null {
  const value = find(step, name)?.value;
  return typeof value === "string" && /^\d+$/.test(value) ? Number(value) : null;
}

/** v in "for (int v : adj[u])", "for (auto [v, w] : adj[u])" and "int v = adj[u][i]". */
function neighborNames(code: string, name: string): string[] {
  const loop = new RegExp(String.raw`for\s*\([^;:()]*?\b(\w+)(?:\s*,[^\]:]*)?\]?\s*:\s*${name}\s*\[`, "g");
  const access = new RegExp(String.raw`\b(\w+)\s*=\s*${name}\s*\[[^\]]*\]\s*\[`, "g");
  return [...code.matchAll(loop), ...code.matchAll(access)].map((match) => match[1]);
}

/** Arrays with the same index as the graph: dist[u], visited[v]. */
function arraysOfNodes(steps: Step[], uses: IndexUse[], indexes: Set<string>): Variable[] {
  const names = new Set(uses.filter((use) => indexes.has(use.index)).map((use) => use.array));
  return [...names].flatMap((name) => {
    const variable = steps.map((step) => find(step, name)).find((v) => v !== undefined);
    if (variable === undefined || typeof variable.value === "string") return [];
    const { items } = variable.value;
    return items.length > 0 && items.every((item) => typeof item === "string" && !/^["{]/.test(item))
      ? [variable]
      : [];
  });
}

// --- Places. They are computed once from all edges of the run, so that nothing moves ---

export const NODE_RADIUS = 17;
export const LINE_HEIGHT = 13; // of the values
const LETTER = 6.7; // width of a letter
const LEVEL = 72; // from one level of a tree to the next
const MAX_WIDTH = 460;

function placeNodes(
  nodes: number[],
  edges: Map<number, Set<number>>,
  visited: number[],
  nodeArrays: string[],
) {
  // Beside each node is space for "dist: 12345".
  const space = nodeArrays.length === 0 ? 0 : Math.max(...nodeArrays.map((n) => n.length + 6)) * LETTER;
  const places = new Map<number, Place>();
  let left = 0;
  let top = 0;
  let rowHeight = 0;
  let width = 0;

  // The first node that the program visits is the root of its part.
  for (const start of [...visited, ...nodes]) {
    if (places.has(start) || !nodes.includes(start)) continue;
    const part = placePart(start, nodes, edges, space, nodeArrays.length);
    if (left > 0 && left + part.width > MAX_WIDTH) {
      left = 0; // the next row
      top += rowHeight;
      rowHeight = 0;
    }
    for (const [node, place] of part.places) {
      places.set(node, { ...place, x: left + place.x, y: top + place.y });
    }
    left += part.width;
    width = Math.max(width, left);
    rowHeight = Math.max(rowHeight, Math.max(...[...part.places.values()].map(({ y }) => y)) + 32 + part.below);
  }
  return { places, width, height: top + rowHeight };
}

/** All nodes that are connected with `start`: as a tree if there is no circle, else on a circle. */
function placePart(
  start: number,
  nodes: number[],
  edges: Map<number, Set<number>>,
  space: number,
  arrays: number,
) {
  const neighborsOf = (node: number) =>
    [...(edges.get(node) ?? [])]
      .filter((other) => other !== node && nodes.includes(other))
      .sort((a, b) => a - b);

  // Depth-first search. In a tree, there is only one way to every node.
  const found = [start];
  const children = new Map<number, number[]>();
  let ends = 0; // every edge has two
  function visit(node: number) {
    for (const next of neighborsOf(node)) {
      ends++;
      if (found.includes(next)) continue;
      found.push(next);
      children.set(node, [...(children.get(node) ?? []), next]);
      visit(next);
    }
  }
  visit(start);

  const side = NODE_RADIUS + 12;
  const top = NODE_RADIUS + 24; // with the name of a variable above
  const places = new Map<number, Place>();
  if (ends / 2 === found.length - 1) {
    const column = 2 * side + space;
    const tree = placeTree(start, (node) => children.get(node) ?? []);
    for (const [node, at] of tree) {
      places.set(node, { x: at.column * column + side, y: at.level * LEVEL + top, values: "right" });
    }
    return { places, width: (Math.max(...[...tree.values()].map((at) => at.column)) + 1) * column, below: 0 };
  }
  // The first node is at the top. All lines are inside the circle, so the values are outside.
  const radiusFor = (distance: number) => distance / 2 / Math.sin(Math.PI / found.length);
  const radius = Math.max(50, radiusFor(60), Math.min(radiusFor(130), 105));
  const isLarge = found.length > 8; // then there is no space to the side at the top and at the bottom
  const above = isLarge ? arrays * LINE_HEIGHT : 0;
  found.forEach((node, i) => {
    const angle = (2 * Math.PI * i) / found.length;
    const isTopOrBottom = isLarge && Math.abs(Math.sin(angle)) < 0.5;
    places.set(node, {
      x: space + side + radius * (1 + Math.sin(angle)),
      y: above + top + radius * (1 - Math.cos(angle)),
      values: isTopOrBottom
        ? Math.cos(angle) > 0 ? "above" : "below"
        : angle > Math.PI ? "left" : "right",
    });
  });
  return { places, width: 2 * (space + side + radius), below: above };
}

// --- One step ---

export type GraphEdge = {
  from: number;
  to: number;
  weight: string;
  kind: "line" | "arrow" | "curved arrow"; // curved: the other direction has another weight
  isActive: boolean; // new, or the program looks at it now
};

export type NodePointer = { name: string; node: number; isRunning: boolean };

export type NodeState = { isMarked: boolean; values: { name: string; value: string; changed: boolean }[] };

export type GraphState = {
  step: number; // earlier than the shown step if the running function does not know the graph
  edges: GraphEdge[];
  pointers: NodePointer[];
  states: Map<number, NodeState>;
};

/** The graph at a step, or null if it does not exist yet. */
export function graphAt(plan: GraphPlan, recording: Recording, index: number): GraphState | null {
  const { steps } = recording;
  const step = lastStepWith(steps, plan.name, index);
  if (step === -1) return null;
  const before = lastStepWith(steps, plan.name, step - 1);
  const pointers = pointersAt(plan, recording, index);
  return {
    step,
    edges: edgesAt(plan, steps[step], steps[before], pointers),
    pointers,
    states: new Map(plan.nodes.map((node) => [node, stateOf(plan, node, steps[step], steps[before])])),
  };
}

function lastStepWith(steps: Step[], name: string, index: number): number {
  return steps.findLastIndex((step, i) => {
    const value = i <= index ? find(step, name)?.value : undefined;
    return value !== undefined && typeof value !== "string";
  });
}

/** Weights by "from to". */
function weightsAt(plan: GraphPlan, step: Step | undefined): Map<string, string[]> {
  const variable = find(step, plan.name);
  const weights = new Map<string, string[]>();
  (variable ? neighborsIn(variable) : null)?.forEach((targets, from) => {
    for (const { to, weight } of targets) {
      if (!plan.places.has(from) || !plan.places.has(to)) continue;
      const key = `${from} ${to}`;
      weights.set(key, [...(weights.get(key) ?? []), weight].sort());
    }
  });
  return weights;
}

function edgesAt(
  plan: GraphPlan,
  step: Step,
  before: Step | undefined,
  pointers: NodePointer[],
): GraphEdge[] {
  const now = weightsAt(plan, step);
  const old = weightsAt(plan, before);
  const textOf = (key: string) => [...new Set(now.get(key))].join(", ");
  const isActive = (key: string) => {
    const [from, to] = key.split(" ").map(Number);
    const isAt = (names: string[], node: number) =>
      pointers.some((p) => p.isRunning && p.node === node && names.includes(p.name));
    const isNew = before !== undefined && now.get(key)?.length !== old.get(key)?.length;
    return isNew || (isAt(plan.lookups, from) && isAt(plan.neighbors, to));
  };

  return [...now.keys()].flatMap((key): GraphEdge[] => {
    const [from, to] = key.split(" ").map(Number);
    const back = `${to} ${from}`;
    const edge = { from, to, weight: textOf(key), isActive: isActive(key) };
    if (from === to || !now.has(back)) return [{ ...edge, kind: "arrow" }];
    if (textOf(back) !== edge.weight) return [{ ...edge, kind: "curved arrow" }];
    if (from > to) return []; // both directions are one line
    return [{ ...edge, kind: "line", isActive: edge.isActive || isActive(back) }];
  });
}

/** In "for (int i = 0; i < m; i++) cin >> ...", i is not a node, even if it is one in another loop. */
function isNodeAt(plan: GraphPlan, line: number, name: string): boolean {
  const loop = loopOf(plan.code, line, name);
  if (loop === null || plan.neighbors.includes(name)) return true;
  const arrays = [plan.name, plan.marker, ...plan.nodeArrays];
  return findIndexUses(loop).some((use) => use.index === name && arrays.includes(use.array));
}

/** The nodes that the variables of the running call are at, and where the waiting calls are. */
function pointersAt(plan: GraphPlan, recording: Recording, index: number): NodePointer[] {
  return openCalls(recording, index).flatMap((call, position) => {
    const step = recording.steps[lastStepOf(recording.steps, call, index)];
    if (step === undefined) return [];
    const isRunning = position === 0;
    return (isRunning ? plan.nodeNames : plan.lookups).flatMap((name) => {
      const node = numberIn(step, name);
      return node !== null && plan.places.has(node) && isNodeAt(plan, step.line, name)
        ? [{ name, node, isRunning }]
        : [];
    });
  });
}

function stateOf(plan: GraphPlan, node: number, step: Step, before: Step | undefined): NodeState {
  const valueIn = (from: Step | undefined, name: string): string | undefined => {
    const value = find(from, name)?.value;
    const item = typeof value === "object" ? value.items[node] : undefined;
    return typeof item === "string" ? item : undefined;
  };
  const mark = plan.marker === null ? undefined : valueIn(step, plan.marker);
  return {
    isMarked: mark !== undefined && !["false", "0", "-1"].includes(mark),
    values: plan.nodeArrays.flatMap((name) => {
      const value = valueIn(step, name);
      const old = valueIn(before, name);
      return value === undefined ? [] : [{ name, value, changed: old !== undefined && old !== value }];
    }),
  };
}

// Numbers that programs use for "no way yet": 1e9, 1e18, 0x3f3f3f3f, INT_MAX and so on.
const INFINITY = [
  "1000000000", "1061109567", "2147483647", "1000000000000000000", "4557430888798830399",
  "9223372036854775807",
];

export function shortNumber(text: string): string {
  if (INFINITY.includes(text)) return "∞";
  return text.length > 7 ? `${text.slice(0, 6)}…` : text;
}
