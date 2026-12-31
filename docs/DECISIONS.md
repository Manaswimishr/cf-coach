# Decisions

For each choice: what, why, and why not the main alternative.

## Phase 0

### PostgreSQL runs in Docker; the backend and frontend run directly
- **Why:** the database version is the same on every machine and needs no manual install. Python
  and Node run directly so that auto-reload and the VS Code debugger work without extra setup.
- **Why not everything in Docker:** slower to rebuild and harder to debug while developing.

### Normal (sync) SQLAlchemy and endpoints, not async
- **Why:** easier to read and debug, and the collector script can use the same code. FastAPI runs
  normal `def` endpoints in a thread pool, so one slow request does not block the others.
- **Why not async:** it helps with thousands of simultaneous connections, which we do not have.

### psycopg 3 as the PostgreSQL driver
- **Why:** it is the current version, and it installs without a compiler, including on Windows.
- **Why not psycopg2:** it still works but gets maintenance only; new features go to version 3.

### One root `.env`, with separate values instead of one database URL
- **Why:** Docker Compose and the backend read the same file, so the password is written once.
  `URL.create` escapes special characters in the password.
- **Why not `DATABASE_URL`:** the user, password and database name would be written twice and
  could disagree.

### `/health` runs a real query and returns 503 on failure
- **Why:** "the process is running" is not enough; the app is useless without its database. A 503
  status lets deployment tools detect the problem without reading the body.
- **Why not always 200 with a message:** monitoring tools check the status code first.

### Vite proxies `/api` to the backend
- **Why:** the browser sees one origin, so the backend needs no CORS settings. The prefix also
  keeps API paths separate from future page paths such as `/users/...`.
- **Why not CORS:** one more setting to get right and to lock down later. In deployment,
  Caddy does the same forwarding.

### Alembic is set up without a first migration
- **Why:** there are no tables yet. The first migration comes with the Phase 1 tables.
- **Why not `Base.metadata.create_all()`:** it creates missing tables but never changes existing
  ones, and keeps no history.

### Python packages are pinned to exact versions; plain `uvicorn`
- **Why:** the same versions install everywhere. npm does the same through `package-lock.json`.
- **Why not `uvicorn[standard]`:** its extras are for speed and nicer reloading. We do not need
  them, and one of them does not support Windows.

## Phase 1

### The rate limit lives in a PostgreSQL row
- **What:** lock the row, take the next free time slot, commit, then sleep until the slot.
- **Why:** it works across threads and processes, so the backend and the collector can run together.
  Committing before sleeping means the lock is held for milliseconds, not seconds.
- **Why not `threading.Lock`:** it only works inside one process. **Why not Redis:** another service
  to run, and the database already does the job.
- **Limit:** it only covers processes that use the same database.

### 2.1 seconds between requests, not exactly 2
- **Why:** a program can wake from sleep a little late, which would bring it closer to the next
  request. The extra 0.1 s covers that and adds only about 13 minutes to the full run.

### Retry everything except "handle not found"
- **What:** up to 5 attempts, waiting 5, 10, 20 and 40 seconds. Each retry also obeys the limit.
- **Why:** outages and "Call limit exceeded" go away; a missing handle does not.
- **Also:** the collector stops after 5 failed users in a row, because then the API or the network
  is down, and continuing would only mark good users as failed.

### Extra tables and columns compared with the original plan
| Added | Why |
|---|---|
| `api_rate_limit` table | the shared limit above |
| `users.source` | keeps looked-up users out of the training data |
| `users.sample_order` | the fixed collection order; makes `--limit 5` always mean the same 5 users |
| `users.fetch_status` value `not_found` | so `--retry-failed` never retries missing handles |
| `problems.in_problemset` | separates official problems from gym and other unlisted ones |
| `problems.canonical_problem_id` | counts a Div1/Div2 shared problem once |

### Save the whole sample first, then collect in random order
- **Why:** ratings change daily, so sampling again after a restart would choose different people. In
  random order, even a half-finished run covers all bands in fair proportion.
- **Why not band by band:** stopping early would leave some bands empty.

### One transaction per user, delete then insert
- **Why:** a crash can only lose the user in progress. Saving a user twice gives the same rows.
- **Why not update row by row:** more code, and rows removed on Codeforces would stay.

### Incomplete and unlisted problems
| Case | Decision |
|---|---|
| No rating | store NULL; never invent a number |
| No tags | store an empty list |
| Not in problemset.problems (gym, twins, special contests) | keep, `in_problemset = false` |
| No `contestId` (for example the old acm.sgu.ru archive) | skip the submission and count it |

- **Why keep unlisted problems:** they are real practice, and filtering later is easy. Data that was
  never stored would need another 4.5 hours.

### Twins: one unlisted + one listed problem, never two listed
- **What:** the names must be equal, and one of two rules must hold.

| Rule | Contest ids apart | Ratings | File |
|---|---|---|---|
| adjacent | 1 | must not disagree; may be missing | `data/twin_pairs.csv` |
| wide | up to 40 | both known and equal | `data/twin_pairs_wide.csv` |

- **Why two rules:** the wide rule was added after real data showed twins that are not adjacent, such
  as 1586/1583 (3 apart) and 1262/1227 (35 apart). The further apart two contests are, the more likely
  it is that an equal name is a coincidence, so the wide rule needs stronger proof: equal ratings.
- **Why never two listed problems:** 515B (rated 1300) and 516E (rated 3100) share a name but are
  different problems. Codeforces lists a truly shared problem only once.
- **Why not guess when two originals match:** a wrong link silently merges two problems. A missing
  link only counts one problem twice.
- **Known gap:** wide twins without a rating are not linked, for example contest 1298, which reuses
  old problems from much earlier contests.
- **Applying it:** `python scripts/link_twins.py` uses only stored data and can be repeated.

### Tags as a PostgreSQL array
- **Why:** tags are always read together with their problem, and `unnest(tags)` splits them for
  statistics.
- **Why not a separate tags table:** two more tables and joins, for no feature that we need.

### Tests run on a real PostgreSQL database
- **Why:** the code depends on row locks, arrays and `ON CONFLICT`. SQLite lacks or changes these,
  so tests on it could pass while the real app fails.

### httpx2 for HTTP
- **Why:** FastAPI's test client already needs it, so it is one library instead of two. It has
  timeouts and a fake transport for tests.
- **Why not `requests`:** faking responses would need yet another library.

### Few large INSERT statements, and retry when the connection breaks
- **What happened:** the full run on Windows stopped twice at the same user with "server closed the
  connection unexpectedly". The PostgreSQL log showed no crash, only "connection to client lost". So
  the connection between Windows and the Docker container broke, not the database.
- **Likely reason (not proven):** passing a list to `session.execute` sends one INSERT per row. For
  this user, thousands of answers came back while thousands of rows were still being sent. The same
  user could be saved without problems on Linux.
- **What:** up to 1000 rows go into one INSERT, so 6,586 statements became 7. If the connection still
  breaks, the collector saves the user again with a new connection, up to 3 times.
- **Why retrying is safe:** a broken connection undoes the whole transaction, so nothing is half saved.
- **Why not `COPY`:** it is the fastest way, but it cannot do `ON CONFLICT`, which problems and users
  need. One method for all tables is simpler.

## Phase 2

### Fetch during the request, with a lock per handle
- **What:** a missing or older than 24 hours user is fetched while the visitor waits. A PostgreSQL
  advisory lock on the handle makes simultaneous requests for one user fetch only once.
- **Why:** it takes about 5 to 15 seconds and needs no extra parts.
- **Why not a background job:** it needs a queue, a worker and status polling.
- **Limit:** each waiting request holds a database connection. So at most 3
  visitors may wait at once. Others get "try again" (Phase 8).

### Show an error when Codeforces is down, even if old data is stored
- **Why:** simple and honest: the page never shows old numbers as if they were current.
- **Why not show the old data:** friendlier, but it needs an "out of date" state in every part.

### Looked-up users are `on_demand`; sampled users stay `sampled`
- **Why:** training users must be a random sample. People who visit the app chose themselves. A
  sampled user who is looked up was still chosen at random, so they stay.
- **Renames:** submission ids never change, so they identify a person who has a new handle.

### Refresh the problem list once a day
- **What:** the new column `problems.updated_at` stores when the list was last loaded.
- **Why:** new problems get their ratings days after a contest. Without a refresh, they would stay
  unrated in our database and be missing from the topic scores.

### Statistics are calculated in Python for each request, not in SQL or stored
- **Why:** plain functions are easy to read and to test by hand. Even a user with 10,000 submissions
  takes a fraction of a second.
- **Why not SQL:** "wrong attempts before the first accepted" needs window functions, which are harder
  to explain and test. **Why not store the results:** they could become outdated.

### What counts as an attempt
- Not counted: compilation errors, SKIPPED (a later submission replaced it) and submissions still
  being judged. None of them says whether the solution was right.

### The topic score

    expected = 1 / (1 + 10^((problem_rating - user_rating) / 400))
    diff     = (1 if solved else 0) - expected
    score    = sum over tag of (diff - user's average diff) / (n + 5)

- **Why Elo:** Codeforces ratings are built on the same idea, so the difficulty is already on the same
  scale as the user.
- **Why subtract the user's average:** people retry until they solve, so almost every topic would look
  strong.
- **Why + 5:** with few problems, the score stays close to 0 instead of jumping to extremes.
- **Why not the plain solve rate:** solving 90% of easy problems is not better than solving 60% of very
  hard ones.
- **Never for training:** if a user was unrated at the first attempt, the current rating is used. That
  is information from the future. The baseline recommender may use the score; Phase 3 explains why.
- **Changed in Phase 3:** the fixed cutoff of 0.10 is gone. See "Focus areas" below.

## Phase 2.5

### The handle is remembered in the browser (localStorage)
- **Why:** it needs no account, no cookie and no server storage, and clearing it is one line.
- **Why not a cookie:** cookies are sent with every request, and the server does not need this.
- **Limit:** it works per browser. Accounts (Phase 5.5) can follow the user to other devices.

### The browser sends its time zone; the backend groups by day
- **Why:** a submission at 01:30 in India is still "yesterday" in UTC. Grouping by UTC would show
  wrong days and break streaks. Calculating in the backend lets pytest test it.
- **Why not send all timestamps to the browser:** more data, and the logic would have no tests,
  because the project has no frontend test tool.

### `zoneinfo` + `tzdata`, not PostgreSQL's time zones
- **Why:** Chrome in India reports `Asia/Calcutta`, an old name. The PostgreSQL image does not know
  old names and answers with an error. The `tzdata` package knows them, also on Windows, which has no
  time zone list of its own.

### What counts for a streak
- **What:** any stored submission, whatever its verdict. A streak that reached yesterday is still
  "current", because today is not over.
- **Why not only solved problems:** the heatmap shows submissions, so a colored day should always
  count. Effort on a hard problem is practice too.
- **Limit:** team submissions are not stored, so days with only team contests look empty.

### Two endpoints, `/activity` and `/breakdown`
- **Why separate from `/summary`:** only the activity depends on the viewer's time zone.
- **Why nothing is stored:** everything is calculated from existing tables, so there is no schema
  change and nothing can become outdated.

### Heatmap from plain HTML; other charts from Recharts
- **Why:** Recharts has no heatmap. A CSS grid with one box per day is about 40 lines.
- **Colors:** one blue that gets darker, with fixed limits (1, 3, 6, 10), so the same color means the
  same number for every user.

## Phase 3

### Focus areas: the 3 lowest topics below 0, no fixed cutoff
- **What we measured** (3,301 sampled users with scores, as of 2 November 2026): at -0.10, 57% of users
  had no weak topic. 35% of all topics were "strong" and only 4% "weak". But 92% of the users with at
  least 3 scored topics have 3 topics below 0.
- **What:** the 3 lowest topics below 0 are "focus areas", the 3 highest above 0 are "strengths".
- **Why not a cutoff closer to 0, such as -0.05:** 16% would still have none, while 38% would have 3 or
  more.
- **Why the name:** a focus area is only low compared with the user's other topics. It is not proof
  that they are bad at it.
- **Limit:** some tags, such as games and strings, score low for most people. The evaluation reports
  how often each tag is a focus area.

### Split by time: 4 weeks validation, 4 weeks test
- **What:** history until 2 Nov 2026, validation until 30 Nov, test until 28 Dec (midnight UTC).
- **Why not a random split:** it would predict the past from the future. In the app, we only ever know
  the past.
- **Why not 8 weeks:** 1,794 users tried an older problem in the 4 weeks, which is enough. A longer
  period also makes hits easier without making the recommender better.
- **Test stays untouched:** settings are chosen on validation. Only
  `ml/final_test.py --final-test` can read the test period, once, at the end of Phase 4.

### Hit rate@10
- **What:** the share of users who attempted at least one of their 10 recommended problems in the period.
- **Who counts:** users with a rating at the start who tried at least one candidate problem that was new
  to them. The others are a miss for every method. The report says how many are left out.
- **Why not count only solved problems:** the recommender should find problems the user wants to try.
  Whether they can solve them is what the Phase 4 model predicts.
- **Limit:** it rewards guessing what users would have done anyway. A method that suggests useful but
  unexpected problems looks worse than it is.

### No information from after the cutoff
- Rating, focus areas, popularity and the list of candidates use only earlier data. Tests add future
  data and check that no recommendation changes.
- **`solved_count` is not used:** it is today's number. Popularity is the number of sampled users who
  attempted the problem before the cutoff.
- **Candidates must have been tried at least 14 days before the cutoff:** we store no contest dates.
  This proves that the problem existed and gives Codeforces time to rate it.
- **Why the topic score is allowed here:** the baseline trains nothing and only looks back from the
  cutoff. The fallback is the rating at the cutoff, not today's. In Phase 4, each training row has its
  own moment, so there the same fallback would leak.

### The methods we compare with
- **Random in range**, **most popular** and **popular in range** (the baseline without focus areas).
- **Why "popular in range":** only this comparison shows whether focus areas help. It gets the same
  range options as the baseline, so neither has an advantage.
- **Random is calculated exactly** with combinations, so its result does not depend on luck.
- **Ratings below 800 count as 800, above 3500 as 3500** for the range, because no problems exist
  outside. Without this, low-rated users would get no recommendations.

### Known limits of the evaluation
- **Users were sampled by their rating and activity in December 2026, which is after both cutoffs.** So
  everybody in the data stayed active until then, and users who quit are missing. Rating bands also
  describe December, not the cutoff. Results are for active users and are probably too optimistic for
  all users. It affects every method in the same way, so the comparison between methods is safer than
  the numbers themselves.
- The sample has about the same number of users in most rating bands, unlike Codeforces itself.
- Problem ratings and tags are today's values, because the API has no history of them.
- The range is chosen on the same period that is reported, so validation results are slightly too good.

## Phase 4

### Two models: "will they solve it?" and "will they try it?"
- **Why:** hit rate@10 is about what users try. A solve model alone would recommend the easiest
  problems. So the attempt model makes the order, and the solve probability is one of its inputs.
- **Why keep the solve model:** Phase 5 needs it to choose a suitable difficulty.

### Label: solved within 7 days of the first try
- **Why not "ever solved":** older tries had more time, so the label would mean something different for
  each row. With 7 days, all rows are equal.
- **Consequence:** the last 7 days before a cutoff are not used, because their result is not known yet.

### Training rows look like recommendations
- **What:** only listed, rated problems that someone tried at least 14 days earlier, and only users who
  had a rating.
- **Why:** these are the only situations in which the app will ask the model. It also removes live
  contests, where the problem gets its rating from the results of that same contest.
- **Two years of data:** older habits and problems matter less, and it keeps training fast.

### One row per user and problem, in NumPy arrays
- **What:** PostgreSQL reduces the submissions to first try and first solve, for 100 users at a time.
  All features are calculated from that.
- **Why no pandas:** the work is searching in sorted times, which NumPy does directly.
- **Why no saved feature file:** building them takes seconds, and a saved file could be outdated.

### Problem statistics change once a month
- **What:** popularity and solve rate of a problem count everything before the start of that month.
- **Why:** exact values for every second would be slow and hard to explain. Older is always safe.

### Margins for AUC come from drawing users, not rows
- **Why:** rows of one user are alike. Treating them as independent would make the margins too small.

### Similar users: cosine similarity of tried problems
- **Why cosine:** it divides by the number of problems, so users with long histories are not similar to
  everybody.
- **Why tried and not solved:** hit rate is about trying.

### The attempt model has its own training period
- **What:** to be measured on 2 to 30 Nov, it learns what users tried from 5 Oct to 2 Nov. Its solve
  probabilities come from a model that ends before 5 Oct.
- **Why:** a solve model that had already seen those weeks would give probabilities that look better
  in training than in use.
- **Why logistic regression:** with seven inputs, the weights can be read and explained.

### Ablation
- **What:** remove one input group, train again, measure again.
- **How to read it:** a small change does not prove that an input is useless. Another input may contain
  the same information. The pool of candidates also stays the same.

### Final method: similar users (chosen before the final test, confirmed by it)
- **What:** 50 closest users, what they tried in the last 90 days, problems from -100 to +200.
- **Validation:** similar users 20.3% ± 1.9, attempt model 21.3% ± 2.0, popular in range 12.2% ± 1.6.
- **Why not the attempt model:** it is about 1 point better, at best a small gain. It needs two trained
  models and seven inputs. Similar users needs no training and can be explained in one sentence.
- **Settings were frozen** in `ml/final_test.py` before anybody saw the test period.
- **Final test:** similar users 24.2% ± 1.9, popular in range 13.5% ± 1.5, attempt model 24.8% ± 1.9. The
  attempt model is +0.6 ± 1.0 better, which is a tie.

### The solve probability is a label, not a filter
- **What we planned:** recommend only problems with a 50 to 85% chance.
- **What we found:** the hit rate fell to 3.8%, and 72% of users had fewer than 10 such problems. Users
  solve 96% of the older problems they choose to try, so nearly all predictions are above 85%.
- **Limit of the label:** below 50% there were only 20 examples, and the model was too pessimistic
  there. Exact low percentages should not be shown.

### XGBoost for the solve probability
- **What:** AUC 0.775, logistic regression 0.721, rating difference alone 0.606. The gain over logistic
  regression is 0.054 ± 0.015, so it is real. The 8 settings are practically equal.

### One script for the final test, with a rehearsal
- **Why a rehearsal:** the same code runs on validation first, where the right hit rates are known. An
  error found after seeing the test period could not be fixed without breaking the rules.
- **Why once:** choosing between several test results would be the same as tuning on the test period.

### Known limits
- The solve model learns only from problems that users chose to try.
- Problem ratings are today's values. In a user's history, a problem may already have a rating although
  Codeforces published it some days later.
- Many settings are compared on validation, so the best one looks slightly too good. The single test
  run corrects this.
- The limits of the sample from Phase 3 still apply.

## Phase 5: recommendations in the app

### Evaluation and app share the same code
- **What:** `history.py` and `features.py` moved from `ml/` to `backend/app/services` (`history.py`,
  `solve_features.py`). The similarity code is in `similar_users.py`. `ml/` imports them, never the
  other way round.
- **Why:** two copies would slowly become different, and the 24.2% would no longer describe the app.
- **Checked:** the rehearsal of `final_test.py` prints exactly the same report before and after the move.

### Files instead of database tables
- **What:** `ml/build_recommender.py` writes two files to `data/`. The backend keeps them in memory.
- **Why not a table:** they are always read as a whole and can be built again at any time. No schema
  change, and nothing to migrate.
- **Why not pickle:** loading a pickle file can run code, and it can break with another library version.
  NumPy arrays and XGBoost's own JSON format have neither problem.
- **The data ends at the last midnight UTC before the first sampled user was collected.** Later days are
  complete for some users only.

### Focus areas and Stretch use the same scores
- **Why:** one method to explain. **Not evaluated**, and the docs say so.
- **Why no problem is shown twice:** 30 different problems are more useful than repeated ones.

### Fallback below 10 tried problems
- **Why 10:** a judgement, not a measurement. With one or two shared problems, "similar" means little.

### Reasons are counted, not invented
- **What:** "Tried recently by 6 of the 50 users most similar to you". If none of them tried it, the
  reason is "Popular at this level", because then popularity decided.

### Solve chance: three labels, with one band below 70%
- **What:** "Very likely" from 85%, "Likely" from 70%, "Uncertain" for everything below. The label is shown
  and never filters or reorders a list.
- **What we planned:** a fourth label, "Hard for you", below 50%.
- **What validation showed** (XGBoost, 20,545 tries, 2 to 30 Nov 2026):

  | Predicted | Tries | Average predicted | Really solved |
  |---|---|---|---|
  | 85% or more | 19,777 | 97% | 97% |
  | 70 to 85% | 623 | 80% | 80% |
  | 50 to 70% | 125 | 63% | 59% |
  | below 50% | 20 | about 38% | 60% (12 of 20) |
  | **below 70%, merged** | **145** | **about 60%** | **about 59%** |

- **Why merged:** problems below 50% were solved as often as those from 50 to 70%, so "Hard for you" would
  have been wrong. 20 tries are also too few to correct the model there.
- **Limits:** the merged band was chosen on the same validation data that it is checked on. 145 tries are
  still few. 96% of all tries were "Very likely", so the label often says little.

### Revisit list: replay instead of stored due dates
- **What:** the due date is computed from submissions and "Done" clicks each time.
- **A day apart:** an accepted submission counts as a review only if at least 24 hours have passed since the
  last attempt or review. Otherwise solving a problem right after failing would count as a review.
- **"Done" counts only while the problem is due.** So one solve can never count twice.
- **Why POST for reading:** the browser sends its clicks, which can be too long for a URL.

## Phase 5.5: accounts and private data

### OAuth written with our HTTP client, no new package
- **Why:** it is two requests and one redirect, and every step can be explained. A library would hide them.
- **Why not our own passwords:** storing passwords safely, with resets, is a project of its own.
- **PKCE as well as a client secret:** recommended for all OAuth apps today, and it costs three lines.
- **Smallest permissions:** Google `openid profile`, GitHub none. No email. The access token is not stored.

### Session token in a cookie, only its hash in the database
- **Why a cookie:** `HttpOnly` means that JavaScript cannot read it, so a script injected into the page cannot
  steal it. localStorage has no such protection.
- **Why SHA-256 and not a slow password hash:** the token has 256 random bits and cannot be guessed.
- **CSRF:** the cookie is `SameSite=Lax`, and changes with a foreign `Origin` header are refused.

### Proof by compilation error
- **Why:** it uses only the official API and changes neither rating nor solved problems.
- **Why not a code in the profile name:** stronger, but people must change their public profile.
- **Ids instead of times:** only submissions with a higher id than at the start count. The clocks of this
  computer and of Codeforces are never compared.

### One owner per handle, the newest proof wins
- **How:** `handle_claims` has an `active` column and two partial unique indexes, so the database refuses a
  second active owner even if our code had a mistake.
- **Why old claims stay:** with a Google and a separate GitHub account, one person could move the handle by
  accident. The history is hidden, not lost.

### Ownership check on the router, tested for all endpoints
- **Why:** a check inside each function can be forgotten. Here, forgetting makes a test fail.
- **Split endpoints:** `/summary` and `/breakdown` keep only public numbers. The rest moved to `/details`.

### Saved history belongs to the claim, not to the handle
- **Why:** a new owner then cannot see it, without any extra code.

### Recommendations are saved by a GET request
- **What:** the first visit of a day stores the lists that it shows.
- **Why not a POST:** the visitor does not decide to save anything, and repeating the request changes nothing.

### Visible line about the solve chance
- **What:** "Solve chances assume that you submit to the problem, and are probably too optimistic."
- **Why:** 96% of tries in the training data were solved, because people who read a problem and give up leave
  no submission. Hover text does not exist on phones. The thresholds did not change.

### Verify with Codeforces (OpenID Connect), with the compilation error as fallback
- **Why:** one click instead of a submission, and Codeforces itself confirms the handle.
- **Why keep the compilation error:** it needs no keys, and Codeforces documents its OAuth service very little.
- **Only for proving a handle, not for signing in.** Then losing a handle never means losing an account.
- **The handle must be the one on the page.** Otherwise, being signed in to Codeforces with a second handle
  would replace the verified one without a question.
- **Known from** https://codeforces.com/.well-known/openid-configuration: HS256, signed with the client
  secret, no PKCE and no way to ask for the user separately.
- **No database change.** Nothing from the token is stored.

### PyJWT checks the ID token
- **Why:** mistakes in security checks are easy to make and hard to see. The well-known one is to let the token
  choose its own algorithm, even "none". We fix `HS256` in the code.
- **Why not leave out the check:** the token comes directly from Codeforces over HTTPS, so the standard allows
  that. The check costs one function call and also covers issuer, audience and expiry.

## Phase 6

### Record the whole run, then replay it
- **Why:** going backwards is free, and no container has to wait while somebody reads.
- **Why not a live debugger session:** every visitor would keep a container open for minutes, and GDB cannot
  simply go back.

### GDB with its Python API
- **Why:** it already understands lines, scopes, types and the containers of C++.
- **Why not add print commands to the user's code:** that needs a real C++ parser.

### Security limits outside of the container
- **What:** `runner/sandbox.py` holds every limit that protects the computer. Limits inside only make good messages.
- **Why:** the user's program runs as the same user as GDB and our script, so it could stop or fake them.
- **No SYS_PTRACE:** GDB starts the program itself, and Docker allows that without extra rights since Linux 4.8.
- **`--log-driver=none`:** Docker would otherwise save every answer, with the user's data, in a log file.

### The docker command, and not the Docker package for Python
- **Why:** every limit is a visible option that can be tried in a terminal, and there is no new package.

### Grids show 20 x 20 items, single arrays 100
- **Why:** 100 x 100 items in every step would fill the 2 MB recording after a few steps.

### The visualizer endpoint has the handle in its address
**Replaced in Phase 8:** the visualizer is open to everybody.
- **Why:** it can use the same `require_owner` check as all private data, and the test that tries every endpoint as
  a stranger covers it by itself.
- **Why not "any signed-in account":** running foreign code is the most dangerous part of the app. A verified
  handle makes it harder to create many accounts.

### Busy means "try again", not a queue
- **Why:** a queue needs a place to wait, a way to cancel and more code. With runs of a few seconds, trying again
  is good enough.

### Every recording is checked with Pydantic, and refused as a whole
- **Why:** the user's program can write the answer itself. Repairing a strange answer would mean guessing.
- **Pydantic also reads the JSON.** Python's own `json` module fails with a different error on very deep nesting.

### Monaco comes from our own server
- **Why:** `@monaco-editor/react` normally loads the editor from a CDN, which is another website. Then our page would
  depend on that website and trust its code, on a page with a signed-in user. `CodeEditor.tsx` gives it the
  installed package instead.
- **Only C++ colors** are included, not the other languages.
- **`npm audit` reports `dompurify`,** a package that Monaco needs. The hole is in an option called
  `SAFE_FOR_TEMPLATES`. We searched the code of Monaco: it does not use this option. The suggested fix is
  an older Monaco. We stay on the current version. Checked again in Phase 8,
  with the same result.

### Two pages with the hash of the address, no router
- **What:** `#visualizer` in the address shows the visualizer, everything else the profile.
- **Why:** reload and the Back button work, and it needs a few lines. A router package pays off with more pages.
- **Both pages stay loaded** after they were opened, so that switching does not lose the code.

### Variables are compared on the page, not in the recording
- **Why:** "changed" follows from two steps that the page already has. Storing it would make the recording larger.

### Arrows come from a text search for `a[i]`
- **Why:** it is short, runs in the page and is easy to explain. It covers loops, two pointers and grids.
- **Why not a real C++ parser:** much more code and a large package, for a few rare cases.
- **Why not "every small number gets an arrow":** `n` or a counter would point at boxes without a reason.

### Own drawings with HTML and CSS, no drawing package
- **Why:** boxes in a row and a table are what HTML does by itself. Text can be selected, and screen readers can read
  it. Trees and graphs in Phase 7 need lines, so SVG will be considered there.

### Frontend tests with the test runner of Node.js
- **What:** `npm test` checks the rules in `shapes.ts` and `recording.ts`.
- **Why:** it is part of Node.js, so no new package. It can only test functions without page elements. The page itself
  was checked in a real browser by hand.

## Phase 7

### Steps store the number of their call, not the whole call stack
- **Why:** the recording stays small, also in a deep recursion. The tree and the stack follow from the callers.
- **The price:** the variables of older calls can be out of date. The page says so on every older card.

### FinishBreakpoint for the end of a call
- **Why:** it is exact, and it knows the returned value.
- **Why not compare the depth of the stack:** two calls in a row have the same depth. The old rule (the last line of the
  function was reached) was wrong for functions on one line.

### No call tree above 60 calls
- **Why:** nobody can read it. The call stack still shows the path to the running call.

### A node is a struct that can lead to its own type
- **Why:** it does not depend on names such as `Node` or `next`, and it works for tries and smart pointers.
- **Why not every struct with a pointer:** a struct that only holds the head of a list is a variable, not a node.

### Steps store only new and changed nodes
- **Why:** most steps change no node. The page builds the full state from the steps before.
- **Why not all nodes at every step:** 1,000 steps with 50 nodes could pass the limit of 2 MB.
- **The page stops at the same 50 nodes, in the same order, as the container.** Nodes behind this limit are not read again, so
  what we know about them could be out of date.

### Lists are rows, everything else is a tree with extra lines
- **What:** a circle in a list is an arrow back to its start. A shared child is drawn once, with a dashed second line.
- **Why not the free graph layout of the plan for these cases:** the order of the nodes stays visible, and there are two
  layouts to explain, not three. Graphs from adjacency lists get their own drawing in step 3.
- **Names decide what leads back** (`prev`, `parent` and a few more). The types cannot tell: `prev` and `next` have the same one.

### The nodes of a list stay while it is turned around
- **Why:** then one sees that only the arrows change, which is the idea of the algorithm. A new order at every step
  hides it.

### Tree layout of our own
- **Why:** each leaf gets the next free column, and a parent is in the middle above its children. That is 20 lines.
- **Why not a graph package:** it would be one more dependency that we cannot explain in depth.

### Graphs are found by the page, not by the recorder
- **Why:** the recorded rows already contain everything, so the container stays simple, and the button can switch between
  graph and grid without a new run.

### Tree or circle, computed once for the whole run
- **Why:** nodes that move are hard to follow. A circle never hides an edge behind a node, because no three nodes are on one line.
- **Why not a force layout:** it is prettier for some graphs, but it needs many rounds of computing, gives another
  picture for small changes, and is harder to explain.

### Only nodes that the program really uses
- **What:** nodes with an edge, and nodes whose list is read in a line that does not fill it.
- **Why not all nodes up to the largest one:** nodes that the program never touches would look like a part of the graph.
- **Node 0 without edges is left out** (decided by the user). The price: an isolated node 0 is missing in graphs that count from 0.

### Two curved arrows for different weights
- **What:** the rule of the user is a plain line if both directions exist. If their weights differ, one line cannot show
  both weights, so there are two arrows.

### The loop decides whether `i` is a node
- **Why:** nearly every program has one loop over the edges and one over the nodes, both with `i`. We look for `adj[i]` or
  `visited[i]` inside the loop that belongs to the running line.

### Unchanged arrays are recognised by their bytes
- **Why:** reading 400 bytes is much faster than making 100 texts. Only for numbers and pairs of numbers: a `string` or a
  `vector` contains an address, so its bytes can be the same while its content changes.

### Fields of a class are shown as variables
- **Why:** the code says `adj[u]` and not `this->adj[u]`. So all rules for arrays and graphs work inside a class without a change.
- **A local variable with the same name wins,** as in C++. On the first line of a constructor there are no fields yet,
  because they still contain garbage.
- **Except for nodes:** in a function of a linked node, `this` stays an arrow to the node.

### One real recording shared by the recorder and the page (contract test)
- **Why:** the two sides are tested separately, in Python and in JavaScript. A shared file notices if one side changes alone.
- **Why not a test of the whole page in a browser:** it needs Docker, a database, a login and a browser package. That was checked by
  hand. GitHub Actions checks that the whole app starts and records a program, but not the drawings.

## Phase 8

### The visualizer is open to everybody (decided by the user)
- **Why:** visitors see something useful without an account, and it has nothing to do with a handle.
- **The price:** strangers can run code on our server. So the next points replace the old protection by accounts.

### A separate runner starts the containers
- **What:** the backend sends the code to `runner/server.py`, a small program. Only the runner can use Docker.
- **Why:** access to Docker is as powerful as root. The backend talks to the internet, uses many packages and knows the
  secrets. The runner has about 250 lines, no packages, no secrets, and only the backend can reach it.
- **Why the web server of the Python standard library:** one address and one visitor (the backend). A framework would only
  bring more code into the most sensitive place.
- **Why not a proxy that filters the Docker socket:** a request to start a container is allowed, and that alone can be
  used to mount the whole disk.

### gVisor, and not rootless Docker
- **Tested with our real container.** gVisor with normal Docker: GDB works, and the tests of the visualizer pass.
  Rootless Docker alone: GDB works too. Both together failed in our test, because gVisor could not set up its limits.
- **Not tested:** the memory and process limits of rootless Docker. They need cgroup version 2, and the test computer had
  version 1.
- **Why gVisor:** the largest risk is a hole in the Linux kernel. With gVisor, the program does not talk to that kernel
  directly. Rootless Docker still uses it, and only makes the user less powerful after an escape.
- **The price:** runs take about twice as long. If a program uses too much memory or starts too many processes, the whole
  container can end, so the page shows the reason but no steps.
- **What stays:** a hole in gVisor. `docs/deployment-server.md` describes this risk, so the server starts with the visualizer
  switched off.
- **Without gVisor nothing runs on the server.** The runner names the runtime, and Docker refuses an unknown one.

### Limits are counted in the memory of the backend
- **What:** per address 60 runs and 20 profile lookups that need Codeforces per hour, 60 runs and 30 proofs per account.
- **Why:** a restart forgets them, which is fine. Addresses are never stored, which is good for privacy.
- **Why not Redis or a table:** more parts or many writes, for one process.
- **The consequence:** the backend must stay one process.
- **IPv6:** the first 64 bits count, because one home gets that many addresses.
- **A stored profile does not count.** Only a lookup that asks Codeforces does.

### No list of API pages in public
- **What:** `/docs` and `/openapi.json` are gone everywhere.
- **Why:** visitors do not need them. This hides nothing important: the code is public, and the access rules protect the data.

### Docker Compose for everybody, two files
- **What:** `docker compose up` starts the whole app. A second file has only the differences of a server.
- **Why:** visitors of the repository need Git and Docker only, and the server runs the same images that everybody tests.
- **Why not Kubernetes or a platform:** one server is enough, and most platforms do not allow starting containers.

### Caddy
- **Why:** it gets and renews HTTPS certificates by itself, and the whole configuration is one short file.
- **Why not nginx:** it needs a second program for certificates.
- **Content Security Policy:** only our own scripts may run. `style-src` allows inline styles, because Monaco needs them.

### Recommendations travel by handle and problem name, never by database ID
- **Why:** both databases count their rows separately. User 17 at home may be another person on the server. The file
  contains contest and index, and handles, and the import finds the IDs of the server. A test uses clashing IDs.
- **Why not copy the whole database:** it would replace the accounts of the server, and it is large.
- **Why not collect on the server:** 5 hours of requests would share the limit with the visitors.

### Refresh the same users, not a new sample
- **Why:** it is simple, can be interrupted, and keeps the recommendations fresh.
- **The price:** the sample gets older, and its users may stop practising. A new sample would need a new evaluation.

### Old lookups are deleted after 30 days
- **What:** every night, users who were only looked up and were not fetched for 30 days. Handles with an owner stay.
- **Why:** we do not keep data about people without a reason, and the disk does not fill up.

### Backups with pg_dump and cron, kept 7 days
- **Why:** both are standard, and a file can be restored on any computer. The script reads each file once before it counts.
- **Limit:** they are on the same server. `docs/deployment-server.md` says how to copy them.

### The warning about DOMPurify does not affect us
- **What:** `npm audit` reports a package inside Monaco. Both reports (GHSA-qm7q-q8h9-jg8q, GHSA-hrxw-jjj6-2g2j) are about
  the option `SAFE_FOR_TEMPLATES`. We searched the code of Monaco 0.58.0, the newest version: it never uses this option.
- **Why not force a newer DOMPurify:** Monaco contains its own copy, so the warning would go away and the code would
  stay the same.

## Moving to Vercel

### Vercel and Neon instead of a server of our own (decided by the user)
- **Why:** both have a free plan without a credit card. A server with 4 GB of memory costs money every month.
- **The price:** Vercel starts our code only when somebody asks for something, and does not let us start containers. So
  **the visualizer is off there**. It still works on every computer with Docker.
- **The way with a server stays** in `docs/deployment-server.md`. The app is the same, only the settings differ.

### One small entry point, and the app stays as it is
- **What:** `api/index.py` hands every address under `/api` to the FastAPI app. `vercel.json` has the rest: how the page
  is built, and the same security headers as in the `Caddyfile`. A test compares the two.
- **Why not a second backend for Vercel:** two versions of the access rules would soon differ.

### The two prepared files are in the database
- **What:** `scripts/publish_online.py` puts them into one row. At home, the app still reads the files.
- **Why:** they are made from collected data, so they must not be in the repository. And on Vercel, no file stays.
- **Why a script on the computer with the data:** preparing them needs all collected submissions, which are too large
  for the free database. As before, users and problems are found by handle and contest, never by ID.

### We read the trained XGBoost model ourselves
- **What:** `solve_trees.py` follows the decision trees with NumPy. Training still uses XGBoost.
- **Why:** a function on Vercel may have at most 225 MB. With XGBoost we had 238 MB, without it about 200 MB.
- **Is it the same method?** Yes. The model is the same file, and a test checks that every probability is equal to
  what XGBoost says, also for missing values.

### What changes when several copies of the app can run
- **The limit for Codeforces still holds,** because all copies share it through the database.
- **A lookup waits at most 20 seconds for its turn.** After that, the page says "try again". Otherwise a long queue would
  keep functions busy until Vercel stops them.
- **The limits for each address are weaker:** every copy counts for itself. The expensive part, the visualizer, is off.
- **Addresses of visitors** come from the header `x-real-ip`. Vercel always overwrites it, so nobody can invent one. We
  trust it only on Vercel.
- **Old lookups are deleted during the daily update of the problem list,** because there is no nightly job.

### Prepared statements are off for the online database
- **Why:** Neon shares few real connections between many visitors. A statement that was prepared on one connection may
  be missing on the next.
