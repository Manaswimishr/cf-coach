import { useEffect, useState } from "react";
import { fetchRevisits, type Revisits, type RevisitItem } from "./api";
import { ProblemInfo } from "./ProblemInfo";
import { loadReviews, type Reviews, saveReviews } from "./reviews";

const AT_ONCE = 10;

export function Revisit({ handle }: { handle: string }) {
  const [reviews, setReviews] = useState(() => loadReviews(handle));
  const [data, setData] = useState<Revisits | null>(null);
  const [error, setError] = useState("");
  const [visible, setVisible] = useState(AT_ONCE);

  // The backend works out the schedule again after every click.
  useEffect(() => {
    let current = true;
    fetchRevisits(handle, reviews)
      .then((answer) => {
        if (!current) return;
        setData(answer);
        setError("");
      })
      .catch((problem: Error) => current && setError(problem.message));
    return () => {
      current = false;
    };
  }, [handle, reviews]);

  function change(next: Reviews) {
    saveReviews(handle, next);
    setReviews(next);
  }

  function done(key: string) {
    const clicks = [...(reviews.done[key] ?? []), new Date().toISOString()];
    change({ ...reviews, done: { ...reviews.done, [key]: clicks } });
  }

  function skip(key: string) {
    change({ ...reviews, skipped: [...reviews.skipped, key] });
  }

  function putBack(key: string) {
    change({ ...reviews, skipped: reviews.skipped.filter((other) => other !== key) });
  }

  return (
    <section className="card">
      <h2>Revisit</h2>
      <p className="muted">
        Problems you did not solve, or solved after 3 or more failed attempts. Try them again after
        3, 7 and 21 days.
      </p>
      {error !== "" && <p role="alert">{error}</p>}
      {error === "" && !data && <p className="muted">Checking your history…</p>}
      {data && (
        <>
          <p className="empty">{describe(data)}</p>
          <ul className="problems">
            {data.due.slice(0, visible).map((item) => (
              <li key={item.problem.key}>
                <ProblemInfo problem={item.problem}>{history(item)}</ProblemInfo>
                <div className="actions">
                  <button type="button" onClick={() => done(item.problem.key)}>
                    Done
                  </button>
                  <button type="button" className="link" onClick={() => skip(item.problem.key)}>
                    Skip
                  </button>
                </div>
              </li>
            ))}
          </ul>
          {data.due.length > visible && (
            <button type="button" className="link" onClick={() => setVisible(visible + AT_ONCE)}>
              Show more
            </button>
          )}
          {data.skipped.length > 0 && (
            <details>
              <summary>Skipped ({data.skipped.length})</summary>
              <ul className="problems">
                {data.skipped.map(({ problem }) => (
                  <li key={problem.key}>
                    {problem.name}{" "}
                    <button type="button" className="link" onClick={() => putBack(problem.key)}>
                      Put back
                    </button>
                  </li>
                ))}
              </ul>
            </details>
          )}
          <p className="muted">
            "Done" and "Skip" are remembered in this browser only. A new accepted submission counts
            as "Done" by itself.
          </p>
        </>
      )}
    </section>
  );
}

function describe({ due_count, later_count, next_due_at }: Revisits): string {
  const later = later_count > 0 ? ` ${later_count} more later.` : "";
  if (due_count > 0) return `${due_count} due now.${later}`;
  if (next_due_at === null) return "Nothing to revisit.";
  return `Nothing due today. Next: ${new Date(next_due_at).toLocaleDateString()}.`;
}

function history({ solved, failed_attempts, last_attempt_at }: RevisitItem): string {
  const attempts = `${failed_attempts} failed ${failed_attempts === 1 ? "attempt" : "attempts"}`;
  const last = new Date(last_attempt_at).toLocaleDateString();
  return `${solved ? `Solved after ${attempts}` : `Not solved, ${attempts}`}. Last tried ${last}.`;
}
