import { useState } from "react";
import { type EarlierRecommendation, fetchEarlier } from "./api";

const TITLES: Record<string, string> = {
  for_you: "For you",
  focus_areas: "Focus areas",
  stretch: "Stretch",
};

/** The lists of earlier days. They are loaded only when somebody opens this part. */
export function EarlierRecommendations({ handle }: { handle: string }) {
  const [items, setItems] = useState<EarlierRecommendation[] | null>(null);
  const [error, setError] = useState("");

  function load() {
    if (items !== null) return;
    fetchEarlier(handle)
      .then(setItems)
      .catch((problem: Error) => setError(problem.message));
  }

  const days = [...new Set(items?.map((item) => item.shown_on))]; // newest first, as they came
  return (
    <details onToggle={load}>
      <summary>Earlier recommendations</summary>
      {error !== "" && <p role="alert">{error}</p>}
      {items?.length === 0 && <p className="muted">Nothing yet. Each day you visit is saved.</p>}
      {days.map((day) => (
        <div key={day} className="earlier">
          <h3>{day}</h3>
          {Object.entries(TITLES).map(([tab, title]) => {
            const problems = items!.filter((item) => item.shown_on === day && item.tab === tab);
            if (problems.length === 0) return null;
            return (
              <p key={tab}>
                <span className="muted">{title}: </span>
                {problems.map(({ problem }, index) => (
                  <span key={problem.key}>
                    {index > 0 && ", "}
                    <a href={problem.url} target="_blank" rel="noreferrer">
                      {problem.name}
                    </a>
                  </span>
                ))}
              </p>
            );
          })}
        </div>
      ))}
    </details>
  );
}
