import { type FormEvent, useEffect, useRef, useState } from "react";
import { ActivityCard } from "./ActivityCard";
import { fetchProfile, type Profile } from "./api";
import { DifficultyChart } from "./DifficultyChart";
import { RatingChart } from "./RatingChart";
import { clearHandle, loadHandle, saveHandle } from "./rememberedHandle";
import { SummaryCards } from "./SummaryCards";
import { SystemStatus } from "./SystemStatus";
import { Topics } from "./Topics";
import { Verdicts } from "./Verdicts";

type State =
  | { kind: "start" }
  | { kind: "loading"; handle: string }
  | { kind: "loaded"; profile: Profile }
  | { kind: "error"; message: string };

export default function App() {
  const [remembered, setRemembered] = useState(loadHandle);
  const [input, setInput] = useState(remembered);
  const [state, setState] = useState<State>({ kind: "start" });
  // Every search gets a number. An answer is ignored if a newer search or "Forget" came after it.
  const latestRequest = useRef(0);

  async function show(handle: string) {
    const request = ++latestRequest.current;
    setState({ kind: "loading", handle });
    try {
      const profile = await fetchProfile(handle);
      if (request !== latestRequest.current) return;
      setState({ kind: "loaded", profile });
      // Remember only handles that exist, in their official spelling.
      saveHandle(profile.summary.handle);
      setRemembered(profile.summary.handle);
    } catch (error) {
      if (request !== latestRequest.current) return;
      setState({ kind: "error", message: (error as Error).message });
    }
  }

  // Once, when the page opens: show the remembered user.
  useEffect(() => {
    if (remembered !== "") void show(remembered);
  }, []);

  function search(event: FormEvent) {
    event.preventDefault(); // the browser would reload the page
    const handle = input.trim();
    if (handle !== "") void show(handle);
  }

  function forget() {
    latestRequest.current++;
    clearHandle();
    setRemembered("");
    setInput("");
    setState({ kind: "start" });
  }

  return (
    <>
      <header className="top">
        <div className="top-inner">
          <h1>CF Coach</h1>
          <form onSubmit={search}>
            <input
              aria-label="Codeforces handle"
              value={input}
              onChange={(event) => setInput(event.target.value)}
              placeholder="Codeforces handle"
              autoCapitalize="none"
              autoComplete="off"
              spellCheck={false}
            />
            <button disabled={state.kind === "loading"}>Show</button>
          </form>
        </div>
      </header>

      <main>
        {remembered !== "" && (
          <p className="remembered">
            This browser remembers <strong>{remembered}</strong>.{" "}
            <button type="button" className="link" onClick={forget}>
              Forget
            </button>
          </p>
        )}
        <div aria-live="polite">
          {state.kind === "start" && (
            <div className="message">
              <h2>See where your practice stands</h2>
              <p>
                Enter a Codeforces handle to see your focus areas and strengths, daily activity
                and solved problems.
              </p>
            </div>
          )}
          {state.kind === "loading" && (
            <div className="message">
              <h2>Loading {state.handle}…</h2>
              <p>
                A user we have not seen today takes about 10 seconds, because we ask Codeforces for
                their full history.
              </p>
            </div>
          )}
          {state.kind === "error" && (
            <p className="error" role="alert">
              {state.message}
            </p>
          )}
        </div>

        {state.kind === "loaded" && <Dashboard profile={state.profile} />}
        <SystemStatus />
      </main>
    </>
  );
}

function Dashboard({ profile }: { profile: Profile }) {
  const { summary, topics, ratingHistory, activity, breakdown } = profile;
  return (
    <div className="dashboard">
      <SummaryCards summary={summary} />
      <ActivityCard activity={activity} />
      <RatingChart history={ratingHistory} />
      <Verdicts verdicts={breakdown.verdicts} />
      <DifficultyChart breakdown={breakdown} />
      <Topics topics={topics} rated={summary.rating !== null} />
    </div>
  );
}
