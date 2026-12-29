// Run with: npm test. Uses the test runner that is part of Node.js (22.18 or newer).
import assert from "node:assert/strict";
import { test } from "node:test";
import { callLabel, lastStepOf, openCalls, placeCalls } from "../src/calls.ts";
import { compilerErrors, outputAt, shortType, variablesAt } from "../src/recording.ts";
import { findIndexUses, readable, shapeOf } from "../src/shapes.ts";

const variable = (name, type, value) => ({ name, type, scope: "local", value });
const list = (...items) => ({ length: items.length, items });
const uses = (code) => findIndexUses(code).map((u) => `${u.array}.${u.dimension}.${u.index}`);
const texts = (shape) => shape.rows.map((row) => row.map((box) => box.text));

test("an index is a plain name between brackets", () => {
  assert.deepEqual(uses("x = a[i] + b[i + 1] + dp[i - 1][ j ] + c[d[k]] + v.at(m);"), [
    "a.0.i",
    "dp.1.j",
    "d.0.k",
    "v.0.m",
  ]);
  assert.deepEqual(uses("return a[i]; if (x > a[j]) {}"), ["a.0.i", "a.0.j"]);
});

test("sizes, comments and texts are not indexes", () => {
  assert.deepEqual(uses('int a[n]; vector<vector<int>> g[n]; // b[i]\n cout << "c[i]"; /* d[i] */'), []);
  assert.deepEqual(uses("char q = '\"'; a[i] = '\"';"), ["a.0.i"]);
});

test("both ends of a binary search point into the array", () => {
  assert.deepEqual(uses("int mid = low + (high - low) / 2; if (a[mid] < x) {}"), [
    "a.0.mid",
    "a.0.low",
    "a.0.high",
  ]);
  assert.deepEqual(uses("int half = n / 2; a[half] = 1;"), ["a.0.half"]);
});

test("very long code does not block the page", () => {
  const start = Date.now();
  for (const text of ["x", "a[", "x=", "x = y / ", " ", "/*", '"', "a[i]", "a b "]) {
    findIndexUses(text.repeat(65_536 / text.length));
  }
  assert.ok(Date.now() - start < 2000, `${Date.now() - start} ms`);
});

test("an array becomes boxes with arrows and changes", () => {
  const a = variable("a", "std::vector<int>", list("1", "3", "2"));
  const all = [a, variable("i", "int", "0"), variable("j", "int", "3"), variable("k", "int", "1")];
  const shape = shapeOf(a, list("3", "1", "2"), all, findIndexUses("swap(a[i], a[j]);"));
  assert.deepEqual(texts(shape), [["1", "3", "2"]]);
  assert.deepEqual(shape.rows[0].map((box) => box.changed), [true, true, false]);
  assert.deepEqual(shape.columnPointers, [{ name: "i", position: 0 }]); // k is not used as an index
  assert.deepEqual(shape.outside, [{ name: "j", position: 3 }]);
});

test("new items are marked, a new array is not", () => {
  const a = variable("a", "std::vector<int>", list("1", "2"));
  assert.deepEqual(shapeOf(a, list("1"), [a], []).rows[0].map((box) => box.changed), [false, true]);
  assert.deepEqual(shapeOf(a, undefined, [a], []).rows[0].map((box) => box.changed), [false, false]);
});

test("a grid has arrows for rows and columns, and rows can have different lengths", () => {
  const g = variable("g", "int [2][2]", list(list("1", "2"), list("3")));
  const all = [g, variable("i", "int", "1"), variable("j", "int", "1")];
  const shape = shapeOf(g, undefined, all, findIndexUses("g[i][j] = 1;"));
  assert.equal(shape.isGrid, true);
  assert.deepEqual(texts(shape), [["1", "2"], ["3"]]);
  assert.deepEqual(shape.rowPointers, [{ name: "i", position: 1 }]);
  assert.deepEqual(shape.columnPointers, [{ name: "j", position: 1 }]);
});

test("the code decides if a text is drawn as characters", () => {
  const s = variable("s", "std::string", '"a\\"\\n\\000b"');
  assert.equal(shapeOf(s, undefined, [s], []), null);
  assert.deepEqual(texts(shapeOf(s, undefined, [s], findIndexUses("s[i]"))), [
    ["a", '\\"', "\\n", "\\000", "b"],
  ]);
  const maze = variable("maze", "char [2][2]", list('"#."', '".."'));
  assert.equal(shapeOf(maze, undefined, [maze], findIndexUses("maze[r]")).isGrid, false);
  assert.deepEqual(texts(shapeOf(maze, undefined, [maze], findIndexUses("maze[r][c]"))), [
    ["#", "."],
    [".", "."],
  ]);
});

test("a stack has no numbers, a vector of stacks has", () => {
  const numbered = (type) => shapeOf(variable("x", type, list("1")), undefined, [], []).numbered;
  assert.equal(numbered("std::priority_queue<int, std::vector<int> >"), false);
  assert.equal(numbered("std::vector<std::stack<int> >"), true);
});

test("values of GDB are made readable", () => {
  assert.equal(readable("0.10000000000000001"), "0.1");
  assert.equal(readable("120 'x'"), "'x'");
  assert.equal(readable("{first = 1, second = {first = 2, second = 3}}"), "(1, (2, 3))");
  assert.equal(readable('std::map with 1 element = {["a"] = 1}'), '{["a"] = 1}');
  assert.equal(readable("-5"), "-5");
});

test("a variable is compared with the last step of the same call", () => {
  const step = (call, ...variables) => ({ line: 1, call, variables, output_length: 1 });
  const x = (value) => variable("x", "int", value);
  const steps = [step(0, x("1")), step(1, x("9")), step(0, x("1"), variable("y", "int", "2"))];
  assert.deepEqual(variablesAt(steps, 2).map((v) => v.changed), [false, true]);
  assert.deepEqual(variablesAt(steps, 1).map((v) => v.changed), [false]);
  assert.equal(outputAt({ steps, output: "😀b" }, 0), "😀");
  assert.equal(outputAt({ steps, output: "😀b" }, 2), "😀b");
});

test("open calls, and where an older call stopped", () => {
  const call = (caller, ...args) => ({ function: "f", arguments: args, caller, result: null });
  const calls = [call(null), call(0, "2"), call(1, "1"), call(1, "0")];
  const steps = [0, 1, 1, 2, 1, 3, 0].map((number) => ({ call: number }));
  assert.equal(callLabel(call(0, "a", "3")), "f(a, 3)");
  assert.deepEqual(openCalls({ calls, steps }, 3), [2, 1, 0]);
  assert.deepEqual(openCalls({ calls, steps }, 5), [3, 1, 0]);
  assert.equal(lastStepOf(steps, 1, 3), 2);
  assert.equal(lastStepOf(steps, 1, 5), 4);
  assert.deepEqual(
    placeCalls(calls).map((node) => [node.column, node.level]),
    [[0.5, 0], [0.5, 1], [0, 2], [1, 2]],
  );
});

test("types and compiler errors", () => {
  const inner = "std::vector<int, std::allocator<int> >";
  assert.equal(shortType(`std::vector<${inner}, std::allocator<${inner} > >`), "vector<vector<int>>");
  assert.equal(shortType("std::queue<int, std::deque<int, std::allocator<int> > >"), "queue<int>");
  assert.equal(
    shortType("std::priority_queue<int, std::vector<int, std::allocator<int> >, std::less<int> >"),
    "priority_queue<int>",
  );
  assert.deepEqual(compilerErrors("main.cpp:5:3: error: bad\nmain.cpp:6:1: warning: x"), [
    { line: 5, column: 3, message: "bad" },
  ]);
});
