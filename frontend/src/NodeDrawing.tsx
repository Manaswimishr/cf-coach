import { useEffect, useMemo, useRef } from "react";
import type { RecordedNode, Recording } from "./api";
import { type Edge, type NodePlan, MAX_NODES, isBackField, isPointer, planNodes } from "./nodes";
import { readable } from "./shapes";

const LINE = 16; // height of a line of text
const LETTER = 7.5; // width of a letter
const MAX_LETTERS = 16;
const MAX_LINES = 4;
const LABEL_SPACE = 22; // above each box, for the names of the variables that point to it

type Box = { x: number; y: number; width: number; height: number }; // x and y are the center

const shorten = (text: string) =>
  text.length > MAX_LETTERS ? `${text.slice(0, MAX_LETTERS - 1)}…` : text;

/** The values of a node, without its pointers. */
function valueLines(node: RecordedNode): string[] {
  if (node.fields.length === 0) return ["?"]; // a wrong pointer: there is nothing to read
  const values = node.fields.filter((field) => !isPointer(field));
  if (values.length === 1) return [shorten(readable(values[0].value))];
  return values
    .slice(0, MAX_LINES)
    .map((field) => shorten(`${field.name}: ${readable(field.value)}`));
}

/** The names of the variables that point to a node: those of the running call, then the others. */
function labelsOf(plan: NodePlan, node: number) {
  const labels = plan.pointers.filter((pointer) => pointer.node === node);
  const running = new Set(labels.filter((label) => label.isRunning).map((label) => label.name));
  const waiting = new Set(labels.map((label) => label.name).filter((name) => !running.has(name)));
  return { running: [...running].join(", "), waiting: [...waiting].join(", ") };
}

/** Sizes that fit every step, so that nothing jumps during the replay. */
function sizesFor(plans: (NodePlan | null)[]) {
  const lines = plans.flatMap((plan) => plan?.nodes.map(valueLines) ?? []);
  const width = Math.max(44, ...lines.flat().map((line) => line.length * LETTER + 14));
  const labels = plans.flatMap((plan) =>
    plan?.isList
      ? plan.nodes.map((node) => Object.values(labelsOf(plan, node.number)).join("").length + 4)
      : [],
  );
  return {
    width,
    height: Math.max(1, ...lines.map((all) => all.length)) * LINE + 24,
    listGap: Math.min(64, Math.max(48, ...labels.map((letters) => letters * LETTER - width))),
  };
}

/** Where a line from the center of a box to a point leaves the box. */
function borderPoint(box: Box, towards: { x: number; y: number }) {
  const dx = towards.x - box.x;
  const dy = towards.y - box.y;
  if (dx === 0 && dy === 0) return { x: box.x, y: box.y };
  const part = Math.min(box.width / 2 / Math.abs(dx || 1e-9), box.height / 2 / Math.abs(dy || 1e-9));
  return { x: box.x + dx * part, y: box.y + dy * part };
}

/** Draws all linked lists and trees that a variable can reach at this step. */
export function NodeDrawing({ recording, index }: { recording: Recording; index: number }) {
  const scrollBox = useRef<HTMLDivElement>(null);
  const plans = useMemo(() => planNodes(recording), [recording]);
  const plan = plans[index];
  const old = index > 0 ? plans[index - 1] : null;
  const before = new Map(old?.nodes.map((node) => [node.number, node]));

  const { width, height, listGap } = useMemo(() => sizesFor(plans), [plans]);
  const columnGap = plan?.isList ? listGap : 14;
  const rowGap = plan?.isList ? 34 : 24;

  function boxOf(node: number): Box {
    const { column, row } = plan!.places.get(node)!;
    return {
      x: column * (width + columnGap) + width / 2 + 12,
      y: row * (height + rowGap + LABEL_SPACE) + LABEL_SPACE + height / 2,
      width,
      height,
    };
  }

  // In a large drawing, show the node of the pointer that moved last.
  const focus = plan && plan.moved !== null ? boxOf(plan.moved) : null;
  const focusX = focus?.x;
  const focusY = focus?.y;
  useEffect(() => {
    const box = scrollBox.current;
    if (box === null || focusX === undefined || focusY === undefined) return;
    box.scrollTo(focusX - box.clientWidth / 2, focusY - box.clientHeight / 2);
  }, [focusX, focusY]);

  if (plan === null) return null;
  const places = [...plan.places.values()];
  const right = Math.max(...places.map((place) => place.column));
  const bottom = Math.max(...places.map((place) => place.row));
  const hasCurves = plan.edges.some((edge) => isCurved(edge));

  /** Neighbours are connected by a straight line. Other lines go around the boxes between them. */
  function isCurved(edge: Edge): boolean {
    if (!plan!.isList) return edge.isExtra;
    const from = plan!.places.get(edge.from)!;
    const to = plan!.places.get(edge.to)!;
    return from.row === to.row && Math.abs(to.column - from.column) !== 1;
  }

  function path(edge: Edge): string {
    const from = boxOf(edge.from);
    const to = boxOf(edge.to);
    if (edge.from === edge.to) {
      const x = from.x + width / 2;
      return `M ${x} ${from.y - 8} C ${x + 30} ${from.y - 24}, ${x + 30} ${from.y + 24}, ${x} ${from.y + 8}`;
    }
    const middle = { x: (from.x + to.x) / 2, y: (from.y + to.y) / 2 };
    if (isCurved(edge)) {
      if (plan!.isList) middle.y += height + 14;
      else middle.x += from.x === to.x ? width : (to.x - from.x) / 3;
    }
    const start = borderPoint(from, middle);
    const end = borderPoint(to, middle);
    return `M ${start.x} ${start.y} Q ${middle.x} ${middle.y} ${end.x} ${end.y}`;
  }

  return (
    <>
      <div className="tree-scroll" ref={scrollBox}>
        <svg
          width={right * (width + columnGap) + width + (plan.isList ? 56 : 48)}
          height={(bottom + 1) * (height + rowGap + LABEL_SPACE) - rowGap + (hasCurves ? 34 : 18)}
          role="img"
          aria-label={`${plan.nodes.length} linked nodes`}
        >
          <defs>
            {["edge-end", "edge-end-changed"].map((id) => (
              <marker
                key={id}
                id={id}
                viewBox="0 0 8 8"
                refX={7.5}
                refY={4}
                markerWidth={8}
                markerHeight={8}
                markerUnits="userSpaceOnUse"
                orient="auto-start-reverse"
              >
                <path d="M 0 0 L 8 4 L 0 8 z" />
              </marker>
            ))}
          </defs>
          {plan.edges.map((edge) => {
            const oldField = before.get(edge.from)?.fields.find((field) => field.name === edge.field);
            const changed = oldField?.value !== `#${edge.to}`;
            const arrow = `url(#${changed ? "edge-end-changed" : "edge-end"})`;
            const position = /\[(.+)\]$/.exec(edge.field)?.[1]; // children[2] or next['c']
            const from = boxOf(edge.from);
            const to = boxOf(edge.to);
            return (
              <g key={`${edge.from} ${edge.field}`}>
                <path
                  className={`edge ${changed ? "changed" : ""} ${edge.isExtra ? "extra" : ""}`}
                  d={path(edge)}
                  markerEnd={arrow}
                  markerStart={edge.isDouble ? arrow : undefined}
                >
                  <title>{edge.field}</title>
                </path>
                {position && (
                  <text className="edge-label" x={from.x + (to.x - from.x) * 0.4} y={from.y + (to.y - from.y) * 0.4 + 4}>
                    {position}
                  </text>
                )}
              </g>
            );
          })}
          {plan.nodes.map((node) => {
            const box = boxOf(node.number);
            const left = box.x - width / 2;
            const top = box.y - height / 2;
            const texts = valueLines(node);
            const oldNode = before.get(node.number);
            const changed = !oldNode || valueLines(oldNode).join() !== texts.join();
            const { running, waiting } = labelsOf(plan, node.number);
            const endsHere =
              plan.isList && node.fields.some((f) => f.value === "nullptr" && !isBackField(f));
            // On the right, or below if there is another node.
            const { column, row } = plan.places.get(node.number)!;
            const isFree = !places.some((place) => place.row === row && place.column === column + 1);
            return (
              <g key={node.number} className={changed ? "node changed" : "node"}>
                <title>
                  {`${node.type} #${node.number}\n`}
                  {node.fields.map((field) => `${field.name}: ${field.value}`).join("\n")}
                </title>
                <rect
                  className={running ? "pointed" : ""}
                  x={left}
                  y={top}
                  width={width}
                  height={height}
                  rx={6}
                />
                {texts.map((text, i) => (
                  <text key={i} x={box.x} y={top + LINE * (i + 1)}>
                    {text}
                  </text>
                ))}
                <text className="node-number" x={box.x} y={top + height - 5}>
                  #{node.number}
                </text>
                <text className="node-label" x={left} y={top - 6}>
                  {running && <tspan>{running} ↓</tspan>}
                  {waiting && <tspan className="waiting">{(running && " ") + waiting}</tspan>}
                </text>
                {endsHere && (
                  <text
                    className="node-null"
                    x={isFree ? left + width + 5 : box.x - 15}
                    y={isFree ? box.y + 4 : top + height + 13}
                  >
                    null
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      </div>
      {plan.hasHiddenNodes && <p className="muted">There are more nodes. At most {MAX_NODES} are shown.</p>}
    </>
  );
}
