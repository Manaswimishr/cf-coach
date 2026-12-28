import type { Breakdown } from "./api";
import { colors } from "./chartStyle";

const NAMES: Record<string, string> = {
  OK: "Accepted",
  CHALLENGED: "Hacked",
  PARTIAL: "Partly solved",
  TESTING: "Being judged",
};

/** "TIME_LIMIT_EXCEEDED" becomes "Time limit exceeded". */
function verdictName(verdict: string | null): string {
  if (verdict === null) return "Being judged";
  const words = verdict.toLowerCase().replaceAll("_", " ");
  return NAMES[verdict] ?? words[0].toUpperCase() + words.slice(1);
}

function percent(part: number, total: number): string {
  const value = (100 * part) / total;
  return value < 1 ? "<1%" : `${Math.round(value)}%`;
}

export function Verdicts({ verdicts }: { verdicts: Breakdown["verdicts"] }) {
  const total = verdicts.reduce((sum, item) => sum + item.submissions, 0);
  const largest = verdicts[0].submissions; // sorted by the backend, most frequent first
  return (
    <section className="card narrow">
      <h2>Verdicts</h2>
      <p className="muted">All {total} submissions</p>
      <ul className="verdicts">
        {verdicts.map(({ verdict, submissions }) => (
          <li key={verdict}>
            <span>{verdictName(verdict)}</span>
            <span>
              {submissions} <span className="muted">({percent(submissions, total)})</span>
            </span>
            <div
              className="bar"
              style={{
                width: `${(100 * submissions) / largest}%`,
                background: verdict === "OK" ? colors.line : colors.average,
              }}
            />
          </li>
        ))}
      </ul>
    </section>
  );
}
