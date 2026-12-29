// Run with: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { planNodes } from "../src/nodes.ts";

const pointer = (to) => (to === null ? "nullptr" : `#${to}`);

/** list(1, 2) is node 1 with next = #2. More fields can follow. */
const list = (number, next, more = {}) => node(number, { next, ...more });
const node = (number, links) => ({
  number,
  type: "Node",
  fields: [
    { name: "value", value: String(number) },
    ...Object.entries(links).map(([name, to]) => ({ name, value: pointer(to) })),
  ],
});

/** The drawings of a recording. Every step is [new and changed nodes, variables]. */
function plans(...recorded) {
  const steps = recorded.map(([nodes, variables]) => ({
    line: 1,
    call: 0,
    nodes,
    output_length: 0,
    variables: Object.entries(variables).map(([name, value]) => ({ name, value, type: "", scope: "local" })),
  }));
  const calls = [{ function: "main", arguments: [], caller: null, result: null }];
  return planNodes({ calls, steps });
}

const plan = (nodes, variables) => plans([nodes, variables])[0];

const places = (p) =>
  Object.fromEntries([...p.places].map(([number, { column, row }]) => [number, [column, row]]));
const edges = (p) =>
  p.edges.map((e) => `${e.from}${e.isDouble ? "<" : ""}->${e.to}${e.isExtra ? " extra" : ""}`);

test("a list is a row, and only reachable nodes are drawn", () => {
  const p = plan([list(1, 2), list(2, 3), list(3, null), list(9, 1)], { head: "#1", cur: "#2" });
  assert.equal(p.isList, true);
  assert.deepEqual(places(p), { 1: [0, 0], 2: [1, 0], 3: [2, 0] });
  assert.deepEqual(edges(p), ["1->2", "2->3"]);
  assert.deepEqual(p.pointers.map((x) => [x.name, x.node]), [["head", 1], ["cur", 2]]);
});

test("a new node that leads into a list is below it", () => {
  const p = plan([list(1, 2), list(2, 3), list(3, null), list(4, 3)], { head: "#1", fresh: "#4" });
  assert.deepEqual(places(p), { 1: [0, 0], 2: [1, 0], 3: [2, 0], 4: [1, 1] });
  assert.deepEqual(edges(p), ["1->2", "2->3", "4->3"]);
});

test("a node that is put into a list moves to its place", () => {
  const variables = { head: "#1", fresh: "#3" };
  const [, after] = plans([[list(1, 2), list(2, null), list(3, 2)], variables], [[list(1, 3)], variables]);
  assert.deepEqual(places(after), { 1: [0, 0], 3: [1, 0], 2: [2, 0] });
});

test("a list in a circle ends, and a node can point to itself", () => {
  const p = plan([list(1, 2), list(2, 3), list(3, 1)], { head: "#1" });
  assert.deepEqual(places(p), { 1: [0, 0], 2: [1, 0], 3: [2, 0] });
  assert.deepEqual(edges(p), ["1->2", "2->3", "3->1"]);
  assert.deepEqual(edges(plan([list(1, 1)], { head: "#1" })), ["1->1"]);
});

test("prev is the second end of next", () => {
  const p = plan([list(1, 2, { prev: null }), list(2, null, { prev: 1 })], { head: "#1" });
  assert.equal(p.isList, true);
  assert.deepEqual(edges(p), ["1<->2"]);
});

test("children are below their parent, on their own side", () => {
  const tree = [
    node(1, { left: 2, right: 3 }),
    node(2, { left: null, right: 4 }),
    node(3, { left: null, right: null }),
    node(4, { left: null, right: null }),
  ];
  const p = plan(tree, { root: "#1" });
  assert.equal(p.isList, false);
  const at = places(p);
  assert.deepEqual(Object.values(at).map(([, row]) => row), [0, 1, 1, 2]);
  assert.ok(at[2][0] < at[1][0] && at[1][0] < at[3][0]);
  assert.ok(at[4][0] > at[2][0]); // 4 is a right child
  assert.equal(new Set(Object.values(at).map(String)).size, 4);
});

test("a node with an array of children is part of a tree", () => {
  const p = plan([node(1, { "next['c']": 2 }), node(2, {})], { root: "#1" });
  assert.equal(p.isList, false);
  assert.deepEqual(places(p), { 1: [0, 0], 2: [0, 1] });
});

test("a parent pointer does not break the tree, and a shared child is drawn once", () => {
  const p = plan(
    [node(1, { left: 2, right: null, parent: null }), node(2, { left: null, right: null, parent: 1 })],
    { root: "#1" },
  );
  assert.deepEqual(edges(p), ["1<->2"]);
  const shared = plan(
    [node(1, { left: 3, right: null }), node(2, { left: 3, right: 1 }), node(3, { left: null, right: null })],
    { a: "#1", b: "#2" },
  );
  assert.deepEqual(edges(shared).filter((edge) => edge.includes("extra")).length, 1);
  assert.equal(shared.places.size, 3);
});

test("pointers in arrays and structs, texts, and the limit", () => {
  const nodes = [list(1, 2), list(2, null)];
  const p = plan(nodes, { q: { length: 1, items: ["#1"] }, all: "{head = #2, size = 1}", s: '"#7"' });
  assert.deepEqual(p.pointers.map((x) => x.name), ["all.head"]);
  assert.equal(p.nodes.length, 2);
  assert.equal(p.hasHiddenNodes, false);
  assert.equal(plan([list(1, 2)], { head: "#1" }).hasHiddenNodes, true);
  assert.equal(plan(nodes, { x: "5" }), null);
});

test("at most 50 nodes, and the pointer that moved last is known", () => {
  const nodes = Array.from({ length: 60 }, (_, i) => list(i + 1, i < 59 ? i + 2 : null));
  const [first, second, third] = plans(
    [nodes, { head: "#1", cur: "#1" }],
    [[], { head: "#1", cur: "#2" }],
    [[], { head: "#1", cur: "#2" }],
  );
  assert.equal(first.nodes.length, 50);
  assert.equal(first.hasHiddenNodes, true);
  assert.deepEqual([second.moved, third.moved], [2, 2]);
});

test("when a list is turned around, the nodes stay and the arrows change", () => {
  const [first, second, third] = plans(
    [[list(1, 2), list(2, null)], { head: "#1", next: "#2" }],
    [[list(1, null)], { head: "#1", next: "#2" }], // only node 1 has changed
    [[list(2, 1)], { head: "#1", next: "#2" }],
  );
  assert.deepEqual([first, second, third].map(edges), [["1->2"], [], ["2->1"]]);
  assert.deepEqual(places(second), places(first));
  assert.deepEqual(places(third), places(first));
});
