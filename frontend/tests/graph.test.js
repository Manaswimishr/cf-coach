// Run with: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { graphAt, neighborsIn, planGraphs, shortNumber } from "../src/graph.ts";
import { loopOf } from "../src/shapes.ts";

const array = (items, length = items.length) => ({ length, items });
const list = (rows, length) => array(rows.map((row) => array(row)), length);
const GLOBAL = "std::vector<int, std::allocator<int> > [200005]";
const LOCAL = "std::vector<std::vector<int, std::allocator<int> >, std::allocator<...> >";

const variable = (name, value, type = "int") => ({ name, value, type, scope: "local" });
const step = (line, variables, call = 0) => ({ line, call, variables, nodes: [], output_length: 0 });
const main = { function: "main", arguments: [], caller: null, result: null };
const recordingOf = (steps, calls = [main]) => ({ calls, steps });

const DFS = `void dfs(int u) {
  visited[u] = true;
  for (int v : adj[u]) {
    if (!visited[v]) { depth[v] = 1; dfs(v); }
  }
}
int main() {
  for (int i = 0; i < m; i++) {
    cin >> u >> v; adj[u].push_back(v); adj[v].push_back(u);
  }
  for (int i = 1; i <= n; i++) {
    dfs(i); depth[i]++;
  }
}`;

test("reading an adjacency list", () => {
  const targets = (rows, type = LOCAL) => neighborsIn(variable("adj", list(rows), type));
  assert.deepEqual(targets([["1"], []]), [[{ to: 1, weight: "" }], []]);
  const forms = [
    "{first = 1, second = 5}",
    "{to = 1, w = 5}",
    "{_M_elems = {1, 5}}",
    "std::tuple containing = {[0] = 1, [1] = 5}",
  ];
  for (const form of forms) assert.deepEqual(targets([[form], []])[0], [{ to: 1, weight: "5" }]);
  assert.equal(targets([["7"], []]), null); // there is no node 7
  assert.equal(targets([["-1"], []]), null);
  assert.equal(targets([["1", "0"], ["0", "1"]], "int [2][2]"), null);
  assert.equal(targets([["0", "1"]], "std::vector<std::array<int, 2>, ...>"), null);
});

test("adj[200005]: only the nodes that are used, and no node 0", () => {
  const rows = Array.from({ length: 21 }, () => []);
  rows[1] = ["2"];
  rows[2] = ["1"];
  const adj = variable("adj", list(rows, 200005), GLOBAL);
  const steps = [
    step(9, [variable("u", "9"), variable("v", "9"), adj]), // garbage before cin
    step(3, [variable("u", "1"), adj]),
    step(3, [variable("u", "4"), adj]), // node 4 has no edges, but dfs(4) looks at it
  ];
  const [plan] = planGraphs(recordingOf(steps), DFS);
  assert.deepEqual(plan.nodes, [1, 2, 4]);
  assert.equal(plan.hasHiddenNodes, false);
  assert.equal(plan.looksLikeGraph, true);
});

test("adj(n): all nodes, node 0 only with edges, at most 20", () => {
  const nodesOf = (rows) => planGraphs(recordingOf([step(1, [variable("a", list(rows), LOCAL)])]), "")[0];
  assert.deepEqual(nodesOf([[], ["2"], [], []]).nodes, [1, 2, 3]);
  assert.deepEqual(nodesOf([["2"], [], []]).nodes, [0, 1, 2]);
  assert.equal(nodesOf([["1"], []]).looksLikeGraph, false);
  const large = nodesOf(Array.from({ length: 21 }, () => ["0"]));
  assert.equal(large.nodes.length, 20);
  assert.equal(large.hasHiddenNodes, true);
});

test("lines for both directions, arrows for one, curved arrows for different weights", () => {
  const edges = (rows) => {
    const recording = recordingOf([step(1, [variable("adj", list(rows), LOCAL)])]);
    const [plan] = planGraphs(recording, "");
    return graphAt(plan, recording, 0).edges.map((e) => `${e.from} ${e.kind} ${e.to} ${e.weight}`.trim());
  };
  assert.deepEqual(edges([["1"], ["0", "2"], []]), ["0 line 1", "1 arrow 2"]);
  const pair = (to, weight) => `{first = ${to}, second = ${weight}}`;
  assert.deepEqual(edges([[pair(1, 5)], [pair(0, 5)]]), ["0 line 1 5"]);
  assert.deepEqual(edges([[pair(1, 5)], [pair(0, 7)]]), ["0 curved arrow 1 5", "1 curved arrow 0 7"]);
  assert.deepEqual(edges([["0"], []]), ["0 arrow 0"]);
});

test("a tree has levels, a graph with a circle does not, and no two nodes share a place", () => {
  const placesOf = (rows) =>
    planGraphs(recordingOf([step(1, [variable("adj", list(rows), LOCAL)])]), "")[0].places;
  const tree = placesOf([[], ["2", "3"], ["4"], [], []]);
  assert.ok(tree.get(1).y < tree.get(2).y && tree.get(2).y === tree.get(3).y);
  assert.ok(tree.get(2).y < tree.get(4).y);
  const all = placesOf([["1"], ["2"], ["0"], ["4"], [], []]); // a triangle, an edge, a single node
  assert.equal(new Set([...all.values()].map(({ x, y }) => `${x} ${y}`)).size, 6);
});

test("visited colors nodes, other arrays are values, and waiting calls are marked", () => {
  const adj = variable("adj", list([[], ["2"], ["1"]]), LOCAL);
  const visited = (...items) => variable("visited", array(items), "std::vector<bool, ...>");
  const depth = (...items) => variable("depth", array(items));
  const steps = [
    step(3, [variable("u", "1"), adj, visited("false", "true", "false"), depth("0", "0", "0")], 1),
    step(3, [variable("u", "2"), adj, visited("false", "true", "true"), depth("0", "0", "1")], 2),
  ];
  const call = (caller) => ({ ...main, caller });
  const recording = recordingOf(steps, [main, call(0), call(1)]);
  const [plan] = planGraphs(recording, DFS);
  assert.deepEqual([plan.marker, plan.nodeArrays], ["visited", ["depth"]]);
  const state = graphAt(plan, recording, 1);
  assert.deepEqual(state.pointers, [
    { name: "u", node: 2, isRunning: true },
    { name: "u", node: 1, isRunning: false },
  ]);
  assert.deepEqual(state.states.get(2), {
    isMarked: true,
    values: [{ name: "depth", value: "1", changed: true }],
  });
});

test("an i that counts the edges is not a node", () => {
  assert.match(loopOf(DFS, 9, "i"), /cin/);
  assert.match(loopOf(DFS, 12, "i"), /depth/);
  assert.equal(loopOf(DFS, 2, "i"), null);
  assert.match(loopOf("for (int i = 0; i < n; i++)\n  for (int j = 0; j < n; j++)\n    x++;\ny++;", 3, "i"), /x/);
  const depth = variable("depth", array(["0", "0", "0"]));
  const adj = variable("adj", list([[], ["2"], ["1"]]), LOCAL);
  const steps = [9, 12].map((line) => step(line, [variable("i", "1"), adj, depth]));
  const recording = recordingOf(steps);
  const [plan] = planGraphs(recording, DFS);
  assert.deepEqual([0, 1].map((i) => graphAt(plan, recording, i).pointers.length), [0, 1]);
});

test("a function that does not know the graph shows its last state", () => {
  const adj = variable("adj", list([["1"], []]), LOCAL);
  const recording = recordingOf([step(1, []), step(2, [adj]), step(3, [])]);
  const [plan] = planGraphs(recording, "");
  assert.equal(graphAt(plan, recording, 0), null);
  assert.equal(graphAt(plan, recording, 2).step, 1);
});

test("long numbers", () => {
  assert.deepEqual(["12", "2147483647", "123456789"].map(shortNumber), ["12", "∞", "123456…"]);
});

test("a line that fills the list does not look at it, whatever push_back is called", () => {
  const adj = variable("adj", list([[], ["2"], ["1"]]), LOCAL);
  const lookupsOf = (code) => planGraphs(recordingOf([step(1, [adj])]), code)[0].lookups;
  assert.deepEqual(lookupsOf("adj[a].pb(b);\nadj[i].clear();"), []);
  assert.deepEqual(lookupsOf("for (int v : adj[u]) {}\nx = adj[w].size();"), ["u", "w"]);
});
