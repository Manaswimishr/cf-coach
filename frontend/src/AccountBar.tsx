import { useState } from "react";
import { deleteAccount, logOut, type Me } from "./api";
import { PROVIDER_TITLES } from "./SignIn";

/** One line about the signed-in account. Signed-out visitors find the sign-in links in the page. */
export function AccountBar({ me, onChange }: { me: Me; onChange: () => void }) {
  const [error, setError] = useState("");
  const { account, providers } = me;
  if (account === null) return null;

  const linked = account.identities.map((identity) => identity.provider);
  const missing = providers.filter((provider) => !linked.includes(provider));

  function run(action: () => Promise<void>) {
    action()
      .then(onChange)
      .catch((problem: Error) => setError(problem.message));
  }

  function askAndDelete() {
    const question =
      "Delete your account with its saved clicks and recommendations? This cannot be undone.";
    if (window.confirm(question)) run(deleteAccount);
  }

  return (
    <div className="account">
      <span>
        Signed in as{" "}
        {account.identities
          .map(({ provider, name }) => `${name} (${PROVIDER_TITLES[provider]})`)
          .join(" and ")}
        .{account.handle && ` Verified handle: ${account.handle}.`}
      </span>
      {missing.map((provider) => (
        <a key={provider} href={`/api/auth/${provider}/link`}>
          Add {PROVIDER_TITLES[provider]}
        </a>
      ))}
      <button type="button" className="link" onClick={() => run(logOut)}>
        Sign out
      </button>
      <button type="button" className="link" onClick={askAndDelete}>
        Delete account
      </button>
      {error !== "" && <span role="alert">{error}</span>}
    </div>
  );
}
