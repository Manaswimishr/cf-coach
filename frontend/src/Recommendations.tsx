import { useEffect, useState } from "react";
import { fetchRecommendations, type Recommendations as Data } from "./api";
import { EarlierRecommendations } from "./EarlierRecommendations";
import { ProblemInfo } from "./ProblemInfo";

const TABS = [
  { key: "for_you", title: "For you", about: "What the users most similar to you tried recently." },
  { key: "focus_areas", title: "Focus areas", about: "Practice for your lowest topics." },
  { key: "stretch", title: "Stretch", about: "100 to 300 above your rating." },
] as const;

export function Recommendations({ handle }: { handle: string }) {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<(typeof TABS)[number]["key"]>("for_you");

  useEffect(() => {
    let current = true; // false once the visitor has moved on to another user
    fetchRecommendations(handle)
      .then((answer) => current && setData(answer))
      .catch((problem: Error) => current && setError(problem.message));
    return () => {
      current = false;
    };
  }, [handle]);

  const tab = TABS.find(({ key }) => key === open)!;
  const list = data?.[open];
  return (
    <section className="card wide">
      <h2>Recommended problems</h2>
      <div className="tabs">
        {TABS.map(({ key, title }) => (
          <button key={key} type="button" aria-pressed={key === open} onClick={() => setOpen(key)}>
            {title}
          </button>
        ))}
      </div>
      {error !== "" && <p role="alert">{error}</p>}
      {error === "" && !list && <p className="muted">Finding problems…</p>}
      {data && list && (
        <>
          <p className="muted">{open === "for_you" && data.note ? data.note : tab.about}</p>
          {list.problems.some((item) => item.solve_chance) && (
            <p className="muted">
              Solve chances assume that you submit to the problem, and are probably too optimistic.
            </p>
          )}
          {list.message && <p className="empty">{list.message}</p>}
          <ol className="problems">
            {list.problems.map(({ problem, reason, solve_chance }) => (
              <li key={problem.key}>
                <ProblemInfo problem={problem}>
                  {reason}
                  {solve_chance && (
                    <>
                      {" "}
                      Solve chance: <strong>{solve_chance}</strong>.
                    </>
                  )}
                </ProblemInfo>
              </li>
            ))}
          </ol>
          <p className="muted">
            Based on what other users did until {new Date(data.data_until).toLocaleDateString()}.
          </p>
          <EarlierRecommendations handle={handle} />
        </>
      )}
    </section>
  );
}
