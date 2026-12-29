import { useMemo } from "react";
import type { Step } from "./api";
import { ArrayDrawing } from "./ArrayDrawing";
import type { GraphPlan } from "./graph";
import { type ShownVariable, shortType, valueText, variablesAt } from "./recording";
import { findIndexUses, readable, shapeOf } from "./shapes";

type Props = {
  code: string;
  steps: Step[];
  index: number;
  isOlderCall?: boolean;
  graphs?: GraphPlan[]; // these are drawn as graphs, so not here
  grids?: GraphPlan[]; // these are drawn here, and could be graphs
  onShowGraph?: (name: string) => void;
};

/** All variables of one step. Arrays are drawn and come first, everything else is a small card. */
export function VariableList(props: Props) {
  const { code, steps, index, isOlderCall = false, graphs = [], grids = [], onShowGraph } = props;
  const uses = useMemo(() => findIndexUses(code), [code]);
  let now = variablesAt(steps, index);
  if (isOlderCall) {
    // Global variables are shown with the running call. And nothing has just changed here.
    now = now
      .filter((variable) => variable.scope === "local")
      .map((variable) => ({ ...variable, changed: false, before: undefined }));
  }
  const isGraph = (name: string) => graphs.some((graph) => graph.name === name);
  const variables = now
    .filter(({ name }) => !isGraph(name))
    .map((variable) => ({
      ...variable,
      shape: shapeOf(withoutUnusedItems(variable, graphs), variable.before, now, uses),
    }));
  if (variables.length === 0) return <p className="muted">None yet.</p>;

  const drawnFirst = [
    ...variables.filter((variable) => variable.shape !== null),
    ...variables.filter((variable) => variable.shape === null),
  ];
  return (
    <dl className="variables">
      {drawnFirst.map(({ name, type, scope, value, changed, shape }) => (
        <div key={name} className={`${changed ? "changed" : ""} ${shape ? "drawn" : ""}`}>
          <dt>
            <strong>{name}</strong> {shortType(type)}
            {scope === "global" && ", global"}
            {changed && <span className="changed-label">changed</span>}
          </dt>
          {grids.some((grid) => grid.name === name) && (
            <button type="button" className="link" onClick={() => onShowGraph?.(name)}>
              Show as graph
            </button>
          )}
          <dd>{shape ? <ArrayDrawing shape={shape} /> : readable(valueText(value))}</dd>
        </div>
      ))}
    </dl>
  );
}

/** bool visited[200005] next to a graph with 5 nodes: the items after the last node say nothing. */
function withoutUnusedItems(variable: ShownVariable, graphs: GraphPlan[]): ShownVariable {
  const { name, value } = variable;
  const graph = graphs.find((plan) => plan.marker === name || plan.nodeArrays.includes(name));
  if (graph === undefined || typeof value === "string" || value.length === value.items.length) {
    return variable;
  }
  const items = value.items.slice(0, graph.nodes[graph.nodes.length - 1] + 1);
  return { ...variable, value: { ...value, items } };
}
