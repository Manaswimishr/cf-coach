export type TreePlace = { column: number; level: number };

/**
 * A place for every node of a tree. A leaf gets the next free column, and every other node is in the
 * middle above its first and last child.
 */
export function placeTree(root: number, childrenOf: (node: number) => number[]): Map<number, TreePlace> {
  const places = new Map<number, TreePlace>();
  let freeColumn = 0;
  function place(node: number, level: number): number {
    const columns = childrenOf(node).map((child) => place(child, level + 1));
    const column = columns.length === 0 ? freeColumn++ : (columns[0] + columns[columns.length - 1]) / 2;
    places.set(node, { column, level });
    return column;
  }
  place(root, 0);
  return places;
}
