import { useMemo } from "react";
import type { Step } from "./api";
import { ArrayDrawing } from "./ArrayDrawing";
import { shortType, valueText, variablesAt } from "./recording";
import { findIndexUses, readable, shapeOf } from "./shapes";

type Props = { code: string; steps: Step[]; index: number; isOlderCall?: boolean };

/** All variables of one step. Arrays are drawn and come first, everything else is a small card. */
export function VariableList({ code, steps, index, isOlderCall = false }: Props) {
  const uses = useMemo(() => findIndexUses(code), [code]);
  let now = variablesAt(steps, index);
  if (isOlderCall) {
    // Global variables are shown with the running call. And nothing has just changed here.
    now = now
      .filter((variable) => variable.scope === "local")
      .map((variable) => ({ ...variable, changed: false, before: undefined }));
  }
  const variables = now.map((variable, _, all) => ({
    ...variable,
    shape: shapeOf(variable, variable.before, all, uses),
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
          <dd>{shape ? <ArrayDrawing shape={shape} /> : readable(valueText(value))}</dd>
        </div>
      ))}
    </dl>
  );
}
