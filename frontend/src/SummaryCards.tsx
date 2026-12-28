import type { Summary } from "./api";

export function SummaryCards({ summary }: { summary: Summary }) {
  const cards: [string, number | null][] = [
    ["Rating", summary.rating],
    ["Highest rating", summary.max_rating],
    ["Problems solved", summary.solved],
    ["Solved in the last 30 days", summary.solved_last_30_days],
    ["Average solved rating", summary.average_solved_rating],
    ["Rated contests", summary.contests],
  ];
  return (
    <section>
      <h2>
        <a href={`https://codeforces.com/profile/${summary.handle}`}>{summary.handle}</a>
      </h2>
      <dl className="cards">
        {cards.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value === null ? "–" : value}</dd>
          </div>
        ))}
      </dl>
      <p className="muted">
        {summary.submissions.toLocaleString("en")} submissions on{" "}
        {summary.attempted.toLocaleString("en")} problems, without team submissions. Updated{" "}
        {new Date(summary.fetched_at).toLocaleString()}.
      </p>
    </section>
  );
}
