import type { Value, Variable } from "./api";

/** Pure functions that decide how an array is drawn: its boxes, and which variables point at them. */

/** `index` was used as a[index] (dimension 0) or as a[...][index] (dimension 1). */
export type IndexUse = { array: string; dimension: number; index: string };

export type Pointer = { name: string; position: number };

export type Box = { text: string; changed: boolean };

export type Shape = {
  isGrid: boolean;
  rows: Box[][]; // a simple array is one row
  numbered: boolean; // a stack or a queue has no a[i], so its boxes get no numbers
  length: number; // can be more than the boxes we got
  rowPointers: Pointer[]; // only in grids
  columnPointers: Pointer[];
  outside: Pointer[]; // for example j = 4 after a loop over 4 items
};

// --- Which variable is an index of which array? We look into the code. ---

const COMMENTS_AND_TEXTS = /\/\/.*|\/\*[\s\S]*?\*\/|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])'/g;
const NOT_A_TYPE = ["return", "else", "do", "case", "throw", "and", "or", "not"];

export function findIndexUses(code: string): IndexUse[] {
  const clean = code.replace(COMMENTS_AND_TEXTS, " ").replace(/\.at\(([^()]*)\)/g, "[$1]");
  const uses: IndexUse[] = [];

  // "a[i]" or "a[i][j]", and the word in front of it.
  for (const match of clean.matchAll(/(?:\b(\w+>*)\s+)?\b(\w+)((?:\s*\[[^[\]]*\])+)/g)) {
    const [, wordBefore, array, brackets] = match;
    // In "int a[n]", n is the size and not an index.
    if (wordBefore !== undefined && !NOT_A_TYPE.includes(wordBefore)) continue;
    [...brackets.matchAll(/\[([^[\]]*)\]/g)].forEach(([, inside], dimension) => {
      const index = inside.trim();
      if (/^[A-Za-z_]\w*$/.test(index)) uses.push({ array, dimension, index });
    });
  }

  // Binary search: in "mid = (low + high) / 2", low and high point into the same array as mid.
  for (const match of clean.matchAll(/\b(\w+)\s*=([^;=]{1,200}(?:\/\s*2\b|>>\s*1\b))/g)) {
    const ends = new Set(match[2].match(/\b[A-Za-z_]\w*/g));
    if (ends.size < 2) continue; // "half = n / 2" is not a binary search
    for (const use of uses.filter((other) => other.index === match[1])) {
      for (const index of ends) uses.push({ ...use, index });
    }
  }
  return uses;
}

/**
 * The code of the innermost loop around this line that starts with "for (int i", or null.
 * Two loops can both have an i: one counts the lines of the input, the other one the nodes.
 */
export function loopOf(code: string, line: number, name: string): string | null {
  // Spaces instead of comments and texts, so that the positions stay the same.
  const clean = code.replace(COMMENTS_AND_TEXTS, (match) => match.replace(/[^\n]/g, " "));
  const lineAt = (position: number) => clean.slice(0, position).split("\n").length;
  let innermost = null;
  for (const match of clean.matchAll(new RegExp(String.raw`\bfor\s*\([^;:()]*\b${name}\s*[=:,\]]`, "g"))) {
    // The loop ends at the } of its {, or at the first ; outside of all brackets.
    let open = 0;
    let end = match.index;
    for (; end < clean.length; end++) {
      if ("({".includes(clean[end])) open++;
      if (")}".includes(clean[end])) open--;
      if (open === 0 && "};".includes(clean[end])) break;
    }
    if (lineAt(match.index) <= line && line <= lineAt(end)) innermost = clean.slice(match.index, end);
  }
  return innermost;
}

// --- The boxes ---

/** The drawing of a variable, or null if it is not an array. `before` is its last earlier value. */
export function shapeOf(
  variable: Variable,
  before: Value | undefined,
  variables: Variable[],
  uses: IndexUse[],
): Shape | null {
  const ownUses = uses.filter((use) => use.array === variable.name);
  const dimensions = Math.max(0, ...ownUses.map((use) => use.dimension + 1));
  const now = toTable(variable.value, dimensions);
  if (now === null) return null;
  const old = before === undefined ? null : toTable(before, dimensions);

  const rows = now.rows.map((row, r) =>
    row.map((text, c) => ({ text, changed: old !== null && old.rows[r]?.[c] !== text })),
  );
  const width = Math.max(0, ...rows.map((row) => row.length));

  const shape: Shape = {
    isGrid: now.isGrid,
    rows,
    numbered: !/\b(stack|queue|priority_queue)</.test(variable.type.split("<")[0] + "<"),
    length: typeof variable.value === "string" ? width : variable.value.length,
    rowPointers: [],
    columnPointers: [],
    outside: [],
  };
  for (const { name, value } of variables) {
    if (typeof value !== "string" || !/^-?\d+$/.test(value)) continue;
    const pointer = { name, position: Number(value) };
    const isOutside = [0, 1].map((dimension) => {
      if (!ownUses.some((use) => use.index === name && use.dimension === dimension)) return false;
      const alongRows = shape.isGrid && dimension === 0;
      if (!shape.isGrid && dimension === 1) return false;
      if (pointer.position < 0 || pointer.position >= (alongRows ? rows.length : width)) return true;
      (alongRows ? shape.rowPointers : shape.columnPointers).push(pointer);
      return false;
    });
    if (isOutside.includes(true)) shape.outside.push(pointer);
  }
  return shape;
}

/** The texts of all boxes. `dimensions` says how many [] the code uses, because a text can be both. */
function toTable(value: Value, dimensions: number): { isGrid: boolean; rows: string[][] } | null {
  // s[i] in the code: draw the characters of the text s.
  const items = typeof value === "string" && dimensions > 0 ? characters(value) : itemsOf(value);
  if (items === null) return null;

  if (items.some((item) => typeof item !== "string")) {
    return { isGrid: true, rows: items.map((row) => (itemsOf(row) ?? []).map(boxText)) };
  }
  // maze[r][c] with a vector<string> or a char maze[5][5]: every text is a row.
  const texts = items.map((item) => characters(item as string));
  if (dimensions > 1 && texts.length > 0 && texts.every((text) => text !== null)) {
    return { isGrid: true, rows: texts };
  }
  return { isGrid: false, rows: [items.map(boxText)] };
}

function itemsOf(value: Value): Value[] | null {
  return typeof value === "string" ? null : value.items;
}

/** The characters of a text like "ab\n" with its quotes. Null if it is not a complete text. */
function characters(text: string): string[] | null {
  if (!/^"[\s\S]*"$/.test(text) || text.length < 2) return null;
  return text.slice(1, -1).match(/\\(?:\d{3}|.)|[^\\]/gu) ?? [];
}

function boxText(value: Value): string {
  return typeof value === "string" ? readable(value) : "[…]";
}

/** GDB writes some values in a long way. This makes them short. */
export function readable(text: string): string {
  if (/^-?\d+\.\d+(e[+-]\d+)?$/.test(text)) return String(Number(text)); // 0.10000000000000001
  let short = text
    .replace(/^-?\d+ (?='[\s\S]*'$)/, "") // 120 'x'
    .replace("{<No data fields>}", "{}")
    .replace(/^std::(?:__cxx11::)?\w+(?: with \d+ elements?)? = (?=\{)/, ""); // std::map with 1 element = {...}
  let longer;
  do {
    longer = short;
    short = short.replace(/\{first = ([^{}]*), second = ([^{}]*)\}/g, "($1, $2)");
  } while (short !== longer); // a pair can be inside another pair
  return short;
}
