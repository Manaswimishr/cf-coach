import { useEffect, useState } from "react";
import {
  fetchRevisits,
  importReviews,
  markDone,
  putBack,
  type Revisits,
  type RevisitItem,
  skipProblem,
} from "./api";
import { ProblemInfo } from "./ProblemInfo";
import { clearOldReviews, loadOldReviews } from "./reviews";

const AT_ONCE = 10;

export function Revisit({ handle }: { handle: string }) {
  const [data, setData] = useState<Revisits | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [visible, setVisible] = useState(AT_ONCE);
  const [oldReviews, setOldReviews] = useState(() => loadOldReviews(handle));

  /** Save a click, if there is one, and load the list again: the backend works out the schedule. */
  async function update(save?: () => Promise<void>) {
    setBusy(true);
    try {
      await save?.();
      setData(await fetchRevisits(handle));
      setError("");
    } catch (problem) {
      setError((problem as Error).message);
    }
    setBusy(false);
  }

  useEffect(() => {
    void update();
  }, [handle]);

  function forgetOldReviews() {
    clearOldReviews(handle);
    setOldReviews(null);
  }

  return (
    <section className="card">
      <h2>Revisit</h2>
      <p className="muted">
        Problems you did not solve, or solved after 3 or more failed attempts. Try them again after
        3, 7 and 21 days.
      </p>
      {oldReviews && (
        <div className="notice">
          <p>This browser has "Done" and "Skip" clicks from before you signed in.</p>
          <div className="actions">
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                update(async () => {
                  await importReviews(handle, oldReviews);
                  forgetOldReviews();
                })
              }
            >
              Add to my account
            </button>
            <button type="button" className="link" onClick={forgetOldReviews}>
              Delete them
            </button>
          </div>
        </div>
      )}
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
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => update(() => markDone(handle, item.problem.key))}
                  >
                    Done
                  </button>
                  <button
                    type="button"
                    className="link"
                    disabled={busy}
                    onClick={() => update(() => skipProblem(handle, item.problem.key))}
                  >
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
                    <button
                      type="button"
                      className="link"
                      disabled={busy}
                      onClick={() => update(() => putBack(handle, problem.key))}
                    >
                      Put back
                    </button>
                  </li>
                ))}
              </ul>
            </details>
          )}
          <p className="muted">
            A new accepted submission counts as "Done" by itself.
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
