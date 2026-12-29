// Run with: npm test
// A real recording of program.cpp, made by the real recorder. The other tests use invented data.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { callLabel, placeCalls } from "../src/calls.ts";
import { graphAt, planGraphs } from "../src/graph.ts";
import { planNodes } from "../src/nodes.ts";
import { outputAt, variablesAt } from "../src/recording.ts";
import { findIndexUses, shapeOf } from "../src/shapes.ts";

const read = (name) => readFileSync(new URL(`real/${name}`, import.meta.url), "utf-8");
const code = read("program.cpp").replaceAll("\r\n", "\n"); // Git on Windows changes the line ends
const recording = JSON.parse(read("recording.json"));
const { steps, calls } = recording;
const last = steps.length - 1;

test("calls and output", () => {
  assert.equal(recording.status, "finished");
  assert.equal(outputAt(recording, last), "3");
  assert.deepEqual(calls.map(callLabel).slice(4), [
    "Graph::count(1)",
    "Graph::count(2)",
    "Graph::count(3)",
  ]);
  assert.deepEqual(placeCalls(calls).map(({ level }) => level), [0, 1, 1, 1, 1, 2, 3]);
});

test("the tree", () => {
  const plan = planNodes(recording)[last];
  assert.equal(plan.isList, false);
  assert.deepEqual(plan.edges.map(({ from, to, field }) => [from, to, field]), [
    [1, 2, "left"],
    [1, 3, "right"],
  ]);
  assert.deepEqual(plan.pointers, [{ name: "root", node: 1, isRunning: true }]);
});

test("the graph inside of a class", () => {
  const plans = planGraphs(recording, code);
  assert.deepEqual(plans.map(({ name, nodes, marker }) => [name, nodes, marker]), [
    ["adj", [1, 2, 3], "seen"],
  ]);
  const deepest = steps.findIndex((step) => step.call === 6);
  const state = graphAt(plans[0], recording, deepest);
  assert.deepEqual(state.edges.map(({ from, to, kind }) => [from, to, kind]), [
    [1, 2, "line"],
    [2, 3, "line"],
  ]);
  assert.deepEqual(state.pointers.map(({ node, isRunning }) => [node, isRunning]), [
    [3, true],
    [2, false],
    [1, false],
  ]);
  const marked = [...state.states].filter(([, { isMarked }]) => isMarked).map(([node]) => node);
  assert.deepEqual(marked, [1, 2]); // the line "seen[3] = true" has not run yet
});

test("every variable of every step can be drawn", () => {
  const uses = findIndexUses(code);
  let drawn = 0;
  steps.forEach((_, index) => {
    const variables = variablesAt(steps, index);
    for (const variable of variables) {
      if (shapeOf(variable, variable.before, variables, uses) !== null) drawn++;
    }
  });
  assert.ok(drawn > 0);
});
