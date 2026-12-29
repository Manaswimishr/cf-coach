import type { Provider } from "./api";

export const PROVIDER_TITLES: Record<Provider, string> = { google: "Google", github: "GitHub" };

/** What the backend adds to the address when the visitor comes back from Google or GitHub. */
const RESULTS: Record<string, string> = {
  linked: "The new sign-in was added to your account.",
  cancelled: "Sign-in was cancelled.",
  expired: "The sign-in took too long or was started in another browser. Please try again.",
  failed: "Sign-in did not work. Please try again.",
  belongs_to_other_account:
    "That login already has an account of its own. Accounts are never merged. To use it here, sign in with it, delete that account, and try again.",
  provider_already_linked: "Your account already has a login from this provider.",
};

/** Reads the result once and removes it from the address, so that a reload does not repeat it. */
export function takeSignInResult(): string {
  const url = new URL(window.location.href);
  const result = url.searchParams.get("sign_in") ?? "";
  if (result !== "") {
    url.searchParams.delete("sign_in");
    window.history.replaceState(null, "", url);
  }
  return RESULTS[result] ?? "";
}

/** Normal links and not fetch(), because the whole page has to go to Google or GitHub. */
export function SignInLinks({ providers }: { providers: Provider[] }) {
  if (providers.length === 0) {
    return <p className="muted">Sign-in is not set up here yet. See docs/oauth-setup.md.</p>;
  }
  return (
    <div className="actions">
      {providers.map((provider) => (
        <a key={provider} className="button" href={`/api/auth/${provider}/login`}>
          Sign in with {PROVIDER_TITLES[provider]}
        </a>
      ))}
    </div>
  );
}
