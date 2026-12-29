import { lazy, Suspense, useMemo, useState } from "react";
import { type Recording, recordProgram } from "./api";
import { EXAMPLE_CODE, EXAMPLE_INPUT } from "./exampleProgram";
import { Replay } from "./Replay";
import { compilerErrors } from "./recording";

const CodeEditor = lazy(() => import("./CodeEditor"));

/** A finished run, together with the text that it belongs to. */
type Run = { code: string; input: string; recording: Recording };

/** Records a C++ program and replays it. The code stays in this page and is gone after a reload. */
export function Visualizer({ handle }: { handle: string }) {
  const [code, setCode] = useState(EXAMPLE_CODE);
  const [input, setInput] = useState(EXAMPLE_INPUT);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const [run, setRun] = useState<Run | null>(null);
  const [index, setIndex] = useState(0);

  const steps = run?.recording.steps ?? [];
  // The line numbers of a recording are wrong as soon as the code changes.
  const codeChanged = run !== null && run.code !== code;
  const inputChanged = run !== null && run.input !== input;
  const status = run?.recording.status;
  const errors = useMemo(
    () => (run?.recording.status === "compile_error" ? compilerErrors(run.recording.message) : []),
    [run],
  );

  async function start() {
    setRunning(true);
    setError("");
    try {
      const recording = await recordProgram(handle, code, input);
      setRun({ code, input, recording });
      setIndex(0);
    } catch (problem) {
      setError((problem as Error).message);
    }
    setRunning(false);
  }

  return (
    <div className="visualizer">
      <section className="card">
        <div className="visualizer-head">
          <h2>C++ code</h2>
          <button type="button" disabled={running} onClick={start}>
            {running ? "Running…" : "Run"}
          </button>
        </div>
        <div className="editor-box">
          <Suspense fallback={<p className="muted">Loading the editor…</p>}>
            <CodeEditor
              code={code}
              onChange={setCode}
              currentLine={codeChanged ? null : (steps[index]?.line ?? null)}
              crashed={status === "crashed" && index === steps.length - 1}
              errors={codeChanged ? NO_ERRORS : errors}
            />
          </Suspense>
        </div>
        <label>
          <h2>Input</h2>
          <textarea
            value={input}
            rows={3}
            spellCheck={false}
            onChange={(event) => setInput(event.target.value)}
          />
        </label>
        <p className="muted">
          The program runs in a locked container. Your code is not saved: it is gone after a reload.
        </p>
      </section>

      <div className="replay-side">
        <div aria-live="polite">
          {error !== "" && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          {running && <p className="notice">Compiling and recording. This takes a few seconds.</p>}
          {!running && (codeChanged || inputChanged) && (
            <p className="notice">
              You changed the {codeChanged ? "code" : "input"}. Press Run to record it again.
            </p>
          )}
          {/* Some limits are important to know from the start, not only at the last step. */}
          {run && steps.length > 0 && status !== "finished" && (
            <p className="notice">{run.recording.message}</p>
          )}
        </div>
        {run === null && !running && (
          <section className="card">
            <h2>Watch your program run</h2>
            <p className="muted">
              Press Run, then press Play, or move through the steps with the buttons, the slider
              or the left and right arrow keys. Write a[i] in your code to see an arrow from i to
              its box.
            </p>
          </section>
        )}
        {run && steps.length === 0 && (
          <section className="card">
            <h2>{status === "compile_error" ? "It does not compile" : "No steps recorded"}</h2>
            <pre className="program-text">{run.recording.message}</pre>
          </section>
        )}
        {run && steps.length > 0 && (
          <Replay code={run.code} recording={run.recording} index={index} onMove={setIndex} />
        )}
      </div>
    </div>
  );
}

const NO_ERRORS: never[] = []; // always the same list, so that the editor does not update for nothing
