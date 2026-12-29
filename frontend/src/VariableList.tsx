import { useMemo } from "react";
import type { Step } from "./api";
import { ArrayDrawing } from "./ArrayDrawing";
import { shortType, valueText, variablesAt } from "./recording";
import { findIndexUses, readable, shapeOf } from "./shapes";

type Props = { code: string; steps: Step[]; index: number };

/** All variables of one step. Arrays are drawn and come first, everything else is a small card. */
export function VariableList({ code, steps, index }: Props) {
  const uses = useMemo(() => findIndexUses(code), [code]);
  const variables = variablesAt(steps, index).map((variable, _, all) => ({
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
