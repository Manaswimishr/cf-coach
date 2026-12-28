import type { Summary } from "./api";

export function SummaryCards({ summary }: { summary: Summary }) {
  const numbers: [string, number | null][] = [
    ["Problems solved", summary.solved],
    ["Solved in 30 days", summary.solved_last_30_days],
    ["Average solved rating", summary.average_solved_rating],
    ["Rated contests", summary.contests],
  ];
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
        {summary.submissions} submissions on {summary.attempted} problems. Team submissions are not
        included. Updated {new Date(summary.fetched_at).toLocaleString()}.
      </p>
    </section>
  );
}
