import { type KeyboardEvent, useEffect, useRef } from "react";
import type { Recording } from "./api";
import { outputAt, shortType, valueText, variablesAt } from "./recording";

type Props = { recording: Recording; index: number; onMove: (index: number) => void };

/** The controls, the variables and the output of one step. */
export function Replay({ recording, index, onMove }: Props) {
  const { steps } = recording;
  const last = steps.length - 1;
  const step = steps[index];
  const slider = useRef<HTMLInputElement>(null);

  // After a run, the arrow keys work at once.
  useEffect(() => slider.current?.focus({ preventScroll: true }), [recording]);

  function move(to: number) {
    onMove(Math.min(Math.max(to, 0), last));
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault(); // the slider would move a second time
    move(event.key === "ArrowLeft" ? index - 1 : index + 1);
  }

  return (
    <div className="replay" onKeyDown={onKeyDown}>
      <section className="card">
        <h2>
          Step {index + 1} of {steps.length}
        </h2>
        <p className="muted">
          {index === last ? lastStepText(recording) : `Line ${step.line} runs next.`}
          {step.function !== "main" && ` You are in ${step.function ?? "a function"}.`}
        </p>
        <input
          ref={slider}
          type="range"
          aria-label="Step"
          min={1}
          max={steps.length}
          value={index + 1}
          onChange={(event) => move(Number(event.target.value) - 1)}
        />
        <div className="actions">
          <button type="button" aria-disabled={index === 0} onClick={() => move(0)}>
            First
          </button>
          <button type="button" aria-disabled={index === 0} onClick={() => move(index - 1)}>
            Back
          </button>
          <button type="button" aria-disabled={index === last} onClick={() => move(index + 1)}>
            Next
          </button>
          <button type="button" aria-disabled={index === last} onClick={() => move(last)}>
            Last
          </button>
        </div>
      </section>
      <section className="card">
        <h2>Variables</h2>
        <Variables recording={recording} index={index} />
      </section>
      <section className="card">
        <h2>Output</h2>
        <pre className="program-text">{outputAt(recording, index) || "Nothing printed yet."}</pre>
      </section>
    </div>
  );
}

function lastStepText(recording: Recording): string {
  // Any other ending is explained above the controls during the whole replay.
  return recording.status === "finished" ? recording.message : "This is the last recorded step.";
}

function Variables({ recording, index }: { recording: Recording; index: number }) {
  const variables = variablesAt(recording.steps, index);
  if (variables.length === 0) return <p className="muted">None yet.</p>;
  return (
    <dl className="variables">
      {variables.map((variable) => (
        <div key={variable.name} className={variable.changed ? "changed" : ""}>
          <dt>
            <strong>{variable.name}</strong> {shortType(variable.type)}
            {variable.scope === "global" && ", global"}
            {variable.changed && <span className="changed-label">changed</span>}
          </dt>
          <dd>{valueText(variable.value)}</dd>
        </div>
      ))}
    </dl>
  );
}
