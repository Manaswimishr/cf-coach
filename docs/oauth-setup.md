# Setting up Google, GitHub and Codeforces

You create one "OAuth app" at each provider. It gives you a **client ID** (public) and a **client
secret** (like a password). Both go into your `.env` file. It takes about 10 minutes and is free.

This page is for your own computer. For the public site, see "Values for the public site" at the end.

- **Never** paste a secret in a chat, a screenshot or a commit. `.env` is ignored by git.
- Google and GitHub are for signing in. Codeforces is for proving that a handle is yours (Part 3).
- One provider for signing in is enough to start. Buttons appear only for providers that are set up.
- Google and GitHub change their pages sometimes. If a button has moved, look for the same words nearby.

## Part 1: GitHub

1. Sign in to GitHub and open https://github.com/settings/developers
2. Click **OAuth Apps**, then **New OAuth App** (or **Register a new application**). Not "GitHub Apps".
3. Fill in:

   | Field | Value |
   |---|---|
   | Application name | `CF Coach (local)` |
   | Homepage URL | `http://localhost:5173` |
   | Redirect URI (older name: Authorization callback URL) | `http://localhost:5173/api/auth/github/callback` |

   Leave everything else as it is, and click **Register application**.
4. Copy the **Client ID**.
5. Click **Generate a new client secret** and copy the secret now. GitHub shows it only once.

## Part 2: Google

1. Open https://console.cloud.google.com and sign in. Accept the terms if it asks. You do not need a
   billing account or a free trial.
2. Click the project name at the top, then **New project**. Name it `CF Coach`, click **Create**, and
   select it at the top when it is ready.
3. Open https://console.cloud.google.com/auth/overview and click **Get started**. Fill in:
   - App name `CF Coach`, support email: your own
   - Audience: **External**
   - Contact information: your own email
   - Agree to the policy and click **Create**.
4. Open **Clients** in the menu on the left and click **Create client**.
   - Application type: **Web application**
   - Name: `CF Coach local`
   - **Authorized redirect URIs**, click **Add URI**:
     `http://localhost:5173/api/auth/google/callback`
   - Leave "Authorized JavaScript origins" empty, and click **Create**.
5. Copy the **Client ID** and the **Client secret** before closing the window. It may not be shown again.

You do not have to add scopes or publish the app. We only ask for the basic profile.

## Part 3: Codeforces

Without this part, a handle is proved with a compilation error, which takes longer.

1. Sign in to Codeforces and open https://codeforces.com/settings/api
2. Create an OAuth app. This is not the same as an "API key" on that page.
   - Name: `CF Coach`
   - Redirect Uris: `http://localhost:5173/api/auth/codeforces/callback`
3. Copy the client ID and the client secret now. Codeforces shows the secret only once.

## Part 4: The `.env` file

Open `.env` in an editor. **Do not copy `.env.example` over it**: you would lose your database password.
Fill in these lines, without spaces or quotes. Add them if they are missing. Each name may be there only once:

```
APP_URL=http://localhost:5173
GOOGLE_CLIENT_ID=paste-here
GOOGLE_CLIENT_SECRET=paste-here
GITHUB_CLIENT_ID=paste-here
GITHUB_CLIENT_SECRET=paste-here
CODEFORCES_CLIENT_ID=paste-here
CODEFORCES_CLIENT_SECRET=paste-here
```

Save the file. Check that git does not see it. This must print `.env`:

```bash
git check-ignore .env
```

**Restart the backend.** It reads `.env` only at the start. If the whole app runs in Docker:

```bash
docker compose up -d --wait
```

During development, press Ctrl+C in its terminal and run `uvicorn app.main:app --reload` again.

## Part 5: Try it

1. Open http://localhost:5173. Use `localhost`, not `127.0.0.1`.
2. Enter your handle. The card "Problem recommendations" shows the sign-in buttons.
3. Sign in, enter your handle again if it is not shown, then click **Verify with Codeforces** and allow it there. "Use a compilation error instead" is the
   way without Codeforces keys.
   If your handle is already verified, there is no button. To test the Codeforces keys anyway, stay signed in
   and open `http://localhost:5173/api/auth/codeforces/verify?handle=your_handle`. It changes nothing else.
4. Click **Add Google** or **Add GitHub** at the top to add the second login to the same account.

## If something goes wrong

| What you see | Fix |
|---|---|
| "Sign-in is not set up here yet" | the values are missing in `.env`, or the backend was not restarted |
| Google: `redirect_uri_mismatch` | the redirect URI must match exactly: `http`, `localhost`, `5173`, no slash at the end. Google can need a few minutes after a change |
| GitHub: "The redirect_uri is not associated with this application" | the same, in the callback URL of the GitHub app |
| Google: "Access blocked" or "has not completed the verification process" | open **Audience**, then **Test users**, and add your own Google address |
| There is no "Verify with Codeforces" button | the two `CODEFORCES_` lines are missing in `.env`, or the backend was not restarted |
| "Codeforces could not confirm the handle" | the log of the backend shows the reason (`docker compose logs backend`, or its terminal). `ImmatureSignatureError` or `ExpiredSignatureError`: set the clock of your computer. `InvalidSignatureError` or an error after "no ID token": check the client ID and secret |
| "You are signed in to Codeforces with another handle" | sign out on codeforces.com and sign in with the handle that you want to verify |
| "Sign-in did not work" | usually a wrong client secret. The log of the backend shows the reason |
| "The sign-in took too long or was started in another browser" | cookies are blocked, or the page was opened as `127.0.0.1`. Use `localhost` and try again |
| "Open the app at http://localhost:5173 to do this" | another port is used, because an old copy is still running. Stop the old one |
| "That login already has an account of its own" | you signed in with it before. Sign in with it, click **Delete account**, then add it again |

**If a secret leaks:** generate a new one on the same page, delete the old one, and update `.env`.

## Values for the public site

Create **new** apps with their own secrets, and keep the ones for your computer. Replace `your-name.vercel.app` by the
address of your site:

| Provider | Homepage | Redirect URI |
|---|---|---|
| GitHub | `https://your-name.vercel.app` | `https://your-name.vercel.app/api/auth/github/callback` |
| Google | not needed | `https://your-name.vercel.app/api/auth/google/callback` |
| Codeforces | not needed | `https://your-name.vercel.app/api/auth/codeforces/callback` |

**Google also needs:** open **Audience** and click **Publish app**. Until then, only the test users that you list can
sign in. We ask only for the basic profile, so Google does not need to review the app for that.

The keys do not go into your `.env`. [deployment.md](deployment.md), step 5, shows where they belong.
