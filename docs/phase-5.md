# Phase 5: recommendations in the app

**Status:** done, except that the solve-chance labels are built but hidden (see below).

## In one paragraph

One script prepares the slow part once: a table of which sampled user tried which problem. When a
page is opened, the backend compares the visitor with that table, finds the 50 most similar users and
recommends what they tried recently. A second list shows problems to try again, with pauses of 3, 7
and 21 days.

## Step by step

1. `ml/build_recommender.py` reads the sampled users and writes `data/recommender.npz` (the tables)
   and `data/solve_model.json` (the XGBoost model). Run it again after collecting new data.
2. The first request loads both files into memory. After a rebuild the backend notices the new files.
3. `app/services/recommendations.py` reads the visitor's history from the database, computes the cosine
   similarity to all sampled users and adds up what the closest 50 tried.
4. It removes problems that were already tried (twins count as one), applies the rating range and
   takes the first 10.
5. `app/services/revisit.py` works out the revisit list from the submissions.
6. The page asks for both lists separately, so the dashboard does not wait for them.

## The three tabs

| Tab | Problems | Order | Evaluated? |
|---|---|---|---|
| For you | -100 to +200 around the rating | similar users | **Yes:** hit rate@10 of 24.2% in the final test |
| Focus areas | same range, only focus topics | similar users | No |
| Stretch | +100 to +300 | similar users | No |

**Only "For you" has been evaluated.** The other two use the same scores, but nobody has measured
whether they help. Focus areas and Stretch leave out problems that an earlier tab already shows.

Two honest limits of the 24.2%: it was measured with users who have a rating and with data that ended
right before the measured weeks. In the app, the data gets older until it is collected again. The page
shows the date. It also says nothing about the two fallbacks below.

**Difficulty rises with the user:** the ranges use the current rating, which is fetched again when the
stored data is older than 24 hours.

## Special cases

| Visitor | What they get |
|---|---|
| Not in the sample | compared with the sample, never added to it |
| In the sample | never their own neighbor |
| Fewer than 10 tried problems | popular in range (0 to +200) |
| No rating, or no submissions at all | popular problems rated 800 to 1000; no Focus areas or Stretch |
| No focus topics | a message saying why |
| All matching problems already tried or shown | a message saying so |

## Solve-chance labels: built, but hidden

The label answers "if you try it, will you solve it within a week?". It never filters or reorders a list.
Before showing it, the four bands were checked on validation data (XGBoost, 20,545 tries):

| Label | Predictions | Model said, on average | Really solved |
|---|---|---|---|
| Very likely (85% or more) | 19,777 | 97% | 97% |
| Likely (70 to 85%) | 623 | 80% | 80% |
| Uncertain (50 to 70%) | 125 | 63% | 59% |
| Hard for you (below 50%) | 20 | about 38% | **60%** (12 of 20) |

The first three are fine. The last one is far off, and 20 cases are too few to repair it. So
`SHOW_SOLVE_CHANCE` in `recommendations.py` is `False` until the thresholds are decided. Also, 96% of the
problems get the first label, so it tells most visitors little.

## The revisit schedule

A problem joins the list if it was never solved, or if it took 3 or more failed attempts. It is due 3
days after the last attempt. Each review moves it on: 7 days, then 21 days, then it leaves the list.

| What happens | Effect |
|---|---|
| "Done" on a due problem | next pause |
| New accepted submission, a day or more after the last attempt or review | the same as "Done" |
| New failed attempt | starts again with 3 days |
| Accepted within a day of a failed attempt | the same sitting, not a new review |
| "Skip" | hidden, can be put back |

**One solve never counts twice.** "Done" counts only while the problem is due. After an accepted
submission it is not due any more, so an extra click does nothing. After a click, an accepted
submission within a day belongs to the same review.

The browser remembers the clicks (localStorage, one entry per handle) and sends them with each request.
The backend replays submissions and clicks in time order and stores nothing. In Phase 5.5 the same
clicks can be saved for an account, and the schedule code stays the same.

Known limit: team submissions are not stored, so a problem solved in a team can still appear.

## Speed and memory

Measured with a simulated database of full size (3,822 users, 4 million submissions), on a
development machine with 2 threads for the training:

| | Time | Memory |
|---|---|---|
| Building the files | 58 seconds | 0.65 GB while running |
| Recommendations, first request | 0.4 seconds | about 0.35 GB for the backend |
| Recommendations, later requests | 0.2 seconds | |
| Revisit list | 0.03 seconds | |

The first lookup of a new user still takes about 10 seconds, because Codeforces allows one request
every 2 seconds.

## Privacy

Both endpoints are public for now. Phase 5.5 must limit them to the verified owner of the handle.

## Interview questions

**1. How do you know that the app uses the method you evaluated?**
The evaluation and the app share the same functions for similarity, neighbors and ordering. A test
computes the lists of 39 users both ways and requires the same 10 problems in the same order. Another
test compares the settings with the frozen ones.

**2. Why precompute, and why not precompute every user's recommendations?**
Reading millions of submissions takes long, but it is the same for every visitor, so it happens once.
The visitor is not known in advance, and their history changes. Comparing one user with 3,822 others is
only one multiplication of sparse tables, which takes a fraction of a second.

**3. How do you handle a new user (the cold start problem)?**
With fewer than 10 tried problems, a similarity would rest on one or two shared problems. So these users
get popular problems at their level, and unrated users get popular easy ones. The page says which list
it is.

**4. Why do looked-up users stay out of the similar-user data?**
The sample was drawn evenly from the rating bands, with a fixed seed. Adding whoever uses the app would
change it with every visit, and old results could not be repeated. It would also use a visitor's history
for others without asking.

**5. Why is the revisit schedule computed each time and not stored?**
The submissions already contain most of the truth. A stored due date would have to be corrected after
every new submission. Replaying the events always gives the right answer, and it is easy to test: a list
of events goes in, one date comes out.
