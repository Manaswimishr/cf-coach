# Phase 5.5: accounts and private data

**Status:** done. Sign-in was tested here with a fake Google and GitHub. The real ones need your own keys:
see [oauth-setup.md](oauth-setup.md).

## In one paragraph

You sign in with Google or GitHub. You prove that a Codeforces handle is yours: Codeforces confirms
it, or you submit code that does not compile. After that, the backend sends the private data of this handle to you and to nobody else.

## Who sees what

| Public | Only the verified owner |
|---|---|
| rating and highest rating | recommendations, also earlier ones |
| rating history, number of rated contests | focus areas, strengths and all topics |
| number of solved problems | revisit list |
| solved problems by difficulty | activity, streaks |
| | verdicts, submission counts, solved in 30 days, average solved rating |

Being signed in changes nothing by itself. Only the proof does.

## Signing in, step by step

1. The page sends the browser to `/api/auth/github/login`.
2. The backend makes two random texts, `state` and `verifier`, and keeps them in a cookie for 10 minutes.
3. It sends the browser to GitHub with the `state` and a hash of the `verifier`.
4. The person signs in at GitHub. We never see the password.
5. GitHub sends the browser back with a one-time `code` and the same `state`.
6. The backend compares the `state`, then exchanges the code, the client secret and the `verifier` for an
   access token.
7. It asks GitHub "who is this?", stores the id and the name, and forgets the token.
8. The browser gets a random session token in a cookie, valid for 30 days. The database has only its hash.

## Adding the other provider

"Add Google" does the same steps, but the new login is added to the account that is signed in. If that
login already has its own account, we refuse. **Accounts are never merged by email.** We do not even ask
for the email address.

## Proving a handle

There are two ways. Both end in the same function, `claim_handle`: the newest proof wins, and the old
account loses access at once. Its saved clicks stay with that account, but hidden, and come back if it
proves the handle again.

### The quick way: Verify with Codeforces

Think of a visitor pass. We send you to the Codeforces desk. Codeforces checks who you are and gives you a
signed pass with your handle on it. We check that the pass is real, read the handle and throw it away.

1. You are signed in here and click "Verify with Codeforces" on the page of your handle.
2. The backend makes a random `state`, keeps it in a cookie together with your account and the handle, and
   sends the browser to codeforces.com.
3. You allow it there. We never see your Codeforces password.
4. Codeforces sends the browser back with a one-time `code` and the same `state`. The backend continues only if
   the `state` is the one in the cookie and you are still signed in to the same account.
5. The backend sends the code and our client secret directly to Codeforces, and gets an **ID token**.
6. It checks the ID token and compares the handle with the one you wanted to verify.
7. If they are the same, the handle is yours. If not, nothing changes and a message says why.

An ID token is a short signed text (a JWT). PyJWT checks:

| Check | Question |
|---|---|
| signature | Was it signed with the secret that only we and Codeforces know? |
| `iss` | Was it made by Codeforces? |
| `aud` | Was it made for our app and not for another one? |
| `exp`, `iat` | Is it still valid? One minute of clock error is allowed |

This is not a third way to sign in. It only connects a handle to an account that already exists.

### Without Codeforces keys: a compilation error

1. The backend asks Codeforces for the newest submission id of the handle and picks a random problem.
2. The person has 10 minutes to submit code that does not compile to this problem.
3. "Check" reads the last 50 submissions. It needs a compilation error on this problem with a higher id.

## How the backend enforces it

- `app/api/access.py` has all the rules. `require_owner` is attached to the whole private router, so it runs
  before anything else and cannot be forgotten for one endpoint.
- Not signed in gives 401. Signed in but not the owner gives 403, also for handles that do not exist.
- `tests/test_access.py` reads the list of **all** endpoints from the app. Each one must be on the public
  list or refuse strangers. A new endpoint without a decision makes the test fail.

## Tables

| Table | One row is |
|---|---|
| `accounts` | a person using this app |
| `identities` | a Google or GitHub login of an account |
| `login_sessions` | a signed-in browser |
| `handle_proofs` | a running ownership test |
| `handle_claims` | "this account proved this handle", active or not |
| `revisit_clicks`, `revisit_skips` | clicks in the revisit list |
| `saved_recommendations` | a recommended problem on one day |

The database itself guarantees at most one active owner per handle and one active handle per account.

## Saved history

- Recommendations: the first lists of each day, in your time zone. The page shows the last 30 days.
- Old "Done" and "Skip" clicks from this browser: the revisit card offers to add them to the account.
- "Delete account" removes all of this. The Codeforces history stays, because it is public data.

## Known limits

- All the raw data is public on Codeforces. We protect what this app adds: analysis, recommendations, clicks.
- The average solved rating is private, but anybody can estimate it from the public difficulty chart.
- If Codeforces gave a freed handle to another person, the old owner here would keep access until the new
  person proves it.
- A browser on another computer cannot reach the app yet. Deployment is Phase 8. `APP_URL` must then start
  with `https`, which also makes the cookies secure.

## Interview questions

**1. What are `state` and PKCE for?**
`state` protects against a login that somebody else started: the callback is accepted only in the browser
that has the same value in its cookie. PKCE protects the one-time code: whoever steals it cannot use it,
because the `verifier` was never in an address.

**2. Why store sessions in the database, and not use a JWT?**
A session row can be deleted, so signing out works at once. A JWT stays valid until it expires, unless you
keep a list of blocked tokens, which is a database again. One small query per request is cheap here.

**3. How do you know that no private endpoint is open?**
The check belongs to the router and not to each endpoint. A test goes through every endpoint of the app and
tries it as a stranger, as an unverified account and as the owner of another handle.

**4. What is the difference between OAuth and OpenID Connect?**
OAuth gives an app permission to do something. OpenID Connect adds a standard answer to "who is this?": the
signed ID token. With GitHub we have to ask an API for the name. Codeforces puts the handle in the ID token.

**5. Can someone fake the ownership proof?**
A forged ID token fails, because it must be signed with our client secret, and we fix the algorithm
ourselves: a token that says "not signed" is refused. For the compilation error, they cannot submit under your handle. They could hope that you make a compilation error by chance, but the
problem is random out of about 11,000, the time is 10 minutes, and older submissions never count, because ids
are compared.
