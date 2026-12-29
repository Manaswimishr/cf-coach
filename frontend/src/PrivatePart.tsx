import { useState } from "react";
import { checkProof, type Me, startProof } from "./api";
import { SignInLinks } from "./SignIn";

type Props = { handle: string; me: Me; onChange: () => void };

/** Shown in place of the private cards: how the owner of this handle can see them. */
export function PrivatePart({ handle, me, onChange }: Props) {
  if (me.account === null) {
    return (
      <section className="card">
        <h2>Problem recommendations</h2>
        <p>To get recommendations for your Codeforces handle, sign in here:</p>
        <SignInLinks providers={me.providers} />
        <p className="muted">
          After signing in, you verify that the handle is yours. Recommendations, focus areas, the
          revisit list and daily activity are private: only the owner of a handle can see them.
        </p>
      </section>
    );
  }
  return (
    <section className="card">
      <h2>Is {handle} your handle?</h2>
      <p className="muted">
        Verify it to get recommendations, focus areas and a revisit list. They are private: only the
        owner of a handle can see them.
      </p>
      <Verify
        handle={handle}
        account={me.account}
        withCodeforces={me.verify_with_codeforces}
        onChange={onChange}
      />
    </section>
  );
}

function Verify({
  handle,
  account,
  withCodeforces,
  onChange,
}: {
  handle: string;
  account: NonNullable<Me["account"]>;
  withCodeforces: boolean;
  onChange: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // The slower way is shown at once only if it is the only one.
  const [showCompileError, setShowCompileError] = useState(!withCodeforces);
  const { proof } = account;
  const running = proof !== null && proof.handle.toLowerCase() === handle.toLowerCase();

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
      onChange();
    } catch (problem) {
      setError((problem as Error).message);
    }
    setBusy(false);
  }

  return (
    <>
      {!running && (
        <>
          {account.handle && (
            <p className="muted">
              Your account is connected to {account.handle}. Verifying {handle} replaces it.
            </p>
          )}
          {withCodeforces && (
            <div className="actions">
              <a
                className="button"
                href={`/api/auth/codeforces/verify?handle=${encodeURIComponent(handle)}`}
              >
                Verify with Codeforces
              </a>
            </div>
          )}
          {showCompileError ? (
            <>
              <p>
                {withCodeforces ? "Or submit" : "To prove it, submit"} code that does not compile
                to a problem we choose. It does not change your rating or your solved problems.
              </p>
              <div className="actions">
                <button type="button" disabled={busy} onClick={() => run(() => startProof(handle))}>
                  {busy ? "Choosing a problem…" : "Choose a problem"}
                </button>
              </div>
            </>
          ) : (
            <button type="button" className="link" onClick={() => setShowCompileError(true)}>
              Use a compilation error instead
            </button>
          )}
        </>
      )}
      {running && (
        <>
          <ol className="steps">
            <li>
              Sign in to Codeforces as {proof.handle} and open{" "}
              <a href={proof.problem.url} target="_blank" rel="noreferrer">
                {proof.problem.key.replace("-", "")} {proof.problem.name}
              </a>
              .
            </li>
            <li>
              Submit this text as a C++ solution: <code>cf coach</code>. The verdict must be
              "Compilation error".
            </li>
            <li>
              Come back and press Check before {new Date(proof.expires_at).toLocaleTimeString()}.
            </li>
          </ol>
          <div className="actions">
            <button type="button" disabled={busy} onClick={() => run(checkProof)}>
              {busy ? "Asking Codeforces…" : "Check"}
            </button>
            <button
              type="button"
              className="link"
              disabled={busy}
              onClick={() => run(() => startProof(handle))}
            >
              Choose another problem
            </button>
          </div>
        </>
      )}
      {error !== "" && <p role="alert">{error}</p>}
    </>
  );
}
