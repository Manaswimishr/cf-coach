import { type KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";
import type { Recording } from "./api";
import { CallStack } from "./CallStack";
import { CallTree } from "./CallTree";
import { callLabel, MAX_DRAWN_CALLS } from "./calls";
import { GraphDrawing } from "./GraphDrawing";
import { type GraphPlan, planGraphs } from "./graph";
import { NodeDrawing } from "./NodeDrawing";
import { outputAt } from "./recording";
import { VariableList } from "./VariableList";

type Props = {
  code: string; // the code that was recorded
  recording: Recording;
  index: number;
  onMove: (index: number) => void;
};

const SPEEDS = [
  { name: "Slow", milliseconds: 1500 },
  { name: "Normal", milliseconds: 700 },
  { name: "Fast", milliseconds: 250 },
];

/** The controls, the variables and the output of one step. */
export function Replay({ code, recording, index, onMove }: Props) {
  const { calls, steps } = recording;
  const last = steps.length - 1;
  const step = steps[index];
  const slider = useRef<HTMLInputElement>(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(700);

  // An adjacency list is drawn as a graph if its name looks like one, or if the user wants it.
  const [choices, setChoices] = useState<Record<string, "graph" | "grid">>({});
  const plans = useMemo(() => planGraphs(recording, code), [recording, code]);
  const isGraph = (plan: GraphPlan) =>
    (choices[plan.name] ?? (plan.looksLikeGraph ? "graph" : "grid")) === "graph";
  const graphs = plans.filter(isGraph);
  const isKnown = (plan: GraphPlan) => step.variables.some(({ name }) => name === plan.name);
  // If the running function knows none of them, keep the first one instead of an empty space.
  const shownGraphs = graphs.some(isKnown) ? graphs.filter(isKnown) : graphs.slice(0, 1);

  // After a run, the arrow keys work at once.
  useEffect(() => {
    setPlaying(false);
    slider.current?.focus({ preventScroll: true });
  }, [recording]);

  // Playing: wait, then go one step. The new step starts this again, until the last one.
  useEffect(() => {
    if (!playing) return;
    if (index === last) {
      setPlaying(false);
      return;
    }
    const timer = setTimeout(() => onMove(index + 1), speed);
    return () => clearTimeout(timer);
  }, [playing, index, last, speed, onMove]);

  /** A step that the user chose. It stops the playing. */
  function move(to: number) {
    setPlaying(false);
    onMove(Math.min(Math.max(to, 0), last));
  }

  function togglePlaying() {
    if (!playing && index === last) onMove(0); // play it again
    setPlaying(!playing);
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    if (event.target instanceof HTMLSelectElement) return; // the arrow keys choose the speed there
    event.preventDefault(); // the slider would move a second time
    move(event.key === "ArrowLeft" ? index - 1 : index + 1);
  }

  return (
    <div className="replay" onKeyDown={onKeyDown}>
      <section className="card controls">
        <h2>
          Step {index + 1} of {steps.length}
        </h2>
        <p className="muted">
          {index === last ? lastStepText(recording) : `Line ${step.line} runs next.`}
          {step.call !== 0 && ` You are in ${callLabel(calls[step.call])}.`}
        </p>
        <code className="next-line">{code.split("\n")[step.line - 1]?.trim()}</code>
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
          <button type="button" className="play" disabled={last === 0} onClick={togglePlaying}>
            {playing ? "Pause" : "Play"}
          </button>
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
          <select
            aria-label="Speed"
            value={speed}
            onChange={(event) => setSpeed(Number(event.target.value))}
          >
            {SPEEDS.map(({ name, milliseconds }) => (
              <option key={name} value={milliseconds}>
                {name}
              </option>
            ))}
          </select>
        </div>
      </section>
      {shownGraphs.map((plan) => (
        <section className="card" key={plan.name}>
          <div className="graph-title">
            <h2>Graph {plan.name}</h2>
            <button
              type="button"
              className="link"
              onClick={() => setChoices({ ...choices, [plan.name]: "grid" })}
            >
              Show as grid
            </button>
          </div>
          <GraphDrawing plan={plan} recording={recording} index={index} />
        </section>
      ))}
      {steps.some((other) => other.nodes.length > 0) && (
        <section className="card">
          <h2>Linked nodes</h2>
          <NodeDrawing recording={recording} index={index} />
        </section>
      )}
      {calls.length > 1 && calls.length <= MAX_DRAWN_CALLS && (
        <section className="card">
          <h2>Call tree</h2>
          <CallTree recording={recording} index={index} />
        </section>
      )}
      <section className="card">
        <h2>Variables{calls.length > 1 && ` of ${callLabel(calls[step.call])}`}</h2>
        <VariableList
          code={code}
          steps={steps}
          index={index}
          graphs={graphs}
          grids={plans.filter((plan) => !isGraph(plan))}
          onShowGraph={(name) => setChoices({ ...choices, [name]: "graph" })}
        />
      </section>
      {calls.length > 1 && (
        <section className="card">
          <h2>Call stack</h2>
          {calls.length > MAX_DRAWN_CALLS && (
            <p className="muted">
              This run has {calls.length} calls, too many to draw as a tree. This is the path from
              the running call back to main.
            </p>
          )}
          <CallStack code={code} recording={recording} index={index} />
        </section>
      )}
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
