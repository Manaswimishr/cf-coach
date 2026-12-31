# Putting CF Coach online for free

The page and the backend run on **Vercel**, the database at **Neon**. Both have a free plan without a credit card. It
takes about 45 minutes. The visualizer needs Docker, which Vercel does not have, so it is switched off there.

You need the project on your computer as in the [setup guide](setup-guide.md), with collected data and
`ml/build_recommender.py` done. All commands run in the VS Code terminal, in the folder `cf-coach`, with `(.venv)` active.

Vercel and Neon change their pages sometimes. If a button has moved, look for the same words nearby.

## 1. Create the site

1. Open https://vercel.com/signup, choose the free plan **Hobby**, and **Continue with GitHub**.
2. Open https://vercel.com/new. If `cf-coach` is not in the list, click **Install** or **Adjust GitHub App Permissions**
   and allow this repository.
3. Click **Import** next to `cf-coach`.
4. The **Project Name** becomes the address: `your-name` gives `https://your-name.vercel.app`, if it is free.
5. Leave everything else as it is. `vercel.json` in the repository already contains the settings. Click **Deploy**.
6. Click **Continue to Dashboard**. Your address is under **Domains**. Write it down.

**Check:** the address shows the page. At the bottom it says that the backend or the database is not reachable. That
is right, because there is no database yet.

## 2. Create the database

1. In the project on Vercel, open **Storage**, then **Create Database**, and choose **Neon** (Postgres).
2. Region: **Singapore**, the same place as the site. Plan: **Free**. Create it.
3. If it asks, connect it to the project `cf-coach` for all environments, and leave the prefix empty.

**Check:** **Settings**, then **Environment Variables**, lists `DATABASE_URL`.

## 3. Tell your computer the address of the database

1. In **Storage**, open the database and click **Open in Neon**. There, click **Connect**.
2. Copy the connection string. It starts with `postgresql://` and contains a password, so never put it in a chat, a
   screenshot or a commit. If you see `psql '...'`, take only the part between the quotes.
3. Open `.env` on your computer and add one line, without spaces or quotes:

```
ONLINE_DATABASE_URL=postgresql://...
```

## 4. Create the tables and publish the recommendations

Start the database on your computer:

```powershell
docker compose up -d --wait db
```

```powershell
python scripts/publish_online.py
```

It sends the handles of the sampled users, the problems and the two prepared files. No accounts, no submissions.

**Check:** it ends with "Done: the recommendations of ... sampled users are online."

## 5. Add the keys for signing in

1. Create new apps at Google, GitHub and Codeforces with the addresses in
   ["Values for the public site"](oauth-setup.md#values-for-the-public-site). Google or GitHub is enough to start.
2. On Vercel, open **Settings**, then **Environment Variables**. Add these, for the environment **Production**:

| Name | Value |
|---|---|
| `APP_URL` | `https://your-name.vercel.app`, without a slash at the end |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | from Google |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | from GitHub |
| `CODEFORCES_CLIENT_ID`, `CODEFORCES_CLIENT_SECRET` | from Codeforces |

## 6. Deploy again

New values only count after a new deployment: open **Deployments**, click the three dots next to the newest one, and
choose **Redeploy**.

## 7. Last checks

- [ ] The bottom of the page says "Backend: running · Database: connected".
- [ ] A private window shows the profile of a handle, and no recommendations.
- [ ] Sign-in with each provider and "Verify with Codeforces" work, and your recommendations appear.
- [ ] The link is in the README and in "About" of the GitHub page.

## Later

**New code:** every push to `main` goes online by itself. If it changes the tables, run
`python scripts/publish_online.py` on your computer first.

**Refresh the recommendations** every month or two, because they come from the last 90 days before the collection. The
first command takes about 5 hours. Ctrl+C stops it, and the same command continues:

```powershell
python scripts/collect_data.py --refresh
```

```powershell
python ml/build_recommender.py
```

```powershell
python scripts/publish_online.py
```

**Limits of the free plans:** Vercel's free plan is for personal projects that earn no money. The database sleeps when
nobody uses it, so the first visit can take some seconds longer. If a monthly limit is reached, the site pauses. It does
not cost anything.

**Backups:** the recommendations can always be published again. Only the accounts and the revisit lists exist nowhere else.
Neon can go back a few hours (**Restore** in its menu).

## If something goes wrong

| What you see | Fix |
|---|---|
| "Database: not reachable" | check `DATABASE_URL` in **Environment Variables**, do step 4, then step 6 |
| No sign-in buttons | the keys are missing or not for **Production**. Then step 6 |
| `redirect_uri_mismatch` or a similar message | the address at the provider and `APP_URL` must match exactly |
| "Open the app at ... to do this" | you opened another address of the same site. Use the one in `APP_URL` |
| "Recommendations are not prepared here yet" | step 4 |
| "Codeforces is not reachable" for every handle | wait some minutes. If it stays, Codeforces may refuse the addresses of Vercel. Look in **Logs** |
| The deployment fails | open it and read the last lines of **Build Logs** |
