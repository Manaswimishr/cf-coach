import { useEffect, useState } from "react";
import { fetchHealth, type Health } from "./api";

type State =
  | { kind: "loading" }
  | { kind: "loaded"; health: Health }
  | { kind: "error" };

export default function App() {
  const [state, setState] = useState<State>({ kind: "loading" });

  async function check() {
    setState({ kind: "loading" });
    try {
      setState({ kind: "loaded", health: await fetchHealth() });
    } catch {
      setState({ kind: "error" });
    }
  }

  useEffect(() => {
    void check();
  }, []);

  return (
    <main>
      <h1>CF Coach</h1>
      <section aria-live="polite">
        <h2>System status</h2>
        {state.kind === "loading" && <p>Checking…</p>}
        {state.kind === "error" && (
          <p className="bad">Backend: not reachable. Is it running on port 8000?</p>
        )}
        {state.kind === "loaded" && (
          <>
            <p className="good">Backend: running</p>
            {state.health.database === "ok" ? (
              <p className="good">Database: connected</p>
            ) : (
              <p className="bad">Database: not reachable. Is Docker running?</p>
            )}
          </>
        )}
      </section>
      <button onClick={check} disabled={state.kind === "loading"}>
        Check again
      </button>
    </main>
  );
}
