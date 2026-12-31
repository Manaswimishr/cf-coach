import { type FormEvent, useEffect, useRef, useState } from "react";
import { AccountBar } from "./AccountBar";
import { ActivityCard } from "./ActivityCard";
import { ApiError, fetchMe, fetchProfile, type Me, type Profile } from "./api";
import { DifficultyChart } from "./DifficultyChart";
import { Privacy } from "./Privacy";
import { PrivatePart } from "./PrivatePart";
import { RatingChart } from "./RatingChart";
import { Recommendations } from "./Recommendations";
import { clearHandle, loadHandle, saveHandle } from "./rememberedHandle";
import { Revisit } from "./Revisit";
import { SignInLinks, takeSignInResult } from "./SignIn";
import { SummaryCards } from "./SummaryCards";
import { SystemStatus } from "./SystemStatus";
import { Topics } from "./Topics";
import { Verdicts } from "./Verdicts";
import { Visualizer } from "./Visualizer";

type State =
  | { kind: "start" }
  | { kind: "loading"; handle: string }
  | { kind: "loaded"; profile: Profile }
  // `empty`: a handle that exists but has no submissions. Its owner can still verify it and gets a
  // list of problems to start with.
  | { kind: "error"; message: string; empty: string | null };

type Page = "profile" | "visualizer" | "privacy";

/** The page is in the address, so that a reload and the Back button work. */
function readPage(): Page {
  const name = window.location.hash.slice(1);
  return name === "visualizer" || name === "privacy" ? name : "profile";
}

// Read once, when the page opens.
const arrival = takeSignInResult();

export default function App() {
  const [me, setMe] = useState<Me | null>(null); // null: not known yet
  const hasVisualizer = me === null || me.visualizer; // some places cannot run it, such as Vercel
  const [signInResult, setSignInResult] = useState(arrival.message);
  const [remembered, setRemembered] = useState(loadHandle);
  const firstHandle = arrival.handle || remembered; // the one that was just verified comes first
  const [input, setInput] = useState(firstHandle);
  const [state, setState] = useState<State>({ kind: "start" });
  const [page, setPage] = useState(readPage);
  // Every search gets a number. An answer is ignored if a newer search or "Forget" came after it.
  const latestRequest = useRef(0);

  async function show(handle: string) {
    const request = ++latestRequest.current;
    setState({ kind: "loading", handle });
    try {
      // Ask every time who is signed in: the session may have ended since the last search.
      const visitor = await fetchMe();
      if (request !== latestRequest.current) return;
      setMe(visitor);
      const isOwner = visitor.account?.handle?.toLowerCase() === handle.toLowerCase();
      const profile = await fetchProfile(handle, isOwner);
      if (request !== latestRequest.current) return;
      setState({ kind: "loaded", profile });
      // Remember only handles that exist, in their official spelling.
      saveHandle(profile.summary.handle);
      setRemembered(profile.summary.handle);
    } catch (error) {
      if (request !== latestRequest.current) return;
      const isEmpty = error instanceof ApiError && error.code === "no_submissions";
      const empty = isEmpty ? handle : null;
      setState({ kind: "error", message: (error as Error).message, empty });
    }
  }

  // Once, when the page opens: show the remembered user, or the visitor's own handle.
  useEffect(() => {
    if (firstHandle !== "") {
      void show(firstHandle);
      return;
    }
    fetchMe()
      .then((visitor) => {
        setMe(visitor);
        // Not if the visitor has already searched for somebody.
        const own = visitor.account?.handle;
        if (own && latestRequest.current === 0) {
          setInput(own);
          void show(own);
        }
      })
      .catch(() => {}); // the line at the bottom says that the backend is not running
  }, []);

  useEffect(() => {
    const onChange = () => setPage(readPage());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  /** After signing out, verifying or deleting: load the same page again with the new rights. */
  function reload() {
    setSignInResult("");
    if (state.kind === "loaded") void show(state.profile.summary.handle);
    else if (state.kind === "error" && state.empty) void show(state.empty);
    else fetchMe().then(setMe, () => setMe(null));
  }

  function search(event: FormEvent) {
    event.preventDefault(); // the browser would reload the page
    const handle = input.trim();
    if (handle === "") return;
    window.location.hash = ""; // the profile is on the other page
    void show(handle);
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
          <nav>
            <a href="#" aria-current={page === "profile" ? "page" : undefined}>
              Profile
            </a>
            {hasVisualizer && (
              <a href="#visualizer" aria-current={page === "visualizer" ? "page" : undefined}>
                Visualizer
              </a>
            )}
          </nav>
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
        {me && <AccountBar me={me} onChange={reload} />}
        {signInResult !== "" && (
          <p className="notice" role="status">
            {signInResult}
          </p>
        )}
        {/* Both pages stay alive while the other one is shown, so that no code or search is lost. */}
        <div hidden={page !== "visualizer"}>
          <VisualizerPage me={me} opened={page === "visualizer"} />
        </div>
        {page === "privacy" && <Privacy hasVisualizer={hasVisualizer} />}
        <div hidden={page !== "profile"}>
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
                  Enter a Codeforces handle to see its rating history and solved problems.
                  {hasVisualizer && (
                    <>
                      {" "}
                      Or watch your C++ code run in the <a href="#visualizer">visualizer</a>.
                    </>
                  )}{" "}
                  To get recommendations for your Codeforces handle, sign in here and verify that the
                  handle is yours.
                </p>
                {me?.account === null && <SignInLinks providers={me.providers} />}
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

          {me && state.kind === "error" && state.empty !== null && (
            <div className="below-error">
              {me.account?.handle?.toLowerCase() === state.empty.toLowerCase() ? (
                <Recommendations key={state.empty} handle={state.empty} />
              ) : (
                <PrivatePart handle={state.empty} me={me} onChange={reload} />
              )}
            </div>
          )}
          {me && state.kind === "loaded" && (
            <Dashboard profile={state.profile} me={me} onChange={reload} />
          )}
        </div>
        <SystemStatus />
      </main>
    </>
  );
}

/** The visualizer is for everybody. It starts loading when it is opened for the first time. */
function VisualizerPage({ me, opened }: { me: Me | null; opened: boolean }) {
  const [wasOpened, setWasOpened] = useState(opened);
  if (opened && !wasOpened) setWasOpened(true);
  if (!wasOpened) return null;
  if (me?.visualizer === false) {
    return (
      <div className="message">
        <h2>The visualizer is not available on this site</h2>
        <p>
          You can use it on your own computer. The{" "}
          <a href="https://github.com/Manaswimishr/cf-coach#readme">project page</a> explains how.
        </p>
      </div>
    );
  }
  return <Visualizer />;
}

type DashboardProps = { profile: Profile; me: Me; onChange: () => void };

function Dashboard({ profile, me, onChange }: DashboardProps) {
  const { summary, ratingHistory, breakdown, own } = profile;
  const { handle } = summary;
  if (own === null) {
    return (
      <div className="dashboard">
        <SummaryCards summary={summary} details={null} />
        <RatingChart history={ratingHistory} />
        <PrivatePart key={handle} handle={handle} me={me} onChange={onChange} />
        <DifficultyChart breakdown={breakdown} />
      </div>
    );
  }
  return (
    <div className="dashboard">
      <SummaryCards summary={summary} details={own.details} />
      {/* These two load on their own. The key starts them fresh for another user. */}
      <Recommendations key={`problems ${handle}`} handle={handle} />
      <Revisit key={`revisit ${handle}`} handle={handle} />
      <ActivityCard activity={own.activity} />
      <RatingChart history={ratingHistory} />
      <Verdicts verdicts={own.details.verdicts} />
      <DifficultyChart breakdown={breakdown} />
      <Topics topics={own.topics} rated={summary.rating !== null} />
    </div>
  );
}
