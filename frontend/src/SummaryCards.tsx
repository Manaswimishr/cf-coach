import type { Details, Summary } from "./api";

export function SummaryCards({ summary, details }: { summary: Summary; details: Details | null }) {
  const numbers: [string, number | null][] = [
    ["Problems solved", summary.solved],
    ["Rated contests", summary.contests],
  ];
  if (details) {
    numbers.push(
      ["Solved in 30 days", details.solved_last_30_days],
      ["Average solved rating", details.average_solved_rating],
    );
  }
  return (
    <section className="card full summary">
      <div>
        <h2>
          <a href={`https://codeforces.com/profile/${summary.handle}`}>{summary.handle}</a>
        </h2>
        <p className="rating">{summary.rating ?? "Unrated"}</p>
        <p className="muted">
          {summary.max_rating === null
            ? "No rated contest yet"
            : `Current rating, highest ${summary.max_rating}`}
        </p>
      </div>
      <dl>
        {numbers.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value ?? "–"}</dd>
          </div>
        ))}
      </dl>
      <p className="muted updated">
        {details && `${details.submissions} submissions on ${details.attempted} problems. `}
        Team submissions are not included. Updated {new Date(summary.fetched_at).toLocaleString()}.
      </p>
    </section>
  );
}
