import { type FormEvent, useState } from "react";
import { fetchProfile, type Profile } from "./api";
import { RatingChart } from "./RatingChart";
import { SummaryCards } from "./SummaryCards";
import { SystemStatus } from "./SystemStatus";
import { Topics } from "./Topics";

type State =
  | { kind: "start" }
  | { kind: "loading"; handle: string }
  | { kind: "loaded"; profile: Profile }
  | { kind: "error"; message: string };

export default function App() {
  const [input, setInput] = useState("");
  const [state, setState] = useState<State>({ kind: "start" });

  async function search(event: FormEvent) {
    event.preventDefault(); // the browser would reload the page
    const handle = input.trim();
    if (handle === "") return;
    setState({ kind: "loading", handle });
    try {
      setState({ kind: "loaded", profile: await fetchProfile(handle) });
    } catch (error) {
      setState({ kind: "error", message: (error as Error).message });
    }
  }

  return (
    <main>
      <h1>CF Coach</h1>
      <form onSubmit={search}>
        <label htmlFor="handle">Codeforces handle</label>
        <div className="search">
          <input
            id="handle"
            value={input}
            onChange={(event) => setInput(event.target.value)}
            placeholder="for example tourist"
            autoCapitalize="none"
            autoComplete="off"
            spellCheck={false}
          />
          {/* Disabled while loading, so an old answer can never replace a newer one. */}
          <button disabled={state.kind === "loading"}>Show profile</button>
        </div>
      </form>

      <div aria-live="polite">
        {state.kind === "start" && (
          <p className="muted">Enter a handle to see strong and weak topics.</p>
        )}
        {state.kind === "loading" && (
          <p className="muted">
            Loading {state.handle}… A new user takes about 10 seconds, because we ask Codeforces for
            their full history.
          </p>
        )}
        {state.kind === "error" && (
          <p className="error" role="alert">
            {state.message}
          </p>
        )}
      </div>

      {state.kind === "loaded" && (
        <>
          <SummaryCards summary={state.profile.summary} />
          <RatingChart history={state.profile.ratingHistory} />
          <Topics topics={state.profile.topics} rated={state.profile.summary.rating !== null} />
        </>
      )}
      <SystemStatus />
    </main>
  );
}
