import { useState } from "react";
import type { Recording } from "./api";
import { callLabel, lastStepOf, openCalls } from "./calls";
import { VariableList } from "./VariableList";

const MAX_CARDS = 10;

/** One card per open call, the running one on top. A click on an older one shows its variables. */
export function CallStack(props: { code: string; recording: Recording; index: number }) {
  const { code, recording, index } = props;
  const { calls, steps } = recording;
  const [selected, setSelected] = useState<number | null>(null);
  const open = openCalls(recording, index);
  // In a very deep recursion: the newest calls and main.
  const shown = open.length > MAX_CARDS ? [...open.slice(0, MAX_CARDS - 1), 0] : open;
  const hidden = open.length - shown.length;

  return (
    <ol className="call-stack">
      {shown.map((call, position) => {
        const label = <strong>{callLabel(calls[call])}</strong>;
        if (position === 0) {
          return (
            <li key={call} className="running">
              {label} <span className="muted">running, its variables are above</span>
            </li>
          );
        }
        // While an inner call runs, nothing is recorded about the older ones.
        const step = lastStepOf(steps, call, index);
        return (
          <li key={call}>
            {hidden > 0 && call === 0 && <p className="muted">… {hidden} more calls …</p>}
            <button
              type="button"
              aria-expanded={selected === call}
              onClick={() => setSelected(selected === call ? null : call)}
            >
              {label}
              <span className="muted">waiting at line {steps[step].line}</span>
              <span className="outdated">Values from step {step + 1}, may be out of date</span>
            </button>
            {selected === call && (
              <VariableList code={code} steps={steps} index={step} isOlderCall />
            )}
          </li>
        );
      })}
    </ol>
  );
}
