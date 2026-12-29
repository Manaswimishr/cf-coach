import type { Provider } from "./api";

export const PROVIDER_TITLES: Record<Provider, string> = { google: "Google", github: "GitHub" };

/** What the backend adds to the address when the visitor comes back from another website. */
const RESULTS: Record<string, string> = {
  linked: "The new sign-in was added to your account.",
  cancelled: "Sign-in was cancelled.",
  expired: "The sign-in took too long or was started in another browser. Please try again.",
  failed: "Sign-in did not work. Please try again.",
  belongs_to_other_account:
    "That login already has an account of its own. Accounts are never merged. To use it here, sign in with it, delete that account, and try again.",
  provider_already_linked: "Your account already has a login from this provider.",
  verified: "Codeforces confirmed that this is your handle.",
  other_handle:
    "You are signed in to Codeforces with another handle, so nothing was changed. Switch the user there and try again.",
  verify_cancelled: "Verifying was cancelled. You can also use a compilation error.",
  verify_expired: "Verifying took too long or was started in another browser. Please try again.",
  verify_failed: "Codeforces could not confirm the handle. Try again, or use a compilation error.",
};

/** Reads the result and removes it from the address, so that a reload does not repeat it. */
export function takeSignInResult(): { message: string; handle: string } {
  const url = new URL(window.location.href);
  const result = url.searchParams.get("sign_in");
  if (result === null) return { message: "", handle: "" };
  const handle = url.searchParams.get("handle") ?? "";
  url.search = "";
  window.history.replaceState(null, "", url);
  return { message: RESULTS[result] ?? "", handle };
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
