import type { ReactNode } from "react";
import type { Problem } from "./api";

/** Name, rating and tags of one problem, used by both problem lists. */
export function ProblemInfo({ problem, children }: { problem: Problem; children: ReactNode }) {
  return (
    <div className="problem">
      <a href={problem.url} target="_blank" rel="noreferrer">
        {problem.name}
      </a>
      <span className="problem-rating">{problem.rating ?? "Unrated"}</span>
      <div className="problem-details">{children}</div>
      {problem.tags.length > 0 && <p className="muted">{problem.tags.join(", ")}</p>}
    </div>
  );
}
