import type { NodeField, Recording, RecordedNode, Variable } from "./api";
import { openCalls } from "./calls.ts"; // the ending is needed by "npm test"

/** Pure functions that decide how linked lists and trees are drawn. "#3" means a pointer to node 3. */

/** A variable that points to a node. */
export type NodePointer = { name: string; node: number; isRunning: boolean };

export type Edge = {
  from: number;
  to: number;
  field: string;
  isExtra: boolean; // in a tree: to a node that is already below another one
  isDouble: boolean; // next in one direction, prev in the other one
};

export type Place = { column: number; row: number };

export type NodePlan = {
  nodes: RecordedNode[];
  edges: Edge[];
  places: Map<number, Place>;
  isList: boolean; // from left to right. Otherwise a tree, from top to bottom
  pointers: NodePointer[];
  moved: number | null; // the node of the pointer that moved last
  hasHiddenNodes: boolean;
};

export const MAX_NODES = 50; // the same number as in visualizer/nodes.py

/** All pointers in one variable: "#3", the items of an array, or fields as in "{head = #1, size = 2}". */
function pointersIn({ name, value }: Variable): { name: string; node: number }[] {
  const texts = typeof value === "string" ? [value] : value.items;
  return texts.flatMap((text) => {
    if (typeof text !== "string" || text.startsWith('"')) return [];
    if (/^#\d+$/.test(text)) {
      // The boxes of an array already say "#3", so its items get no label at the nodes.
      return [{ name: typeof value === "string" ? name : "", node: Number(text.slice(1)) }];
    }
    return [...text.matchAll(/(\w+) = #(\d+)/g)].map((match) => ({
      name: name === "this" ? match[1] : `${name}.${match[1]}`,
      node: Number(match[2]),
    }));
  });
}

export const isPointer = (field: NodeField) => /^(#\d+|nullptr)$/.test(field.value);

/** "prev" and "parent" lead back to where we came from. */
export const isBackField = (field: NodeField) => /^(prev|previous|pre|parent|par|father|back)$/i.test(field.name);

const targetOf = (field: NodeField) => (field.value === "nullptr" ? null : Number(field.value.slice(1)));

/** The fields that decide the picture. */
function forwardFields(node: RecordedNode): NodeField[] {
  const pointers = node.fields.filter(isPointer);
  const forward = pointers.filter((field) => !isBackField(field));
  return forward.length > 0 ? forward : pointers; // a node that knows only its parent
}

/** The drawing of every step, or null for a step without nodes. */
export function planNodes(recording: Recording): (NodePlan | null)[] {
  const nodes = new Map<number, RecordedNode>(); // a step stores only the new and changed ones
  const pointersOfCall = new Map<number, { name: string; node: number }[]>(); // at its last step
  let before: NodePlan | null = null;

  return recording.steps.map((step, index) => {
    for (const node of step.nodes) nodes.set(node.number, node);
    pointersOfCall.set(step.call, step.variables.flatMap(pointersIn));
    // The running call first, then the waiting ones from main on: the order of visualizer/nodes.py.
    const [running, ...waiting] = openCalls(recording, index);
    const pointers = [running, ...waiting.reverse()].flatMap((call) =>
      (pointersOfCall.get(call) ?? []).map((pointer) => ({ ...pointer, isRunning: call === running })),
    );
    before = planStep(nodes, pointers, before);
    return before;
  });
}

function planStep(
  known: Map<number, RecordedNode>,
  pointers: NodePointer[],
  before: NodePlan | null,
): NodePlan | null {
  // Everything that can be reached from a variable, level by level. The container stops at the same
  // limit: what it knows about nodes behind it can be out of date.
  const reached = new Set<number>();
  const toDo = pointers.map((pointer) => pointer.node);
  let hasHiddenNodes = false;
  while (toDo.length > 0) {
    const number = toDo.shift()!;
    if (reached.has(number)) continue;
    const node = known.get(number);
    if (node === undefined || reached.size === MAX_NODES) {
      hasHiddenNodes = true;
      continue;
    }
    reached.add(number);
    for (const field of node.fields.filter(isPointer)) {
      const target = targetOf(field);
      if (target !== null) toDo.push(target);
    }
  }
  if (reached.size === 0) return null;
  const nodes = [...reached].sort((a, b) => a - b).map((number) => known.get(number)!);

  const isList = nodes.every((node) => {
    const forward = forwardFields(node);
    return forward.length <= 1 && !forward.some((field) => field.name.endsWith("]")); // children[0]
  });
  const sameNodes = before?.nodes.map((n) => n.number).join() === nodes.map((n) => n.number).join();
  let placed: Placed;
  if (!isList) placed = placeTrees(nodes);
  // While a list is turned around, the nodes stay where they are and only the arrows change.
  else if (before?.isList && sameNodes && areNeighbours(nodes, before.places)) placed = { places: before.places, extra: new Set() };
  else placed = { places: placeRows(nodes), extra: new Set() };
  const moved = pointers.find(
    (now) =>
      now.isRunning &&
      reached.has(now.node) &&
      !before?.pointers.some((old) => old.isRunning && old.name === now.name && old.node === now.node),
  );
  const movedBefore = before?.moved ?? null;
  return {
    nodes,
    edges: findEdges(nodes, reached, placed.extra),
    places: placed.places,
    isList,
    pointers: pointers.filter((pointer) => pointer.name !== "" && reached.has(pointer.node)),
    moved: moved?.node ?? (movedBefore !== null && reached.has(movedBefore) ? movedBefore : null),
    hasHiddenNodes,
  };
}

type Placed = { places: Map<number, Place>; extra: Set<NodeField> };

function findEdges(nodes: RecordedNode[], reached: Set<number>, extra: Set<NodeField>): Edge[] {
  const pointsTo = (node: RecordedNode, target: number, isBack: boolean) =>
    node.fields.some((f) => isPointer(f) && targetOf(f) === target && isBackField(f) === isBack);
  const byNumber = new Map(nodes.map((node) => [node.number, node]));

  return nodes.flatMap((node) =>
    node.fields.filter(isPointer).flatMap((field) => {
      const to = targetOf(field);
      if (to === null || !reached.has(to)) return [];
      const target = byNumber.get(to)!;
      // "prev" is drawn as the second arrowhead of "next".
      if (isBackField(field) && pointsTo(target, node.number, false)) return [];
      const isDouble = !isBackField(field) && pointsTo(target, node.number, true);
      return [{ from: node.number, to, field: field.name, isExtra: extra.has(field), isDouble }];
    }),
  );
}

/** Nodes to which no forward pointer leads. */
function startNodes(nodes: RecordedNode[]): RecordedNode[] {
  const targets = new Set(nodes.flatMap((node) => forwardFields(node).map(targetOf)));
  return nodes.filter((node) => !targets.has(node.number));
}

/** Does every pointer lead to the next or the previous place in the same row? */
function areNeighbours(nodes: RecordedNode[], places: Map<number, Place>): boolean {
  return nodes.every((node) => {
    const from = places.get(node.number)!;
    return forwardFields(node).every((field) => {
      const to = places.get(targetOf(field) ?? -1);
      return !to || (to.row === from.row && Math.abs(to.column - from.column) === 1);
    });
  });
}

/** Lists: the longest one in the first row. A shorter one that leads into it ends just before it. */
function placeRows(nodes: RecordedNode[]): Map<number, Place> {
  const byNumber = new Map(nodes.map((node) => [node.number, node]));
  const places = new Map<number, Place>();

  /** The nodes from here on, until the end or a node that already has a place. */
  function chain(start: RecordedNode): RecordedNode[] {
    const found: RecordedNode[] = [];
    let node: RecordedNode | undefined = start;
    while (node && !places.has(node.number) && !found.includes(node)) {
      found.push(node);
      const field: NodeField | undefined = forwardFields(node)[0];
      node = field && byNumber.get(targetOf(field) ?? -1);
    }
    return found;
  }

  let row = 0;
  const starts = startNodes(nodes).sort((a, b) => chain(b).length - chain(a).length);
  for (const start of [...starts, ...nodes]) {
    // The second part is for circles, which have no start.
    const found = chain(start);
    if (found.length === 0) continue;
    const lastField = forwardFields(found[found.length - 1])[0];
    const meets = lastField && places.get(targetOf(lastField) ?? -1);
    const firstColumn = meets ? meets.column - found.length : 0;
    found.forEach((node, i) => places.set(node.number, { column: firstColumn + i, row }));
    row++;
  }
  return startAtZero(places);
}

/** Trees next to each other. If two nodes lead to the same one, it stays below the first. */
function placeTrees(nodes: RecordedNode[]): Placed {
  const byNumber = new Map(nodes.map((node) => [node.number, node]));
  const used = new Set<NodeField>(); // the links that decide who is below whom
  const seen = new Set<number>();
  const roots: RecordedNode[] = [];

  // Level by level, so that in a graph every node is as high as possible.
  function walk(start: RecordedNode[]) {
    const toDo = start.filter((node) => !seen.has(node.number));
    roots.push(...toDo);
    for (const node of toDo) seen.add(node.number);
    while (toDo.length > 0) {
      for (const field of forwardFields(toDo.shift()!)) {
        const child = byNumber.get(targetOf(field) ?? -1);
        if (child === undefined || seen.has(child.number)) continue;
        seen.add(child.number);
        used.add(field);
        toDo.push(child);
      }
    }
  }
  walk(startNodes(nodes));
  for (const node of nodes) walk([node]); // circles, which have no start

  const places = new Map<number, Place>();
  let freeColumn = 0;
  function place(node: RecordedNode, row: number): number {
    const fields = forwardFields(node);
    const columns = fields.some((field) => used.has(field))
      ? fields.flatMap((field) => {
          if (used.has(field)) return [place(byNumber.get(targetOf(field)!)!, row + 1)];
          // Free space for an empty side, so that a right child is on the right.
          return field.value === "nullptr" ? [freeColumn++] : [];
        })
      : [freeColumn++];
    const column = (columns[0] + columns[columns.length - 1]) / 2;
    places.set(node.number, { column, row });
    return column;
  }
  for (const root of roots) place(root, 0);
  const extra = new Set(nodes.flatMap(forwardFields).filter((field) => !used.has(field)));
  return { places: startAtZero(places), extra };
}

function startAtZero(places: Map<number, Place>): Map<number, Place> {
  const first = Math.min(...[...places.values()].map((place) => place.column));
  return new Map([...places].map(([node, { column, row }]) => [node, { column: column - first, row }]));
}
