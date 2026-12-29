import { useEffect, useRef } from "react";
import type { Recording } from "./api";
import { ArrowHeads, arrowHead } from "./ArrowHeads";
import {
  type GraphEdge,
  type GraphPlan,
  graphAt,
  LINE_HEIGHT,
  NODE_RADIUS,
  type Place,
  shortNumber,
} from "./graph";
import { readable } from "./shapes";

type Props = { plan: GraphPlan; recording: Recording; index: number };

/** Draws an adjacency list as circles and lines. The circles stay at their places. */
export function GraphDrawing({ plan, recording, index }: Props) {
  const scrollBox = useRef<HTMLDivElement>(null);
  const state = graphAt(plan, recording, index);

  // In a large drawing, show the node that the program looks at.
  const current = state?.pointers.find((p) => p.isRunning && plan.lookups.includes(p.name));
  const focus = current && plan.places.get(current.node);
  useEffect(() => {
    const box = scrollBox.current;
    if (box === null || focus === undefined) return;
    box.scrollTo(focus.x - box.clientWidth / 2, focus.y - box.clientHeight / 2);
  }, [focus]);

  if (state === null) return <p className="muted">It does not exist yet.</p>;
  return (
    <>
      <div className="tree-scroll" ref={scrollBox}>
        <svg width={plan.width} height={plan.height} role="img" aria-label={`Graph ${plan.name}`}>
          <ArrowHeads />
          {state.edges.map((edge) => (
            <EdgeLine key={`${edge.from} ${edge.to}`} edge={edge} plan={plan} />
          ))}
          {plan.nodes.map((node) => {
            const { x, y, values: side } = plan.places.get(node)!;
            const { isMarked, values } = state.states.get(node)!;
            const here = state.pointers.filter((pointer) => pointer.node === node);
            const running = [...new Set(here.filter((p) => p.isRunning).map((p) => p.name))];
            const isCurrent = running.some((name) => plan.lookups.includes(name));
            const waiting = here.length > running.length;
            const className = [
              "graph-node",
              isMarked && "marked",
              waiting && "waiting",
              running.length > 0 && "pointed",
              isCurrent && "current",
            ];
            return (
              <g key={node} className={className.filter(Boolean).join(" ")}>
                <circle cx={x} cy={y} r={NODE_RADIUS} />
                <text x={x} y={y + 4.5} textAnchor="middle">
                  {node}
                </text>
                {running.length > 0 && (
                  <text
                    className="graph-label"
                    x={x}
                    y={y - NODE_RADIUS - 6 - (side === "above" ? values.length * LINE_HEIGHT : 0)}
                    textAnchor="middle"
                  >
                    {running.join(", ")} ↓
                  </text>
                )}
                {values.map(({ name, value, changed }, i) => (
                  <text
                    key={name}
                    className={changed ? "graph-value changed" : "graph-value"}
                    {...textPosition(plan.places.get(node)!, i, values.length)}
                  >
                    <title>{`${name}[${node}] = ${value}`}</title>
                    {name}: {shortNumber(readable(value))}
                  </text>
                ))}
              </g>
            );
          })}
        </svg>
      </div>
      {plan.marker && (
        <p className="muted">
          <span className="marked-sample" /> {plan.marker} is set.
        </p>
      )}
      {plan.hasHiddenNodes && <p className="muted">Only the first {plan.nodes.length} nodes are shown.</p>}
      {state.step < index && (
        <p className="muted">
          The running function does not know {plan.name}. This is step {state.step + 1}, so it may be
          out of date.
        </p>
      )}
    </>
  );
}

/** Where the value number `i` of a node is written. */
function textPosition({ x, y, values }: Place, i: number, count: number) {
  switch (values) {
    case "above":
      return { x, y: y - NODE_RADIUS - 5 - LINE_HEIGHT * (count - 1 - i), textAnchor: "middle" as const };
    case "below":
      return { x, y: y + NODE_RADIUS + LINE_HEIGHT * (i + 1), textAnchor: "middle" as const };
    default: {
      const middle = y + 4 + LINE_HEIGHT * (i - (count - 1) / 2);
      return values === "left"
        ? { x: x - NODE_RADIUS - 5, y: middle, textAnchor: "end" as const }
        : { x: x + NODE_RADIUS + 5, y: middle, textAnchor: "start" as const };
    }
  }
}

function EdgeLine({ edge, plan }: { edge: GraphEdge; plan: GraphPlan }) {
  const from = plan.places.get(edge.from)!;
  const to = plan.places.get(edge.to)!;
  const { path, label } = edge.from === edge.to ? loopAt(from) : lineBetween(from, to, edge.kind);
  return (
    <g>
      <path
        className={edge.isActive ? "edge changed" : "edge"}
        d={path}
        markerEnd={edge.kind === "line" ? undefined : arrowHead(edge.isActive)}
      />
      {edge.weight && (
        <text className="edge-label" x={label.x} y={label.y + 4}>
          {edge.weight}
        </text>
      )}
    </g>
  );
}

type Point = { x: number; y: number };

/** From border to border. A curved arrow keeps to its side, so that the way back has space. */
function lineBetween(from: Point, to: Point, kind: GraphEdge["kind"]) {
  const length = Math.hypot(to.x - from.x, to.y - from.y);
  const along = { x: (to.x - from.x) / length, y: (to.y - from.y) / length };
  const bend = kind === "curved arrow" ? 18 : 0;
  const side = { x: -along.y * bend, y: along.x * bend };
  const start = { x: from.x + along.x * NODE_RADIUS + side.x / 3, y: from.y + along.y * NODE_RADIUS + side.y / 3 };
  const end = { x: to.x - along.x * NODE_RADIUS + side.x / 3, y: to.y - along.y * NODE_RADIUS + side.y / 3 };
  const middle = { x: (from.x + to.x) / 2 + side.x, y: (from.y + to.y) / 2 + side.y };
  return { path: `M ${start.x} ${start.y} Q ${middle.x} ${middle.y} ${end.x} ${end.y}`, label: middle };
}

/** An edge from a node to itself. */
function loopAt({ x, y }: Point) {
  const right = x + NODE_RADIUS - 2;
  return {
    path: `M ${right} ${y - 7} C ${right + 24} ${y - 22}, ${right + 24} ${y + 22}, ${right} ${y + 7}`,
    label: { x: right + 20, y },
  };
}
